"""Exercise both the real offline queue and mission transitions without a live save."""
import unittest
import struct
import test_arena_asymmetric as fixtures
import BattleDefinitions
import port_web
import operations
from scenario_catalog import SCENARIOS, NATIVE_SPACES
from operation_scenarios import CARGO, gap
from operation_tiers import split, FleetDraw, BY_KEY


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
        if hasattr(self.m,'mode_key'):
            self.assertEqual(self.m.mode_key,split(key)[1])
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

    def test_whale_harbor_screen_keeps_smoke_without_changing_the_other_destroyers(self):
        from arena_consumables import SMOKE,fitted
        from port_ships import _unfitted
        band=BY_KEY['veteran']._replace(levels=(8,))
        draw=FleetDraw(band,'whale')
        keys=draw.pools['Destroyer',8]
        smoke=[k for k in keys if SMOKE in fitted(k,_unfitted(True))]
        dry=[k for k in keys if k not in smoke]
        self.assertTrue(smoke)
        if not dry:
            self.skipTest('No smoke-less Tier VIII destroyers in this catalog')
        draw.bags[1,'Destroyer',8]=[smoke[0],dry[0]]
        self.assertEqual(draw.replacement('GD104',1,2001),smoke[0])
        self.assertEqual(draw.replacement('GD105',1,2008),dry[0])
        self.assertEqual(draw.counts,[0,2])

    def test_whale_channel_waves_and_extraction(self):
        import port_store
        m=self.start('whale',8)
        ships=self.s.values()
        self.assertNotIn(1008,self.s)
        self.assertEqual(len(ships),33)
        self.assertEqual(list(m.support(self.a.duel.fleet,1.)),[])
        m.deploy_wave(1.,ships)
        m.tick(1.,ships)
        self.assertIsNotNone(self.s[2001].smoke_ai)
        for t in (21.,41.,61.):
            self.assertEqual(m.tick(t,ships),[])
        m.deploy_wave(181.,ships)
        m.tick(181.,ships)
        for key in (2005,2006):
            ship=self.s[key]
            self.assertFalse(ship.reserve)
            self.a.duel._navigate(ship,None,[])
            self.assertAlmostEqual(ship.driver.throttle,.5)
            ship.driver.position=m.npc_goal(ship)
            self.a.duel.clock+=10.
            self.a.duel._navigate(ship,None,[])
            self.assertEqual(ship.driver.throttle,0.)
        for key in range(2001,2007):
            self.s[key].hp=0
        self.s[1001].driver.position=m.op.goal
        m.tick(200.,ships)
        self.assertTrue(m.returning)
        def markers():
            zones={z['name'] for z in m.native_state()['interactiveZones']}
            self.assertNotIn('newport_repair',zones)
            return {key for key in zones if key.startswith('whale_')}
        self.assertEqual(markers(),{'whale_pass','whale_exit'})
        self.assertEqual(m.exit.radius,100.)
        self.assertEqual(m.exit.position,operations.WHALE_EXIT[::2])
        m.deploy_wave(201.,ships)
        self.assertTrue(self.s[2007].reserve)
        m.deploy_wave(246.,ships)
        for key in operations.NORTH_GUARDS:
            ship=self.s[key]
            self.assertTrue(ship.ship['anchored'])
            self.assertFalse(ship.reserve)
            self.assertGreater(ship.position[2],500.)
        self.assertTrue(self.s[2013].reserve)
        m.deploy_wave(286.,ships)
        for key in operations.NE_SCREEN:
            ship=self.s[key]
            self.assertFalse(ship.reserve)
            self.assertGreater(min(ship.position[::2]),300.)
            self.assertFalse(ship.ship.get('anchored'))
        self.s[1001].driver.position=operations.NORTH_PASS
        m.tick(287.,ships)
        self.assertEqual(markers(),{'whale_exit'})
        for p in (m.op.start,(-330.,0.,470.)):
            self.s[1001].driver.position=p
            m.tick(288.,ships)
            self.assertIsNone(m.outcome)
        self.s[1001].driver.position=operations.WHALE_EXIT
        m.tick(289.,ships)
        self.assertEqual(m.outcome,'win')
        self.a.battle_started=self.a.clock()-289.
        self.a.settle(m.outcome)
        state=port_store.read(self.a.db)
        self.assertEqual(state['arenaTasks']['progress']['offline_ops'],1)
        self.assertIn(261,[row.get('resourceId') for row in self.a.deltas])

    def test_high_refresh_whale_uses_three_samples_per_native_tick(self):
        import port_arena
        self.addCleanup(setattr,port_arena,'SIMULATION_HZ',port_arena.SIMULATION_HZ)
        port_arena.SIMULATION_HZ=63
        self.start('whale',8)
        a=self.a
        self.assertAlmostEqual(a.duel.step_interval,1./21)
        now=[100.]
        a.clock=lambda:now[0]
        a.at=0.
        a.tick()
        self.assertEqual(a.phase,'running')
        updates=[]
        for i in range(1,64):
            now[0]=a.at+i/63.+.00001
            before=a.duel.clock
            frame=a.tick()
            if a.duel.clock>before:
                self.assertTrue(frame['transient'])
                self.assertEqual(frame['motionTimeUs'], int(round(i*1000000./63)))
                updates.append(i)
        self.assertEqual(updates,range(3,64,3))
        # Resume on the current deadline without replaying missed frames.
        now[0]=a.at+1.36
        resumed=a.tick()
        self.assertTrue(resumed['transient'])
        self.assertEqual(resumed['motionTimeUs'], 1333333)
        self.assertAlmostEqual(a.duel.clock,28./21)
        self.assertFalse(a.tick())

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

    def test_tier_rosters_and_stations(self):
        import port_ships, operation_center
        for key,(band,mode) in sorted(operation_center.CHOICES.items()):
            # Select a player outside the bracket so a fallback to the player tier fails.
            self.start(key,11 if band.key=='coast' else 1)
            self.assertEqual(self.a.battle_mode,key)
            self.assertEqual(self.m.supply.band,band)
            self.assertEqual(len(self.m.supply.points),2,key)
            for p in self.m.supply.points:
                if self.a.terrain:
                    self.assertTrue(self.a.terrain.water(p,20.),(key,p))
            self.assertIn('operation_supply_0',[z['name'] for z in self.m.native_state()['interactiveZones']])
            supers=[0,0]
            for k,s in self.s.items():
                if k in (1001,1008) or s.ship.get('transport'):
                    continue
                level=port_ships.SHIPS[s.ship['sid']]['level']
                self.assertIn(level,band.levels,(key,k,level))
                supers[s.team]+=int(level==11)
            if mode=='cherry':
                for row in self.m.reinforcements.values():
                    self.assertIn(port_ships.SHIPS[row['ship']['sid']]['level'],band.levels)
            if mode in ('hive','raptor'):
                self.assertEqual(self.s[1009].ship['species'],'AirCarrier')
            self.assertLessEqual(supers[0],1)
            self.assertLessEqual(supers[1],2)
            if band.key=='coast':
                for p in self.m.route+[s.position for s in self.s.values()]:
                    self.assertTrue(self.a.terrain.water(p,16.),(key,p))
            self.a.duel.tick(1.)
            self.assertIsNone(self.m.outcome)

    def test_draw_without_replacement(self):
        import port_ships
        draw=FleetDraw(BY_KEY['veteran'],'narai')
        seen={8:set(),9:set()}
        while all(len(seen[t])<len(draw.pools['Cruiser',t]) for t in seen):
            sid=draw.pick('Cruiser',1)
            group=seen[port_ships.SHIPS[sid]['level']]
            self.assertNotIn(sid,group)
            group.add(sid)

    def test_coastal_wave_backpressure(self):
        m=self.start('coast_swarm')
        self.advance(m.due)
        self.assertEqual(len(m.active),6)
        self.advance(m.due-m.clock)
        self.assertEqual(m.wave,1)
        self.assertGreater(m.due-m.clock,25.)
        for k in m.active[:3]:
            self.s[k].hp=0
        self.advance(m.due-m.clock-25.)
        self.assertEqual(m.warning,2)
        self.advance(25.)
        self.assertEqual(m.wave,2)
        self.assertEqual(len(m.active),6)

    def test_supply_control_and_team_effects(self):
        from port_arena import objective_updates
        m=self.start('coast_narai')
        d=self.a.duel
        supply=m.supply
        scores=list(m.scores)
        initial=m.native_state()
        def hold(seconds):
            for _ in range(seconds):
                supply.tick(m,d.fleet,1.)
                d.apply_objective_bonuses(1.,False)
        for s in self.s.values():
            s.driver.position=m.op.start
        self.s[1008].driver.position=self.s[1009].driver.position=supply.points[0]
        hold(6)
        self.assertEqual(supply.progress,0.)
        d.player.position=supply.points[0]
        hold(5)
        self.s[2001].driver.position=supply.points[0]
        hold(1)
        self.s[2001].driver.position=m.op.start
        hold(5)
        self.assertEqual(supply.index,0)
        hold(1)
        self.assertEqual(supply.index,1)
        after=m.native_state()
        self.assertTrue(objective_updates(self.a.w,initial,after))
        d.player.position=supply.points[1]
        hold(10)
        self.assertIsNone(supply.ring())
        self.assertTrue(objective_updates(self.a.w,after,m.native_state()))
        self.assertEqual(m.scores,scores)
        for k in (1001,1004,1008,1009,2001):
            driver=self.s[k].driver
            self.assertEqual(driver.operation_speed,1.25 if k in (1001,1004) else 1.)
            self.assertEqual(driver.reload_factor,.9 if k in (1001,1004) else 1.)

    def test_skipping_speed_does_not_prevent_second_capture(self):
        m=self.start('line_trial')
        fleet=self.a.duel.fleet
        self.advance(240.)
        m.supply.tick(m,fleet,1.)
        self.assertEqual(m.supply.index,1)
        self.s[1001].driver.position=m.supply.points[1]
        for _ in range(6):
            m.supply.tick(m,fleet,1.)
        self.assertEqual(m.supply.speed,1.)
        self.assertEqual(m.supply.reload,.9)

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
                self.assertEqual(s.reserve,0<m.groups.get(k,0)<len(op.waves))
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

    def test_coastal_escort_and_capture_objectives(self):
        m=self.start('coast_arctic')
        for i in (0,1):
            self.move(1001,i)
            self.advance()
        self.assertEqual(m.collected,set(CARGO))
        self.move(1009,2)
        self.advance()
        self.assertEqual(m.outcome,'win')
        for key in ('coast_pacific','coast_hermes'):
            m=self.start(key)
            for wave in range(len(m.op.waves)):
                if m.wave<wave:
                    self.advance(max(1,m.due-m.clock))
                self.assertEqual(m.wave,wave)
                self.clear()
            self.assertIsNone(m.outcome)
            if key=='coast_hermes':
                self.move(1009,0)
                self.advance()
                self.assertTrue(m.stopped(self.s[1009]))
                self.advance(50)
                self.move(1009,1)
                self.advance()
            else:
                for i in range(3):
                    self.assertEqual(m.stage,i)
                    self.hold()
            self.assertEqual(m.outcome,'win',key)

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
        for mode in ('swarm','pacific'):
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

    def test_cherry_anchored_groups_and_early_eastern_kills(self):
        m=self.start('cherry')
        d=self.a.duel
        self.assertEqual(len(m.anchorages),2)
        positions={}
        for i,keys in m.anchorages.items():
            self.assertEqual(len(keys),3)
            self.assertIn(keys[0],d.fleet_air.wings)
            self.assertTrue(self.s[keys[0]].deck_held)
            for k in keys:
                s=self.s[k]
                self.assertTrue(s.ship['anchored'])
                self.assertTrue(m.near(k,i))
                self.assertFalse(s.reserve)
                positions[k]=s.position
                s.driver.throttle=s.driver.steer=1.
        for t in range(1,9):
            d.tick(t*.5)
            m.tick(d.clock,self.s.values())
        for k,p in positions.items():
            self.assertEqual(self.s[k].position,p)
        self.assertFalse(d.fleet_air.flying(1))
        for k in m.anchorages[2]:
            self.s[k].hp=0
        self.assertEqual(m.stage,0)
        for g in (0,1):
            if g:
                self.advance(m.due-m.clock)
            for k in m.groups:
                if m.groups[k]==g:
                    self.s[k].hp=0
            self.advance()
        self.assertEqual(m.occupied,{2})
        self.assertEqual(m.stage,1)
        self.assertEqual([z.enabled for z in m.zones],[False,True,False])
        self.hold()
        self.assertIsNone(m.outcome)
        for k in m.anchorages[1][:-1]:
            self.s[k].hp=0
        self.advance()
        self.assertIsNone(m.outcome)
        self.s[m.anchorages[1][-1]].hp=0
        self.advance()
        self.assertEqual(m.outcome,'win')
        self.assertTrue(m.remaining)  # mobile counterattack is optional

    def test_cherry_relief_enters_once_and_can_fight(self):
        from port_arena import roster,pack
        m=self.start('cherry',7)
        a,d=self.a,self.a.duel
        ids=sorted(m.reinforcements)
        self.assertEqual(len(ids),2)
        def vehicles(frames):
            return [struct.unpack('<I',f['data'].decode('hex')[1:5])[0]
                    for f in frames if f['id']==12]
        rows=roster(a.ship,a.bot,a.extras+[m.reinforcements[k] for k in ids])
        self.assertIn(pack(rows).encode('hex'),a.scene[1]['data'])
        for k in ids:
            self.assertIn(k,a.public_roster)
            self.assertNotIn(k,self.s)
            self.assertNotIn(k,vehicles(a.scene))
        self.assertFalse(m.reinforce(d))
        for t in (1.,90.):
            for k,g in m.groups.items():
                if g==int(t>1):
                    self.s[k].hp=0
            d.tick(t)
            m.tick(t,self.s.values())
        self.assertEqual(m.stage,1)
        self.s[1001].driver.position=(-500.,0.,-220.)
        frames=d.tick(91.)
        self.assertEqual(vehicles(frames),ids)
        self.assertFalse(m.reinforce(d))
        self.assertFalse(self.s[m.anchorages[1][0]].deck_held)
        self.assertTrue(self.s[m.anchorages[2][0]].deck_held)
        d.tick(93.)
        d.sight.update(force=True)
        for k in ids:
            s=self.s[k]
            self.assertTrue(s.visible)
            self.assertEqual(s.team,0)
            self.assertIn(k,d.sight.profiles)
            self.assertIn(k,d.air.aa_zones)
            self.assertEqual(d.effects.damage_factors.get(k,1.),1.)
            self.assertIs(s.driver.terrain,a.terrain)
            self.assertTrue(a.terrain.water(s.position,18.))
            self.assertGreater(gap(s.position,self.s[1001].position),48.)
            self.assertTrue(s.ship['guns'])
            self.assertIn(s,d.fleet.hostiles(2009))
        self.assertEqual(len(self.s),len(set(s.avatar for s in self.s.values())))
        self.assertEqual(len(self.s),len(set(s.account for s in self.s.values())))
        self.s[ids[0]].hp=0
        self.assertTrue(a.roster_updates())
        self.assertFalse(m.reinforce(d))
        self.assertEqual(self.s[ids[0]].hp,0)

    def test_transport_weapons_are_local_to_the_convoy(self):
        for mode in ('aegis','arctic','narai'):
            m=self.start(mode)
            d=self.a.duel
            for k in CARGO:
                s=self.s[k]
                self.assertTrue(s.ship['transport'])
                for key in ('guns','secondaries','tubes','aa','consumables'):
                    self.assertFalse(s.ship[key])
                self.assertFalse(any(d.air.aa_zones[k]))
                self.assertEqual(d._npc(s,.5),[])
                self.assertGreater(s.driver.maximum,0.)
                self.assertNotIn(k,getattr(d.fleet_air,'wings',{}))
            self.assertFalse(self.s[1008].ship.get('transport'))
            self.assertTrue(self.s[1008].ship['secondaries'])
        self.start('hive')
        self.assertFalse(self.s[1009].ship.get('transport'))
        self.assertFalse(self.s[1007].ship.get('transport'))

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
        for key,tier,count in [('line_trial',2,2),('coast_trial',11,3),('trial',4,4)]:
            m=self.start(key,tier)
            self.assertEqual(len(m.op.waves),count)
            while m.wave+1<count:
                self.clear()
                self.advance(m.due-m.clock)
            self.clear()
            if key=='coast_trial':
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
