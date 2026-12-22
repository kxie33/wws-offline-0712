"""Smoke timing, coverage, and native frame boundaries."""
import struct
import unittest

from test_arena_duel import raw
from arena_codec import ArenaCodec, select
from arena_smoke import FIRST_SMOKE_ENTITY, SmokeField


SPEC = dict(workTime=6., startDelayTime=2., lifeTime=10., radius=15., height=15.,
            spawnPointEffect='sfx/spawnSmokeScreenPoint.xml',
            livePointEffect='sfx/activatedSmokeScreenPoint.xml')


class SmokeFieldTest(unittest.TestCase):
    def test_npc_exposure_smoke_and_cooldown(self):
        from arena_consumables import NpcSmoke
        class Fake(object):
            def is_spotted(self,team,ship):
                return team==1-ship.team and self.detected
            def method(self,*args):
                return args
        for team in (0,1):
            d=Fake()
            d.sight=d.w=d
            d.smoke=SmokeField()
            d.identity,d.team,d.hp,d.full=1005+1000*team,team,80,100
            d.position=(0.,0.,0.)
            ai=NpcSmoke(dict(SPEC,numConsumables=2,reloadTime=30.))
            def step(now,detected=True):
                d.clock,d.detected=now,detected
                return ai.tick(d,d)
            self.assertFalse(step(0))
            self.assertFalse(step(2,False))
            self.assertFalse(step(3))
            self.assertTrue(step(5))
            self.assertIn(d.identity,d.smoke.generators)
            self.assertFalse(step(40))
            d.smoke.tick(41,{d.identity:d.position})
            self.assertFalse(step(41))
            self.assertTrue(step(43))
            self.assertEqual(ai.charges,0)
            self.assertFalse(step(120))

    def test_moving_ship_emits_stationary_puffs_and_short_cycle_final_puff(self):
        field = SmokeField()
        self.assertTrue(field.start(1001, 10., (0.,0.,0.), SPEC))
        self.assertFalse(field.start(1001, 10., (1.,0.,0.), SPEC))
        field.tick(11., {1001: (10.,0.,0.)})
        self.assertFalse(field.contains((0.,0.,0.)))
        field.tick(16., {1001: (60.,0.,0.)})
        self.assertEqual([puff.position[0] for puff in field.puffs], [0.,50.,60.])
        self.assertEqual([puff.starts for puff in field.puffs], [12.,17.,18.])
        self.assertNotIn(1001, field.generators)
        self.assertTrue(field.contains((0.,0.,0.)))
        self.assertFalse(field.contains((60.,0.,0.)))
        field.tick(18., {1001: (80.,0.,0.)})
        self.assertTrue(field.contains((60.,0.,0.)))
        self.assertEqual(field.remaining((55.,0.,0.)), 10.)
        field.tick(22., {1001: (80.,0.,0.)})
        self.assertFalse(field.contains((0.,0.,0.)))
        self.assertTrue(field.contains((60.,0.,0.)))

    def test_smoke_blocks_intervening_surface_line_and_respects_puff_height(self):
        field = SmokeField()
        field.start(1001, 0., (0.,0.,0.), dict(SPEC,workTime=1.))
        field.tick(3., {1001: (0.,0.,0.)})
        self.assertTrue(field.blocks((-40, 0, 0), (40, 0, 0)))
        self.assertFalse(field.blocks((-40, 0, 16), (40, 0, 16)))
        self.assertFalse(field.blocks((-40, 40, 0), (40, 40, 0)))
        self.assertFalse(field.blocks((-40, 60, 0), (40, 0, 0)))
        self.assertTrue(field.blocks((0, 40, 0), (0, 0, 0)))
        self.assertTrue(field.contains((0,0,15)))
        self.assertFalse(field.contains((0,16,0)))

    def test_spawn_activate_and_remove_one_smoke_entity_when_owner_dies(self):
        wire = ArenaCodec()
        field = SmokeField(wire)
        field.start(1001, 0., (10.,0.,7.), SPEC)
        enter, create = field.tick(0., {1001: (10.,0.,7.)})
        identity = FIRST_SMOKE_ENTITY
        self.assertEqual((enter['id'], enter['fixed'], raw(enter)), (16, True, struct.pack('<IB',identity,255)))
        self.assertEqual(create['id'], 12)
        self.assertIn(struct.pack('<2f',10.,7.), raw(create))
        self.assertIn(SPEC['spawnPointEffect'], raw(create))
        self.assertIn(SPEC['livePointEffect'], raw(create))
        self.assertEqual(field.tick(1., {}), [])
        self.assertNotIn(1001, field.generators)
        self.assertEqual(field.tick(2., {}), [select(identity), wire.property('SmokeScreen','activePointIndex',1), select()])
        self.assertTrue(field.contains((10.,0.,7.)))
        leave, = field.tick(12., {})
        self.assertEqual((leave['id'], leave['fixed'], raw(leave)), (18, False, struct.pack('<I',identity)))
        self.assertEqual(field.tick(13., {}), [])
        self.assertFalse(field.puffs)

    def test_skipped_tick_does_not_send_expired_effects(self):
        field = SmokeField(ArenaCodec())
        field.start(1001, 0., (0.,0.,0.), SPEC)
        self.assertEqual(field.tick(100., {1001: (0.,0.,0.)}), [])
        self.assertFalse(field.puffs)
        self.assertFalse(field.generators)
