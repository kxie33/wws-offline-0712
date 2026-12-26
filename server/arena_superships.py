# coding: utf-8
"""Per-battle XI actions for a local player. No changes to global ship definitions."""
from __future__ import print_function
import math

from arena_codec import select
from arena_balance import ARP_VISUAL_SHIPS, arp_salvos
from arena_effects import PLAYER, BALLISTIC_METRES_PER_UNIT
from ship_extensions import PACKAGE

# Slots beyond the original consumable enum, used only by the offline ShipInput.
SPECIAL, ALTERNATE = 126, 125
NAMES = {
    'main_gun_accuracy': u'主炮精度',
    'main_gun_dist_accuracy': u'主炮射程与精度',
    'atba_firepower': u'副炮火力',
    'survivability': u'损管与防空',
    'he_penetration_boost': u'高爆弹强化',
    'consumables_reload_boost': u'航速与消耗品整备',
}


def needs_armor_rules(sid):
    """The arcade scoring path ignores the following XI ability attributes."""
    profile = PACKAGE.get('superShips',{}).get(str(sid),{})
    action = profile.get('burst') or profile.get('instructions') or {}
    return any(k in action.get('modifiers',{}) for k in
               ('GMPenetrationCoeffHE','GSPenetrationCoeffHE','artilleryKruppMultiplier'))


