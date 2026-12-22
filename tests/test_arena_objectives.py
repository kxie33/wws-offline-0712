"""Local objective modes against a complete 24-ship roster and native schema."""
import sys
import os
import math
import unittest

sys.path.insert(0,os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'server'))
from arena_codec import ArenaCodec
from arena_objectives import Objectives, STANDARD, DOMINATION, ARMS_RACE
from port_arena import objective_updates


class Ship(object):
    def __init__(self,team,serial):
        self.team,self.identity = team,1001+1000*team+serial
        self.hp,self.species = 10000,'Destroyer'
        self.position = (-540.+serial*45.,0.,560.*(1-2*team))

    def sail(self,zone):
        self.position = zone['position'][0],0.,zone['position'][1]


class ObjectiveTests(unittest.TestCase):
    def setUp(self):
        self.ships = tuple(tuple(Ship(team,serial) for serial in range(12)) for team in (0,1))
        self.roster = self.ships[0]+self.ships[1]

    def inside(self,goal,point):
        return math.hypot(goal[0]-point['position'][0],goal[2]-point['position'][1])<point['radius']

    def test_score_only_base_transfers_income_without_finishing(self):
        o = Objectives(STANDARD,score_only=True)
        self.ships[0][0].sail(o.snapshot()['zones'][1])
        o.tick(180.,self.roster)
        self.assertEqual(o.zones[1].owner,0)
        self.assertEqual(o.scores,[360,300])
        self.assertIsNone(o.outcome)
        o.tick(186.,self.roster)
        self.assertEqual(o.scores,[364,300])

    def test_score_only_zero_does_not_end_but_target_time_and_elimination_do(self):
        for mode in (STANDARD,DOMINATION,ARMS_RACE):
            o = Objectives(mode,score_only=True)
            o.scores = [500,0]
            o.tick(.1,self.roster)
            self.assertIsNone(o.outcome)
            o.scores[0]=1000
            o.tick(.2,self.roster)
            self.assertEqual((o.outcome,o.reason),('win','score'))
        o=Objectives(DOMINATION,duration=5.,score_only=True)
        o.scores=[0,60]
        o.tick(5.,self.roster)
        self.assertEqual((o.outcome,o.reason),('loss','time'))
        o=Objectives(STANDARD,score_only=True)
        for ship in self.ships[1]:
            ship.hp=0
        o.tick(.5,self.roster)
        self.assertEqual((o.outcome,o.reason),('win','elimination'))

    def test_standard_blocks_enemy_income_then_wins_by_base_capture(self):
        objectives = Objectives(STANDARD)
        objectives.tick(6.,self.roster)
        self.assertEqual(objectives.snapshot()['scores'],(302,302))
        target = objectives.snapshot()['zones'][1]
        self.ships[0][0].sail(target)
        self.ships[0][1].sail(target)
        objectives.tick(126.,self.roster)
        state = objectives.snapshot()
        self.assertEqual((objectives.outcome,objectives.reason),('win','base_capture'))
        self.assertEqual(state['scores'],(1000,302))
        self.assertEqual(state['zones'][1]['owner'],0)

    def test_standard_releases_one_reserve_after_all_attackers_sink(self):
        objectives = Objectives(STANDARD)
        defenders = [self.ships[team][slot] for team in (0,1) for slot in (1,5)]
        for ship in self.roster:
            if ship not in defenders:
                ship.hp = 0
        # Record already sunk hulls so only navigation is exercised here.
        objectives._sunk = {ship.identity for ship in self.roster if not ship.hp}
        objectives.tick(1.,self.roster)
        self.assertIsNone(objectives.outcome)
        for team in (0,1):
            home,away = objectives.snapshot()['zones'][::(1-2*team)]
            ships = [ship for ship in defenders if ship.team==team]
            self.assertEqual(sum(self.inside(objectives.npc_goal(ship),away) for ship in ships),1)
            self.assertEqual(sum(self.inside(objectives.npc_goal(ship),home) for ship in ships),1)
        first = tuple(objectives._standard_reserves)
        objectives.tick(2.,self.roster)
        self.assertEqual(tuple(objectives._standard_reserves),first)

    def test_domination_contest_damage_and_ownership_income(self):
        objectives = Objectives(DOMINATION)
        zones = objectives.snapshot()['zones']
        self.assertEqual([zone['owner'] for zone in zones],[-1,-1,-1])
        cap = zones[0]
        own,enemy = self.ships[0][0],self.ships[1][0]
        own.sail(cap)
        objectives.tick(20.,self.roster)
        self.assertAlmostEqual(objectives.snapshot()['zones'][0]['progress'],1./3.)
        enemy.sail(cap)
        objectives.tick(35.,self.roster)
        self.assertTrue(objectives.snapshot()['zones'][0]['contested'])
        self.assertAlmostEqual(objectives.snapshot()['zones'][0]['progress'],1./3.)
        objectives.on_damage(own.identity)
        objectives.tick(35.,self.roster)
        self.assertAlmostEqual(objectives.snapshot()['zones'][0]['progress'],1./6.)
        enemy.position = (0.,0.,-550.)
        events = objectives.tick(85.,self.roster)
        self.assertEqual(events[0]['contributors'],{own.identity:60.})
        self.assertEqual(objectives.snapshot()['scores'],(303,300))
        objectives.tick(90.,self.roster)
        self.assertEqual(objectives.snapshot()['scores'],(306,300))
        enemy.sail(cap)
        objectives.tick(95.,self.roster)
        self.assertEqual(objectives.snapshot()['scores'],(306,300))

    def test_sink_scores_count_once_and_elimination_and_timeout_are_distinct(self):
        objectives = Objectives(STANDARD)
        self.ships[1][0].hp = 0
        objectives.tick(1.,self.roster)
        objectives.tick(2.,self.roster)
        self.assertEqual(objectives.snapshot()['scores'],(330,255))
        for ship in self.ships[1]:
            ship.hp = 0
        objectives.tick(3.,self.roster)
        self.assertEqual((objectives.outcome,objectives.reason),('win','elimination'))
        draw = Objectives(DOMINATION,duration=1.)
        for ship in self.roster:
            ship.hp = 10000
        draw.tick(1.,self.roster)
        self.assertEqual((draw.outcome,draw.reason),('draw','time'))

    def test_each_reported_hit_halves_only_that_ships_capture_progress(self):
        objectives = Objectives(DOMINATION)
        cap = objectives.snapshot()['zones'][0]
        own,ally = self.ships[0][:2]
        own.sail(cap)
        ally.sail(cap)
        objectives.tick(20.,self.roster)
        own.hp -= 200
        objectives.on_damage(own.identity)
        objectives.on_damage(own.identity)
        objectives.tick(20.,self.roster)
        self.assertAlmostEqual(objectives.snapshot()['zones'][0]['progress'],.3125)
        ally.hp -= 100
        objectives.tick(20.,self.roster)
        self.assertAlmostEqual(objectives.snapshot()['zones'][0]['progress'],.1875)

    def test_defense_uses_original_attackers_and_completed_captures_credit_the_team(self):
        objectives = Objectives(DOMINATION)
        own,ally = self.ships[0][:2]
        first,second = self.ships[1][:2]
        zone = objectives.snapshot()['zones'][0]
        own.sail(zone)
        objectives.tick(18.,self.roster)
        for attacker in (first,second,first):
            objectives.on_damage(own.identity,attacker.identity)
        events = objectives.tick(18.,self.roster)
        self.assertEqual([(e['kind'],e['ship'],e['ribbon']) for e in events],
                         [('defense',first.identity,True),('defense',second.identity,True),
                          ('defense',first.identity,False)])
        self.assertEqual(objectives.player_stats(first.identity)['dropped_capture_points'],19)
        self.assertEqual(objectives.player_stats(first.identity)['RIBBON_BASE_DEFENSE'],1)
        self.assertEqual(objectives.player_stats(second.identity)['team_dropped_points'],26)
        objectives.tick(75.,self.roster)
        self.assertEqual(objectives.player_stats(own.identity)['capture_points'],0)
        ally.sail(zone)
        events = objectives.tick(75.5,self.roster)
        self.assertEqual(events[0]['ribbons'],{own.identity:'RIBBON_BASE_CAPTURE',
                                                ally.identity:'RIBBON_BASE_CAPTURE_ASSIST'})
        self.assertEqual(objectives.player_stats(own.identity)['capture_points'],99)
        self.assertEqual(objectives.player_stats(ally.identity)['cp_capture_points'],1)
        self.assertEqual(objectives.player_stats(ally.identity)['team_captured_points'],100)
        self.assertEqual(objectives.player_stats(self.ships[0][2].identity)['team_captured_points'],100)

    def test_score_only_standard_sends_both_teams_forward(self):
        objectives = Objectives(STANDARD,score_only=True)
        zones = objectives.snapshot()['zones']
        for side in (0,1):
            self.ships[1-side][0].sail(zones[side])
        objectives.tick(.25,self.roster)
        for side in (0,1):
            for bot in self.ships[side][1:]:
                self.assertTrue(self.inside(objectives.npc_goal(bot),zones[1-side]))

    def test_bots_attack_and_defend_standard_bases_using_separate_stations(self):
        objectives = Objectives(STANDARD)
        own,away = objectives.snapshot()['zones']
        defender,attacker,reserve = self.ships[0][1],self.ships[0][3],self.ships[0][2]
        self.assertTrue(self.inside(objectives.npc_goal(defender),own))
        self.assertTrue(self.inside(objectives.npc_goal(attacker),away))
        self.assertNotEqual(objectives.npc_goal(attacker),objectives.npc_goal(reserve))
        self.assertTrue(self.inside(objectives.npc_goal(reserve),away))
        reserve.position = (0.,0.,520.)
        self.ships[1][0].sail(own)
        objectives.tick(.25,self.roster)
        self.assertTrue(self.inside(objectives.npc_goal(reserve),own))
        self.assertTrue(self.inside(objectives.npc_goal(attacker),away))

    def test_domination_bots_spread_then_reinforce_a_non_owned_zone(self):
        objectives = Objectives(DOMINATION)
        zones = objectives.snapshot()['zones']
        patrol,anchor,flank = self.ships[0][1:4]
        for ship,zone in zip((patrol,anchor,flank),zones):
            ship.position = (zone['position'][0],0.,420.)
            self.assertTrue(self.inside(objectives.npc_goal(ship),zone))
        patrol.sail(zones[0])
        anchor.sail(zones[1])
        objectives.tick(60.,self.roster)
        self.assertTrue(self.inside(objectives.npc_goal(anchor),zones[1]))
        self.assertTrue(self.inside(objectives.npc_goal(patrol),zones[2]))

    def test_arms_race_bots_use_visible_pickups_until_late_center_opens(self):
        objectives = Objectives(ARMS_RACE,seed=37)
        scout,flank = self.ships[0][1:3]
        first_wave = objectives.snapshot()['pickups']
        self.assertTrue(any(self.inside(objectives.npc_goal(scout),p) for p in first_wave))
        self.assertFalse(any(p['active'] for p in first_wave))
        self.assertEqual(objectives.clock,0.)
        objectives.tick(479.75,self.roster)
        self.assertTrue(any(self.inside(objectives.npc_goal(flank),p) for p in objectives.snapshot()['pickups']))
        objectives.tick(480.,self.roster)
        self.assertTrue(self.inside(objectives.npc_goal(flank),objectives.snapshot()['zones'][0]))
        self.assertTrue(any(self.inside(objectives.npc_goal(scout),p) for p in objectives.snapshot()['pickups']))
        scout.hp = 0
        self.assertIsNone(objectives.npc_goal(scout))

    def test_arms_race_pickup_and_late_center_award_team_buffs_and_points(self):
        objectives = Objectives(ARMS_RACE,seed=37)
        same_layout = Objectives(ARMS_RACE,seed=37)
        self.assertEqual(objectives.snapshot()['pickups'],same_layout.snapshot()['pickups'])
        self.assertFalse(objectives.snapshot()['zones'][0]['enabled'])
        pickup = objectives.snapshot()['pickups'][0]
        own,enemy = self.ships[0][0],self.ships[1][0]
        own.sail(pickup)
        enemy.sail(pickup)
        objectives.tick(120.,self.roster)
        self.assertEqual(objectives.snapshot()['scores'],(500,500))
        self.ships[0][1].sail(pickup)
        events = objectives.tick(120.25,self.roster)
        self.assertEqual(len(events),1)
        event = events[0]
        self.assertEqual((event['kind'],event['team'],event['collector']),('pickup',0,own.identity))
        state = objectives.snapshot()
        self.assertEqual(state['scores'],(520,480))
        self.assertEqual(state['rewards'],{own.identity:1})
        self.assertEqual(state['buffs'][0],{pickup['buff']:1})
        self.assertFalse(objectives.tick(120.50,self.roster))
        own.sail(state['zones'][0])
        objectives.tick(479.75,self.roster)
        self.assertFalse(objectives.snapshot()['zones'][0]['enabled'])
        objectives.tick(600.,self.roster)
        zone = objectives.snapshot()['zones'][0]
        self.assertTrue(zone['enabled'])
        self.assertEqual(zone['owner'],0)
        self.assertLess(zone['radius'],160.)
        objectives.tick(602.,self.roster)
        self.assertEqual(objectives.snapshot()['scores'],(530,480))

    def test_native_state_encodes_all_unclaimed_pickup_rings_with_extended_length(self):
        w = ArenaCodec()
        for mode,elapsed,size in ((STANDARD,0.,0),(DOMINATION,0.,0),(ARMS_RACE,840.,17)):
            objectives = Objectives(mode)
            objectives.tick(elapsed,self.roster)
            state = w.default(dict(kind='BATTLE_LOGIC_STATE'))
            state.update(objectives.native_state())
            self.assertEqual(len(state['interactiveZones']),size)
            packet = w.property('BattleLogic','state',state)
            self.assertEqual(packet['lengthBytes'],1)
            payload = len(packet['data'])//2
            self.assertGreater(payload,0)
            if mode==ARMS_RACE:
                # An ordinary Variable8 header is insufficient. The backend
                # already has a reliable extended-length Variable8 transport.
                self.assertGreaterEqual(payload,255)
                self.assertLess(payload,1100)

    def test_live_update_uses_native_nested_mission_and_point_paths(self):
        w = ArenaCodec()
        objectives = Objectives(DOMINATION)
        before = objectives.native_state()
        objectives.scores[0] = 305
        objectives.zones[1].progress = .5
        packets = objective_updates(w,before,objectives.native_state())
        self.assertEqual([p['id'] for p in packets],[25,0x41,0x41,26])
        self.assertEqual(packets[1]['data'],'ad0a0231012c01')  # missions.teamsScore = [305,300]
        self.assertEqual(packets[2]['data'],'ac54e00000003f00000000')  # controlPoints[1].progress

    def test_pickup_wave_updates_existing_rings_then_appends_new_rings(self):
        w = ArenaCodec()
        objectives = Objectives(ARMS_RACE)
        before = objectives.native_state()
        objectives.tick(120.,self.roster)
        after = objectives.native_state()
        active,pending = after['interactiveZones'][0],after['interactiveZones'][2]
        self.assertEqual((active['type'],active['team0State'],pending['team0State']),(1,3,1))
        packets = objective_updates(w,before,after)
        self.assertEqual([p['id'] for p in packets],[25,0x41,0x41,0x41,0x41,0x42,0x42,26])
        self.assertTrue(packets[5]['data'].startswith('acaa'))  # interactiveZones[2:2]
        collector = self.ships[0][0]
        pickup = objectives.snapshot()['pickups'][0]
        collector.sail(pickup)
        objectives.tick(120.5,self.roster)
        packets = objective_updates(w,after,objectives.native_state())
        self.assertEqual([p['id'] for p in packets],[25,0x41,0x42,26])

    def test_arms_race_center_changes_interactive_ring_radius(self):
        w = ArenaCodec()
        objectives = Objectives(ARMS_RACE)
        objectives.tick(480.,self.roster)
        before = objectives.native_state()
        self.assertTrue(before['controlPoints'][0]['isEnabled'])
        self.assertFalse(before['controlPoints'][0]['isVisible'])
        self.assertEqual(before['interactiveZones'][-1]['type'],4)
        objectives.tick(485.,self.roster)
        after = objectives.native_state()
        self.assertEqual(after['interactiveZones'][-1]['radius'],159.)
        packets = objective_updates(w,before,after)
        self.assertEqual([p['id'] for p in packets],[25,0x41,26])

    def test_arms_race_center_publishes_both_perspectives_at_unchanged_radius(self):
        w = ArenaCodec()
        for owner,expected in ((0,(3,2)),(1,(2,3))):
            objectives = Objectives(ARMS_RACE)
            objectives.tick(480.,self.roster)
            objectives.tick(960.,self.roster)
            before = objectives.native_state()
            self.ships[owner][0].sail(objectives.zones[0].snapshot())
            events = objectives.tick(1081.,self.roster)
            after = objectives.native_state()
            old_ring,new_ring = before['interactiveZones'][-1],after['interactiveZones'][-1]
            self.assertEqual((old_ring['radius'],new_ring['radius']),(55,55))
            self.assertEqual((old_ring['team0State'],old_ring['team1State']),(1,1))
            self.assertEqual((new_ring['team0State'],new_ring['team1State']),expected)
            self.assertTrue(any(e['kind']=='capture' and e['team']==owner for e in events))
            packets = objective_updates(w,before,after)
            self.assertEqual([packet['id'] for packet in packets[-3:]],[0x41,0x41,26])
            self.assertEqual([packet['data'][-2:] for packet in packets[-3:-1]],
                             ['%02x'%state for state in expected])
            self.ships[owner][0].position = (-540.,0.,560.*(1-2*owner))
