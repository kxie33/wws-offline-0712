"""Finite flight, fitted hull and native stop integration (no client/save)."""
import math
import unittest

from test_arena_duel import ArenaCodec, Duel, MUSASHI, scene
import arena_effects as effects
from arena_armor import HullArmor
from arena_effects import PLAYER, BOT, MAIN, SECONDARY, HIT_ENTITY, HIT_WATER, NO_HIT


class ShellContacts(unittest.TestCase):
    def setUp(self):
        d = self.d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.player.position,d.player.yaw = (0.,0.,-203.),0.
        d.bot.position,d.bot.yaw = (0.,0.,0.),0.
        self.e = d.effects
        self.e.main_dispersion[PLAYER] = 0.
        self.stops = []
        wire = d.w.method
        def record(entity,name,args):
            if name=='receiveShotPack':
                self.stops.extend(args[2])
            return wire(entity,name,args)
        d.w.method = record

    def shoot(self,point=(0.,0.,0.),armored=True,fallback=False,secondary=False,ammo=0):
        d = self.d
        self.e.armored = armored
        if armored:
            d.bot.armor = HullArmor(d.bot.collider.armor)
        solve = effects.solve_shell
        if fallback:
            effects.solve_shell = lambda *args:None
        try:
            guns = dict(d.guns,radiusFactor=0.)
            self.e.shells(0.,d.player,point,guns,ammo,[0],300,0 if secondary else None)
        finally:
            effects.solve_shell = solve
        # Keep the middle barrel on the centre line.
        event = self.e.pending[1]
        self.e.pending = [event]
        return event

    def resolve(self,when):
        return self.e.resolve(when,self.d.player,self.d.bot)[1]

    def assert_water(self,event):
        self.assertFalse(self.resolve(event['at']+.1))
        self.assertFalse(self.e.impacts)
        self.assertFalse(self.e.armor_contacts)
        self.assertEqual([(s['shotID'],s['hitType']) for s in self.stops],[(event['shot'],HIT_WATER<<2)])
        self.assertFalse(self.e.pending)

    def test_only_a_caliber_radius_can_graze_a_plate(self):
        class Edge(object):
            radius = 5.
            def flight_contact(self,flight,lo,hi,pose,interior):
                centre,yaw = pose(.5)
                if centre[0] <= -.002:
                    return 3.,[dict(point=flight.at(3.))]
        event = self.shoot(armored=False)
        self.d.bot.armor = Edge()
        event.update(born=0.,flight=effects.ShellPath((0.,1.,-3.),(0.,1.,3.),6.,0.,None,1.,0.))
        event['boosted'] = dict(bulletDiametr=.09)
        self.assertIsNone(self.e._shell_contact(event,1.,self.d.bot,(0.,6.)))
        event['boosted'] = dict(bulletDiametr=.15)
        hit = self.e._shell_contact(event,1.,self.d.bot,(0.,6.))
        self.assertAlmostEqual(hit[0][0],.0025)

    def test_duel_beside_beam_is_water_not_hp_or_fire(self):
        self.assert_water(self.shoot((5.,0.,0.),armored=False))

    def test_duel_above_bridge_is_not_a_hit(self):
        event = self.shoot((0.,4.,0.))
        self.assertAlmostEqual(event['flight'].at(200.)[1],4.,delta=.002)
        self.assertGreater(event['point'][2],10.)
        self.assert_water(event)
        self.assertEqual(self.stops[0]['pos'][1],0.)

    def test_decal_uses_surface_normal_without_changing_caliber(self):
        from arena_effects import shot_decal
        plate = dict(local=(1.,.5,0.),axis=(-.6,0.,.8))
        old = shot_decal(plate, {})
        for nx in (1.,-1.):
            plate['decalNormal'] = (nx,0.,0.)
            packed = shot_decal(plate,{})
            self.assertEqual(packed>>56,old>>56)
            self.assertLess(abs(((packed>>32)&4095)-3071),2)
            self.assertEqual(plate['axis'],(-.6,0.,.8))

    def test_native_decal_on_moving_hull(self):
        self.d.bot.yaw = math.pi/2.
        seen = []
        original = self.d.w.method
        def capture(entity,name,args):
            if name=='onShotDecal':
                seen.append((entity,args[0]))
            return original(entity,name,args)
        self.d.w.method = capture
        event = self.shoot((0.,.425,-6.),ammo=1)
        self.resolve(event['at']+.1)
        self.assertEqual(len(seen),1)
        self.assertEqual(seen[0][0],'Vehicle')
        value = seen[0][1]
        entry = self.e.armor_contacts[0]['entry']
        for actual,(low,high,bits) in zip(entry,[(-5.,5.,10),(-1.,4.,8),(-20.,20.,14)]):
            mask = (1<<bits)-1
            self.assertLess(abs(actual-(low+(value&mask)*(high-low)/mask)),.011)
            value >>= bits
        self.assertGreater(value>>24,0)

    def test_arp_torpedo_effect_once(self):
        from arena_effects import ARP_TORPEDO_FX
        for attacking,defending in [(False,False),(True,False),(False,True),(True,True)]:
            d = Duel(ArenaCodec(),*scene(MUSASHI))
            d.bot.position,d.bot.yaw = (0.,0.,0.),0.
            d.bot.armor = HullArmor(d.bot.collider.armor)
            d.bot.flood_chance = .15
            d.player.collider.ship_id = 3552491216 if attacking else 0
            d.bot.collider.ship_id = 3560912592 if defending else 0
            frames = []
            original = d.w.method
            def record(entity,name,args):
                if name=='receiveShotPack':
                    frames.extend(args[3])
                return original(entity,name,args)
            d.w.method = record
            d.effects.trails(0.,PLAYER,(-10.,0.,0.),math.pi/2,1,10.,0.,1,10000,0.,'ship',30.)
            _, hits = d.effects.resolve(3.,d.player,d.bot)
            self.assertTrue(hits)
            self.assertEqual([p['paramsID'] for p in frames],[ARP_TORPEDO_FX] if attacking or defending else [])

    def test_tier_spread(self):
        factor = effects.gun_spread_factor
        self.assertAlmostEqual(factor(self.d.bot,dict(shipTier=7)),.85*1.08*.92)
        self.assertAlmostEqual(factor(self.d.bot,dict(shipTier=6)),.85)
        self.assertEqual(factor(self.d.player,dict(shipTier=10)),1.)

    def test_elevated_aim_is_followed_to_the_first_surface(self):
        self.d.bot.yaw = math.pi/2.
        event = self.shoot((0.,.425,-6.),ammo=1)
        self.assertGreater(event['point'][2],0.)
        self.assertFalse(self.resolve(event['flight'].seconds(194.)))
        self.assertFalse(self.stops)
        self.assertTrue(self.resolve(event['at']+.1))
        self.assertEqual(len(self.e.armor_contacts),1)
        self.assertEqual(self.stops[0]['hitType'],HIT_ENTITY<<2)
        self.assertGreater(self.stops[0]['pos'][2],-1.)
        self.assertLess(self.stops[0]['pos'][2],0.)

    def test_elevated_range_limit_has_no_airborne_splash_or_damage(self):
        self.d.guns = dict(self.d.guns,distance=205.)
        event = self.shoot((0.,4.,0.))
        self.assertAlmostEqual(event['limit'],205.)
        self.assertGreater(event['point'][1],1.)
        self.assertFalse(self.resolve(event['at']+.1))
        self.assertEqual(self.stops[0]['hitType'],NO_HIT<<2)
        self.assertFalse(self.e.impacts)
        self.assertFalse(self.e.armor_contacts)

    def test_secondary_uses_same_narrow_hull(self):
        self.assert_water(self.shoot((2.,0.,0.),armored=False,secondary=True))

    def test_fallback_cannot_continue_beyond_water(self):
        self.assert_water(self.shoot((0.,0.,-12.),fallback=True))

    def test_submerged_cursor_clips_at_first_water(self):
        self.d.bot.yaw = math.pi/2.
        event = self.shoot((0.,-.20,0.))
        self.assert_water(event)
        self.assertAlmostEqual(self.stops[0]['pos'][1],0.,places=6)
        self.assertLess(self.stops[0]['pos'][2],-1.)

    def test_ship_moving_into_spent_path_cannot_be_hit_retroactively(self):
        self.d.bot.position,self.d.bot.yaw = (7.42,0.,-4.),math.pi/2.
        event = self.shoot()
        self.assertFalse(self.resolve(event['at']-.03))
        self.assertFalse(self.stops)
        self.d.bot.position = (7.30,0.,-4.)
        self.assert_water(event)

    def test_curve_finds_forward_deck_when_tangent_at_centre_misses(self):
        self.d.player.position = (0.,0.,-703.)
        self.d.bot.position = (.36,0.,0.)
        event = self.shoot((0.,0.,7.))
        self.assertTrue(self.resolve(event['at']))
        self.assertEqual(len(self.e.impacts),1)
        self.assertEqual(self.stops[0]['hitType'],HIT_ENTITY<<2)
        self.assertAlmostEqual(self.stops[0]['pos'][2],5.8845,places=2)

    def test_missing_mesh_does_not_grant_an_arcade_hit(self):
        self.d.bot.collider.armor = None
        self.assert_water(self.shoot(armored=False))

    def test_independent_of_tick_size_with_real_contacts(self):
        for substeps in (1,33,120):
            self.setUp()
            event = self.shoot()
            contacts,hits = [],[]
            for i in xrange(1,substeps+1):
                hits.extend(self.resolve(event['at']*i/substeps).items())
                contacts.extend(self.e.impacts)
            self.assertEqual(len(self.stops),1)
            self.assertEqual(self.stops[0]['hitType'],HIT_ENTITY<<2)
            self.assertEqual(contacts,[(PLAYER,event['item'])])
            self.assertEqual(hits,[((PLAYER,MAIN,'mainHE'),(2409,1))])
            if substeps==1:
                expected = self.stops[0]['pos']
            else:
                for a,b in zip(self.stops[0]['pos'],expected):
                    self.assertAlmostEqual(a,b,places=3)

    def test_side_on_gap_above_deck_does_not_block_far_ship(self):
        from arena_duel import Driver
        event = self.shoot(ammo=1)
        near = Driver((20.,500.,10.),(0.,0.,-20.),math.pi/2.,2002)
        near.armor = self.d.bot.armor
        actors = [near,self.d.bot,self.d.player]
        for actor in actors:
            actor.team = int(actor.identity!=PLAYER)
            actor.hp = 10000
        self.e.resolve_many(event['approach']-.005,actors)
        self.assertFalse(self.e.impacts)
        self.assertFalse(self.stops)
        self.e.resolve_many(event['at'],actors)
        self.assertEqual(self.e.impacts,[(PLAYER,event['item'],BOT)])
        self.assertEqual(len(self.stops),1)

    def test_closer_mesh_intercepts_even_before_last_eighteen_units(self):
        from arena_duel import Driver
        event = self.shoot(ammo=1)
        near = Driver((20.,500.,10.),(0.,0.,-20.),0.,2002)
        near.armor = self.d.bot.armor
        for actor in (self.d.player,self.d.bot,near):
            actor.team = int(actor.identity!=PLAYER)
            actor.hp = 10000
        actors = [self.d.player,self.d.bot,near]
        self.e.resolve_many(event['approach']-.005,actors)
        self.assertEqual(self.e.impacts,[(PLAYER,event['item'],2002)])
        self.assertFalse(self.e.resolve_many(event['at'],actors)[1])
        self.assertEqual(len(self.stops),1)
