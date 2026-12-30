"""In-memory checks for the 1219756 port. No save file or client is needed."""
import copy
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import native_bootstrap
import native_msgpack
import port_ships

ERIE = 4293834736
CHESTER = 4292786160
HULL_A, HULL_B = 4188811248, 4187762672
ART_A, ART_B = 4189040624, 4187992048


class ShipTest(unittest.TestCase):
    def setUp(self):
        self.s = port_ships.seed(native_bootstrap.starter(qa=True))
        self.wallet = self.s['wallet']

    def tx(self, op, **args):
        self.assertTrue(port_ships.apply(self.s, op, args))

    def refuse(self, op, **args):
        before = copy.deepcopy(self.s)
        self.assertRaises(ValueError, port_ships.apply, self.s, op, args)
        self.assertEqual(before, self.s)

    def research(self):
        self.tx('ExploreShip', shipID=CHESTER, prevShipID=ERIE)

    def test_editor_unlocks_imported_branches_without_owning_them(self):
        import port_modifiers,port_tech_tree
        for code in ('PASA104','PASA106','PASA108','PASA110','PASA026','PASA020',
                     'PJSA104','PJSA106','PJSA108','PJSA110'):
            state=native_bootstrap.starter(qa=False)
            spec=port_tech_tree.TECH_TARGETS[code]
            sid=port_tech_tree.installed_id(spec)
            initial=copy.deepcopy((state['wallet'],state['slots']))
            params={'operation':['research'],'ship':[str(sid)]}
            port_modifiers.apply(state,params)
            self.assertEqual((state['wallet'],state['slots']),initial)
            ships=dict(state['ships'])
            self.assertFalse(ships[sid][0],code)
            self.assertEqual([key for key,row in state['ships'] if row[0]],[ERIE])
            self.assertNotIn(port_tech_tree.TECH_TARGETS['PASA028']['id'],ships)
            if code=='PASA020':
                self.assertIn(port_tech_tree.TECH_TARGETS['PASA026']['id'],ships)
            self.assertIn(3967201264 if code.startswith('PA') else 3977686736,state['storage'])
            before=copy.deepcopy(state)
            port_modifiers.apply(state,params)
            self.assertEqual(before,state)
            state['wallet']['credits']=spec['credits']
            order={'operation':['buy'],'ship':[code]}
            port_tech_tree.apply(state,order)
            self.assertTrue(dict(state['ships'])[sid][0])
            self.assertEqual(state['slots'],initial[1]-1)
            self.assertEqual(state['wallet']['credits'],0)
            before=copy.deepcopy(state)
            self.assertRaises(ValueError,port_tech_tree.apply,state,order)
            self.assertEqual(before,state)

    def test_price_slots_repurchase(self):
        xp, credits = self.wallet['freeXP'], self.wallet['credits']
        self.s['slots'] = 0
        self.refuse('BuyShip', shipID=CHESTER)
        self.refuse('ExploreShip', shipID=CHESTER, prevShipID=self.s['activeShip'])
        self.research()
        self.assertEqual(xp - 350, self.wallet['freeXP'])
        self.assertFalse(dict(self.s['ships'])[CHESTER][0])
        self.refuse('ExploreShip', shipID=CHESTER, prevShipID=ERIE)
        self.refuse('BuyShip', shipID=CHESTER)
        gold = self.wallet['gold']
        self.tx('BuySlot')
        self.assertEqual(gold - 300, self.wallet['gold'])
        self.tx('BuyShip', shipID=CHESTER)
        self.assertEqual(credits - 69300, self.wallet['credits'])
        self.assertEqual(self.s['slots'], 0)
        self.refuse('BuyShip', shipID=CHESTER)
        self.s['activeShip'] = CHESTER
        self.tx('SellShip', shipID=CHESTER)
        self.assertIn(self.s['activeShip'], dict(self.s['ships']))
        self.assertNotEqual(self.s['activeShip'], CHESTER)
        self.assertEqual(self.s['slots'], 1)
        self.assertEqual(self.wallet['credits'], credits - 34650)
        self.tx('BuyShip', shipID=CHESTER)
        self.assertEqual(xp - 350, self.wallet['freeXP'])

    def test_free_xp_is_optional(self):
        data = dict(self.s['ships'])[ERIE]
        i = self.s['ships'].index((ERIE, data))
        self.s['ships'][i] = (ERIE, (True, 200) + data[2:])
        xp = self.wallet['freeXP']
        self.refuse('ExploreShipWOFreeXP', shipID=CHESTER, prevShipID=ERIE)
        self.research()
        self.assertEqual(dict(self.s['ships'])[ERIE][1], 0)
        self.assertEqual(xp - 150, self.wallet['freeXP'])
        self.refuse('ExploreUserComponentWOFreeXP', shipID=CHESTER, ucID=HULL_B)

    def test_legacy_empty_storage(self):
        self.s['storage'].clear()
        xp = self.wallet['freeXP']
        self.tx('ExploreUserComponent', shipID=ERIE, ucID=4293668848)
        self.assertEqual(self.s['storage'][4293668848], 0)
        self.assertEqual(self.wallet['freeXP'], xp)
        self.research()

    def test_na_premium_research_and_repurchase(self):
        sid = 4286527184  # Ishizuchi
        gold, credits, slots = self.wallet['gold'], self.wallet['credits'], self.s['slots']
        port_ships.seed_premium(self.s)
        self.assertEqual(len([i for i, _ in self.s['ships']
                              if port_ships.SHIPS[i]['index'] in port_ships.NA_PREMIUM]), 32)
        self.assertFalse(dict(self.s['ships'])[sid][0])
        self.assertEqual((self.wallet['gold'], self.s['slots']), (gold, slots))
        self.tx('BuyShip', shipID=sid)
        self.assertEqual((self.wallet['gold'], self.s['slots']), (gold - 7500, slots - 1))
        self.assertEqual(self.s['hold'][sid], {4186468272: 1})
        self.assertEqual(dict(self.s['ships'])[sid][3][1][0], [4186468272])
        saved = copy.deepcopy(self.s)
        port_ships.seed_premium(self.s)
        self.assertEqual(self.s, saved)
        self.refuse('BuyShip', shipID=sid)
        self.tx('SellShip', shipID=sid)
        self.assertEqual(self.wallet['credits'], credits + 1875000)
        self.assertEqual(self.s['slots'], slots)
        self.tx('BuyShip', shipID=sid)
        self.assertEqual(self.wallet['gold'], gold - 15000)
        self.assertEqual(self.s['hold'][sid], {4186468272: 1})

    def test_local_special_catalog_and_alternate_configurations(self):
        total = count = variants = 0
        extra = len(port_ships.REFITS)
        expected = (674 + extra, 39) if len(port_ships.SHIPS)-extra==1043 else (118, 25)
        if port_ships.NATIVE_RESEARCH:
            expected = (545 + extra, 36)
        migrated = [s for s in port_ships.SHIPS.values()
                    if s['group']=='special' and s['name'] in port_ships.ARMORY_NAMES]
        self.s['slots'] = expected[0] - len(migrated)
        self.wallet['gold'] = 50000000
        for sid, ship in port_ships.SHIPS.items():
            # Native trial routes retain their original shop bundle as a second option.
            if ship['group'] != 'special' and 'shopGold' not in ship:
                continue
            if not port_ships.shop_eligible(ship):
                continue
            count += 1
            total += port_ships.shop_price(ship)
            if ship['index'] in port_ships.NA_PREMIUM:
                self.tx('BuyShip', shipID=sid)
            else:
                self.refuse('BuyShip', shipID=sid)
                self.assertTrue(port_ships.buy_special(self.s, sid))
            self.assertTrue(dict(self.s['ships'])[sid][0])
            self.assertEqual(len(self.s['hold'][sid]), 1)
            if ship['index'] == 'PJSD708':
                self.assertEqual(self.s['hold'][sid], {3761696464: 1})
            for key, module in ship['modules'].items():
                if key in port_ships.NATIVE_RESEARCH.get(sid, {}).get('upgrades', {}):
                    self.assertNotIn(int(key), self.s['storage'])
                    continue
                self.assertIn(int(key), self.s['storage'])
                if module['prev']:
                    # A dependent selection may also fit its prerequisite.
                    packed = dict(self.s['ships'])[sid][2]
                    if int(key) not in port_ships._installed(ship, packed).values():
                        self.tx('InstallUserComponent', shipID=sid, ucID=int(key))
                    packed = dict(self.s['ships'])[sid][2]
                    self.assertIn(int(key), port_ships._installed(ship, packed).values())
                    variants += 1
        migrated_variants = sum(bool(m['prev']) for s in migrated for m in s['modules'].values())
        self.assertEqual((count + len(migrated), variants + migrated_variants), expected)
        self.assertEqual(self.wallet['gold'], 50000000 - total)
        self.assertEqual(self.s['slots'], 0)

    def test_invalid_or_unfunded_special_purchase(self):
        sid = 4286527184
        for key in [ERIE, CHESTER, None, True, 0, '4286527184']:
            before = copy.deepcopy(self.s)
            self.assertRaises(ValueError, port_ships.buy_special, self.s, key)
            self.assertEqual(self.s, before)
        self.s['slots'] = 0
        self.refuse('BuyShip', shipID=sid)
        self.s['slots'] = 1
        self.wallet['gold'] = 7499
        self.refuse('BuyShip', shipID=sid)
        self.refuse('ExploreRootShip', shipID=sid)

    def test_module_dependencies_storage_and_sale(self):
        self.research()
        self.tx('BuyShip', shipID=CHESTER)
        self.refuse('ExploreShip', shipID=4290689008, prevShipID=CHESTER)
        self.refuse('ExploreUserComponent', shipID=CHESTER, ucID=ART_B)
        self.refuse('BuyAndInstallUserComponent', shipID=CHESTER, ucID=HULL_B)
        for mid in [HULL_B, ART_B]:
            self.tx('ExploreUserComponent', shipID=CHESTER, ucID=mid)
        self.refuse('InstallUserComponent', shipID=CHESTER, ucID=ART_B)
        credits = self.wallet['credits']
        self.tx('BuyAndInstallUserComponent', shipID=CHESTER, ucID=ART_B)
        self.assertEqual(self.wallet['credits'], credits - 54000)
        self.assertEqual(self.s['storage'][HULL_A], 1)
        port_ships.seed(self.s)
        self.assertEqual(self.s['storage'][HULL_A], 1)
        packed = dict(self.s['ships'])[CHESTER][2]
        self.assertTrue(set((HULL_B, ART_B)) <= set(struct.unpack('<4I', packed)))
        self.assertEqual(native_msgpack.loads(native_msgpack.dumps(packed)), packed)
        self.tx('InstallUserComponent', shipID=CHESTER, ucID=HULL_A)
        self.assertEqual(self.s['storage'][ART_B], 1)
        self.assertEqual(self.s['storage'][ART_A], 0)
        self.tx('SellShip', shipID=CHESTER)
        self.assertEqual(self.s['storage'][ART_B], 1)
        self.tx('BuyShip', shipID=CHESTER)
        self.tx('InstallUserComponent', shipID=CHESTER, ucID=ART_B)
        before = self.wallet['credits']
        self.tx('FullSellShip', shipID=CHESTER)
        self.assertEqual(self.wallet['credits'] - before, (69300 + 54000) // 2)
        self.assertEqual(self.s['storage'][ART_B], 0)
        self.assertEqual(self.s['storage'][HULL_B], 0)

    def test_refusals(self):
        self.assertFalse(port_ships.apply(self.s, 'HireCrew', {}))
        self.refuse('SellShip', shipID=ERIE)
        self.refuse('ExploreRootShip', shipID=CHESTER)
        self.refuse('ExploreRootShip', shipID=True)
        self.refuse('ExploreRootShip', shipID=1234)
        self.refuse('ExploreUserComponent', shipID=ERIE, ucID=ART_B)
        self.wallet.update(freeXP=0, gold=0, credits=0)
        self.refuse('BuySlot')
        self.refuse('ExploreShip', shipID=CHESTER, prevShipID=ERIE)
        self.wallet['freeXP'] = 350
        self.research()
        self.refuse('BuyShip', shipID=CHESTER)
        self.s['crews'] = (4, [], ({}, {}))
        self.s['ships'] = [row for row in self.s['ships'] if row[0] in (ERIE, CHESTER)]
        self.refuse('SellShip', shipID=ERIE)

    def test_all_technology_paths(self):
        # Traverse the original native paths. The supplemental carriers use the
        # 15.11 port research graph, with some predecessors still unavailable.
        from ship_extensions import PACKAGE
        self.s.update(ships=[], slots=200, storage={}, crews=(4, [], ({}, {})))
        self.wallet.update(credits=10000000000, freeXP=100000000)
        catalog = port_ships.SHIPS
        expected = {sid for sid, ship in catalog.items()
                    if ship['group'] in port_ships.TREE_GROUPS and str(sid) not in PACKAGE['port']}
        self.assertEqual(len(expected), 185)
        queue = [(sid, None) for sid in expected if catalog[sid]['group'] in port_ships.ROOT_GROUPS]
        seen = set()
        for sid, prev in queue:
            if sid in seen:
                continue
            if prev:
                self.tx('ExploreShip', shipID=sid, prevShipID=prev)
            else:
                self.tx('ExploreRootShip', shipID=sid)
            self.tx('BuyShip', shipID=sid)
            seen.add(sid)
            modules = catalog[sid]['modules']
            pending = {int(k) for k, m in modules.items() if m['prev']}
            while pending:
                ready = [m for m in pending if modules[str(m)]['prev'] in self.s['storage']]
                self.assertTrue(ready)
                for mid in ready:
                    self.tx('ExploreUserComponent', shipID=sid, ucID=mid)
                    self.tx('BuyAndInstallUserComponent', shipID=sid, ucID=mid)
                    pending.remove(mid)
            for module in modules.values():
                queue.extend((child, sid) for child in module['nextShips'] if child in expected)
        self.assertEqual(seen, expected)
        self.assertEqual(sum(row[0] for sid, row in self.s['ships']), 185)


if __name__ == '__main__':
    unittest.main()
