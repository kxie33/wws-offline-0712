"""Enemy hull fires and damage control for the local Ocean simulation."""
from arena_codec import select
from arena_effects import CATALOG, PLAYER, BOT, MAIN
from arena_skills import fire_probability, flood_probability
from import_stats import flood_catalog


class EnemyFires(object):
    def __init__(self, duel, ship):
        self.duel = duel
        self.nodes = ship['fire']
        self.until = [0.] * len(self.nodes)
        self.next_tick = [0.] * len(self.nodes)
        self.fraction = [0.] * len(self.nodes)
        self.heat = 0.
        self.control = ship['consumables'].get(0)  # CrashCrew
        self.charges = self.control['numConsumables'] if self.control else 0
        self.control_at = None
        self.immune_until = self.control_ready = 0.
        self.flood_params = ship['flood']
        self.flood_until = self.flood_next = self.flood_heat = self.flood_fraction = 0.

    def _visual(self):
        d = self.duel
        mask = sum(1 << i for i,t in enumerate(self.until) if t > d.clock)
        if self.flood_until > d.clock:
            mask |= 128  # 1219756 FLOOD_NODE_ID = MAX_BURN_NODES_COUNT = 7
        times = [max(0.,t-d.clock) for t in self.until]
        return [select(BOT),d.w.property('Vehicle','burningFlags',mask),
                d.w.method('Vehicle','setTimesToBurn',[times]),select()]

    def impact(self, item):
        d, now = self.duel, self.duel.clock
        factors = d.modules[PLAYER].factors
        projectiles = flood_catalog(CATALOG,getattr(d,'tubes',None),item)
        flooding = flood_probability(d.skills,item,projectiles,factors)
        if flooding:
            return self._flood(flooding)
        chance = fire_probability(d.skills,item,CATALOG,factors)
        free = next((i for i,t in enumerate(self.until) if t <= now),None)
        if d.outcome or free is None or not chance or now < self.immune_until:
            return []
        # The offline match accumulates chance rather than drawing random
        # numbers. Hull resistance and each node's damage/duration remain
        # the 1219756 values; hits on water and AP cannot add any heat.
        self.heat += min(1.,chance * self.nodes[free][0])
        if self.heat < 1.:
            return []
        self.heat -= 1.
        self.until[free] = now + self.nodes[free][2]
        self.next_tick[free] = now + 1.
        self.fraction[free] = 0.
        d.stats['fires'] += 1
        self._schedule_control()
        return self._visual() + [d.w.method('Avatar','onRibbon',[6])]

    def _schedule_control(self):
        now = self.duel.clock
        if self.control and self.charges and self.control_at is None:
            candidate = max(now,self.control_ready)+2.
            if candidate < max(self.until+[self.flood_until]):
                self.control_at = candidate

    def _flood(self,chance):
        d,now = self.duel,self.duel.clock
        if d.outcome or now < self.immune_until:
            return []
        self.flood_heat += min(1.,chance*self.flood_params[0])
        if self.flood_heat < 1.:
            return []
        self.flood_heat -= 1.
        already = self.flood_until > now
        self.flood_until = now+self.flood_params[2]
        if not already:
            self.flood_next,self.flood_fraction = now+1.,0.
        d.stats['floods'] += 1
        self._schedule_control()
        out = self._visual()
        if already:
            out += [select(BOT),d.w.method('Vehicle','reflood',[]),select()]
        return out+[d.w.method('Avatar','onRibbon',[7])]

    def tick(self):
        d, now = self.duel, self.duel.clock
        if d.outcome:
            return []
        out, changed, damage, ticks = [], False, 0, 0
        stop = min(now,self.control_at) if self.control_at is not None else now
        for i, until in enumerate(self.until):
            if not until:
                continue
            last = min(stop,until)
            count = max(0,int(last-self.next_tick[i]+1.+1e-7))
            if count:
                self.next_tick[i] += count
                self.fraction[i] += d.enemy_full * self.nodes[i][1] * count
                amount = int(self.fraction[i]+1e-7)
                self.fraction[i] -= amount
                damage += amount
                ticks += count
            if until <= stop:
                self.until[i] = 0.
                changed = True
        if damage:
            out += d.score(True,damage,MAIN,ticks,'fire')
        if self.flood_until and not d.outcome:
            last = min(stop,self.flood_until)
            count = max(0,int(last-self.flood_next+1.+1e-7))
            if count:
                self.flood_next += count
                self.flood_fraction += d.enemy_full*self.flood_params[1]/100.*count
                amount = int(self.flood_fraction+1e-7)
                self.flood_fraction -= amount
                if amount:
                    out += d.score(True,amount,MAIN,count,'flood')
            if self.flood_until <= stop:
                self.flood_until = 0.
                changed = True
        if d.outcome:
            return out
        if self.control_at is not None and not any(self.until) and not self.flood_until:
            self.control_at = None
        if self.control_at is not None and now >= self.control_at:
            began = self.control_at
            self.control_at = None
            if self.charges > 0:
                self.charges -= 1
            self.immune_until = began+self.control['workTime']
            self.control_ready = self.immune_until+self.control['reloadTime']
            self.until[:] = [0.] * len(self.until)
            self.heat = 0.
            self.flood_until = self.flood_heat = 0.
            out += [select(BOT),d.w.method('Vehicle','consumableUsed',
                     [0,float(self.control['workTime'])]),select()]
            out += d.bot.modules.repair(d.w,now,True)
            changed = True
        if changed:
            out += self._visual()
        return out
