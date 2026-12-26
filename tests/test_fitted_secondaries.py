"""Fitted secondary banks use real armor rules and valid legacy visual slots."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import arena_armor
import arena_secondary
import arena_effects
import port_arena


class SemiArmorPiercing(unittest.TestCase):
    def setUp(self):
        self.shell = dict(ammoType='CS', bulletDiametr=.12, alphaDamage=3000.,
                          alphaPiercingCS=40., bulletRicochetAt=80., bulletAlwaysRicochetAt=85.)
        self.face = dict(at=0., name='Cas_Belt', material=60, angle=0., plate=40.)

    def result(self, roll=.5, **fields):
        return arena_armor.shell_result(self.shell, [dict(self.face, **fields)], 600., roll)

    def test_fixed_penetration_and_no_overpenetration(self):
        self.assertEqual(self.result()['kind'], 'penetration')
        self.assertEqual(self.result(plate=41.)['kind'], 'shatter')
        self.assertEqual(self.result(plate=5., angle=89.)['kind'], 'penetration')
        self.assertEqual(self.result(name='Bulge')['damage'], 0)
        hits = [self.face, dict(self.face, at=.1, name='Cit_Belt')]
        self.assertEqual(arena_armor.shell_result(self.shell, hits, 800.)['kind'], 'penetration')

    def test_shell_specific_ricochet(self):
        self.assertEqual(self.result(angle=80.)['kind'], 'penetration')
        self.assertEqual(self.result(.1, angle=82.)['kind'], 'ricochet')
        self.assertEqual(self.result(.9, angle=82.)['kind'], 'penetration')
        self.assertEqual(self.result(angle=85.)['kind'], 'ricochet')

    def test_empty_visual_and_shared_slots(self):
        self.assertEqual(arena_secondary.client_targets([dict(clientBarrels=[])], [2001]), [])
        guns = [dict(clientSlot=i, clientBarrels=[2, 1]) for i in (0, 0, 1)]
        self.assertEqual(arena_secondary.client_targets(guns, [0, 2001, 0]), [2001, 0])

    def test_installed_banks(self):
        for profile in port_arena.IMPORTED_STATS.values():
            for hull in profile['hulls'].values():
                guns = hull.get('secondary', [])
                for g in guns:
                    if 'clientSlot' not in g:
                        continue
                    if g['clientBarrels']:
                        self.assertTrue(0 <= g['clientSlot'] < len(g['clientBarrels']) <= 32)
                    shell = g['shellOverrides'][str(g['ammo'][0][0])]
                    if shell['ammoType'] == 'CS':
                        self.assertGreater(shell['alphaPiercingCS'], 0.)
                        self.assertEqual(arena_effects.CATALOG['projectiles'][shell['fireKey']], 0.)
