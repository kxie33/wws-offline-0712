"""Exercise the optional 15.11 module overlay without opening a player's save."""
import os
import copy
import json
import pickle
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import port_ships as ps


class SurfaceModules(unittest.TestCase):
    def test_pan_american_destroyer_and_battleship_forks(self):
        import native_bootstrap, port_arena, port_crew
        from port_tech_tree import SHOP_LINES, TECH_TARGETS, apply
        groups = SHOP_LINES.get('pan-america', (None,None,[]))[2]
        if not any(r.get('region')=='Pan_America' for r in ps.NATIVE_RESEARCH.values()):
            self.skipTest('Pan-American forks not installed')
        self.assertEqual([len(g) for _,g in groups],[10,8,3])
        state = native_bootstrap.starter(qa=True)
        state['slots'] = 21
        state['wallet'].update(freeXP=10000000,credits=1000000000)
        for title,group in groups:
            for code in group:
                sid = TECH_TARGETS[code]['id']
                row = ps.NATIVE_RESEARCH[sid]
                args = dict(ship=[code],operation=['research'])
                if row['parent']:
                    args['parent'] = [ps.NATIVE_RESEARCH[row['parent']]['code']]
                apply(state,args)
                apply(state,dict(ship=[code],operation=['buy']))
                for mid in row.get('upgrades',{}):
                    apply(state,dict(ship=[code],operation=['module-research'],module=[mid]))
                if code.startswith('PVSC'):
                    continue
                self.assertEqual(ps.SHIPS[sid]['nation'],'Pan_America')
                self.assertEqual(port_crew.crew_nation(sid),'USA')
                self.assertGreater(ps.shop_price(ps.SHIPS[sid]),0)
                self.assertRaises(ValueError,ps.buy_special,state,sid)
                if code.startswith('PVSD'):
                    self.assertTrue(port_arena.native_ship(state,sid)['tubes'])
        self.assertEqual(state['slots'],0)
        for code,parent,kind in [('PVSD013','PVSC103','_Suo'),('PVSB018','PVSC107','_Artillery')]:
            row = ps.NATIVE_RESEARCH[TECH_TARGETS[code]['id']]
            self.assertEqual(row['parent'],TECH_TARGETS[parent]['id'])
            self.assertEqual(ps.SHIPS[row['parent']]['modules'][str(row['module'])]['type'],kind)

    def test_imported_column_headers_match_stock_unit_types(self):
        from ship_extensions import CLIENT_DATA
        import xml.etree.ElementTree as ET
        if not ps.NATIVE_RESEARCH:
            self.skipTest('No research overlay')
        with open(CLIENT_DATA, 'rb') as stream:
            records = json.load(stream)['records']
        lobby = os.path.join(os.path.dirname(os.path.dirname(CLIENT_DATA)), 'gui', 'lobby')
        for sid, route in ps.NATIVE_RESEARCH.items():
            panel = ET.parse(os.path.join(lobby, 'moduletree', ps.SHIPS[sid]['index']+'.xml'))
            modules = panel.findall('modules/module')
            nodes = {n.get('name') for n in modules}
            nodes.update(n.get('shipid') for n in panel.findall('ships/ship'))
            for edge in panel.findall('arrows/arrow'):
                for end in ('item0','item1'):
                    self.assertIn(edge.get(end), nodes)
            for cell in modules:
                name = cell.get('name')
                self.assertIn(name[2:4], ('UA','UH','US','UE','UT','UI','UD','UB','UF'), name)
                unit = records.get(name, {})
                if unit.get('offlineResearchID') is None:
                    continue
                self.assertEqual(unit['id'], unit['offlineResearchID'])
                self.assertEqual(unit['index'], name[:7])
                rows = records[route['name']]['$components']['ShipUpgradeInfo']['$set']
                self.assertIn(name, rows)
                prev = rows[name]['$set']['prev']
                if prev:
                    self.assertIn(prev, rows)
                    self.assertIn(prev, nodes)
                else:
                    self.assertEqual(name[2:4], unit['$template'][2:4])

    def test_empty_launcher_is_absent_from_preview_and_battle(self):
        from ship_extensions import CLIENT_DATA
        import xml.etree.ElementTree as ET
        import port_arena
        codes = set(('PSSC101 PWSC101 PHSC101 PHSC104 PHSC105 PHSC106 PHSC109 '
                     'PHSC110 PHSC010 PHSC019 PISC102 PUSC001 PUSC012').split())
        targets = {sid:r for sid,r in ps.NATIVE_RESEARCH.items() if r['code'] in codes}
        if not any(r['code']=='PSSC101' for r in targets.values()):
            self.skipTest('Regional research not installed')
        with open(CLIENT_DATA, 'rb') as stream:
            records = json.load(stream)['records']
        lobby = os.path.join(os.path.dirname(os.path.dirname(CLIENT_DATA)), 'gui', 'lobby')
        self.assertEqual({r['code'] for r in targets.values()}, codes)
        for sid, route in targets.items():
            ship = ps.SHIPS[sid]
            rows = records[ship['name']]['$components']['ShipUpgradeInfo']['$set']
            path = os.path.join(lobby, 'moduletree', ship['index']+'.xml')
            panel = ET.parse(path)
            names = {n.get('name') for n in panel.findall('modules/module')}
            stock = ps._stock(ship)
            key = ship['modules'][str(stock['_Torpedoes'])]['name']
            self.assertIn(key, records)
            self.assertNotIn(key, rows)
            self.assertNotIn(key, names)
            self.assertTrue(names.issubset(rows))
            self.assertEqual(set(ps.client_units(sid, stock)),
                             {'_Hull','_Engine','_Artillery','_Suo'})
            state = dict(ships=[(sid,ps._unfitted(True))],crews=(0,[],({},)))
            battle = port_arena.native_ship(state,sid)
            self.assertTrue(battle['guns'])
            self.assertFalse(battle.get('tubes'))

    def test_all_regional_forks_with_legacy_commanders(self):
        import native_bootstrap, port_arena, port_crew
        from port_tech_tree import SHOP_LINES, TECH_TARGETS, apply
        if 'europe' not in SHOP_LINES:
            self.skipTest('Regional branches not installed')
        state = native_bootstrap.starter(qa=True)
        state['slots'] = 47
        state['wallet'].update(freeXP=10000000,credits=1000000000)
        costs = dict(state['wallet'])
        seen = set()
        for key in ('europe','netherlands','spain'):
            for title,group in SHOP_LINES[key][2]:
                for code in group:
                    sid = TECH_TARGETS[code]['id']
                    row = ps.NATIVE_RESEARCH[sid]
                    self.assertNotIn(sid,seen)
                    args = dict(ship=[code],operation=['research'])
                    if row['parent']:
                        self.assertIn(row['parent'],seen)
                        args['parent'] = [ps.NATIVE_RESEARCH[row['parent']]['code']]
                    apply(state,args)
                    apply(state,dict(ship=[code],operation=['buy']))
                    costs['freeXP'] -= row['xp']
                    costs['credits'] -= row['credits']
                    seen.add(sid)
                    if sid not in ps.SUPERSHIPS:
                        port_crew.apply(state,'HireDefaultCrew',dict(shipID=sid))
                    before = port_arena.native_ship(state,sid)
                    nation = ps.PACKAGE['port'][str(sid)]['nation']
                    self.assertEqual(before['crew'],port_crew.DEFAULT_CREW[nation])
                    for mid,unit in row.get('upgrades',{}).items():
                        for op in ('module-research','module-fit'):
                            apply(state,dict(ship=[code],operation=[op],module=[mid]))
                        costs['freeXP'] -= unit['costXP']
                        costs['credits'] -= unit['costCR']
                    after = port_arena.native_ship(state,sid)
                    self.assertTrue(after['guns'])
                    if code.startswith('PWSB'):
                        self.assertTrue(after['tubes'],code)
                        self.assertEqual(len(after['tubes']['launchers']),after['tubes']['count'])
                        if code=='PWSB016':
                            self.assertEqual([m['barrels'] for m in after['tubes']['launchers']],[1,2,2,1])
                    self.assertGreaterEqual(after['hp'],before['hp'])
                    self.assertEqual(after['crew'],before['crew'])
        self.assertEqual((len(seen),state['slots']),(47,0))
        self.assertEqual(state['wallet'],costs)
        for code,kind in [('PWSD205','_Suo'),('PWSB014','_Artillery'),('PHSC018','_Suo'),
                          ('PHSC108','_Hull'),('PWSD111','_Hull')]:
            row = ps.NATIVE_RESEARCH[TECH_TARGETS[code]['id']]
            self.assertEqual(ps.SHIPS[row['parent']]['modules'][str(row['module'])]['type'],kind)

    def test_dock_relogin_matches_live_upgrade_delta(self):
        import native_bootstrap as boot
        import port_changes
        rows = [(sid,row) for sid,row in ps.NATIVE_RESEARCH.items()
                if row['code']=='PJSB209' and row.get('upgrades')]
        if not rows:
            self.skipTest('Adatara module package not installed')
        sid,route = rows[0]
        state = boot.starter(qa=True)
        state['ships'].append((sid,ps._unfitted(True)))
        state['wallet'].update(freeXP=1000000,credits=100000000)
        ps.seed(state)
        before = copy.deepcopy(state)
        for key in route['upgrades']:
            for op in ('ExploreUserComponent','BuyAndInstallUserComponent'):
                ps.apply(state,op,dict(shipID=sid,ucID=int(key)))
        delta = port_changes.changes(before,state)
        root = tempfile.mkdtemp()
        self.addCleanup(os.rmdir,root)
        folder = os.path.join(root,'data')
        os.mkdir(folder)
        self.addCleanup(os.rmdir,folder)
        self.addCleanup(setattr,boot,'ROOT',boot.ROOT)
        boot.ROOT = root
        boot.write([],state=state)
        path = os.path.join(folder,'native-bootstrap.json')
        self.addCleanup(os.remove,path)
        with open(path,'rb') as stream:
            calls = json.load(stream)['sequence']
        payload, = [call['data'] for call in calls if call.get('resourceId')==5*256+42]
        dock = pickle.loads(zlib.decompress(payload.decode('hex')))
        packed = dict(dock['ships'])[sid][2]
        self.assertEqual(packed,delta['changedShips'][sid]['ucs'])
        self.assertIn(ps.BATTLE_UNITS[sid]['_Engine'],struct.unpack('<%dI'%(len(packed)//4),packed))
        for key,count in delta['storage'].items():
            self.assertEqual(dock['storage'][key],count)

    def test_research_and_mount_every_imported_upgrade(self):
        rows = [(sid,row['upgrades']) for sid,row in ps.NATIVE_RESEARCH.items() if row.get('upgrades')]
        if not rows:
            self.skipTest('Surface module package not installed')
        import arena_fitting
        import port_arena
        for sid,units in rows:
            ship = ps.SHIPS[sid]
            state = ps.seed(dict(ships=[(sid,ps._unfitted(True))],crews=(0,[],({},)),
                                 wallet=dict(freeXP=1000000,credits=100000000),storage={}))
            stock = port_arena.native_ship(state,sid)
            for key,unit in units.items():
                mid = int(key)
                args = dict(shipID=sid,ucID=mid)
                for child in unit['nextShips']:
                    self.assertRaises(ValueError,ps.apply,state,'ExploreShip',
                                      dict(shipID=child,prevShipID=sid))
                self.assertRaises(ValueError,ps.apply,state,'BuyAndInstallUserComponent',args)
                ps.apply(state,'ExploreUserComponent',args)
                self.assertRaises(ValueError,ps.apply,state,'ExploreUserComponent',args)
                ps.apply(state,'BuyAndInstallUserComponent',args)
                battle = port_arena.native_ship(state,sid)
                offset = 4*(1+arena_fitting._TYPES.index(unit['type']))
                self.assertEqual(struct.unpack_from('<I',battle['cd'],offset)[0],mid)
                hull=port_arena.IMPORTED_STATS.get(sid,{}).get('hulls',{}).get(key,{})
                if unit['type']=='_Hull' and hull.get('tubes'):
                    tube=str(ps._stock(ship)['_Torpedoes'])
                    upgraded=hull['tubes'][tube]
                    self.assertEqual(battle['tubes']['ammo'],upgraded['ammo'])
                    self.assertEqual(battle['tubes']['delay'],upgraded['speeds'][0][0])
                    self.assertEqual(battle['tubes']['count'],stock['tubes']['count'])
                elif unit['type']!='_Torpedoes':
                    self.assertEqual(battle['tubes'],stock['tubes'])
                if unit['type']=='_Hull':
                    self.assertEqual(battle['hp'],unit['health'],ship['index'])
                    self.assertAlmostEqual(battle['motion'][2],unit['rudder'])
                elif unit['type']=='_Torpedoes':
                    self.assertEqual(battle['tubes']['ammo'][0][1:3],[unit['speed'],unit['range']])
                    self.assertNotEqual(battle['tubes']['ammo'],stock['tubes']['ammo'])
                    self.assertEqual(battle['tubes']['count'],stock['tubes']['count'])
                elif unit['type']=='_Artillery':
                    self.assertEqual(battle['guns']['ammo'],unit['guns']['ammo'])
                    self.assertNotEqual(battle['guns']['ammo'],stock['guns']['ammo'])
                    self.assertEqual(battle['guns']['clientBarrels'],(1,1,1))
                else:
                    self.assertAlmostEqual(battle['guns']['distance'],
                                           stock['guns']['distance']*unit['reach'],msg=ship['index'])
                prev = ps.BATTLE_UNITS.get(sid,{}).get(unit['type'],unit['prev'])
                packed = ps.client_ship(sid,dict(state['ships'])[sid])[2]
                wire = struct.unpack('<%dI'%(len(packed)//4),packed)
                self.assertIn(mid,wire)
                self.assertNotIn(prev,wire)
                self.assertEqual(ps.client_storage(state['storage'])[prev],1)
                ps.apply(state,'InstallUserComponent',dict(shipID=sid,ucID=prev))
                self.assertEqual(port_arena.native_ship(state,sid)['cd'],stock['cd'])
                self.assertEqual(state['storage'][mid],1)
            self.assertEqual(state['wallet']['freeXP'],1000000-sum(u['costXP'] for u in units.values()))
            self.assertEqual(state['wallet']['credits'],100000000-sum(u['costCR'] for u in units.values()))
