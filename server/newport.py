"""Newport defense prototype on the native s02 map. Python 2.7."""
import json
import math
import os
import random
from arena_objectives import Objectives, STANDARD, WIN_SCORE
from arena_terrain import Terrain

KEY = 's02_Naval_Defense'
DURATION = 1200
GRID = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'newport.json')
BASE = (550., -580.)
WAVES = (0.,180.,360.,600.,660.)
ENEMIES = 24
REPAIR, ROMEO = 1008,1009
# Short catalog IDs. Later hulls missing from 1219756 use local equivalents.
FLEETS = (
    ('JC013 JC505 JC005 JC007', 'JD106 GD107 JC007 GB106 JB007',
     'GD108 JD207 JD208 JC007 GC107 JC008', 'JC008 GC108',
     'JC012 GB107 GD108 JD219 JB509 GC109 JB010'),
    ('JC007 JC009 JC008 JC009', 'JD108 GD109 JC038 GB108 JB010',
     'GD110 JD219 JD012 JC012 GC109 JC510', 'JC034 GC111',
     'JC034 GB109 GD110 JD111 GB110 GC110 JB509'),
    ('JC009 JC012 JC009 JC034', 'JD210 GD110 JC034 GB109 JB509',
     'GD110 JD012 JD111 GC110 JC510 JC034', 'JC034 GC111',
     'JC510 GB110 GD110 JD111 GB111 GC111 JB018'))
LANES = ('West','Northwest','North')

def terrain():
    with open(GRID,'rb') as f:
        return Terrain.from_catalog(json.load(f),KEY)

