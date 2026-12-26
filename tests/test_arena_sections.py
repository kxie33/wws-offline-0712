"""Regression checks for fitted ship locations, finite contact and damage routing."""
import math
import unittest

from test_arena_duel import ArenaCodec, Duel, MUSASHI, scene
from arena_armor import HullArmor, shell_result, commit_damage
from arena_ballistics import ShellPath
from arena_duel import Driver
from arena_effects import CATALOG, PLAYER, BOT, MAIN, SECONDARY, Effects
from port_ships import SHIPS


AP = CATALOG['shells']['4277125840']
HE = CATALOG['shells']['4276077264']
ORIGIN = (0.,0.,0.)


def model(index):
    sid = next(sid for sid,ship in SHIPS.items() if ship['index']==index)
    return HullArmor(scene(sid)[0]['armor'])


def panel(name,at=0.,thickness=100.,inside=True,angle=0.):
    return dict(name=name,material=123,plate=thickness,angle=angle,at=at,entering=inside,
                local=(-.75+at,.05,0.),axis=(1.,0.,0.))


class DamageLocations(unittest.TestCase):
    def setUp(self):
        self.armor = model('PASC109')
        self.profile = self.armor.sections

    def resolve(self,hits,ammo=AP,profile=None,**kwargs):
        return shell_result(ammo,hits,700.,sections=profile or self.profile,**kwargs)

    def test_exposed_citadel_and_internal_screen_are_different(self):
        surface = panel('Cit_Belt',thickness=50.)
        exposed = self.resolve([surface],HE)
        self.assertEqual((exposed['kind'],exposed['damage']),('citadel',7300))
        self.assertEqual(self.resolve([panel('Bulge',thickness=20.),surface],HE)['damage'],0)
        self.assertEqual(self.resolve([panel('Cas_Belt',thickness=20.),surface],HE)['damage'],2409)
        self.assertEqual(self.resolve([panel('Cit_Barbette',thickness=20.)],HE)['section'],'Cas')
        self.assertNotEqual(self.resolve([dict(surface,entering=False)],HE)['kind'],'citadel')
        self.assertNotEqual(self.resolve([surface],HE,model('PBSD110').sections)['kind'],'citadel')
        self.assertEqual(self.resolve([panel('Cit_Belt',thickness=77.)],HE)['kind'],'shatter')

    def test_unpierced_inner_wall_and_earlier_burst_never_get_citadel_credit(self):
        outer = panel('Cas_Belt')
        for inner in (panel('Cit_Belt',.25,2000.),panel('Cit_Belt',.25,100.,angle=89.),
                      panel('Cit_Belt',1.),panel('Cit_Belt',.25,0.)):
            result = self.resolve([outer,inner,panel('Cas_Belt',1.5,inside=False)])
            self.assertEqual((result['section'],result['kind'],result['damage']),('Cas','penetration',4884))
        self.assertEqual(self.resolve([panel('Bulge'),panel('Cit_Belt',.25,2000.)])['damage'],0)

    def test_ap_floor_requires_a_live_inward_compartment_crossing(self):
        screen = panel('Bulge',thickness=32.)
        outer = panel('Cas_Belt',.1,25.)
        for stop,kind in [(panel('Cit_Belt',.3,2000.),'shatter'),
                          (panel('Cit_Deck',.3,100.,angle=86.),'ricochet')]:
            for prefix in ([screen],[screen,dict(screen,at=.1,entering=False)],
                           [panel('RudderSide',thickness=15.)],[panel('Cit_Barbette',thickness=15.)],
                           [dict(outer,entering=False)],[dict(outer,at=.3)],
                           [outer,dict(outer,at=.2,entering=False,plate=0.)],
                           [outer,dict(outer,at=.2,entering=False)]):
                hit = self.resolve(prefix+[stop])
                pools = {}
                self.assertEqual((hit['kind'],commit_damage(hit,pools),pools),(kind,0,{}))
                self.assertFalse(hit.get('depleted_hit'))
            hit = self.resolve([screen,outer,stop])
            self.assertEqual((hit['kind'],hit['section'],commit_damage(hit,{})),
                             ('penetration','Cas',4884))
            self.assertEqual(self.resolve([screen,outer,stop],bomb=True)['kind'],kind)

    def test_ap_floor_cannot_turn_unarmed_entry_into_full_citadel_damage(self):
        hits = [panel('Cas_Belt',thickness=19.),panel('Cit_Deck',.1,19.),
                panel('Cit_Belt',.4,2000.,inside=False)]
        hit = self.resolve(hits)
        self.assertEqual((hit['kind'],hit['section'],hit['damage']),('penetration','Cas',4884))
        hits[1]['plate'] = 100.
        self.assertEqual(self.resolve(hits)['kind'],'citadel')

    def test_only_inside_a_pierced_compartment_is_a_citadel(self):
        outer = panel('Cas_Belt')
        wall = panel('Cit_Belt',.25)
        exit = panel('Cit_Belt',.6,inside=False)
        stern = panel('Cas_Belt',1.5,inside=False)
        for rows in ([outer,wall,panel('Deck',.45,15.)],
                     [outer,wall,panel('Cit_Belt',1.1,inside=False),stern]):
            result = self.resolve(rows)
            self.assertEqual((result['kind'],result['damage'],result['heal']),('citadel',14800,.33))
        self.assertEqual(self.resolve([outer,wall,exit,stern])['section'],'Cas')
        self.assertEqual(self.resolve([wall,exit])['kind'],'overpenetration')
        self.assertNotEqual(self.resolve([outer,wall,panel('Cit_Belt',.94),
                                          panel('Cit_Belt',1.35,inside=False),stern])['kind'],'citadel')
        # The auxiliary range by itself may never create a hit.
        self.assertEqual(self.resolve([]),dict(kind='miss',damage=0))
        self.assertNotEqual(self.resolve([outer,stern])['kind'],'citadel')

    def test_actual_angled_faces_distinguish_stopping_inside_and_continuing(self):
        hull = model('PGSC103')
        hits = hull.trace((3.,.16,0.),(-3.,-.14,0.),ORIGIN,0.)
        # The shell enters the 10 mm casemate before bouncing off the slope.
        stopped = self.resolve(hits,profile=hull.sections,roll=0.)
        self.assertEqual((stopped['kind'],stopped['section'],stopped['damage']),
                         ('penetration','SSC',4884))
        self.assertEqual(self.resolve(hits,profile=hull.sections,roll=.5)['kind'],'citadel')
        self.assertEqual(self.resolve(hits,profile=hull.sections,roll=.99)['kind'],'overpenetration')

    def test_coincident_faces_do_not_depend_on_triangle_rounding(self):
        for delta in (-1.e-12,0.,1.e-12):
            hull = model('PRSC109')
            hits = hull.trace((3.,.16,2.796+delta),(-3.,-.14,2.796+delta),ORIGIN,0.)
            plates = [h for h in hits if h['plate']>0.]
            self.assertEqual(len(plates),6)
            for index in (1,3):
                self.assertEqual(set(h['name'] for h in plates[index:index+2]),{'Cas_Belt','Cit_Bulge'})
                self.assertAlmostEqual(plates[index]['at'],plates[index+1]['at'],places=7)
            for order in ((0,1,2,3,4,5),(0,2,1,4,3,5)):
                rows = [plates[i] for i in order]
                result = self.resolve(rows,profile=hull.sections)
                self.assertEqual((result['kind'],result['damage']),('citadel',14800))

    def test_shared_surface_keeps_exterior_and_requires_all_layers(self):
        outer = panel('Cas_Belt',thickness=20.)
        inner = panel('Cit_Belt',at=1.e-14,thickness=40.)
        stopped = dict(inner,plate=2000.)
        for rows in ([outer,inner],[inner,outer]):
            self.assertEqual(self.resolve(rows,HE)['section'],'Cas')
        for rows in ([outer,stopped],[stopped,outer]):
            self.assertNotEqual(self.resolve(rows)['kind'],'citadel')

    def test_repeated_section_damage_and_independent_shared_hull(self):
        import arena_armor
        stock = {}
        def apply(name):
            r = self.resolve([panel(name,thickness=25.)],HE)
            return commit_damage(r,stock)
        self.assertEqual([apply('Bow_Belt') for _ in xrange(3)],[2409,2400,1204])
        self.assertEqual(stock,dict(Bow=0.,Hull=31900.-3*1204.5))
        self.assertEqual(apply('St_Belt'),2409)
        stock['Hull'] = 0.
        # The optional local rule applies only to a penetrating hit after
        # both pools are empty. A stopped shell must still deal zero.
        depleted = self.resolve([panel('Bow_Belt',thickness=25.)],HE)
        before = dict(stock)
        if hasattr(arena_armor,'DEPLETED_SECTION_HIT_FRACTION'):
            self.assertEqual(arena_armor.DEPLETED_SECTION_HIT_FRACTION,.10)
            self.assertEqual(commit_damage(depleted,stock),730)
            self.assertTrue(depleted['depleted_hit'])
        else:
            self.assertEqual(commit_damage(depleted,stock),0)
        self.assertEqual(depleted['kind'],'penetration')
        stopped = self.resolve([panel('Bow_Belt',thickness=100.)],HE)
        self.assertEqual(stopped['kind'],'shatter')
        self.assertEqual(commit_damage(stopped,stock),0)
        self.assertEqual(stock,before)
        self.assertEqual(apply('SS_Side'),1204)
        before = dict(stock)
        self.assertEqual(commit_damage(self.resolve([panel('Cit_Belt')]),stock),14800)
        self.assertEqual(commit_damage(self.resolve([panel('Cas_Belt',thickness=19.)]),stock),1480)
        self.assertEqual(stock,before)
        self.assertEqual(self.profile['parts']['Bow']['hp'],2400)

    def test_ship_specific_damage_cap_and_no_citadel_for_destroyers(self):
        hits = [panel('Cas_Belt'),panel('Cas_Belt',1.5,inside=False)]
        for code,expected in [('PBSD110',1480),('PJSD210',4884),('PRSD110',4884)]:
            profile = model(code).sections
            self.assertNotIn('Cit',profile['parts'])
            result = self.resolve(hits,profile=profile)
            self.assertEqual(result['kind'],'penetration')
            hp = {}
            self.assertEqual(commit_damage(result,hp),expected)
            self.assertEqual(set(hp),{'Cas'})
            self.assertEqual(self.resolve(hits,dict(AP,bulletDiametr=.28),profile)['damage'],expected)
            self.assertEqual(self.resolve(hits,dict(AP,bulletDiametr=.279),profile)['damage'],4884)
            self.assertEqual(self.resolve(hits,AP,profile,bomb=True)['damage'],4884)
            self.assertEqual(self.resolve([panel('Cas_Belt',thickness=19.)],HE,profile)['damage'],2409)

    def test_first_collision_spends_only_that_ships_private_pool(self):
        player = Driver((20.,500.,10.),(10.,0.,0.),0.,PLAYER)
        near = Driver((20.,500.,10.),(3.,0.,0.),0.,2002)
        far = Driver((20.,500.,10.),ORIGIN,0.,BOT)
        actors = [far,player,near]
        for a in actors:
            a.team = int(a!=player)
            a.hp = 40000
        near.armor = far.armor = self.armor
        e = Effects(ArenaCodec())
        e.armored = True
        def launch():
            start,end = (10.,.2,5.5),(0.,.2,5.5)
            e._add(PLAYER,MAIN,1,0.,end,1.,'mainHE',True,item=4276077264,origin=start,
                   flight=ShellPath(start,end,10.,0.,None,1.,0.),born=0.,limit=10.)
            return e.resolve_many(1.,actors)[1]
        self.assertEqual(launch(),{(PLAYER,2002,MAIN,'mainHE'):(2409,1)})
        self.assertEqual(set(e.section_hp),{2002})
        self.assertEqual(launch(),{(PLAYER,2002,MAIN,'mainHE'):(2400,1)})
        near.hp = 0
        self.assertEqual(launch(),{(PLAYER,BOT,MAIN,'mainHE'):(2409,1)})
        self.assertNotEqual(e.section_hp[BOT],e.section_hp[2002])
        self.assertFalse(Effects(ArenaCodec()).section_hp)

    def test_single_projectile_sweep_matches_recorded_native_fixture(self):
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.player.position,d.player.yaw = (0.,0.,203.),math.pi
        d.bot.position,d.bot.yaw = ORIGIN,math.pi/2.
        e = d.effects
        e.main_dispersion[PLAYER] = 0.
        guns = dict(d.guns,radiusFactor=0.,mountBarrels=[1])
        expected = [
            (0.,1.12,0,None,None,0),(0.,.86,1,None,None,0),(7.6,-1.,0,None,None,0),
            (0.,0.,0,'shatter',None,0),(0.,0.,1,'citadel','Cit',14800),
            # The 27 mm casemate has already been pierced at the deck stop.
            (0.,-1.65,1,'penetration','Cas',4884),(0.,-4.,1,'overpenetration',None,1480),
            (0.,-6.8,1,'penetration','Cas',4884),(5.5,0.,0,'penetration','Bow',2409),
            (5.5,0.,0,'penetration','Bow',2400),(5.5,0.,0,'penetration','Bow',1204),
            (-5.5,0.,0,'penetration','St',2409),(2.,-10.,0,'penetration','SS',2409),
            (0.,-10.,1,None,None,0),(-7.65,0.,1,None,None,0)]
        for i,(x,z,ammo,kind,zone,value) in enumerate(expected):
            e.shells(i*10.,d.player,(x,0.,z),guns,ammo,[0],1)
            hits = e.resolve(i*10.+9.,d.player,d.bot)[1]
            self.assertEqual(len(e.armor_contacts),int(bool(kind)),i)
            self.assertEqual(len(e.impacts),int(bool(kind)),i)
            if kind:
                row = e.armor_contacts[0]
                self.assertEqual((row['kind'],row['section'],row['damage']),(kind,zone,value),i)
            self.assertEqual(sum(amount for amount,count in hits.values()),value,i)

    def test_mixed_recovery_budget_uses_actual_contact_and_consumes_once(self):
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.player.position,d.player.yaw = (0.,0.,203.),math.pi
        d.bot.position,d.bot.yaw = ORIGIN,math.pi/2.
        e = d.effects
        e.main_dispersion[PLAYER] = 0.
        for z in (0.,-4.):
            e.shells(0.,d.player,(0.,0.,z),dict(d.guns,radiusFactor=0.,mountBarrels=[1]),1,[0],1)
        hits = e.resolve(10.,d.player,d.bot)[1]
        self.assertEqual(hits[(PLAYER,MAIN,'mainAP')],(16280,2))
        self.assertEqual(e.recoverable(PLAYER,BOT,MAIN,'mainAP',8140),3182)
        self.assertIsNone(e.recoverable(PLAYER,BOT,MAIN,'mainAP',8140))
        self.assertEqual(model('PJSB509').sections['parts']['Cit']['heal'],.1)

    def test_actual_arrival_order_controls_lethal_hit_and_overkill(self):
        from test_arena_fleet import fleet_scene
        from test_arena_afterbattle import Battle,unpack
        import arena_afterbattle
        b = Battle()
        b.duel = d = fleet_scene()
        from port_ships import _unfitted
        b.state['ships'] = [(sid,row) for sid,row in b.state['ships'] if sid!=MUSASHI]+[(MUSASHI,_unfitted(True))]
        d.effects.armored = True
        b.ship,b.bot = d.fleet.ships[PLAYER].ship,d.fleet.ships[BOT].ship
        enemy = d.fleet.ships[BOT]
        enemy.driver.position,enemy.driver.yaw = ORIGIN,0.
        enemy.hp = 900
        for state in d.fleet.ships.values():
            state.ship['secondaries'] = []
        # Reverse creation order. The player projectile arrives after the
        # allied projectile has already taken the remaining 900 HP.
        for owner,time in ((PLAYER,.098),(1002,.055)):
            start,end = (10.,.05,0.),(.01,.05,0.)
            d.effects._add(owner,MAIN,1,0.,end,time,'mainAP',True,item=4277125840,origin=start,
                           flight=ShellPath(start,end,9.99,0.,None,time,0.),born=0.,limit=9.99)
        packets = d.tick(.125)
        self.assertNotIn(d.w.method('Avatar','onRibbon',[8]),packets)
        self.assertEqual((enemy.killer,enemy.hp,d.damage,d.stats['mainHits']),(1002,0,0,0))
        self.assertEqual(len(d.effects.armor_contacts),1)
        self.assertEqual(d.effects.armor_contacts[0]['damage'],900)
        self.assertEqual(d.effects.impacts,[(1002,4277125840,BOT)])
        players = arena_afterbattle.build(b,b.finish('draw'))[5]
        ally,mine = (unpack('player',players[key]) for key in (-3,1))
        self.assertEqual((ally['damage_main_ap'],ally['RIBBON_CITADEL']),(900,1))
        self.assertEqual((mine['damage_main_ap'],mine['RIBBON_CITADEL']),(0,0))
        self.assertEqual(unpack('interaction',ally['interactions'][-2])['citadels'],1)

    def test_simultaneous_mutual_losses_keep_both_hit_channels(self):
        d = Duel(ArenaCodec(),*scene(MUSASHI))
        d.player.position,d.player.yaw = (0.,0.,100.),0.
        d.bot.position,d.bot.yaw = ORIGIN,0.
        d.passive_target = True
        d.hp,d.enemy_hp = 500,250
        for owner,z in ((PLAYER,0.),(BOT,100.)):
            start,end = (10.,.05,z),(0.,.05,z)
            d.effects._add(owner,MAIN,1,0.,end,.095,'mainAP',True,item=4277125840,origin=start,
                           flight=ShellPath(start,end,10.,0.,None,.095,0.),born=0.,limit=10.)
        d.tick(.125)
        self.assertEqual((d.hp,d.enemy_hp,d.outcome),(0,0,'draw'))
        self.assertEqual((d.damage,d.stats['received']),(250,500))
        self.assertEqual((d.hit_counts['mainAP'],d.hit_counts['receivedAP']),(1,1))
        self.assertEqual((d.hit_counts['armorMaincitadel'],d.hit_counts['incomingMaincitadel']),(1,1))
