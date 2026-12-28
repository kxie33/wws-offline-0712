"""Offline Alt+B regression cases, using disposable ships and native combat data."""
import math
import unittest

from test_arena_duel import scene, ArenaCodec, MUSASHI, SHIMAKAZE, PLAYER, BOT, cell
from test_arena_fleet import fleet_scene
from test_arena_skills import HINDENBURG, fleet
from test_arena_trainer import action
from arena_consumables import BOOST, RADAR, SONAR
from arena_effects import MAIN, SECONDARY, BOMB, TORPEDO, MAIN_BATTERY, distance
from arena_evasion import choose_order, route_score, threats
from arena_fire_control import FireControl, parameters, predicted_pose, torpedo_goal
from arena_fleet import FleetDuel
from arena_trainer import AUTO_BATTLE


def broadside(own=MUSASHI,enemy=None):
    ship,bot,air = scene(own)
    if enemy:
        bot = scene(enemy)[0]
    d = FleetDuel(ArenaCodec(),ship,bot,air,[],armored=True)
    d.player.position,d.player.yaw = (0.,0.,0.),0.
    d.bot.position,d.bot.yaw = (0.,0.,10000./30.),math.pi/2.
    return d


class FireControlTests(unittest.TestCase):
    def test_moving_cruiser_armor_and_real_zero_spread_salvo(self):
        for speed in (0.,15.,30.):
            d = broadside()
            target = d.fleet.ships[BOT]
            d.bot.speed = speed
            d.ammo = d.guns['ammoTypes'].index('AP')
            d.effects.main_dispersion[PLAYER] = 0.
            control = FireControl(d)
            aim = control.aim(d,target,d.guns['distance'])
            self.assertEqual(control.choice,d.ammo)
            if speed:
                self.assertGreater(aim[0],0.)
            self.assertFalse(d.effects.pending or d.effects.section_hp or d.shots)
            d.effects.resolve_many(0.,d.fleet.living())
            d.fire_at(aim,1,True)
            kinds = []
            for i in xrange(1,160):
                d.bot.position = d.bot.projected(.125)
                d.effects.resolve_many(i*.125,d.fleet.living())
                kinds.extend(e['kind'] for e in d.effects.armor_contacts)
                if not d.effects.pending:
                    break
            self.assertIn('citadel',kinds)

    def test_turn_prediction_uses_observed_motion_and_preserves_driver(self):
        d = fleet(SHIMAKAZE)
        t = d.bot
        t.rudder,t.steer,t.speed = .7,-1.,24.
        original = vars(t).copy()
        point,yaw = predicted_pose(d.fleet.ships[BOT],8.)
        self.assertEqual(original,vars(t))
        self.assertGreater(distance(point,t.projected(8.)),.1)
        t.steer,t.throttle = t.rudder,t.speed/t.maximum
        for _ in xrange(32):
            t.advance(.25)
        self.assertAlmostEqual(yaw,t.yaw)
        self.assertAlmostEqual(distance(point,t.position),0.)

    def test_torpedo_lead_respects_turn_arming_and_range(self):
        d = fleet(SHIMAKAZE)
        d.player.position,d.bot.position = (0.,0.,0.),(0.,0.,120.)
        d.bot.speed,d.bot.yaw = 18.,math.pi/2.
        before = torpedo_goal(d.player,d.bot,62.,500.,1.)
        d.bot.rudder = .8
        after = torpedo_goal(d.player,d.bot,62.,500.,1.)
        self.assertGreater(distance(before,after),.5)
        self.assertIsNone(torpedo_goal(d.player,d.bot,62.,40.,1.))
        self.assertIsNone(torpedo_goal(d.player,d.bot,62.,500.,60.))

    def test_use_loaded_round_first_then_switch_with_normal_reload(self):
        d = broadside()
        action(d,AUTO_BATTLE)
        pilot = d.trainer.pilot
        t = d.fleet.ships[BOT]
        pilot.artillery(d,t,.25)
        self.assertEqual(d.ammo,0)
        d.clock = 1.
        pilot.artillery(d,t,.25)
        self.assertGreater(d.shots['mainHE'],0)
        self.assertEqual(d.guns['ammoTypes'][d.ammo],'AP')
        self.assertEqual(d.gun_ready,[d.clock+d.reload*d.main_reload()]*len(d.gun_ready))
        control = pilot.fire_control
        control.choice = 0
        self.assertFalse(control.switch(d))
        self.assertEqual(d.ammo,1)
        action(d,0)
        self.assertTrue(d.handle(32,cell('I',0)))

    def test_dont_restart_nearly_ready_guns_or_interrupt_a_burst(self):
        d = broadside()
        control = FireControl(d)
        control.choice = 1
        d.gun_ready = [1.]*len(d.gun_ready)
        self.assertFalse(control.switch(d))
        d.start_batteries()
        d.xi.pending = [object()]
        self.assertFalse(control.switch(d))
        self.assertEqual(d.ammo,0)

    def test_manual_switch_gets_a_full_cycle(self):
        d = broadside(MUSASHI,SHIMAKAZE)
        control = FireControl(d)
        d.handle(32,cell('I',1))
        control.aim(d,d.fleet.ships[BOT],d.guns['distance'])
        self.assertEqual(control.choice,0)
        self.assertFalse(control.switch(d))
        self.assertGreater(control.next_switch,max(d.gun_ready))
        self.assertEqual(d.ammo,1)

    def test_destroyer_penetration_and_target_damage_caps(self):
        for sid,enemy in ((SHIMAKAZE,MUSASHI),(MUSASHI,SHIMAKAZE)):
            d = broadside(sid,enemy)
            d.ammo = 1
            self.assertEqual(FireControl(d).scan(d,d.fleet.ships[BOT]),0)

    @unittest.skipUnless(MAIN_BATTERY,'requires fitted SAP overlay')
    def test_venezia_uses_actual_sap_shell_in_legacy_slot(self):
        d = broadside(4179539696,SHIMAKAZE)
        index = d.guns['sapIndex']
        d.ammo = 1-index
        self.assertEqual(parameters(d,index)[2]['ammoType'],'CS')
        self.assertEqual(FireControl(d).scan(d,d.fleet.ships[BOT]),index)


