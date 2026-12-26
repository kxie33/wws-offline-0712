"""Geometry checks for native armor sections; no client or installed meshes."""
import os
import struct
import sys
import unittest
sys.path.insert(0,os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'server'))
from arena_armor import ArmorMesh,shell_result


def mesh_bytes():
    bounds = (-1.,-1.,-1.,1.,1.,1.)
    data = struct.pack('<I6fI',0x80000001,* (bounds+(2,)))
    # A square on each side of a hollow hull. Each square has a shared edge.
    for x,material in ((-1.,65597),(1.,65598)):
        vertices = [(x,-1.,-1.),(x,1.,-1.),(x,1.,1.),
                    (x,-1.,-1.),(x,1.,1.),(x,-1.,1.)]
        data += struct.pack('<I6fI',material,* ((x,-1.,-1.,x,1.,1.)+(6,)))
        data += ''.join(struct.pack('<3fI',*(vertex+(0,))) for vertex in vertices)
    return data


class ArmorGeometry(unittest.TestCase):
    def test_ordered_crossings_and_shared_triangle_edges(self):
        mesh = ArmorMesh(mesh_bytes())
        hits = mesh.trace((3.,0.,0.),(-1.,0.,0.))
        self.assertEqual([(at,material) for at,material,normal in hits],[(2.,65598),(4.,65597)])
        self.assertEqual(mesh.triangles,4)
        self.assertEqual(len(mesh.trace((-3.,0.,0.),(1.,0.,0.))),2)

    def test_segment_range_and_geometry_miss(self):
        mesh = ArmorMesh(mesh_bytes())
        self.assertFalse(mesh.trace((3.,0.,0.),(-1.,0.,0.),1.9))
        self.assertEqual(len(mesh.trace((3.,0.,0.),(-1.,0.,0.),3.)),1)
        self.assertFalse(mesh.trace((3.,2.,0.),(-1.,0.,0.)))

    def test_subdivided_mesh_keeps_original_edge_ties_and_hit_normals(self):
        base = mesh_bytes()
        section = base[32:32+32+96]
        _,x0,y0,z0,x1,y1,z1,count = struct.unpack('<I6fI',section[:32])
        material = 65597
        source = section[32:]
        # Repeat one square and add a second, differently sloped square that
        # meets the ray at exactly the same point and shares the material ID.
        sloped = [(-2.,-1.,-1.),(0.,1.,-1.),(0.,1.,1.),
                  (-2.,-1.,-1.),(0.,1.,1.),(-2.,-1.,1.)]
        data = struct.pack('<I6fI',0x80000001,-2.,-1.,-1.,0.,1.,1.,1)
        data += struct.pack('<I6fI',material,-2.,y0,z0,0.,y1,z1,count*9)
        data += source
        data += ''.join(struct.pack('<3fI',*(vertex+(0,))) for vertex in sloped)*8
        mesh = ArmorMesh(data)
        self.assertEqual(mesh.trace((0.,0.,0.),(-1.,0.,0.)),[(1.,material,(1.,0.,0.))])
        self.assertEqual(mesh.trace((0.,.5,0.),(-1.,0.,0.))[0][0],.5)
        self.assertFalse(mesh.trace((0.,0.,0.),(-1.,0.,0.),.5))

    def test_incomplete_or_unrecognized_resource_cannot_load(self):
        original = mesh_bytes()
        for bad in (original[:-1],original+'\0',struct.pack('<I',2)+original[4:]):
            with self.assertRaises(ValueError):
                ArmorMesh(bad)


