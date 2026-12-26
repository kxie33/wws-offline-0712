"""Fitted secondary banks use real armor rules and valid legacy visual slots."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import arena_armor
import arena_secondary
import arena_effects
import port_arena
import import_stats
import arena_skills


class SemiArmorPiercing(unittest.TestCase):
    def setUp(self):
        raw = dict(ammoType='CS', bulletDiametr=.12, alphaDamage=3000.,
                          alphaPiercingCS=40., bulletRicochetAt=80., bulletAlwaysRicochetAt=85.)
        self.bank = dict(ammo=[[99, 950., 0, 0]], shellOverrides={'99':raw})
        self.shell = import_stats.secondary_shell(self.bank, arena_effects.CATALOG)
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

    def test_ap_tracer_with_he_damage_and_no_fire(self):
        item = str(self.bank['ammo'][0][0])
        self.assertEqual(arena_effects.CATALOG['shells'][item]['ammoType'], 'AP')
        self.assertEqual(self.shell['ammoType'], 'HE')
        self.assertEqual(self.shell['burnProb'], 0.)
        for angle in (0., 82., 89.):
            self.assertEqual(self.result(.1, angle=angle)['damage'], 990)
            self.assertEqual(self.result(.1, angle=angle)['kind'], 'penetration')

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
                    self.assertNotEqual(shell['ammoType'], 'CS')
                    if shell.get('alphaPiercingCS'):
                        self.assertEqual(shell['ammoType'], 'HE')
                        self.assertEqual(shell['alphaPiercingHE'], shell['alphaPiercingCS'])
                        self.assertEqual(arena_skills.fire_probability(
                            {8:{'probabilityBonus':.02}}, shell['fireKey'], arena_effects.CATALOG), 0.)
                        self.assertGreater(shell['alphaPiercingCS'], 0.)
                        self.assertEqual(arena_effects.CATALOG['projectiles'][shell['fireKey']], 0.)
