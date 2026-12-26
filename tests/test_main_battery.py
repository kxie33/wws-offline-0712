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
from arena_duel import Driver, _npc_can_penetrate, npc_ammo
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

    def test_sap_slots_and_ai(self):
        guns = dict(ammoTypes=['HE', 'AP'], ammo=[[1], [2]])
        for slots, index in (([[7, 'cs'], [9, 'ap']], 0), ([[8, 'he'], [7, 'cs']], 1),
                             ([[7, 'cs']], 0)):
            data = dict(banks={'1/2/3':dict(previous=[1, 2], slots=slots)},
                        rounds={kind:dict(ammoType=kind.upper(), bulletSpeed=800.)
                                for kind in ('cs', 'ap', 'he')})
            result = main_battery.fit(data, guns, 1, 2, 3)
            self.assertEqual(result['sapIndex'], index)
            self.assertEqual(result['ammo'][index][0], 7)
            self.assertEqual(result['shellOverrides']['7']['ammoType'], 'CS')
            self.assertEqual(npc_ammo(result, 'Destroyer', 0., 0., .5), index)
            self.assertEqual(npc_ammo(result, 'Battleship', 1.57, 0., .5), len(slots)-1-index)

    def test_sap_first_contact_ricochet_and_large_caliber_limit(self):
        shell = dict(ammoType='CS', bulletDiametr=.381, alphaDamage=10000.,
                     alphaPiercingCS=96.7, bulletRicochetAt=70., bulletAlwaysRicochetAt=80.)
        hit = dict(plate=96.7, angle=70., at=0., name='Cas_Side', material=65597)
        def result(angle, roll, plate=96.7):
            return shell_result(shell, [dict(hit, angle=angle, plate=plate)], 550., roll)['kind']
        self.assertEqual(result(70., 0.), 'penetration')
        self.assertEqual(result(75., .49), 'ricochet')
        self.assertEqual(result(75., .51), 'penetration')
        self.assertEqual(result(80., .99), 'ricochet')
        self.assertEqual(result(0., .5, 97.), 'shatter')
        self.assertEqual(result(85., .5, 19.), 'penetration')
        sections = dict(apLimit=.1, parts=dict(Cas=dict(coeff=.33, parent=None, hp=5000, heal=.5)))
        self.assertEqual(shell_result(shell, [hit], 800., sections=sections)['damage'], 1000)
        screen = dict(hit, name='Bulge', plate=20.)
        self.assertEqual(shell_result(shell, [screen, dict(hit, at=.1)], 800.)['damage'], 0)

    def test_sap_on_legacy_destroyer_does_not_mutate_ap_limit(self):
        sections = dict(apLimit=0., parts=dict(Cas=dict(coeff=.33, parent=None, hp=5000, heal=.5)))
        target = type('Target', (), dict(identity=effects.BOT))()
        target.armor = type('Armor', (), dict(species='Destroyer', sections=sections))()
        event = dict(kind=effects.MAIN, item=1, shot=1, owner=effects.PLAYER, source='mainHE')
        shell = dict(ammoType='CS', bulletDiametr=.381, alphaDamage=10000.,
                     alphaPiercingCS=96.7, bulletRicochetAt=70., bulletAlwaysRicochetAt=80.)
        hit = dict(point=(0., 0., 0.), plate=19., angle=0., at=0., name='Cas_Side', material=65597)
        score = effects.Effects(ArenaCodec())._score_armor
        self.assertEqual(score(event, target, shell, [hit], 850.)[2], 1000)
        self.assertEqual(sections['apLimit'], 0.)
        shell['bulletDiametr'] = .203
        self.assertEqual(score(event, target, shell, [hit], 850.)[2], 3300)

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
                if shell['ammoType'] == 'CS':
                    self.assertEqual(fitted['sapIndex'], i)
                    self.assertEqual(effects.CATALOG['shells'][str(shell['tracerID'])]['ammoType'], 'AP')
                    self.assertEqual(shell['burnProb'], 0.)
                else:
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
