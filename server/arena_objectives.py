"""Offline 12v12 objectives on a symmetric Ocean layout.

The public Random Battle rules supply the timing and scoring. Arms Race
uses its later Random Battle rules because 1219756 has no scenario enum for
that mode. Ocean positions and the radius shrink curve are local choices.
The host supplies ship state and applies any bonuses. The navigation is a
local bot policy, using public objectives and each ship's own position.
"""
import math
import pickle
import random
from collections import Counter, defaultdict
from arena_effects import PLAYER


STANDARD, DOMINATION, ARMS_RACE = 'standard', 'domination', 'arms_race'
WIN_SCORE = 1000
NEUTRAL = -1
RANDOM_KILL_SCORE = {'Destroyer':(30,45), 'Cruiser':(35,50),
                     'Battleship':(40,60), 'AirCarrier':(45,65)}
BUFFS = ('recovery','reload','damage','health')
CAPTURE_RIBBON = 'RIBBON_BASE_CAPTURE'
ASSIST_RIBBON = 'RIBBON_BASE_CAPTURE_ASSIST'
DEFENSE_RIBBON = 'RIBBON_BASE_DEFENSE'
NEUTRAL_RING, ACTIVE_RING = 1, 3
RESOURCE_ZONE, FEL_ZONE = 1, 4


def _distance_squared(position,ship):
    return (position[0]-ship.position[0])**2+(position[1]-ship.position[2])**2


def _by_team(position,radius,ships):
    sides = ([],[])
    for ship in ships:
        if _distance_squared(position,ship)<=radius*radius:
            sides[ship.team].append(ship)
    return sides


def _station(position,radius,slot,team):
    angle = 2.*math.pi*(slot%12)/12.
    x,z = position
    side = 1-2*team
    return (x+radius*.55*math.cos(angle),0.,z+radius*(side*.24+.40*math.sin(angle)))


def _slot(identity):
    return (identity-1)%1000


def _native_ring(name,position,radius,state,kind):
    return dict(name=name,radius=radius,team0State=state,team1State=state,type=kind,
                ownerId=0,position=position,remainAfterOwnerDeath=True,
                info=pickle.dumps({},2),resources=[])


class CaptureZone(object):
    def __init__(self,identity,position,radius,owner,kind,capture_time,period,income,opens=0.):
        self.identity,self.position,self.radius = identity,position,radius
        self.initial_radius = radius
        self.owner,self.kind,self.opens = owner,kind,opens
        self.capture_time,self.period,self.income = capture_time,period,income
        self.progress,self.time_left,self.income_time = 0.,0.,0.
        self.contributions = {}
        self.invader,self.contested,self.enabled = NEUTRAL,False,not opens
        self.payout = 1000 if kind==5 else 3 if kind==1 else 0

    def tick(self,previous,now,ships):
        if now<self.opens:
            return 0,None
        self.enabled = True
        if self.kind==3:
            self.radius = max(55.,self.initial_radius-(now-self.opens)*.25)
        delta = now-max(previous,self.opens)
        sides = _by_team(self.position,self.radius,ships)
        self.contested = bool(sides[0] and sides[1])
        if self.owner!=NEUTRAL:
            self.invader = 1-self.owner if sides[1-self.owner] else NEUTRAL
        elif not self.contested:
            self.invader = 0 if sides[0] else 1 if sides[1] else NEUTRAL
        capturers = [s.identity for s in sides[self.invader]] if self.invader!=NEUTRAL else []
        self.contributions = {identity:self.contributions.get(identity,0.) for identity in capturers}
        points,effect = 0,None
        earned = sum(self.contributions.itervalues())
        rate = 1.5 if len(capturers)>1 and self.kind!=3 else 1.
        if capturers and not self.contested:
            needed = max(0.,self.capture_time-earned)/rate
            share = min(delta,needed)*rate/len(capturers)
            for identity in capturers:
                self.contributions[identity] += share
            earned += share*len(capturers)
            if delta>=needed:
                self.owner,self.invader = self.invader,NEUTRAL
                effect = dict(kind='capture',zone=self.identity,team=self.owner,
                              time=now-delta+needed,contributors=dict(self.contributions))
                self.contributions.clear()
                self.income_time,earned = 0.,0.
                delta -= needed
                points = self.payout
        self.progress = min(1.,earned/self.capture_time)
        self.time_left = (self.capture_time-earned)/rate if capturers and not effect else 0.
        if self.owner!=NEUTRAL and self.invader==NEUTRAL:
            self.income_time += delta
            ticks = int((self.income_time+1e-9)/self.period)
            self.income_time -= ticks*self.period
            points += ticks*self.income
        return points,effect

    def snapshot(self):
        return dict(id=self.identity,position=self.position,radius=self.radius,owner=self.owner,
                    invader=self.invader,progress=self.progress,time_left=self.time_left,
                    contested=self.contested,enabled=self.enabled,control_type=self.kind)


