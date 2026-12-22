"""Native Ocean movement, actions and result checks with no client or save."""
import math
import os
import pickle
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
from arena_air import AirWing
from arena_codec import ArenaCodec
from arena_duel import BOT, PLAYER, Duel
from arena_effects import CATALOG, MAIN, TORPEDO, minimap, shell_flight_seconds
from arena_ballistics import NATIVE_TIME_SCALE, NATIVE_TRACER_START_DELAY, solve_shell
from port_arena import native_ship, opponent, world
from port_ships import _unfitted, SHIPS

MUSASHI, HAKURYU, MIDWAY, SHIMAKAZE = 3761190608, 4277122768, 4279220208, 4282267344


def scene(sid):
    row = _unfitted(True)
    ship = native_ship(dict(ships=[(sid, row)], crews=(0, [], ({},))), sid)
    bot = opponent(sid)
    # Movement/main battery/air fixtures isolate their specific weapon.
    # Secondary integration uses the real catalog in test_arena_secondary.
    ship['secondaries'] = bot['secondaries'] = []
    return ship, bot, AirWing(sid, row)


def raw(packet):
    return packet['data'].decode('hex')


def cell(fmt='', *args):
    return '\0' * 4 + struct.pack('<' + fmt, *args)


class OceanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = ArenaCodec()

    def setUp(self):
        self.duel = Duel(self.w, *scene(MUSASHI))

    def test_main_dispersion_scales_each_impact_point_without_affecting_secondary_fire(self):
        duel = self.duel
        aim = (90.,0.,-50.)

        def impact_points(factor, secondary=None):
            # Start the approximate arc solver from the same cached state.
            from arena_ballistics import _elevation_cache
            _elevation_cache.clear()
            duel.effects.pending = []
            duel.effects.dispersion_rng.seed(717)
            duel.effects.main_dispersion[PLAYER] = factor
            duel.effects.shells(0.,duel.player,aim,duel.guns,0,[0],1,secondary)
            return [shot['point'] for shot in duel.effects.pending]

        normal = impact_points(1.)
        self.assertEqual(len(normal),3)
        self.assertNotEqual(normal,[aim]*3)
        self.assertEqual(impact_points(0.),[aim]*3)
        for full,half in zip(normal,impact_points(.5)):
            for target,wide,narrow in zip(aim,full,half):
                self.assertAlmostEqual(narrow,(target+wide)*.5)
        self.assertEqual(impact_points(0.,0),normal)

    def test_player_zero_override_shares_its_native_target_and_water_impact(self):
        d = self.duel
        d.effects.main_dispersion[PLAYER] = 0.
        aim = (90.,0.,-50.)
        calls = []
        original = d.w.method

        def record(entity,name,args):
            calls.append((entity,name,args))
            return original(entity,name,args)

        d.w.method = record
        self.addCleanup(setattr,d.w,'method',original)
        d.effects.shells(0.,d.player,aim,d.guns,0,[0,1,2],1)
        shots = [shot for _,_,args in calls for shot in args[0]]
        self.assertEqual(len({shot['shotID'] for shot in shots}),9)
        self.assertEqual(len({shot['pos'] for shot in shots}),9)
        self.assertEqual({shot['tarPos'] for shot in shots},{aim})
        self.assertEqual({shot['point'] for shot in d.effects.pending},{aim})
        for shot,event in zip(shots,d.effects.pending):
            visual_seconds = NATIVE_TRACER_START_DELAY+shot['serverTimeLeft']/NATIVE_TIME_SCALE
            self.assertAlmostEqual(visual_seconds,event['at']-event['born'])
        calls[:] = []
        _,hits = d.effects.resolve(60.,d.player,d.bot)
        stops = [shot for _,_,args in calls for shot in args[2]]
        self.assertFalse(hits)
        self.assertEqual({shot['pos'] for shot in stops},{aim})
        self.assertEqual({shot['shotID'] for shot in stops},{shot['shotID'] for shot in shots})

    def test_light_shells_slow_down_over_their_flight(self):
        ship,bot,air = scene(3553540080)  # Flint's 127 mm shell
        duel = Duel(self.w,ship,bot,air)
        start = duel.player.position
        duel.effects.main_dispersion[PLAYER] = 0.
        duel.effects.shells(1.,duel.player,(start[0],0.,start[2]-350.),duel.guns,0,[0],1)
        self.assertTrue(all(9.3 < shot['at']-1. < 9.7 for shot in duel.effects.pending))
        self.assertAlmostEqual(shell_flight_seconds(350.,792.,0.),5.08,places=2)

    def test_ballistic_flight_matches_current_range_reference(self):
        # Compare equivalent projectile profiles with published 10 km times.
        for item,expected in (('4223648752',8.67),('4222600176',8.78),('4210016976',5.46)):
            shot = solve_shell(CATALOG['shells'][item],10000./30.,0.,0.)
            self.assertLess(abs(shot.seconds-expected),.05)
            top = shot.at_time(shot.seconds*.5)
            self.assertGreater(top.height,0.)
            self.assertLess(top.speed,CATALOG['shells'][item]['bulletSpeed'])
            self.assertAlmostEqual(shot.at_time(shot.seconds).height,0.,places=2)

    def test_single_component_probes_match_complete_flight_samples(self):
        for item in ('4223648752','4222600176','4210016976'):
            shot = solve_shell(CATALOG['shells'][item],330.,1.3,0.)
            for i in xrange(-2,103):
                d,t = 330.*i/100.,shot.seconds*i/100.
                self.assertEqual(shot.seconds_at_distance(d),shot.at_distance(d).seconds)
                self.assertEqual(shot.height_at_distance(d),shot.at_distance(d).height)
                self.assertEqual(shot.distance_at_time(t),shot.at_time(t).distance)

    def test_shell_registers_hull_contact_before_the_planned_water_impact(self):
        d = self.duel
        d.effects.main_dispersion[PLAYER] = 0.
        d.effects.shells(0.,d.player,d.bot.position,d.guns,0,[0],1)
        first = d.effects.pending[0]
        self.assertFalse(d.effects.resolve(first['approach']-.1,d.player,d.bot)[1])
        _,hits = d.effects.resolve(first['at']-.075,d.player,d.bot)
        # Bow has 2400 HP. The second shell partially depletes that pool.
        self.assertEqual(hits[(PLAYER,MAIN,'mainHE')],(2409+2400+1204,3))
        self.assertEqual(d.effects.section_hp[BOT]['Bow'],0)
        self.assertFalse(d.effects.resolve(first['at']+.1,d.player,d.bot)[1])

    def test_spawn_and_movement_never_apply_heading_as_roll(self):
        for sid in (MUSASHI, HAKURYU, MIDWAY, SHIMAKAZE):
            ship, bot, air = scene(sid)
            entities = [raw(m) for m in world(self.w,ship,bot,999) if m['id']==12]
            duel = Duel(self.w,ship,bot,air)
            movement = [raw(m) for m in duel.initial() if m['id']==28]
            self.assertEqual(len(movement), 2)
            for driver, start, update in zip((duel.player,duel.bot), entities[-2:], movement):
                self.assertEqual(struct.unpack_from('<I', start, 1)[0], driver.identity)
                # This client reads creation and movement angles in reverse order.
                origin = start.index('bw.default') + len('bw.default')
                x,y,z,yaw,pitch,roll = struct.unpack_from('<6f', start, origin)
                self.assertEqual((roll,pitch), (0.,0.))
                self.assertAlmostEqual(yaw, driver.yaw, places=5)
                self.assertEqual(struct.unpack('<I6f',update), (driver.identity,x,y,z,roll,pitch,yaw))
            for driver in (duel.player,duel.bot):
                driver.throttle = 1.
                for steering in (-1., 1., 0.):
                    driver.steer = steering
                    for _ in xrange(60):
                        msg = driver.step(self.w,.5)[0]
                        key,x,y,z,roll,pitch,yaw = struct.unpack('<I6f',raw(msg))
                        self.assertEqual((key,y,roll,pitch), (driver.identity,0.,0.,0.))
                        self.assertAlmostEqual(yaw,driver.yaw,places=5)
                        self.assertTrue(-math.pi-.00001 <= yaw <= math.pi+.00001)

    def test_vehicle_owner_matches_unique_nonzero_roster_avatar(self):
        from port_arena import roster,PLAYER_FIELDS
        ship,bot,air = scene(HAKURYU)
        records = [dict((PLAYER_FIELDS[i],v) for i,v in row) for row in roster(ship,bot)]
        calls = []
        w = ArenaCodec()
        original = w.entity
        def capture(kind,identity,vehicle_id,position,yaw,props):
            if kind=='Vehicle':
                calls.append((identity,props['owner']))
            return original(kind,identity,vehicle_id,position,yaw,props)
        w.entity = capture
        world(w,ship,bot,999)
        self.assertEqual(calls,[(row['shipId'],row['avatarId']) for row in records])
        self.assertTrue(all(owner>0 for identity,owner in calls))
        self.assertEqual(len(set(owner for identity,owner in calls)),2)

    def test_contact_marker_uses_real_positions_and_boat_headings(self):
        duel = self.duel
        for driver in (duel.player,duel.bot):
            p = minimap(driver)
            bits = p['packedData']
            self.assertEqual(p['vehicleID'],driver.identity)
            self.assertFalse(bits >> 31)
            self.assertAlmostEqual(((bits>>22)/511. * 2.-1.)*math.pi,driver.yaw,delta=.007)
            for v,offset in zip(driver.position[::2],(0,11)):
                self.assertAlmostEqual(((bits>>offset)&2047)/2047.*5000.-2500.,v,delta=1.23)
        contact = self.w.method('Avatar','updateMinimapVisionInfo',
                                 [[minimap(duel.player),minimap(duel.bot)],[]])
        self.assertIn(contact,duel.initial())
        self.assertIn(self.w.property('Vehicle','uiEnabled',1),duel.initial())
        self.assertIn(self.w.method('Avatar','startAppearing',[BOT]),duel.initial())

    def test_course_speed_and_edge_recovery(self):
        d = self.duel
        d.handle(34,cell('f',.25))
        d.handle(35,cell('f',-1.))
        before = d.player.position
        for i in xrange(1,51):
            d.tick(i*.5)
        self.assertGreater(d.player.position[0],before[0])
        self.assertLess(d.player.position[2],before[2])
        self.assertAlmostEqual(d.player.speed,d.player.maximum*.25)
        self.assertNotEqual(d.bot.position,(-30.,0.,-15.))
        d.player.position = (600.,0.,0.)
        d.player.yaw, d.player.rudder, d.player.steer = math.pi/2, 0.,0.
        d.tick(26.)
        self.assertEqual(d.player.position[0],600.)
        d.player.yaw = -math.pi/2
        d.tick(27.)
        self.assertLess(d.player.position[0],600.)

    def test_all_available_stock_profiles_have_playable_actions_and_upright_frames(self):
        checked = 0
        for sid,spec in SHIPS.items():
            if spec['group']=='unavailable':
                continue
            d = Duel(self.w,*scene(sid))
            self.assertTrue(d.guns or d.tubes or d.air.groups, spec['index'])
            if d.guns:
                self.assertAlmostEqual(d.reload,d.guns['delay']*d.guns.get('reloadFactor',1.),msg=spec['index'])
                d.start_batteries()
                self.assertEqual(d.gun_ready,[d.reload]*d.guns['count'],spec['index'])
            self.assertTrue(d.bot_guns, spec['index'])
            for driver in (d.player,d.bot):
                driver.throttle = 1.
                driver.steer = -1.
                for t in (0.,.125,.5,.5):
                    frame = raw(driver.step(self.w,t)[0])
                    identity,x,y,z,roll,pitch,yaw = struct.unpack('<I6f',frame)
                    self.assertEqual((identity,y,roll,pitch),(driver.identity,0.,0.,0.))
                    self.assertAlmostEqual(yaw,driver.yaw,places=5)
            checked += 1
        self.assertGreater(checked,250)

    def test_first_load_then_per_mount_deadlines_use_ship_and_fitting(self):
        for code,seconds in [('PBSD110',2.5),('PASC001',6.),('PGSB111',28.),('PJSB509',30.),('PISB011',40.)]:
            sid = next(s for s,b in SHIPS.items() if b['index']==code)
            ship,bot,air = scene(sid)
            ship['guns'] = dict(ship['guns'],reloadFactor=.88)
            d = Duel(self.w,ship,bot,air)
            d.start_batteries()
            self.assertEqual(d.guns['delay'],seconds)
            self.assertAlmostEqual(d.reload,seconds*.88)
            packet = lambda value:self.w.method('Vehicle','setModifierCoefArtilleryReload',[value])
            self.assertIn(packet(1.),d.initial())
            self.assertNotIn(packet(.88),d.initial())
            self.assertIn(packet(.9),d.reload_modifiers(.9))
            d.cursor[0] = d.bot.position
            d.clock = d.reload-.001
            self.assertFalse(d.click(True))
            d.clock = d.reload
            self.assertTrue(d.click(False))
            self.assertEqual(d.gun_ready,[2*d.reload]+[d.reload]*(d.guns['count']-1))
            d.slot_mask = 1
            self.assertFalse(d.click(True))
            d.clock = 2*d.reload
            self.assertTrue(d.click(True))

    def test_delayed_volley_reloading_and_damage_display(self):
        d = self.duel
        d.effects.main_dispersion[PLAYER] = 0.  # Exactly nine contacts for the ribbon fixture.
        d.handle(43,cell('3fB',-30.,0.,-15.,0))
        self.assertTrue(d.handle(15,cell()))
        self.assertEqual(d.handle(15,cell()),[])
        self.assertEqual(len(d.effects.pending),9)
        self.assertNotIn(self.w.method('Avatar','onRibbon',[15]),d.tick(1.))
        self.assertEqual(d.enemy_hp,d.enemy_full)
        out = d.tick(4.)
        self.assertEqual(d.stats['mainHits'],9)
        self.assertEqual(d.damage,d.enemy_full-d.enemy_hp)
        self.assertEqual(out.count(self.w.method('Avatar','onRibbon',[15])),9)
        self.assertNotIn(self.w.method('Avatar','onRibbon',[MAIN]),out)
        expected = pickle.dumps({(BOT,0):(9,float(d.damage))},2)
        self.assertIn(self.w.method('Avatar','receiveDamageStat',[expected]),out)
        d.tick(13.)
        self.assertTrue(d.handle(32,cell('I',1)))
        self.assertEqual(d.handle(14,cell()),[])
        self.assertEqual(d.ammo,1)
        d.handle(16,cell())
        self.assertEqual(d.reload,30.)
        self.assertEqual(d.gun_ready,[43.]*3)
        d.tick(13.+d.reload-.125)
        self.assertFalse(d.handle(14,cell()))
        d.handle(16,cell())
        d.tick(13.+d.reload)
        self.assertTrue(d.handle(14,cell()))
        self.assertEqual(sum(e['owner']==PLAYER for e in d.effects.pending),3)

    def test_invalid_cursor_and_lock_cannot_award_points(self):
        d = self.duel
        d.handle(44,cell('BBq3f',0,3,BOT,-30.,0.,-15.))
        self.assertEqual(d.goal,BOT)
        self.assertFalse(d.handle(15,cell()))
        d.handle(43,cell('3fB',-30.,0.,-15.,0))
        d.handle(43,cell('3fB',float('nan'),0.,-15.,0))
        self.assertFalse(d.handle(15,cell()))
        d.handle(43,cell('3fB',130.,0.,-15.,0))
        self.assertTrue(d.handle(15,cell()))
        d.tick(12.)
        self.assertEqual(d.damage,0)
        self.assertEqual(d.stats['mainHits'],0)
        self.assertFalse(d.effects.pending)

    def test_swept_trail_misses_unarmed_sections_and_emits_each_stop_once(self):
        d = self.duel
        d.bot.position = (0.,0.,50.)
        def trail(arming,limit=100.):
            d.effects.trails(0.,PLAYER,(0.,0.,0.),0.,4293280464,10.,arming,1,100,.1,'ship',limit)
        for arming,limit in [(8.,100.),(8.,20.),(1.,20.)]:
            trail(arming,limit)
            stops,hit = d.effects.resolve(12.,d.player,d.bot)
            self.assertEqual(len(stops),1)
            self.assertFalse(hit)
            self.assertFalse(d.effects.pending)
        trail(1.)
        self.assertEqual(d.effects.resolve(.5,d.player,d.bot),([],{}))
        stops,hit = d.effects.resolve(11.,d.player,d.bot)
        self.assertEqual(hit,{(PLAYER,TORPEDO,'ship'):(100,1)})
        self.assertEqual(len(stops),1)
        self.assertEqual(d.effects.resolve(12.,d.player,d.bot),([],{}))
        d.bot.position = (-20.,0.,50.)
        trail(0.)
        self.assertEqual(d.effects.resolve(4.,d.player,d.bot),([],{}))
        d.bot.position = (20.,0.,50.)
        self.assertTrue(d.effects.resolve(6.,d.player,d.bot)[1])

    def test_grouped_torpedo_launch_event_precedes_reload_once(self):
        d = Duel(self.w,*scene(4292753104))
        d.handle(43,cell('3fB',0.,0.,100.,2))
        for i in (0,1):
            d.handle(29,cell('HH',1,i))
            packets = d.handle(40,cell('IB',1<<i,i))
            shot = self.w.method('Vehicle','shootTorpedo',[i,(0.,0.,1.),d.effects.volley,0,bool(i)])
            reload_msg = self.w.method('Vehicle','startTorpedoTubeReload',[i])
            self.assertEqual(packets.count(shot),1)
            self.assertEqual(packets.count(reload_msg),1)
            self.assertLess(packets.index(shot),packets.index(reload_msg))
            self.assertFalse(d.handle(40,cell('IB',1<<i,i)))
            self.assertEqual(len(d.effects.pending),2*(i+1))

    def test_umikaze_angle_controls_actual_tracks_independent_of_salvo(self):
        d = Duel(self.w,*scene(4292753104))
        d.handle(30,cell('I',2))
        d.handle(43,cell('3fB',100.,0.,0.,2))
        for choice, mask, salvo, degrees in ((1,1,1,8.), (0,2,0,2.4), (1,1,0,8.)):
            d.clock += d.torp_reload+1.
            d.handle(29,cell('HH',1,choice))
            self.assertTrue(d.handle(40,cell('IB',mask,salvo)))
            headings = [math.atan2(p['vector'][0],p['vector'][2]) for p in d.effects.pending[-2:]]
            self.assertAlmostEqual(math.degrees(abs(headings[1]-headings[0])),degrees,places=4)

    def test_umikaze_reload_resends_latest_angle_once(self):
        d = Duel(self.w,*scene(4292753104))
        for choice in (0,1):
            d.handle(29,cell('HH',1,1-choice))
            d.tube_ready[0] = d.clock+1.
            d.clock += 1.
            self.assertFalse(d.sync_reloaded_tubes(d.clock-.1))
            d.handle(29,cell('HH',1,choice))
            d.clock += .3
            msg = self.w.method('Vehicle','syncTorpedoState',[0,choice])
            self.assertIn(msg,d.sync_reloaded_tubes(d.clock-.3))
            self.assertFalse(d.sync_reloaded_tubes(d.clock))

    def test_tubes_use_selected_mask_and_independent_reload_times(self):
        d = Duel(self.w,*scene(SHIMAKAZE))
        d.handle(43,cell('3fB',0.,0.,-1.,2))
        for mask in (0,8):
            self.assertFalse(d.handle(40,cell('IB',mask,0)))
        self.assertTrue(d.handle(40,cell('IB',1,1)))
        self.assertFalse(d.handle(40,cell('IB',1,0)))
        self.assertTrue(d.handle(40,cell('IB',2,0)))
        self.assertEqual(len(d.effects.pending),10)
        self.assertEqual(d.tube_ready,[d.torp_reload,d.torp_reload,0.])
        for frame in xrange(1,305):
            d.tick(frame*.125)
        self.assertGreater(d.stats['torpedoHits'],0)
        self.assertEqual(d.stats['mainHits'],0)
        self.assertEqual(d.stats['airDamage'],0)
