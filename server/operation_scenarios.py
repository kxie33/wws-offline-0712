"""Server-side routes, convoy orders and mission triggers for the 1219756 fleet."""
import math
import os
import newport as n
from arena_objectives import Objectives, STANDARD, NEUTRAL, WIN_SCORE
from scenario_catalog import point

CARGO=(1009,1007)
CONVOYS=('aegis','arctic','narai')
LOW=('hive','swarm','trial')
LIBERTY=4291049456
RELIEF=((1010,4182685680,':Relief_New_Orleans:'),(1011,4181637104,':Relief_Baltimore:'))
VIP={'hermes':(4181669712,':Ruan:'),'pacific':(3720263664,':San_Diego:'),
     'hive':(4267685872,':Carrier:')}


def gap(a,b):
    return math.hypot(a[0]-b[0],a[2]-b[2])


def fitted_ship(sid):
    import port_arena,port_ships
    return port_arena.native_ship(dict(ships=[(sid,port_ships._unfitted(True))],
                                       crews=(0,[],({},{}))),sid)


def roster(op,tier,draw=None):
    import port_ships,arena_armor
    def replace(row,sid,name):
        ship=fitted_ship(sid)
        ship['escort_only']=True
        row.update(name=name,ship=ship)
    # Retain the native queue and the repair vessel. No tier lock on the player.
    level=min(5,max(3,tier)) if op.mode in LOW else max(tier,6)
    bot,extras,_=n.roster(level,[c for w in op.formations for c in w.ships],draw)
    for row in extras:
        k=row['id']
        if op.mode in CONVOYS and k in CARGO:
            name=':Transport_%d:'%(CARGO.index(k)+1)
            replace(row,LIBERTY,name)
            mesh=row['ship']['armor']['mesh']
            if not os.path.isfile(os.path.join(arena_armor.ROOT,'data','armor',mesh+'.armor')):
                # Some installs have only the Liberty visual. Use a complete auxiliary
                # hull rather than mixing its silhouette with the wrong hit boxes.
                replace(row,3439605008,name)
            # The repair tender uses the same auxiliary hull in some installs.
            # Disable weapons on the convoy's private loadouts only.
            row['ship'].update(transport=True,guns=None,tubes=[],secondaries=[],aa=[],
                               auras=[0.]*len(row['ship']['auras']),consumables={})
        elif k==1009 and op.mode in VIP:
            if draw:
                row['name']=VIP[op.mode][1]
                row['ship']['escort_only']=True
            else:
                replace(row,*VIP[op.mode])
        elif k==1009:
            if op.mode in LOW and not draw:
                replace(row,next(s for s,v in port_ships.SHIPS.items() if v['index']=='PASC024'),':Scout:')
            else:
                row['name']=':Vanguard:'
        elif k==1007 and op.mode=='hive':
            row['name']=':Flagship:'
        elif row['team']:
            group=op.groups[k-2001]
            w=op.formations[group]
            if w.role=='anchorage':
                row['ship']['anchored']=True
                side='West' if group==len(op.waves) else 'East'
                slot=k-2001-op.groups.index(group)
                row['name']=':%s_%s:'%(side,'CV' if not slot else 'Guard_%d'%slot)
            if w.role=='carrier' and row['ship']['species']=='AirCarrier':
                row['ship']['escort_only']=True
            if w.role=='runner' and row['ship']['species']=='Destroyer':
                row['name']=':Express_%02d:'%(k-2000)
    return bot,extras,None