class EvasionTests(unittest.TestCase):
    def test_only_hostile_incoming_fire_and_published_live_torpedoes(self):
        d = fleet_scene()
        p = d.player.position
        d.effects.pending = [dict(owner=key,kind=kind,point=p,at=at)
                             for key,kind,at in ((PLAYER,MAIN,1.),(1002,MAIN,2.),(BOT,MAIN,3.),
                                                 (BOT,SECONDARY,4.),(BOT,BOMB,5.),(BOT,MAIN,10.))]
        torp = dict(owner=BOT,kind=TORPEDO,item=1,born=0.,armed=1.,at=50.,
                    vector=(6.,0.,0.),point=(p[0]-42.,0.,p[2]),published=True)
        d.effects.pending.extend([torp,dict(torp,published=False),dict(torp,owner=1002),
                                  dict(torp,armed=15.),dict(torp,at=.1)])
        impacts,tracks = threats(d)
        self.assertEqual([t[0] for t in impacts],[3.,4.,5.])
        self.assertEqual(len(tracks),1)

    def test_evasion_improves_clearance_and_does_not_move_real_ship(self):
        d = fleet(SHIMAKAZE)
        p = d.player
        p.position,p.yaw,p.speed,p.throttle = (0.,0.,0.),0.,35.,1.
        initial = vars(p).copy()
        point = p.projected(8.)
        for impacts,tracks in (([(8.,point,0.)],[]),([],[(0.,12.,-48.,point[2],6.,0.)])):
            normal = route_score(p,(0.,1.),impacts,tracks,[])
            order = choose_order(d,impacts,tracks,[])
            self.assertIsNotNone(order)
            self.assertGreater(route_score(p,order,impacts,tracks,[]),normal)
            self.assertEqual(vars(p),initial)

    def test_avoid_grounding_or_ramming_and_prioritize_unsticking(self):
        d = fleet_scene()
        p = d.player
        ally = d.fleet.ships[1002]
        ally.driver.position = p.position
        impacts = [(5.,p.position,0.)]
        self.assertIsNone(route_score(p,(0.,1.),impacts,[],[ally]))
        class Shore(object):
            def clear_water(self,a,b,clearance):
                return False
        p.terrain = Shore()
        self.assertIsNone(route_score(p,(0.,1.),impacts,[],[]))
        action(d,AUTO_BATTLE)
        pilot = d.trainer.pilot
        pilot.own.navigation.turn_until = 8.
        p.throttle = -.5
        pilot.evasion.order = 1.,1.
        pilot.evasion.apply(d,pilot.own,[])
        self.assertEqual(p.throttle,-.5)

    def test_dodge_ends_without_leaking_helm_to_the_player(self):
        d = fleet(SHIMAKAZE)
        p = d.player
        p.position,p.yaw,p.speed,p.throttle = (0.,0.,0.),0.,35.,1.
        action(d,AUTO_BATTLE)
        pilot = d.trainer.pilot
        d.effects.pending = [dict(owner=BOT,kind=MAIN,point=p.projected(8.),at=8.)]
        pilot.evasion.apply(d,pilot.own,[])
        self.assertIsNotNone(pilot.evasion.order)
        pilot.evasion.resume(p)
        self.assertEqual((p.steer,p.throttle),(0.,1.))
        d.effects.pending = []
        d.clock = .5
        pilot.evasion.apply(d,pilot.own,[])
        self.assertIsNone(pilot.evasion.order)
        action(d,0)
        self.assertEqual((p.steer,p.throttle),(0.,1.))

    def test_consumables_use_contact_memory_and_actual_charges(self):
        d = fleet(3552491216)
        action(d,AUTO_BATTLE)
        pilot = d.trainer.pilot
        pilot.maintain(d,None)
        self.assertFalse(d.consumables.active(RADAR))
        pilot.maintain(d,d.fleet.ships[BOT])
        d.bot.position = (1000.,0.,0.)
        pilot.maintain(d,None)
        self.assertTrue(d.consumables.active(RADAR))
        d = fleet(HINDENBURG)
        action(d,AUTO_BATTLE)
        pilot = d.trainer.pilot
        pilot.evasion.torpedoes = True
        pilot.maintain(d,None)
        self.assertTrue(d.consumables.active(SONAR))
        d = fleet(SHIMAKAZE)
        action(d,AUTO_BATTLE)
        d.player.throttle = 1.
        d.bot.position = (0.,0.,-200.)
        d.trainer.pilot.maintain(d,d.fleet.ships[BOT])
        self.assertTrue(d.consumables.active(BOOST))
