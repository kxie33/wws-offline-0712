"""One-match consumables. Resolve fitted IDs without changing port inventory."""
from arena_balance import KLEIN, HIEI_ABILITIES, HIEI_REPAIRS, SEKIRYU_CONTROL
from arena_air import Catapult, READY
import sekiryu
from arena_codec import select
from arena_effects import CATALOG, PLAYER
from port_ships import SHIPS, _installed, HIEI, HIEI_SHIELD


# mbea0a802 ConsumablesTypes. The UI passes the type, not the hotkey slot.
CONTROL, SCOUT, DEFENSE, BOOST, RAPID, REPAIR, FIGHTER, RELOADER = 0, 1, 2, 3, 5, 9, 10, 12
SMOKE, SONAR, RADAR = 7, 11, 13
SHIELD = 20
TYPE = {'trigger6':19, 'invulnerable': SHIELD, 'crashCrew': CONTROL, 'regenCrew': REPAIR, 'speedBoosters': BOOST,
        'artilleryBoosters': RAPID, 'airDefenseDisp': DEFENSE, 'torpedoReloader': RELOADER,
        'scout': SCOUT, 'fighter': FIGHTER, 'smokeGenerator': SMOKE, 'sonar': SONAR, 'rls': RADAR}


def fitted(sid, row, modules=None):
    active = {}
    from arena_balance import KONGO, MYOKO, MUSASHI, YAMATO, TAKAO
    actual = sid
    sid = HIEI if sid in KONGO else TAKAO if sid in MYOKO else YAMATO if sid==MUSASHI else sid
    installed = row[3][2][0]
    if sid==3560912592:
        from port_ships import yamato_abilities
        installed = yamato_abilities(installed)
    variants = CATALOG['abilities'].get(str(sid), {})
    for slot, options in enumerate(SHIPS[actual]['abilities']):
        if not options:
            continue
        selected = installed[slot] if slot < len(installed) else 0
        spec = variants.get(str(selected or options[0]), {})
        if sid in (HIEI,3560912592) and (selected or options[0]) == HIEI_SHIELD:
            spec = dict(KLEIN)
        if sid in (HIEI,3560912592):
            key = selected or options[0]
            if key in HIEI_ABILITIES:
                spec = dict(HIEI_ABILITIES[key][2])
            elif key in HIEI_REPAIRS:
                spec = dict(HIEI_REPAIRS[key])
        if sid in (3552491216,3542005456) and slot==0 and (selected or options[0])==4293042096:
            spec = dict(spec,reloadTime=60.)
        if sid==3542005456 and slot==1 and (not selected or selected in (4290944944,options[0])):
            spec = dict(HIEI_ABILITIES[options[0]][2])
        if sid in (3552491216,3542005456) and slot==2:
            spec = dict(HIEI_ABILITIES[options[0]][2])
        if sid in (3552491216,3542005456) and slot==4:
            spec = dict(KLEIN)
        if (sid in (3552491216,3542005456) and slot==3) or (sid==YAMATO and slot==1):
            premium=selected in (options[-1],4283604912)
            spec=dict(HIEI_REPAIRS[4283604912 if premium else 4291993520])
        from arena_balance import HARUNA, FIELD
        if actual==sekiryu.SHIP and slot==1:
            spec = dict(KLEIN,numConsumables=4)
        if actual==sekiryu.SHIP and slot==2:
            spec = dict(sekiryu.SPEC,nanoFactory=True)
        if actual==HARUNA and slot==4:
            spec = dict(FIELD,repairField=True)
        if actual==3555669712 and slot==4:
            spec = dict(consumableType='trigger6',workTime=20.,reloadTime=20.,numConsumables=5)
        kind = TYPE.get(spec.get('consumableType'))
        if actual==sekiryu.SHIP and kind==CONTROL:
            spec = dict(spec,reloadTime=spec['reloadTime']*SEKIRYU_CONTROL)
        if sid==3560912592 and kind==SHIELD:
            spec = dict(spec,workTime=30.)
        if sid==3560912592 and kind==REPAIR:
            spec = dict(spec,reloadTime=60.,workTime=30.,fullRecovery=True)
        if kind in (SCOUT,FIGHTER):
            hull = (modules or _installed(SHIPS[sid],row[2]))['_Hull']
            prep = CATALOG['catapults'].get(str(sid),{}).get(str(hull))
            if prep is None or str(spec.get('plane')) not in CATALOG['floatplanes']:
                continue
            spec = dict(spec,prep=prep)
        if kind is not None:
            active[kind] = spec
    return active


