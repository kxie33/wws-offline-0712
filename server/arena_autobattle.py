"""Single-battle helm and fire control for the local player's surface ship."""
import math
import random

from arena_consumables import CONTROL, REPAIR, BOOST, RAPID, SONAR, RADAR, RELOADER
from arena_effects import PLAYER, TORPEDO_FILTERS, distance
from arena_evasion import Evasion
from arena_fire_control import FireControl, torpedo_goal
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
        self.fire_control = FireControl(d)
        self.evasion = Evasion()
        self.last_contact = None
        self.known = []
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
        self.evasion.resume(d.player)
        if not self.own:
            p = d.player
            target = d.bot if d.sight.enemy_visible and d.enemy_hp>0 else None
            point = target.position if target else (0.,0.,0.)
            order = self.standoff.course(d.clock,p,point,None,[target]) if target else None
            point,p.throttle = order or (point,self.standoff.speed)
            p.point_at(point)
            return target

        s = self.own
        self.known = known = [t for t in d.sight.visible_hostiles(s) if t.visible]
        for t in known:
            s.last_seen[t.identity] = t.position,d.clock
        target = npc_target(s,known)
        operation = getattr(d,'objectives',None)
        if getattr(operation,'scripted',False):
            target = operation.priority(s,known) or target
        d._navigate(s,target,known)
        return d._gun_target(s,target,known) if target and d.guns else target

    def maintain(self,d,target):
        out = []
        c = d.consumables
        disabled = d.player.modules.until
        burning = self.own.fire.has_damage_over_time() if self.own else c.active_fire()
        if burning or ENGINE in disabled or RUDDER in disabled:
            # Fleet control also has to clear the per-ship fire/flood timers.
            out += d.handle(21,'\0'*4+chr(CONTROL))
        if c.recoverable and (c.recoverable>=d.full*.1 or d.hp<=d.full*.4):
            out += c.use(REPAIR)
        if self.evasion.torpedoes and not c.active(SONAR):
            out += c.use(SONAR)
        if target:
            self.last_contact = target,target.position,d.clock
            gap = distance(d.player.position,target.position)
            if gap>300. and d.player.throttle>.5 and not self.evasion.order:
                out += c.use(BOOST)
            if gap<=250. and d.gun_ready and max(d.gun_ready)>d.clock+2. and not d.xi.pending:
                out += c.use(RAPID)
            if d.tube_ready and min(d.tube_ready)>d.clock+15.:
                out += c.use(RELOADER)
        elif self.last_contact and not (c.active(RADAR) or c.active(SONAR)):
            # Search only around a recently lost contact, never its hidden pose.
            previous,point,at = self.last_contact
            alive = previous.hp>0 and not previous.reserve if self.own else d.enemy_hp>0
            if alive and d.clock-at<=6.:
                for kind in (RADAR,SONAR):
                    if distance(d.player.position,point)<=c.items.get(kind,{}).get('distShip',0.):
                        used = c.use(kind)
                        if used:
                            out += used
                            self.last_contact = None
                            break
        return out

    def artillery(self,d,target,delta):
        guns,p = d.guns,d.player
        if not guns or not target:
            return self.slots.update(d.w,p,None,None,delta,d.clock)[0]
        gap = distance(p.position,target.position)
        limit = d.xi.range(d.consumables.gun_range(guns['distance']),d.xi.burst_selected)
        aim = self.fire_control.aim(d,target,limit)
        rotation = delta*(4. if 10 in d.trainer.enabled else 1.)
        out,mounts = self.slots.update(d.w,p,target.identity,aim,rotation,d.clock)
        if not 1.<gap<=limit or distance(p.position,aim)>limit or d.xi.pending:
            return out
        out += self.fire_control.switch(d)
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
            out += d.fire_at(aim,sum(1<<i for i in clear),True)
        finally:
            d.goal = previous
        return out+self.fire_control.switch(d,after_shot=True)

    def torpedoes(self,d,target,delta):
        item,speed,reach,arming = d.tubes['ammo'][d.xi.tube_index]
        species = target.collider.species
        if species in self.tubes.ignored or species in TORPEDO_FILTERS.get(item,()):
            return []
        goal = torpedo_goal(d.player,target,speed,reach,arming)
        if goal is None:
            return []
        ammo = dict(speed=speed,range=reach,arming=arming)
        shot = self.tubes.track(d.player,target,delta,d.clock,d.tube_ready,ammo,goal)
        if shot is None:
            return []
        index,yaw,_ = shot
        return d.launch(1<<index,1,(math.sin(yaw),0.,math.cos(yaw)))

    def tick(self,d,delta):
        target = self.navigate(d)
        self.evasion.apply(d,self.own,self.known)
        out = self.maintain(d,target)
        out += self.artillery(d,target,delta)
        if target and d.tubes:
            out += self.torpedoes(d,target,delta)
        return out
