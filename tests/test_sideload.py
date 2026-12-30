"""Exercise the optional 15.08 catalog with temporary dock states only."""
import unittest

import arena_air
import arena_skills
import port_arena
import port_ships
import port_tech_tree as tech
from test_arena_duel import ArenaCodec


@unittest.skipUnless('3550459600' in tech.SUPPLEMENTAL, 'Needs optional 15.08 ships')
class SideLoadTests(unittest.TestCase):
    def test_unique_arp_yamato_and_supplemental_ids(self):
        self.assertEqual(len(tech.SUPPLEMENTAL), 629)
        self.assertNotIn('3560912592', tech.SUPPLEMENTAL)
        matches = [k for k,v in port_ships.SHIPS.items() if v['index']=='PJSB700']
        self.assertEqual(matches, [3560912592])
        self.assertEqual(len(port_ships.SHIPS), 1043 + len(port_ships.REFITS))

    def test_malta_and_roosevelt_have_distinct_names(self):
        from port_web import title
        malta = title(port_ships.SHIPS[3760175056])
        roosevelt = title(port_ships.SHIPS[3760175088])
        self.assertNotEqual(malta,roosevelt)

    def test_all_supplemental_carriers_initialize_with_old_flight_controls(self):
        skill = arena_skills.resolve(dict(paramsId=4293043920,effectiveness=1.,learnedSkills=1<<14))
        carriers = [int(k) for k,v in tech.SUPPLEMENTAL.items() if v['species']=='AirCarrier']
        self.assertGreaterEqual(len(carriers), 34)
        for sid in carriers:
            row = port_ships._unfitted(True)
            state = dict(ships=[(sid,row)],crews=(0,[],({},{})))
            port_arena.native_ship(state,sid)
            wing = arena_air.AirWing(sid,row)
            self.assertTrue(wing.groups,sid)
            wing.fit_skills(skill)
            self.assertTrue(wing.initial(ArenaCodec()),sid)

    def test_research_and_purchase_each_detached_carrier_once(self):
        self.assertEqual(len(tech.EXTRA_RTS), 16)
        for sid,ship in tech.EXTRA_RTS.items():
            state = dict(ships=[],slots=1,storage={},
                         wallet=dict(freeXP=ship['costXP'],credits=ship['costCR']))
            params = dict(ship=['rts-%d'%sid],operation=['research'])
            tech.apply(state,params)
            self.assertEqual(state['wallet']['freeXP'],0)
            self.assertFalse(dict(state['ships'])[sid][0])
            self.assertRaises(ValueError,tech.apply,state,params)
            params['operation'] = ['buy']
            tech.apply(state,params)
            self.assertEqual(state['wallet']['credits'],0)
            self.assertTrue(dict(state['ships'])[sid][0])
            self.assertRaises(ValueError,tech.apply,state,params)
            self.assertEqual(len(state['ships']),1)
            fresh = dict(ships=[],storage={})
            port_ships.unlock_branch(fresh,sid)
            self.assertFalse(dict(fresh['ships'])[sid][0])
