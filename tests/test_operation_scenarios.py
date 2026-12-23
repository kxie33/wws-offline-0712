"""Exercise both the real offline queue and mission transitions without a live save."""
import unittest
import test_arena_asymmetric as fixtures
import BattleDefinitions
import port_web
import operations
from scenario_catalog import SCENARIOS, NATIVE_SPACES
from operation_scenarios import CARGO, gap


class Operations(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.Asymmetric('test_newport')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def start(self,key,tier=5):
        port_web.select_asymmetric(key)
        a=self.fixture.launch(tier)
        self.assertEqual(a.phase,'queued',key)
        for i in range(1,int(a.queue_duration*10)):
            a.queue_update(i/10.)
        a.queue_update(a.queue_duration)
        for _ in range(2):
            a.at-=1
            a.tick()
        a.begin()
        self.a,self.m,self.s=a,a.objectives,a.duel.fleet.ships
        self.assertEqual(self.m.mode_key,key)
        return self.m

    def advance(self,t=1):
        ships=self.s.values()
        self.m.deploy_wave(self.m.clock+t,ships)
        return self.m.tick(self.m.clock+t,ships)

    def move(self,k,index):
        self.s[k].driver.position=self.m.route[index]

    def clear(self):
        for k in self.m.groups:
            if not self.s[k].reserve:
                self.s[k].hp=0
        self.advance()

    def all_waves(self):
        while self.m.wave+1<len(self.m.op.waves):
            self.advance(self.m.due-self.m.clock)
            self.assertIsNone(self.m.outcome)

    def hold(self):
        self.move(1001,self.m.stage)
        for _ in range(15):
            self.advance(2)

    def test_catalog_and_rotation(self):
        maps,settings=BattleDefinitions.dock_maps()
        self.assertEqual(len(maps),len(set(maps)))
        for op in SCENARIOS:
            self.assertIn('spaces/'+op.KEY,maps)
            self.assertLessEqual(op.ENEMIES,24)
            self.assertIn(op.mode,port_web.MODES)
            self.assertEqual(operations.select(op.mode,11).KEY,op.KEY)
        for mode in BattleDefinitions.RANDOM_MODES.values():
            self.assertFalse(set(NATIVE_SPACES).intersection(BattleDefinitions.random_map_options(mode)))

    def test_real_rosters_routes_guns_and_reserves(self):
        for op in SCENARIOS:
            m=self.start(op.mode)
            self.assertEqual(len(self.s),op.ENEMIES+9)
            self.assertEqual(self.a.duration,op.DURATION)
            self.assertEqual(m.wave,0)
            for p in op.route:
                self.assertTrue(self.a.terrain.water(p,16.),(op.mode,p))
            for k,s in self.s.items():
                self.assertTrue(self.a.terrain.water(s.position,16.),(op.mode,k))
                self.assertTrue(all(gap(s.position,u.position)>36. for u in self.s.values() if s!=u))
                self.assertEqual(s.reserve,m.groups.get(k,0)>0)
            list(self.a.duel.prepare_initial_routes())
            self.a.duel.tick(1.)
            m.tick(1.,self.s.values())
            self.assertIsNone(m.outcome)
            self.assertTrue(m.native_state()['interactiveZones'])
            if op.mode=='swarm':
                self.assertLess(self.s[2001].hp,self.s[2001].full)
            self.all_waves()
            self.assertFalse(any(s.reserve for s in self.s.values()))
            for s in self.s.values():
                if s.identity!=1001:
                    self.a.duel._npc(s,.1)
            self.advance(m.duration)
            self.assertEqual(m.outcome,'loss')

    def test_intervals_and_release(self):
        m=self.start('aegis',1)
        self.assertTrue(m.stopped(self.s[1009]))
        self.assertNotIn(self.s[1009],self.a.duel.fleet.hostiles(2001))
        self.clear()
        self.assertEqual(m.due,85.)
        self.assertIn('in 25s',self.advance(59)[0]['text'])
        self.advance(25)
        self.clear()
        self.assertEqual(m.stage,1)
        self.assertFalse(m.stopped(self.s[1009]))
        self.advance()
        self.assertIn(self.s[1009],self.a.duel.fleet.hostiles(2010))
        self.move(1009,1)
        self.advance()
        self.assertEqual(m.outcome,'win')
        self.assertTrue(m.remaining)
        m=self.start('narai')
        self.advance(m.due)
        due=m.due
        self.advance(due-m.clock-20)
        self.assertGreater(m.due,due)
        self.move(1007,0)
        self.all_waves()
        self.move(1007,1)
        self.advance()
        self.assertIsNone(m.outcome)
        self.clear()
        self.assertEqual(m.outcome,'win')

    def test_convoy_rendezvous_and_loss(self):
        m=self.start('arctic')
        self.move(1001,0)
        self.advance()
        self.assertEqual(m.collected,{1009})
        self.assertTrue(m.stopped(self.s[1007]))
        self.move(1001,1)
        self.advance()
        self.move(1009,2)
        self.advance()
        self.assertEqual(m.outcome,'win')
        m=self.start('aegis')
        for k in CARGO:
            self.s[k].hp=0
        self.advance()
        self.assertEqual(m.outcome,'loss')

    def test_vip_and_repair(self):
        m=self.start('hermes')
        self.move(1009,0)
        self.advance()
        self.advance(49)
        self.assertTrue(m.stopped(self.s[1009]))
        self.s[1009].hp-=1000
        old=self.s[1009].hp
        list(m.support(self.a.duel.fleet,1.))
        self.assertGreater(self.s[1009].hp,old)
        self.advance()
        self.assertFalse(m.stopped(self.s[1009]))
        self.move(1009,1)
        self.advance()
        self.assertIsNone(m.outcome)
        while m.wave+1<len(m.op.waves):
            self.advance(m.due-m.clock)
        self.advance()
        self.assertEqual(m.outcome,'win')
        for mode in ('hive','hermes','pacific'):
            m=self.start(mode)
            self.s[1009].hp=0
            self.advance()
            self.assertEqual(m.outcome,'loss')

    def test_islands_and_beach(self):
        for mode in ('swarm','pacific','cherry'):
            m=self.start(mode)
            self.all_waves()
            self.clear()
            self.assertIsNone(m.outcome)
            for i in range(m.stage,len(m.route)):
                self.assertEqual(m.stage,i)
                self.hold()
            self.assertEqual(m.outcome,'win',mode)
        m=self.start('cherry')
        self.move(2001,0)
        for _ in range(15):
            self.advance(2)
        self.assertEqual(m.outcome,'loss')

    def test_express(self):
        m=self.start('tokyo')
        self.move(2001,0)
        self.move(2002,0)
        self.advance()
        self.assertEqual(len(m.escaped),2)
        self.advance(m.due)
        self.move(m.leaders[1],0)
        self.advance()
        self.assertEqual(m.outcome,'loss')
        m=self.start('tokyo')
        self.all_waves()
        for k in list(m.runners)+[m.leaders[-1]]:
            self.s[k].hp=0
        self.advance()
        self.assertEqual(m.outcome,'win')

    def test_early_trials_and_dual_defense(self):
        for tier in (2,4,11):
            m=self.start('trial',tier)
            self.all_waves()
            self.clear()
            if tier==4:
                self.assertIsNone(m.outcome)
                self.assertTrue(m.wreck)
                self.hold()
            self.assertEqual(m.outcome,'win')
        m=self.start('hive')
        self.move(1007,0)
        self.move(1009,1)
        self.all_waves()
        self.assertEqual(m.occupied,{0,1})
        self.clear()
        self.assertEqual(m.outcome,'win')
