"""Physical HE impacts, ongoing damage and native post-battle fire totals."""
import cStringIO
import sys
import unittest

from test_arena_duel import ArenaCodec, Duel, MUSASHI, scene
from arena_effects import CATALOG, PLAYER, MAIN
from test_arena_afterbattle import Battle, unpack
import arena_afterbattle


class EnemyFireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = ArenaCodec()

    def setUp(self):
        self.addCleanup(setattr,sys,'stdout',sys.stdout)
        sys.stdout = cStringIO.StringIO()

    def battle(self,control=False):
        d = Duel(self.w,*scene(MUSASHI))
        d.next_bot = 10000.
        if not control:
            d.enemy_fires.charges = 0
        # The projectile table also contains bombs, which have no shell
        # collision data. Use the fitted HE round with a one-hit fire node.
        self.item = d.guns['ammo'][d.guns['ammoTypes'].index('HE')][0]
        self.assertEqual(CATALOG['shells'][str(self.item)]['ammoType'],'HE')
        chance = CATALOG['projectiles'][str(self.item)]
        self.assertGreater(chance,0.)
        d.enemy_fires.nodes = [[1./chance+1.e-6,.003,60.]]*4
        return d

    def test_fire_ticks_do_not_add_shell_hits_or_bomb_ribbons(self):
        d = self.battle()
        self.assertTrue(d.enemy_fires.impact(self.item))
        for i in range(1,9):
            d.tick(i*.25)
        self.assertEqual(d.stats['fires'],1)
        self.assertEqual(d.stats['fireDamage'],int(d.enemy_full*.006))
        self.assertEqual(d.stats['mainHits'],0)
        self.assertEqual(d.stats['bombHits'],0)
        self.assertEqual(d.damage,d.stats['fireDamage'])
        self.assertEqual(d.breakdown['fire'],d.damage)
        self.assertEqual(d.hit_counts['fire'],2)
        self.assertFalse(d.shots)
        self.assertEqual(d.enemy_hp,d.enemy_full-d.damage)

    def test_misses_and_ap_cannot_ignite_and_he_uses_actual_projectile(self):
        d = self.battle()
        e = d.effects
        ap = d.guns['ammo'][d.guns['ammoTypes'].index('AP')][0]
        self.assertFalse(d.enemy_fires.impact(ap))
        self.assertFalse(d.enemy_fires.impact(0))
        self.assertEqual(d.enemy_fires.heat,0.)
        # A miss carries an HE item but never enters the impact list.
        from arena_ballistics import ShellPath
        from arena_effects import distance
        def shoot(born,point):
            start = d.player.position
            length = distance(start,point)
            flight = ShellPath(start,point,length,0.,None,.1,0.)
            e._add(PLAYER,MAIN,10,0.,point,born+.1,'mainHE',True,item=self.item,
                   origin=start,flight=flight,born=born,limit=length)
        shoot(0.,(500.,0.,500.))
        d.tick(.125)
        self.assertFalse(e.impacts)
        self.assertEqual(d.stats['fires'],0)
        shoot(.125,d.bot.position)
        d.tick(.25)
        self.assertEqual(e.impacts,[(PLAYER,self.item)])
        self.assertEqual((d.stats['fires'],d.stats['mainHits']),(1,1))
        d.tick(.5)
        self.assertEqual(d.stats['fires'],1)

    def test_ai_control_clears_all_nodes_and_prevents_reignition(self):
        d = self.battle(True)
        f = d.enemy_fires
        f.charges = 1
        for _ in range(4):
            f.impact(self.item)
        self.assertEqual(d.stats['fires'],4)
        self.assertFalse(f.impact(self.item))
        packets = d.tick(2.)
        self.assertIn(self.w.property('Vehicle','burningFlags',0),packets)
        self.assertEqual(f.charges,0)
        self.assertFalse(any(f.until))
        self.assertFalse(f.impact(self.item))
        self.assertEqual(d.stats['fires'],4)
        d.tick(f.immune_until)
        self.assertTrue(f.impact(self.item))
        self.assertIsNone(f.control_at)

    def test_expiry_and_damage_are_independent_of_poll_frequency(self):
        totals = []
        for steps in ([i*.25 for i in range(1,245)],[61.]):
            d = self.battle()
            d.enemy_fires.impact(self.item)
            for t in steps:
                d.tick(t)
            self.assertFalse(any(d.enemy_fires.until))
            self.assertEqual(d.hit_counts['fire'],60)
            totals.append(d.damage)
        self.assertEqual(totals[0],totals[1])
        self.assertEqual(totals[0],int(d.enemy_full*.18))

    def test_native_results_keep_fire_damage_separate_from_direct_weapons(self):
        b = Battle()
        d = b.duel
        d.score(True,1000,MAIN,2,'mainHE')
        d.stats['fires'] = 2
        d.score(True,500,MAIN,4,'fire')
        r = b.finish('win')
        self.assertEqual((r['fireDamage'],r['fires']),(500,2))
        players = arena_afterbattle.build(b,r)[5]
        mine,bot = (unpack('player',players[k]) for k in (1,-2))
        self.assertEqual(mine['RIBBON_BURN'],2)
        self.assertEqual(mine['RIBBON_MAIN_CALIBER_PENETRATION'],2)
        self.assertEqual(mine['damage_main_he']+mine['damage_fire'],r['damage'])
        self.assertEqual(bot['received_damage_fire'],500)
        self.assertEqual(mine['hits_fire'],4)

    def test_torpedo_flooding_uses_native_flag_and_damage_control(self):
        d = self.battle(True)
        f = d.enemy_fires
        f.flood_params = [1.,.667,90.]
        item = next(int(k) for k,c in CATALOG['floodProjectiles'].items() if c>=1.)
        self.assertTrue(f.impact(item))
        self.assertIn(self.w.property('Vehicle','burningFlags',128),f._visual())
        self.assertEqual(d.stats['floods'],1)
        packets = d.tick(2.)
        self.assertEqual(d.stats['floodDamage'],int(d.enemy_full*.00667*2))
        self.assertEqual(d.stats['mainHits'],0)
        self.assertFalse(f.flood_until)
        self.assertIn(self.w.property('Vehicle','burningFlags',0),packets)
        self.assertFalse(f.impact(item))

    def test_repeat_flood_refreshes_without_resetting_fraction_or_tick(self):
        d = self.battle()
        f = d.enemy_fires
        f.flood_params = [1.,.667,90.]
        item = next(int(k) for k,c in CATALOG['floodProjectiles'].items() if c>=1.)
        f.impact(item)
        d.tick(1.5)
        before = f.flood_fraction
        packets = f.impact(item)
        self.assertIn(self.w.method('Vehicle','reflood',[]),packets)
        self.assertEqual(f.flood_next,2.)
        self.assertEqual(f.flood_fraction,before)
        self.assertEqual(f.flood_until,91.5)
        d.tick(2.)
        self.assertEqual(d.hit_counts['flood'],2)
        self.assertEqual(d.stats['floods'],2)

    def test_native_flood_report_and_interaction_match_damage(self):
        b = Battle()
        d = b.duel
        d.stats['floods'] = 1
        d.score(True,550,MAIN,3,'flood')
        r = b.finish('win')
        mine = unpack('player',arena_afterbattle.build(b,r)[5][1])
        self.assertEqual(mine['RIBBON_FLOOD'],1)
        self.assertEqual(mine['damage_flood'],r['floodDamage'])
        self.assertEqual(mine['hits_main_he'],0)
        details = dict(zip(arena_afterbattle.FIELDS['interaction'],mine['interactions'][-2]))
        self.assertEqual(details['floods'],1)
        self.assertEqual(details['damage_flood'],550)
