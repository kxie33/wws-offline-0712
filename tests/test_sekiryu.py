"""RTS carrier production, redemption and client parameter isolation."""
import copy
import sys
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,os.path.join(ROOT,'server'))
sys.path.insert(0,os.path.join(ROOT,'tools'))
import arena_air
import native_bootstrap
import native_sekiryu
import port_arena
import port_arsenal
import port_catalog
import port_ships
import sekiryu
from arena_duel import Duel
from test_arena_fleet import ArenaCodec, MUSASHI, scene


@unittest.skipUnless(sekiryu.BASE in port_ships.SHIPS,'requires 1219756 XI pack')
class Sekiryu(unittest.TestCase):
    def setUp(self):
        self.state = state = native_bootstrap.starter(qa=True)
        self.card = next(c for c in port_catalog.cards(state,'armory') if c['sid']==sekiryu.SHIP)
        self.before = copy.deepcopy(state)
        port_arsenal.redeem(state,self.card['key'])
        ship = port_arena.native_ship(state,sekiryu.SHIP)
        self.air = arena_air.AirWing(sekiryu.SHIP,dict(state['ships'])[sekiryu.SHIP])
        self.duel = Duel(ArenaCodec(),ship,scene(MUSASHI)[0],self.air)
        self.use = self.duel.consumables.use

    def test_claim(self):
        self.assertIn('data-buy="1"',port_catalog.tile(self.card))
        self.assertEqual(self.state['wallet'],self.before['wallet'])
        self.assertEqual(self.state['slots'],self.before['slots'])
        self.assertRaises(ValueError,port_arsenal.redeem,self.state,self.card['key'])
        self.assertEqual(len(self.air.groups),7)
        self.assertEqual(port_ships.SHIPS[sekiryu.BASE]['abilities'][2],[])
        self.assertEqual(port_ships.SHIPS[sekiryu.SHIP]['abilities'][2],[sekiryu.FACTORY])
        self.assertEqual(sum(self.duel.trainer.capacity.values()),100)

    def test_missing_only_and_repeat(self):
        self.assertFalse(self.use(19))
        self.assertNotIn(19,self.duel.consumables.ready)
        full = dict(self.air.pool)
        self.air.pool['Dive'] -= 3
        self.assertTrue(self.use(19))
        self.assertEqual(self.air.pool,full)
        self.assertFalse(self.duel.consumables.eclipse())
        self.assertEqual(self.duel.consumables.charges[19],-1)
        self.air.pool = dict.fromkeys(full,0)
        self.duel.clock = 300.
        self.assertFalse(self.use(19))
        for i,total in enumerate((30,60,72),1):
            self.duel.clock = i*301.
            self.assertTrue(self.use(19))
            self.assertEqual(sum(self.air.pool.values()),total)
            self.assertTrue(all(n<=full[k] for k,n in self.air.pool.items()))

    def test_disbanded_and_flying(self):
        self.air.initial(self.duel.w)
        first,second = self.air.groups[:2]
        first.update(state=arena_air.DISBANDED,count=0)
        second.update(state=arena_air.FLY,count=2)
        original = copy.deepcopy(second)
        self.air.pool['Fighter'] = 0
        self.assertTrue(self.use(19))
        self.assertEqual(first['state'],arena_air.PREPARING)
        self.assertEqual(first['count'],first['maximum'])
        self.assertEqual(second,original)
        self.assertFalse(sekiryu.production(self.air,self.duel.trainer.capacity))


class ClientHook(unittest.TestCase):
    def test_independent_ship(self):
        class Params(object):
            data = {'PJSA111_Sekiryu':dict(A_Hull={'model':'base'},ShipUpgradeInfo={},
                        ShipAbilities={'AbilitySlot2':{'abils':[]}}),
                    'PXY006_CrashAll':dict(Default={'workTime':10.}),
                    'PCM003_Airplanes_Mod_I':dict(id=23,ships=['PJSA111_Sekiryu'])}
            dataByID = {}
        env = dict(GameParams=Params,load=lambda:None)
        exec native_sekiryu.PARAMS in env
        env['load']()
        env['load']()
        self.assertEqual(Params.dataByID[sekiryu.FACTORY]['Default']['reloadTime'],300.)
        self.assertEqual(Params.dataByID[sekiryu.SHIP]['ShipAbilities']['AbilitySlot2']['abils'],
                         [(sekiryu.ABILITY,'Default')])
        self.assertEqual(Params.data['PJSA111_Sekiryu']['A_Hull']['model'],'base')
        self.assertEqual(Params.dataByID[23]['ships'].count(sekiryu.NAME),1)
