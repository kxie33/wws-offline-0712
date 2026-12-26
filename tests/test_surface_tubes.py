"""Fitted surface launchers and upgraded hulls (no player state)."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))

from test_arena_duel import ArenaCodec, Duel, AirWing, SHIMAKAZE
import arena_effects
import arena_superships
import import_stats
import port_arena
import port_ships


class TubeBanks(unittest.TestCase):
    def test_hull_replaces_whole_bank_without_changing_stock(self):
        old = dict(count=1, launchers=[dict(barrels=2)], ammo=[[11, 50, 200, 1]])
        bank = dict(count=1, launchers=[dict(barrels=3)], ammo=[[12, 60, 250, 1]])
        patch = dict(bank=bank, ammo=bank['ammo'], power=[10000], meta={},
                     speeds=[[80., 25., [3., 12.]]])
        result = import_stats.tubes(old, patch)
        self.assertEqual(result['launchers'][0]['ammo']['id'], 12)
        self.assertEqual(result['launchers'][0]['barrels'], 3)
        self.assertEqual(old['launchers'], [dict(barrels=2)])
        self.assertNotIn('ammo', bank['launchers'][0])
        bank['count'] = 2
        self.assertRaises(ValueError, import_stats.tubes, old, patch)


@unittest.skipUnless(any('bank' in v for p in port_arena.IMPORTED_STATS.values()
                         for h in p['hulls'].values() for v in h['tubes'].values()),
                     'optional fitted launchers')
class SurfaceTubes(unittest.TestCase):
    def fitted(self, sid, hid=None):
        row = list(port_ships._unfitted(True))
        if hid:
            row[2] = struct.pack('<I', int(hid))
        return port_arena.native_ship(dict(ships=[(sid, row)], crews=(0, [], ({},))), sid)

    def test_client_and_server_units_and_projectile_filters(self):
        for sid, profile in port_arena.IMPORTED_STATS.items():
            for hid, body in profile['hulls'].items():
                for uid, patch in body['tubes'].items():
                    if 'bank' not in patch:
                        continue
                    self.assertNotIn(sid, port_ships.ARP_CREWS)
                    ship = self.fitted(sid, hid)
                    self.assertEqual(struct.unpack_from('<I', ship['cd'], 12)[0], int(uid))
                    bank = ship['tubes']
                    self.assertEqual(bank['count'], len(patch['bank']['launchers']))
                    for item, speed, reach, arming in bank['ammo']:
                        meta = patch['meta'][str(item)]
                        self.assertEqual(arena_effects.CATALOG['torpedoDepth'][str(item)], meta['torpedoDepth'])
                        self.assertEqual(set(arena_effects.TORPEDO_FILTERS.get(item, ())),
                                         set(meta['ignoreClasses']))

    def test_zieten_stock_and_upgraded_tubes(self):
        for hid, expected in ((3200006212, [3, 3]), (3532402480, [4, 4])):
            bank = self.fitted(4076812080, hid)['tubes']
            self.assertEqual([m['barrels'] for m in bank['launchers']], expected)

    def test_minegumo_switch_starts_reload(self):
        sid = 3540924112
        d = Duel(ArenaCodec(), self.fitted(sid), self.fitted(SHIMAKAZE),
                 AirWing(sid, port_ships._unfitted(True)))
        self.assertNotIn('deepWaterIndex', d.tubes)
        self.assertEqual([a[1] for a in d.tubes['ammo']], [57., 77.])
        d.cursor[2] = (0., 0., 100.)
        self.assertTrue(d.xi.change(arena_superships.ALTERNATE))
        self.assertFalse(d.launch(1, 1))
        d.clock += d.torp_reload + 1.
        self.assertTrue(d.launch(1, 1))
        self.assertEqual(d.effects.pending[-1]['item'], d.tubes['ammo'][1][0])
