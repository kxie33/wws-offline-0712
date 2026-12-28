"""Surface player lead, armor sampling and ammunition decisions during Alt+B."""
import struct
from copy import copy

from arena_armor import HullArmor, commit_damage, shell_result
from arena_balance import arp_salvos
from arena_ballistics import FLIGHT_TIME_SCALE, METRES_PER_UNIT, ShellPath, solve_shell
from arena_duel import npc_ammo
from arena_effects import SCALE, direction, distance, shift
from arena_modules import MAIN_GUN
from arena_torpedoes import _intercept


def predicted_pose(target, seconds):
    """Hold observed speed and rudder, without reading future helm orders."""
    if not target.speed or not target.rudder:
        return target.projected(seconds),target.yaw
    # Use the installed Driver's turning model (different in local builds).
    probe = copy(getattr(target,'driver',target))
    probe.terrain = None
    probe.steer = probe.rudder
    maximum = probe.maximum*probe.instruction_speed*probe.power_factor*probe.operation_speed
    probe.throttle = probe.speed/maximum if maximum else 0.
    while seconds>1.e-6:
        step = min(.25,seconds)
        probe.advance(step)
        seconds -= step
    return probe.position,probe.yaw


def torpedo_goal(player,target,speed,reach,arming):
    # A long run should not assume the target will keep circling for a minute.
    # Predict the first few seconds of turn, then intercept the new heading.
    velocity = speed*SCALE
    if velocity<=0.:
        return None
    seconds = _intercept(player.position,target,velocity)
    if target.rudder and target.speed:
        horizon = min(6.,seconds if seconds is not None else 6.)
        point,yaw = predicted_pose(target,horizon)
        course = copy(getattr(target,'driver',target))
        course.yaw = yaw
        course.position = shift(point,yaw,-horizon*target.speed*SCALE)
        seconds = _intercept(player.position,course,velocity)
        if seconds is not None and seconds<horizon:
            point,_ = predicted_pose(target,seconds)
            seconds = distance(player.position,point)/velocity
        elif seconds is not None:
            point = course.projected(seconds)
    elif seconds is not None:
        point = target.projected(seconds)
    if seconds is not None and arming<seconds<=reach/velocity and player.clamp_to_map(point)==point:
        return point


def lead(origin,target,shell,speed,offset=(0.,0.)):
    seconds = distance(origin,target.position)*METRES_PER_UNIT/(max(1.,speed)*FLIGHT_TIME_SCALE)
    for _ in xrange(5):
        centre,yaw = predicted_pose(target,seconds)
        aim = shift(centre,yaw,offset[0],height=offset[1])
        gap = distance(origin,aim)
        arc = solve_shell(shell,gap,1.3,aim[1]) if shell and gap>1. else None
        if not arc or not target.speed or abs(arc.seconds-seconds)<.005:
            break
        seconds = arc.seconds
    return aim,centre,yaw,arc


def sample_damage(d,target,armor,centre,yaw,shell,item,point,arrival):
    # Put BOTH the candidate point and the fitted ship at the forecast pose.
    # Only the short terminal segment needs a collision test.
    # Approximate the last hull length with the tangent to the centre arc.
    # This avoids solving a new ballistic trajectory per plate sample.
    length = min(armor.diameter,distance(d.player.position,point))
    if length<1.:
        return 0
    start = shift(point,direction(point,d.player.position),length,height=point[1]-length*arrival.slope)
    flight = ShellPath(start,point,length,0.,None,1.,0.)
    hit = armor.flight_contact(flight,0.,length,
                               lambda seconds:(centre,yaw),d.effects.interior_path(shell,item,armor))
    if not hit:
        return 0
    _,crossings = hit
    result = shell_result(shell,crossings,arrival.speed,
                          sections=d.effects.shell_sections(armor,shell))
    # Saturation matters, but a trial shot must never spend real section HP.
    return commit_damage(result,dict(d.effects.section_hp.get(target.identity,{})))


def best_offset(d,target,armor,centre,yaw,shell,item,arc):
    # Balance the best point against damage across the surrounding area.
    arrival = arc.at_distance(distance(d.player.position,centre))
    spacing = armor.radius*.33
    rows = []
    for height in (0.,.18,.42):
        for along in (0.,-spacing,spacing):
            point = shift(centre,yaw,along,height=height)
            score = sample_damage(d,target,armor,centre,yaw,shell,item,point,arrival)
            rows.append((score,(along,height)))
    score,offset = max(rows,key=lambda row:row[0])
    return .65*score+.35*sum(value for value,_ in rows)/len(rows),offset