class TerminalArmor(unittest.TestCase):
    def setUp(self):
        self.ap = dict(ammoType='AP',alphaDamage=14800.,bulletDiametr=.46,bulletMass=1460.,
                       bulletKrupp=2574.,bulletRicochetAt=45.,bulletAlwaysRicochetAt=60.,
                       bulletCapNormalizeMaxAngle=6.,bulletDetonator=.033,bulletDetonatorThreshold=77.)

    def hit(self,plate=100.,angle=0.,at=0.,name='Cit_Belt'):
        return dict(plate=plate,angle=angle,at=at,name=name,material=65597)

    def test_he_requires_penetration_above_plate_and_cannot_overmatch(self):
        he = dict(ammoType='HE',alphaDamage=7300.,alphaPiercingHE=77.)
        self.assertEqual(shell_result(he,[self.hit(77.)],800.)['kind'],'shatter')
        self.assertEqual(shell_result(he,[self.hit(76.,85.)],800.)['damage'],2409)

    def test_ap_ricochet_overmatch_and_low_energy_shatter(self):
        self.assertEqual(shell_result(self.ap,[self.hit(100.,75.)],780.)['kind'],'ricochet')
        self.assertEqual(shell_result(self.ap,[self.hit(32.,75.)],780.)['kind'],'overpenetration')
        self.assertEqual(shell_result(self.ap,[self.hit(100.)],100.)['kind'],'shatter')

    def test_special_ap_angles_and_disabled_ricochet(self):
        special = dict(self.ap, bulletRicochetAt=60., bulletAlwaysRicochetAt=67.5)
        for angle, roll, bounce in ((60., 0., False), (63.75, .49, True),
                                    (63.75, .51, False), (67.5, .99, True)):
            hit = shell_result(special, [self.hit(80., angle)], 850., roll)
            self.assertEqual(hit['kind']=='ricochet', bounce)
        disabled = dict(self.ap, bulletRicochetAt=91., bulletAlwaysRicochetAt=60.)
        for angle in (60., 70., 89.):
            hit = shell_result(disabled, [self.hit(80., angle)], 850., 0.)
            self.assertNotEqual(hit['kind'], 'ricochet')

    def test_arming_threshold_and_exit_on_either_side_of_fuse(self):
        from arena_ballistics import METRES_PER_UNIT
        for delay in (.004, .01, .022, .033):
            shell = dict(self.ap, bulletDetonator=delay)
            run = 800.*delay/METRES_PER_UNIT
            def resolve(plate, exit_at):
                entry = self.hit(plate, name='Cas_Belt')
                exit = dict(self.hit(1., at=exit_at, name='Cas_Belt'), entering=False)
                return shell_result(shell, [entry, exit], 800.)['kind']
            self.assertEqual(resolve(76.99, run+.001), 'overpenetration')
            self.assertEqual(resolve(77., run+.001), 'penetration')
            self.assertEqual(resolve(77., run-.001), 'overpenetration')

    def test_ap_bomb_requires_actual_deck_entry_for_internal_stop(self):
        from arena_effects import CATALOG
        bomb = CATALOG['bombs']['4292822000']
        stop = self.hit(200.,at=1.,name='Cit_Deck')
        for prefix,kind in (([],'shatter'),([self.hit(19.,name='SS_Top')],'shatter'),
                            ([self.hit(57.,name='Cas_Deck')],'penetration')):
            result = shell_result(bomb,prefix+[stop],bomb['bulletSpeed'],bomb=True)
            self.assertEqual(result['kind'],kind)
        self.assertEqual(shell_result(bomb,[self.hit(57.,name='Cas_Deck'),stop],bomb['bulletSpeed'])['kind'],'shatter')

    def test_yamato_internal_fuse(self):
        from arena_effects import CATALOG
        shell=CATALOG['shells']['3340747472']
        hits=[self.hit(350.),self.hit(100.,at=.45)]
        self.assertEqual(shell_result(shell,hits,4680.)['kind'],'citadel')
        hits[0]['plate']=2000.
        self.assertEqual(shell_result(shell,hits,4680.)['kind'],'shatter')
        hits[0]=self.hit(100.,name='Cas_Belt')
        hits[1]=self.hit(100.,at=.45,name='Cas_Belt')
        self.assertNotEqual(shell_result(shell,hits,4680.)['kind'],'citadel')

    def test_fuse_inside_citadel_and_short_fuse_casemate(self):
        hits = [self.hit(410.,at=0.),self.hit(410.,at=2.)]
        self.assertEqual(shell_result(self.ap,hits,780.)['kind'],'citadel')
        self.assertEqual(shell_result(self.ap,hits,780.)['damage'],14800)
        self.ap['bulletDetonator'] = .001
        hits[0]['name'] = 'Cas_Belt'
        self.assertEqual(shell_result(self.ap,hits,780.)['kind'],'penetration')

    def test_no_armed_fuse_is_overpenetration_and_zero_plate_is_not_armor(self):
        self.assertEqual(shell_result(self.ap,[self.hit(20.)],780.)['damage'],1480)
        self.assertEqual(shell_result(self.ap,[self.hit(0.)],780.)['kind'],'miss')


