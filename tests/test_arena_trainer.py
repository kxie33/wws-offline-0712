"""Player-only controls through the same cell method as the offline HUD."""
import unittest
from test_arena_skills import fleet, SHIMAKAZE, MIDWAY, MUSASHI, PLAYER, BOT
from arena_air import FLY, PREPARING
from arena_consumables import SMOKE
from arena_modules import ENGINE


def action(d,k):
    return d.handle(21,'\0'*4+chr(110+k))


class TrainerTests(unittest.TestCase):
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
