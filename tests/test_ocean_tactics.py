"""Ocean only, using disposable profiles. No native client or real player save."""
import random
import unittest
import test_arena_asymmetric as fixtures
import port_web,port_store,port_division
from ocean_tactics import Pilot,KM,ROLES,assign


class OceanTactics(unittest.TestCase):
    def setUp(self):
        f=self.fixture=fixtures.Asymmetric('test_newport')
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.recruit_time=100.
        with f.db as db:
            state=port_store.read(db)
            state['wallet']['coal']=50000
            port_store.save(db,state)
        self.post(action='create',name='Pacific',tag='QA')

    def post(self,**kw):
        with self.fixture.db as db:
            state=port_store.read(db)
            port_division.apply(state,{k:[str(x)] for k,x in kw.items()},now=self.recruit_time)
            port_store.save(db,state)
        return state['localClan'].get('officers',[])

    def recruit(self,kind,role,name):
        self.recruit_time+=5
        self.post(action='refresh',level=8,kind=kind)
        candidate=port_store.read(self.fixture.db)['localClan']['recruitment']['rows'][0]
        return self.post(action='recruit',uid=candidate['uid'],callsign=name,role=role)[-1]['uid']

    def battle(self,mode='annihilation'):
        port_web.select_asymmetric(mode)
        a=self.fixture.launch(9)
        a.begin()
        return a

    def test_division_respects_reserves_and_records_once(self):
        first=self.recruit('Destroyer','rush','Keel')
        second=self.recruit('Battleship','sniper','Vega')
        third=self.recruit('Cruiser','hunter','Lyra')
        for uid in (first,second):
            self.post(action='deploy',uid=uid)
        second_ship=port_store.read(self.fixture.db)['localClan']['officers'][1]['sid']
        self.assertRaises(ValueError,self.post,action='release',uid=first,confirm='yes')
        a=self.battle()
        d=a.duel
        ships=d.fleet.ships
        self.assertEqual(len(d.fleet.living(0)),9)
        self.assertEqual(ships[1003].name,':AI_Keel:')
        self.assertEqual(ships[1003].ocean.role,'rush')
        self.assertEqual(ships[1006].ocean.role,'sniper')
        self.assertEqual(ships[1006].ship['sid'],second_ship)
        self.assertIsNone(ships[1001].ocean)
        self.assertIsNone(ships[1008].ocean)
        self.post(action='reserve',uid=first)
        self.post(action='deploy',uid=third)
        self.assertEqual(ships[1003].ocean.role,'rush')
        d.fleet.apply(1003,2001,999999,'main','test')
        a.phase='running'
        a.battle_started=a.clock()-120.
        a.settle('win')
        a.report=None
        a.settle('win')
        self.assertTrue(a.report['duplicate'])
        crew=port_store.read(self.fixture.db)['localClan']['officers']
        self.assertEqual([o['battles'] for o in crew],[1,1,0])
        self.assertEqual(crew[0]['damage'],ships[2001].full)
        self.assertEqual(crew[0]['kills'],1)
        self.assertEqual(crew[0]['wins'],1)
        later=self.battle('newport')
        self.assertEqual({e['name'] for e in later.extras if e['id'] in later.objectives.division},
                         {':AI_Vega:',':AI_Lyra:'})
        self.assertFalse(any(k in later.objectives.division for k in (1008,1009)))

    def test_share_only_from_deployed_clan_ship_once(self):
        uid=self.recruit('Destroyer','rush','Keel')
        self.post(action='deploy',uid=uid)
        with self.fixture.db as db:
            state=port_store.read(db)
            state['battleEconomy']=dict(enabled=True)
            port_store.save(db,state)
        a=self.battle('summit_annihilation')
        a.duel.fleet.apply(1003,2001,8000,'main','test')
        a.duel.fleet.apply(1001,2002,9000,'main','test')
        a.duel.damage=1000
        a.phase='running'
        a.battle_started=a.clock()-120.
        a.settle('win')
        self.assertEqual(a.report['divisionCredits'],1000)
        self.assertEqual(a.report['damage'],1000)
        self.assertTrue(a.report['firstClear'])
        saved=port_store.read(self.fixture.db)
        self.assertEqual(saved['arenaHistory'][0]['divisionCredits'],1000)
        self.assertEqual(saved['localClan']['officers'][0]['damage'],8000)
        a.report=None
        a.settle('win')
        self.assertTrue(a.report['duplicate'])
        self.assertEqual(port_store.read(self.fixture.db)['wallet'],saved['wallet'])

    def test_stable_orders_and_variety(self):
        a=self.battle()
        d=a.duel
        group=d.fleet.living(1)
        original=[s.ocean for s in group]
        for i in range(1,9):
            d.tick(i*.5)
        self.assertEqual(original,[s.ocean for s in group])
        seen=set()
        for seed in range(100):
            assign(group,random.Random(seed))
            roles=[s.ocean.role for s in group]
            self.assertGreaterEqual(roles.count('balanced'),2)
            self.assertLessEqual(roles.count('push')+roles.count('rush'),2)
            self.assertLessEqual(roles.count('sniper'),1)
            for s in group:
                self.assertIn(s.ocean.role,ROLES[s.ship['species']])
                seen.add(s.ocean.role)
        self.assertEqual(seen,set(role for row in ROLES.values() for role in row))

    def test_recruited_escort_covers_player_then_falls_back(self):
        uid=self.recruit('Cruiser','escort','Lyra')
        self.post(action='deploy',uid=uid)
        fleet=self.battle().duel.fleet
        escort=fleet.ships[1003]
        station=(0.,0.,0.)
        self.assertTrue(escort.ocean.helm(0.,escort,None,[],fleet,station))
        self.assertEqual(escort.ocean.partner,1001)
        fleet.ships[1001].hp=0
        self.assertTrue(escort.ocean.helm(5.,escort,None,[],fleet,station))
        self.assertEqual(escort.ocean.partner,1002)

    def test_rush_is_conditional_and_hunter_uses_visible_contacts(self):
        a=self.battle()
        fleet=a.duel.fleet
        s=fleet.ships[1005]
        s.driver.position=(0.,0.,0.)
        other,dd=fleet.ships[2001],fleet.ships[2005]
        other.driver.position=(0.,0.,5.*KM)
        dd.driver.position=(0.,0.,6.*KM)
        rush=Pilot('rush',s)
        def order(t):
            return rush.helm(t,s,other,[other],fleet,(0.,0.,0.))
        self.assertEqual(order(1.)[1],.96)
        s.hp=s.full*.2
        other.driver.position=(0.,0.,3.*KM)
        self.assertLess(order(2.)[0][2],0.)
        s.hp=s.full
        other.driver.position=(0.,0.,5.*KM)
        self.assertIsNone(order(40.))
        hunter=Pilot('hunter',fleet.ships[1004])
        self.assertIs(hunter.target(1.,s,[other,dd],other),dd)
        self.assertIs(hunter.target(2.,s,[other],other),other)
        self.assertIsNone(hunter.target(3.,s,[],None))

    def test_headquarters_and_bad_orders(self):
        self.assertRaises(ValueError,self.recruit,'Battleship','scout','Cross')
        self.assertRaises(ValueError,self.recruit,'Cruiser','kite','<name>')
        self.recruit('Cruiser','escort','First')
        self.assertRaises(ValueError,self.recruit,'Destroyer','rush','FIRST')
        state=port_store.read(self.fixture.db)
        clan=state['localClan']
        clan['officers']*=29
        kw=dict(action=['recruit'],uid=[clan['recruitment']['rows'][0]['uid']],callsign=['New'])
        self.assertRaises(ValueError,port_division.apply,state,kw)
        clan['base']['headquarters']=1
        port_division.apply(state,kw)
        self.assertEqual(len(clan['officers']),30)
