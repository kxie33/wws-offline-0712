"""Per-ship profile checks without accounts, saves, or a running client."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))

import arena_effects
import import_stats
import port_arena
import port_ships
from arena_codec import ArenaCodec
from arena_duel import Driver
from arena_skills import fire_probability
from ship_extensions import PACKAGE


class ProfileIsolation(unittest.TestCase):
    def test_scoped_flood_chance(self):
        original = dict(floodProjectiles={'2': 1.2})
        tubes = dict(projectileStats={'2': dict(floodProjectiles=1.6)})
        self.assertIs(import_stats.flood_catalog(original, None, 2), original)
        self.assertIs(import_stats.flood_catalog(original, tubes, 5), original)
        self.assertEqual(import_stats.flood_catalog(original, tubes, 2)['floodProjectiles']['2'], 1.6)
        self.assertEqual(original['floodProjectiles']['2'], 1.2)

    def test_consumables_keep_selected_slots(self):
        selected = {0: dict(consumableType='crashCrew', workTime=10., reloadTime=90.)}
        profile = dict(abilities=dict(crashCrew=dict(reloadTime=60.), sonar=dict(workTime=90.)))
        result = import_stats.abilities(profile, selected)
        self.assertEqual(result, {0: dict(consumableType='crashCrew', workTime=10., reloadTime=60.)})
        self.assertEqual(selected[0]['reloadTime'], 90.)


@unittest.skipUnless(port_arena.IMPORTED_STATS, 'optional imported fleet')
class ImportedProfiles(unittest.TestCase):
    def fitted(self, sid):
        state = dict(ships=[(sid, port_ships._unfitted(True))], crews=(0, [], ({},)))
        return port_arena.native_ship(state, sid)

    def test_roster_and_layouts(self):
        expected = set(map(int, PACKAGE['port'])) - set(port_ships.ARP_CREWS)
        self.assertEqual(set(port_arena.IMPORTED_STATS), expected)
        for sid in expected:
            ship = self.fitted(sid)
            units = port_ships._stock(port_ships.SHIPS[sid])
            profile = port_arena.IMPORTED_STATS[sid]
            hull = profile['hulls'][str(units['_Hull'])]
            self.assertEqual(ship['hp'], hull['health'], sid)
            self.assertEqual(ship['motion'], hull['motion'], sid)
            self.assertEqual(ship['flood'], hull.get('flood', ship['flood']), sid)
            self.assertEqual(len(ship['fire']), 4)
            main = ship['guns']
            if main:
                bank = hull['guns'][str(units['_Artillery'])]
                self.assertEqual(main['mountBarrels'], bank['mountBarrels'])
                self.assertEqual(main['count'], len(main['mainSlots']))
                self.assertEqual(len(main['dispersion']), main['count'])
                self.assertEqual(main['delay'], bank['delay'])
                self.assertAlmostEqual(main['distance'], bank['distance'] *
                                       profile['control'][str(units['_Suo'])][0])
                if main.get('clientBarrels'):
                    self.assertEqual(main['count'], len(main['clientBarrels']), sid)
            for gun in ship['secondaries']:
                item = str(gun['ammo'][0][0])
                shell = gun.get('shellOverrides', {}).get(item)
                if shell:
                    self.assertEqual(gun['ammo'][0][1], shell['bulletSpeed'])
                    self.assertEqual(fire_probability({}, shell['fireKey'], arena_effects.CATALOG),
                                     shell.get('burnProb', 0.))
            if ship['tubes']:
                self.assertEqual(len(ship['tubes']['launchers']), ship['tubes']['count'])
                if len(ship['tubes']['ammo']) == 1:
                    self.assertNotIn('ammoPower', ship['tubes'])

    def test_smolensk_native_salvo(self):
        sid = 3655251408
        ship = self.fitted(sid)
        guns = ship['guns']
        self.assertEqual(guns['mountBarrels'], [4] * 4)
        self.assertEqual(guns['delay'], 4.5)
        self.assertEqual(guns['distance'], 13800. / 30.)
        for identity in (arena_effects.PLAYER, arena_effects.BOT):
            driver = Driver(ship['motion'], (-200., 0., 0.), 0., identity)
            shots = arena_effects.Effects(ArenaCodec())
            shots.shells(0., driver, (0., 0., 0.), guns, 0, range(4), 300)
            self.assertEqual(len(shots.pending), 16)
            self.assertTrue(all(e['boosted']['bulletDiametr'] == .13 for e in shots.pending))


if __name__ == '__main__':
    unittest.main()
