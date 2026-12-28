"""Per-battle player controls for the local 1219756 HUD."""
from arena_codec import select
from arena_effects import PLAYER

CHANNEL = 'offline_trainer'
AUTO_BATTLE = 13
TOGGLES = (2,4,7,8,9,10,AUTO_BATTLE)
COMMANDS = tuple(range(12))+(AUTO_BATTLE,)  # 12 and 14 are status replies only.


class Trainer(object):
    def __init__(self, ship, air):
        self.enabled = set()
        self.pilot = None
        self.sid = ship['sid']
        self.capacity = dict(air.pool)
        for g in air.groups:
            self.capacity[g['kind']] += g['count']
        self.saved_charges = {}
        self.last = {}

    def factor(self):
        return .1 if 4 in self.enabled else 1.

    def status(self, d, action=11):
        mask = sum(1<<k for k in self.enabled)
        data = '%d|%d|%d|%d|%d|%d' % (mask,action,d.hp,d.full,self.sid,bool(self.capacity))
        if action==6:
            data += '|' + ','.join('%s:%d'%item for item in sorted(d.air.pool.items()))
            data += '|' + ','.join('%d:%d'%(g['index'],g['count']) for g in d.air.groups if g['state']<=2)
        return [select(),d.w.method('Avatar','onChatMessage',[0,CHANNEL,'',data])]

    def refill(self, d, out):
        from arena_air import DISBANDED, READY
        air = d.air
        for kind, total in self.capacity.items():
            air.pool[kind] = max(0,total-sum(g['count'] for g in air.groups if g['kind']==kind))
        for group in air.groups:
            if group['state'] in (DISBANDED, READY) and group['count']<group['maximum']:
                air._service(d.w,out,group)

    def batteries(self, d, ratio):
        rows = [d.gun_ready,d.tube_ready]
        if hasattr(d,'fleet'):
            rows.append(d.fleet.ships[PLAYER].secondary_ready)
        else:
            rows.append(d.secondaries.ready.get(PLAYER,[]))
        for row in rows:
            for i,deadline in enumerate(row):
                if deadline>d.clock:
                    row[i] = d.clock+(deadline-d.clock)*ratio
        if not ratio:
            d.tube_spent[:] = [0]*len(d.tube_spent)

    def repair(self,d):
        d.player.modules.health.clear()
        d.player.modules.credit.clear()
        if hasattr(d,'fleet'):
            fire = d.fleet.ships[PLAYER].fire
            return fire.clear(max(d.clock,fire.immune_until))
        c = d.consumables
        return c._player([c._extinguish()])+d.player.modules.repair(d.w,d.clock,True)

    def toggle(self,d,k):
        from arena_air import PREPARING
        out = []
        enabling = k not in self.enabled
        if k==AUTO_BATTLE:
            from arena_autobattle import AutoBattle
            if enabling:
                self.pilot = AutoBattle(d)
            else:
                out += self.pilot.release(d)
                self.pilot = None
        self.enabled.symmetric_difference_update([k])
        if k==2 and enabling:
            out += self.repair(d)
        elif k==4:
            self.batteries(d,.1 if enabling else 10.)
            out += [select(PLAYER)]+d.reload_modifiers(d.player.reload_factor)+[select()]
        elif k==7:
            for g in d.air.groups:
                if g['state']==PREPARING and g['ready_at']>d.air.clock:
                    g['ready_at'] = d.air.clock+(g['ready_at']-d.air.clock)*(.1 if enabling else 10.)
            d.air.trainer_prep = .1 if enabling else 1.
        elif k==8:
            c = d.consumables
            if enabling:
                self.saved_charges = dict(c.charges)
                for kind in c.items:
                    c.charges[kind] = -1
                    c.ready[kind] = max(d.clock,c.ends.get(kind,0.))
            else:
                c.charges.update(self.saved_charges)
        elif k==9:
            d.effects.trainer_spread = .1 if enabling else 1.
        return out

    def command(self,d,k):
        if d.hp<=0 or d.outcome or k not in COMMANDS:
            return []
        if d.clock-self.last.get(k,-10.)<.15:
            return []
        self.last[k] = d.clock
        out = []
        if k in (6,7) and not self.capacity:
            return self.status(d,12)
        if k==AUTO_BATTLE and (d.player_species=='AirCarrier' or getattr(d,'trial',False)
                               or not (d.guns or d.tubes)):
            return self.status(d,14)
        if k==0:
            for key in sorted(self.enabled):
                out += self.toggle(d,key)
        elif k in TOGGLES:
            out += self.toggle(d,k)
        elif k==1:
            d.hp = d.full
            if hasattr(d,'fleet'):
                d.fleet.ships[PLAYER].hp = d.full
            c = d.consumables
            c.recoverable = c.partial = 0
            out += c._player([c._message('health',float(d.full)),c._message('regenerationHealth',0.)])
        elif k==3:
            out += self.repair(d)
        elif k==5:
            self.batteries(d,0.)
        elif k==6:
            self.refill(d,out)
        return out+self.status(d,k)