class SupershipActions(object):
    def __init__(self,duel,sid):
        self.d = duel
        profile = PACKAGE.get('superShips',{}).get(str(sid),{})
        self.panel_ship = PACKAGE.get('port',{}).get(str(sid),{}).get('index','')
        self.burst = profile.get('burst')
        self.instructions = profile.get('instructions')
        tubes = duel.tubes or {}
        selectable = profile or tubes.get('deepWaterIndex') == 1 or tubes.get('switchable')
        self.alternate = selectable and tubes.get('ammoPower')
        self.keys = ('F' if self.burst or self.instructions else '')+('G' if self.alternate else '')
        # Some clients deliver both the mapped and raw key to ShipInput in
        # one update. Do not toggle twice or restart the same reload twice.
        self.auto_he = sid in ARP_VISUAL_SHIPS
        if self.auto_he:
            self.burst = dict(burstReloadTime=1.5, fullReloadTime=duel.guns['delay'], modifiers={})
        self.previous = None
        self.cycle = 0.
        self.last_input = {}
        self.burst_selected = False
        self.pending = []
        self.tube_index = 0
        self.progress = self.ends = 0.
        self.decay_at = None
        self.main = self.secondary = self.potential = 0
        self.gains = {}
        self.name = ''
        if self.instructions:
            self.name = NAMES[self.instructions['rageModeName']]
            for key,row in self.instructions.items():
                if not key.startswith('GameLogicTrigger'):
                    continue
                action = next(v for k,v in row.items() if k.startswith('Action'))
                source = next(v for k,v in row.items() if k.startswith('Activator'))
                self.gains[action['progressName']] = action['progress']
                if source['type']=='PotentialDamageActivator':
                    self.potential_step = source['potentialDamageShift']
                    duel.effects.track_potential = True

    def _shots_count(self):
        if self.auto_he:
            return arp_salvos(self.d.guns,self.d.guns['ammoTypes'][self.d.ammo])
        return (self.burst or {}).get('shotsCount',0)

    def _hud(self):
        """One small local snapshot. Durations are in simulation seconds."""
        d = self.d
        mode = (self.instructions or {}).get('rageModeName','burst' if self.burst else 'torpedo')
        next_decay = -1 if self.decay_at is None else int(math.ceil(max(0.,self.decay_at-d.clock)))
        gun = max(0.,min(d.gun_ready or [0.])-d.clock) if self.burst else 0.
        tube = max(0.,min(d.tube_ready or [0.])-d.clock) if self.alternate else 0.
        # Reconcile the local countdown on each second boundary, not per frame.
        # Repeating an unchanged snapshot is unnecessary, including in a fleet.
        return '|'.join(str(v) for v in (
            self.keys,mode,round(self.progress,3),int(math.ceil(max(0.,self.ends-d.clock))),
            (self.instructions or {}).get('boostDuration',0),next_decay,
            (self.instructions or {}).get('decrementCount',0),int(self.burst_selected),
            self._shots_count(),len(self.pending),
            int(math.ceil(gun)),round(self.cycle,2),self.tube_index,
            round(d.tubes['ammo'][self.tube_index][2]*.03,1) if self.alternate else 0,
            int(math.ceil(tube)),round(d.torp_reload*d.torpedo_reload(),2),self.panel_ship))

    def status(self,text=u''):
        current = self._hud()
        if not text and current==self.previous:
            return []
        self.previous = current
        if self.d.trace_battle and text:
            print('XI status',round(self.d.clock,2),self.keys,text.encode('utf8'))
        return [select(),self.d.w.method('Avatar','onChatMessage',[0,'offline_xi',text,current])]

    def tick(self):
        if self.auto_he:
            return self._advance()
        if not self.keys:
            return []
        out = self._advance()
        if self.d.hp and not self.d.outcome:
            out += self.status()
        return out

    def initial(self):
        if self.auto_he:
            return []
        parts = []
        if self.burst:
            parts.append(u'F 切换连发（%d 轮）'%self.burst['shotsCount'])
        if self.instructions:
            parts.append(u'%s · 指令蓄满后按 F 激活'%self.name)
        if self.alternate:
            parts.append(u'G 普通雷 / 深水雷（换弹重新装填）' if self.d.tubes.get('deepWaterIndex') == 1
                         else u'G 切换鱼雷类型')
        return self.status(u'　'.join(parts)) if parts else []

    def modifiers(self):
        if self.instructions and self.ends>self.d.clock:
            return self.instructions['modifiers']
        return {}

    def secondary_modifiers(self):
        if self.burst_selected:
            return {k:v for k,v in self.burst['modifiers'].iteritems() if k.startswith('GS')}
        return self.modifiers()

    def change(self,command):
        d = self.d
        if not d.hp or d.outcome:
            return []
        if command not in (SPECIAL, ALTERNATE) or d.clock-self.last_input.get(command,-1.) < .15:
            return []
        self.last_input[command] = d.clock
        if command==ALTERNATE:
            if not self.alternate:
                return []
            self.tube_index = 1-self.tube_index
            # Stock setTubeAmmo starts the reload on that tube in this client.
            out = [select(PLAYER)]
            for index in xrange(len(d.tube_ready)):
                d.tube_ready[index] = d.clock+d.torp_reload*d.torpedo_reload()
                out.append(d.w.method('Vehicle','setAmmoTorpedoTube',[index,self.tube_index]))
            ammo = d.tubes['ammo'][self.tube_index]
            if d.tubes.get('deepWaterIndex') == 1:
                label = u'深水雷' if self.tube_index else u'普通雷'
                return out+self.status(u'%s · %.1f 公里 · %g 节 · 重新装填'%(label,ammo[2]*.03,ammo[1]))
            return out+self.status(u'鱼雷类型 %d · %.1f 公里 · 重新装填'%
                                   (self.tube_index+1,ammo[2]*.03))
        if self.auto_he or command!=SPECIAL:
            return []
        if self.burst:
            if self.pending:
                return self.status(u'连发进行中')
            self.burst_selected = not self.burst_selected
            if not self.burst_selected:
                return self.status(u'已切换为普通射击')
            return self.status(u'已开启连发 · %d 轮 · 装填 %g 秒'%
                               (self.burst['shotsCount'],self.burst['fullReloadTime']))
        if not self.instructions:
            return []
        if self.ends>d.clock:
            return self.status(u'%s · 剩余 %d 秒'%(self.name,math.ceil(self.ends-d.clock)))
        if self.progress<100.:
            return self.status(u'%s · 战斗指令 %d%%'%(self.name,self.progress))
        self.progress,self.decay_at = 0.,None
        self.ends = d.clock+self.instructions['boostDuration']
        self._apply()
        return self.status(u'%s已生效 · %g 秒'%(self.name,self.instructions['boostDuration']))

    def _apply(self):
        mods = self.modifiers()
        self.d.player.instruction_speed = mods.get('speedCoef',1.)
        self.d.air.instruction_aa = mods.get('AAAuraDamage',{}).get('Battleship',1.)

    def range(self,normal,burst=False):
        if burst:
            cap = self.burst['modifiers'].get('GMMaxDistAbsoluteCap')
            return min(normal,cap/BALLISTIC_METRES_PER_UNIT) if cap else normal
        return normal*self.modifiers().get('GMMaxDist',1.)

    def burst_reload(self,ammo):
        guns=self.d.guns
        base=self.burst['fullReloadTime']*guns.get('reloadFactor',1.)
        if guns.get('apBurst') and guns['ammoTypes'][ammo]=='AP':
            base*=guns['apReloadRatio']
        return base

    def begin(self,mounts,aim):
        """Freeze each burst's selected ammunition, with a cooldown per mount."""
        d = self.d
        interval = self.burst['burstReloadTime']
        count = self._shots_count()
        reload_time = self.burst_reload(d.ammo)
        end = d.consumables.gun_deadline(reload_time*d.main_reload())+(count-1)*interval
        self.cycle = end-d.clock
        for i in mounts:
            d.gun_ready[i] = end
        for step in xrange(1,count):
            self.pending.append((d.clock+step*interval,mounts,aim,d.ammo,step==count-1))
        return self._repeat(mounts,aim,d.ammo,False)+([] if self.auto_he else self.status())

    def _repeat(self,mounts,aim,ammo,last):
        d = self.d
        reload_time = (self.burst_reload(ammo) if last else self.burst['burstReloadTime'])
        guns = d.guns
        if 'alternate' in self.burst:
            guns = dict(guns,ammo=self.burst['alternate'])
        return d.fire_group(mounts,aim,guns,ammo,self.burst['modifiers'],reload_time)

    def _advance(self):
        d = self.d
        if d.outcome or not d.hp:
            self.pending = []
            return []
        if self.burst:
            out = []
            while self.pending and self.pending[0][0]<=d.clock+1.e-7:
                _,mounts,aim,ammo,last = self.pending.pop(0)
                out += self._repeat(mounts,aim,ammo,last)
            return out
        if not self.instructions:
            return []
        main,secondary = d.stats['mainHits'],d.stats['secondaryHits']
        potential = int(d.effects.potential/self.potential_step) if 'default' in self.gains else 0
        gain = ((main-self.main)*self.gains.get('main_gun_hit',0.)+
                (secondary-self.secondary)*self.gains.get('atba_hit',0.)+
                (potential-self.potential)*self.gains.get('default',0.))
        self.main,self.secondary,self.potential = main,secondary,potential
        if self.ends:
            if d.clock<self.ends:
                return []
            self.ends=0.
            self._apply()
            return self.status(u'%s结束 · 战斗指令重新蓄力'%self.name)
        old = self.progress
        if gain>0.:
            self.progress = min(100.,round(old+gain,6))
            self.decay_at = d.clock+self.instructions['decrementDelay']
        elif self.decay_at is not None and d.clock>=self.decay_at:
            period = self.instructions['decrementPeriod']
            ticks = 1+int((d.clock-self.decay_at)/period)
            self.progress = max(0.,old-ticks*self.instructions['decrementCount'])
            self.decay_at = self.decay_at+ticks*period if self.progress else None
        if old<100.<=self.progress:
            return self.status(u'%s就绪 · 按 F 激活'%self.name)
        if old==100. and self.progress<old:
            return self.status(u'战斗指令开始衰减 · %d%%'%self.progress)
        return []