def deploy(op,spec,sea,extras):
    x0,z0,x1,z1=spec['playBounds']
    used=[]
    def spawn(center):
        for r in range(0,281,40):
            for j in range(1 if not r else r//6):
                a=j*40./max(r,1)
                x,z=center[0]+r*math.cos(a),center[2]+r*math.sin(a)
                p=point(x,z)
                if (x0+26<x<x1-26 and z0+26<z<z1-26 and sea.water(p,18.) and
                        all(gap(p,q)>36. for q in used)):
                    used.append(p)
                    return p
        raise ValueError('No safe deployment near %s in %s'%(center,op.KEY))
    starts,angles=[],[]
    for team in (0,1):
        for i,row in enumerate([None]+[e for e in extras if e['team']==team]):
            center,aim=op.start,op.route[0]
            if team:
                w=op.formations[op.groups[i]]
                center=w.origin
                if w.role=='screen':
                    aim=op.start
                elif w.role=='anchorage':
                    slot=i-op.groups.index(op.groups[i])
                    if slot:
                        center=point(center[0]+(-65 if slot==1 else 65),center[2]-50)
                    aim=op.start
            elif row and row['id'] in CARGO and op.mode in ('aegis','arctic'):
                center=op.route[CARGO.index(row['id']) if op.mode=='arctic' else 0]
                aim=op.route[-1]
            elif row and row['id'] in CARGO and op.mode=='hive':
                # Use the two deep water channels. The carrier cannot turn in
                # the narrow channel directly north of the player's start.
                aim=op.route[1 if row['id']==1009 else 0]
                center=point(230 if row['id']==1009 else -220,-295 if getattr(op,'coastal',False) else -410)
            p=spawn(center)
            yaw=math.atan2(aim[0]-p[0],aim[2]-p[2])
            if row is None:
                starts.append(p)
                angles.append(yaw)
            else:
                row.update(position=p,yaw=yaw)
    return tuple(starts),tuple(angles)


class ScenarioMission(n.Newport):
    scripted=True
    success=False  # Newport's optional Romeo chase is not used here.
    def __init__(self,op,draw=None):
        self.op,self.mode_key=op,op.mode
        self.draw=draw
        self.coastal=getattr(op,'coastal',False)
        self.wave=-1
        self.due=self.launched=0.
        self.warning=self.cleared=None
        self.stage=0
        self.wait_until=None
        self.repair_center=None
        self.lost=False
        self.fleet={}
        self.orders=[]
        self.collected=set()
        self.delivered=set()
        self.escaped=set()
        self.holds=[0.]*len(op.route)
        self.occupied=set()
        self.wreck=None
        self.repaired=0.
        self.smoke_started=False
        self.positions={}
        self.reinforcements={}
        self.groups=dict((2001+i,g) for i,g in enumerate(op.groups))
        self.roles=dict((k,op.formations[g].role) for k,g in self.groups.items())
        self.anchorages={i:sorted(k for k,g in self.groups.items() if g==len(op.waves)+i-1)
                         for i in range(1,len(op.formations)-len(op.waves)+1)}
        self.leaders=[2001+op.groups.index(i) for i in range(len(op.waves))]
        self.runners=set(k for k,g in self.groups.items() if self.roles[k]=='runner'
                         and k-self.leaders[g]<2)
        self.vip=CARGO if op.mode in CONVOYS+('hive',) else (1009,) if op.mode in VIP else ()
        self.route=list(op.route)
        Objectives.__init__(self,STANDARD,duration=op.DURATION,layout=[
            dict(position=p,radius=105.,team=NEUTRAL,captureTime=30.) for p in self.route])
        for z in self.zones:
            z.income=z.payout=0
        self.mark()

    def prepare_roster(self,bot,extras):
        # Register owners in the original room snapshot. Their hulls, sensors
        # and batteries are created only after the beachhead has been saved.
        if self.mode_key!='cherry':
            return []
        avatar=max(e['avatar'] for e in extras)+1
        for i,(k,sid,name) in enumerate(RELIEF):
            if self.draw:
                sid=self.draw.pick('Cruiser',0)
                name=':Relief_%d:'%(i+1)
            self.reinforcements[k]=dict(id=k,avatar=avatar+i,account=-k,name=name,
                                        team=0,ship=fitted_ship(sid))
        return [self.reinforcements[k] for k in sorted(self.reinforcements)]

    def mark(self):
        for i,z in enumerate(self.zones):
            z.enabled=not self.wreck and (i==self.stage or self.mode_key=='hive')
            z.owner=0 if (i in self.occupied or (self.mode_key=='cherry' and i==0)) else NEUTRAL
            if i in self.anchorages:
                z.enabled=self.stage>0 and i not in self.occupied
                z.owner=0 if i in self.occupied else 1
            z.progress=min(1.,self.holds[i]/30.)
            z.invader=1-z.owner if z.owner in (0,1) else 0
            if not 0<self.holds[i]<30:
                z.invader=NEUTRAL
            z.time_left=30.-self.holds[i] if z.invader!=NEUTRAL else 0.

    def say(self,text,voice=None):
        self.orders.append(dict(kind='newport',text=text,voice=voice))

    def advance(self,text,voice=None):
        self.stage+=1
        self.say(text,voice)

    def alive(self,k):
        return k in self.fleet and self.fleet[k].hp>0

    def group_clear(self,index):
        return index<=self.wave and not any(self.alive(k) for k,g in self.groups.items() if g==index)

    def deploy_wave(self,elapsed,ships):
        self.fleet={s.identity:s for s in ships}
        if not self.positions:
            self.positions={k:s.position for k,s in self.fleet.items()}
        # Bring forward the next group after a clear, but leave a recovery interval.
        # Regular fronts can delay 75 s. Coastal groups must fit the active cap.
        i=self.wave+1
        if i<len(self.op.waves):
            w=self.op.waves[i]
            active=sum(g<i and self.alive(k) for k,g in self.groups.items())
            if i and self.warning!=i:
                # Avoid piling the pursuit onto the convoy's own guards. A
                # struggling team gets up to ten minutes to recover the ships.
                if self.mode_key=='aegis' and i==2 and not self.stage:
                    self.due=max(self.due,min(625.,elapsed+30.))
                if self.mode_key=='hermes' and i==4 and self.stage:
                    self.due=min(self.due,max(self.launched+85.,self.wait_until+110.))
                if not active and self.cleared is None:
                    self.cleared=elapsed
                if self.cleared is not None:
                    self.due=min(self.due,max(self.launched+(55. if self.coastal else 85.),
                                               self.cleared+30.))
                elif self.coastal and active+len(w.ships)>6:
                    # Keep the 25 s warning reliable even when a wave is held.
                    self.due=max(self.due,elapsed+26.)
                elif active>=6 and self.due-elapsed<=25. and w.at<=self.due<w.at+75.:
                    self.due=min(w.at+75.,self.due+30.)
                if elapsed>=self.due-25. and elapsed<self.due:
                    self.warning=i
                    x,_,z=w.origin
                    self.say('Wave %d from %s%s in %ds'%(i+1,'N' if z>0 else 'S',
                              'E' if x>0 else 'W',int(math.ceil(self.due-elapsed))))
            if elapsed>=self.due:
                self.wave,self.launched,self.cleared=i,elapsed,None
                cue={0:'aegis_convoy',1:'aegis_wave'}.get(i) if self.mode_key=='aegis' else None
                self.say('Wave %d/%d - %s'%(i+1,len(self.op.waves),w.role),cue)
                if i+1<len(self.op.waves):
                    self.due=max(elapsed+(55. if self.coastal else 85.),self.op.waves[i+1].at)
                if i==0 and self.mode_key=='swarm':
                    s=self.fleet[2001]
                    s.hp=int(s.full*.55)
        for k,s in self.fleet.items():
            group=self.groups.get(k,-1)
            s.reserve=self.wave<group<len(self.op.waves)
            if self.roles.get(k)=='anchorage':
                # One active air wing at a time. All moored ships are already
                # present, targetable and capable of self-defense from t=0.
                s.deck_held=group!=len(self.op.waves)+self.stage-1
            if self.mode_key=='aegis' and k in CARGO:
                s.detained=not self.stage

    def relief_position(self,duel,k):
        # Prefer the western approach, slide south if the player occupies it.
        # If every spot is blocked, wait and try again on the next tick.
        sea=duel.player.terrain
        west,south,east,north=duel.player.bounds
        for x in (-500,-435,-565,-370):
            for z in (-220,-285,-155,-350,-415):
                p=point(x,z)
                if (west+30<x<east-30 and south+30<z<north-30 and sea.water(p,22.)
                        and all(gap(p,s.position)>=55. for s in duel.fleet.living())):
                    return p

    def reinforce(self,duel):
        # Swarm opens with the crippled ship already under a destroyer's smoke.
        if self.mode_key=='swarm' and not self.smoke_started:
            self.smoke_started=True
            smoke=next((s.smoke_ai for s in self.fleet.values() if s.team and s.smoke_ai),None)
            if smoke:
                duel.smoke.start(2001,duel.clock,self.fleet[2001].position,dict(smoke.spec,workTime=10.))
        out=[]
        if self.stage and self.reinforcements and not self.outcome:
            for k,entry in sorted(self.reinforcements.items()):
                if k in duel.fleet.ships:
                    continue
                p=self.relief_position(duel,k)
                if p is None:
                    break
                aim=self.route[self.stage]
                duel.add_reinforcement(entry,p,math.atan2(aim[0]-p[0],aim[2]-p[2]))
                self.fleet[k]=duel.fleet.ships[k]
                out.extend(duel.enter_reinforcement(k))
            if out:
                self.say('Allied cruiser support arriving from the west.')
        return out

    def support(self,fleet,dt):
        if self.mode_key=='hermes' and self.wait_until is not None and not self.stage:
            ruan=fleet.ships[1009]
            if 0<ruan.hp<ruan.full:
                self.repaired+=min(2.,dt)*ruan.full*.005
                amount=int(self.repaired)
                self.repaired-=amount
                if amount:
                    ruan.hp=min(ruan.full,ruan.hp+amount)
                    yield ruan
        for s in n.Newport.support(self,fleet,dt):
            yield s

    def stopped(self,s):
        k=s.identity
        if k in self.escaped or k in self.delivered:
            return True
        if k in CARGO:
            if self.mode_key=='aegis':
                return not self.stage
            if self.mode_key=='arctic':
                return k not in self.collected
        return self.mode_key=='hermes' and k==1009 and self.wait_until is not None and self.stage==0

    def priority(self,s,known):
        if s.team:
            if self.roles[s.identity] not in ('pursue','intercept'):
                return None
            targets=[v for v in known if v.identity in self.vip and not self.stopped(v)]
        else:
            targets=[v for v in known if v.identity in self.runners and v.identity not in self.escaped]
            if not targets and self.vip:
                targets=[v for v in known if any(self.alive(k) and
                         gap(v.position,self.fleet[k].position)<165. for k in self.vip)]
        return min(targets,key=lambda v:gap(s.position,v.position)) if targets else None

    def npc_goal(self,s):
        k,m=s.identity,self.mode_key
        objective=self.route[self.stage]
        escorts=[self.fleet[j] for j in self.vip if self.alive(j) and not self.stopped(self.fleet[j])]
        if self.stopped(s):
            return s.position
        if m=='hive':
            objective=self.route[0 if k==1007 else 1 if k==1009 else k%2]
        if s.team:
            role=self.roles[k]
            if role=='anchorage':
                return s.position
            if role=='guard':
                return self.positions[k]
            if role=='runner':
                return self.route[0]
            if role=='carrier':
                return self.route[-1]
            if role=='intercept':
                return self.route[-1]
            if role=='pursue' and escorts:
                return escorts[k%len(escorts)].position
            if role=='screen':
                return point((self.op.start[0]+objective[0])/2.,(self.op.start[2]+objective[2])/2.)
            return objective
        if k in self.reinforcements:
            targets=[self.fleet[j] for j in self.anchorages[self.stage] if self.alive(j)]
            if targets:
                target=min(targets,key=lambda ship:gap(ship.position,s.position))
                return point(target.position[0]+(-75. if k%2 else 75.),target.position[2]-140.)
        if k in self.vip:
            if m=='arctic':
                return self.route[-1]
            if m=='pacific':
                return point((objective[0]*4+self.op.start[0])/5.,(objective[2]*4+self.op.start[2])/5.)
            return objective
        if m=='tokyo':
            if not self.stage:
                return point(self.route[0][0]-75.*(k%4),self.route[0][2]+150.)
        if m=='trial' and len(self.op.waves)==4 and self.wave>=2:
            objective=self.route[1]
        if escorts and (k==n.REPAIR or (k in (1002,1003) and m!='hive')):
            objective=escorts[k%len(escorts)].position
        elif m in ('trial','swarm','tokyo','narai','aegis','cherry','pacific') and k in (1004,1005):
            # A search pair closes on the contact front even if the player is sunk.
            threats=[v for j,v in self.fleet.items() if v.team and v.hp>0 and not self.waiting(v)
                     and j not in self.escaped]
            if threats:
                return min(threats,key=lambda v:gap(v.position,objective)).position
        angle=k*2.4
        radius=48. if k!=n.REPAIR else 32.
        return point(objective[0]+radius*math.cos(angle),objective[2]+radius*math.sin(angle))

    def throttle(self,s):
        if s.identity in self.vip:
            return .70 if self.mode_key in ('narai','hermes','hive') else .9
        if s.identity in self.runners:
            return .85
        if s.team and self.roles[s.identity]=='guard':
            return .55
        return .93

    def near(self,k,i):
        return self.alive(k) and gap(self.fleet[k].position,self.route[i])<=self.zones[i].radius

    def capture(self,i,dt,clear=True):
        ours=any(self.near(k,i) for k in self.fighters)
        theirs=any(self.near(k,i) for k in self.active)
        self.zones[i].contested=ours and theirs
        if clear and ours and not theirs:
            self.holds[i]+=dt
        if self.holds[i]>=30.:
            self.occupied.add(i)
            return True
        return False

    def convoy(self):
        m=self.mode_key
        live=[k for k in CARGO if self.alive(k)]
        if not live:
            return 'loss'
        if m=='arctic':
            for i,k in enumerate(CARGO):
                if k not in self.collected and any(self.near(j,i) for j in self.fighters):
                    self.collected.add(k)
                    self.say('Search sector %d secured.'%(i+1))
            self.stage=next((i for i,k in enumerate(CARGO) if k not in self.collected),2)
        elif not self.stage:
            if m=='aegis' and self.group_clear(0) and self.group_clear(1):
                self.advance('Convoy released. Guard the northeast route.','aegis_guard')
            elif m=='narai' and any(self.near(k,0) for k in live):
                self.advance('Landing fleet en route. Clear the harbor.')
        if self.stage==len(self.route)-1:
            first=not self.delivered
            self.delivered.update(k for k in live if self.near(k,self.stage))
            if self.delivered and (m!='narai' or not self.remaining):
                return 'win'
            if m=='narai' and first and self.delivered:
                self.say('Transports in port. Clear the remaining ships.','narai_port')

    def escort(self,dt):
        if any(not self.alive(k) for k in self.vip):
            return 'loss'
        if self.mode_key=='hermes':
            if self.stage==0:
                if self.wait_until is None and self.near(1009,0):
                    self.wait_until=self.clock+50.
                    self.say('Ruan repairing for 50 seconds. Cover both flanks.')
                if self.wait_until is not None and self.clock>=self.wait_until:
                    self.advance('Ruan underway. Escort her northwest.')
            elif self.near(1009,1) and self.wave==len(self.op.waves)-1:
                return 'win'
        elif self.mode_key=='hive':
            for i,k in enumerate((1007,1009)):
                if i not in self.occupied and self.near(k,i):
                    self.occupied.add(i)
                    self.say('Sector %d secured. Hold both positions.'%(i+1))
                if i in self.occupied:
                    if self.overrun(i,dt):
                        return 'loss'
            if len(self.occupied)==2 and not self.remaining:
                return 'win'
        elif self.capture(self.stage,dt,self.group_clear(2*self.stage)):
            if self.stage==2:
                return 'win'
            self.advance('Outpost secured. Move to the next sector.')

    def overrun(self,i,dt):
        defenders=self.fighters+list(self.vip)
        if any(self.near(k,i) for k in self.active) and not any(self.near(k,i) for k in defenders):
            self.holds[i]+=dt
        else:
            self.holds[i]=max(0.,self.holds[i]-dt)
        if self.holds[i]>=30.:
            self.say('Sector lost.')
            return True
        return False

    def intercept(self):
        for k in self.runners.intersection(self.active):
            if k not in self.escaped and self.near(k,0):
                self.escaped.add(k)
                self.say('Deliveries: %d/3'%len(self.escaped))
        if len(self.escaped)>=3:
            return 'loss'
        if not self.stage and all(not self.alive(k) or k in self.escaped for k in self.runners):
            self.advance('Transport run stopped. Sink the enemy flagship.')
        if self.stage and not self.alive(self.leaders[-1]):
            return 'win'

    def native_state(self):
        state=n.Newport.native_state(self)
        if self.wreck:
            from arena_objectives import _native_ring, ACTIVE_RING, RESOURCE_ZONE
            state['interactiveZones'].append(_native_ring('trial_wreck',self.wreck[::2],
                                                         105.,ACTIVE_RING,RESOURCE_ZONE))
        return state

    def trial(self,dt):
        if len(self.leaders)==2:
            if not self.remaining:
                return 'win'
        elif len(self.leaders)==3:
            if not self.alive(self.leaders[2]):
                if not self.wreck:
                    self.wreck=self.fleet[self.leaders[2]].position
                    self.route[0]=self.wreck
                    self.say('Battleship sunk. Secure the wreck for 30 seconds.')
                if self.capture(0,dt):
                    return 'win'
        else:
            if self.wave>=2 and not self.stage:
                self.advance('Intercept the transports and sink the carrier.')
            if self.group_clear(3):
                return 'win'

    def cherry(self,dt):
        if not self.stage:
            if self.overrun(0,dt):
                return 'loss'
            if not (self.group_clear(0) and self.group_clear(1)):
                return
            self.holds[0]=0.
            self.advance('Beachhead safe. Destroy both carrier groups. No capture required.')
            if self.wave==1 and self.warning!=2:
                self.due=min(self.due,self.clock+120.)
        # Allow either attack order and count early kills. Reinforcements
        # outside the two anchored groups are not part of the main objective.
        for i,keys in sorted(self.anchorages.items()):
            if i not in self.occupied and not any(self.alive(k) for k in keys):
                self.occupied.add(i)
                self.say('%s carrier group destroyed.'%('West' if i==1 else 'East'))
        pending=sorted(set(self.anchorages)-self.occupied)
        if not pending:
            return 'win'
        self.stage=pending[0]

    def resolve(self,dt):
        m=self.mode_key
        if not self.fighters:
            return 'loss'
        if m in CONVOYS:
            return self.convoy()
        if m in VIP:
            return self.escort(dt)
        if m=='tokyo':
            return self.intercept()
        if m=='trial':
            return self.trial(dt)
        if m=='cherry':
            return self.cherry(dt)
        if not self.stage:
            if not self.alive(2001):
                self.advance('Damaged battleship sunk. Secure both sectors.')
        else:
            guard=self.stage+1
            if self.capture(self.stage,dt,self.group_clear(guard)):
                if self.stage==2:
                    return 'win'
                self.advance('Western sector secured. Push east.')

    def tick(self,elapsed,ships):
        if self.outcome:
            return []
        before=self.clock
        self.clock=min(self.duration,max(elapsed,before))
        self.fleet={s.identity:s for s in ships}
        self._teams.update((k,s.team) for k,s in self.fleet.items())
        self.orders.extend(self._defense_events(self.fleet))
        self.lost=not self.alive(n.REPAIR)
        if not self.lost:
            self.repair_center=self.fleet[n.REPAIR].position[::2]
        self.fighters=[k for k,s in self.fleet.items() if not s.team and s.hp>0
                       and k!=n.REPAIR and k not in self.vip]
        self.remaining=[k for k in self.groups if self.alive(k)]
        self.active=[k for k in self.remaining if not self.waiting(self.fleet[k])]
        result=self.resolve(min(2.,self.clock-before))
        self.mark()
        self.scores[:]=[int(999*(1.-len(self.remaining)/float(self.op.ENEMIES))),
                        int(999*self.clock/self.duration)]
        if result=='win':
            self._finish(0,'objective_complete')
            self.scores[0]=WIN_SCORE
        elif result=='loss' or self.clock>=self.duration:
            self._finish(1,'objective_lost')
            self.scores[1]=WIN_SCORE
        if self.outcome:
            cue='narai_win' if self.mode_key=='narai' and self.outcome=='win' else None
            self.say('Mission '+self.outcome,cue)
        events,self.orders=self.orders,[]
        return events