class Objectives(object):
    def __init__(self,mode,seed=0,duration=1200.,layout=None,pickup_pairs=None,center=None,score_only=False):
        self.mode,self.duration,self.clock = mode,float(duration),0.
        self.outcome,self.reason = None,None
        self.scores = [300,300]
        self._hp,self._sunk,self._damaged = {},set(),defaultdict(list)
        self._lanes,self._teams,self._stations = {},{},{}
        self.patrols,self._runners,self._wave = {},{},None
        self._player_stats,self._team_stats = defaultdict(Counter),[Counter(),Counter()]
        self._standard_reserves = [None,None]
        self.buffs,self.rewards = [Counter(),Counter()],Counter()
        self._pickups = []
        if mode==STANDARD:
            self.zones = [CaptureZone(team,(0.,340.*(1-2*team)),113.,team,5,180.,6.,2)
                          for team in (0,1)]
        elif mode==DOMINATION:
            self.zones = [CaptureZone(index,(x,0.),108.,NEUTRAL,1,60.,5.,3)
                          for index,x in enumerate((-335.,0.,335.))]
        elif mode==ARMS_RACE:
            position,radius = center or ((0.,0.),160.)
            self.zones = [CaptureZone(0,position,radius,NEUTRAL,3,120.,2.,10,opens=480.)]
            self.scores[:] = [500,500]
            self._schedule_pickups(seed,pickup_pairs)
        else:
            raise ValueError('Unknown battle objective mode '+str(mode))
        if layout and mode in (STANDARD,DOMINATION):
            base = mode==STANDARD
            self.zones = [CaptureZone(i,(row['position'][0],row['position'][2]),row['radius'],
                                      row['team'],5 if base else 1,
                                      row['captureTime'] or (180. if base else 60.),
                                      6. if base else 5.,2 if base else 3)
                          for i,row in enumerate(layout)]

        self.score_only=score_only
        if score_only and mode==STANDARD:
            # Captured bases transfer recurring income; no instant 1000-point payout.
            for zone in self.zones:
                zone.payout=0

    def _schedule_pickups(self,seed,layout):
        rng = random.Random(seed)
        local = [(165,220),(225,100),(355,145),(435,75),(190,95),(300,205),(400,160),(275,70)]
        pairs = list(layout) if layout else [((x,z),(-x,-z),47.) for x,z in local]
        rng.shuffle(pairs)
        kinds = list(BUFFS)*2
        rng.shuffle(kinds)
        if len(pairs)<len(kinds):
            raise ValueError('Insufficient Arms Race pickup pairs')
        for wave,((first,second,radius),kind) in enumerate(zip(pairs,kinds)):
            for x,z in (first,second):
                spawn = wave*120.
                self._pickups.append(dict(id=len(self._pickups),position=(float(x),float(z)),
                    radius=radius,spawn=spawn,opens=spawn+120.,expires=self.duration,buff=kind))

    def plan_lanes(self,alive):
        """Assign once on spawn or when a public pickup wave changes."""
        if self.mode==DOMINATION:
            for team in (0,1):
                fleet = [s for s in alive if s.team==team and s.identity!=PLAYER]
                # Fill the closest approaches first. A soft limit preserves
                # nearby alternatives on maps with uneven spawn groups.
                load = Counter()
                for s in sorted(fleet,key=lambda s:(
                        min(_distance_squared(z.position,s) for z in self.zones),s.identity)):
                    z = min(self.zones,key=lambda z:(
                        math.sqrt(_distance_squared(z.position,s))+load[z]*50.,z.identity))
                    self._lanes[s.identity] = z
                    load[z] += 1
        elif self.mode==ARMS_RACE:
            pickups = list(self._visible_pickups())
            wave = (tuple((p['id'],p['opens']<=self.clock) for p in pickups),
                    self.clock>=self.zones[0].opens,len(alive))
            if wave==self._wave:
                return
            self._wave,self._runners = wave,{}
            for team in (0,1):
                fleet = [s for s in alive if s.team==team and s.identity!=PLAYER and
                         (not wave[1] or _slot(s.identity)%3==1)]
                load = Counter()
                while fleet and pickups:
                    _,identity,index,ship,pickup = min(
                        (math.sqrt(_distance_squared(p['position'],s))+
                         min(160.,max(0.,p['opens']-self.clock)*2.)+load[p['id']]*95.,
                         s.identity,p['id'],s,p) for s in fleet for p in pickups)
                    self._runners[identity] = pickup,load[index]
                    load[index] += 1
                    fleet.remove(ship)

    def npc_goal(self,ship):
        """Return an objective station in world coordinates for a living bot."""
        self.patrols.pop(ship.identity,None)
        if self.outcome or ship.hp<=0:
            return None
        slot = _slot(ship.identity)
        team = ship.team
        if self.mode==STANDARD:
            home,away = self.zones[team],self.zones[1-team]
            defend = slot%4==1 or (slot%4==2 and home.invader!=NEUTRAL and
                                   _distance_squared(home.position,ship)<=250.**2)
            if ship.identity==self._standard_reserves[team] and home.invader==NEUTRAL:
                defend = False
            zone = home if defend and not self.score_only else away
        elif self.mode==DOMINATION:
            zone = self._lanes.get(ship.identity)
            if zone is None:
                zone = min(self.zones,key=lambda z:(_distance_squared(z.position,ship),z.identity))
                self._lanes[ship.identity] = zone
            if zone.owner==team and not zone.contested and slot%2:
                candidates = [z for z in self.zones if z.owner!=team or z.contested]
                if candidates:
                    zone = min(candidates,key=lambda z:(_distance_squared(z.position,ship),z.identity))
        else:
            zone = self.zones[0]
            if not zone.enabled or slot%3==1:
                pickups = list(self._visible_pickups())
                if pickups:
                    route = self._runners.get(ship.identity)
                    if route and route[0] in pickups:
                        pickup,rank = route
                        # Two runners enter the circle. Their escorts cover
                        # separate approaches instead of crowding the pickup.
                        radius = pickup['radius']
                        goal = self._water_station(ship,pickup['position'],radius,slot,team)
                        if rank>=2:
                            outer = max(92.,radius+42.)+24.*((rank-2)//2)
                            self.patrols[ship.identity] = pickup['position'],outer
                        return goal
                    def pickup_cost(row):
                        wait = max(0.,row['opens']-self.clock)
                        return math.sqrt(_distance_squared(row['position'],ship))+min(160.,wait*2.)
                    pickup = min(pickups,key=pickup_cost)
                    return self._water_station(ship,pickup['position'],pickup['radius'],slot,team)
            if not zone.enabled:
                return None
        return self._water_station(ship,zone.position,zone.radius,slot,team)

    def _water_station(self,ship,position,radius,slot,team):
        self.patrols[ship.identity] = (position,radius)
        goal = _station(position,radius,slot,team)
        terrain = getattr(ship,'terrain',None)
        if terrain is None:
            return goal
        key = (ship.identity,position,int(radius))
        if key not in self._stations:
            self._stations[key] = terrain.nearest_water(goal,clearance=11.,bounds=ship.bounds,
                max_distance=radius,within=position+(radius-12.,))
        return self._stations[key]

    def _assign_standard_reserves(self,alive):
        # Release one defender once every attacker on that side is gone.
        # Keep the assignment while its ship lives to avoid repeated U-turns.
        for team in (0,1):
            bots = [ship for ship in alive if ship.team==team and ship.identity!=PLAYER]
            if any(ship.identity==self._standard_reserves[team] for ship in bots):
                continue
            if bots and all(_slot(ship.identity)%4==1 for ship in bots):
                target = self.zones[1-team].position
                lead = min(bots,key=lambda ship:(_distance_squared(target,ship),ship.identity))
                self._standard_reserves[team] = lead.identity

    def on_damage(self,identity,attacker=None,count=1):
        """Record actual hits before tick, even if healing hides the HP drop."""
        self._damaged[identity].extend([attacker]*count)

    def _defense_events(self,roster):
        events = []
        for zone in self.zones:
            for target,hits in self._damaged.items():
                ship = roster.get(target)
                if not ship or not zone.contributions.get(target) or _distance_squared(zone.position,ship)>zone.radius**2:
                    continue
                for attacker in hits:
                    zone.contributions[target] *= .5
                    points = 100.*zone.contributions[target]/zone.capture_time
                    team = self._teams.get(attacker)
                    if team is None or team==ship.team or points<=0.:
                        continue
                    stats = self._player_stats[attacker]
                    stats['dropped_capture_points'] += points
                    self._team_stats[team]['dropped_capture_points'] += points
                    ribbon = points>=5.-1e-9
                    stats[DEFENSE_RIBBON] += int(ribbon)
                    events.append(dict(kind='defense',zone=zone.identity,ship=attacker,target=target,
                                       team=team,points=points,ribbon=ribbon))
        self._damaged.clear()
        return events

    def _capture_stats(self,zone,event):
        event['ribbons'] = {}
        for identity,earned in event['contributors'].items():
            if earned<=0.:
                continue
            points = 100.*earned/zone.capture_time
            stats = self._player_stats[identity]
            stats['capture_points'] += points
            ribbon = CAPTURE_RIBBON if points>=80.-1e-9 else ASSIST_RIBBON
            stats[ribbon] += 1
            event['ribbons'][identity] = ribbon
        self._team_stats[event['team']]['capture_points'] += 100.

    def player_stats(self,identity):
        """Native result fields, with each completed capture worth 100 points."""
        stats = self._player_stats.get(identity,Counter())
        team = self._teams.get(identity)
        team_stats = self._team_stats[team] if team is not None else Counter()
        captured = int(round(stats['capture_points']))
        defended = int(round(stats['dropped_capture_points']))
        return dict(capture_points=captured,dropped_capture_points=defended,
                    cp_capture_points=captured,cp_dropped_points=defended,
                    team_captured_points=int(round(team_stats['capture_points'])),
                    team_dropped_points=int(round(team_stats['dropped_capture_points'])),
                    RIBBON_BASE_CAPTURE=stats[CAPTURE_RIBBON],
                    RIBBON_BASE_CAPTURE_ASSIST=stats[ASSIST_RIBBON],RIBBON_BASE_DEFENSE=stats[DEFENSE_RIBBON])

    def _visible_pickups(self):
        return (p for p in self._pickups if 'claimed' not in p and p['spawn']<=self.clock<p['expires'])

    def _pickup_events(self,alive):
        events = []
        for pickup in self._visible_pickups():
            if self.clock<pickup['opens']:
                continue
            sides = _by_team(pickup['position'],pickup['radius'],alive)
            if len(sides[0])==len(sides[1]):
                continue
            team = int(len(sides[1])>len(sides[0]))
            collector = min(sides[team],key=lambda s:(_distance_squared(pickup['position'],s),s.identity))
            kind = pickup['buff']
            self.buffs[team][kind] = min(3,self.buffs[team][kind]+1)
            self.rewards[collector.identity] += 1
            self.scores[team] += 20
            self.scores[1-team] -= 20
            pickup['claimed'] = team
            events.append(dict(kind='pickup',pickup=pickup['id'],team=team,buff=kind,
                               collector=collector.identity,level=self.buffs[team][kind]))
        return events

    def bonuses(self,team,species):
        """Current additive team levels expressed as multipliers or HP rates."""
        levels = self.buffs[team]
        recover = {'Destroyer':.0004,'Cruiser':.0003,'Battleship':.0002}.get(species,0.)
        health = {'Destroyer':.10,'Cruiser':.075,'Battleship':.05}.get(species,0.)
        return dict(damage=1.+.10*levels['damage'],reload=1.-.10*levels['reload'],
                    max_hp=1.+health*levels['health'],heal_per_second=recover*levels['recovery'],
                    aircraft_max_hp=1.+.17*levels['health'],aircraft_heal_per_second=.00125*levels['recovery'])

    def _finish(self,team,reason):
        self.outcome = 'draw' if team==NEUTRAL else 'win' if team==0 else 'loss'
        self.reason = reason

    def tick(self,elapsed,ships):
        """Advance against a sample of the complete roster, including sunk ships."""
        if self.outcome:
            return []
        if math.isnan(elapsed) or math.isinf(elapsed) or elapsed<self.clock:
            raise ValueError('Objective time must be finite and monotonic')
        previous,self.clock = self.clock,min(elapsed,self.duration)
        roster = {s.identity:s for s in ships}
        alive = [s for s in roster.values() if s.hp>0]
        if self.mode==STANDARD and not self.score_only:
            self._assign_standard_reserves(alive)
        elif self.mode==ARMS_RACE:
            self.plan_lanes(alive)
        surviving = {s.team for s in alive}
        events = []
        for ship in roster.values():
            self._teams[ship.identity] = ship.team
            if ship.identity not in self._damaged and ship.hp<self._hp.get(ship.identity,ship.hp):
                self.on_damage(ship.identity)
            self._hp[ship.identity] = ship.hp
            if ship.hp<=0 and ship.identity not in self._sunk:
                self._sunk.add(ship.identity)
                if surviving:
                    species = getattr(ship,'species',getattr(ship,'ship',{}).get('species'))
                    if self.mode==ARMS_RACE:
                        bonus,loss = (45,75) if species=='AirCarrier' else (30,50)
                    else:
                        bonus,loss = RANDOM_KILL_SCORE.get(species,(35,50))
                    self.scores[1-ship.team] += bonus
                    self.scores[ship.team] -= loss
                events.append(dict(kind='sunk',ship=ship.identity,team=ship.team))
        events.extend(self._defense_events(roster))
        if len(surviving)<2:
            self._finish(next(iter(surviving),NEUTRAL),'elimination')
        else:
            for zone in self.zones:
                points,event = zone.tick(previous,self.clock,alive)
                if points:
                    self.scores[zone.owner] += points
                if event:
                    self._capture_stats(zone,event)
                    events.append(event)
            if self.mode==ARMS_RACE:
                events.extend(self._pickup_events(alive))
            elif self.mode==STANDARD and not self.score_only:
                caps = sorted((e['time'],e['team']) for e in events if e['kind']=='capture')
                if caps:
                    winner = NEUTRAL if len(caps)>1 and abs(caps[0][0]-caps[1][0])<1e-8 else caps[0][1]
                    self._finish(winner,'base_capture')
            a,b = self.scores
            score_end=max(a,b)>=WIN_SCORE or (not self.score_only and min(a,b)<=0)
            if not self.outcome and (score_end or self.clock==self.duration):
                winner = NEUTRAL if a==b else int(b>a)
                self._finish(winner,'score' if score_end else 'time')
        self.scores[:] = [max(0,min(WIN_SCORE,score)) for score in self.scores]
        return events

    def snapshot(self):
        pickups = [dict(row,active=row['opens']<=self.clock) for row in self._visible_pickups()]
        return dict(mode=self.mode,time=self.clock,duration=self.duration,scores=tuple(self.scores),
                    outcome=self.outcome,reason=self.reason,zones=[zone.snapshot() for zone in self.zones],
                    pickups=pickups,buffs=tuple(dict(buffs) for buffs in self.buffs),rewards=dict(self.rewards))

    def native_state(self):
        points = [dict(position=zone.position,radius=zone.radius,buoy_modelID=0,nextControlPoint=-1,
                       controlPointType=zone.kind,timerName='',teamId=zone.owner,
                       progress=[zone.progress,zone.time_left],neutralProgress=0.,invaderTeam=zone.invader,
                       bothInside=zone.contested,hasInvaders=zone.invader!=NEUTRAL,
                       isEnabled=zone.enabled,isVisible=zone.enabled and zone.kind!=3) for zone in self.zones]
        missions = dict(teamsScore=list(self.scores),teamWinScore=WIN_SCORE,teamLoseScore=0,
                        hold=[dict(reward=zone.income,penalty=0,cpIndices=[zone.identity],period=int(zone.period))
                              for zone in self.zones],
                        capture=[dict(reward=zone.payout,penalty=0,cpIndices=[zone.identity]) for zone in self.zones],
                        destroy=[],suppress=[],kill=[])
        zones = [_native_ring('pickup_%d'%p['id'],p['position'],p['radius'],
                              ACTIVE_RING if p['opens']<=self.clock else NEUTRAL_RING,RESOURCE_ZONE)
                 for p in self._visible_pickups()]
        if self.mode==ARMS_RACE and self.zones[0].enabled:
            center = self.zones[0]
            ring = _native_ring('arms_race_center',center.position,math.ceil(center.radius),NEUTRAL_RING,FEL_ZONE)
            if center.owner!=NEUTRAL:
                ring['team%dState'%center.owner] = 3
                ring['team%dState'%(1-center.owner)] = 2
            zones.append(ring)
        return dict(controlPoints=points,missions=missions,interactiveZones=zones)
