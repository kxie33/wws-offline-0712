"""Balance invariants for equipped upgrades, empty AI rows and retraining."""
import unittest

import arena_balance
from arena_fitting import _fitting_modifiers, apply_fitting
from arena_skills import reload_bonus, resolve
from port_items import ITEMS
from port_ships import _unfitted


class BalanceTests(unittest.TestCase):
    def row(self, code):
        row = _unfitted(True)
        row[3][0].append(next(k for k,v in ITEMS.items() if v.get('name','').startswith(code+'_')))
        return row

    def test_every_upgrade_has_non_neutral_effects(self):
        codes = [v['name'][:6] for v in ITEMS.values() if v['kind']=='Modernization']
        modifiers = sum(len(_fitting_modifiers(self.row(k))) for k in codes)
        extra = set(arena_balance.UNIQUE_MODS).intersection(ITEMS)
        counts = (len(codes)-len(extra),modifiers-sum(len(arena_balance.UNIQUE_MODS[k][4]) for k in extra))
        if set(arena_balance.XI_MODS).intersection(ITEMS):
            # The XI catalog adds 12 upgrades and 27 modifiers to the ARP catalog.
            self.assertTrue(set(arena_balance.XI_MODS).issubset(ITEMS))
            self.assertEqual(counts, (109,280))
        else:
            self.assertIn(counts, ((84,221),(97,253)))
        for code in codes:
            values = _fitting_modifiers(self.row(code))
            self.assertTrue(values and all(x>0 and x!=1 for x in values.values()),code)
        self.assertFalse(_fitting_modifiers(_unfitted(True)))

    def test_turret_speed_and_reload_do_not_mutate_stock(self):
        stock = dict(distance=100.,mainSlots=[[0,0,0,4.]])
        stats = dict(guns=stock,tubes=None,secondaries=[],auras=[],aa=[],fire=[],flood=[])
        apply_fitting(stats,{},self.row('PCM006'),(1.,1.,1.))
        self.assertAlmostEqual(stats['guns']['mainSlots'][0][3],6.)
        self.assertAlmostEqual(stats['guns']['reloadFactor'],.85)
        self.assertEqual(stock['mainSlots'][0][3],4.)
        self.assertAlmostEqual(_fitting_modifiers(self.row('PCM013'))['GMRotationSpeed'],.9675)
        self.assertAlmostEqual(_fitting_modifiers(self.row('PCM057'))['GTRotationSpeed'],.8)

    def test_player_torpedoes_and_missing_health(self):
        profile = dict(learnedSkills=(1<<3)|(1<<22)|(1<<23),effectiveness=1.,paramsId=0)
        skills = resolve(profile)
        self.assertAlmostEqual(reload_bonus(skills,50,100),.85)
        self.assertAlmostEqual(skills[24]['torpedoRangeCoefficient'],1.2)
        self.assertAlmostEqual(arena_balance.flood_factor(skills),2.)
        self.assertAlmostEqual(arena_balance.flood_factor({}),1.)
        self.assertAlmostEqual(arena_balance.flood_factor(resolve(dict(profile,effectiveness=.5))),1.5)
