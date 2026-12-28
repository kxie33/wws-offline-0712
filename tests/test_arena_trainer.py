"""Player-only controls through the same cell method as the offline HUD."""
import unittest
import math
from test_arena_duel import ArenaCodec, Duel, scene, cell, raw
from test_arena_fleet import fleet_scene
from test_arena_skills import fleet, SHIMAKAZE, MIDWAY, MUSASHI, PLAYER, BOT
from arena_air import FLY, PREPARING
from arena_consumables import SMOKE, CONTROL, REPAIR
from arena_modules import ENGINE, MAIN_GUN, TUBE
from arena_objectives import Objectives, DOMINATION
from arena_trainer import AUTO_BATTLE


def action(d,k):
    return d.handle(21,'\0'*4+chr(110+k))


class TrainerTests(unittest.TestCase):
    def test_auto_battle_handover_keeps_the_latest_manual_orders(self):
        d = fleet(MUSASHI)
        d.player.throttle,d.player.steer = .5,-.25
        d.held,d.slot_pending = True,(True,0.,3)
        self.assertTrue(action(d,AUTO_BATTLE))
        self.assertFalse(action(d,AUTO_BATTLE))
        self.assertFalse(d.held or d.slot_pending)
        d.handle(34,cell('f',.75))
        d.handle(35,cell('f',0.))
        self.assertEqual((d.player.throttle,d.player.steer),(.5,-.25))
        d.cursor[0] = d.bot.position
        self.assertFalse(d.handle(14,cell()))
        self.assertFalse(d.held)
        d.clock = 1.
        self.assertTrue(action(d,AUTO_BATTLE))
        self.assertEqual((d.player.throttle,d.player.steer),(.75,0.))
        self.assertTrue(d.handle(15,cell()))
        self.assertFalse(d.trainer.pilot)
        d.clock = 2.
        action(d,AUTO_BATTLE)
        action(d,0)
        self.assertFalse(d.trainer.pilot or d.fleet.ships[PLAYER].navigation)

    def test_auto_fleet_uses_player_reloads_and_only_visible_targets(self):
        d = fleet(MUSASHI)
        d.passive_target = True
        d.objectives = Objectives(DOMINATION)
        d.initial()
        d.start_batteries()
        d.cursor[0],d.slot_mask = (5.,0.,0.),0
        action(d,AUTO_BATTLE)
        start = d.player.position
        for n in xrange(1,9):
            d.tick(n*.25)
        self.assertNotEqual(start,d.player.position)
        self.assertFalse(d.shots['mainHE'] or d.shots['mainAP'])
        action(d,5)
        target = d.fleet.ships[BOT]
        target.visible = False
        d.map_at = 50.
        d.tick(2.25)
        self.assertIsNone(d.trainer.pilot.slots.target)
        target.visible = True
        d.player.modules.until[MAIN_GUN] = 50.
        loaded = 'main'+d.guns['ammoTypes'][d.ammo]
        d.tick(2.5)
        d.tick(3.)
        self.assertGreater(d.shots[loaded],0)
        self.assertLessEqual(d.gun_ready[0],d.clock)
        self.assertGreater(d.gun_ready[1],d.clock)
        self.assertEqual((d.cursor[0],d.slot_mask,d.goal),((5.,0.,0.),0,0))
        before = d.shots['mainHE']+d.shots['mainAP']
        action(d,0)
        d.tick(3.5)
        self.assertEqual(before,d.shots['mainHE']+d.shots['mainAP'])

    def test_auto_torpedoes_obey_sectors_damage_and_player_reload(self):
        d = fleet(SHIMAKAZE)
        action(d,AUTO_BATTLE)
        fire = d.trainer.pilot.torpedoes
        self.assertFalse(fire(d,d.bot,20.))
        d.player.yaw = math.pi/2
        d.tube_ready[1:] = [100.]*(len(d.tube_ready)-1)
        d.player.modules.until[TUBE] = 100.
        self.assertFalse(fire(d,d.bot,20.))
        d.player.modules.until.clear()
        d.cursor[2] = (1.,0.,0.)
        self.assertTrue(fire(d,d.bot,20.))
        self.assertEqual(d.cursor[2],(1.,0.,0.))
        self.assertGreater(d.tube_ready[0],d.clock)
        self.assertFalse(fire(d,d.bot,20.))

    def test_auto_retargets_after_obstruction_and_stops_when_sunk(self):
        d = fleet_scene()
        d.player.position = (0.,0.,0.)
        d.player.yaw = 0.
        d.bot.position = (0.,0.,90.)
        other = d.fleet.ships[2002]
        other.driver.position = (0.,0.,130.)
        d.initial()
        action(d,AUTO_BATTLE)
        d.effects.clear_main_mounts = lambda *args: []
        d.tick(.25)
        d.tick(.75)
        self.assertEqual(d.trainer.pilot.slots.target,BOT)
        self.assertFalse(d.shots['mainHE'])
        d.tick(1.)
        self.assertEqual(d.trainer.pilot.slots.target,other.identity)
        other.reserve = True
        d.tick(1.25)
        self.assertNotEqual(d.trainer.pilot.slots.target,other.identity)
        d.hp = 0
        d.trainer.pilot.tick = lambda *args: self.fail('sunk player still active')
        d.tick(1.5)

    def test_auto_damage_control_and_repair_use_fitted_consumables(self):
        d = fleet(MUSASHI)
        d.score(False,d.full//3)
        fire = d.fleet.ships[PLAYER].fire
        fire.flood_until = 90.
        action(d,AUTO_BATTLE)
        d.tick(.25)
        self.assertFalse(fire.has_damage_over_time())
        self.assertTrue(d.consumables.active(CONTROL))
        self.assertTrue(d.consumables.active(REPAIR))
        self.assertLess(d.hp,d.full)

    def test_auto_duel_and_unsupported_ships(self):
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.initial()
        d.passive_target = True
        self.assertTrue(action(d,AUTO_BATTLE))
        for n in xrange(1,9):
            d.tick(n*.25)
        self.assertGreater(d.shots['mainHE'],0)
        action(d,0)
        self.assertFalse(d.trainer.pilot)
        for d in fleet(MIDWAY),fleet(MUSASHI):
            d.trial = d.player_species!='AirCarrier'
            self.assertIn('|14|',raw(action(d,AUTO_BATTLE)[-1]))
            self.assertFalse(d.trainer.pilot or d.trainer.enabled)

    def test_ship_health_fire_and_only_player_invulnerable(self):
        d = fleet(MUSASHI)
        own = d.fleet.ships[PLAYER]
        self.assertTrue(d.initial())
        d.score(False,1000)
        self.assertEqual(d.hp,d.full-1000)
        self.assertTrue(action(d,1))
        self.assertEqual((own.hp,d.hp,d.consumables.recoverable),(d.full,d.full,0))
        own.modules.until[ENGINE] = 30.
        own.fire.until[0] = 30.
        own.fire.flood_until = 30.
        self.assertTrue(action(d,3))
        self.assertFalse(own.modules.until or own.fire.has_damage_over_time())
        self.assertTrue(action(d,2))
        for kind in ('ram','fire','flood','main'):
            self.assertFalse(d.score(False,d.full,source=kind))
        self.assertEqual(own.hp,d.full)
        before = d.enemy_hp
        d.score(True,500)
        self.assertEqual(d.enemy_hp,before-500)
        self.assertTrue(action(d,0))
        d.score(False,250)
        self.assertEqual(d.hp,d.full-250)

    def test_reload_applies_to_remaining_and_future_delays(self):
        d = fleet(SHIMAKAZE)
        d.clock = 5.
        d.start_batteries()
        state = d.fleet.ships[PLAYER]
        state.secondary_ready = [35.]
        original = d.tube_ready[0]
        self.assertTrue(action(d,4))
        self.assertAlmostEqual(d.tube_ready[0]-5.,(original-5.)*.1)
        self.assertAlmostEqual(state.secondary_ready[0],8.)
        self.assertAlmostEqual(d.player_reload(),.1)
        d.clock += 1.
        action(d,4)
        self.assertAlmostEqual(d.tube_ready[0],original-9.)
        self.assertAlmostEqual(state.secondary_ready[0],26.)
        action(d,5)
        for row in (state.secondary_ready,d.tube_ready,d.gun_ready):
            self.assertTrue(row and max(row)<=d.clock)

    def test_carrier_awards_no_duplicate_planes(self):
        d = fleet(MIDWAY)
        a = d.air
        g = a.groups[0]
        g['state'] = FLY
        g['count'] -= 1
        a.pool[g['kind']] = 0
        count = g['count']
        for i in range(2):
            self.assertTrue(action(d,6))
            self.assertEqual(g['count'],count)
            for kind,cap in d.trainer.capacity.items():
                self.assertEqual(cap,a.pool[kind]+sum(x['count'] for x in a.groups if x['kind']==kind))
            d.clock += 1.
        g['state'] = PREPARING
        g['ready_at'] = a.clock+100.
        action(d,7)
        self.assertAlmostEqual(g['ready_at'],a.clock+10.)
        action(d,0)
        self.assertAlmostEqual(g['ready_at'],a.clock+100.)

    def test_infinite_consumable_does_not_stack_active_effects(self):
        d = fleet(SHIMAKAZE)
        c = d.consumables
        charges = c.charges[SMOKE]
        self.assertTrue(action(d,8))
        self.assertTrue(c.use(SMOKE))
        self.assertFalse(c.use(SMOKE))
        self.assertEqual(c.ready[SMOKE],c.ends[SMOKE])
        d.clock = c.ends[SMOKE]+.1
        c.tick(0.)
        self.assertTrue(c.use(SMOKE))
        action(d,0)
        self.assertEqual(c.charges[SMOKE],charges)

    def test_reset_is_local_and_does_not_revive(self):
        d = fleet(MUSASHI)
        for k in (9,10):
            self.assertTrue(action(d,k))
        self.assertEqual(d.trainer.enabled,set([9,10]))
        self.assertAlmostEqual(d.effects.trainer_spread,.1)
        self.assertFalse(fleet(MUSASHI).trainer.enabled)
        action(d,0)
        self.assertEqual(d.effects.trainer_spread,1.)
        d.hp = 0
        self.assertFalse(action(d,1))
        self.assertEqual(d.hp,0)
