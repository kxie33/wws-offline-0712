"""Single-battle helm and fire control for the local player's surface ship."""
import math
import random

from arena_ballistics import solve_shell, METRES_PER_UNIT, FLIGHT_TIME_SCALE
from arena_consumables import CONTROL, REPAIR
from arena_effects import PLAYER, CATALOG, TORPEDO_FILTERS, distance
from arena_fleet import Standoff, npc_target
from arena_main_slots import MainSlots
from arena_modules import ENGINE, RUDDER, MAIN_GUN
from arena_navigation import Navigation
from arena_torpedoes import NpcTorpedoes


class AutoBattle(object):
    def __init__(self,d):
        # Keep the latest manual engine and rudder orders for handover.
        self.throttle,self.steer = d.player.throttle,d.player.steer
        d.held,d.slot_pending,d.check_slots = False,None,False
        self.slots = MainSlots(d.guns)
        self.tubes = NpcTorpedoes(d.tubes)
        self.own = d.fleet.ships[PLAYER] if hasattr(d,'fleet') else None
        if self.own:
            self.own.navigation = Navigation(PLAYER)
            self.own.standoff = Standoff(self.own.ship,random.Random())
        else:
            self.standoff = Standoff(dict(sid=d.trainer.sid,species=d.player_species,guns=d.guns),
                                      random.Random())

    def release(self,d):
        d.player.throttle,d.player.steer = self.throttle,self.steer
        if self.own:
            s = self.own
            s.navigation = s.standoff = s.route_waypoint = s.route_goal = s.shore_reverse = None
            s.last_seen.clear()
            s.blocked_until.clear()
            s.alternate_gun_target = None
        return self.slots.update(d.w,d.player,None,None,0.,d.clock)[0]

    def navigate(self,d):
        if not self.own:
            p = d.player
            target = d.bot if d.sight.enemy_visible and d.enemy_hp>0 else None
            point = target.position if target else (0.,0.,0.)
            order = self.standoff.course(d.clock,p,point,None,[target]) if target else None
            point,p.throttle = order or (point,self.standoff.speed)
            p.point_at(point)
            return target

        s = self.own
        known = [t for t in d.sight.visible_hostiles(s) if t.visible]
        for t in known:
            s.last_seen[t.identity] = t.position,d.clock
        target = npc_target(s,known)
        operation = getattr(d,'objectives',None)
        if getattr(operation,'scripted',False):
            target = operation.priority(s,known) or target
        d._navigate(s,target,known)
        return d._gun_target(s,target,known) if target and d.guns else target

    def maintain(self,d):
        out = []
        c = d.consumables
        disabled = d.player.modules.until
        burning = self.own.fire.has_damage_over_time() if self.own else c.active_fire()
        if burning or ENGINE in disabled or RUDDER in disabled:
            # Fleet control also has to clear the per-ship fire/flood timers.
            out += d.handle(21,'\0'*4+chr(CONTROL))
        if c.recoverable and (c.recoverable>=d.full*.1 or d.hp<=d.full*.4):
            out += c.use(REPAIR)
        return out

    def artillery(self,d,target,delta):
        guns,p = d.guns,d.player
        if not guns or not target:
            return self.slots.update(d.w,p,None,None,delta,d.clock)[0]
        gap = distance(p.position,target.position)
        limit = d.xi.range(d.consumables.gun_range(guns['distance']),d.xi.burst_selected)
        item,speed = guns['ammo'][d.ammo][:2]
        seconds = gap*METRES_PER_UNIT/(speed*FLIGHT_TIME_SCALE)
        if 1.<gap<=limit and target.speed and min(d.gun_ready)<=d.clock+1.:
            key = str(item)
            shell = guns.get('shellOverrides',{}).get(key) or CATALOG['shells'].get(key)
            path = solve_shell(shell,gap,1.3,0.)
            if path:
                seconds = path.seconds
        aim = target.projected(seconds)
        rotation = delta*(4. if 10 in d.trainer.enabled else 1.)
        out,mounts = self.slots.update(d.w,p,target.identity,aim,rotation,d.clock)
        if not 1.<gap<=limit or distance(p.position,aim)>limit or d.xi.pending:
            return out
        if self.own and self.own.blocked_until.get(target.identity,0.)>d.clock:
            return out
        ready = [i for i in mounts if d.gun_ready[i]<=d.clock and MAIN_GUN+i not in p.modules.until]
        if not ready:
            return out
        clear = d.effects.clear_main_mounts(p,aim,guns,d.ammo,ready)
        if not clear:
            if self.own:
                self.own.blocked_until[target.identity] = d.clock+2.
            return out
        # Reuse the player's reloads, burst mode, damage and hit attribution.
        # The native cursor and manual lock must survive the automatic shot.
        previous,d.goal = d.goal,target.identity
        try:
            return out+d.fire_at(aim,sum(1<<i for i in clear),True)
        finally:
            d.goal = previous

    def torpedoes(self,d,target,delta):
        item,speed,reach,arming = d.tubes['ammo'][d.xi.tube_index]
        species = target.collider.species
        if species in self.tubes.ignored or species in TORPEDO_FILTERS.get(item,()):
            return []
        ammo = dict(speed=speed,range=reach,arming=arming)
        shot = self.tubes.track(d.player,target,delta,d.clock,d.tube_ready,ammo)
        if shot is None:
            return []
        index,yaw,_ = shot
        return d.launch(1<<index,1,(math.sin(yaw),0.,math.cos(yaw)))

    def tick(self,d,delta):
        out = self.maintain(d)
        target = self.navigate(d)
        out += self.artillery(d,target,delta)
        if target and d.tubes:
            out += self.torpedoes(d,target,delta)
        return out
