"""Exercise the same port operations as the game in an in-memory database."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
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
        self.assertEqual(count, 597)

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
            xp = SHIPS[child]['costXP']
            if child in port_ships.NATIVE_RESEARCH:
                self.assertGreater(xp, 0)
                self.assertRaises(ValueError, port_ships.apply, state, 'ExploreShipWOFreeXP', args)
                port_ships._replace(state, parent, port_ships._unfitted(xp=xp))
            self.assertTrue(port_ships.apply(state, 'ExploreShipWOFreeXP', args))
            self.assertEqual(dict(state['ships'])[parent][1], 0)
            self.assertFalse(dict(state['ships'])[child][0])
            self.assertRaises(ValueError, port_ships.apply, state, 'ExploreShip', args)
            self.assertTrue(port_ships.apply(state, 'BuyShip', dict(shipID=child)))
            self.assertTrue(dict(state['ships'])[child][0])
            self.assertEqual((state['wallet']['credits'], state['slots']), (0, 0))
            self.assertRaises(ValueError, port_ships.apply, state, 'BuyShip', dict(shipID=child))
            # F9 and native use the same dock entry. Neither route may grant a duplicate.
            params = dict(ship=[SHIPS[child]['index']], operation=['unlock-super'])
            self.assertRaises(ValueError, port_tech_tree.apply, state, params)

    @unittest.skipUnless(port_ships.NATIVE_RESEARCH, 'requires the native research overlay')
    def test_client_resolves_local_ship_names_before_calculating_xp_deficits(self):
        import native_balance
        class GameParams(object):
            data = {}

        class PriceList(object):
            def getPrice(self, obj, currency):
                return prices.get((obj, currency))

        prices = {}
        for sid, route in port_ships.NATIVE_RESEARCH.items():
            marker = type('Ship', (), dict(id=sid, offlineResearchID=sid))
            GameParams.data[str(route['name'])] = marker()
            prices[sid, 'XP'] = route['xp']
            prices[sid, 'CR'] = route['credits']
        # A local model code need not encode the imported ship's numeric ID.
        # The login screen builds these rows before an account is loaded.
        exec native_balance.RESEARCH_PRICES in dict(PriceList=PriceList, GameParams=GameParams)
        lookup = PriceList()
        for sid,route in port_ships.NATIVE_RESEARCH.items():
            name = str(route['name'])
            self.assertEqual(max(0,lookup.getPrice(name,'XP')-0),route['xp'])
            self.assertEqual(lookup.getPrice(name,'CR'),route['credits'])
            self.assertEqual(lookup.getPrice(sid,'XP'),route['xp'])
        GameParams.data['stock'] = type('Stock', (), dict(id=9))()
        GameParams.data['variant'] = type('Variant', (), dict(id=8,offlineResearchID=9))()
        for name in ('stock','variant','unknown'):
            prices[name,'XP'] = 123
            self.assertEqual(lookup.getPrice(name,'XP'),123)

    def test_spanish_preview_prices_resolve_stock_and_upgrade_names(self):
        import json
        import native_balance
        from ship_extensions import CLIENT_DATA
        routes = [r for r in port_ships.NATIVE_RESEARCH.values()
                  if r.get('region') == 'Spain' and r['parent']]
        if not routes:
            self.skipTest('Spanish branch not installed')
        with open(CLIENT_DATA, 'rb') as stream:
            records = json.load(stream)['records']

        class GameParams(object):
            data = {}

        class PriceList(object):
            def getPrice(self, obj, currency):
                return prices.get((obj, currency))

        prices = {}
        exec native_balance.RESEARCH_PRICES in dict(PriceList=PriceList, GameParams=GameParams)
        lookup = PriceList()
        for route in routes:
            rows = records[route['name']]['$components']['ShipUpgradeInfo']['$set']
            for key in rows:
                unit = records[key]
                mid = unit['id']
                GameParams.data[key] = type('Unit', (), dict(
                    id=mid, offlineResearchID=unit.get('offlineResearchID')))()
                spec = route.get('upgrades', {}).get(str(mid), {})
                for currency in ('XP', 'CR'):
                    expected = spec.get('cost'+currency, 0)
                    prices[mid, currency] = unit['cost'+currency]
                    self.assertEqual(lookup.getPrice(str(key),currency), expected, key)
        self.assertEqual(lookup.getPrice('PSUS102_C2_SUO_TOP','XP'), 200)
        self.assertEqual(lookup.getPrice('PSUS102_C2_SUO_TOP','CR'), 20000)

    @unittest.skipUnless(port_ships.NATIVE_RESEARCH, 'requires the native research overlay')
    def test_native_and_web_research_share_cost_and_ship_id(self):
        import port_tech_tree as tree
        routes = port_ships.NATIVE_RESEARCH
        regional = 'europe' in tree.SHOP_LINES
        extended = any(r.get('region')=='Pan_America' for r in routes.values())
        self.assertEqual(len(routes), 218 if extended else 207 if regional else 160 if tree.PAN_CRUISERS else 150)
        self.assertEqual(len(set(routes).intersection(SUPERSHIPS)), 22 if regional else 21)
        self.assertFalse(set(routes).intersection(row['id'] for row in tree.GOLD_TARGETS.values()))
        for sid, route in routes.items():
            ship = SHIPS[sid]
            self.assertEqual(port_ships.shop_eligible(ship), bool(route.get('keepShop')))
            self.assertEqual((ship['costXP'],ship['costCR']), (route['xp'],route['credits']))
            self.assertEqual(ship['costGold'], 0)
            parent = route['parent']
            code = route['code']
            state = dict(ships=[],storage={},wallet=dict(freeXP=route['xp'],credits=ship['costCR']))
            params = dict(ship=[code], operation=['research'])
            if parent:
                self.assertGreater(route['xp'], 0)
                params['parent'] = [next(iter(tree.TECH_TARGETS[code]['parents']))]
                self.assertRaises(ValueError, tree.apply, state, params)
                if sid in SUPERSHIPS:
                    self.assertRaises(ValueError, tree.apply, state, dict(params,operation=['unlock-super']))
                port_ships.unlock_branch(state,parent)
                for mid in port_ships._chain(SHIPS[parent]['modules'],route['module']):
                    state['storage'][mid] = 0
            tree.apply(state,params)
            self.assertEqual(state['wallet']['freeXP'],0)
            self.assertEqual(state['wallet']['credits'],ship['costCR'])
            self.assertFalse(dict(state['ships'])[sid][0])
            self.assertRaises(ValueError, tree.apply, state, params)
            state['slots'] = 1
            port_ships.apply(state,'BuyShip',dict(shipID=sid))
            self.assertTrue(dict(state['ships'])[sid][0])
            self.assertEqual(state['wallet']['credits'],0)

    def test_xi_modifiers_reach_battle_stats_and_rts_air_groups(self):
        import arena_air
        from arena_balance import XI_MODS
        for key, (name,slot,_,_,effects,codes) in XI_MODS.items():
            owners = [sid for sid in SUPERSHIPS if SHIPS[sid]['index'] in codes]
            self.assertEqual(len(owners),len(codes))
            for sid in owners:
                row = port_ships._unfitted(True)
                state = dict(ships=[(sid,row)],crews=(0,[],({},[])))
                before = port_arena.native_ship(state,sid)
                air = SHIPS[sid]['species']=='AirCarrier'
                initial = arena_air.AirWing(sid,row).groups if air else []
                row[3][0].extend([0]*slot+[key])
                after = port_arena.native_ship(state,sid)
                for field,value in effects.items():
                    self.assertAlmostEqual(after['componentFactors'][field],value)
                if 'xiTorpedoSpeed' in effects:
                    self.assertAlmostEqual(after['tubes']['ammo'][0][1],before['tubes']['ammo'][0][1]*1.05)
                if 'xiWorkTime' in effects or 'xiRepairTime' in effects:
                    self.assertNotEqual(before['consumables'],after['consumables'])
                if 'AAAura' in effects:
                    self.assertAlmostEqual(after['aa'][0]['strength'],before['aa'][0]['strength']*1.15)
                if 'GMIdealRadius' in effects:
                    self.assertAlmostEqual(after['guns']['radiusFactor'],before['guns']['radiusFactor']*.76)
                if air:
                    updated = arena_air.AirWing(sid,row).groups
                    for a,b in zip(initial,updated):
                        hp = dict(Fighter='airplanesFighterVitalityTime',Bomber='xiBomberHealth',
                                  Dive='xiDiveHealth')[a['kind']]
                        self.assertAlmostEqual(b['params']['vitality'],a['params']['vitality']*effects.get(hp,1.))
                        if a['kind']=='Bomber':
                            self.assertAlmostEqual(b['params']['speed'],a['params']['speed']*effects.get('xiAirTorpedoSpeed',1.))

    def test_stock_ships_have_no_extra_slots(self):
        for key, ship in SHIPS.items():
            if ship['index']=='PJSA711':
                self.assertEqual(port_items.modernization_slots(ship), 8)
            elif key not in SUPERSHIPS:
                self.assertLessEqual(port_items.modernization_slots(ship), 6)
