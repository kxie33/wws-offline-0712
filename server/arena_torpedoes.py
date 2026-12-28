"""Offline NPC torpedo aim from the 1219756 launcher and ammo parameters."""
import math
import random

from arena_codec import select
from arena_effects import SCALE, TORPEDO_FILTERS, direction
from arena_modules import TUBE


def _angle_delta(degrees):
    return (degrees+180.)%360.-180.


def _in_sector(yaw, sector):
    start,end = sector
    return abs(end-start)>=360. or (yaw-start)%360.<=(end-start)%360.


def _intercept(position,target,speed):
    x = target.position[0]-position[0]
    z = target.position[2]-position[2]
    target_speed = target.speed*SCALE
    forward = target_speed*(x*math.sin(target.yaw)+z*math.cos(target.yaw))
    gap_squared = x*x+z*z
    discriminant = forward*forward+(speed*speed-target_speed*target_speed)*gap_squared
    if discriminant<0.:
        return None
    denominator = math.sqrt(discriminant)-forward
    return gap_squared/denominator if denominator>0. else None


class NpcTorpedoes(object):
    def __init__(self,tubes,rng=None):
        self.rng = rng or random.Random()
        self.lead = {}
        self.projectile_stats = (tubes or {}).get('projectileStats',{})
        self.launchers = (tubes or {}).get('launchers',())
        self.ignored = (tubes or {}).get('ignoreClasses',())
        self.deep = None
        self.deep_selected = False
        self.switch_until = 0.
        # The same switch and reload logic covers two conventional torpedoes.
        if tubes and (tubes.get('deepWaterIndex') == 1 or tubes.get('switchable')):
            item,speed,reach,arming = tubes['ammo'][1]
            self.deep = dict(id=item,speed=speed,range=reach,arming=arming,damage=tubes['ammoPower'][1])
        self.ready = [launcher['delay'] for launcher in self.launchers]
        self.yaws = [0. if _in_sector(0.,row['sector']) else _angle_delta(row['sector'][0])
                     for row in self.launchers]

    def aim(self,duel,driver,target,delta):
        if self.ignored and getattr(getattr(target,'collider',None),'species',None) in self.ignored:
            return 0,[]
        if self.deep:
            if duel.clock < self.switch_until:
                return 0,[]
            # Keep the current load while it can intercept. Only switch if
            # the other ammunition can reach a target this load cannot hit.
            species = getattr(getattr(target,'collider',None),'species',None)
            for use_deep in (self.deep_selected, not self.deep_selected):
                ammo = self.deep if use_deep else self.launchers[0]['ammo']
                if species in TORPEDO_FILTERS.get(ammo['id'],()):
                    continue
                speed = ammo['speed']*SCALE
                time = _intercept(driver.position,target,speed)
                if time is not None and ammo['arming'] < time <= ammo['range']/speed:
                    break
            else:
                return 0,[]
            if use_deep != self.deep_selected:
                self.deep_selected = use_deep
                self.lead.clear()
                self.switch_until = duel.clock+self.launchers[0]['delay']*driver.reload_factor
                self.ready[:] = [self.switch_until]*len(self.launchers)
                changes = [duel.w.method('Vehicle','setAmmoTorpedoTube',[i,int(use_deep)])
                           for i in xrange(len(self.launchers))]
                return 0,[select(driver.identity)]+changes+[select()]
        shot = self.track(driver,target,delta,duel.clock,self.ready,self.deep if self.deep_selected else None)
        if shot is None:
            return 0,[]
        index,yaw,ammo = shot
        launcher = self.launchers[index]
        self.ready[index] = duel.clock+launcher['delay']*driver.reload_factor
        count = launcher['barrels']
        reload = duel.w.method('Vehicle','startTorpedoTubeReload',[index])
        trails = duel.effects.trails(duel.clock,driver.identity,driver.position,yaw,ammo['id'],
            ammo['speed']*SCALE,ammo['arming'],count,ammo['damage'],math.radians(launcher['arcs'][0]),'ship',ammo['range'])
        return count,[select(driver.identity),reload,select()]+trails

    def track(self,driver,target,delta,now,ready,selected,intercept=None):
        """Traverse launchers without firing or changing their reload state."""
        # Identical mounts on one ship share the same terrain segment
        # only during this call. The next simulation step gets a fresh test.
        clear = {}
        for index,launcher in enumerate(self.launchers):
            if getattr(driver,'modules',None) and TUBE+index in driver.modules.until:
                continue
            ammo = selected or launcher['ammo']
            goal = intercept
            if goal is None:
                speed = ammo['speed']*SCALE
                time = _intercept(driver.position,target,speed)
                if time is None or not ammo['arming']<time<=ammo['range']/speed:
                    continue
                # Keep bot launchers on their original, stable speed estimate.
                estimate = self.lead.get(index)
                if estimate is None or estimate[0] != target.identity:
                    estimate = target.identity, self.rng.uniform(.47, .90)
                    self.lead[index] = estimate
                goal = driver.clamp_to_map(target.projected(time * estimate[1]))
            yaw = direction(driver.position,goal)
            local_yaw = _angle_delta(math.degrees(yaw-driver.yaw))
            # Hull attachment transforms are not available for every mount.
            # The AI applies the exported sectors in the hull's coordinate frame.
            lo,hi = launcher['sector']
            limited = lo != hi
            if (limited and not _in_sector(local_yaw,launcher['sector']) or
                    any(_in_sector(local_yaw,closed) for closed in launcher['closed'])):
                continue
            if driver.terrain is not None:
                if goal not in clear:
                    clear[goal] = driver.terrain.clear_water(driver.position,goal)
                if not clear[goal]:
                    continue
            if limited:
                difference = (local_yaw-lo)%360.-(self.yaws[index]-lo)%360.
            else:
                difference = _angle_delta(local_yaw-self.yaws[index])
            traverse = launcher['yawSpeed']*delta
            self.yaws[index] = _angle_delta(self.yaws[index]+max(-traverse,min(traverse,difference)))
            if abs(difference)>traverse or now<ready[index]:
                continue
            self.lead.pop(index,None)
            return index,yaw,ammo
