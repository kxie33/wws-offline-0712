# coding: utf-8
"""Offline metashop acceptance checks. All writes use an in-memory database."""
import collections
import copy
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import native_bootstrap
import port_arsenal as arsenal
import port_changes
import port_crew
import port_items
import port_ships
import port_store
import port_tiny


class ArsenalTest(unittest.TestCase):
    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        port_ships.seed_premium(self.state)
        self.state['wallet'].update(coal=2000000, steel=200000, gold=0, credits=0)
        self.state['slots'] = 0

    def reload(self):
        db = sqlite3.connect(':memory:')
        try:
            with db:
                db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
                db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
                port_store.save(db, self.state)
                self.state = port_store.read(db)
        finally:
            db.close()

    def row(self, number):
        return next(r for r in arsenal.offers(self.state) if r['id'] == number)

    def refuse(self, number):
        original = copy.deepcopy(self.state)
        self.assertRaises(ValueError, arsenal.redeem, self.state, number)
        self.assertEqual(self.state, original)

    def claim(self, number):
        old = copy.deepcopy(self.state)
        offer = self.row(number)
        expected = old['wallet'][offer['currency']] - offer['price']
        result = arsenal.redeem(self.state, number)
        self.assertTrue(result['owned'])
        self.assertEqual(result, self.row(number))
        self.assertEqual(self.state['wallet'][offer['currency']], expected)
        # Every grant must fit both the saved state and a native port delta.
        port_tiny.dumps(port_changes.changes(old, self.state))
        return result

    def test_catalog(self):
        before = copy.deepcopy(self.state)
        rows = arsenal.offers(self.state)
        self.assertEqual(self.state, before)
        self.assertEqual(collections.Counter(row['kind'] for row in rows), {
            'Ship': len(port_ships.ARMORY_SHIPS)+6, 'Skin': 13, 'Flags': 17, 'Camouflage': 6, 'Modernization': 7})
        self.assertEqual(len(set(r['id'] for r in rows)), len(rows))
        self.assertEqual(self.row(210)['name'], u'让·巴尔')
        self.assertEqual(self.row(211)['name'], u'勃艮第')
        self.assertEqual(self.row(209)['item'], 3760109008)
        self.assertEqual(port_items.ITEMS[self.row(103)['item']]['index'], 'PRES420')
        for row in rows:
            self.assertIsInstance(row['name'], unicode)
            self.assertIsInstance(row['description'], unicode)
            self.assertNotIn('<span', row['name'] + row['description'])
            self.assertIn(row['currency'], ('steel', 'coal', 'freeXP'))
            if row['id']==225:
                self.assertEqual((row['item'],row['currency'],row['price']),(3549411024,'steel',3*self.row(223)['price']))
            else:
                self.assertGreater(row['price'], 0)
            if row['kind'] == 'Skin':
                self.assertIn(row['item'], port_ships.SHIPS[row['ship']]['permoflages'])
                self.assertTrue(row['requiresShip'])
            else:
                self.assertFalse(row['requiresShip'])
                self.assertEqual(row['ship'], 0)

    def test_resource_split_and_prices(self):
        import arena_balance
        ships = [row['item'] for row in arsenal.offers(self.state) if row['kind']=='Ship']
        self.assertEqual(len(set(ships)),len(ships))
        self.assertFalse(any(port_ships.shop_eligible(port_ships.SHIPS[sid]) for sid in ships))
        self.assertEqual({port_ships.SHIPS[sid]['index'] for sid in ships} & port_ships.NA_PREMIUM,
                         arena_balance.NATIVE_COAL)
        self.assertEqual(arsenal.PRICES[201],('coal',55000))
        self.assertEqual(arsenal.PRICES[202],('coal',125000))
        self.assertEqual(arsenal.PRICES[209],('steel',18000))
        if port_ships.NATIVE_RESEARCH:
            self.assertEqual(len(ships),86)
            self.assertEqual(arsenal.PRICES[604],('steel',18000))
            self.assertEqual(arsenal.PRICES[635],('coal',180000))
            self.assertEqual(arsenal.PRICES[683],('freeXP',750000))
        self.state['wallet']['gold']=100000
        self.state['slots']=1
        for sid in ships:
            self.assertRaises(ValueError,port_ships.buy_special,self.state,sid)
            self.assertRaises(ValueError,port_ships.apply,self.state,'BuyShip',{'shipID':sid})
        self.assertEqual(self.state['wallet']['gold'],100000)

    def test_all_ship_grants_with_full_port_and_no_gold(self):
        self.state['wallet'].update(freeXP=20000000,coal=10000000,steel=1000000)
        for number in sorted({r['id'] for r in arsenal.offers(self.state) if r['kind']=='Ship'}):
            offer = self.claim(number)
            self.reload()
            sid = offer['item']
            ship = dict(self.state['ships'])[sid]
            self.assertTrue(ship[0])
            for key, module in port_ships.SHIPS[sid]['modules'].items():
                if module['prev']:
                    self.assertGreaterEqual(self.state['storage'][int(key)], 1)
            if sid in port_ships.ARP_FINISHLESS:
                self.assertFalse(ship[3][1][0])
            else:
                finish = ship[3][1][0][0]
                self.assertEqual(self.state['hold'][sid][finish], 1)
            self.assertEqual(self.state['slots'], 0)
            self.assertEqual(self.state['wallet']['gold'], 0)
            self.assertEqual(self.state['wallet']['credits'], 0)
            _, crews, (assigned, _) = self.state['crews']
            commander = next(row for row in crews if assigned.get(row[0]) == sid)
            if sid in port_ships.ARP_CREWS:
                self.assertEqual(commander[1],port_ships.ARP_CREWS[sid]['id'])
            else:
                self.assertEqual((commander[4], commander[5], commander[6]), (4, [], sid))
            self.refuse(number)
        self.assertEqual(len(self.state['arsenalRedeemed']), len(port_ships.ARMORY_SHIPS)+6)

    def test_alaska_free_xp_unlock_preserves_native_ship_and_finished_fit(self):
        from port_arena import native_ship
        self.state['wallet']['freeXP'] = 499999
        self.refuse(arsenal.ALASKA_OFFER)
        self.state['wallet']['freeXP'] += 1
        offer = self.claim(arsenal.ALASKA_OFFER)
        self.reload()
        ship = native_ship(self.state, offer['item'])
        self.assertEqual(ship['sid'], arsenal.ALASKA_SHIP)
        self.assertEqual(ship['camo'], arsenal.ALASKA_FINISH)
        self.assertGreater(ship['hp'], 0)
        self.assertEqual(self.state['wallet']['freeXP'], 0)

    def test_all_finishes_are_ship_specific(self):
        self.state.update(slots=8)
        self.state['wallet']['gold'] = 500000
        for row in arsenal.offers(self.state):
            if row['kind'] != 'Skin':
                continue
            sid, key, number = row['ship'], row['item'], row['id']
            if self.row(number)['requiresShip']:
                self.refuse(number)
                if number in (101, 102, 103):
                    self.claim({101: 201, 102: 202, 103: 209}[number])
                else:
                    port_ships.buy_special(self.state, sid)
            self.claim(number)
            self.reload()
            self.assertEqual(self.state['hold'][sid][key], 1)
            self.assertNotIn(key, self.state['storage'])
            port_items.apply(self.state, 'UninstallCamouflage', {'shipID': sid})
            port_items.apply(self.state, 'InstallPermoflage', {'shipID': sid, 'permoflageID': key})
            self.assertEqual(dict(self.state['ships'])[sid][3][1][0], [key])
            self.refuse(number)

    def test_stack_receipts_survive_consumption(self):
        for row in arsenal.offers(self.state):
            if row['kind'] not in ('Flags', 'Camouflage', 'Modernization'):
                continue
            number, key = row['id'], row['item']
            self.state['storage'][key] = 7
            self.claim(number)
            quantity = 1 if row['kind'] == 'Modernization' else 20
            self.assertEqual(self.state['storage'][key], 7 + quantity)
            self.state['storage'][key] = 0
            self.reload()
            self.assertTrue(self.row(number)['owned'])
            self.refuse(number)

    def test_no_purchase_when_owned_locked_or_invalid(self):
        for number in [True, '201', 0, 109, 213, 1000000]:
            self.refuse(number)
        self.state['wallet']['steel'] = 0
        self.refuse(209)
        self.state['wallet']['coal'] = 0
        self.refuse(210)
        self.state['wallet'].update(coal=300000, gold=50000)
        self.state['slots'] = 1
        sid = self.row(210)['item']
        self.state['locked'][sid] = 1
        self.refuse(210)
        self.state['locked'].clear()
        self.assertRaises(ValueError,port_ships.buy_special,self.state,sid)
        # A Jean Bart bought for gold before this migration still counts as owned.
        port_ships.grant_bundle_ship(self.state,sid,arsenal._FINISHES[sid])
        self.refuse(210)
        self.assertTrue(self.row(210)['owned'])

    def test_ship_sale_does_not_reset_receipt(self):
        sid = self.claim(212)['item']
        port_crew.apply(self.state, 'DisembarkCrew', {'crewID': self.state['lastCrewID']})
        port_ships.apply(self.state, 'SellShip', {'shipID': sid})
        self.assertEqual(self.state['slots'], 1)
        self.reload()
        self.refuse(212)


if __name__ == '__main__':
    unittest.main()