class OriginalHullIntegration(unittest.TestCase):
    def setUp(self):
        from arena_effects import CATALOG,Effects
        from arena_codec import ArenaCodec
        from arena_duel import Driver
        from arena_armor import HullArmor
        self.catalog = CATALOG
        spec = CATALOG['armor']['3761190608'].values()[0]
        self.owner = Driver((20.,500.,10.),(10.,0.,0.),0.,1001)
        self.target = Driver((20.,500.,10.),(0.,0.,0.),0.,2001)
        self.target.armor = HullArmor(spec)
        self.effects = Effects(ArenaCodec())
        self.effects.armored = True

    def resolve(self,item,point):
        from arena_ballistics import ShellPath
        from arena_effects import shell_air_resistance
        drag = shell_air_resistance(self.catalog['shells'][str(item)])
        start = (10.,point[1],point[2])
        flight = ShellPath(start,point,10.,0.,None,1.,drag)
        self.effects._add(1001,0,1,0.,point,1.,'main',True,item=item,origin=start,
                          flight=flight,born=0.,limit=10.)
        return self.effects.resolve(1.,self.owner,self.target)[1]

    def test_original_410mm_belt_shatters_77mm_he_without_hp_damage(self):
        hits = self.resolve(4276077264,(0.,0.,0.))
        self.assertFalse(hits)
        self.assertEqual(self.effects.armor_contacts[0]['kind'],'shatter')
        self.assertEqual(self.effects.armor_contacts[0]['plate'],410.)
        self.assertEqual(self.effects.impacts,[(1001,4276077264)])

    def test_original_citadel_geometry_arms_460mm_ap_fuse(self):
        hits = self.resolve(4277125840,(0.,0.,0.))
        self.assertEqual(hits[(1001,0,'main')],(14800,1))
        self.assertEqual(self.effects.armor_contacts[0]['kind'],'citadel')

    def test_original_mesh_miss_inside_old_generous_footprint(self):
        # A horizontal path five units above the hull is inside the old
        # 2-D radius check but must miss the actual model entirely.
        self.assertFalse(self.resolve(4277125840,(0.,5.,0.)))
        self.assertFalse(self.effects.armor_contacts)
        self.assertFalse(self.effects.impacts)

    def test_he_bomb_distinguishes_superstructure_deck_and_water(self):
        from arena_effects import BOMB
        item = 4293870288  # Type 99 No. 6 Mod. 1, 53 mm HE penetration.
        points = [(0.,0.,0.),(0.,0.,2.),(2.,0.,0.)]
        self.effects.drops(0.,1001,points,.2,9999,item)
        _,hits = self.effects.resolve(1.,self.owner,self.target)
        self.assertEqual(hits,{(1001,BOMB,'air'):(858,1)})
        self.assertEqual([(hit['kind'],hit['plate']) for hit in self.effects.armor_contacts],
                         [('shatter',57.),('penetration',19.)])

    def test_torpedo_belt_reduces_damage_and_leaves_bow_stern_unchanged(self):
        import math
        from arena_effects import TORPEDO
        self.target.flood_chance = .15
        for z,expected in ((0.,4505),(7.,10000),(-6.,10000)):
            self.effects.trails(0.,1001,(-10.,0.,z),math.pi/2,1,10.,0.,1,10000,0.,'ship',30.)
            _,hits = self.effects.resolve(3.,self.owner,self.target)
            self.assertEqual(hits,{(1001,TORPEDO,'ship'):(expected,1)})

    def test_ap_bombs_on_musashi_use_the_fitted_item_and_actual_decks(self):
        from arena_effects import BOMB
        for item,z,kind,damage in ((4292822000,2.,'penetration',2640),
                                   (4267655984,2.,'citadel',8400),
                                   (4292822000,7.,'overpenetration',800)):
            self.effects.drops(0.,1001,[(0.,0.,z)],.3,1,item)
            self.assertFalse(self.effects.resolve(.29,self.owner,self.target)[1])
            _,hits = self.effects.resolve(.32,self.owner,self.target)
            self.assertEqual(hits,{(1001,BOMB,'air'):(damage,1)})
            self.assertEqual([h['kind'] for h in self.effects.armor_contacts],[kind])

    def test_water_gap_has_no_stop_or_damage_then_one_surface_contact(self):
        import math
        from arena_effects import TORPEDO
        for source in ('air','ship'):
            self.effects.trails(0.,1001,(-10.,0.,0.),math.pi/2,4271260368,10.,0.,1,100,0.,source,30.)
            self.assertEqual(self.effects.resolve(.86,self.owner,self.target),([],{}))
            self.assertFalse(self.effects.impacts)
            packets,hits = self.effects.resolve(.88,self.owner,self.target)
            self.assertEqual(hits,{(1001,TORPEDO,source):(100,1)})
            self.assertEqual(len(packets),1)
            raw = packets[0]['data'].decode('hex')
            self.assertEqual(raw[:3],'\0\0\1')
            x,y,z = struct.unpack_from('<3f',raw,3)
            self.assertAlmostEqual(x,-1.273,delta=.001)
            self.assertAlmostEqual(y,-.14)
            self.assertEqual(self.effects.resolve(1.,self.owner,self.target),([],{}))

    def test_graze_range_cutoff_and_unarmed_contact_cannot_award_hits(self):
        import math
        for origin,yaw,arming,limit in (((2.,0.,-12.),0.,0.,30.),
                                        ((-10.,0.,0.),math.pi/2,0.,8.6),
                                        ((-10.,0.,0.),math.pi/2,.9,30.)):
            self.effects.trails(0.,1001,origin,yaw,4271260368,10.,arming,1,100,0.,'air',limit)
            stops,hits = self.effects.resolve(4.,self.owner,self.target)
            self.assertFalse(hits)
            self.assertFalse(self.effects.impacts)
            self.assertEqual(len(stops),1)
            self.assertFalse(self.effects.pending)

    def test_moving_hulls_use_individual_sweeps_and_first_contact(self):
        import math
        from arena_effects import TORPEDO
        from arena_duel import Driver
        far = Driver((20.,500.,10.),(6.,0.,0.),0.,2002)
        far.armor = self.target.armor
        actors = [self.owner,far,self.target]
        for ship in actors:
            ship.team,ship.hp = int(ship!=self.owner),1000
        self.target.position = (-1.,0.,0.)
        self.effects.trails(0.,1001,(-10.,0.,0.),math.pi/2,4271260368,10.,0.,1,100,0.,'air',30.)
        self.effects.resolve_many(0.,actors)
        self.target.position = (1.,0.,0.)
        stops,hits = self.effects.resolve_many(2.,actors)
        self.assertEqual(hits,{(1001,2001,TORPEDO,'air'):(100,1)})
        x = struct.unpack_from('<f',stops[0]['data'].decode('hex'),3)[0]
        self.assertAlmostEqual(x,-10.+10.*(9.-1.273)/9.,delta=.001)


