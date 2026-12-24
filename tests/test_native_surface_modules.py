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
                self.assertEqual(battle['tubes'],stock['tubes'])
                if unit['type']=='_Hull':
                    self.assertEqual(battle['hp'],unit['health'],ship['index'])
                    self.assertAlmostEqual(battle['motion'][2],unit['rudder'])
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