def announce(key):
    if not key or 'unittest' in __import__('sys').modules:
        return
    try:
        import winsound
        import operation_voice
        path=operation_voice.clip(key)
        if not path:
            return False
        winsound.PlaySound(path.encode('mbcs'),
                           winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
        return True
    except (ImportError,RuntimeError,IOError):
        pass

def roster(tier, attackers=None, draw=None):
    import port_arena as a
    import port_ships as p
    names = iter(random.sample(a.BOT_NAMES,7+len(attackers) if attackers else 6+ENEMIES))
    extras = []
    level = min(10,max(3,tier))
    ids={v['index']:k for k,v in p.SHIPS.items() if k not in p.ARP_CREWS and str(k) in a.CATALOG['health']}
    def build(code,side,ident):
        sid=draw.replacement(code,side,ident) if draw else None
        if sid is None and len(code)>1:
            sid=ids['P'+code[0]+'S'+code[1:]]
        elif sid is None:
            kind=dict(B='Battleship',C='Cruiser',D='Destroyer')[code]
            pool=[k for k,v in p.SHIPS.items() if k not in p.ARP_CREWS and v['level']==level and v['species']==kind
                  and v['group'] in p.TREE_GROUPS and str(k) in a.CATALOG['health']]
            sid=random.choice(sorted(pool))
        return a.native_ship(dict(ships=[(sid,p._unfitted(True))],crews=(0,[],({},))),sid)
    table=FLEETS[2 if tier>=9 else 1 if tier==8 else 0]
    special={REPAIR:(':Repair:',-301),ROMEO:(':Romeo:',-302),2022:(':Kousotsu:',-303)}
    for side,order in enumerate((list('BBCDCC')+['XX815','AC020'],attackers or ' '.join(table).split())):
        for j,code in enumerate(order):
            ident=a.ENEMY+j if side else a.SELF+j+1
            ship=build(code,side,ident)
            if ident in special and (not attackers or ident==REPAIR):
                name,account=special[ident]
            else:
                name=':%s:'%next(names)
                account=a.BOT_ACCOUNTS[name]
            if side and j==0:
                bot=dict(ship,name=name,account=account)
            else:
                extras.append(dict(id=ident,avatar=4+len(extras),team=side,name=name,account=account,ship=ship))
    return bot,extras,None

def deploy(spec,sea,extras,lanes):
    pools=[iter(x) for x in ((27,29,31,35,26,28,30,33,34,37,39,43),
                              (32,36,41,45,38,40,42,46,47,48,44),
                              (49,53,56,59,50,52,55,58,51,54,57))]
    # Use fresh slots even when two waves approach from the same station.
    used=[]
    def point(lane):
        for i in pools[lane]:
            pos=tuple(spec['spawns'][i]['position'])
            used.append(pos)
            return pos
        x,z=((-540.,-415.),(-410.,440.),(470.,550.))[lane]
        for j in range(40):
            pos=(x+45*(j%5),0.,z+45*(j//5))
            if sea.water(pos,12.) and all(math.hypot(pos[0]-p[0],pos[2]-p[2])>32 for p in used):
                used.append(pos)
                return pos
        raise ValueError('Newport station full')
    route=[l for l,size in zip(lanes,(4,5,6)) for _ in range(size)]+[2,2,0,0,1,1,1,2,2]
    starts,angles=[],[]
    for team in (0,1):
        rows=[None]+[e for e in extras if e['team']==team]
        for j,row in enumerate(rows):
            pos=point(route[j]) if team else tuple(spec['spawns'][(12,8,9,10,11,13,14,16,19)[j]]['position'])
            if not sea.water(pos,12.):
                raise ValueError('Invalid Newport spawn')
            yaw=math.atan2(BASE[0]-pos[0],BASE[1]-pos[2]) if team or j==8 else -.78
            if row is None:
                starts.append(pos)
                angles.append(yaw)
            else:
                row.update(position=pos,yaw=yaw)
    return tuple(starts),tuple(angles)

def stations():
    lane=random.randrange(3)
    seq=[lane]
    for _ in range(2):
        seq.append(random.choice((0,2)) if seq[-1]==1 else 1)
    return seq

class Newport(Objectives):
    newport = True
    def __init__(self,lanes=None):
        self.lanes=lanes or stations()
        self.success=None
        self.breached=self.warned=self.lost=False
        Objectives.__init__(self,STANDARD,duration=DURATION,layout=[
            dict(position=(BASE[0],0.,BASE[1]),radius=200.,team=0,captureTime=90.)])
        self.zones[0].income=0
        self.wave=-1
        self.repair_center=None
        self.next_ring=0.

    def native_state(self):
        from arena_objectives import _native_ring, ACTIVE_RING, RESOURCE_ZONE
        state=Objectives.native_state(self)
        if self.repair_center is not None and not self.lost:
            state['interactiveZones'].append(_native_ring('newport_repair',self.repair_center,
                                                        100.,ACTIVE_RING,RESOURCE_ZONE))
        if hasattr(self,'supply'):
            ring=self.supply.ring()
            if ring:
                state['interactiveZones'].append(ring)
        return state

    def plan_lanes(self,alive):
        pass

    def deploy_wave(self,elapsed,ships):
        ships=list(ships)
        if self.success is None:
            first=[s for s in ships if 2001<=s.identity<=2015 and s.hp>0]
            if any(not getattr(s,'reserve',False) and
                   math.hypot(s.position[0]-BASE[0],s.position[2]-BASE[1])<=200 for s in first):
                self.breached=True
            if elapsed>=600:
                self.success=not self.breached and not first
        for s in ships:
            if s.identity==ROMEO:
                s.reserve=not self.success
            elif s.team:
                i=s.identity-2001
                when=0 if i<4 else 180 if i<9 else 360 if i<15 else 600 if i<17 or not self.success else 660
                s.reserve=elapsed<when
            else:
                s.reserve=False

    def waiting(self,state):
        return getattr(state,'reserve',False)

    def support(self,fleet,dt):
        repair=fleet.ships[REPAIR]
        if repair.hp<=0:
            return
        for s in fleet.living(0):
            if s.identity==REPAIR or s.hp>=s.full or (getattr(self,'raptor',False) and s.identity==ROMEO):
                continue
            if math.hypot(s.position[0]-repair.position[0],s.position[2]-repair.position[2])<=100.:
                s.buff_heal+=min(dt,2.)*s.full*.005
                n=int(s.buff_heal)
                s.buff_heal-=n
                if n:
                    s.hp=min(s.full,s.hp+n)
                    yield s

    def npc_goal(self,state):
        if state.identity==REPAIR:
            t=self.clock*.027
            return (510.+55.*math.sin(t),0.,-550.+55.*math.cos(t))
        if state.identity==ROMEO:
            return (490.,0.,-465.)
        if state.team:
            return (510.+24.*((state.identity-2001)%4),0.,-536.)
        return ((222.,0.,-410.),(410.,0.,-222.),(297.,0.,-490.),
                (490.,0.,-297.),(251.,0.,-343.),(400.,0.,-400.))[(state.identity-1002)%6]

    def tick(self,elapsed,ships):
        if self.outcome:
            return []
        before=self.clock
        self.clock=min(self.duration,max(before,elapsed))
        roster={s.identity:s for s in ships}
        alive=[s for s in roster.values() if s.hp>0]
        self._teams.update((s.identity,s.team) for s in roster.values())
        events=self._defense_events(roster)
        if REPAIR in roster and self.clock>=self.next_ring:
            pos=roster[REPAIR].position
            self.repair_center=(pos[0],pos[2])
            self.next_ring=self.clock+.5
        zone=self.zones[0]
        _,capture=zone.tick(before,self.clock,[s for s in alive if not self.waiting(s)])
        times=WAVES if self.success is not False else WAVES[:4]
        wave=sum(self.clock>=t for t in times)-1
        labels=['Wave %d/3 - %s'%(i+1,LANES[l]) for i,l in enumerate(self.lanes)]
        labels+=['Protect Romeo! Two pursuers from the north','Final assault - all stations'] if self.success is not False else ['Defense failed - all stations under attack']
        if wave!=self.wave:
            self.wave=wave
            voice=('start','second','third','romeo' if self.success else 'failed','assault')[wave]
            events.append(dict(kind='newport',text=labels[wave],voice=voice))
        elif wave+1<len(times):
            left=int(math.ceil(times[wave+1]-self.clock))
            if left in (30,10,5,4,3,2,1) and before<times[wave+1]-left:
                label=labels[wave+1] if wave!=2 else 'Defense check'
                events.append(dict(kind='newport',text='%s in %ds'%(label,left)))
        if self.breached and not self.warned:
            self.warned=True
            events.append(dict(kind='newport',text='Perimeter breached!',voice='breach'))
        if REPAIR in roster and not roster[REPAIR].hp and not self.lost:
            self.lost=True
            events.append(dict(kind='newport',text='Repair ship lost!',voice='repair'))
        self.scores[:]=[max(1,int(WIN_SCORE*self.clock/self.duration)),max(1,int(WIN_SCORE*zone.progress))]
        if not any(s.team==0 and not self.waiting(s) and s.identity!=REPAIR for s in alive) or zone.owner==1:
            self._finish(1,'base_capture' if zone.owner==1 else 'elimination')
        elif not any(s.team==1 for s in alive) or self.clock>=self.duration:
            self._finish(0,'reinforcements' if self.clock>=self.duration else 'elimination')
        if self.outcome:
            self.scores[0 if self.outcome=='win' else 1]=WIN_SCORE
            if self.outcome=='win':
                events.append(dict(kind='newport',text='Base secured!',
                    voice='relief' if self.clock>=self.duration else 'victory'))
            elif zone.owner!=1:
                events.append(dict(kind='newport',text='Defense lost',voice='defeat'))
        return events
