"""Native shared aim and independent NPC animation slots for build 1219756."""
import math

from arena_codec import select
from arena_effects import client_mount, direction, distance


NO_TARGET = 0xffff


def firing_mask(guns, mounts):
    # Shared visual slots must not carry into the next bit.
    mask = 0
    for i in mounts:
        mask |= 1 << client_mount(guns, i)
    return mask


def shared_target(origin,point):
    # Components.packSharedTarPos uses the world direction relative to the
    # ship position (not relative to its heading). See the 8 + 8 bit pattern.
    span = math.pi+1.e-7
    angle = direction(origin,point)
    length = min(1500.,max(1.,distance(origin,point)))
    yaw = int(round((angle+span)/(2.*span)*255.))
    reach = int(round((length-1.)/1499.*255.))
    # Both ends of the yaw range face aft. Reserve 0xffff for loss of lock.
    if yaw==255 and reach==255:
        yaw = 0
    return yaw | (reach<<8)


def _wrap(angle):
    return (angle+180.)%360.-180.


def _limit(angle,lo,hi):
    # Return the coordinate measured from the start of a possibly wrapped
    # sector. The turret may not take a shortcut across the superstructure.
    width = (hi-lo)%360.
    offset = (angle-lo)%360.
    if offset<=width:
        return offset,True
    return (width if offset-width<360.-offset else 0.),False


class MainSlots(object):
    def __init__(self,guns):
        self.guns = guns
        self.layout = guns['mainSlots'] if guns else ()
        self.angles = [0. if lo==hi else _limit(0.,lo,hi)[0]
                       for _,_,_,_,lo,hi in (row[:6] for row in self.layout)]
        self.sent = NO_TARGET
        self.target = None
        self.acquired = 0.

    def update(self,w,owner,target,point,delta,now):
        if not self.layout:
            return [],[]
        if self.target!=target:
            self.target = target
            # Let the native rotator see a new contact before the first
            # flash. Spread simultaneous discoveries across successive ticks.
            self.acquired = now+.18+.045*(owner.identity%6)
        packed = shared_target(owner.position,point) if point is not None else NO_TARGET
        out = []
        if self.sent!=packed:
            out = [select(owner.identity),w.property('Vehicle','targetLocalPos',packed),select()]
            self.sent = packed
        if point is None:
            return out,[]
        ready = []
        x,z = point[0]-owner.position[0],point[2]-owner.position[2]
        s,c = math.sin(owner.yaw),math.cos(owner.yaw)
        across,along = c*x-s*z,s*x+c*z
        for i,slot in enumerate(self.layout):
            side,forward,base,rate,lo,hi = slot[:6]
            local = math.degrees(math.atan2(across-side,along-forward))-base
            current = self.angles[i]
            if lo==hi:  # 360 degree rotation, with separate no-fire arcs
                diff,inside = _wrap(local-current),True
            else:
                goal,inside = _limit(local,lo,hi)
                diff = goal-current
            step = rate*delta
            current += min(step,max(-step,diff))
            self.angles[i] = _wrap(current) if lo==hi else current
            if not inside or abs(diff)>step+.8 or now<self.acquired:
                continue
            if any((local-a)%360.<=(b-a)%360. for a,b in slot[6:]):
                continue
            ready.append(i)
        return out,ready

    def fire(self,w,owner,mounts):
        mask = firing_mask(self.guns,mounts)
        return [select(owner.identity),w.method('Vehicle','shootGuns',[mask]),select()]
