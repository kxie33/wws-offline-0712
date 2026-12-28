"""Short term helm overrides for the local player's surface autopilot."""
from copy import copy
import math

from arena_effects import BOT, PLAYER, MAIN, SECONDARY, BOMB, TORPEDO, TORPEDO_FILTERS, SCALE, distance, shift


def hostile(d,owner):
    if not hasattr(d,'fleet'):
        return owner==BOT
    ship = d.fleet.ships.get(owner)
    return ship is not None and ship.team!=d.fleet.ships[PLAYER].team


def threats(d):
    """Return timed impact points and published, armed torpedo track segments."""
    p = d.player
    impacts,tracks = [],[]
    reach = max(abs(p.speed),p.maximum)*SCALE
    margin = p.collider.radius+4.
    for e in d.effects.pending:
        left = e['at']-d.clock
        if left<=0. or not hostile(d,e['owner']):
            continue
        if e['kind']==TORPEDO:
            if not e.get('published') or d.player_species in TORPEDO_FILTERS.get(e['item'],()):
                continue
            first,last = max(0.,e['armed']-d.clock),min(12.,left)
            if first>=last:
                continue
            vx,_,vz = e['vector']
            x,_,z = e['point']
            x += vx*(d.clock-e['born'])
            z += vz*(d.clock-e['born'])
            # Discard tracks that cannot reach even the manoeuvring envelope.
            dx,dz = x-p.position[0],z-p.position[2]
            t = max(first,min(last,-(dx*vx+dz*vz)/max(.001,vx*vx+vz*vz)))
            if math.hypot(dx+t*vx,dz+t*vz)<margin+last*reach:
                tracks.append((first,last,x,z,vx,vz))
        elif e['kind'] in (MAIN,SECONDARY,BOMB) and left<=9. and e.get('land') is None:
            radius = e.get('radius',0.)
            if distance(e['point'],p.position)<margin+radius+reach*left:
                impacts.append((left,e['point'],radius))
    return sorted(impacts),tracks


def clearance(p,x,z):
    # A capsule along the keel distinguishes a narrow bow from a broadside.
    dx,dz = x-p.position[0],z-p.position[2]
    s,c = math.sin(p.yaw),math.cos(p.yaw)
    half = p.collider.radius
    beam = max(.6,.15*half)
    beyond = max(0.,abs(dx*s+dz*c)-half+beam)
    return math.hypot(beyond,dx*c-dz*s)-beam


def route_score(player,order,impacts,tracks,traffic):
    # Integrate a copy. Test terrain separately so a candidate cannot slide
    # along a beach or use the map boundary to dodge.
    p = copy(player)
    p.terrain = None
    p.steer,p.throttle = order
    end = max([at for at,_,_ in impacts]+[row[1] for row in tracks])
    worst = 6.
    now = 0.
    index = 0
    while now<end-1.e-7:
        step = min(.25,end-now)
        if index<len(impacts):
            step = min(step,impacts[index][0]-now)
        previous = p.position
        p.advance(step)
        now += step
        expected = shift(previous,p.yaw,p.speed*SCALE*step)
        if distance(expected,p.position)>1.e-5:
            return None
        if player.terrain and not player.terrain.clear_water(previous,p.position,p.shore_clearance):
            return None
        for other in traffic:
            if distance(p.position,other.projected(now))<p.collider.radius+other.collider.radius+2.:
                return None
        while index<len(impacts) and impacts[index][0]<=now+1.e-7:
            _,point,radius = impacts[index]
            worst = min(worst,clearance(p,point[0],point[2])-radius)
            index += 1
        for first,last,x,z,vx,vz in tracks:
            if now>=first and now-step<=last:
                # Closest relative approach within this step, even if the
                # torpedo crosses the beam between two sampled positions.
                dx,dz = x+vx*now-p.position[0],z+vz*now-p.position[2]
                rx = vx*step-(p.position[0]-previous[0])
                rz = vz*step-(p.position[2]-previous[2])
                f = (dx*rx+dz*rz)/max(1.e-9,rx*rx+rz*rz)
                f = max(0.,(now-last)/step,min(f,1.,(now-first)/step))
                worst = min(worst,clearance(p,x+vx*now-f*rx,z+vz*now-f*rz))
    return worst


def choose_order(d,impacts,tracks,known):
    p = d.player
    traffic = []
    if hasattr(d,'fleet'):
        traffic = [s for s in d.fleet.living(0)+known if s.identity!=PLAYER
                   and distance(p.position,s.position)<100.]
    normal = p.steer,p.throttle
    score = route_score(p,normal,impacts,tracks,traffic)
    if score is None or score>1.5:
        return None
    best = None
    for steer in (-1.,-.5,0.,.5,1.):
        for throttle in (1.,.5,0.,-.5):
            candidate = route_score(p,(steer,throttle),impacts,tracks,traffic)
            if candidate is None:
                continue
            candidate -= .1*abs(steer-p.steer)+.15*abs(throttle-p.throttle)
            if candidate>score+.05:
                score,best = candidate,(steer,throttle)
    return best


class Evasion(object):
    def __init__(self):
        self.next_check = 0.
        self.normal = self.order = None
        self.torpedoes = False

    def resume(self,p):
        if self.normal:
            p.steer,p.throttle = self.normal
            self.normal = None

    def apply(self,d,own,known):
        if own and (own.navigation.exit_course or own.shore_reverse or d.clock<own.navigation.turn_until):
            self.order = None
            return
        if d.clock>=self.next_check:
            self.next_check = d.clock+.3
            impacts,tracks = threats(d)
            self.torpedoes = bool(tracks)
            self.order = choose_order(d,impacts,tracks,known) if impacts or tracks else None
        if self.order:
            self.normal = d.player.steer,d.player.throttle
            d.player.steer,d.player.throttle = self.order