class NpcSmoke(object):
    """React to sustained detection or damage, using the fitted generator."""
    def __init__(self, spec):
        self.spec = spec
        self.charges = spec['numConsumables']
        self.ready = 0.
        self.exposed = None

    def tick(self, duel, ship):
        now = duel.clock
        if not self.charges or now < self.ready or ship.hp <= 0:
            return []
        if not duel.sight.is_spotted(1-ship.team,ship) or duel.smoke.contains(ship.position):
            self.exposed = None
            return []
        if self.exposed is None:
            self.exposed = now
        if now-self.exposed < (2. if ship.hp < ship.full*.95 else 6.+ship.identity%6):
            return []
        return self.release(duel,ship)

    def release(self, duel, ship):
        now = duel.clock
        if not self.charges or now < self.ready or ship.hp<=0:
            return []
        if not duel.smoke.start(ship.identity,now,ship.position,self.spec):
            return []
        self.exposed = None
        if self.charges > 0:
            self.charges -= 1
        duration = float(self.spec['workTime'])
        self.ready = now+duration+self.spec['reloadTime']
        print('npc smoke ship=%d team=%d time=%.1f remaining=%d' %
              (ship.identity,ship.team,now,self.charges))
        return [select(ship.identity),duel.w.method('Vehicle','consumableUsed',[SMOKE,duration]),select()]


class NpcRepairParty(object):
    def __init__(self, identity, ship):
        self.identity = identity
        self.full = ship['hp']
        self.spec = ship['consumables'].get(REPAIR)
        self.charges = self.spec['numConsumables'] if self.spec else 0
        self.ends = self.ready = 0.
        self.recoverable = self.restored = 0
        self.partial = 0.

    def damage(self, w, amount, source, hp, budget=None):
        if not self.spec or not hp or not amount:
            return []
        if self.spec.get('fullRecovery'):
            budget = amount
        elif budget is None:
            budget = amount if source in ('fire','flood') else amount//2
        updated = min(self.full-hp,self.recoverable+budget)
        if updated == self.recoverable:
            return []
        self.recoverable = updated
        return [select(self.identity),w.property('Vehicle','regenerationHealth',float(updated)),select()]

    def tick(self, w, previous, now, hp):
        if not self.spec or not hp:
            return hp,[]
        rate = self.full*self.spec['regenerationHPSpeed']
        if previous < self.ends and self.recoverable:
            self.partial += rate*(min(now,self.ends)-previous)
            amount = min(self.recoverable,self.full-hp,int(self.partial+1e-7))
            self.partial = self.partial-amount if amount < self.recoverable else 0.
            if amount:
                self.recoverable -= amount
                self.restored += amount
                hp += amount
                return hp,[select(self.identity),w.property('Vehicle','health',float(hp)),
                           w.property('Vehicle','regenerationHealth',float(self.recoverable)),
                           w.property('Vehicle','regeneratedHealth',float(self.restored)),select()]
        duration = self.spec['workTime']
        # Spend a charge when it can heal a full cycle, or earlier at low HP.
        if (self.charges and now>=self.ready and self.recoverable and
                (self.recoverable>=max(1,int(rate*duration)) or hp<=self.full*.4)):
            if self.charges>0:
                self.charges -= 1
            self.partial = 0.
            self.ends = now+duration
            self.ready = self.ends+self.spec['reloadTime']
            return hp,[select(self.identity),w.method('Vehicle','consumableUsed',[REPAIR,float(duration)]),select()]
        return hp,[]