class NativeArmorFeedback(unittest.TestCase):
    def test_missing_counterpart_skips_only_the_popup(self):
        from arena_codec import ArenaCodec
        from arena_effects import PLAYER,BOT,BOMB
        from arena_shell_info import shell_info_messages
        w = ArenaCodec()
        for owner,target in [(PLAYER,None),(None,PLAYER),(PLAYER,0),(BOT,2002)]:
            hit = dict(owner=owner,target=target,weapon=BOMB,kind='penetration',damage=866)
            self.assertEqual(shell_info_messages(w,hit),[])

    def test_complete_bomb_hits_keep_outgoing_and_incoming_damage_popups(self):
        from test_arena_duel import Duel,ArenaCodec,scene,MUSASHI
        from arena_effects import PLAYER,BOT,BOMB
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        hit = dict(weapon=BOMB,source='air',kind='penetration',item=100,damage=866,
                   shotID=42,salvoID=7,hitPosition=(0.,0.,0.))
        d.effects.armor_contacts = [dict(hit,owner=PLAYER,target=BOT),
                                    dict(hit,owner=BOT,target=PLAYER)]
        def popup(flags):
            return d.w.method('Avatar','receiveShellInfo',
                              [100,flags,0,BOT,866,42,0x808080,0,0,7,[]])
        self.assertEqual(d.armor_feedback(),[popup(2),d.w.method('Avatar','onRibbon',[21]),popup(3)])
        self.assertEqual(d.hit_counts['armorBombpenetration'],1)

    def test_bomb_shatter_and_penetration_use_bomb_feedback_once(self):
        from test_arena_duel import Duel,ArenaCodec,scene,MUSASHI
        from arena_effects import BOMB
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.effects.armored = True
        d.effects.armor_contacts = [
            dict(owner=1001,kind='shatter',damage=0,source='air',weapon=BOMB),
            dict(owner=1001,kind='penetration',damage=866,source='air',weapon=BOMB)]
        self.assertEqual(d.armor_feedback(),[d.w.method('Avatar','onRibbon',[i]) for i in (22,21)])
        score = d.score(True,866,BOMB,source='air')
        self.assertNotIn(d.w.method('Avatar','onRibbon',[21]),score)
        self.assertEqual(d.stats['bombHits'],2)
        self.assertEqual(d.hit_counts['bomb'],2)
        self.assertEqual(d.breakdown['bomb'],866)

    def test_blocked_and_damaging_contacts_count_once_and_use_native_subribbons(self):
        from test_arena_duel import Duel,ArenaCodec,scene,MUSASHI
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.effects.armored = True
        d.effects.armor_contacts = [
            dict(owner=1001,kind='shatter',damage=0,source='mainHE'),
            dict(owner=1001,kind='ricochet',damage=0,source='mainAP'),
            dict(owner=1001,kind='citadel',damage=14800,source='mainAP'),
            dict(owner=2001,kind='penetration',damage=1000,source='main')]
        feedback = d.armor_feedback()
        d.score(True,14800,source='mainAP')
        self.assertEqual(d.stats['mainHits'],3)
        self.assertEqual(d.damage,14800)
        self.assertEqual(d.hit_counts['mainAP'],2)
        self.assertEqual(feedback,[d.w.method('Avatar','onRibbon',[i]) for i in (16,17,8)])
