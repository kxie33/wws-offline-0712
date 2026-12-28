"""Per-ship state and shared team spotting for native Ocean fleet battles."""
from __future__ import print_function
import math
import random
import pickle
import struct
import sys
from collections import Counter

from arena_codec import select
from arena_ballistics import METRES_PER_UNIT
from arena_collision import HullCollider
from arena_consumables import CONTROL,RADAR,SONAR,SMOKE,NpcRepairParty,NpcSmoke
from arena_duel import npc_ammo,Duel,Driver,HIT_RIBBONS,SINK_SECONDS,ship_loss
from arena_effects import PLAYER,BOT,MAIN,TORPEDO,BOMB,SECONDARY,FRAG,PLANE,SCALE
from arena_effects import barrel_counts,client_mount,distance,direction,shift,minimap,CATALOG,OCEAN_HALF_SIZE
from arena_vision import ASSURED_SHIP_RANGE, OceanVision
from arena_armor import HullArmor
from native_bootstrap import DEFAULT_PLAYER_NAME
from arena_torpedoes import NpcTorpedoes
from arena_secondary import (client_targets,secondary_animation,secondary_targets,secondary_clear,
                             secondary_can_fire,secondary_unlock)
from arena_skills import fire_probability, flood_probability
from import_stats import flood_catalog
from arena_modules import Modules, MAIN_GUN
from arena_navigation import Navigation
from arena_main_slots import MainSlots
from arena_carriers import FleetAir


# For a type-0 loss 1219756 chooses the second stage locally. Its
# sinkController1 reports either TIME2 (15 s) or TIME2L (60 s) for
# the same kill.sinkTime. Cover the long variant plus TIME_FINISH.
# This only delays the final fade. Visibility and scoring stop on loss.
WRECK_LIFETIME = SINK_SECONDS + 60. + 5.


def npc_target(state, known):
    if not known:
        return None
    guns = state.ship.get('guns')
    def rank(ship):
        gap = distance(state.position,ship.position)
        in_range = guns and 1.<gap<=guns['distance']
        preferred = (ship.identity==PLAYER) == state.prefer_player
        return (0 if in_range and preferred else 1 if in_range else 2, gap)
    return min(known,key=rank)


class Standoff(object):
    """Steer along the engagement perimeter instead of crossing it to cap."""
    def __init__(self, ship, rng):
        from port_ships import SHIPS
        tier = SHIPS.get(ship.get('sid'), {}).get('level', 1)
        km = {'Destroyer': 4., 'Cruiser': 5., 'Battleship': 6.}.get(ship.get('species'), 5.)
        km *= 1. if tier >= 8 else .75 if tier >= 5 else .5
        guns = ship.get('guns')
        self.minimum = km * 1000. / METRES_PER_UNIT
        # Leave room to manoeuvre without keeping short-range guns out of range.
        if guns:
            self.minimum = min(self.minimum, guns['distance'] * .68)
        # A stable per-ship close approach, with a safety floor for short ranges.
        unit = 1000. / METRES_PER_UNIT
        self.minimum = min(self.minimum, max(unit, self.minimum-rng.uniform(1.,1.5)*unit))
        self.reach = guns['distance'] * .95 if guns else float('inf')
        self.side = rng.choice((-1, 1))
        self.speed = rng.uniform(.88, .96) if tier < 5 else rng.uniform(.78, .90)
        self.buffer = rng.uniform(.16, .30) * self.minimum
        self.hold_side_until = 0.
        self.engaged = False
        self.rng = rng
        self.reconsider = 0.
        self.hold_course = False

    def safe_to_continue(self, state, seen):
        # Closest approach along the current headings. Navigation.steer
        # still checks achievable turns, shoals and friendly traffic.
        speed = max(state.speed, state.maximum*self.speed)*SCALE
        vx,vz = speed*math.sin(state.yaw),speed*math.cos(state.yaw)
        for other in seen:
            dx = other.position[0]-state.position[0]
            dz = other.position[2]-state.position[2]
            ox = other.speed*SCALE*math.sin(other.yaw)-vx
            oz = other.speed*SCALE*math.cos(other.yaw)-vz
            t = min(25., max(0., -(dx*ox+dz*oz)/max(1.e-8,ox*ox+oz*oz)))
            clearance = max(36.,state.collider.radius+other.collider.radius+12.)
            if math.hypot(dx+ox*t,dz+oz*t)<clearance:
                return False
        return True

    def course(self, now, state, contact, station, seen=()):
        pos = state.position
        gap = distance(pos, contact)
        preferred = self.minimum + self.buffer
        # Start the turn before the bow reaches the limit, allowing for rudder lag.
        # Both ships can travel a turning radius during a head-on approach.
        lead = state.turn / 15. * 1.85 + max(0., state.speed) * SCALE * state.response * .65
        if gap > min(self.reach, preferred + lead + (22. if self.engaged else 0.)):
            self.engaged = False
            return None
        if not self.engaged or now>=self.reconsider:
            self.hold_course = self.rng.random()<.45
            self.reconsider = now+self.rng.uniform(25.,40.)
        self.engaged = True
        if self.hold_course and seen:
            point = shift(pos,state.yaw,90.)
            if (self.safe_to_continue(state,seen) and state.clamp_to_map(point)==point
                    and (not state.terrain or state.terrain.water(point,state.shore_clearance))):
                return point,self.speed
            # Finish the evasive turn before considering a straight run again.
            self.hold_course = False
            self.reconsider = now+25.
        bearing = direction(pos, contact)
        if station is not None and gap > preferred:
            if math.cos(direction(pos, station) - bearing) <= 0.:
                return None
        # Keep a stable flank. Prefer the shorter turn, then progress towards
        # the objective. Close contacts demand a wider turn away from the enemy.
        angle = math.pi / 2 + max(-.18, min(1.18, (preferred-gap)/max(30., self.minimum*.32)))
        best = None
        for side in (self.side, -self.side):
            yaw = bearing + side * angle
            point = shift(pos, yaw, 90.)
            score = math.cos(yaw-state.yaw) + (.38 if side == self.side else 0.)
            if now < self.hold_side_until and side == self.side:
                score += 1.5
            if station is not None:
                score += .55 * math.cos(yaw-direction(pos, station))
            if state.clamp_to_map(point) != point:
                score -= 4.
            if state.terrain and not state.terrain.water(point, state.shore_clearance):
                score -= 3.
            if best is None or score > best[0]:
                best = score, side, point
        if self.hold_side_until == 0. or self.side != best[1]:
            self.hold_side_until = now + 22.
        self.side = best[1]
        return best[2], self.speed


class ShipState(object):
    # Mission flags live on the ship, not on the movement driver. A default
    # here avoids a failed driver lookup on every ordinary visibility check.
    reserve = False
    detained = False

    def __init__(self,driver,ship,team,avatar,account,name):
        self.driver,self.ship,self.team = driver,ship,team
        if not hasattr(driver,'collider'):
            driver.collider = HullCollider(driver,ship,team)
        self.driver.observation = ship.get('vision',(1.,1.))
        self.driver.acceleration = ship.get('acceleration',(1.,1.))
        self.driver.flood_chance = ship['flood'][0]
        self.avatar,self.account,self.name = avatar,account,name
        self.hp,self.full = ship['hp'],ship['hp']
        self.buff_heal = 0.
        self.killer = 0
        self.visible = team==0
        # Stable per ship so the AI does not change course on every frame.
        self.prefer_player = team==1 and random.random()<.30
        self.ammo_roll = random.random()
        self.next_shot,self.salvos,self.last_seen = 12.+driver.identity%7,0,{}
        self.blocked_until,self.alternate_gun_target = {},None
        self.radio_focus = None
        self.route_goal,self.route_waypoint,self.route_retry = None,None,0.
        self.shore_reverse = None
        self.navigation = Navigation(driver.identity) if driver.identity!=PLAYER else None
        self.standoff = Standoff(ship, random.Random()) if self.navigation else None
        self.ocean = None
        self.secondary_ready = [0.]*len(ship['secondaries'])
        self.secondary_targets = [0]*len(ship['secondaries'])
        self.fire = None
        self.repair = NpcRepairParty(driver.identity,ship) if driver.identity!=PLAYER else None
        smoke = ship.get('consumables',{}).get(SMOKE)
        self.smoke_ai = NpcSmoke(smoke) if smoke and self.navigation else None
        self.torpedoes = NpcTorpedoes(ship['tubes']) if driver.identity!=PLAYER else None
        self.main_slots = MainSlots(ship['guns']) if driver.identity!=PLAYER else None

    @property
    def identity(self):
        return self.driver.identity

    @property
    def position(self):
        return self.driver.position

    def __getattr__(self,name):
        # A copied ship may not have its driver attached yet.
        return getattr(object.__getattribute__(self,'driver'),name)


