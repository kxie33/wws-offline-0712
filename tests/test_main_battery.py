"""Main shell integration with disposable loadouts and no client process."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))

import arena_effects as effects
import arena_skills
import main_battery
import port_ships
from arena_armor import shell_result
from arena_codec import ArenaCodec
from arena_duel import Driver, _npc_can_penetrate
from port_arena import native_ship


class MainBattery(unittest.TestCase):
    def test_slot_order_and_stale_bank(self):
        original = dict(ammoTypes=['HE', 'AP'], ammo=[[5, 710., 0, 0], [6, 820., 0, 0]])
        bank = dict(previous=[5, 6], slots=[[8, 'ap'], [9, 'he']])
        data = dict(banks={'1/2/3': bank}, rounds=dict(ap=dict(bulletSpeed=750., ammoType='AP'),
                                                      he=dict(bulletSpeed=805., ammoType='HE')))
        self.assertIs(main_battery.fit(data, original, 1, 2, 4), original)
        fitted = main_battery.fit(data, original, 1, 2, 3)
        self.assertEqual(fitted['ammoTypes'], ['AP', 'HE'])
        self.assertEqual(fitted['ammo'], [[8, 750., 0, 0], [9, 805., 0, 0]])
        bank['slots'] = [['HE', None], [8, 'ap']]
        self.assertEqual(main_battery.fit(data, original, 1, 2, 3)['ammo'][0], original['ammo'][0])
        bank['slots'] = [[8, 'ap']]
        self.assertEqual(main_battery.fit(data, original, 1, 2, 3)['ammoTypes'], ['AP'])
        self.assertEqual(original['ammoTypes'], ['HE', 'AP'])
        bank['previous'] = [9]
        self.assertRaises(ValueError, main_battery.fit, data, original, 1, 2, 3)

    def test_equal_thickness_only_for_modern_he(self):
        he = dict(ammoType='HE', alphaDamage=2000., alphaPiercingHE=32.)
        hit = dict(plate=32., angle=0., at=0., name='Cas_Side', material=65597)
        self.assertEqual(shell_result(he, [hit], 800.)['kind'], 'shatter')
        he['inclusiveHE'] = True
        self.assertEqual(shell_result(he, [hit], 800.)['kind'], 'penetration')
        self.assertEqual(shell_result(he, [dict(hit, plate=33.)], 800.)['kind'], 'shatter')

    def test_ai_cache_separates_shared_client_ids(self):
        shell = dict(bulletSpeed=800., bulletDiametr=.2, bulletKrupp=2000.,
                     bulletAirDrag=.3, bulletMass=100.)
        args = (150., 1., {'plates': {'13': 100.}})
        self.assertTrue(_npc_can_penetrate(100, shell, *args))
        self.assertFalse(_npc_can_penetrate(100, dict(shell, bulletKrupp=5.), *args))

    @unittest.skipUnless(effects.MAIN_BATTERY, 'optional local overlay')
    def test_all_fitted_projectiles(self):
        overlay = effects.MAIN_BATTERY
        for key, bank in overlay['banks'].items():
            sid, hull, art = key.split('/')
            self.assertNotIn(int(sid), port_ships.ARP_CREWS)
            options = effects.CATALOG['ships'][sid][hull]
            guns = options.get(art) or port_ships.NATIVE_RESEARCH[int(sid)]['upgrades'][art]['guns']
            fitted = main_battery.fit(overlay, guns, sid, hull, art)
            for i, (item, name) in enumerate(bank['slots']):
                if not name:
                    continue
                shell = fitted['shellOverrides'][str(item)]
                self.assertEqual(fitted['ammo'][i][:2], [item, shell['bulletSpeed']])
                self.assertEqual(fitted['ammoTypes'][i], shell['ammoType'])
                chance = arena_skills.fire_probability({}, shell['fireKey'], effects.CATALOG)
                self.assertEqual(chance, shell.get('burnProb', 0.))

    @unittest.skipUnless(effects.MAIN_BATTERY, 'optional local overlay')
    def test_both_sides_fire_fitted_rounds(self):
        sid = next(s for s, v in port_ships.SHIPS.items() if v['name'].endswith('_Smolensk'))
        ship = native_ship(dict(ships=[(sid, port_ships._unfitted(True))], crews=(0, [], ({},))), sid)
        guns = ship['guns']
        for owner in (effects.PLAYER, effects.BOT):
            driver = Driver(ship['motion'], (-200., 0., 0.), 0., owner)
            for i, kind in enumerate(guns['ammoTypes']):
                shots = effects.Effects(ArenaCodec())
                shots.shells(0., driver, (0., 0., 0.), guns, i, [0], 300)
                event = shots.pending[0]
                self.assertEqual(event['item'], guns['ammo'][i][0])
                self.assertEqual(event['boosted']['ammoType'], kind)
                self.assertAlmostEqual(event['boosted']['bulletDiametr'], .13)
                self.assertIsNotNone(event['trajectory'])


if __name__ == '__main__':
    unittest.main()