class Consumables(object):
    """Local effects and cooldowns, measured on the same clock as movement."""
    def __init__(self, duel, ship):
        self.duel = duel
        self.items = ship.get('consumables',{})
        for kind in (SCOUT,FIGHTER):
            if kind in self.items and not duel.air.groups:
                spec = self.items[kind]
                params = dict(CATALOG['floatplanes'][str(spec['plane'])])
                skill = ship.get('skills',{}).get(31,{})
                for field in ('move','spin'):
                    params[field] *= skill.get('consumablePlaneSpeedCoefficient',1.)
                duel.air.catapults = [Catapult(spec['plane'],params,spec['prep'],duel.air.owner,i)
                                       for i in xrange(1+int(skill.get('additionalConsumablePlane',0)))]
                duel.air.catapult = duel.air.catapults[0]
                break
        self.charges = {k:v['numConsumables'] for k,v in self.items.items()}
        self.ready = {}
        self.ends = {}
        self.factory = self.items.get(19,{}).get('nanoFactory',False)
        self.field = self.items.get(19,{}).get('repairField',False)
        self.field_fraction = {}
        self.maximum = duel.player.maximum
        self.recoverable = self.restored = 0
        self.partial = 0.
        self.burning_until = self.next_fire = 0.
        self.ignition = 0

    def eclipse(self):
        return not self.factory and not self.field and self.active(19)

    def repair_field(self,previous):
        d=self.duel
        if not self.field or 19 not in self.ends or not hasattr(d,'fleet'):
            return []
        dt=max(0.,min(d.clock,self.ends[19])-previous)
        out=[]
        x,_,z=d.player.position
        for ally in d.fleet.living(0):
            if ally.identity==PLAYER or ally.hp>=ally.full:
                continue
            a,_,b=ally.position
            if (x-a)**2+(z-b)**2>150.**2:
                continue
            value=self.field_fraction.get(ally.identity,0.)+ally.full*.006*dt
            self.field_fraction[ally.identity]=value-int(value)
            if int(value):
                ally.hp=min(ally.full,ally.hp+int(value))
                out.extend([select(ally.identity),d.w.property('Vehicle','health',float(ally.hp)),select()])
        return out

    def protected(self):
        return self.active(SHIELD) or 2 in self.duel.trainer.enabled

    def active(self,kind):
        return self.ends.get(kind,0.) > self.duel.clock

    def ship_search_range(self,kind,field='distShip'):
        if self.active(kind):
            return self.items[kind][field]
        return 0.

    def _message(self, name, value):
        return self.duel.w.property('Vehicle',name,value)

    def _call(self,name,*args):
        return self.duel.w.method('Vehicle',name,list(args))

    def _player(self,updates):
        if not updates:
            return []
        return [select(PLAYER)]+updates+[select()]

    def _extinguish(self):
        self.burning_until = self.next_fire = 0.
        self.duel.air.deck_fire(False)
        return self._message('burningFlags',0)

    def damage(self,amount,source,budget=None):
        d = self.duel
        out = []
        if REPAIR in self.items:
            if self.items[REPAIR].get('fullRecovery'):
                budget = amount
            elif budget is None:
                budget = amount if source in ('fire','flood') else amount//2
            self.recoverable += budget
            self.recoverable = min(d.full-d.hp,self.recoverable)
            out.append(self._message('regenerationHealth',float(self.recoverable)))
        if source=='main' and d.hp>0 and CONTROL in self.items:
            self.ignition += 1
            if not self.ignition%4 and not self.active(CONTROL) and not self.burning_until:
                duration = 18.*d.skills.get(2,{}).get('critTimeCoefficient',1.)
                self.burning_until = d.clock+duration
                self.next_fire = d.clock+1.
                d.air.deck_fire(True)
                out += [self._message('burningFlags',1),self._call('setTimesToBurn',[duration])]
        return self._player(out)

    def use(self,kind,needs_damage=True):
        d = self.duel
        spec = self.items.get(kind)
        if (not spec or d.outcome or not self.charges[kind] or self.ready.get(kind,0.)>d.clock
                or kind==CONTROL and needs_damage and not (self.active_fire() or d.player.modules.until)
                or kind==REPAIR and not self.recoverable
                or kind in (RAPID,SCOUT) and not d.guns
                or kind in (SCOUT,FIGHTER) and (not d.air.catapult or any(
                    c.group['state']!=READY for c in d.air.catapults))
                or kind==RELOADER and not any(t>d.clock+spec['torpedoReloadTime'] for t in d.tube_ready)):
            return []
        shares = None
        if kind==19 and self.factory:
            shares = sekiryu.production(d.air,d.trainer.capacity)
            if not shares:
                return []
        if self.charges[kind] > 0:
            self.charges[kind] -= 1
        if kind==19 and self.field:
            self.field_fraction.clear()
        self.ends[kind] = d.clock+spec['workTime']
        cooldown = 0. if 8 in d.trainer.enabled else spec['reloadTime']
        self.ready[kind] = self.ends[kind]+cooldown*d.xi.modifiers().get('allConsumableReloadTime',1.)
        out = [self._call('consumableUsed',kind,float(spec['workTime']))]
        if kind==CONTROL:
            out.append(self._extinguish())
        elif kind==REPAIR:
            self.partial = 0.
        elif kind==BOOST:
            d.player.maximum = self.maximum*(1.+spec['boostCoeff'])
            out.append(self._message('isOnForsage',1))
        elif kind==DEFENSE:
            d.air.aa_factor = max(1.,spec['auraCoeff'])
            d.aa = True
            d.air.aa = True
            out.append(self._message('isAntiAirMode',1))
        elif kind==RAPID:
            d.gun_ready = [self.gun_deadline(t-d.clock) if t>d.clock else t for t in d.gun_ready]
        elif kind==SMOKE:
            d.smoke.start(PLAYER,d.clock,d.player.position,spec)
        elif kind==RELOADER:
            seconds = spec['torpedoReloadTime']
            # 1219756 TorpedoReloader.startWork already sets the remaining
            # time for each eligible launcher. Another coefficient here would
            # also change the next reload of tubes that were ready.
            d.tube_ready = [min(t,d.clock+seconds) for t in d.tube_ready]
        out = self._player(out)
        # The hangar sync and every squadron service update target Avatar.
        # Finish the Vehicle batch before issuing any of those methods.
        if shares:
            sekiryu.build(d,out,shares)
        if kind==CONTROL:
            out += d.player.modules.repair(d.w,d.clock,True)
        if kind in (SCOUT,FIGHTER):
            for c in d.air.catapults:
                out += c.launch(d.w,d.air,self.ends[kind])
        if kind==DEFENSE:
            # AirDefense.setDispersionMode sends a toggle when it still sees
            # the disabled flag. Set it BEFORE Vehicle.consumableUsed.
            out = [select(),d.w.property('Avatar','useATBAandAirDefense',1)]+out
        return out

    def active_fire(self):
        return self.burning_until > self.duel.clock

    def gun_deadline(self,seconds):
        now = self.duel.clock
        if self.active(RAPID):
            speed = 1./self.items[RAPID]['boostCoeff']
            available = self.ends[RAPID]-now
            boosted = min(available,seconds/speed)
            seconds -= boosted*(speed-1.)
        return now+seconds

    def gun_range(self,original):
        return original*self.items[SCOUT]['artilleryDistCoeff'] if self.active(SCOUT) else original

    def lost_plane(self):
        # A destroyed floatplane ends its consumable immediately. Match the
        # client's interrupt -> endWork cooldown and permit a later launch.
        for kind in (FIGHTER,SCOUT):
            if self.active(kind):
                del self.ends[kind]
                self.ready[kind] = self.duel.clock+(0. if 8 in self.duel.trainer.enabled else self.items[kind]['reloadTime'])
                return self._player([self._call('onConsumableInterrupted',kind)])
        return []

    def tick(self,previous):
        d = self.duel
        out = []
        out += self.repair_field(previous)
        # The native HUD does not know the captain's extra Superintendent effect.
        if d.skills.get(17,{}).get('hieiCooldown'):
            for kind,ready in self.ready.items():
                if previous < ready <= d.clock and self.charges.get(kind):
                    out += [select(),d.w.method('Avatar','onChatMessage',[0,'offline_control_ready','',str(kind)])]
        if self.burning_until:
            ticks = 0
            while self.next_fire <= min(self.burning_until,d.clock):
                ticks += 1
                self.next_fire += 1.
            if ticks:
                damage = max(1,int(d.full*.002*d.xi.modifiers().get('vulnerabilityBurn',1.)))
                ticks = min(ticks,(d.hp+damage-1)//damage)
                out.extend(d.score(False,damage*ticks,count=ticks,source='fire'))
            if d.outcome:
                return out
            if d.clock >= self.burning_until:
                out.extend(self._player([self._extinguish()]))
        updates = []
        if REPAIR in self.ends and self.recoverable:
            dt = max(0.,min(d.clock,self.ends[REPAIR])-previous)
            self.partial += d.full * self.items[REPAIR]['regenerationHPSpeed'] * dt
            amount = min(self.recoverable,int(self.partial+1e-7),d.full-d.hp)
            if amount>0:
                self.partial -= amount
                self.recoverable -= amount
                d.hp += amount
                self.restored += amount
                d.stats['restored'] = self.restored
                updates += [self._message('health',float(d.hp)),
                            self._message('regenerationHealth',float(self.recoverable)),
                            self._message('regeneratedHealth',float(self.restored))]
        for kind,end in list(self.ends.items()):
            if end > d.clock:
                continue
            del self.ends[kind]
            if kind==BOOST:
                d.player.maximum = self.maximum
                updates.append(self._message('isOnForsage',0))
            elif kind==DEFENSE:
                d.air.aa_factor = 1.
                updates.append(self._message('isAntiAirMode',0))
        return out+self._player(updates)