class ShipRegistry(object):
    def __init__(self,ships):
        self.ships = dict((ship.identity,ship) for ship in ships)
        if len(self.ships)!=len(ships):
            raise ValueError('Duplicate fleet ship identity')
        if len(set(ship.avatar for ship in ships))!=len(ships):
            raise ValueError('Duplicate fleet avatar identity')
        self.hits,self.damage,self.kills = {},{},Counter()
        self.contacts,self.finisher,self.discovered = {},{},set()
        self.scouting,self.first_kill,self.devastating = 0,None,False

    def iter_living(self,team=None):
        """For read-only scans. Movement, sinking and wave changes stay live."""
        for s in self.ships.itervalues():
            if (team is None or s.team==team) and s.hp>0 and not s.reserve:
                yield s

    def living(self,team=None):
        return list(self.iter_living(team))

    def hostiles(self,owner):
        team = self.ships[owner].team
        return [s for s in self.iter_living() if s.team!=team and not s.detained]

    def apply(self,owner,target,points,kind,source,count=1):
        attacker,victim = self.ships.get(owner),self.ships.get(target)
        if not attacker or not victim or getattr(victim,'reserve',False) or attacker.team==victim.team or points<=0 or victim.hp<=0:
            return 0,False
        actual = min(victim.hp,points)
        victim.hp -= actual
        pair = owner,target
        self.hits.setdefault(pair,Counter())[source] += count
        self.damage.setdefault(pair,Counter())[source] += actual
        killed = not victim.hp
        if killed:
            if self.first_kill is None:
                self.first_kill = owner
            self.finisher[target] = source
            if owner == PLAYER and actual >= victim.full*.5:
                self.devastating = True
            victim.killer = owner
            self.kills[owner] += 1
        return actual,killed

    def outcome(self,team=0):
        if getattr(self,"mission_objectives",False):
            return None
        own = any(self.iter_living(team))
        enemy = any(s.team!=team and s.hp>0 for s in self.ships.itervalues())
        return 'draw' if not own and not enemy else 'loss' if not own else 'win' if not enemy else None


class FleetVision(OceanVision):
    def __init__(self,duel,ship,bot):
        OceanVision.__init__(self,duel,ship,bot)
        self.profiles = dict((key,state.ship['visibility']) for key,state in duel.fleet.ships.items())
        self.visible = {}
        self.wrecks = {}
        self.marker_retry = {}
        self._contacts = {}
        self._visible_contacts = {}
        self._terrain_contacts = duel.player.terrain is not None

    def invalidate_contacts(self):
        self._contacts.clear()
        self._visible_contacts.clear()

    def set_weather(self,conditions):
        OceanVision.set_weather(self,conditions)
        self.invalidate_contacts()

    def in_view(self,observer,target):
        """A shared minimap contact can be beyond this observer's view."""
        if not self.weather or distance(observer.position,target.position)<=self.weather[1]:
            return True
        if self.duel.fleet_air:
            own = self.duel.fleet_air.wings.get(observer.identity)
            planes = self.observers(observer.team) if own else ()
            return bool(self.flags(target,observer,[g for g in planes if g['plane_id']&0xffffffff==observer.identity]))
        if observer.identity not in (PLAYER,BOT):
            return False
        # A direct search or a ship's own aircraft still grants that ship
        # vision. Other members of the fleet only receive the map contact.
        return bool(self.flags(target,observer,self.observers(observer.team)))

    def fired(self,identity):
        OceanVision.fired(self,identity)
        state=self.duel.fleet.ships[identity]
        self._contacts.pop((1-state.team,identity),None)
        self._visible_contacts.pop((1-state.team,identity),None)

    def limits(self,target):
        d = self.duel
        state = d.fleet.ships[target.identity]
        profile = state.ship['visibility']
        ship,plane = profile['ship'],profile['plane']
        if state.identity==PLAYER:
            ship *= d.talents.concealment
            plane *= d.talents.concealment
        base_ship = ship
        fired = self.firing_until.get(state.identity,-1.)>=d.clock
        burning = state.fire and any(t>d.clock for t in state.fire.until)
        if fired:
            guns = state.ship['guns']
            if guns:
                reach = d.consumables.gun_range(guns['distance']) if state.identity==PLAYER else guns['distance']
                ship = max(ship,reach*.03)
            plane += max(profile.get('gunPlane',0.),profile.get('firePlane',0.) if burning else 0.)
        elif burning:
            plane += profile.get('firePlane',0.)
        if burning and not (fired and ship>base_ship):
            ship += profile.get('fireShip',0.)
        return self.weather_limits(ship,plane)

    def observers(self,team):
        return self.own_planes() if team==0 else self.enemy_planes()

    def visible_hostiles(self,observer):
        """Only team contacts also within this ship's current view."""
        return [s for s in self.duel.fleet.hostiles(observer.identity)
                if self.is_spotted(observer.team,s) and self.in_view(observer,s)]

    def own_planes(self):
        if self.duel.fleet_air:
            return self.duel.fleet_air.flying(0)
        return OceanVision.own_planes(self)

    def enemy_planes(self):
        if self.duel.fleet_air:
            return self.duel.fleet_air.flying(1)
        return OceanVision.enemy_planes(self)

    def spotted(self,team,target):
        if target.hp<=0 or getattr(target,'reserve',False):
            return 0
        if not self._terrain_contacts:
            return self._spotters(team,target)
        key = team,target.identity
        if key not in self._contacts:
            self._contacts[key] = self._spotters(team,target)
        return self._contacts[key]

    def is_spotted(self,team,target):
        if target.hp<=0:
            return False
        if not self._terrain_contacts:
            return self._can_spot(team,target)
        key = team,target.identity
        if key in self._contacts:
            return bool(self._contacts[key])
        if key not in self._visible_contacts:
            self._visible_contacts[key] = self._can_spot(team,target)
        return self._visible_contacts[key]

    def _can_spot(self,team,target):
        # Target selection needs any contact. The HUD still collects every
        # spotting flag, and Ocean AI checks the ships' current positions.
        if self.duel.smoke.puffs:
            return any(self._observer_flags(team,target))
        observers = self.duel.fleet.iter_living(team)
        planes = self.observers(team)
        ship,plane = self.limits(target)
        reach = ship/.03
        position = target.position
        if planes and any(self._plane_spots(group,target,dict(plane=plane)) for group in planes):
            return any(observers)
        for observer in observers:
            eye = observer.position
            gap = distance(position,eye)
            if observer.identity==PLAYER:
                consumables = self.duel.consumables
                search = max(consumables.ship_search_range(RADAR),consumables.ship_search_range(SONAR))
                if search and gap<=search:
                    return True
            if gap<=reach:
                terrain = observer.terrain
                if terrain is None or gap<=ASSURED_SHIP_RANGE*observer.observation[1]:
                    return True
                if not terrain.blocks((eye[0],2.,eye[2]),(position[0],2.,position[2])):
                    return True
        return False

    def _observer_flags(self,team,target):
        planes = self.observers(team)
        for observer in self.duel.fleet.iter_living(team):
            yield self.flags(target,observer,planes)
            # Air contact belongs to the team, not one test per surface
            # observer. Terrain and smoke for the aircraft are unchanged.
            planes = ()

    def _spotters(self,team,target):
        result = 0
        for flags in self._observer_flags(team,target):
            result |= flags
        return result

    def can_see_player(self):
        return bool(self.spotted(1,self.duel.fleet.ships[PLAYER]))

    def plane_visible(self,target):
        return OceanVision.plane_visible(self,target,self.duel.fleet.living(0))

    def plane_spotted(self,team,target):
        return OceanVision.plane_visible(self,target,self.duel.fleet.living(team),self.observers(team))

    def update(self,force=False):
        self.invalidate_contacts()
        d,w = self.duel,self.duel.w
        own = d.fleet.ships[PLAYER]
        out,contacts,changes = [select()],[],[]
        for key,state in sorted(d.fleet.ships.items()):
            if getattr(state,'reserve',False) and hasattr(getattr(d,'objectives',None),'deferred_vehicle'):
                continue
            spotted = state.hp>0 and not getattr(state,'reserve',False) and (state.team==0 or bool(self.spotted(0,state)))
            if d.clock<getattr(state,'marker_after',0.):
                spotted=False
            if spotted and state.team and own.hp>0 and key not in d.fleet.discovered:
                if self.flags(state,own,self.own_planes()):
                    d.fleet.discovered.add(key)
            visible = spotted and (state.team==0 or self.in_view(own,state))
            state.visible = visible
            contacts.append(minimap(state) if spotted else dict(vehicleID=key,packedData=1<<31))
            # Only the first loss of visibility starts a wreck's lifetime.
            # A full vision refresh must never defer or re-arm its fade.
            # Native model fades and UI markers finish independently. Reconcile
            # once after a transition, using only the current detection result.
            changed = self.visible.get(key)!=visible
            if not state.hp:
                self.marker_retry.pop(key,None)
            retry = key in self.marker_retry and d.clock>=self.marker_retry[key]
            if changed and state.hp and state.team==1:
                if visible or self.visible.get(key):
                    self.marker_retry[key] = d.clock+2.
            elif retry:
                del self.marker_retry[key]
            if key!=PLAYER and (changed or retry or (force and state.hp>0)):
                changes.append((key,visible))
                if d.trace_battle or hasattr(state,'marker_after'):
                    sys.stdout.write('ocean fleet vision %s %s %s\n'%(round(d.clock,2),key,int(visible)))
            self.visible[key] = visible
        # Discovery must precede ShipMarker.show; hidden markers must be closed
        # before their minimap contact disappears.
        for key,visible in changes:
            if not visible:
                out += [select(key),w.property('Vehicle','uiEnabled',0),select()]
                if d.fleet.ships[key].hp<=0:
                    self.wrecks[key]=d.clock+WRECK_LIFETIME
                else:
                    out.append(w.method('Avatar','startDissapearing',[key]))
                if d.goal==key:
                    d.goal = 0
                if d.secondary_goal==key:
                    d.secondary_goal = 0
        for key,due in self.wrecks.items():
            if d.clock>=due:
                out.append(w.method('Avatar','startDissapearing',[key]))
                del self.wrecks[key]
        out.append(w.method('Avatar','updateMinimapVisionInfo',[contacts,[]]))
        for key,visible in changes:
            if visible:
                out += [select(key),w.property('Vehicle','uiEnabled',1),select(),
                        w.method('Avatar','startAppearing',[key])]
        ship,plane = self.limits(own)
        distances = dict(byShip=ship/.03,byPlane=plane/.03,bySmoke=own.ship['visibility'].get('smoke',0.)/.03)
        if force or self.own_distances!=distances:
            out.append(w.property('Avatar','visibilityDistances',distances))
            self.own_distances = distances
        flags = self.spotted(1,own)
        if force or self.own_flags!=flags:
            out.append(w.method('Avatar','onVisibilityChanged',[flags]))
            self.own_flags = flags
        self.enemy_visible = d.fleet.ships[BOT].visible
        d.air.enemy_visible = self.enemy_visible
        return out


