"""Two optional team resources, independent of win conditions and Arms Race scores."""
import math
from arena_objectives import _native_ring, NEUTRAL_RING, ACTIVE_RING, RESOURCE_ZONE

HOLD=6.
RADIUS=56.


def gap(a,b):
    return math.hypot(a[0]-b[0],a[2]-b[2])


def stations(start,goal,sea,bounds):
    """Keep both circles on water, away from the spawn, along the initial approach."""
    angle=math.atan2(goal[0]-start[0],goal[2]-start[2])
    west,south,east,north=bounds
    points=[]
    for radius in (135.,285.):
        for turn in (0.,.32,-.32,.65,-.65,1.,-1.,1.6,-1.6,2.4,-2.4,math.pi):
            p=(start[0]+radius*math.sin(angle+turn),0.,start[2]+radius*math.cos(angle+turn))
            if not (west+RADIUS<p[0]<east-RADIUS and south+RADIUS<p[2]<north-RADIUS):
                continue
            if sea:
                p=sea.nearest_water(p,25.,bounds=bounds,max_distance=50.)
            if (p and gap(start,p)>95. and all(gap(p,q)>2*RADIUS for q in points)
                    and west+RADIUS<p[0]<east-RADIUS and south+RADIUS<p[2]<north-RADIUS):
                points.append(p)
                break
        else:
            break
    return points


class Support(object):
    def __init__(self,band,start,goal,sea,bounds):
        self.points=stations(start,goal,sea,bounds)
        self.band=band
        self.index=0
        self.since=0.
        self.progress=0.
        self.announced=False
        self.speed=self.reload=1.

    def ring(self):
        if self.index>=len(self.points):
            return None
        return _native_ring('operation_supply_%d'%self.index,self.points[self.index][::2],
                            RADIUS,ACTIVE_RING if self.progress else NEUTRAL_RING,RESOURCE_ZONE)

    def guide(self,ship,now):
        # Send only one escort. Avoid delaying the transport, repair or VIP route.
        if (self.band.key=='coast' and ship.identity==1004 and self.index<len(self.points)
                and now-self.since<95.):
            return self.points[self.index]

    def tick(self,op,fleet,dt):
        if op.outcome or dt<=0 or self.index>=len(self.points):
            return []
        events=[]
        def say(text):
            events.append(dict(kind='newport',text=text))
        effect=('speed +%d%%'%self.band.speed if not self.index else 'weapon reload -10%')
        if not self.announced:
            self.announced=True
            say('Hold the supply ring for 6s: team '+effect)
        here=[s for s in fleet.living() if gap(s.position,self.points[self.index])<=RADIUS]
        blocked=any(s.team for s in here)
        eligible=any(not s.team and s.identity!=1008 and s.identity not in getattr(op,'vip',())
                     and not s.ship.get('escort_only') for s in here)
        if not eligible or blocked:
            self.progress=0.
        else:
            self.progress+=min(dt,1.)
        if self.progress>=HOLD:
            if self.index==0:
                self.speed=1.+self.band.speed*.01
            else:
                self.reload=.90
            say('Supply secured. Team '+effect+' until battle ends.')
        elif self.index or op.clock<240.:
            return events
        self.index+=1
        self.progress=0.
        self.since=op.clock
        self.announced=False
        return events
