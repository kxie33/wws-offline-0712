"""Offline objectives on the 1219756 operation maps."""
import json, math, os
import newport as n
from arena_objectives import Objectives, STANDARD, WIN_SCORE
from scenario_catalog import SCENARIOS, Scenario, wave
from operation_scenarios import ScenarioMission
ROOT = os.path.dirname(os.path.abspath(__file__))

def gap(a,b):
    return math.hypot(a[0]-b[0],a[2]-b[2])

def operation_terrain(key):
    with open(os.path.join(ROOT,key+'.json'),'rb') as f:
        return n.Terrain.from_catalog(json.load(f))

class Operation(object):
    DURATION = 1500
    def __init__(self,key,start,goal,fronts,waves,times):
        self.KEY,self.start,self.goal = key,start,goal
        self.fronts,self.waves,self.times = fronts,waves,times
        self.schedule = [t for wave,t in zip(waves,times) for _ in wave]
        self.ENEMIES = len(self.schedule)

    def terrain(self):
        return operation_terrain(self.KEY)

    def roster(self,tier,draw=None):
        attackers = [code for wave in self.waves for code in wave]
        bot,extras,_ = n.roster(tier,attackers,draw)
        for e in extras:
            if e['id']==n.ROMEO:
                e['name']=':Vanguard:'
            if self is RAPTOR and e['id']==n.ROMEO:
                import port_arena,port_ships
                sid=4267685872  # Independence, escort objective without an AI air wing
                ship=port_arena.native_ship(dict(ships=[(sid,port_ships._unfitted(True))],
                                                 crews=(0,[],({},{}))),sid)
                ship['escort_only']=True
                e.update(name=':Raptor:',ship=ship)
        return bot,extras,None

    def deploy(self,spec,sea,extras,lanes=None):
        used=[]
        def spawn(center):
            x,_,z=center
            for radius in range(0,221,42):
                for j in range(1 if not radius else radius//7):
                    angle=j*42./max(radius,1)
                    p=(x+radius*math.cos(angle),0.,z+radius*math.sin(angle))
                    if (sea is None or sea.water(p,16.)) and min([gap(p,q) for q in used] or [999])>36:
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
                    if self is RAPTOR and row and row['id']==n.ROMEO:
                        center=STRANDED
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
STRANDED=(-65.,0.,-85.)
RAPTOR=Operation('s03_Labyrinth',(-320.,0.,-85.),(415.,0.,-85.),
                 [(0.,0.,-350.),(300.,0.,350.),(500.,0.,-350.)],
                 ['CDCC','BDCCD','BCBBC'],[0,180,330])
FRONTIER=Operation('s06_Atoll',(0.,0.,-500.),(0.,0.,-400.),
                   [(-500.,0.,100.),(500.,0.,100.),(0.,0.,400.),(500.,0.,-300.)],
                   ['CCCDD','BCBCD','BBCCDD','BBBCDC'],[0,180,360,570])
class OpenSea(Operation):
    DURATION=1800
    def terrain(self):
        return None


# Three rotating groups. Their avatar IDs and loadouts stay in the original roster.
OCEAN=OpenSea('00_CO_ocean',(0.,0.,-150.),(0.,0.,0.),
    [(-380.,0.,230.),(0.,0.,405.),(380.,0.,230.)],
    [tuple(line.split()) for line in (
        'JC009 GC104 GC105 JC012 JD106 GB105 JC009 GC104',
        'GC105 JB006 JD106 GC104 JC034 GB105 JC012 JC009',
        'GB106 JC034 GC106 JD106 JC012 JB006 GC105 JC009')],[0,1,2])
MODES={'whale':WHALE,'raptor':RAPTOR,'frontier':FRONTIER,'annihilation':OCEAN}
MODES.update((op.mode,op) for op in SCENARIOS)

def select(mode,tier,band=None):
    op=MODES.get(mode)
    if band and band.key=='coast':
        from operation_coast import layout
        return layout(op)
    if band and mode=='trial':
        if band.key=='line':
            # Two larger formations. The second arrives with battleship support.
            waves=[wave(0,-165,260,'screen','D C C C'),
                   wave(165,295,5,'raid','D C C D B')]
            return Scenario(*op.brief,key=op.KEY,start=op.start[::2],
                            route=[op.route[0][::2]],waves=waves)
        return op
    if mode=='trial' and tier<=4:
        # Never register a carrier (or an unkillable reserve) for the short routes.
        return Scenario(*op.brief,key=op.KEY,start=op.start[::2],
                        route=[op.route[0][::2]],waves=op.waves[:2 if tier<=2 else 3])
    return op

def mission_for(op):
    if isinstance(op,Scenario):
        return ScenarioMission(op)
    return Annihilation() if op is OCEAN else Mission(op)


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
        self.raptor = op is RAPTOR
        if self.raptor:
            self.escort=STRANDED
            self.underway=False
            self.repaired=0.
            self.next_hint=30.
            self.initialized=False
            self.departed=None
            self.heal_due=0
            self.tender_lost=False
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
        if self.raptor and not self.initialized:
            ships=list(ships)
            carrier=next(s for s in ships if s.identity==n.ROMEO)
            carrier.hp=int(carrier.full*.55)
            self.initialized=True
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
            if state.identity==n.ROMEO and self.underway:
                return self.op.goal
            return self.escort
        return self.op.start if self.returning and not state.team else self.op.goal

    def support(self,fleet,dt):
        if self.raptor and self.heal_due:
            carrier=fleet.ships[n.ROMEO]
            if carrier.hp>0:
                carrier.hp=min(carrier.full,carrier.hp+self.heal_due)
                yield carrier
            self.heal_due=0
        for ship in n.Newport.support(self,fleet,dt):
            yield ship

    def rescue(self,roster,dt,events):
        tender,carrier=roster[n.REPAIR],roster[n.ROMEO]
        self.escort=carrier.position
        self.lost=carrier.hp<=0
        if tender.hp<=0:
            self.repair_center=None
            if not self.tender_lost:
                self.tender_lost=True
                events.append(dict(kind='newport',voice='repair',text='Repair ship sunk. Cover Raptor!'))
        if self.lost or self.underway:
            return
        nearby=any(not s.team and s.identity not in (n.ROMEO,n.REPAIR) and s.hp>0
                   and gap(s.position,self.escort)<=100. for s in roster.values())
        docked=tender.hp>0 and gap(tender.position,self.escort)<=100.
        # Friendly crews can take over if the tender sinks or runs aground.
        rate=1. if docked else .5 if nearby and (self.tender_lost or self.clock>=180.) else 0.
        old=self.repaired
        self.repaired=min(90.,old+dt*rate)
        self.heal_due+=int(carrier.full*.45*self.repaired/90.)-int(carrier.full*.45*old/90.)
        if self.repaired>=90.:
            self.underway=True
            self.departed=self.clock
            events.append(dict(kind='newport',voice='r15',text='Repairs complete. Escort Raptor east!'))
        elif self.clock>=self.next_hint or (not old and rate):
            self.next_hint=self.clock+30.
            text=('Raptor repairs: %d%%'%int(self.repaired*100/90.) if rate else
                  'Move within 3 km of Raptor to assist' if self.tender_lost or self.clock>=180.
                  else 'Protect the repair ship en route to Raptor')
            events.append(dict(kind='newport',text=text))
        else:
            return
        print('raptor time=%.1f tender_range=%.1f repair=%.1f hp=%d' %
              (self.clock,gap(tender.position,self.escort)*.03,self.repaired,carrier.hp))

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
                   RAPTOR:'Raptor disabled. Escort the repair ship to the carrier.',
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
            self.rescue(roster,self.clock-before,events)
            allies=[s for s in allies if s.identity!=n.ROMEO]
            lose=self.lost
            if self.underway and not lose and not self.tender_lost and before<self.departed+18<=self.clock:
                events.append(dict(kind='newport',voice='r19',text='Approach the repair ship for repairs'))
            win=self.underway and gap(self.escort,op.goal)<=110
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


class Annihilation(n.Newport):
    """Rotate three spawn areas, giving every reinforcement a unique identity."""
    op=OCEAN
    hide_enemy_roster=True
    success=False
    waves=9
    size=8
    def __init__(self):
        import random
        self.tactics_rng=random.Random()
        self.division={}
        Objectives.__init__(self,STANDARD,duration=self.op.DURATION)
        self.zones=[]
        self.repair_center=None
        self.lost=False
        self.wave=0
        self.sunk=0
        self.dead={}
        self.spawns={}
        self.next_at=0.
        self.pending=[]
        self.detached_at=None
        self.reinforcements={}
        self.announced=0

    def npc_goal(self,state):
        if state.identity==n.REPAIR:
            return self.op.start
        return self.op.start if state.team else self.op.goal

    def prepare_roster(self,bot,extras):
        # Vehicle.onEnterWorld needs an owner from the initial arena snapshot.
        # Room deltas alone do not register new players in the 1219756 client.
        hulls={e['id']:e['ship'] for e in extras if e['team']==1}
        hulls[2001]=bot
        entries=[]
        for wave in range(3,self.waves):
            for i in range(self.size):
                key=2001+wave*self.size+i
                source=2001+((wave+i)%3)*self.size+(i+wave//3)%self.size
                entry=dict(id=key,avatar=40+key-2025,account=-key,
                           name=':Ocean-%02d:'%(key-2000),team=1,ship=hulls[source])
                entries.append(entry)
                self.reinforcements[key]=entry
        return entries

    def deferred_vehicle(self,key):
        return key>=2001+self.size

    def deploy_wave(self,elapsed,ships):
        from ocean_tactics import assign
        if self.outcome or self.next_at is None or elapsed<self.next_at:
            return
        if self.wave>=3 and (self.detached_at is None or elapsed-self.detached_at<1.):
            return
        rows={s.identity:s for s in ships if s.team}
        if not self.spawns:
            assign([s for s in ships if not s.team],self.tactics_rng,
                   {key:member['role'] for key,member in self.division.items()})
            for key,s in rows.items():
                self.spawns[key]=(s.position,s.yaw)
                s.reserve=True
        first=2001+self.wave*self.size
        if first in rows:
            assign([rows[k] for k in range(first,first+self.size)],self.tactics_rng)
        for key in range(first,first+self.size):
            if key in rows:
                rows[key].reserve=False
            if self.wave:
                self.pending.append(key)
        self.wave+=1
        self.next_at=None

    def reinforce(self,duel):
        from arena_codec import message,select
        import struct
        out=[]
        if (self.wave>=3 and self.next_at is not None and self.detached_at is None
                and duel.clock>=self.next_at-1.):
            first=2001+self.wave*self.size
            out.append(select())
            for i in range(self.size):
                key=first+i
                old=key-3*self.size
                state=duel.fleet.ships[old]
                if old not in self.dead or state.hp:
                    raise ValueError('Cannot retire a living enemy')
                state.reserve=True
                for table in (duel.sight.wrecks,duel.sight.marker_retry,duel.sight.visible,
                              duel.sight.firing_until,duel.smoke.generators):
                    table.pop(old,None)
                out.append(message(18,struct.pack('<I',old)))
            self.detached_at=duel.clock
            print('annihilation retire before wave=%d first=%d' % (self.wave+1,first))
        if self.pending:
            arrivals=[]
            for key in self.pending:
                if key in self.reinforcements:
                    slot=2001+(key-2001)%(3*self.size)
                    duel.add_reinforcement(self.reinforcements[key],*self.spawns[slot])
                    arrivals.append(duel.fleet.ships[key])
                out.extend(duel.enter_reinforcement(key))
            if arrivals:
                from ocean_tactics import assign
                assign(arrivals,self.tactics_rng)
            self.pending=[]
            self.detached_at=None
        return out

    def tick(self,elapsed,ships):
        if self.outcome:
            return []
        from arena_fleet import WRECK_LIFETIME
        self.clock=min(self.duration,max(elapsed,self.clock))
        rows={s.identity:s for s in ships}
        self._teams.update((k,s.team) for k,s in rows.items())
        tender=rows[n.REPAIR]
        self.lost=tender.hp<=0
        self.repair_center=(tender.position[0],tender.position[2])
        enemies=0
        for key,s in rows.items():
            if s.team and not self.waiting(s):
                if s.hp>0:
                    enemies+=1
                elif key not in self.dead:
                    self.dead[key]=self.clock
                    self.sunk+=1
        events=[]
        if self.announced!=self.wave:
            self.announced=self.wave
            events.append(dict(kind='newport',text='Wave %d/%d - %s' % (
                self.wave,self.waves,('NW','North','NE')[(self.wave-1)%3])))
            print('annihilation wave=%d live=%d sunk=%d' % (self.wave,enemies,self.sunk))
        self.scores[:]=[int(999*self.sunk/(self.size*self.waves)),int(999*self.clock/self.duration)]
        if not any(not s.team and s.identity!=n.REPAIR and s.hp>0 for s in rows.values()):
            self._finish(1,'escort_lost')
        elif self.sunk==self.size*self.waves:
            self._finish(0,'all_waves_cleared')
        elif self.clock>=self.duration:
            self._finish(1,'time_limit')
        elif not enemies and self.next_at is None:
            first=2001+(self.wave-3)*self.size
            ready=[self.dead[k]+WRECK_LIFETIME+2. for k in range(first,first+self.size) if k in self.dead]
            self.next_at=max([self.clock+15.]+ready)
            events.append(dict(kind='newport',text='Wave clear. Next wave in %ds' % int(self.next_at-self.clock)))
        if self.outcome:
            self.scores[0 if self.outcome=='win' else 1]=WIN_SCORE
            events.append(dict(kind='newport',text='Mission '+self.outcome))
        return events