class FleetFires(object):
    """Separate fire/flood timers and attacker ownership on every hull."""
    def __init__(self,duel,state):
        self.duel,self.state = duel,state
        self.until = [0.]*len(state.ship['fire'])
        self.next = [0.]*len(self.until)
        self.fractions = [0.]*len(self.until)
        self.owners = [0]*len(self.until)
        self.heat,self.flood_heat,self.flood_until,self.flood_next,self.flood_fraction = 0.,0.,0.,0.,0.
        self.flood_owner = 0
        self.control = state.ship['consumables'].get(0)
        self.charges = self.control['numConsumables'] if self.control else 0
        self.control_at = None
        self.immune_until = self.ready = 0.

    def visual(self):
        d,s = self.duel,self.state
        mask = sum(1<<i for i,t in enumerate(self.until) if t>d.clock)
        if self.flood_until>d.clock:
            mask |= 128
        if s.identity==PLAYER:
            d.air.deck_fire(bool(mask&127))
        return [select(s.identity),d.w.property('Vehicle','burningFlags',mask),
                d.w.method('Vehicle','setTimesToBurn',[[max(0.,t-d.clock) for t in self.until]]),select()]

    def clear(self,until):
        self.until[:] = [0.]*len(self.until)
        self.flood_until = self.flood_heat = self.heat = 0.
        self.immune_until,self.control_at = until,None
        return self.visual()+self.state.driver.modules.repair(self.duel.w,self.duel.clock,True)

    def has_damage_over_time(self):
        now = self.duel.clock
        return max(self.until+[self.flood_until]) > now

    def impact(self,owner,item):
        d,s = self.duel,self.state
        if s.identity==PLAYER and d.consumables.protected():
            return []
        if not s.hp or d.clock<self.immune_until:
            return []
        factors = getattr(d.modules.get(owner),'factors',{})
        skills = d.skills if owner==PLAYER else {}
        projectiles = flood_catalog(CATALOG,d.fleet.ships[owner].ship.get('tubes'),item)
        flooding = flood_probability(skills,item,projectiles,factors)
        if flooding:
            self.flood_heat += min(1.,flooding*s.ship['flood'][0])
            if self.flood_heat<1.:
                return []
            self.flood_heat -= 1.
            if self.flood_until<=d.clock:
                self.flood_next,self.flood_fraction = d.clock+1.,0.
            self.flood_until,self.flood_owner = d.clock+s.ship['flood'][2],owner
            ribbon,stat = 7,'floods'
        else:
            # Fire Prevention merges the two central nodes. Preserve the
            # native array width and keep the bow and stern available.
            merged = 14 in s.ship.get('skills',{}) and len(self.until)==4
            free = next((i for i,t in enumerate(self.until) if t<=d.clock and not (merged and i==2)),None)
            chance = fire_probability(skills,item,CATALOG,factors)
            if free is None or not chance:
                return []
            node = s.ship['fire'][free]
            self.heat += min(1.,chance*node[0])
            if self.heat<1.:
                return []
            self.heat -= 1.
            self.until[free],self.next[free],self.owners[free],self.fractions[free] = d.clock+node[2],d.clock+1.,owner,0.
            ribbon,stat = 6,'fires'
        if s.identity!=PLAYER and self.control and self.charges and self.control_at is None:
            self.control_at = max(d.clock,self.ready)+2.
        out = self.visual()
        if owner==PLAYER:
            d.stats[stat] += 1
            out.append(d.w.method('Avatar','onRibbon',[ribbon]))
        d.fire_starts[(owner,s.identity,stat)] += 1
        return out

    def tick(self):
        d,s = self.duel,self.state
        if not s.hp:
            return []
        stop = min(d.clock,self.control_at) if self.control_at is not None else d.clock
        damage,ticks,changed = Counter(),Counter(),False
        for i,end in enumerate(self.until):
            count = max(0,int(min(stop,end)-self.next[i]+1.+1e-7)) if end else 0
            if count:
                self.next[i] += count
                self.fractions[i] += s.full*s.ship['fire'][i][1]*count*(d.xi.modifiers().get('vulnerabilityBurn',1.) if s.identity==PLAYER else 1.)
                amount = int(self.fractions[i]+1e-7)
                self.fractions[i] -= amount
                key = self.owners[i],'fire'
                damage[key] += amount
                ticks[key] += count
            if end and end<=stop:
                self.until[i],changed = 0.,True
        if self.flood_until:
            count = max(0,int(min(stop,self.flood_until)-self.flood_next+1.+1e-7))
            if count:
                self.flood_next += count
                self.flood_fraction += s.full*s.ship['flood'][1]/100.*count*(d.xi.modifiers().get('vulnerabilityFlood',1.) if s.identity==PLAYER else 1.)
                amount = int(self.flood_fraction+1e-7)
                self.flood_fraction -= amount
                key = self.flood_owner,'flood'
                damage[key] += amount
                ticks[key] += count
            if self.flood_until<=stop:
                self.flood_until,changed = 0.,True
        out = []
        for (owner,source),points in sorted(damage.items()):
            out += d.score(owner==PLAYER,points,MAIN,ticks[(owner,source)],source,s.identity,owner)
        if self.control_at is not None and d.clock>=self.control_at:
            began = self.control_at
            if self.charges>0:
                self.charges -= 1
            self.ready = began+self.control['workTime']+self.control['reloadTime']
            out += self.clear(began+self.control['workTime'])
            out += [select(s.identity),d.w.method('Vehicle','consumableUsed',[0,float(self.control['workTime'])]),select()]
        elif changed:
            out += self.visual()
        return out


