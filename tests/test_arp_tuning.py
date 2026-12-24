import os
import unittest
import xml.etree.ElementTree as ET
from arena_balance import hiei_plates
from arena_duel import npc_ammo
from port_ships import SHIPS, HIEI, REBUILD, REBUILD_PREMIUM


class ArpTuning(unittest.TestCase):
    def test_independent_dock_module_trees(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..',
                            'client_mods', '0.7.12.0', 'gui', 'lobby', 'moduletree')
        for sid in (3560912592, 3559864016, 3542005456):
            ship = SHIPS[sid]
            tree = ET.parse(os.path.join(root, ship['index']+'.xml')).getroot()
            self.assertEqual(tree.tag, 'module_tree')
            self.assertEqual(list(tree.find('arrows')), [])
            self.assertEqual(list(tree.find('ships')), [])
            types = ['_Artillery', '_Hull', '_Suo', '_Engine']
            if sid == 3542005456:
                types.insert(2, '_Torpedoes')
            modules = list(ship['modules'].values())
            self.assertEqual(len(modules), len(types))
            names = {m['type']: m['name'] for m in modules}
            self.assertEqual([m.attrib for m in tree.find('modules')],
                             [dict(name=names[k], x=str(i), y='0') for i,k in enumerate(types)])

    def cruiser(self,sid,cap,skills,mods=(),items=()):
        from port_ships import _unfitted
        from port_arena import native_ship
        row = _unfitted(True)
        row[3][0].extend(mods)
        row[3][2][0].extend(items)
        captain = (1,cap,'',0,20,skills,sid,0,0,0,0,[0,0,0])
        return native_ship(dict(ships=[(sid,row)],crews=(0,[captain],({1:sid},{}))),sid)

    def test_kongo_ap_uses_firing_hull_and_real_belt_crossings(self):
        from arena_balance import KONGO
        from arena_effects import Effects,PLAYER,CATALOG
        from arena_codec import ArenaCodec
        from arena_collision import HullCollider
        from arena_duel import Driver
        from arena_armor import HullArmor
        from arena_ballistics import ShellPath,solve_shell
        base=CATALOG['shells']['3349136080']
        original=dict(base)
        for sid in list(KONGO)+[HIEI]:
            ship=self.cruiser(sid,0,[])
            driver=Driver(ship['motion'],(-500.,0.,0.),0.,PLAYER)
            driver.collider=HullCollider(driver,ship,0)
            effects=Effects(ArenaCodec())
            effects.armored=True
            effects.shells(0.,driver,(0.,0.,0.),ship['guns'],1,[0],10200)
            event=effects.pending[0]
            ap=event['boosted']
            flagship=sid==3555669712
            self.assertAlmostEqual(ap['bulletKrupp']/base['bulletKrupp'],1.58 if flagship else 1.38)
            self.assertEqual(base,original)
            self.assertEqual(ap['alphaDamage'],11200 if flagship else 10200)
            self.assertEqual(ap['bulletSpeed'],4650.)
            self.assertEqual((ap['bulletDetonator'],ap.get('citadelDelayMetres')),
                             (.004,None) if sid==HIEI else (.006,2.5))
            target=self.cruiser(4181669680 if flagship else 4182718256,0,[])
            other=Driver(target['motion'],(0.,0.,0.),0.,12)
            other.armor=HullArmor(target['armor'])
            for km in (5,10,15):
                dist=km/.03
                traj=solve_shell(ap,dist,1.3,.08)
                path=ShellPath((-dist,1.3,0.),(0.,.08,0.),dist,traj.pitch,traj,traj.seconds,0.)
                event['flight']=path
                other.position=(0.,0.,0.)
                _,hits=other.armor.flight_contact(path,dist-3,dist,lambda t:(other.position,0.),False)
                self.assertGreaterEqual(hits[0]['plate'],300.)
                result=effects._shell_contact(event,traj.seconds,other,(dist-3,dist))[3]
                self.assertEqual(result['kind'],'penetration' if sid==HIEI else 'citadel')
                self.assertEqual(result['terminal'][1]<0.,sid!=HIEI)
                other.position=(0.,0.,50.)
                self.assertIsNone(effects._shell_contact(event,traj.seconds,other,(dist-3,dist)))

    def test_maya_batteries(self):
        from arena_balance import MAYA,MAYA_CAPTAIN,MAYA_CONTROL
        from arena_consumables import DEFENSE
        stock = self.cruiser(MAYA,MAYA_CAPTAIN,[],items=[0,4290944944])
        self.assertEqual(stock['consumables'][DEFENSE]['reloadTime'],60.)
        self.assertEqual(stock['consumables'][DEFENSE]['numConsumables'],3)
        for z,r,p in zip(stock['aa'],(167,103),(.404,.504)):
            self.assertAlmostEqual(z['range'],r*1.35)
            self.assertAlmostEqual(z['strength'],p*1.15*1.30)
        v = self.cruiser(MAYA,MAYA_CAPTAIN,[1,9,17],[0,4218605488,4217556912,0,0,MAYA_CONTROL])
        self.assertEqual(v['consumables'][DEFENSE]['reloadTime'],42.)
        self.assertEqual(v['consumables'][DEFENSE]['numConsumables'],6)
        self.assertAlmostEqual(v['guns']['radiusFactor'],.86*.8)
        self.assertAlmostEqual(v['guns']['mainSlots'][0][3],9.3)
        self.assertAlmostEqual(v['guns']['reloadFactor'],.85)
        self.assertAlmostEqual(v['componentFactors']['burnProb'],.7)
        for g in v['secondaries']:
            self.assertAlmostEqual(g['radiusFactor'],.5*.9*.75)
            self.assertAlmostEqual(g['sigmaFactor']*g['dispersion'][0]['sigma'],2.1)
            self.assertAlmostEqual(g['distance']*.03,7.7*1.3*1.075*1.3)
            self.assertAlmostEqual(g['delay'],1.5)
        ordinary = self.cruiser(MAYA,0,[9,17])
        self.assertEqual(ordinary['consumables'][DEFENSE]['numConsumables'],5)
        self.assertAlmostEqual(ordinary['secondaries'][0]['radiusFactor'],.5)

    def test_arp_lookout(self):
        from arena_balance import MAYA,TAKAO,MAYA_DRIVE,MAYA_LOOKOUT,TAKAO_LOOKOUT
        base=self.cruiser(MAYA,0,[])
        maya=self.cruiser(MAYA,0,[],[0,0,0,MAYA_DRIVE,MAYA_LOOKOUT])
        self.assertEqual(maya['acceleration'],(.5,.5))
        self.assertAlmostEqual(maya['motion'][2],base['motion'][2]*.7)
        self.assertEqual(maya['vision'],(1.3,1.75))
        self.assertTrue(maya['aa'])
        for a,b in zip(maya['aa'],base['aa']):
            self.assertAlmostEqual(a['strength'],1.2*b['strength'])
        takao=self.cruiser(TAKAO,0,[],[0]*5+[TAKAO_LOOKOUT])
        guns=takao['guns']
        self.assertEqual(guns['delay'],10.5)
        self.assertAlmostEqual(guns['delay']*guns['apReloadRatio'],19.5)
        self.assertAlmostEqual(takao['tubes']['launchers'][0]['arcs'][0],3.84)
        self.assertEqual(self.cruiser(TAKAO,0,[])['tubes']['launchers'][0]['arcs'],[4.8,16.])

    def test_takao_specialist(self):
        from arena_balance import TAKAO,TAKAO_CAPTAIN,TAKAO_STEALTH
        from arena_effects import CATALOG
        v = self.cruiser(TAKAO,TAKAO_CAPTAIN,[4,7,12,13,17,23,24],[0,4216508336,4215459760,0,TAKAO_STEALTH])
        self.assertAlmostEqual(v['visibility']['ship'],11.88*.70*.8)
        self.assertAlmostEqual(v['vision'][0],1.6)
        self.assertAlmostEqual(v['consumables'][2]['reloadTime'],180*.8*.85)
        self.assertEqual(v['skills'][23]['timeStep'],.4)
        bank = v['tubes']
        self.assertAlmostEqual(bank['delay']*bank['reloadFactor'],39.39)
        self.assertEqual(bank['ammo'][0][1:3],[98.5,562.5])
        self.assertEqual(CATALOG['torpedoVisibility'][str(bank['ammo'][0][0])],.8)
        self.assertEqual(bank['launchers'][0]['ammo']['damage'],22118)
        self.assertEqual(bank['launchers'][0]['yawSpeed'],56.25)
        other = self.cruiser(TAKAO,TAKAO_CAPTAIN,[18])
        self.assertEqual(other['skills'][18]['critProbCoefficient'],.35)
        self.assertEqual(other['tubes']['launchers'][0]['ammo']['damage'],19233)

    def test_cruiser_protection(self):
        from arena_balance import MAYA,TAKAO
        from arena_modules import Modules, MAIN_GUN
        for sid,belt,internal in [(MAYA,350,300),(TAKAO,320,260)]:
            ship = self.cruiser(sid,0,[])
            for k,v in ship['armor']['plates'].items():
                mat = int(k)&65535
                if v and mat in (61,64,59,65,89,90):
                    self.assertEqual(v,belt if mat==61 else 32 if mat in (89,90) else internal)
            driver = type('Driver',(object,),dict(identity=12))()
            modules = Modules(ship,driver)
            gun = ship['systems']['guns'][0]
            self.assertEqual(gun['armorMM'],320.)
            box = gun['boxes'][0]
            start = tuple((a+b)/2 for a,b in zip(box[:3],box[3:]))
            hit = dict(entry=start,target=12,damage=500,kind='penetration',
                       moduleShell=dict(ammoType='HE',alphaPiercingHE=50.))
            modules.parts = [(MAIN_GUN,dict(gun,chance=(0.,0.)))]
            modules.contact(None,0.,hit)
            self.assertNotIn(MAIN_GUN,modules.health)
            hit['moduleShell']['alphaPiercingHE'] = 321.
            modules.contact(None,0.,hit)
            self.assertIn(MAIN_GUN,modules.health)

    def test_arp_upgrade_prices_and_purchase(self):
        from arena_balance import ARP_MODS
        from port_items import ITEMS, equip_mod
        stock = [125000,250000,500000,1000000,2000000,3000000]
        self.assertEqual(len(ARP_MODS),35)
        for key,(_,slot,_,price,_) in ARP_MODS.items():
            expected = stock[min(slot,5)]*13//10
            self.assertEqual(price,expected)
            self.assertEqual(ITEMS[key]['costCR'],expected)
            ship = next(v for v in SHIPS.values() if v['name']==ITEMS[key]['ships'][0])
            state = dict(wallet=dict(credits=expected),storage={})
            slots = []
            equip_mod(state,'BuyAndInstallModernization',
                      dict(slot=slot,modernizationID=key,currency='CR'),ship,slots)
            self.assertEqual(slots[slot],key)
            self.assertEqual(state['wallet']['credits'],0)

    def test_arp_yamato_and_musashi_ap_damage_and_fuse(self):
        import arena_balance as b
        from arena_effects import CATALOG
        stock=CATALOG['shells']['4277125840']
        self.assertEqual(stock['alphaDamage'],14800.)
        self.assertEqual(stock['bulletDetonator'],.033)
        for sid in (b.YAMATO,b.MUSASHI):
            guns=self.cruiser(sid,0,[])['guns']
            ap=CATALOG['shells'][str(guns['ammo'][guns['ammoTypes'].index('AP')][0])]
            self.assertEqual(ap['alphaDamage'],15800.)
            self.assertAlmostEqual(ap['bulletKrupp'],stock['bulletKrupp']*1.3/6.**1.38)
            self.assertEqual((ap['bulletSpeed'],ap['bulletDetonator'],ap['citadelDelayMetres']),
                             (4680.,.0055,3.))
            he=CATALOG['shells'][str(guns['ammo'][guns['ammoTypes'].index('HE')][0])]
            self.assertEqual(he['alphaDamage'],CATALOG['shells']['4276077264']['alphaDamage'])

    def test_yamato_specialist_and_batteries(self):
        import port_arena, port_ships, arena_effects
        def ship(sid, learned):
            crew = [1,3855787728,0,0,19,learned,sid,0,0,0]
            return port_arena.native_ship(dict(ships=[(sid,port_ships._unfitted(True))],
                crews=(0,[crew],({1:sid},[]))),sid)
        base = ship(4276041424,[])
        y = ship(3560912592,[3,5,17])
        self.assertAlmostEqual(y['guns']['mainSlots'][0][3],5.365)
        self.assertEqual(y['guns']['ammo'][0][1],920.)
        self.assertEqual(y['guns']['dispersion'][0]['sigma'],2.3)
        c = y['consumables']
        self.assertAlmostEqual(c[0]['reloadTime'],31.5)
        self.assertAlmostEqual(c[0]['workTime'],20.25)
        self.assertEqual(c[20]['numConsumables'],9)
        self.assertAlmostEqual(c[20]['reloadTime'],24.5)
        self.assertEqual(c[20]['workTime'],30.)
        self.assertAlmostEqual(c[9]['reloadTime'],42.)
        self.assertEqual(y['motion'][0],34.)
        self.assertTrue(y['armor']['fullTorpedoBelt'])
        self.assertEqual(y['armor']['torpedoReduction'],.85)
        self.assertEqual(y['guns']['shipTier'],10)
        for sid in (3542005456,3552491216):
            self.assertEqual(ship(sid,[])['armor']['torpedoReduction'],.6)
        for src,zone in zip(base['aa'],y['aa']):
            self.assertAlmostEqual(zone['range'],src['range']*1.3)
            self.assertAlmostEqual(zone['strength'],src['strength']*1.4)
        self.assertEqual(len(y['secondaries']),14)
        for src,gun in zip(base['secondaries'],y['secondaries']):
            large = src['barrels']==3
            shell = arena_effects.CATALOG['shells'][str(gun['ammo'][0][0])]
            self.assertAlmostEqual(gun['delay'],3. if large else src['delay']*.7)
            self.assertEqual(gun['radiusFactor'],.2 if large else .4)
            self.assertAlmostEqual(gun['distance']*30.,14246. if large else 7200.)
            self.assertEqual(shell['alphaPiercingHE'],60. if large else 50.)
            if large:
                self.assertEqual(gun['dispersion'][0]['sigma'],2.1)
                self.assertEqual(gun['ammo'][0][1],960.)

    def test_store(self):
        self.assertEqual([SHIPS[k]['costGold'] for k in (HIEI,3552491216,3542005456)],
                         [50000,0,0])
        self.assertEqual(SHIPS[HIEI]['abilities'][1],[REBUILD,REBUILD_PREMIUM])

    def test_plates(self):
        self.assertEqual(hiei_plates({46:76,91:76,56:152,64:120,65:127,57:38,89:16,
                                     65536+57:110,59:203,62:0,67:76}),
                         {46:150,91:150,56:334,64:280,65:200,57:80,89:38,
                          65536+57:220,59:203,62:0,67:200})

    def test_heavy(self):
        guns = dict(ammoTypes=['HE','AP'],ammo=[None,[4293903056]])
        for target,gap,other,result in [('Cruiser',300,False,1),('Destroyer',300,True,1),
                                        ('Destroyer',150,True,0),('Destroyer',300,False,0)]:
            self.assertEqual(npc_ammo(guns,target,0.,0.,.8,'Battleship',gap,None,other),result)

    def test_destroyer(self):
        guns = dict(ammoTypes=['HE','AP'],ammo=[None,[4275028176]])
        for mm,angle,result in [(400,1.57,0),(25,1.57,1),(25,0.,0)]:
            self.assertEqual(npc_ammo(guns,'Cruiser',angle,0.,0.,'Destroyer',200.,
                                      dict(plates={'56':mm})),result)
