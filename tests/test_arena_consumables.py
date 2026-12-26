"""Fitted consumables, catapult presentation and carrier deck state. No save."""
import cStringIO
import struct
import sys
import unittest

from test_arena_duel import (ArenaCodec, Duel, MUSASHI, HAKURYU, MIDWAY, SHIMAKAZE,
                             native_ship, opponent, cell, raw, SHIPS)
from test_arena_orders import order
from test_arena_air import path_nodes
from arena_air import AirWing, ASSIGN_ORDER, LAUNCH, IN_LAUNCH_QUEUE, LAUNCHING, FLY, LANDING, READY
from arena_codec import select
from arena_consumables import CONTROL, SCOUT, DEFENSE, BOOST, RAPID, REPAIR, FIGHTER, RELOADER, fitted
from arena_effects import BOT, CATALOG, MAIN, PLAYER, distance
from port_ships import _unfitted


class ConsumablesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = ArenaCodec()

    def setUp(self):
        self.addCleanup(setattr,sys,'stdout',sys.stdout)
        sys.stdout = cStringIO.StringIO()

    def battle(self,sid,items=(),modules=''):
        systems = _unfitted(True)[3]
        systems[2] = (list(items),0)
        row = (True,0,modules,systems)
        ship = native_ship(dict(ships=[(sid,row)],crews=(0,[],({},))),sid)
        d = Duel(self.w,ship,opponent(sid),AirWing(sid,row))
        d.secondaries.guns = {1001:[],2001:[]}
        d.air.initial(self.w)
        d.initial()
        d.next_bot = 10000.
        return d

    def use(self,d,kind):
        return d.handle(21,cell('b',kind))

    def test_hiei_shield(self):
        from arena_consumables import SHIELD
        d = self.battle(3552523984)
        self.assertEqual(d.player.maximum, 35.)
        self.assertEqual(d.consumables.charges[SHIELD], 5)
        self.assertEqual(d.consumables.items[CONTROL]['reloadTime'], 75.)
        self.assertTrue(self.use(d, SHIELD))
        self.assertFalse(self.use(d, SHIELD))
        d.clock += 19.99
        d.score(False, 500)
        self.assertEqual(d.hp, d.full)
        d.clock += .02
        d.score(False, 500)
        self.assertEqual(d.hp, d.full-500)
        self.assertFalse(self.use(d, SHIELD))
        d.clock += 35.
        self.assertTrue(self.use(d, SHIELD))
        self.assertEqual(d.consumables.charges[SHIELD], 3)
        self.assertFalse(self.use(self.battle(MUSASHI), SHIELD))

    def test_hiei_guns(self):
        d = self.battle(3552523984)
        d.cursor[0] = d.bot.position
        self.assertEqual(d.guns['dispersion'][0]['sigma'],2.1)
        self.assertTrue(d.click(True))
        self.assertEqual(len(d.xi.pending),2)
        d.ammo = 1
        for t in (1.5,3.):
            d.clock += 1.5
            self.assertTrue(d.xi.tick())
        self.assertEqual(d.effects.shots['mainHE'],24)
        self.assertFalse(d.click(True))
        d.clock = max(d.gun_ready)+.01
        self.assertTrue(d.click(True))
        self.assertFalse(d.xi.pending)
        self.assertEqual(d.effects.shots['mainAP'],8)
        he,ap = [CATALOG['shells'][str(a[0])] for a in d.guns['ammo']]
        self.assertAlmostEqual(he['alphaPiercingHE'],76.7)
        self.assertEqual(ap['bulletSpeed'],4650.)
        self.assertAlmostEqual(ap['bulletKrupp']*6**1.38,2657*1.3)

    def test_arp_ap_real_waterline_entry(self):
        from arena_armor import HullArmor,shell_result
        from arena_ballistics import ShellPath
        from arena_balance import kongo_ap
        spec = CATALOG['armor']['4282333168']['3526111216']
        hull = HullArmor(spec)
        base = CATALOG['shells']['3349136080']
        flight = ShellPath((-3.,.045,0.),(3.,.015,0.),6.,0.,None,1.,0.)
        for shell,expected in [(kongo_ap(3552523984,base),'penetration'),
                               (kongo_ap(3555669712,base),'citadel'),
                               (CATALOG['shells']['3340747472'],'citadel')]:
            mode = shell.get('apPath','hiei')
            _,layers = hull.flight_contact(flight,0.,6.,lambda t:((0.,0.,0.),0.),mode)
            result = shell_result(shell,layers,4000.,.5,sections=spec['sections'])
            self.assertEqual(result['kind'],expected)

    def test_maya_battleship_angle_and_ordinary_targets(self):
        import math
        from arena_armor import HullArmor
        from arena_ballistics import ShellPath
        from arena_balance import ARP_AMMO, ARP_AP, MAYA, TAKAO
        from arena_effects import HIEI_AP
        item = ARP_AMMO[MAYA][ARP_AP][0]
        self.assertIn(item, HIEI_AP)
        shell = CATALOG['shells'][str(item)]
        other = CATALOG['shells'][str(ARP_AMMO[TAKAO][ARP_AP][0])]
        self.assertNotIn('citadelDelayMetres', other)
        spec = CATALOG['armor']['4282333168']['3526111216']
        flight = ShellPath((-3.,.045,0.),(3.,.015,0.),6.,0.,None,1.,0.)
        def entry(species, mode):
            hull = HullArmor(dict(spec, species=species))
            _, hits = hull.flight_contact(flight,0.,6.,lambda t:((0.,0.,0.),0.),mode)
            return hits[0]
        normal = entry('Battleship', other.get('apPath','hiei'))
        special = entry('Battleship', shell['apPath'])
        self.assertAlmostEqual(math.degrees(math.asin(-special['axis'][1])), 18.)
        self.assertAlmostEqual(normal['axis'][1], -.18)
        for key in ('angle', 'point', 'material'):
            self.assertEqual(normal[key], special[key])
        for species in ('Destroyer','AirCarrier'):
            self.assertEqual(entry(species, shell['apPath'])['axis'], normal['axis'])
        # Cleveland's citadel extends above the waterline.
        spec = CATALOG['armor']['4076779504']['3555471344']
        self.assertEqual(entry('Cruiser', shell['apPath'])['axis'], normal['axis'])

    def test_maya_cruiser_dive_depends_on_fitted_citadel(self):
        import math
        from arena_armor import HullArmor, FACE_GAP
        from arena_ballistics import ShellPath
        from arena_balance import ARP_AMMO, ARP_AP, MAYA
        mode = CATALOG['shells'][str(ARP_AMMO[MAYA][ARP_AP][0])]['apPath']
        spec = CATALOG['armor']['3760109552']['3275501552']  # Alaska
        flight = ShellPath((-3.,.045,0.),(3.,.015,0.),6.,0.,None,1.,0.)
        def entry(target, path):
            _, hits = target.flight_contact(flight,0.,6.,lambda t:((0.,0.,0.),0.),path)
            return hits[0]
        hull = HullArmor(spec)
        original = entry(hull,'hiei')
        self.assertIsNone(hull._maya_low_citadel)
        special = entry(hull,mode)
        self.assertTrue(hull._maya_low_citadel)
        self.assertAlmostEqual(original['axis'][1], -.18)
        self.assertAlmostEqual(math.degrees(math.asin(-special['axis'][1])), 18.)
        self.assertEqual(original['point'], special['point'])
        self.assertEqual(original['angle'], special['angle'])
        self.assertEqual(entry(hull,'hiei')['axis'], original['axis'])

        # A tiny exposed sliver, a barbette and an unarmored face must not
        # be confused with a damage-bearing waterline citadel.
        def classification(height, plate=1., material=64):
            target = HullArmor(spec)
            target.plates = {material:plate}
            face = ((0.,-.1,0.), (1.,0.,0.), (0.,.1+height,1.), None)
            target.mesh = type('Mesh', (), dict(parts=[(material,None,[face])]))()
            return target._low_citadel()
        self.assertTrue(classification(0.))
        self.assertTrue(classification(.5*FACE_GAP))
        self.assertFalse(classification(2.*FACE_GAP))
        self.assertFalse(classification(-.01, plate=0.))
        self.assertFalse(classification(-.01, material=60))

    def test_maya_citadel_fuse_only_shortens_an_armed_path(self):
        from arena_balance import ARP_AMMO, ARP_AP, MAYA
        from arena_armor import shell_result
        from arena_ballistics import METRES_PER_UNIT
        shell = CATALOG['shells'][str(ARP_AMMO[MAYA][ARP_AP][0])]
        self.assertAlmostEqual(shell['bulletDetonator'], .0042)
        def result(thickness, depth, speed=4000.):
            def face(at, plate, entering):
                return dict(name='Cit_Belt', at=at/METRES_PER_UNIT, angle=0.,
                            plate=plate, material=65597, entering=entering)
            return shell_result(shell, [face(0.,thickness,True), face(depth,1.,False)], speed)['kind']
        self.assertEqual(result(50.,2.49), 'overpenetration')
        self.assertEqual(result(50.,2.51), 'citadel')
        self.assertEqual(result(20.,3.), 'overpenetration')
        self.assertEqual(result(50.,2.4,550.), 'citadel')

    def test_arp_cruiser_loadouts(self):
        for sid,delay,torp,damage in [(3552491216,10.5,65.65,19233),(3542005456,7.2,101.,17233)]:
            d = self.battle(sid)
            self.assertAlmostEqual(d.reload,delay)
            self.assertAlmostEqual(d.torp_reload,torp)
            self.assertEqual(d.tubes['launchers'][0]['ammo']['damage'],damage)
            speed,reach = (83.5,450.) if sid==3552491216 else (77.5,399.6)
            self.assertEqual(d.tubes['ammo'][0][1:3],[speed,reach])
            self.assertTrue(all(m['ammo']['speed']==speed for m in d.tubes['launchers']))
            self.assertEqual(d.guns['ammoSpread']['AP'],.4)
            self.assertEqual(d.guns['ammo'][1][1],4000.)
            self.assertEqual(d.guns['ammo'][0][1],900. if sid==3552491216 else 940.)
            self.assertEqual(d.full,72000)
            self.assertAlmostEqual(d.guns['distance']*.03,18.78)
            self.assertEqual(CATALOG['torpedoVisibility'][str(d.tubes['ammo'][0][0])],1. if sid==3552491216 else 1.6)
            self.assertAlmostEqual(CATALOG['projectiles'][str(d.guns['ammo'][0][0])],.21)
            d.cursor[0] = d.bot.position
            d.click(True)
            self.assertAlmostEqual(max(d.gun_ready),delay+3.)
            d.clock = 3.
            d.xi.tick()
            self.assertEqual(d.effects.shots['mainHE'],30)
            d.handle(32,cell('I',1))
            self.assertAlmostEqual(d.reload,19.5 if sid==3552491216 else 14.4)

    def test_maya_secondary_and_shared_atago(self):
        from arena_balance import MAYA
        def ship(sid):
            return native_ship(dict(ships=[(sid,_unfitted(True))],crews=(0,[],({},{}))),sid)
        maya = ship(MAYA)
        for gun in maya['secondaries']:
            self.assertEqual(gun['delay'],2.5)
            self.assertAlmostEqual(gun['distance']*.03,7.7)
            self.assertEqual(gun['radiusFactor'],.5)
            self.assertEqual(gun['dispersion'][0]['sigma'],1.75)
            item = str(gun['ammo'][0][0])
            self.assertEqual(CATALOG['shells'][item]['alphaPiercingHE'],50.)
            self.assertAlmostEqual(CATALOG['projectiles'][item],.11)
        from port_ships import SHIPS
        atago = ship(next(k for k,v in SHIPS.items() if v['name']=='PJSC038_Atago_1944'))
        self.assertEqual(atago['guns']['delay'],16.)
        self.assertEqual(atago['tubes']['ammo'][0][1],62.)
        self.assertEqual(atago['secondaries'][0]['delay'],5.)
        self.assertEqual(atago['armor']['plates']['65597'],102.)

    def test_arp_cruiser_horizontal_spread_and_control(self):
        import arena_effects
        original = arena_effects.shift
        self.addCleanup(setattr,arena_effects,'shift',original)
        for sid in (3552491216,3542005456):
            d = self.battle(sid)
            self.assertEqual(d.consumables.items[CONTROL]['reloadTime'],60.)
            aim = (0.,0.,300.)
            offsets = []
            def record(pos,yaw,along,across=0.,height=0.):
                if pos is aim:
                    offsets.append((across,along))
                return original(pos,yaw,along,across,height)
            arena_effects.shift = record
            for ammo in (0,1):
                offsets[:] = []
                for guns in (dict(d.guns,apHorizontalFactor=1.),d.guns):
                    d.effects.dispersion_rng.seed(721)
                    d.effects.shells(0.,d.player,aim,guns,ammo,[0],100)
                self.assertEqual(len(offsets),4)
                for (x,z),(new_x,new_z) in zip(offsets[:2],offsets[2:]):
                    self.assertNotEqual(x,0.)
                    self.assertAlmostEqual(new_x,x*(.5 if ammo==1 else 1.))
                    self.assertAlmostEqual(new_z,z)
            arena_effects.shift = original

    def test_cruiser_radar_and_field(self):
        from arena_consumables import SHIELD, RADAR
        for sid in (3552491216,3542005456):
            d = self.battle(sid)
            self.assertNotIn(FIGHTER,d.consumables.items)
            for kind,count,duration,cooldown in [(SHIELD,5,20,35),(RADAR,3,90,80)]:
                self.assertEqual(d.consumables.charges[kind],count)
                self.assertEqual(d.consumables.items[kind]['workTime'],duration)
                self.assertEqual(d.consumables.items[kind]['reloadTime'],cooldown)
                self.assertTrue(self.use(d,kind))
            self.assertEqual(d.consumables.ship_search_range(RADAR),550.)
            d.score(False,500)
            self.assertEqual(d.hp,72000)

    def test_arp_hull_rebuild_and_protection(self):
        import arena_balance as b
        for group,hp,belt,slot,duration in (
                (list(b.KONGO)+[3552523984],85000,.45,1,25.),
                (b.MYOKO,62000,.60,3,25.),
                (b.ARP_CRUISERS,72000,.60,3,25.),
                ((b.YAMATO,b.MUSASHI),146220,.85,1,30.)):
            for sid in group:
                row = _unfitted(True)
                s = native_ship(dict(ships=[(sid,row)],crews=(0,[],({},))),sid)
                self.assertEqual((s['hp'],s['armor']['torpedoReduction']),(hp,belt))
                for choice in SHIPS[sid]['abilities'][slot]:
                    row[3][2][0][:] = [0]*slot+[choice]
                    self.assertEqual(fitted(sid,row)[REPAIR]['workTime'],duration)

    def test_arp_gun_bloom_resets_after_latest_salvo(self):
        import arena_balance as b
        from test_arena_fleet import fleet_scene
        for sid in list(b.MYOKO)+[b.TAKAO,b.MAYA,3552523984]:
            duration=12. if sid in b.MYOKO else 8. if sid==b.TAKAO else 20.
            for d in (self.battle(sid),fleet_scene(sid)):
                start=d.sight.limits(d.player)
                d.sight.fired(PLAYER)
                d.clock+=3.
                d.sight.fired(PLAYER)
                d.clock+=duration-.01
                self.assertAlmostEqual(d.sight.limits(d.player)[0],d.guns['distance']*.03)
                d.clock+=.02
                self.assertEqual(d.sight.limits(d.player),start)

    def test_arp_radar_and_repairs(self):
        import arena_balance as b
        from arena_consumables import RADAR
        from port_items import modernization_allowed
        for sid in b.ARP_VISUAL_SHIPS:
            d=self.battle(sid)
            x,y,z=d.player.position
            torp=lambda km:d.sight.torpedo_visible(BOT,4275454672,(x+km/.03,y,z))
            self.assertFalse(torp(9.99))
            self.assertTrue(self.use(d,RADAR))
            self.assertTrue(torp(9.99))
            self.assertFalse(torp(10.01))
            d.clock=91.
            self.assertFalse(torp(9.99))
            repair=d.consumables.items[REPAIR]
            self.assertEqual(repair.get('fullRecovery',False),sid in (b.MUSASHI,b.YAMATO))
            self.assertEqual(repair['regenerationHPSpeed'],.02)
            self.assertEqual(modernization_allowed(SHIPS[sid],5,b.MYOKO_CONTROL),sid in b.MYOKO)
        for sid in (b.MUSASHI,b.YAMATO):
            from port_arena import native_ship
            s=native_ship(dict(ships=[(sid,_unfitted(True))],crews=(0,[],({},))),sid)
            self.assertEqual(set(g['ammo'][0][1] for g in s['secondaries']),
                             {1080.,805.} if sid==b.MUSASHI else {960.,725.})
            for g in s['secondaries']:
                item = str(g['ammo'][0][0])
                kind = 'AP' if sid==b.MUSASHI and g['ammo'][0][1]==1080. else 'HE'
                self.assertEqual(g['ammoTypes'][0],kind)
                self.assertEqual(CATALOG['shells'][item]['ammoType'],kind)
                self.assertEqual(CATALOG['projectiles'][item]>0,kind=='HE')

    def test_cruiser_upgrades(self):
        from arena_balance import TAKAO_STEALTH, MAYA_CONTROL, TAKAO, MAYA
        from port_items import modernization_allowed
        for sid,item,slot in [(TAKAO,TAKAO_STEALTH,4),(MAYA,MAYA_CONTROL,5)]:
            self.assertTrue(modernization_allowed(SHIPS[sid],slot,item))
            self.assertFalse(modernization_allowed(SHIPS[MAYA if sid==TAKAO else TAKAO],slot,item))
            row = _unfitted(True)
            row[3][0].extend([0]*slot+[item])
            s = native_ship(dict(ships=[(sid,row)],crews=(0,[],({},{}))),sid)
            if sid==TAKAO:
                self.assertAlmostEqual(s['visibility']['ship'],11.88*.8)
                self.assertAlmostEqual(s['visibility']['plane'],8.67*.8)
                self.assertAlmostEqual(s['targetShift'],1.2)
            else:
                self.assertAlmostEqual(s['guns']['distance']*.03,18.78*1.15)
                self.assertAlmostEqual(s['guns']['radiusFactor'],.8)
                self.assertAlmostEqual(s['secondaries'][0]['distance']*.03,7.7*1.3)
                self.assertAlmostEqual(s['secondaries'][0]['delay'],1.875)

    def test_takao_engine(self):
        from arena_balance import TAKAO_ENGINE
        sid = 3552491216
        row = _unfitted(True)
        row[3][0].extend([0,0,0,TAKAO_ENGINE])
        ship = native_ship(dict(ships=[(sid,row)],crews=(0,[],({},{}))),sid)
        self.assertEqual(ship['acceleration'],(.2,.2))
        self.assertAlmostEqual(ship['motion'][2],10.63*.8*.7)
        self.assertEqual(ship['armor']['plates']['65597'],320.)
        self.assertEqual(ship['armor']['plates']['65600'],260.)
        self.assertEqual(ship['consumables'][REPAIR]['regenerationHPSpeed'],.02)

    def test_myoko_he_bursts_and_velocity(self):
        import arena_balance as b
        for sid,rounds,speed,delay in [(b.MYOKO_LEAD,2,900.,16.2),(b.ASHIGARA,2,900.,12.),
                                       (b.HAGURO,3,970.,12.),(b.NACHI,3,930.,12.)]:
            d=self.battle(sid)
            item,velocity=d.guns['ammo'][d.ammo][:2]
            self.assertEqual(velocity,speed)
            self.assertEqual(CATALOG['shells'][str(item)]['bulletSpeed'],speed)
            d.cursor[0]=d.bot.position
            self.assertTrue(d.click(True))
            self.assertAlmostEqual(max(d.gun_ready),delay+(rounds-1)*1.5)
            for t,volleys in [(0.,1),(1.49,1),(1.5,2),(2.99,2),(3.,rounds)]:
                d.clock=t
                d.xi.tick()
                self.assertEqual(d.effects.shots['mainHE'],10*volleys,(sid,t))
            self.assertFalse(d.xi.pending)

    def test_myoko_burst_and_roles(self):
        import arena_balance as b
        d=self.battle(b.MYOKO_LEAD)
        self.assertAlmostEqual(d.reload,16.2)
        self.assertEqual(d.guns['ammoSpread'],{'AP':.38,'HE':.95})
        d.handle(32,cell('I',1))
        self.assertAlmostEqual(d.reload,28.35)
        d.clock=30.
        d.cursor[0]=d.bot.position
        self.assertTrue(d.click(True))
        self.assertEqual(len(d.xi.pending),2)
        self.assertAlmostEqual(max(d.gun_ready),61.35)
        d.clock=33.
        d.xi.tick()
        self.assertEqual(d.effects.shots['mainAP'],30)
        self.assertEqual(CATALOG['shells'][str(d.guns['ammo'][1][0])]['bulletRicochetAt'],65.)
        for sid,delay,alpha in [(b.ASHIGARA,68.,3300.),(b.NACHI,72.,3450.),(b.HAGURO,76.,3650.)]:
            d=self.battle(sid)
            self.assertFalse(d.guns.get('apBurst'))
            self.assertEqual(d.torp_reload,delay)
            self.assertEqual(CATALOG['shells'][str(d.guns['ammo'][0][0])]['alphaDamage'],alpha)
            self.assertEqual(SHIPS[sid]['costGold'],35000)
            for tube in d.tubes['launchers']:
                self.assertEqual(max(map(abs,tube['closed'][0])),21.)
        self.assertEqual(b.myoko_plates({46:25,61:100},b.MYOKO_LEAD),{46:32,61:295})

    def test_haruna_repair_field(self):
        from arena_balance import HARUNA
        from test_arena_fleet import fleet_scene
        d=fleet_scene(HARUNA)
        ally=d.fleet.ships[1002]
        enemy=d.fleet.ships[BOT]
        ally.hp=enemy.hp=1000
        ally.driver.position=enemy.driver.position=d.player.position
        self.assertTrue(self.use(d,19))
        self.assertFalse(d.consumables.eclipse())
        self.assertEqual(d.consumables.charges[19],2)
        d.clock=10.
        d.consumables.tick(0.)
        self.assertEqual(ally.hp,1000+int(ally.full*.06))
        self.assertEqual(enemy.hp,1000)
        before=ally.hp
        ally.driver.position=(d.player.position[0]+151.,0.,d.player.position[2])
        d.clock=20.
        d.consumables.tick(10.)
        self.assertEqual(ally.hp,before)
        self.assertFalse(self.use(d,19))
        d=self.battle(3555669712)
        self.assertTrue(self.use(d,19))
        self.assertTrue(d.consumables.eclipse())

    def test_hiei_native_ammo_reload(self):
        d = self.battle(3552523984)
        d.cursor[0] = d.bot.position
        d.click(True)
        self.assertEqual(max(d.gun_ready),18.)
        d.clock = 3.
        d.xi.tick()
        d.handle(32,cell('I',1))
        self.assertEqual(d.reload,25.)
        self.assertEqual(max(d.gun_ready),28.)
        d.clock = 28.
        self.assertTrue(d.click(True))
        self.assertEqual(max(d.gun_ready),53.)
        d.handle(32,cell('I',0))
        self.assertEqual(d.reload,15.)
        self.assertEqual(max(d.gun_ready),43.)

    def test_hiei_damage_control_skill(self):
        import arena_skills
        from port_ships import _unfitted
        sid = 3552523984
        row = _unfitted(True)
        captain = (1,4283606736,'',0,7,[17],sid,0,0,0,0,[0,0,0])
        state = dict(ships=[(sid,row)], crews=(0,[captain],({1:sid},{})))
        ship = native_ship(state,sid)
        self.assertAlmostEqual(ship['consumables'][CONTROL]['reloadTime'],52.5)
        self.assertEqual(SHIPS[sid]['level'],8)
        self.assertEqual(ship['hp'],85000)
        self.assertEqual(ship['guns']['ammoSpread'],{'AP':.1575,'HE':.70})
        for zone,base in zip(ship['aa'],(1.51,2.385,1.584)):
            self.assertAlmostEqual(zone['strength'],base*1.1)
        self.assertEqual(ship['armor']['plates']['196709'],406.)
        self.assertTrue(all(not mm or mm>=32 for mm in ship['armor']['plates'].values()))
        self.assertEqual(ship['systems']['guns'][0]['hp'],22500)
        self.assertEqual(ship['consumables'][REPAIR]['reloadTime'],56.)
        self.assertEqual(ship['consumables'][REPAIR]['numConsumables'],6)
        self.assertEqual(ship['consumables'][CONTROL]['workTime'],15.)
        self.assertEqual(ship['guns']['mainSlots'][0][3],4.)
        self.assertNotIn(SCOUT,ship['consumables'])
        from arena_consumables import RADAR,SHIELD
        from arena_armor import HullArmor
        from arena_balance import NANO_PREMIUM
        self.assertEqual(ship['consumables'][RADAR]['distShip'],550.)
        self.assertEqual(ship['consumables'][RADAR]['numConsumables'],6)
        self.assertEqual(ship['consumables'][SHIELD]['numConsumables'],8)
        self.assertEqual(ship['consumables'][SHIELD]['reloadTime'],24.5)
        armor=HullArmor(ship['armor'])
        self.assertEqual(armor.torpedo_damage(10000,'Bulge',.15),5500)
        self.assertEqual(armor.torpedo_damage(10000,'Bow',.15),10000)
        self.assertEqual(armor.sections['parts']['Cit']['heal'],.5)
        self.assertEqual(armor.sections['parts']['Cas']['heal'],.75)
        captain[5].append(5)
        normal = native_ship(state,sid)['consumables']
        self.assertAlmostEqual(normal[CONTROL]['reloadTime'],31.5)
        self.assertAlmostEqual(normal[CONTROL]['workTime'],20.25)
        row[3][2][0].extend([NANO_PREMIUM,4283604912])
        premium = native_ship(state,sid)['consumables']
        self.assertAlmostEqual(premium[CONTROL]['reloadTime'],25.2)
        self.assertEqual(premium[REPAIR]['reloadTime'],49.)
        self.assertEqual(premium[REPAIR]['numConsumables'],7)
        self.assertEqual(premium[REPAIR]['regenerationHPSpeed'],.02)
        self.assertNotEqual(arena_skills.resolve(dict(paramsId=4293043920,
            learnedSkills=65536,effectiveness=1.))[17].get('hieiCooldown'),.7)

    def test_hiei_radar_and_repair(self):
        from arena_consumables import RADAR
        d=self.battle(3552523984)
        self.assertTrue(self.use(d,RADAR))
        self.assertEqual(d.consumables.ship_search_range(RADAR)*30,16500.)
        self.assertEqual(d.consumables.ready[RADAR],170.)
        d.hp=30000
        d.consumables.recoverable=40000
        self.assertTrue(self.use(d,REPAIR))
        d.clock=20.
        d.consumables.tick(0.)
        self.assertEqual(d.hp,64000)
        d.clock=26.
        d.consumables.tick(20.)
        self.assertEqual(d.hp,70000)
        d.clock=90.
        self.assertEqual(d.consumables.ship_search_range(RADAR),0.)

    def test_duel_bot_repairs_with_fitted_charges_and_keeps_damage_credit(self):
        d = self.battle(HAKURYU)
        d.passive_target = False
        party = d.enemy_repair
        spec = party.spec
        cap = int(d.enemy_full*spec['regenerationHPSpeed']*spec['workTime'])
        use = [select(BOT),self.w.method('Vehicle','consumableUsed',[REPAIR,spec['workTime']]),select()]
        d.score(True,1000)
        self.assertEqual(party.recoverable,500)
        self.assertNotIn(use[1],d.tick(.25))
        d.score(True,500,MAIN,source='flood')
        self.assertEqual(party.recoverable,1000)
        damage = d.enemy_full//2
        d.score(True,damage)
        packets = d.tick(.5)
        index = packets.index(use[1])
        self.assertEqual(packets[index-1:index+2],use)
        self.assertEqual(party.charges,spec['numConsumables']-1)
        before = d.enemy_hp
        packets = d.tick(party.ends)
        self.assertEqual(d.enemy_hp,before+cap)
        self.assertIn(self.w.property('Vehicle','regeneratedHealth',float(cap)),packets)
        self.assertEqual(d.damage,damage+1500)
        d.score(True,2000)
        self.assertNotIn(use[1],d.tick(party.ready-1.))
        self.assertIn(use[1],d.tick(party.ready))

    def test_fleet_repair_updates_each_living_npc_without_crossing_hull_or_stats(self):
        from test_arena_fleet import fleet_scene
        d = fleet_scene()
        ally,enemy = (d.fleet.ships[key] for key in (1002,BOT))
        hit = ally.full//2
        # The passive fixture can be repeatedly hit without triggering Repair Party.
        d.score(False,hit,target=ally.identity,owner=BOT)
        d.tick(3.)
        self.assertEqual(ally.hp,ally.full-hit)
        self.assertEqual(ally.repair.restored,0)
        d.passive_target = False
        for state in d.fleet.ships.values():
            state.next_shot = 10000.
        d.score(False,hit//2,target=ally.identity,owner=BOT)
        d.score(True,hit,target=BOT,owner=PLAYER)
        start = d.tick(4.)
        use = d.w.method('Vehicle','consumableUsed',[REPAIR,ally.repair.spec['workTime']])
        users = {start[index-1]['data'] for index,packet in enumerate(start) if packet==use}
        self.assertEqual(users,{select(ally.identity)['data'],select(enemy.identity)['data']})
        d.score(False,ally.hp,target=ally.identity,owner=BOT)
        enemy_damaged = enemy.hp
        d.tick(6.)
        self.assertEqual(ally.hp,0)
        self.assertEqual(ally.repair.restored,0)
        self.assertGreater(enemy.hp,enemy_damaged)
        self.assertEqual(d.enemy_hp,enemy.hp)
        self.assertEqual(d.stats['restored'],0)
        self.assertEqual(d.fleet.damage[(PLAYER,BOT)]['mainHE'],hit)

    def test_fire_pauses_new_launch_then_resumes_without_resubmitting(self):
        for extinguish in (True,False):
            d = self.battle(HAKURYU)
            self.assertFalse(self.use(d,CONTROL))
            for _ in xrange(4):
                d.score(False,150)
            self.assertTrue(d.air.deck_closed)
            d.air.handle(self.w,ASSIGN_ORDER,order(2,LAUNCH))
            self.assertEqual(d.air.groups[2]['state'],IN_LAUNCH_QUEUE)
            d.tick(3.)
            self.assertEqual(d.air.sorties,0)
            if extinguish:
                self.assertTrue(self.use(d,CONTROL))
                self.assertFalse(self.use(d,CONTROL))
                self.assertEqual(d.consumables.charges[CONTROL],-1)
                d.tick(3.25)
                for _ in xrange(4):
                    d.score(False,100)
                self.assertFalse(d.air.deck_closed)
            else:
                d.tick(18.)
            self.assertEqual(d.air.groups[2]['state'],LAUNCHING)
            self.assertEqual(d.hit_counts['receivedFire'],3 if extinguish else 18)
            self.assertEqual(d.breakdown['receivedFire'],int(d.full*.002)*d.hit_counts['receivedFire'])
            self.assertEqual(d.stats['received'],d.full-d.hp)
            self.assertEqual(d.consumables.burning_until,0.)

    def test_repair_limits_charges_cooldown_and_hull_accounting(self):
        for equipped,charges,delay in (([],3,120.),([0,4283604912],4,80.)):
            d = self.battle(MUSASHI,equipped)
            c = d.consumables
            self.assertEqual(c.charges[REPAIR],charges)
            self.assertFalse(self.use(d,REPAIR))
            d.score(False,30000)
            self.assertTrue(self.use(d,REPAIR))
            self.assertEqual(c.ready[REPAIR],28.+delay)
            self.assertEqual(c.charges[REPAIR],charges-1)
            for i in xrange(1,225):
                d.tick(i*.125)
            self.assertEqual(c.restored,13622)
            self.assertEqual(c.recoverable,15000-13622)
            self.assertFalse(self.use(d,REPAIR))
            d.tick(28.+delay)
            self.assertTrue(self.use(d,REPAIR))
            d.tick(56.+delay)
            self.assertEqual(d.stats['restored'],15000)
            self.assertEqual(d.full-d.hp,d.stats['received']-d.stats['restored'])
            self.assertEqual(c.recoverable,0)
            self.assertEqual(c.charges[REPAIR],charges-2)

    def test_boost_and_defense_expire_on_the_scene_clock(self):
        d = self.battle(SHIMAKAZE)
        base = d.player.maximum
        self.assertTrue(self.use(d,BOOST))
        self.assertAlmostEqual(d.player.maximum,base*1.08)
        self.assertFalse(self.use(d,BOOST))
        d.tick(120.)
        self.assertEqual(d.player.maximum,base)
        self.assertEqual(d.consumables.charges[BOOST],1)
        self.assertFalse(self.use(d,DEFENSE))
        for sid,factor in ((HAKURYU,1.75),(MIDWAY,1.25)):
            d = self.battle(sid)
            d.handle(18,cell())
            self.assertFalse(d.aa)
            enabled = self.use(d,DEFENSE)
            self.assertEqual(enabled[1],self.w.property('Avatar','useATBAandAirDefense',1))
            self.assertEqual(enabled[3],self.w.method('Vehicle','consumableUsed',[DEFENSE,120.]))
            self.assertTrue(d.aa)
            self.assertEqual(d.air.aa_factor,factor)
            d.tick(120.)
            self.assertEqual(d.air.aa_factor,1.)
            d.tick(500.)
            self.assertFalse(self.use(d,DEFENSE))

    def test_reloaders_affect_only_eligible_timers(self):
        d = self.battle(4180588368)
        d.gun_ready[0] = 9.
        d.tick(1.)
        self.assertTrue(self.use(d,RAPID))
        self.assertEqual(d.gun_ready[0],5.)
        self.assertEqual(d.gun_ready[1],0.)
        self.assertEqual(d.consumables.gun_deadline(10.),6.)
        d.tick(14.)
        self.assertEqual(d.consumables.gun_deadline(10.),22.)
        d.tick(16.)
        self.assertEqual(d.consumables.gun_deadline(10.),26.)
        d = self.battle(4065212112)
        self.assertFalse(self.use(d,RELOADER))
        d.tube_ready[0] = 40.
        d.tick(2.)
        packets = self.use(d,RELOADER)
        self.assertEqual(d.tube_ready[0],7.)
        self.assertEqual(packets[1],self.w.method('Vehicle','consumableUsed',[RELOADER,1.]))
        self.assertEqual([m['id'] for m in packets],[25,94,26])
        self.assertFalse(self.use(d,RELOADER))

    def test_surface_catapult_uses_one_slot_and_reactivates_the_model(self):
        for kind,items,icon in ((SCOUT,[],4288085712),(FIGHTER,[0,0,4289896368],4276977360)):
            d = self.battle(MUSASHI,items)
            d.air.patrol_at = 999.  # Uninterrupted recovery is covered separately from losses.
            self.assertFalse(d.air.groups)
            group = d.air.catapult.group
            packets = self.use(d,kind)
            self.assertEqual(group['state'],LAUNCHING)
            self.assertFalse(self.use(d,kind))
            self.assertFalse(self.use(d,FIGHTER if kind==SCOUT else SCOUT))
            added = next(m for m in packets if m['id']==135)
            self.assertEqual(struct.unpack_from('<IBqIBBBBB',raw(added)),
                             (icon,1,(1<<32)|1001,0,1,0,1,1,2))
            self.assertEqual([x[-1] for x in path_nodes(packets[-1])[1]],[2,3,0])
            multiplier = 1.2 if kind==SCOUT else 1.
            self.assertEqual(d.consumables.gun_range(100.),100.*multiplier)
            d.handle(34,cell('f',1.))
            d.handle(35,cell('f',.5))
            for t in range(1,241):
                d.tick(t*.25)
            self.assertEqual(group['state'],FLY)
            self.assertLess(distance(d.player.position,group['pos']),group['radius']+20.)
            self.assertEqual((d.air.sorties,d.stats['airDamage']),(0,0))
            landing = d.tick(d.consumables.ends[kind])
            self.assertEqual(group['state'],LANDING)
            self.assertIn(115,[m['id'] for m in landing])
            self.assertNotIn(83,[m['id'] for m in landing])
            self.assertEqual(d.consumables.gun_range(100.),100.)
            d.tick(d.clock+15.)
            self.assertEqual(group['state'],READY)
            self.assertFalse(self.use(d,kind))
            d.tick(d.consumables.ready[kind])
            ids = [m['id'] for m in self.use(d,kind)]
            self.assertIn(134,ids)
            self.assertNotIn(135,ids)

    def test_surface_fighter_engages_and_scout_loss_ends_effect(self):
        for kind,items in ((SCOUT,[]),(FIGHTER,[0,0,4289896368])):
            d = self.battle(MUSASHI,items)
            d.bot.position = (-30.,0.,125.)
            d._steer_bot = lambda:None
            d.handle(18,cell())
            self.use(d,kind)
            g = d.air.catapult.group
            packets = []
            for t in xrange(1,321):
                packets.extend(d.tick(t*.25))
                if d.air.lost or d.air.down:
                    break
            self.assertFalse(d.air.threat)
            self.assertEqual(d.stats['planesDown'],int(kind==FIGHTER))
            self.assertEqual(d.stats['planesLost'],int(kind==SCOUT))
            self.assertEqual(d.air.down_by_ship,0)
            add = next(m for m in packets if m['id']==135)
            self.assertEqual(struct.unpack_from('<IBq',raw(add)),
                             (d.air.patrol_spec['plane'],1,(1<<32)|2001))
            kills = [struct.unpack('<qBq',raw(m)) for m in packets if m['id']==126]
            if kind==FIGHTER:
                self.assertEqual(kills,[((1<<32)|2001,6,g['plane_id'])])
                self.assertEqual([ord(raw(m)) for m in packets if m['id']==79],[3])
                self.assertIsNone(d.air.patrol)
                self.assertIsNone(g['intercept'])
                self.assertTrue(d.consumables.active(kind))
                self.assertEqual(g['state'],FLY)
            else:
                self.assertEqual(kills,[(g['plane_id'],6,(1<<32)|2001)])
                self.assertEqual(d.air.losses[('Scout','float')],1)
                self.assertFalse(d.consumables.active(kind))
                self.assertEqual(d.consumables.gun_range(100.),100.)
                self.assertIn(self.w.method('Vehicle','onConsumableInterrupted',[kind]),packets)
                self.assertEqual(g['state'],READY)
                self.assertFalse(self.use(d,kind))
                expiry = d.clock+d.consumables.items[kind]['reloadTime']
                self.assertEqual(d.consumables.ready[kind],expiry)
                d.tick(expiry)
                self.assertIn(134,[m['id'] for m in self.use(d,kind)])

    def test_fitted_aura_slots_and_target_cleanup(self):
        for sid in (3763221968,3765384656):
            self.assertEqual(len(self.battle(sid).air.aa_zones[1001]),5)
        for gun,count in ((3559894736,1),(3558846160,2)):
            d = self.battle(4287510224,modules=struct.pack('<II',3558616784,gun))
            self.assertEqual(len(d.air.aa_zones[1001]),count)
        self.assertEqual(self.battle(4293801680).air.aa_zones[1001],[])
        d = self.battle(4277057520)
        d.bot.position = (-30.,0.,180.)
        d._steer_bot = lambda:None
        key = (1<<32)|2001
        tracking = self.w.property('Vehicle','airDefenseTargetId',[key]*3)
        clear = self.w.property('Vehicle','airDefenseTargetId',[0]*3)
        self.assertIn(tracking,d.tick(18.))
        d.tick(18.25)
        self.assertIn(clear,d.handle(18,cell()))
        for step in xrange(1,24):
            d.tick(18.25+step*.25)
        self.assertEqual(d.air.down,0)
        self.assertEqual(d.air.patrol['exposure'],0.)
        d.bot.position = d.player.position
        self.assertTrue(self.use(d,DEFENSE))
        packets = []
        for i in xrange(12):
            packets.extend(d.tick(d.clock+.25))
        self.assertEqual(packets.count(tracking),1)
        self.assertEqual(packets.count(clear),1)
        self.assertLess(packets.index(clear),next(i for i,m in enumerate(packets) if m['id']==112))
        self.assertEqual(d.air.aa_tracking[1001],0)
        self.assertEqual(d.stats['planesDown'],1)
        self.assertEqual(d.hit_counts['planesDownByShip'],1)
        self.assertEqual(d.hit_counts['planesDownByFighter'],0)
        self.assertIsNone(d.air.patrol)

    def test_no_plane_messages_without_the_fitted_hull_and_slot(self):
        seen = unavailable = 0
        for sid,spec in SHIPS.items():
            specs = CATALOG['abilities'].get(str(sid),{})
            for slot,options in enumerate(spec['abilities']):
                for item in options:
                    meta = specs.get(str(item),{})
                    if 'plane' not in meta:
                        continue
                    kind = SCOUT if meta['consumableType']=='scout' else FIGHTER
                    self.assertIn(str(meta['plane']),CATALOG['floatplanes'])
                    for key,module in spec['modules'].items():
                        if module['type']!='_Hull':
                            continue
                        systems = _unfitted(True)[3]
                        systems[2] = ([0]*slot+[item],0)
                        row = (True,0,struct.pack('<I',int(key)),systems)
                        result = fitted(sid,row)
                        if key in CATALOG['catapults'].get(str(sid),{}):
                            self.assertEqual(result[kind]['plane'],meta['plane'])
                            seen += 1
                        else:
                            self.assertNotIn(kind,result)
                            unavailable += 1
        self.assertGreater(seen,400)
        self.assertGreater(unavailable,0)