class FleetDuel(Duel):
    def __init__(self,w,ship,bot,air,extras,armored=True,spawns=None,spawn_headings=None,terrain=None,bounds=None,
                 preloaded_armor=None):
        if spawns:
            air.position,air.enemy_position=spawns[:2]
        Duel.__init__(self,w,ship,bot,air,fleet_managed=True)
        if spawn_headings:
            self.player.yaw,self.bot.yaw = spawn_headings
            air.yaw,air.enemy_yaw = spawn_headings
        air.map_bounds = bounds
        states = [ShipState(self.player,ship,0,2,1,ship.get('playerName',DEFAULT_PLAYER_NAME.encode('ascii'))),
                  ShipState(self.bot,bot,1,3,bot.get('account',-2),bot.get('name',':Compass:'))]
        for entry in extras:
            driver = Driver(entry['ship']['motion'],entry['position'],entry['yaw'],entry['id'])
            states.append(ShipState(driver,entry['ship'],entry['team'],entry['avatar'],entry['account'],entry['name']))
        self.fleet = ShipRegistry(states)
        self.trial=ship.get('sid')==3247355696
        if self.trial:
            self.barrier=20200
            self.regen_at=self.shield_notice=0.
            self.shield_dirty=False
            self.notice_at=-1.
            self.trial_ready=[0.,0.]
            self.trial_queue=[]
            self.trial_stops=[]
            self.trial_last=None
        self.target_shift = {s.identity:s.ship.get('targetShift',1.) for s in states}
        self.fire_starts,self.armor_counts = Counter(),Counter()
        self.shots_by_owner = dict((s.identity,Counter()) for s in states)
        self.effects.track_potential = True
        self.effects.armored = armored
        self.effects.terrain = terrain
        preloaded_armor = preloaded_armor or {}
        for state in states:
            state.driver.terrain,state.driver.bounds = terrain,bounds
            if state.identity not in self.modules:
                self.modules[state.identity] = Modules(state.ship,state.driver)
            if terrain:
                state.driver.shore_clearance = min(6.,max(2.,state.collider.radius*.36))
            if armored:
                state.driver.armor = preloaded_armor.get(state.identity) or HullArmor(state.ship['armor'])
            state.fire = FleetFires(self,state)
        self.fleet_air = None
        self.sight = FleetVision(self,ship,bot)
        self.effects.torpedo_visible = self.sight.torpedo_visible
        self.air.can_see_patrol = self.sight.plane_visible
        self.air.ship_contacts = self.air_contacts
        for state in states:
            self.air.register_defense(state.identity,state.ship)
        carriers = [s for s in states if s.identity!=PLAYER and s.ship.get('species')=='AirCarrier'
                    and not s.ship.get('escort_only')]
        if carriers:
            self.fleet_air = FleetAir(self,carriers)

    @property
    def kills(self):
        return self.fleet.kills[PLAYER]

    def air_contacts(self):
        return dict((key,dict(position=s.position,yaw=s.yaw,visible=s.visible,team=s.team,
                     full=s.full,alive=s.hp>0,aa=s.ship['aa'],
                     yaw_rate=s.rudder*s.speed*SCALE*15./s.turn,
                     velocity=(s.speed*SCALE*math.sin(s.yaw),s.speed*SCALE*math.cos(s.yaw))))
                    for key,s in self.fleet.ships.items() if not getattr(s,'reserve',False))

    def start_batteries(self):
        Duel.start_batteries(self)
        for state in self.fleet.ships.values():
            guns = state.ship['guns']
            if state.identity!=PLAYER and guns:
                state.next_shot = max(state.next_shot,guns['delay']*guns.get('reloadFactor',1.)*state.driver.reload_factor)

    def initial(self):
        out = Duel.initial(self)
        for key,state in sorted(self.fleet.ships.items()):
            if getattr(state,'reserve',False) and hasattr(getattr(self,'objectives',None),'deferred_vehicle'):
                continue
            if key not in (PLAYER,BOT):
                out.append(state.driver.update())
        return out

    def add_reinforcement(self,entry,position,yaw):
        key,ship=entry['id'],entry['ship']
        if key in self.fleet.ships or any(s.avatar==entry['avatar'] for s in self.fleet.ships.values()):
            raise ValueError('Duplicate reinforcement ID')
        # Avoid materializing on a ship that sailed to the previous wave's spawn.
        occupied = [s.position for s in self.fleet.iter_living()]
        if any(distance(pos,position)<48. for pos in occupied):
            if self.player.terrain:
                raise ValueError('Occupied reinforcement station')
            points=[(x,0.,z) for x in range(-510,511,85) for z in range(85,511,85)]
            position=min((p for p in points if all(distance(p,pos)>=48. for pos in occupied)),
                         key=lambda p:distance(position,p))
        driver=Driver(ship['motion'],position,yaw,key)
        driver.bounds,driver.terrain=self.player.bounds,self.player.terrain
        state=ShipState(driver,ship,entry['team'],entry['avatar'],entry['account'],entry['name'])
        if driver.terrain:
            driver.shore_clearance=min(6.,max(2.,state.collider.radius*.36))
        if self.effects.armored:
            driver.armor=HullArmor(ship['armor'])
        self.modules[key]=Modules(ship,driver)
        state.fire=FleetFires(self,state)
        state.next_shot=self.clock+8.+key%5
        self.fleet.ships[key]=state
        self.sight.profiles[key]=ship['visibility']
        self.target_shift[key]=ship.get('targetShift',1.)
        self.shots_by_owner[key]=Counter()
        self.air.register_defense(key,ship)
        if state.team:
            self.effects.damage_factors[key]=.70
            self.effects.main_dispersion[key]=self.effects.main_dispersion.get(key,1.)*1.35

    def enter_reinforcement(self,key):
        state=self.fleet.ships[key]
        ship=state.ship
        self.sight.invalidate_contacts()
        self.map_at=self.clock
        props=dict(owner=state.avatar,shipConfig=dict(shipId=ship['sid'],cd=ship['cd']),
                   teamId=state.team,isBot=1,isAlive=1,uiEnabled=0,health=float(state.hp),speedSignDir=1,
                   airDefenseTargetId=[0]*self.air.aa_slots[key],targetLocalPos=0xffff,
                   crewModifiersCompactParams=ship['crewModifiers'])
        print('operation reinforcement',state.team,key,state.avatar,state.name,ship['sid'])
        state.marker_after=self.clock+1.
        return [select()]+self.w.entity(
            'Vehicle',key,state.avatar,state.position,state.yaw,props)+[select()]

    def prepare_initial_routes(self):
        if self.passive_target or not getattr(self,'objectives',None):
            return
        self.objectives.plan_lanes(self.fleet.living())
        if not self.effects.terrain:
            return
        for state in sorted(self.fleet.living(),key=lambda state:state.identity):
            if state.identity!=PLAYER:
                wing = self.fleet_air and self.fleet_air.wings.get(state.identity)
                station = wing.station(None) if wing else self.objectives.npc_goal(state)
                if station is not None:
                    self._plan_route(state,state.driver.clamp_to_map(station))
                yield

    def handle(self,method,raw):
        if self.hp<=0:
            return []
        if method==44 and raw.startswith('\0'*4) and len(raw)==26:
            kind,lock,key = struct.unpack_from('<BBq',raw,4)
            if kind in (0,2):
                state = self.fleet.ships.get(key)
                self.goal = key if lock and state and state.hp>0 and state.team==1 and state.visible else 0
                if getattr(getattr(self,'objectives',None),'hide_enemy_roster',False):
                    print('annihilation lock t=%.2f request=%s key=%s accepted=%s' %
                          (self.clock,lock,key,self.goal))
            elif kind==4:
                self.air.select_air_target(lock,key)
            elif kind==1:
                # The native Ctrl-click goes through ATBA / LOCK_TARGET.
                # It must not overwrite the main selection or select an ally.
                state = self.fleet.ships.get(key)
                self.secondary_goal = key if (lock==3 and state and state.hp>0 and
                                             state.team==1 and state.visible) else 0
                if self.secondary_goal and not secondary_clear(self.player,state.position,self.smoke):
                    self.secondary_goal = 0
                    return secondary_unlock(self.w,key)
            return []
        if method==21 and raw=='\0'*5:
            fire = self.fleet.ships[PLAYER].fire
            if not fire.has_damage_over_time() and not self.player.modules.until:
                return []
            output = self.consumables.use(CONTROL,needs_damage=False)
            return output+fire.clear(self.consumables.ends[CONTROL]) if output else []
        out=Duel.handle(self,method,raw)
        if method==32 and getattr(self,'trial',False):
            out+=self._trial_status(True)
        return out

    def _trial_message(self,text):
        return [select(),self.w.method('Avatar','onChatMessage',[0,'offline_trial',text,''])]

    def _trial_status(self,force=False):
        missile=self.guns['ammoTypes'][self.ammo]=='AP'
        left=max(0.,self.trial_ready[missile]-self.clock)
        state=(missile,int(math.ceil(left)),self.barrier)
        if not force and state==self.trial_last:
            return []
        self.trial_last=state
        cycle=105. if missile else 15.
        payload='%d|%.3f|%d'%(int(missile),left,self.barrier)
        return [select(PLAYER),self.w.method('Vehicle','setModifierCoefArtilleryReload',
                                              [cycle/max(.1,self.reload)]),
                select(),self.w.method('Avatar','onChatMessage',[0,'offline_trial','',payload])]

    def _trial_trace(self,victim,missile,barrel):
        # Rendering only. No ordinary damage event is inserted into Effects.pending.
        from arena_effects import packets
        from arena_ballistics import native_time_left
        item=3341796048 if missile else 3340747472
        start=shift(self.player.position,self.player.yaw,4.13,.32 if barrel else -.32,1.45)
        point=(victim.position[0],1.15,victim.position[2])
        path=distance(start,point)
        eta=max(.42,path/150.) if missile else .38
        payload='FX|%d|%d|%d|%.4f|%.4f|%.4f'%(int(missile),barrel,victim.identity,
                                              point[0],point[2],eta)
        visual=[select(),self.w.method('Avatar','onChatMessage',[0,'offline_trial','',payload])]
        if missile:
            # The exhaust follows the tracked rocket, not a second straight shell.
            return visual
        speed=path*METRES_PER_UNIT/(eta*2.61)
        heading=direction(start,point)
        velocity=(speed*math.sin(heading),35. if missile else 0.,speed*math.cos(heading))
        fx=self.effects
        fx.serial=fx.serial%65535+1
        shot=dict(paramsID=item,pos=start,dir=velocity,tarPos=point,ownerID=PLAYER,
                  salvoID=-1,shotID=fx.serial,gunBarrelID=barrel<<5,
                  serverTimeLeft=native_time_left(eta),shooterHeight=start[1],hitDistance=path)
        self.trial_stops.append((self.clock+eta,fx.serial,victim.identity))
        return visual+[select()]+packets(self.w,shots=[shot])

    def click(self,salvo=False):
        if not getattr(self,'trial',False):
            return Duel.click(self,salvo)
        self.held = False
        if self.outcome or self.hp<=0:
            return []
        def reject(text):
            if self.clock<self.notice_at:
                return []
            self.notice_at=self.clock+1.
            return self._trial_message(text)
        target=self.fleet.ships.get(self.goal)
        if not target or not target.team or target.hp<=0 or not target.visible or getattr(target,'reserve',False):
            return reject('Lock a visible enemy first [X]')
        gap=distance(self.player.position,target.position)*METRES_PER_UNIT
        missile=self.guns['ammoTypes'][self.ammo]=='AP'
        label='MISSILE' if missile else 'LASER'
        if missile and not 6000.<=gap<=20000.:
            return reject('Missile range: 6-20 km')
        if not missile and gap>15000.:
            return reject('Laser range: 0-15 km')
        if not missile and self.effects.terrain and self.effects.terrain.blocks(
                (self.player.position[0],2.,self.player.position[2]),
                (target.position[0],2.,target.position[2])):
            return reject('Laser blocked by island')
        remaining=self.trial_ready[missile]-self.clock
        if remaining>0:
            return reject('%s ready in %.1fs'%(label,remaining))
        delay=105. if missile else 15.
        self.trial_ready[missile]=self.clock+delay
        self.sight.fired(PLAYER)
        self.shots_by_owner[PLAYER]['ship']+=2
        self.repeat_at=self.clock+.3
        for i in range(2):
            self.trial_queue.append((self.clock+(.5*i if missile else .1),target.identity,
                                     self.player.position if missile else None))
        out=[select(PLAYER),self.w.method('Vehicle','shootGuns',[1]),select()]
        out+=self._trial_status(True)
        out+=self._trial_trace(target,missile,0)
        if not missile:
            out+=self._trial_trace(target,False,1)
        return out

    def _trial_tick(self,previous):
        now=self.clock
        out=[]
        from arena_effects import packets,HIT_ENTITY
        for at,ident,key in self.trial_stops[:]:
            if now>=at:
                self.trial_stops.remove((at,ident,key))
                v=self.fleet.ships[key]
                out+=[select()]+packets(self.w,stops=[dict(pos=(v.position[0],1.,v.position[2]),
                    ownerID=PLAYER,shotID=ident,hitType=HIT_ENTITY<<2)])
        if self.notice_at<0:
            out+=self._trial_message('X lock | HE laser 15 km | AP missiles 6-20 km | shield 20200')
            self.notice_at=0.
        if self.hp>0 and now>=self.regen_at and self.barrier<20200:
            pulses=1+int(now-self.regen_at)
            self.barrier=min(20200,self.barrier+808*pulses)
            self.regen_at+=pulses
            if self.barrier==20200:
                out+=self._trial_message('Shield restored: 20200')
        if self.hp>0:
            out+=self._trial_status()
        if self.shield_dirty and now>=self.shield_notice:
            out+=self._trial_message('Shield %d / 20200'%self.barrier)
            self.shield_notice=now+3.
            self.shield_dirty=False
        pending,self.trial_queue=self.trial_queue,[]
        for launch,key,point in pending:
            victim=self.fleet.ships[key]
            if victim.hp<=0 or self.outcome:
                continue
            if launch>now:
                self.trial_queue.append((launch,key,point))
                continue
            if point is not None:
                if previous<launch<=now:
                    out+=self._trial_trace(victim,True,1)
                # Tracking stays independent of the native visual tracer.
                travel=(now-max(previous,launch))*450.*10./METRES_PER_UNIT
                if now-launch>10.:
                    continue
                if distance(point,victim.position)>travel:
                    point=shift(point,direction(point,victim.position),travel)
                    self.trial_queue.append((launch,key,point))
                    continue
            points=30000 if point is not None else 1680
            out+=self.score(True,points,target=key,owner=PLAYER,
                            source='mainAP' if point is not None else 'mainHE')

        return out

    def score(self,mine,points,kind=MAIN,count=1,source='main',target=None,owner=None,settle=True):
        if not hasattr(self,'fleet'):
            return Duel.score(self,mine,points,kind,count,source,settle)
        owner = (PLAYER if mine else BOT) if owner is None else owner
        target = (BOT if mine else PLAYER) if target is None else target
        channel = ('airTorpedo' if kind==TORPEDO else 'bomb') if source=='air' else 'mainHE' if source=='main' else source
        channel = channel.replace('receivedSecondary','secondary')
        if target==PLAYER and self.consumables.protected():
            return []
        if target==PLAYER and getattr(self,'trial',False) and points>0:
            absorbed=min(self.barrier,int(points))
            self.barrier-=absorbed
            self.regen_at=self.clock+30.
            self.shield_dirty=self.shield_dirty or bool(absorbed)
            points-=absorbed
            if points<=0:
                return []
        value,killed = self.fleet.apply(owner,target,points,kind,channel,count)
        if value and owner!=PLAYER and self.fleet.ships[owner].team==0 and self.hp>0:
            victim = self.fleet.ships[target]
            if (self.sight.flags(victim,self.fleet.ships[PLAYER],self.sight.own_planes()) and
                    not self.sight.flags(victim,self.fleet.ships[owner],())):
                self.fleet.scouting += value
        if not value:
            return []
        if getattr(self,'objectives',None):
            hits = 0 if source in ('fire','flood') else count
            self.objectives.on_damage(target,owner,hits)
        victim = self.fleet.ships[target]
        self.hp,self.enemy_hp = self.fleet.ships[PLAYER].hp,self.fleet.ships[BOT].hp
        out = [select(target),self.w.property('Vehicle','health',float(victim.hp)),
               self.w.method('Vehicle','receiveDamagesOnShip',[[dict(vehicleID=owner,damage=float(value))]]),select()]
        if owner==PLAYER:
            self.damage += value
            if source in ('fire','flood'):
                self.stats[source+'Damage'] += value
            elif source!='ram':
                self.stats[{MAIN:'mainHits',TORPEDO:'torpedoHits',BOMB:'bombHits',SECONDARY:'secondaryHits'}[kind]] += count
            if kind==SECONDARY:
                self.stats['secondaryDamage'] += value
            if source=='air':
                self.stats['airDamage'] += value
            self.hit_counts[channel] += count
            self.breakdown[channel] += value
            if source not in ('fire','flood','ram') and not self.effects.has_armor_feedback(kind):
                out += [self.w.method('Avatar','onRibbon',[HIT_RIBBONS[kind]]) for unused in xrange(count)]
            data = {}
            for (attacker,identity),damage in self.fleet.damage.items():
                if attacker==PLAYER:
                    data[(identity,0)] = (sum(self.fleet.hits[(attacker,identity)].values()),float(sum(damage.values())))
            out.append(self.w.method('Avatar','receiveDamageStat',[pickle.dumps(data,2)]))
        budget = self.effects.recoverable(owner,target,kind,source,value)
        if target==PLAYER:
            self.stats['received'] += value
            incoming = ('receivedAirTorpedo' if source=='air' and kind==TORPEDO else 'receivedBomb' if source=='air'
                        else 'receivedTorpedo' if kind==TORPEDO else 'receivedRam' if source=='ram'
                        else 'receivedFire' if source=='fire'
                        else source if kind==SECONDARY else 'receivedAP' if source=='mainAP' else 'receivedHE')
            self.hit_counts[incoming] += count
            self.breakdown[incoming] += value
            out += self.consumables.damage(value,'artillery' if source=='main' else source,budget)
        elif not self.passive_target:
            out += victim.repair.damage(self.w,value,source,victim.hp,budget)
        out += self.talents.impact(self,owner,target,killed)
        if self.trace_battle:
            sys.stdout.write('ocean fleet impact %s %s %s %s %s %s %s\n'%(
                round(self.clock,2),owner,target,source,count,value,victim.hp))
        if killed:
            self.sight.invalidate_contacts()
            if owner==PLAYER:
                out.append(self.w.method('Avatar','onRibbon',[FRAG]))
            out += ship_loss(self.w,victim.driver,owner)
            self.goal = 0 if self.goal==target else self.goal
            if self.secondary_goal==target:
                self.secondary_goal = 0
            if settle:
                self.outcome = self.fleet.outcome()
        return out

    def _navigate(self,state,target,known):
        if getattr(state,'harbor_arrived',False):
            # An intended stop must not trigger the stuck-ship recovery timer.
            state.driver.throttle = state.driver.steer = 0.
            return
        if state.ship.get('anchored'):
            # Keep turrets and AA operational without letting a carrier's air
            # controller, collision avoidance or the stuck watchdog move it.
            state.driver.throttle=state.driver.steer=state.driver.speed=state.driver.rudder=0.
            return
        nav = state.navigation
        if self.clock<nav.next_plan:
            return
        nav.next_plan = self.clock+nav.interval
        if nav.stalled(self.clock,state.driver):
            nav.back_off(self.clock,state.driver)
            state.route_waypoint = state.shore_reverse = None
        if nav.leave_shore(self.clock,state.driver):
            return

        def steer(point,throttle,brake=True):
            self._npc_steer(state,point,throttle,brake)
            nav.steer(self.clock,state,self.fleet.living(state.team),known)

        if self.fleet_air and state.identity in self.fleet_air.wings:
            point = self.fleet_air.wings[state.identity].station(target)
            steer(point,.78 if target and distance(state.position,target.position)<320. else .45)
            return
        objectives = getattr(self,'objectives',None)
        station = objectives.npc_goal(state) if objectives else None
        if getattr(objectives,'whale',False) and state.identity in (2005,2006):
            # A short straight sortie ends with a stop, not a turn back into
            # the dock. Keep the normal gun, torpedo and collision controllers.
            if distance(state.position,station)<22.:
                state.harbor_arrived = True
            if getattr(state,'harbor_arrived',False):
                state.driver.throttle = state.driver.steer = 0.
            else:
                steer(station,.5,False)
            return
        if hasattr(objectives,'supply'):
            station=objectives.supply.guide(state,self.clock) or station
        if getattr(objectives,'scripted',False):
            if distance(state.position,station)<12.:
                state.driver.throttle = state.driver.steer = 0.
                return
            steer(station,objectives.throttle(state))
            return
        if state.ocean and state.ocean.role!='balanced':
            order=state.ocean.helm(self.clock,state,target,known,self.fleet,station)
            if order:
                steer(*order)
                return
        if getattr(objectives,'newport',False) and distance(state.position,station)>65.:
            steer(station,.92)
            return
        if getattr(objectives,'whale',False):
            # Stay near the assigned station instead of switching back to random patrol.
            steer(station,.42,True)
            return
        station = nav.patrol(self.clock,state.driver,station,
                             objectives.patrols.get(state.identity) if objectives else None)
        contact = target.position if target is not None else None
        if contact is None and state.last_seen:
            # Do not immediately drive back into a smoke screen after losing sight.
            recent = [p for p,at in state.last_seen.values() if self.clock-at < 12.]
            if recent:
                contact = min(recent,key=lambda p:distance(state.position,p))
        course = state.standoff.course(self.clock,state,contact,station,known) if contact is not None else None
        if course is not None:
            steer(*course)
        elif station is not None:
            steer(station,state.standoff.speed)
        elif target is None:
            point,at = max(state.last_seen.values(),key=lambda row:row[1]) if state.last_seen else ((0.,0.,0.),-100.)
            if self.clock-at>60. or distance(state.position,point)<45.:
                point = shift((0.,0.,0.),state.identity*2.4+self.clock//90.*1.7,135.)
            steer(point,state.standoff.speed,brake=bool(state.terrain))
        else:
            point = target.position
            if state.bounds is None and max(abs(state.position[0]),abs(state.position[2]))>OCEAN_HALF_SIZE-90.:
                point = (0.,0.,0.)
            steer(point,state.standoff.speed,brake=bool(state.terrain))

    def _gun_target(self,state,target,known):
        if state.radio_focus:
            key,until=state.radio_focus
            contact=next((s for s in known if s.identity==key),None)
            if (contact and self.clock<until and
                    state.blocked_until.get(key,0.)<=self.clock and
                    1.<distance(state.position,contact.position)<=state.ship['guns']['distance']):
                return contact
            state.radio_focus=None
        # Keep a substitute while the guns rotate. The original contact
        # still guides navigation, torpedoes and mission priorities.
        blocked = state.blocked_until.get(target.identity,0.)>self.clock
        if state.alternate_gun_target is not None and self.clock>=state.alternate_until:
            state.alternate_gun_target = None
        if not blocked and state.alternate_gun_target is None:
            return target
        eligible = [s for s in known if state.blocked_until.get(s.identity,0.)<=self.clock
                    and 1.<distance(state.position,s.position)<=state.ship['guns']['distance']]
        for contact in eligible:
            if contact.identity==state.alternate_gun_target:
                return contact
        state.alternate_gun_target = None
        if blocked and eligible:
            target = npc_target(state,eligible)
            state.alternate_gun_target = target.identity
            state.alternate_until = self.clock+15.
        return target

    def _npc(self,state,delta):
        operation=getattr(self,'objectives',None)
        if self.passive_target or (getattr(operation,'newport',False) and operation.waiting(state)):
            state.driver.throttle = state.driver.steer = 0.
            return []
        known = self.sight.visible_hostiles(state)
        for contact in known:
            state.last_seen[contact.identity] = contact.position,self.clock
        if getattr(operation,'scripted',False) and operation.stopped(state):
            state.driver.throttle = state.driver.steer = 0.
            return []
        if state.ship.get('transport'):
            self._navigate(state,None,known)
            return []
        if getattr(operation,'raptor',False) and state.identity in (1008,1009):
            goal = operation.npc_goal(state)
            if (state.identity==1009 and not operation.underway) or (
                    state.identity==1008 and distance(state.position,goal)<55.):
                state.driver.throttle = state.driver.steer = 0.
            else:
                self._npc_steer(state,goal,.55 if state.identity==1009 else .90)
            return []
        if getattr(operation,'newport',False) and state.identity==1008:
            self._npc_steer(state,operation.npc_goal(state),.65,False)
            return []
        target = npc_target(state,known)
        if state.ocean and state.ocean.role in ('hunter','sniper','torpedo'):
            target=state.ocean.target(self.clock,state,known,target)
        if getattr(operation,'scripted',False):
            mission_target=operation.priority(state,known)
            if mission_target:
                state.radio_focus=None
                target=mission_target
        if getattr(operation,'newport',False) and state.identity in (2016,2017) and operation.success:
            target=next((s for s in known if s.identity==1009),target)
        self._navigate(state,target,known)
        if getattr(operation,'scripted',False) and state.ship.get('escort_only') and not state.ship['guns']:
            return []
        if target is None:
            state.radio_focus=None
            return state.main_slots.update(self.w,state.driver,None,None,delta,self.clock)[0]
        count,out = state.torpedoes.aim(self,state.driver,target,delta)
        if count:
            self.shots_by_owner[state.identity]['ship'] += count
        guns = state.ship['guns']
        if not guns:
            return out
        target = self._gun_target(state,target,known)
        gap = distance(state.position,target.position)
        ammo = npc_ammo(guns,target.ship['species'],direction(state.position,target.position),
                        target.yaw,state.ammo_roll,state.ship['species'],gap,target.ship.get('armor'),
                        target.ship['species']=='Destroyer' and any(
                            s.ship['species']!='Destroyer' and 1.<distance(state.position,s.position)<=guns['distance']
                            for s in known))
        aim = target.projected(gap*30./(guns['ammo'][ammo][1]*2.75))
        aim = shift(aim,direction(state.position,aim),0.,(-3.,1.,5.,-1.)[(state.salvos+1)%4])
        updates,mounts = state.main_slots.update(self.w,state.driver,target.identity,aim,delta,self.clock)
        out += updates
        if state.modules.until:
            mounts = [i for i in mounts if MAIN_GUN+i not in state.modules.until]
        if not mounts or self.clock<state.next_shot or not 1.<gap<=guns['distance']:
            return out
        if self.clock<state.blocked_until.get(target.identity,0.):
            return out
        mounts = self.effects.clear_main_mounts(state.driver,aim,guns,ammo,mounts)
        state.alternate_gun_target = None
        if not mounts:
            state.blocked_until[target.identity] = self.clock+2.
            return out
        state.blocked_until.clear()
        state.next_shot = self.clock+guns['delay']*guns.get('reloadFactor',1.)*state.driver.reload_factor
        state.salvos += 1
        state.ammo_roll = random.random()
        count = sum(barrel_counts(guns,mounts))
        total = sum(barrel_counts(guns,xrange(guns['count'])))
        self.shots_by_owner[state.identity]['main'+guns['ammoTypes'][ammo]] += count
        self.sight.fired(state.identity)
        first = len(self.effects.pending)
        out += state.main_slots.fire(self.w,state.driver,mounts)+self.effects.shells(
            self.clock,state.driver,aim,guns,ammo,mounts,max(1,int(target.full*.08/total)),
            target_shift=1.15*self.target_shift[target.identity])
        return out+self.incoming_alert(state.identity,gap,first) if target.identity==PLAYER else out

    def _plan_route(self,state,point):
        expired = self.clock>=state.route_retry
        changed = state.route_goal is None or distance(state.route_goal,point)>25.
        at_leg = state.route_waypoint is None or distance(state.position,state.route_waypoint)<16.
        if state.route_waypoint is None or expired and (changed or at_leg):
            state.route_goal = point
            state.route_waypoint = state.terrain.waypoint(state.position,point,11.,bounds=state.bounds)
            if state.route_waypoint==state.position and distance(state.position,point)>12.:
                # A large planning margin can cut a narrow but navigable
                # passage off from the twelve-unit route grid.
                state.route_waypoint = state.terrain.waypoint(state.position,point,7.,bounds=state.bounds)
            state.route_retry = self.clock+3.+.13*(state.identity%12)

    def _npc_steer(self,state,destination,throttle,brake=True):
        destination = point = state.driver.clamp_to_map(destination)
        approach = 12.
        if state.terrain:
            self._plan_route(state,point)
            if brake and state.route_waypoint!=state.route_goal:
                throttle = min(throttle,.32 if state.ship.get('species')=='AirCarrier' else .68)
                approach = 2.
            point = state.route_waypoint
        gap = distance(state.position,point)
        if (state.terrain and distance(state.position,destination)>12. and
                (state.shore_reverse is not None or abs(state.speed)<.1)):
            clearance = state.shore_clearance
            bow = shift(state.position,state.yaw,1.5)
            stern = shift(state.position,state.yaw,-1.5)
            if state.shore_reverse is not None or not state.terrain.water(bow,clearance):
                if state.shore_reverse is None:
                    state.shore_reverse = state.position
                if distance(state.shore_reverse,state.position)<10. and state.terrain.clip_water(state.position,stern,clearance)==stern:
                    # Reverse propulsion gives the actual rudder room to turn
                    # the bow off the coast. The ordinary physics still clips.
                    state.driver.point_at(point if gap>approach else destination)
                    state.driver.steer *= -1.
                    state.driver.throttle = -.3
                    return
        state.shore_reverse = None
        # A patrol waypoint is a turn, not a stop. Keep braking for tight
        # passages and leave final collision avoidance to Navigation.steer.
        open_water = state.ship.get('species') != 'AirCarrier' and (
            not state.terrain or state.terrain.water(state.position,18.))
        if open_water:
            brake = brake and gap < 24.
        state.driver.throttle = min(throttle,max(.37,(gap-approach)/65.)) if brake else throttle
        if gap>approach or not brake:
            old_helm = state.driver.steer
            state.driver.point_at(point)
            if open_water and gap > 35. and state.shore_reverse is None:
                state.driver.steer = .55*old_helm + .45*state.driver.steer
        else:
            state.driver.steer = 0.

    def _secondaries(self):
        out = []
        spotted_by_team = {}
        for state in self.fleet.living():
            if getattr(getattr(self,'objectives',None),'newport',False) and self.objectives.waiting(state):
                continue
            if state.team==1 and self.consumables.eclipse():
                continue
            enabled = self.aa if state.identity==PLAYER else not self.passive_target
            guns = state.ship['secondaries']
            if not guns:
                continue
            targets = []
            if enabled:
                if state.team not in spotted_by_team:
                    spotted_by_team[state.team] = [s for s in self.fleet.hostiles(state.identity)
                                                  if self.sight.is_spotted(state.team,s)]
                targets = spotted_by_team[state.team]
                if self.sight.weather:
                    targets = [ship for ship in targets if self.sight.in_view(state,ship)]
            mods = self.xi.secondary_modifiers() if state.identity==PLAYER else {}
            priority = self.fleet.ships.get(self.secondary_goal) if state.identity==PLAYER else None
            if priority is not None and not secondary_clear(state,priority.position,self.smoke):
                out += secondary_unlock(self.w,self.secondary_goal)
                self.secondary_goal = 0
                priority = None
            if state.identity==PLAYER and 26 in self.skills:
                targets = [priority] if priority is not None and priority in targets else []
            reach = max(g['distance'] for g in guns)*mods.get('GSMaxDist',1.)
            origin = state.position
            ranked = []
            for candidate in targets:
                length = distance(origin,candidate.position)
                if length<=reach:
                    rank = ((candidate.identity==PLAYER)!=state.prefer_player, candidate is not priority)
                    ranked.append((rank,length,candidate.identity,candidate))
            ranked.sort()
            target,gap = None,float('inf')
            for _,length,identity,candidate in ranked:
                if candidate is priority or secondary_clear(state,candidate.position,self.smoke):
                    target,gap = candidate,length
                    break
            active = secondary_targets(state,target,guns,gap,mods)
            if active!=state.secondary_targets:
                state.secondary_targets = active
                visual_targets = client_targets(guns,active)
                if visual_targets:
                    out += [select(state.identity),self.w.property('Vehicle','atbaTargets',visual_targets),select()]
            mask, trails = 0, []
            for i,gun in enumerate(guns):
                if not active[i] or self.clock<state.secondary_ready[i]:
                    continue
                aim = target.projected(gap*30./(gun['ammo'][0][1]*2.75))
                if not secondary_can_fire(state,gun,target,aim,self.smoke):
                    continue
                factor = self.player_reload() if state.identity==PLAYER else state.driver.reload_factor
                state.secondary_ready[i] = self.clock+gun['delay']*factor*mods.get('GSShotDelay',1.)
                self.shots_by_owner[state.identity]['secondary'+gun['ammoTypes'][0]] += min(4,gun['barrels'])
                if gun.get('clientBarrels') != []:
                    mask |= 1 << client_mount(gun,i)
                trails += self.effects.shells(self.clock,state.driver,aim,gun,0,[0],gun['power'],secondary=i,modifiers=mods,
                                               target_shift=self.target_shift[target.identity])
            out += secondary_animation(self.w,state.identity,mask)
            out += trails
        return out

    def apply_objective_bonuses(self,delta,changed):
        if getattr(self.objectives,'newport',False):
            out=[]
            supply=getattr(self.objectives,'supply',None)
            if supply and (supply.speed!=1. or supply.reload!=1.):
                for s in self.fleet.living(0):
                    if (s.identity==1008 or s.ship.get('escort_only') or
                            s.identity in getattr(self.objectives,'vip',())):
                        continue
                    s.driver.operation_speed=supply.speed
                    if s.driver.reload_factor!=supply.reload:
                        s.driver.reload_factor=supply.reload
                        if s.identity==PLAYER:
                            out+=[select(PLAYER)]+self.reload_modifiers(supply.reload)+[select()]
            for s in self.objectives.support(self.fleet,delta):
                if s.identity==PLAYER:
                    self.hp=s.hp
                out.extend([select(s.identity),self.w.property('Vehicle','health',float(s.hp)),select()])
            return out
        if self.objectives.mode!='arms_race':
            return []
        if not changed and not any(team.get('recovery') for team in self.objectives.buffs):
            return []
        out = []
        for state in self.fleet.living():
            bonus = self.objectives.bonuses(state.team,state.ship['species'])
            self.effects.damage_factors[state.identity] = bonus['damage']
            new_full = int(round(state.ship['hp']*bonus['max_hp']))
            added = new_full-state.full
            state.full = new_full
            if state.repair is not None:
                state.repair.full = new_full
            state.buff_heal += state.full*bonus['heal_per_second']*delta
            heal = min(int(state.buff_heal),state.full-state.hp-added)
            state.buff_heal -= int(state.buff_heal)
            if added or heal:
                state.hp += added+heal
                out += [select(state.identity),self.w.property('Vehicle','health',float(state.hp)),select()]
            if state.identity==PLAYER:
                self.hp,self.full = state.hp,state.full
                self.air.aircraft_health_factor = bonus['aircraft_max_hp']
                self.air.aircraft_recovery = bonus['aircraft_heal_per_second']
                if state.driver.reload_factor!=bonus['reload']:
                    out.append(select(PLAYER))
                    out += self.reload_modifiers(bonus['reload'])
                    out.append(select())
            elif self.fleet_air and state.identity in self.fleet_air.wings:
                wing = self.fleet_air.wings[state.identity]
                wing.aircraft_health_factor = bonus['aircraft_max_hp']
                wing.aircraft_recovery = bonus['aircraft_heal_per_second']
            state.driver.reload_factor = bonus['reload']
        self.enemy_hp = self.fleet.ships[BOT].hp
        self.enemy_full = self.fleet.ships[BOT].full
        return out

    def tick(self,elapsed):
        if elapsed-self.clock+1e-9<self.step_interval or self.outcome:
            return []
        previous,delta = self.clock,min(.5,elapsed-self.clock)
        self.clock = elapsed
        self.sight.invalidate_contacts()
        out = self.consumables.tick(previous) if self.hp>0 else []
        if self.talents.heal_until>previous:
            out += self.talents.recover(self,previous)
        out += self.sync_reloaded_tubes(previous)
        self.fleet.ships[PLAYER].hp = self.hp
        if getattr(self,'trial',False):
            out+=self._trial_tick(previous)
            if self.outcome:
                return out
        if getattr(getattr(self,'objectives',None),'newport',False):
            self.objectives.deploy_wave(elapsed,self.fleet.ships.values())
            if hasattr(self.objectives,'reinforce'):
                out+=self.objectives.reinforce(self)
        previous_positions = dict((s.identity,s.position) for s in self.fleet.living())
        for state in sorted(self.fleet.ships.values(),key=lambda s:s.identity):
            if getattr(state,'reserve',False):
                continue
            out += state.fire.tick()
            if state.hp>0:
                if state.modules.until:
                    out += state.modules.repair(self.w,self.clock)
                if state.identity!=PLAYER:
                    if not self.passive_target and not self.outcome:
                        state.hp,repair = state.repair.tick(self.w,previous,elapsed,state.hp)
                        out += repair
                    if state.team==1 and self.consumables.eclipse():
                        state.driver.throttle = state.driver.steer = 0.
                    else:
                        if state.smoke_ai and not self.passive_target and not self.outcome:
                            out += state.smoke_ai.tick(self,state)
                        out += self._npc(state,delta)
                elif self.trainer.pilot and not self.outcome:
                    out += self.trainer.pilot.tick(self,delta)
                state.driver.advance(delta)
        self.enemy_hp = self.fleet.ships[BOT].hp
        moving = sorted(self.fleet.living(),key=lambda s:s.identity)
        collisions = self.ship_contacts.resolve([s.collider for s in moving],previous_positions,delta)
        for state in moving:
            if state.ship.get('anchored'):
                # Ramming still deals its normal damage, but cannot drag a
                # moored objective away from the marked location.
                state.driver.position=previous_positions[state.identity]
            out += state.driver.motion_updates(self.w)
        for owner,target,damage in collisions:
            out += self.score(owner==PLAYER,damage,source='ram',target=target,owner=owner,settle=False)
        if collisions:
            self.outcome = self.fleet.outcome()
        if self.outcome:
            return out
        self.sight.invalidate_contacts()
        out += self.tick_smoke(dict((ship.identity,ship.position) for ship in self.fleet.living()))
        out.append(select())
        if elapsed>=self.map_at:
            out += self.vision()
        self.air.position,self.air.yaw = self.player.position,self.player.yaw
        self.air.enemy_position,self.air.enemy_yaw = self.bot.position,self.bot.yaw
        self.air.enemy_velocity = (self.bot.speed*SCALE*math.sin(self.bot.yaw),self.bot.speed*SCALE*math.cos(self.bot.yaw))
        self.air.aa = self.aa and self.hp>0
        out += self.fleet_air.tick(elapsed,delta) if self.fleet_air else self.air.tick(self.w,elapsed)
        self.sight.invalidate_contacts()
        if self.air.catapult_lost:
            self.air.catapult_lost = False
            out += self.consumables.lost_plane()
        self.stats['sorties'],self.stats['planesLost'] = self.air.sorties,self.air.lost
        self.hit_counts['planesDownByShip'] = self.air.down_by_ship
        self.hit_counts['planesDownByFighter'] = self.air.down-self.air.down_by_ship
        while self.stats['planesDown']<self.air.down:
            out.append(self.w.method('Avatar','onRibbon',[PLANE]))
            self.stats['planesDown'] += 1
        out += self.xi.tick()
        if self.held and self.slot_pending is None and elapsed>=self.repeat_at and self.hp>0:
            out += self.click()
        out += self._secondaries()
        health = dict((key,state.hp) for key,state in self.fleet.ships.iteritems())
        packets,hits = self.effects.resolve_many(elapsed,[s for s in self.fleet.ships.values()
            if not getattr(s,'reserve',False)],health)
        out += packets
        out += self.armor_feedback()
        for contact in self.effects.armor_contacts:
            if contact['owner']==PLAYER:
                row = self.fleet.contacts.setdefault(contact['target'],Counter())
                row['citadel'] += int(contact['kind']=='citadel')
                for category in ('moduleHits','disabled'):
                    field = 'modules' if category=='moduleHits' else category
                    for family in contact.get(category,()):
                        row[field] += 1
                        row[field,{'GM':'main','SG':'steering','GT':'torps'}.get(family,family)] += 1
                # No individual AA/secondary mounts in the old collision mesh.
                # Count damaging superstructure hits on equipped targets locally.
                if contact.get('section') in ('SS','SSC') and contact['damage']:
                    ship = self.fleet.ships[contact['target']].ship
                    if ship.get('secondaries'):
                        row['modules','atba'] += 1
                        row['modules'] += 1
                    if ship.get('auras'):
                        row['aaHits'] += 1
                        if row['aaHits']%3==0:
                            row['disabled','air_defense'] += 1
                            row['disabled'] += 1
            self.armor_counts[(contact['owner'],contact['target'],contact['kind'],contact['weapon'])] += 1
            if not contact['damage']:
                pair = contact['owner'],contact['target']
                channel = 'bomb' if contact['weapon']==BOMB else contact['source'].replace('receivedSecondary','secondary')
                self.fleet.hits.setdefault(pair,Counter())[channel] += 1
        for owner,target,kind,source in sorted(hits,key=self.effects.hit_order.get):
            points,count = hits[(owner,target,kind,source)]
            if owner==PLAYER and source=='air':
                self.air.hits += count
            out += self.score(owner==PLAYER,points,kind,count,source,target,owner,settle=False)
        if hits:
            self.outcome = self.fleet.outcome()
        if not self.outcome:
            for owner,item,target in self.effects.impacts:
                out += self.fleet.ships[target].fire.impact(owner,item)
        return out