def parameters(d,index):
    guns = d.guns
    kind = guns['ammoTypes'][index]
    burst = d.xi.burst_selected or d.xi.auto_he and (kind=='HE' or guns.get('apBurst'))
    bank = d.xi.burst.get('alternate',guns['ammo']) if burst else guns['ammo']
    item,speed = bank[index][:2]
    mods = d.xi.burst['modifiers'] if burst else d.xi.modifiers()
    shell = d.effects.shell_parameters(d.player,guns,item,0,None,mods)[0]
    return item,speed,shell


def reload_time(d,index):
    guns = d.guns
    ratio = guns.get('apReloadRatio',1.) if guns['ammoTypes'][index]=='AP' else 1.
    return guns['delay']*guns.get('reloadFactor',1.)*ratio*d.main_reload()


class FireControl(object):
    def __init__(self,d):
        self.ammo = d.ammo
        self.next_switch = self.next_scan = 0.
        self.key = None
        self.offsets = {}
        self.choice = d.ammo
        self.armor = None

    def scan(self,d,target):
        guns = d.guns
        armor = getattr(target,'armor',None)
        if not armor and d.effects.armored and target.collider.armor:
            # Duels normally load the only opponent's mesh on first impact.
            if self.armor is None:
                self.armor = HullArmor(target.collider.armor)
            armor = self.armor
        scores = []
        self.offsets = {}
        for index in xrange(len(guns['ammo'])):
            item,speed,shell = parameters(d,index)
            score = 0.
            if armor and shell:
                _,centre,yaw,arc = lead(d.player.position,target,shell,speed)
                if arc:
                    score,self.offsets[index] = best_offset(d,target,armor,centre,yaw,shell,item,arc)
                    kind = guns['ammoTypes'][index]
                    count = arp_salvos(guns,kind) if d.xi.auto_he else 1
                    score *= count/max(.1,reload_time(d,index))
            scores.append(score)
        # Preserve the bot patch's destroyer penetration guard. A few AP
        # hits on thin superstructure do not imply the belt is penetrable.
        species = target.collider.species
        fallback = npc_ammo(guns,species,direction(d.player.position,target.position),
                            target.yaw,.5,d.player_species,distance(d.player.position,target.position),
                            target.collider.armor)
        if not max(scores) or (d.player_species=='Destroyer' and species in ('Battleship','Cruiser')
                               and 'sapIndex' not in guns and guns['ammoTypes'][fallback]=='HE'):
            return fallback
        best = max(range(len(scores)),key=scores.__getitem__)
        return best if scores[best]>scores[d.ammo]*1.20 else d.ammo

    def aim(self,d,target,limit):
        if d.ammo!=self.ammo:
            # Respect a manual change for a full cycle.
            self.ammo = d.ammo
            self.next_switch = max(d.gun_ready)+1.
        key = (target.identity,d.ammo,d.xi.burst_selected)
        gap = distance(d.player.position,target.position)
        if key!=self.key:
            self.key,self.next_scan = key,0.
            self.choice,self.offsets = d.ammo,{}
        if 1.<gap<=limit and d.clock>=self.next_scan and not d.xi.pending:
            self.choice = self.scan(d,target)
            self.next_scan = d.clock+min(4.,max(1.,min(d.gun_ready)-d.clock-1.))
        if gap>limit:
            return target.position
        _,speed,shell = parameters(d,d.ammo)
        return lead(d.player.position,target,shell,speed,self.offsets.get(d.ammo,(0.,0.)))[0]

    def switch(self,d,after_shot=False):
        if self.choice==d.ammo or d.xi.pending or d.clock<self.next_switch:
            return []
        remaining = [t-d.clock for i,t in enumerate(d.gun_ready) if MAIN_GUN+i not in d.player.modules.until]
        if not remaining:
            return []
        # Keep loaded or nearly loaded guns. After firing, a turret facing
        # away may still be loaded. Do not let it veto every future switch.
        cycle = reload_time(d,d.ammo)
        if not after_shot and min(remaining)<.8*cycle:
            return []
        if after_shot and any(0.<t<.8*cycle for t in remaining):
            return []
        out = d.handle(32,'\0'*4+struct.pack('<I',self.choice))
        self.ammo = d.ammo
        self.next_switch = max(max(d.gun_ready)+1.,d.clock+6.)
        return out
