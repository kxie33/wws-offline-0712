"""Exercise the same port operations as the game in an in-memory database."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import native_bootstrap
import port_arena
import port_items
import port_ships
import port_store
from port_ships import SUPERSHIPS, SHIPS

PAINT = 4167593904
MODS = {key: val for key, val in port_items.ITEMS.items() if val['kind'] == 'Modernization'}


@unittest.skipUnless(SUPERSHIPS, 'requires the XI package')
class XiPortTests(unittest.TestCase):
    def setUp(self):
        self.s = native_bootstrap.starter(qa=True)
        self.s['wallet'].update(credits=1000000000, gold=1000000)
        self.s['slots'] = 50
        for sid in SUPERSHIPS:
            if sid not in dict(self.s['ships']):
                self.s['ships'].append((sid, port_ships._unfitted(True)))
        port_items.seed(self.s)

    def tx(self, sid, op, **kw):
        self.assertTrue(port_items.apply(self.s, op, dict(kw, shipID=sid)), op)

    def mods(self, sid):
        return dict(self.s['ships'])[sid][3][0]

    def choices(self, sid, n):
        return sorted(m for m in MODS if port_items.modernization_allowed(SHIPS[sid], n, m))

    def buy(self, sid, slot, m):
        self.tx(sid, 'BuyAndInstallModernization', slot=slot, modernizationID=m, currency='CR')

    def test_every_allowed_mod_can_be_bought_in_either_extra_slot(self):
        count = 0
        for sid in SUPERSHIPS:
            extras = self.choices(sid, 6)
            self.assertEqual(extras, self.choices(sid, 7))
            count += len(extras)
            self.assertEqual(set(extras), set(m for i in range(6) for m in self.choices(sid, i)))
            for slot in (6, 7):
                for key in extras:
                    wallet = self.s['wallet']
                    before = wallet['credits']
                    self.buy(sid, slot, key)
                    self.assertEqual(self.mods(sid)[slot], key)
                    self.assertEqual(before - wallet['credits'], MODS[key]['costCR'])
                    remaining = dict(wallet)
                    self.assertRaises(ValueError, self.buy, sid, 13-slot, key)
                    self.assertEqual(wallet, remaining)
                    self.tx(sid, 'SellModernization', slot=slot)
                    self.assertEqual(self.mods(sid)[slot], 0)
        self.assertEqual(count, 508)

    def test_all_eight_slots_storage_paint_and_reload(self):
        before = self.s['wallet']['gold']
        saved = {}
        for sid in SUPERSHIPS:
            for i in range(8):
                m = next(k for k in self.choices(sid, i) if k not in self.mods(sid))
                self.buy(sid, i, m)
            self.assertEqual(len(set(self.mods(sid))), 8)
            saved[sid] = self.mods(sid)[:]
            self.assertRaises(ValueError, self.buy, sid, 8, self.choices(sid, 6)[-1])
            for i in (6, 7):
                key = saved[sid][i]
                n = self.s['storage'].get(key, 0)
                self.tx(sid, 'UninstallModernization', slot=i)
                self.assertEqual(self.s['storage'][key], n+1)
                self.tx(sid, 'InstallModernization', slot=i, modernizationID=key)
                self.assertEqual(self.s['storage'][key], n)
            self.tx(sid, 'BuyPermoflage', currency='GL', permoflageID=PAINT)
            self.tx(sid, 'InstallPermoflage', permoflageID=PAINT)
        self.assertEqual(before - self.s['wallet']['gold'], (5000 + 25*2) * len(SUPERSHIPS))
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
        db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
        port_store.save(db, self.s)
        self.s = port_store.read(db)
        for sid in SUPERSHIPS:
            self.assertEqual(saved[sid], self.mods(sid))
            self.assertEqual(port_arena.native_ship(self.s, sid)['camo'], PAINT)

    def test_native_xi_research_uses_only_the_original_tier_ten_ship(self):
        from arena_balance import NATIVE_XI_LINKS
        import port_tech_tree
        self.assertEqual(len(NATIVE_XI_LINKS), 4)
        for parent, hull, child in NATIVE_XI_LINKS:
            state = native_bootstrap.starter(qa=True)
            state.update(ships=[], storage={}, slots=1)
            price = SHIPS[child]['costCR']
            state['wallet'].update(credits=price, freeXP=0)
            links = [(sid, int(mid)) for sid, ship in SHIPS.items()
                     for mid, row in ship['modules'].items() if child in row['nextShips']]
            self.assertEqual(links, [(parent, hull)])
            self.assertEqual(SHIPS[parent]['modules'][str(hull)]['nextShips'].count(child), 1)
            args = dict(shipID=child, prevShipID=parent)
            self.assertRaises(ValueError, port_ships.apply, state, 'ExploreShip', args)
            port_ships.unlock_branch(state, parent)
            wrong = dict(args, prevShipID=next(sid for sid, _ in state['ships'] if sid != parent))
            self.assertRaises(ValueError, port_ships.apply, state, 'ExploreShip', wrong)
            self.assertTrue(port_ships.apply(state, 'ExploreShipWOFreeXP', args))
            self.assertFalse(dict(state['ships'])[child][0])
            self.assertRaises(ValueError, port_ships.apply, state, 'ExploreShip', args)
            self.assertTrue(port_ships.apply(state, 'BuyShip', dict(shipID=child)))
            self.assertTrue(dict(state['ships'])[child][0])
            self.assertEqual((state['wallet']['credits'], state['slots']), (0, 0))
            self.assertRaises(ValueError, port_ships.apply, state, 'BuyShip', dict(shipID=child))
            # F9 and native use the same dock entry. Neither route may grant a duplicate.
            params = dict(ship=[SHIPS[child]['index']], operation=['unlock-super'])
            self.assertRaises(ValueError, port_tech_tree.apply, state, params)

    def test_stock_ships_have_no_extra_slots(self):
        for key, ship in SHIPS.items():
            if ship['index']=='PJSA711':
                self.assertEqual(port_items.modernization_slots(ship), 8)
            elif key not in SUPERSHIPS:
                self.assertLessEqual(port_items.modernization_slots(ship), 6)
