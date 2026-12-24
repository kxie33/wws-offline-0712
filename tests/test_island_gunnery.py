"""AI main battery arcs and operation-specific shell surfaces (Python 2.7)."""
import copy
import unittest

from test_arena_fleet import fleet_scene, BOT, PLAYER
from test_arena_duel import scene, MUSASHI
from arena_effects import CATALOG, Effects, distance
from arena_ballistics import solve_shell
from arena_terrain import Terrain
import operations
import newport


def ridge(height):
    # Two units between vertices, a small island halfway to the target.
    grid = [int(height*10) if abs(x-64)<=6 and abs(z-60)<=3 else -20
            for z in xrange(121) for x in xrange(129)]
    return Terrain((-128.,-20.,128.,220.),(129,121),2.,grid)


class IslandGunnery(unittest.TestCase):
    def setUp(self):
        d = self.duel = fleet_scene()
        d.passive_target = False
        d.clock = 30.
        bot = self.bot = d.fleet.ships[BOT]
        bot.driver.position,bot.driver.yaw = (0.,0.,0.),0.
        bot.next_shot,bot.prefer_player = 0.,True
        d.player.position = (0.,0.,200.)
        d.fleet.ships[1002].driver.position = (96.,0.,190.)
        d.effects.terrain = ridge(20.)
        self.contacts = [PLAYER]
        d.sight.is_spotted = lambda team,s: s.identity in self.contacts
        d.sight.in_view = lambda *args: True
        self.orders = []
        d._navigate = lambda state,target,known: self.orders.append(target.identity)
        bot.torpedoes.aim = lambda *args: (0,[])
        bot.main_slots.update = lambda *args: ([],[0])

    def test_shared_spot_holds_fire_without_spending_reload_then_retries(self):
        d,bot = self.duel,self.bot
        roll = bot.ammo_roll
        for tick in (30.,30.1,31.9):
            d.clock = tick
            d._npc(bot,.1)
            self.assertEqual(bot.blocked_until[PLAYER],32.)
            self.assertEqual((bot.ammo_roll,bot.salvos,bot.next_shot),(roll,0,0.))
            self.assertEqual(d.effects.pending,[])
        d.effects.terrain = ridge(1.5)
        self.assertTrue(d.effects.terrain.blocks((0.,1.3,0.),d.player.position))
        d.clock = 32.1
        d._npc(bot,.1)
        self.assertEqual(bot.salvos,1)
        self.assertTrue(d.effects.pending)

    def test_substitute_does_not_redirect_navigation_or_persist_after_fire(self):
        d,bot = self.duel,self.bot
        self.contacts.append(1002)
        d._npc(bot,.1)
        d.clock += .1
        bot.main_slots.update = lambda *args: ([],[])
        d._npc(bot,.1)
        self.assertEqual(bot.alternate_gun_target,1002)
        d.clock += 4.
        bot.main_slots.update = lambda *args: ([],[0])
        d._npc(bot,.1)
        self.assertEqual(bot.salvos,1)
        self.assertEqual(self.orders,[PLAYER]*3)
        self.assertIsNone(bot.alternate_gun_target)
        self.assertTrue(all(e['flight'].point[0]>40. for e in d.effects.pending))

    def test_only_unobstructed_mount_fires_and_preview_has_no_side_effects(self):
        d,bot = self.duel,self.bot
        guns = dict(bot.ship['guns'],mainSlots=[(0.,0.),(48.,0.)])
        rng = d.effects.dispersion_rng.getstate()
        for ammo in xrange(len(guns['ammo'])):
            mounts = d.effects.clear_main_mounts(bot.driver,d.player.position,guns,ammo,[0,1])
            self.assertEqual(mounts,[1])
        self.assertEqual(d.effects.dispersion_rng.getstate(),rng)
        self.assertEqual((d.effects.pending,d.effects.volley),([],0))
        d.effects.terrain = None
        self.assertEqual(d.effects.clear_main_mounts(bot.driver,d.player.position,guns,0,[0,1]),[0,1])


class OperationHeights(unittest.TestCase):
    def test_operation_loaders_and_musashi_clearance(self):
        maps = [newport.terrain()] + [operations.operation_terrain(k) for k in
                ('s01_NavalBase','s03_Labyrinth','s06_Atoll','s07_Advance','s09_LePVE','s10_USS_CL')]
        if not any(hasattr(t,'shell_heights') for t in maps):
            self.skipTest('Optional operation shell heights not installed')
        for t in maps:
            self.assertTrue(t.shell_heights.tiles,t.map_name)
        # A real shot over the shoulder of a hill in s07_Advance.
        a,b = (201.32776,1.3,-225.70416),(307.93570,0.,-570.03612)
        length = distance(a,b)
        guns = scene(MUSASHI)[0]['guns']
        shell = CATALOG['shells'][str(guns['ammo'][guns['ammoTypes'].index('AP')][0])]
        trajectory = solve_shell(shell,length,a[1],b[1])
        e = Effects(None)
        e.terrain = copy.copy(next(t for t in maps if t.map_name=='s07_Advance'))
        self.assertIsNone(e._shell_landfall(a,b,length,trajectory.pitch,trajectory))
        del e.terrain.shell_heights
        self.assertIsNotNone(e._shell_landfall(a,b,length,trajectory.pitch,trajectory))
