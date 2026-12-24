"""Equipped signals, not inventory entries, affect each battle exactly once."""
import unittest

from test_arena_duel import (AirWing, ArenaCodec, Duel, MIDWAY, MUSASHI, PLAYER, BOT,
                             _unfitted, native_ship)
from test_arena_collision import face
from arena_fitting import _fitting_modifiers
from arena_skills import fire_probability, flood_probability
from arena_consumables import REPAIR


def fitted(sid, *signals):
    row = _unfitted(True)
    row[3][1][0].extend(signals)
    return native_ship(dict(ships=[(sid, row)], crews=(0, [], ({},))), sid)


class BattleSignals(unittest.TestCase):
    def test_repair_and_cooldown_do_not_change_base_specs(self):
        before = fitted(MUSASHI)['consumables']
        after = fitted(MUSASHI, 4287459248, 4280119216)['consumables']
        self.assertGreater(before[REPAIR]['regenerationHPSpeed'], 0.)
        self.assertAlmostEqual(after[REPAIR]['regenerationHPSpeed'], before[REPAIR]['regenerationHPSpeed']*1.2)
        for slot, spec in before.items():
            self.assertAlmostEqual(after[slot]['reloadTime'], spec['reloadTime']*.95)
            self.assertEqual(after[slot]['workTime'], spec['workTime'])
        self.assertEqual(before, fitted(MUSASHI)['consumables'])

    def test_ship_aa_and_passive_aircraft_aa(self):
        before, after = fitted(MUSASHI), fitted(MUSASHI, 4278022064)
        self.assertTrue(before['aa'])
        for a,b in zip(before['aa'], after['aa']):
            self.assertAlmostEqual(b['strength'], a['strength']*1.1)
        row = _unfitted(True)
        bare = AirWing(MIDWAY,row)
        row[3][1][0].append(4278022064)
        flagged = AirWing(MIDWAY,row)
        self.assertTrue(any(g['params']['passive'] for g in bare.groups))
        for a,b in zip(bare.groups,flagged.groups):
            self.assertAlmostEqual(b['params']['passive'],a['params']['passive']*1.1)
            self.assertEqual(b['params']['aura'],a['params']['aura'])

    def test_he_caliber_boundary_ap_and_torpedoes(self):
        row = _unfitted(True)
        row[3][1][0].extend([4276973488,4275924912,4274876336,4284313520])
        f = _fitting_modifiers(row)
        catalog = dict(projectiles={'1':.1,'2':.1,'3':0.,'4':.2}, bombs={'4':{}},
                       shells={'1':dict(ammoType='HE',bulletDiametr=.139),
                               '2':dict(ammoType='HE',bulletDiametr=.14)},
                       floodProjectiles={'5':.3})
        skills = {8:dict(probabilityBonus=.02),4:dict(launcherCoefficient=.75)}
        self.assertAlmostEqual(fire_probability(skills,1,catalog,f),.12+1.005**2-1.)
        self.assertAlmostEqual(fire_probability(skills,2,catalog,f),.12+1.01**2-1.)
        self.assertEqual(fire_probability(skills,3,catalog,f),0.)
        self.assertAlmostEqual(fire_probability(skills,4,catalog,f),.22)
        self.assertAlmostEqual(flood_probability(skills,5,catalog,f),.6+1.04*1.15-1.)
        self.assertEqual(flood_probability(skills,2,catalog,f),0.)
        self.assertEqual(f['PMDetonationProb'],0.)

    def test_ram_uses_attacker_and_target_flags(self):
        ship = fitted(MUSASHI,4288507824)
        bot = fitted(MUSASHI)
        d = Duel(ArenaCodec(),ship,bot,AirWing(MUSASHI,_unfitted(True)))
        face(d.player,d.bot)
        old = {PLAYER:d.player.position,BOT:d.bot.position}
        d.player.advance(.25)
        d.bot.advance(.25)
        damage = d.ship_contacts.resolve([d.player.collider,d.bot.collider],old,.25)
        self.assertEqual(damage,[(PLAYER,BOT,int(ship['hp']*1.5)),(BOT,PLAYER,int(bot['hp']*.8))])
