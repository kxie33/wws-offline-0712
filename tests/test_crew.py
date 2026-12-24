"""Python 2.7 tests. All profiles and transactions are in memory."""
import os
import sys
import time
import unittest
from copy import deepcopy

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import native_bootstrap
import native_msgpack
import port_crew as crew
import port_ships
import port_store

ERIE, HAKURYU, MIDWAY = 4293834736, 4277122768, 4279220208


class TestCrew(unittest.TestCase):
    def test_maya_purchase_delivers_once(self):
        sid = port_ships.MAYA_SHIP
        import port_arsenal
        self.wallet['steel'] = 12500
        port_arsenal.redeem(self.state,223)
        _, rows, (assigned, _) = self.state['crews']
        ids = [r[0] for r in rows if r[1]==3857884880]
        self.assertEqual(len(ids),1)
        self.assertEqual(assigned[ids[0]],sid)
        self.assertFalse(crew.deliver_arp(self.state,sid))
        self.assertTrue(crew._compatible(self.state,sid,crew.DEFAULT_CREW['Japan']))
        self.assertTrue(crew._compatible(self.state,sid,3857884880))

    def test_maya_grant_preserves_assigned_commander(self):
        sid = port_ships.MAYA_SHIP
        self.state['ships'].append((sid,port_ships._unfitted(True)))
        _,rows,(assigned,_) = self.state['crews']
        assigned[rows[0][0]] = sid
        self.assertTrue(crew.deliver_arp(self.state,sid))
        _,updated,(assigned,_) = self.state['crews']
        self.assertEqual(assigned[rows[0][0]],sid)
        self.assertEqual(updated[-1][1],3857884880)
        self.assertNotIn(updated[-1][0],assigned)

    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        crew.seed(self.state)
        self.wallet = self.state['wallet']
        self.wallet.update(gold=2000, credits=500000, freeXP=200000, eliteXP=200000)

    def run_op(self, op, **args):
        before = deepcopy(self.state)
        self.assertTrue(crew.apply(self.state, op, args))
        return crew.changes(before, self.state)

    def reject(self, op, **args):
        before = deepcopy(self.state)
        self.assertRaises(ValueError, crew.apply, self.state, op, args)
        self.assertEqual(before, self.state)

    def test_tier_requirements_skill_points_and_reset(self):
        self.reject('LearnCrewSkill', crewID=1, skillType=3)
        self.reject('LearnCrewSkill', crewID=1, skillType=6)
        self.reject('LearnCrewSkill', crewID=1, skillType=True)
        for skill in (10, 3, 1, 9, 12, 14, 11):
            delta = self.run_op('LearnCrewSkill', crewID=1, skillType=skill)
            self.assertEqual(delta['changedCrews'][1]['skills'][-1], skill)
        self.reject('LearnCrewSkill', crewID=1, skillType=18)
        self.reject('LearnCrewSkill', crewID=1, skillType=10)
        self.wallet['gold'] = 474
        self.reject('RedistributeCrewSkills', crewID=1, resetType=0)
        self.wallet['gold'] = 475
        delta = self.run_op('RedistributeCrewSkills', crewID=1, resetType=0)
        self.assertEqual(delta, {'changedCrews': {1: {'skills': []}}})
        self.assertEqual(self.wallet['gold'], 0)
        self.run_op('LearnCrewSkill', crewID=1, skillType=32)
        self.reject('LearnCrewSkill', crewID=1, skillType=32)
        self.run_op('RedistributeCrewSkills', crewID=1, resetType=1)
        self.assertEqual(self.wallet['eliteXP'], 190000)

    def test_across_ships_and_retraining(self):
        self.reject('AssignCrew', crewID=1, shipID=HAKURYU)
        self.reject('AssignCrew', crewID=1, shipID=4000000000)
        self.reject('RetrainCrew', crewID=1, specializationShipID=MIDWAY, retrainingType=2)
        self.assertEqual(self.run_op('AssignCrew', crewID=1, shipID=MIDWAY),
                         {'crewsAssignments': ({1: MIDWAY, 3: 0}, {})})
        self.assertEqual(self.state['crews'][2][0], {1: MIDWAY, 2: HAKURYU})
        target = dict(crewID=1, specializationShipID=MIDWAY)
        delta = self.run_op('RetrainCrew', retrainingType=1, **target)
        self.assertEqual(delta['changedCrews'][1], {'spec': MIDWAY, 'adapt_penalty': 250000,
                                                   'retraining': 1})
        self.reject('RetrainCrew', retrainingType=1, **target)
        delta = self.run_op('RetrainCrew', retrainingType=2, **target)
        self.assertEqual(self.wallet['credits'], 300000)
        self.assertEqual(delta['changedCrews'][1]['adapt_earned'], 125000)
        self.wallet['eliteXP'] = 25000
        self.run_op('RetrainCrew', retrainingType=4, **target)
        self.assertEqual((self.wallet['eliteXP'], self.wallet['freeXP']), (0, 100000))
        self.assertEqual(self.state['crews'][1][0][8:11], (0, 0, 0))
        self.run_op('AssignCrew', crewID=1, shipID=ERIE)
        self.run_op('RetrainCrew', crewID=1, specializationShipID=ERIE, retrainingType=3)
        self.assertEqual(self.wallet['gold'], 1500)

    def test_reserve_capacity_hiring_and_level(self):
        self.run_op('DisembarkCrew', crewID=1)
        self.reject('DisembarkCrew', crewID=1)
        self.reject('HireCrew', shipID=ERIE, crewParamsID=crew.DEFAULT_CREW['Japan'])
        self.reject('HireCrew', shipID=ERIE, UIDataInt=255)
        self.reject('HireCrew', shipID=ERIE, UIDataStr='\x0199\x030')
        delta = self.run_op('HireCrew', shipID=ERIE, crewParamsID=crew.DEFAULT_CREW['USA'],
                            training=1, UIDataInt=2, UIDataStr='\x011\x032')
        self.assertEqual(delta['addedCrews'][4], (4, 4293044208, '\x011\x032', 0, 2, [],
                                                  ERIE, 2, 0, 0, 0, [0, 0, 0]))
        self.assertEqual(self.wallet['credits'], 492500)
        self.run_op('CrewLevelUp', crewID=4, level=4)
        self.assertEqual(self.wallet['eliteXP'], 193500)
        self.reject('CrewLevelUp', crewID=4, level=21)
        self.reject('CrewLevelUp', crewID=4, level=20)
        self.run_op('HireCrew', shipID=ERIE, training=2)
        self.assertEqual(self.wallet['gold'], 1975)
        self.run_op('HireDefaultCrew', shipID=ERIE)
        self.run_op('HireDefaultCrew', shipID=ERIE)
        self.reject('HireCrew', shipID=ERIE, training=2)
        self.reject('DisembarkCrew', crewID=7)
        self.run_op('AssignCrew', crewID=1, shipID=ERIE)
        self.assertEqual(self.run_op('IncreaseBarracksCapacity'), {'barracksCapacity': 4})
        self.assertEqual(self.wallet['gold'], 1875)
        self.run_op('DisembarkCrew', crewID=1)

    def test_dismissal_period_undo_and_expiry(self):
        delta = self.run_op('FireCrew', crewID=3)
        deadline = delta['crewsAssignments'][1][3]
        self.assertAlmostEqual(deadline - time.time(), 300, delta=2)
        self.reject('AssignCrew', crewID=3, shipID=MIDWAY)
        self.assertEqual(self.run_op('UnfireCrew', crewID=3),
                         {'crewsAssignments': ({}, {3: 0})})
        self.reject('UnfireCrew', crewID=3)
        self.run_op('FireCrew', crewID=3)
        self.state['crews'][2][1][3] = 123
        self.reject('UnfireCrew', crewID=3)
        before = deepcopy(self.state)
        self.assertFalse(crew.expire(self.state, 122))
        self.assertTrue(crew.expire(self.state, 123))
        self.assertEqual(crew.changes(before, self.state), {'removedCrews': [3],
                                                           'crewsAssignments': ({}, {3: 0})})
        delta = self.run_op('HireDefaultCrew', shipID=MIDWAY)
        self.assertIn(4, delta['addedCrews'])

    def test_disk_format_and_vanity(self):
        self.assertFalse(crew.apply(self.state, 'BuyShip', {}))
        self.reject('SetCrewVanity', crewID=1, vanityType=3, value=True)
        delta = self.run_op('SetCrewVanity', crewID=1, vanityType=2, value=True)
        self.assertEqual(delta, {'changedCrews': {1: {'vanities': [0, 0, 1]}}})
        self.run_op('LearnCrewSkill', crewID=2, skillType=28)
        self.run_op('FireCrew', crewID=3)
        restored = port_store.restore(native_msgpack.dumps(self.state))
        self.assertEqual(self.state['crews'], restored['crews'])
        self.assertEqual(crew.changes(self.state, restored), {})

    def test_ship_sale_and_repurchase(self):
        self.state['locked'][ERIE] = 1
        self.reject('DisembarkCrew', crewID=1)
        self.reject('AssignCrew', crewID=3, shipID=ERIE)
        self.state['locked'].clear()
        self.run_op('DisembarkCrew', crewID=1)
        port_ships.apply(self.state, 'SellShip', {'shipID': ERIE})
        self.reject('AssignCrew', crewID=1, shipID=ERIE)
        self.reject('HireDefaultCrew', shipID=ERIE)
        port_ships.apply(self.state, 'BuyShip', {'shipID': ERIE})
        self.run_op('AssignCrew', crewID=1, shipID=ERIE)
        self.assertEqual(self.state['crews'][2][0][1], ERIE)

    def test_all_nations_have_matching_default_crews(self):
        nations = {s['nation']: sid for sid, s in port_ships.SHIPS.items()}
        self.assertEqual(set(nations)-{'Spain','Europe','Netherlands'}, set(crew.DEFAULT_CREW))
        for nation, sid in nations.items():
            if sid not in dict(self.state['ships']):
                self.state['ships'].append((sid, (True, 0, '', [])))
            added = self.run_op('HireDefaultCrew', shipID=sid)['addedCrews']
            row = next(iter(added.values()))
            pool = port_ships.PACKAGE.get('port',{}).get(str(sid),{}).get('nation',nation)
            self.assertEqual((row[1], row[4], row[6]), (crew.DEFAULT_CREW[pool], 1, sid))


if __name__ == '__main__':
    unittest.main()
