# coding: utf-8
"""Live 1219756 commander talents. One instance per battle, across all waves."""
from __future__ import print_function

from arena_air import PREPARING
from arena_codec import select
from arena_effects import PLAYER

YAMAMOTO, HALSEY = 4275218128, 4187138032
FIRST_BLOOD, WARRIOR, SUPPORT, DOUBLE_KILL = 4277330864, 4269990832, 4288865200, 4293059504


class Talents(object):
    def __init__(self, captain):
        self.captain = captain
        self.first_loss = self.last_kill = None
        self.main = self.torpedo = self.concealment = 1.
        self.heal_until = self.fraction = 0.
        self.support = set()
        self.activated = set()

    def notify(self, d, medal, text):
        self.activated.add(medal)
        name = u'山本五十六' if self.captain==YAMAMOTO else u'哈尔西'
        print('ocean talent', self.captain, medal, round(d.clock,2))
        # The native skill handler updates charges, skillsReloadCoeffs and
        # visibility from the achievement ID. Do not apply those twice via
        # setModifierCoef* or increaseConsumableCount.
        return [select(PLAYER),d.w.method('Vehicle','onSkillActivated',[medal]),
                d.w.method('Vehicle','uniqueSkillActivated',[]),select(),
                d.w.method('Avatar','onChatMessage',[0,'offline_fleet_team',
                           text.encode('utf-8'),name.encode('utf-8')])]

    def accelerate(self, d, main, torpedo, service):
        self.main,self.torpedo = main,torpedo
        for row,factor in ((d.gun_ready,main),(d.tube_ready,torpedo)):
            for index,end in enumerate(row):
                if end>d.clock:
                    row[index] = d.clock+(end-d.clock)*factor
        if d.air.groups:
            d.air.prep_factor *= service
            for group in d.air.groups:
                if group['state']==PREPARING and group['ready_at']>d.clock:
                    group['ready_at'] = d.clock+(group['ready_at']-d.clock)*service

    def reserve(self, d):
        # An exhausted finite consumable is still eligible. Unlimited ones
        # stay unlimited, even if the trainer is temporarily overriding stock.
        charges = d.trainer.saved_charges if 8 in d.trainer.enabled else d.consumables.charges
        for kind,n in charges.items():
            if n>=0 and d.consumables.items[kind]['numConsumables']>0:
                charges[kind] += 1
        return self.notify(d,FIRST_BLOOD,u'首杀 · 每种有限次消耗品增加 1 次')

    def impact(self, d, owner, target, killed):
        """Called only after ShipRegistry accepts and credits enemy damage."""
        if d.hp<=0:
            return []
        if self.captain==YAMAMOTO and killed:
            if self.first_loss is None:
                self.first_loss = d.clock
            if owner!=PLAYER:
                return []
            # PCH016 explicitly permits near-simultaneous first kills.
            if FIRST_BLOOD not in self.activated and d.clock-self.first_loss<=.7000001:
                return self.reserve(d)
            if d.kills==5 and WARRIOR not in self.activated:
                self.accelerate(d,.66,.84,.84)
                self.heal_until = d.clock+120.
                return self.notify(d,WARRIOR,u'五杀 · 主炮装填时间 -34%，鱼雷装填和舰载机整备时间 -16%，持续修复 120 秒')
        if self.captain!=HALSEY or owner!=PLAYER:
            return []
        out = []
        if SUPPORT not in self.activated and target not in self.support:
            damage = sum(d.fleet.damage[PLAYER,target].values())
            if damage*5>=d.fleet.ships[target].ship['hp']:
                self.support.add(target)
                if len(self.support)==6:
                    self.accelerate(d,.8,.9,.8)
                    out += self.notify(d,SUPPORT,u'重创六舰 · 主炮装填和舰载机整备时间 -20%，鱼雷装填时间 -10%')
        if killed:
            if self.last_kill is not None and d.clock-self.last_kill<=10.0000001:
                self.last_kill = None
                self.concealment *= .9
                d.sight.invalidate_contacts()
                d.map_at = d.clock
                out += self.notify(d,DOUBLE_KILL,u'双杀 · 对海和对空基础被发现距离再降低 10%')
            else:
                self.last_kill = d.clock
        return out

    def recover(self, d, previous):
        if previous>=self.heal_until or d.hp<=0:
            return []
        dt = min(d.clock,self.heal_until)-previous
        self.fraction += dt*d.full*.004
        whole = int(self.fraction+1.e-7)
        self.fraction -= whole
        amount = min(d.full-d.hp,whole)
        if amount<=0:
            return []
        d.hp += amount
        c = d.consumables
        c.recoverable = min(c.recoverable,d.full-d.hp)
        c.restored += amount
        d.stats['restored'] = c.restored
        return c._player([c._message('health',float(d.hp)),
                          c._message('regenerationHealth',float(c.recoverable)),
                          c._message('regeneratedHealth',float(c.restored))])
