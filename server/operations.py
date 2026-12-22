"""Offline objectives on the 1219756 operation maps."""
import json, math, os
import newport as n
from arena_objectives import Objectives, STANDARD, WIN_SCORE
ROOT = os.path.dirname(os.path.abspath(__file__))

def gap(a,b):
    return math.hypot(a[0]-b[0],a[2]-b[2])

class Operation(object):
    DURATION = 1500
    def __init__(self,key,start,goal,fronts,waves,times):
        self.KEY,self.start,self.goal = key,start,goal
        self.fronts,self.waves,self.times = fronts,waves,times
        self.schedule = [t for wave,t in zip(waves,times) for _ in wave]
        self.ENEMIES = len(self.schedule)

    def terrain(self):
        with open(os.path.join(ROOT,self.KEY+'.json'),'rb') as f:
            return n.Terrain.from_catalog(json.load(f))

    def roster(self,tier):
        attackers = [code for wave in self.waves for code in wave]
        bot,extras,_ = n.roster(tier,attackers)
        for e in extras:
            if e['id']==n.ROMEO:
                e['name']=':Vanguard:'
            if self is RAPTOR and e['id']==n.REPAIR:
                e['name']=':Raptor:'
        return bot,extras,None

    def deploy(self,spec,sea,extras,lanes=None):
        used=[]
        def spawn(center):
            x,_,z=center
            for radius in range(0,221,42):
                for j in range(1 if not radius else radius//7):
                    angle=j*42./max(radius,1)
                    p=(x+radius*math.cos(angle),0.,z+radius*math.sin(angle))
                    if sea.water(p,16.) and min([gap(p,q) for q in used] or [999])>36:
                        used.append(p)
                        return p
            raise ValueError('No safe operation spawn')
        starts,angles=[],[]
        for team in (0,1):
            for i,row in enumerate([None]+[e for e in extras if e['team']==team]):
                if team:
                    center=self.fronts[self.times.index(self.schedule[i])]
                else:
                    center=self.start
                p=spawn(center)
                aim=self.goal if not team or self is FRONTIER else self.start
                yaw=math.atan2(aim[0]-p[0],aim[2]-p[2])
                if row is None:
                    starts.append(p)
                    angles.append(yaw)
                else:
                    row.update(position=p,yaw=yaw)
        return tuple(starts),tuple(angles)

# Fixed offline roster. The first two groups defend the harbor. Only those
# six count toward extraction. Reinforcement intervals follow Killer Whale.
WHALE=Operation('s01_NavalBase',(-350.,0.,350.),(200.,0.,0.),
                [(150.,0.,100.),(300.,0.,-100.),(-450.,0.,80.),(170.,0.,470.),
                 (-440.,0.,210.),(60.,0.,450.),(-480.,0.,-80.),(340.,0.,400.)],
                [('GD104','GC104','GB105'),('GC105','GB106','GB107'),
                 ('JB006','GD105','GC104','JD106'),('GC106','GB104'),
                 ('JB006','JC007'),('GB105','GC105','GD105'),
                 ('GB107','GC107','GD107'),('GB108','GC108','GD108')],
                [0,180,780,945,1020,1110,1275,1395])
RAPTOR=Operation('s03_Labyrinth',(-200.,0.,0.),(300.,0.,0.),
                 [(0.,0.,-350.),(300.,0.,350.),(500.,0.,-350.)],
                 ['CDCC','BDCCD','BCBBC'],[0,120,250])
FRONTIER=Operation('s06_Atoll',(0.,0.,-500.),(0.,0.,-400.),
                   [(-500.,0.,100.),(500.,0.,100.),(0.,0.,400.),(500.,0.,-300.)],
                   ['CCCDD','BCBCD','BBCCDD','BBBCDC'],[0,180,360,570])
MODES={'whale':WHALE,'raptor':RAPTOR,'frontier':FRONTIER}

class Mission(n.Newport):
    def __init__(self,op):
        self.op=op
        self.success=self.lost=self.returning=False
        self.wave=-1
        self.repair_center=None
        self.escort=op.start
        self.airfield_warned=False
        Objectives.__init__(self,STANDARD,duration=op.DURATION,layout=[
            dict(position=op.goal,radius=110.,team=0 if op is FRONTIER else 1,captureTime=90.)])
        self.zones[0].income=0
        self.whale = op is WHALE
        if self.whale:
            # Control point coordinates are immutable on the client. Register both at match start.
            from arena_objectives import CaptureZone
            self.exit = CaptureZone(1,(op.start[0],op.start[2]),150.,0,5,90.,6.,0)
            self.exit.enabled = False
            self.zones.append(self.exit)
            self.next_hint = 0.
            self.entered = False
            self.stage_times = list(op.times)
            self.warned_waves = set()
            self.retimed = False
            self.convoy = op.start

    def native_state(self):
        state = n.Newport.native_state(self)
        if self.whale and self.returning:
            from arena_objectives import _native_ring, ACTIVE_RING, RESOURCE_ZONE
            state['interactiveZones'].append(_native_ring('whale_exit',self.exit.position,
                                                self.exit.radius,ACTIVE_RING,RESOURCE_ZONE))
        return state

    def whale_phase(self,elapsed,ships):
        # Only advance the local mission clock for waves, never modify the shared operation.
        player = next(s for s in ships if s.identity==1001)
        self.convoy = player.position
        first = 2001+len(self.op.waves[0])
        if gap(player.position,self.op.goal)<=180. or not any(
                s.team and s.identity<first and s.hp>0 for s in ships):
            self.stage_times[1] = min(self.stage_times[1],max(90.,elapsed))
        if self.returning and not self.retimed:
            # Preserve the spacing of all later waves after an early clear.
            self.retimed = True
            advance = max(0.,self.stage_times[2]-max(300.,elapsed+45.))
            self.stage_times[2:] = [t-advance for t in self.stage_times[2:]]

    def deploy_wave(self,elapsed,ships):
        if self.whale:
            ships=list(ships)
            self.whale_phase(elapsed,ships)
        for s in ships:
            if s.team:
                at=self.op.schedule[s.identity-2001]
                s.reserve=elapsed<(self.stage_times[self.op.times.index(at)] if self.whale else at)

    def npc_goal(self,state):
        if self.whale:
            if not state.team:
                if self.returning:
                    return self.op.start
                if state.identity==n.REPAIR:
                    return self.convoy
                return self.op.goal
            if state.identity>=2001+sum(map(len,self.op.waves[:2])):
                return tuple((a+b)*.5 for a,b in zip(self.convoy,self.op.start))
            # Hold the harbor; spread the two groups across its entrances.
            return self.op.fronts[int(state.identity>=2001+len(self.op.waves[0]))]
        if self.op is RAPTOR:
            if state.identity==n.REPAIR:
                return self.op.goal
            return self.escort
        return self.op.start if self.returning and not state.team else self.op.goal

    def tick(self,elapsed,ships):
        if self.outcome:
            return []
        before=self.clock
        self.clock=min(self.duration,max(before,elapsed))
        roster={s.identity:s for s in ships}
        self._teams.update((s.identity,s.team) for s in roster.values())
        events=self._defense_events(roster)
        alive=[s for s in roster.values() if s.hp>0]
        allies=[s for s in alive if not s.team and s.identity!=n.REPAIR]
        enemies=[s for s in alive if s.team]
        self.escort=roster[n.REPAIR].position
        self.lost=roster[n.REPAIR].hp<=0
        self.repair_center=self.escort[0],self.escort[2]
        zone=self.zones[0]
        op=self.op
        wave=sum(self.clock>=t for t in (self.stage_times if self.whale else op.times))-1
        if wave!=self.wave:
            self.wave=wave
            first={WHALE:'Destroy the harbor defenders, then withdraw',
                   RAPTOR:'Protect Raptor on the route east',
                   FRONTIER:'Defend the airfield perimeter'}
            voice = {WHALE:('whale_start',)+(None,)*(len(WHALE.times)-1), RAPTOR:('r14',None,None),
                     FRONTIER:(None,None,None,None)}[op][wave]
            if not self.whale or not wave:
                events.append(dict(kind='newport',voice=voice,
                                   text=first[op] if not wave else 'Enemy wave %d inbound'%(wave+1)))
        if self.whale:
            for i,at in enumerate(self.stage_times[2:],2):
                if i not in self.warned_waves and at-30.<=self.clock<at:
                    self.warned_waves.add(i)
                    events.append(dict(kind='newport',voice='whale_wave',
                                       fallback='Reinforcements in %ds'%int(at-self.clock)))
        win=lose=False
        if op is WHALE:
            lose=roster[1001].hp<=0
            player=roster[1001].position
            end=2001+sum(map(len,op.waves[:2]))
            defenders=sum(s.identity<end for s in enemies)
            if not self.entered and gap(player,op.goal)<=180.:
                self.entered=True
                events.append(dict(kind='newport',text='Harbor reached. Destroy remaining defenders.'))
            if not self.returning and not defenders:
                self.returning=True
                zone.enabled=False
                self.exit.enabled=True
                self.next_hint=self.clock+15.
                events.append(dict(kind='newport',voice='whale_exit',text='Harbor clear! Return NW to the friendly circle or beyond.'))
            dx,dz=op.start[0]-player[0],op.start[2]-player[2]
            # The entire northwest corner beyond the extraction circle counts too.
            win=self.returning and not lose and math.hypot(min(0.,dx),max(0.,dz))<=self.exit.radius
            if not win and self.clock>=self.next_hint:
                self.next_hint=self.clock+20.
                if self.returning:
                    text='Exit %s%s: %.1f km to NW sector' % (
                        'N' if dz>0 else '', 'W' if dx<0 else '',
                        max(0.,math.hypot(min(0.,dx),max(0.,dz))-self.exit.radius)*.03)
                else:
                    text='Harbor defenders left: %d. Interceptors optional.'%defenders
                events.append(dict(kind='newport',text=text))
        elif op is RAPTOR:
            lose=self.lost
            if not lose:
                for at,key,msg in ((7,'r15','Raptor is underway'),(18,'r19','Approach Raptor for repairs')):
                    if before<at<=self.clock:
                        events.append(dict(kind='newport',voice=key,text=msg))
            win=gap(self.escort,op.goal)<=110
        else:
            zone.tick(before,self.clock,[s for s in alive if not self.waiting(s)])
            lose=zone.owner==1
            if zone.invader==1 and not self.airfield_warned:
                self.airfield_warned=True
                events.append(dict(kind='newport',voice='frontier_alarm',text='Enemy inside the airfield perimeter!'))
            win=not enemies or self.clock>=self.duration
        self.scores[:]=[int(999*(1.-len(enemies)/float(op.ENEMIES))),int(999*self.clock/self.duration)]
        if lose or not allies or (not win and self.clock>=self.duration):
            self._finish(1,'objective_lost')
        elif win:
            self._finish(0,'objective_complete')
        if self.outcome:
            self.scores[0 if self.outcome=='win' else 1]=WIN_SCORE
            voice=None
            if self.outcome=='win':
                voice={WHALE:'whale_win',RAPTOR:'raptor_win',FRONTIER:'frontier_win'}[op]
            elif op is RAPTOR and self.lost:
                voice='raptor_sunk'
            elif not allies:
                voice='raptor_loss' if op is RAPTOR else 'f12'
            events.append(dict(kind='newport',voice=voice,text='Mission '+self.outcome))
        return events
