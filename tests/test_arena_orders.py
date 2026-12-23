"""1219756 RTS orders against the Ocean simulation. No client or save."""
import cStringIO
import math
import struct
import sys
import unittest

from test_arena_duel import ArenaCodec, Duel, HAKURYU, MIDWAY, scene, cell, raw
from arena_air import (AirWing, CATALOG, FORMATION_ORIGIN, ATTACK_SHIP, ATTACK_GROUND, ATTACK_PLANE,
    POINT, ENEMY_SHIP, FRIEND_PLANE, ENEMY_PLANE, FOLLOW_PLANE, ESCORT_PLANE,
    MOVE_TO, LAND, LAUNCH, FLY, LANDING, LAUNCHING, READY, PREPARING, DISBANDED,
    ASSIGN_ORDER, CHANGE_GOAL, REMOVE_ORDER, CANCEL_ALL, EXIT_FIGHT)
from arena_effects import Effects, SCALE, distance, shift
from port_ships import _unfitted


def order(index,command,kind=ENEMY_SHIP,key=2001,x=-30.,z=-15.,angle=255,append=False,edit=None):
    if command in (LAND,LAUNCH):
        return cell('BBBB',index,command,0,int(append))
    prefix = cell('BB',index,command if edit is None else edit)
    team = 1 if kind in (ENEMY_SHIP,ENEMY_PLANE) else -1 if kind==POINT else 0
    goal = struct.pack('<BBq3fbB',1,kind,key,x,0.,z,team,angle)
    return prefix+goal+('' if edit is not None else chr(int(append)))


class NativeOrders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = ArenaCodec()

    def setUp(self):
        original = sys.stdout
        self.addCleanup(setattr,sys,'stdout',original)
        sys.stdout = cStringIO.StringIO()
        self.start()

    def start(self,sid=HAKURYU):
        self.d = Duel(self.w,*scene(sid))
        self.a = self.d.air
        self.a.bomb_rng.seed(42)
        self.a.initial(self.w)
        self.d.initial()

    def advance(self,seconds,until=None):
        d = self.d
        result = []
        for frame in xrange(int(seconds*8)):
            batch = d.tick(d.clock+.125)
            for packet in batch:
                if packet.get('lengthBytes')==1:
                    self.assertLess(len(packet['data']),510,packet['id'])
            result.extend(batch)
            if d.outcome or until and until():
                break
        return result

    def post(self,*args,**kwargs):
        return self.a.handle(self.w,ASSIGN_ORDER,order(*args,**kwargs))

    def test_repeated_clicks_preserve_motion_during_reversal(self):
        self.a.patrol_at=999.
        g=self.a.groups[2]
        self.assertTrue(self.post(2,LAUNCH))
        self.advance(18.,lambda:g['state']==FLY)
        target=shift(g['pos'],g['yaw'],-140.)
        start_yaw=g['yaw']
        for i in range(14):
            start,heading=g['pos'],g['yaw']
            for click in range(2):
                self.assertTrue(self.post(2,MOVE_TO,POINT,0,target[0],target[2]))
                self.advance(.125)
            self.assertGreater(distance(start,g['pos']),1.)
            self.assertLess(abs(g['yaw']-heading),.35)
        self.assertLess(math.cos(g['yaw']-start_yaw),-.7)
        self.advance(25.,lambda:not g['route'])
        self.assertFalse(g['route'])

    def test_automatic_strike_return_service_and_relaunch(self):
        a,d = self.a,self.d
        a.patrol_at = 999.  # This case exercises a surviving group and deck service.
        group = a.groups[2]
        original = a.pool['Bomber']
        self.assertTrue(self.post(2,ATTACK_SHIP))
        self.assertFalse(self.post(2,ATTACK_SHIP,append=True))
        self.assertEqual(group['state'],LAUNCHING)
        packets = self.advance(35.,lambda:group['spent'] and group['route'][0]['id']==LAND)
        self.assertEqual(d.damage,0)
        self.assertFalse(group['loaded'])
        self.assertEqual(group['route'][0]['id'],LAND)
        self.assertFalse(self.post(2,ATTACK_SHIP))
        self.assertEqual([m['id'] for m in packets if m['id'] in (149,133,113)],[149,113,133])
        self.advance(40.,lambda:group['state']==PREPARING)
        self.assertEqual(group['state'],PREPARING)
        self.assertTrue(self.post(2,ATTACK_SHIP))
        self.assertEqual(group['state'],PREPARING)
        self.assertEqual(a.sorties,1)
        self.assertTrue(a.handle(self.w,CANCEL_ALL,cell('B',2)))
        self.assertNotIn('order',group)
        self.assertFalse(group['route'])
        self.advance(12.,lambda:d.stats['torpedoHits']>0)
        self.assertGreater(d.stats['torpedoHits'],0)
        self.assertEqual(d.stats['airDamage'],d.damage)
        self.assertEqual(a.pool['Bomber'],original-a.lost)
        self.advance(35.,lambda:group['state']==READY)
        self.assertEqual(group['state'],READY)
        self.assertTrue(self.post(2,ATTACK_SHIP))
        self.assertTrue(group['loaded'])
        if a.deck_closed:
            self.assertEqual(a.sorties,1)
            self.assertTrue(d.handle(21,cell('b',0)))
            self.advance(.25)
        self.assertEqual(a.sorties,2)

    def test_edited_direction_locks_only_on_the_final_leg(self):
        # Isolate order edits from an interception during the queued turn.
        self.a.patrol_at = 999.
        self.assertTrue(self.post(2,ATTACK_SHIP))
        group = self.a.groups[2]
        key = group['route'][0]['uniqueID']
        self.advance(12.)
        change = order(2,ATTACK_SHIP,angle=64,edit=key)
        self.assertTrue(self.a.handle(self.w,CHANGE_GOAL,change))
        self.assertEqual(group['route'][0]['uniqueID'],key)
        self.assertFalse(self.a.handle(self.w,CHANGE_GOAL,order(2,MOVE_TO,POINT,0,edit=key)))
        packets = self.advance(20.,lambda:group['lock'])
        release,target,yaw,delay = group['lock']
        self.assertAlmostEqual(distance(group['pos'],release),
                               group['params']['entry'][0]-group['params']['drop']+12.26)
        self.assertGreater(group['pos'][0],release[0])
        self.assertGreater(release[0],target[0])
        self.assertAlmostEqual(math.sin(yaw),-1.,places=4)
        self.assertIn(self.w.method('Avatar','receive_squadronNotify',[2,5]),packets)
        self.assertFalse(self.a.handle(self.w,CHANGE_GOAL,change))
        self.assertFalse(self.a.handle(self.w,CANCEL_ALL,cell('B',2)))
        self.assertFalse(self.a.handle(self.w,REMOVE_ORDER,cell('BB',2,key)))
        self.assertFalse(self.post(2,MOVE_TO,POINT,0))
        self.assertTrue(self.post(2,MOVE_TO,POINT,0,50.,90.,append=True))
        self.advance(12.,lambda:group['route'] and group['route'][0]['id']==MOVE_TO)
        self.assertEqual(group['route'][0]['id'],MOVE_TO)
        self.advance(18.,lambda:group['state']==LANDING or group['route'] and group['route'][0]['id']==LAND)
        self.assertTrue(group['state']==LANDING or group['route'] and group['route'][0]['id']==LAND)

    def test_cancel_before_lock_preserves_payload_and_waypoints_never_score(self):
        self.post(5,ATTACK_SHIP)
        self.advance(12.)
        g = self.a.groups[5]
        self.assertTrue(g.get('approaching'))
        self.assertIsNone(g['lock'])
        self.assertTrue(self.a.handle(self.w,CANCEL_ALL,cell('B',5)))
        self.assertTrue(g['loaded'])
        self.assertTrue(self.post(5,MOVE_TO,POINT,0))
        self.advance(15.)
        self.assertEqual(self.d.damage,0)
        self.assertFalse(g['spent'])
        self.assertTrue(self.post(5,LAND))

    def test_loaded_recall_can_be_redirected_or_toggled(self):
        self.a.patrol_at=999.
        for index in (2,5):
            g=self.a.groups[index]
            self.assertTrue(self.post(index,LAUNCH))
            self.advance(18.,lambda:g['state']==FLY)
            self.assertTrue(self.post(index,LAND))
            self.assertTrue(self.post(index,MOVE_TO,POINT,0,append=True))
            self.assertEqual([o['id'] for o in g['route']],[MOVE_TO])
            self.assertTrue(self.post(index,LAND))
            self.assertTrue(self.post(index,LAND))
            self.assertFalse(g['route'])
            self.assertTrue(g['loaded'])
            g['fuel_warning']=True
            self.assertTrue(self.post(index,LAND))
            self.assertFalse(self.post(index,MOVE_TO,POINT,0))
            self.assertEqual(g['route'][0]['id'],LAND)

    def test_bomb_spread_randomness_and_disruption(self):
        from arena_air import _bomb_ellipse,_dive_pattern
        p=self.a.groups[5]['params']
        for item in (4293870288,4292822000):
            spec=dict(p,item=item)
            for manual in (False,True):
                factor=.85*(.90 if manual else 1.)
                for i,(base,wide) in enumerate(zip(p['ellipse'][0],p['disruptedEllipse'][0])):
                    self.assertAlmostEqual(_bomb_ellipse(spec,manual,False)[i],base*factor)
                    self.assertAlmostEqual(_bomb_ellipse(spec,manual,True)[i],factor*(base+.7*(wide-base)))
                def sample():
                    return _dive_pattern((0.,0.,0.),0.,spec,manual,500,rng=self.a.bomb_rng)
                points=sample()
                self.assertNotEqual(points,sample())
                w,h=_bomb_ellipse(spec,manual,False)
                radii=[math.hypot(x/w,z/h) for x,_,z in points]
                self.assertLessEqual(max(radii),1.)
                self.assertTrue(.32<sum(radii)/len(radii)<.43)

    def test_dive_lead_tracks_turn_and_respects_custom_heading(self):
        from arena_air import _bomb_prediction
        ship=dict(position=(0.,0.,0.),yaw=0.,velocity=(0.,2.),yaw_rate=.1,visible=True,alive=True)
        point,angle=_bomb_prediction(ship,math.pi*5.)
        self.assertAlmostEqual(point[0],20.)
        self.assertAlmostEqual(point[2],20.)
        self.assertAlmostEqual(angle,math.pi/2.)
        g=self.a.groups[5]
        g['pos']=(0.,0.,-100.)
        self.a.ship_contacts=lambda:{2001:ship}
        goal=dict(type=ENEMY_SHIP,id=2001,angle=255)
        _,point,yaw,_=self.a._lead(g,goal)
        self.assertGreater(point[0],0.)
        self.assertGreater(yaw,0.)
        self.assertAlmostEqual(point[0],20.*(1.-math.cos(yaw)))
        self.assertAlmostEqual(self.a._lead(g,dict(goal,angle=0))[2],math.pi)
        manual=dict(type=POINT,position=(25.,0.,40.),angle=0)
        self.assertEqual(self.a._lead(g,manual)[1],manual['position'])

    def test_manual_drop_at_empty_point_is_a_miss(self):
        self.assertTrue(self.post(5,ATTACK_GROUND,POINT,0,100.,110.,0))
        packets = self.advance(40.)
        self.assertEqual([m['id'] for m in packets if m['id'] in (148,130,133,113)],[148,113,130,133])
        prepare = next(m for m in packets if m['id']==148)
        self.assertEqual(struct.unpack_from('<qBBB',raw(prepare)),(self.a.groups[5]['plane_id'],0,1,4))
        self.assertEqual(self.d.damage,0)
        self.assertEqual(self.d.stats['bombHits'],0)

    def test_dive_reticle_matches_the_final_leg_through_reversals_and_aura_changes(self):
        for defended in (False,True):
            self.start(MIDWAY)
            a = self.a
            a.patrol_at = 999.
            a.enemy_velocity = (2.2,-.45)
            a.ai_aa_multiplier = 0.
            g = a.groups[4]
            self.assertEqual(g['kind'],'Dive')
            self.assertTrue(self.post(4,ATTACK_SHIP))
            a.threat = g if defended else None
            before = []
            for i in xrange(200):
                before.extend(a.tick(self.w,a.clock+.25))
                if g['lock']:
                    break
            release,center,yaw,delay = g['lock']
            self.assertGreater(distance(center,a.enemy_position),1.)
            marker = '%d|%d|%.9g|%.9g|%.9g|%d' % (g['plane_id'],g['route'][0]['uniqueID'],
                        center[0],center[2],yaw-math.pi,defended)
            notice = self.w.method('Avatar','onChatMessage',[0,'offline_dive','',marker])
            self.assertIn(notice,before)
            a.enemy_velocity = (-2.2,.45)
            a.threat = None if defended else g
            after = []
            for i in xrange(60):
                after.extend(a.tick(self.w,a.clock+.25))
                if not g['lock']:
                    break
            args = raw(next(m for m in after if m['id']==148))
            key,flag,manual,count = struct.unpack_from('<qBBB',args)
            self.assertEqual((key,flag,manual,count),(g['plane_id'],defended,0,g['count']))
            from arena_air import _bomb_ellipse
            width,length = _bomb_ellipse(g['params'],False,defended)
            for i in xrange(count):
                x,y,z = struct.unpack_from('<3f',args,11+12*i)
                dx,dz = x-center[0],z-center[2]
                across = (dx*math.cos(yaw)-dz*math.sin(yaw))/width
                along = (dx*math.sin(yaw)+dz*math.cos(yaw))/length
                self.assertLessEqual(across**2+along**2,1.00001)
            packet = next(raw(m) for m in after if m['id']==133)
            index,x,y,z,vx,vy,vz = struct.unpack('<B6f',packet)
            self.assertLess(distance((x,y,z),center),.0001)
            self.assertAlmostEqual(vx,2.2,5)
            self.assertIn(self.w.method('Avatar','onChatMessage',[0,'offline_dive','',str(key)]),after)

    def test_fighter_disruption_widens_real_bomb_and_torpedo_drop_patterns(self):
        for index,method in ((5,148),(2,149)):
            patterns = []
            for disrupted in (False,True):
                self.start()
                a,d = self.a,self.d
                a.patrol_at = 999.
                g = a.groups[index]
                # Reproduce an escort fighter's passive aura without changing
                # the moving ship or destroying planes in this geometry check.
                a.threat = g if disrupted else None
                self.assertTrue(self.post(index,ATTACK_GROUND,POINT,0,120.,120.,0))
                packets = self.advance(60.,lambda:g['spent'])
                data = raw(next(m for m in packets if m['id']==method))
                key,flag,manual,count = struct.unpack_from('<qBBB',data)
                self.assertEqual((key,flag,manual,count),(g['plane_id'],int(disrupted),1,g['maximum']))
                points = [struct.unpack_from('<3f',data,11+i*12) for i in range(count)]
                patterns.append(points)
                self.advance(5.)
                self.assertEqual(d.stats['bombHits']+d.stats['torpedoHits'],0)
                self.assertEqual(d.shots['bomb']+d.shots['airTorpedo'],count)
            if method==148:
                self.assertGreater(max(abs(p[0]-120.) for p in patterns[1]),
                                   max(abs(p[0]-120.) for p in patterns[0]))
            else:
                # Torpedoes start under the same slots; their directions fan
                # out to the widened aiming points carried by the live trails.
                self.assertGreater(g['params']['disruptedSpread'][1],g['params']['spread'][1])

    def test_close_manual_torpedo_entry_does_not_orbit(self):
        # Place the entry gate just abeam, inside the turning circle. Exercise
        # both a default bearing and a user-selected attack direction.
        for angle, side in ((255, 1.), (0, -1.)):
            self.start()
            self.a.patrol_at = 999.
            g = self.a.groups[2]
            self.assertTrue(self.post(2, LAUNCH))
            self.advance(18., lambda: g['state'] == FLY)
            gate = shift(g['pos'], g['yaw'], 0., side * 12.)
            yaw = g['yaw'] + math.pi * .5 if angle == 255 else math.pi
            target = shift(gate, yaw, g['params']['entry'][1] + FORMATION_ORIGIN)
            self.assertTrue(self.post(2, ATTACK_GROUND, POINT, 0, target[0], target[2], angle))
            self.advance(12., lambda: g['lock'])
            self.assertTrue(g['lock'], angle)
            self.assertLess(distance(g['pos'], gate), .01)
            self.assertLess(distance(g['lock'][1], target), .01)
            packets = self.advance(5., lambda: not g['lock'])
            self.assertEqual(sum(p['id'] == 133 for p in packets), 1)
            self.assertEqual(g['route'][0]['id'], LAND)

    def test_torpedo_models_match_their_lanes_and_live_trails(self):
        self.a.patrol_at = 999.
        g = self.a.groups[2]
        self.assertTrue(self.post(2,ATTACK_GROUND,POINT,0,0.,50.,0))
        begin = self.advance(35.,lambda:g['spent'])
        release,target,yaw,delay = g['lock']
        flight = next(raw(m) for m in begin if m['id']==149)
        self.assertEqual(struct.unpack_from('<qBBB',flight),(g['plane_id'],0,1,4))
        self.assertEqual([m['id'] for m in begin if m['id'] in (149,113,133)],[149,113])
        self.assertAlmostEqual(distance(release,target),46.)
        # The client adds a 12-unit forward offset to this path for each model.
        # Their aiming positions must still be ahead when the attack starts.
        expected = [(-3.2,-1.125),(3.2,1.125),(-9.6,-3.375),(9.6,3.375)]
        points = []
        for i,(across,aim) in enumerate(expected):
            point = struct.unpack_from('<3f',flight,11+12*i)
            points.append(point)
            self.assertAlmostEqual(point[0],-across,delta=.04)
            self.assertAlmostEqual(point[1],-g['params']['depth'])
            self.assertAlmostEqual(g['strike']['aims'][i][0],-aim)
            self.assertLess(point[2],shift(g['pos'],yaw,12.)[2])
        fired = self.advance(3.,lambda:self.d.shots['airTorpedo'])
        self.assertAlmostEqual(distance(g['pos'],release),12.26)
        self.assertEqual([m['id'] for m in fired if m['id'] in (149,141,133)],[141,133])
        pack = next(raw(m) for m in fired if m['id']==141)
        self.assertEqual(pack[:2],'\0\4')
        for i,point in enumerate(points):
            trail = struct.unpack_from('<I6fiiHI',pack,2+42*i)
            self.assertEqual(trail[0],g['params']['item'])
            self.assertEqual(trail[1:4],point)
            self.assertEqual(trail[5],0.)
            self.assertLess(trail[6],0.)
            self.assertAlmostEqual(math.hypot(trail[4],trail[6]),g['params']['speed']*SCALE,places=5)
        self.assertEqual(self.d.damage,0)
        dropped=g['pos']
        released=self.d.clock
        ending = self.advance(9.,lambda:not g['lock'])
        self.assertFalse(g['lock'])
        self.assertEqual(g['route'][0]['id'],LAND)
        self.assertGreater(g['pos'][1],dropped[1])
        self.assertLessEqual(self.d.clock-released,.75)
        rate=g['params']['move']*SCALE
        self.assertAlmostEqual(distance(g['pos'],dropped),rate*(self.d.clock-released))
        for i in range(14):
            start,heading=g['pos'],g['yaw']
            self.advance(.25)
            self.assertGreater(distance(start,g['pos']),rate*.25*.60)
            self.assertLess(abs(g['yaw']-heading),.35)
        self.assertLess(math.cos(g['yaw']-yaw),-.7)
        self.assertNotIn(133,[m['id'] for m in ending])

    def test_contact_notices_and_defensive_effect_only_during_attack(self):
        self.post(2,ATTACK_SHIP)
        g = self.a.groups[2]
        packets = self.advance(46.)
        notices = [(m['id'],raw(m)) for m in packets if m['id'] in (122,123,120)]
        self.assertEqual([v[0] for v in notices],[122,120,123,120])
        self.assertEqual(notices[0][1],notices[2][1])
        self.assertEqual([struct.unpack('<qB',data) for n,data in notices if n==120],
                         [(g['plane_id'],1),(g['plane_id'],0)])
        self.assertIsNone(self.a.threat)
        self.assertGreater(self.d.stats['planesLost'],0)

    def test_patrol_engagement_clears_pending_targets_and_conserves_ammo(self):
        self.advance(18.)
        a = self.a
        key = a.patrol['plane_id']
        self.assertFalse(self.post(0,ATTACK_SHIP))
        self.assertFalse(self.post(2,ATTACK_PLANE,ENEMY_PLANE,key))
        self.assertTrue(self.post(0,ATTACK_PLANE,ENEMY_PLANE,key))
        self.assertFalse(self.post(1,MOVE_TO,POINT,0,600.,800.))
        self.assertTrue(self.post(1,MOVE_TO,POINT,0,540.,520.))
        self.assertTrue(self.post(1,ATTACK_PLANE,ENEMY_PLANE,key,append=True))
        self.advance(45.,lambda:a.patrol is None)
        self.assertEqual(a.down,3)
        self.assertEqual(self.d.stats['planesDown'],3)
        self.assertEqual(self.d.damage,0)
        self.assertFalse(a.groups[0]['route'])
        self.assertEqual([r['id'] for r in a.groups[1]['route']],[MOVE_TO])
        self.assertTrue(0. < a.groups[0]['ammo'] < a.groups[0]['params']['ammo'])
        self.assertFalse(self.post(0,ATTACK_PLANE,ENEMY_PLANE,key))
        self.assertIsNone(a.groups[0]['intercept'])

    def test_break_contact_and_empty_fighter_must_go_home(self):
        self.advance(18.)
        a = self.a
        fighter = a.groups[0]
        self.assertFalse(self.post(0,EXIT_FIGHT,POINT,0))
        self.post(0,ATTACK_PLANE,ENEMY_PLANE,a.patrol['plane_id'])
        self.advance(32.,lambda:fighter['intercept'])
        self.assertTrue(fighter['intercept'])
        self.assertTrue(self.post(0,EXIT_FIGHT,POINT,0,80.,140.))
        self.assertIsNone(fighter['intercept'])
        fighter['ammo'] = .01
        x,y,z = fighter['pos']
        self.assertTrue(self.post(0,ATTACK_GROUND,POINT,0,x,z))
        self.advance(12.,lambda:fighter['route'] and fighter['route'][0]['id']==LAND)
        self.assertEqual(fighter['ammo'],0.)
        self.assertEqual(fighter['route'][0]['id'],LAND)
        self.assertEqual(self.d.damage,0)

    def test_escort_follows_current_position_and_prevents_circular_orders(self):
        a = self.a
        self.d.next_bot = float('inf')  # Keep this escort fixture clear of flight-deck fires.
        self.post(2,MOVE_TO,POINT,0,20.,140.)
        self.post(0,ESCORT_PLANE,FRIEND_PLANE,a.groups[2]['plane_id'])
        self.advance(28.)
        g = a.groups[0]
        self.assertFalse(self.post(2,FOLLOW_PLANE,FRIEND_PLANE,g['plane_id']))
        self.assertFalse(self.post(0,FOLLOW_PLANE,FRIEND_PLANE,g['plane_id']))
        self.assertTrue(self.post(2,MOVE_TO,POINT,0,90.,180.))
        self.advance(15.)
        self.assertLess(distance(g['pos'],a.groups[2]['pos']),40.)
        self.assertTrue(self.post(2,LAND))
        self.advance(25.,lambda:a.groups[2]['state']==LANDING)
        self.assertEqual(a.groups[2]['state'],LANDING)
        self.assertFalse(g['route'])

    def test_airframe_exhaustion_and_partial_replacements(self):
        a,w = self.a,self.w
        # This fixture checks reserve airframes, independent of the deck
        # being closed by an incoming salvo during the second launch.
        self.d.next_bot = 999.
        g = a.groups[2]
        self.post(2,LAUNCH)
        self.advance(12.)
        a.pool['Bomber'] = 2
        for _ in xrange(g['count']):
            a._air_loss(w,[],g,a.enemy_id)
        self.assertEqual((g['state'],g['count'],a.pool['Bomber']),(PREPARING,2,0))
        self.advance(50.)
        self.assertTrue(self.post(2,LAUNCH))
        self.advance(12.)
        for _ in xrange(g['count']):
            a._air_loss(w,[],g,a.enemy_id)
        self.assertEqual((g['state'],g['count'],a.pool['Bomber']),(DISBANDED,0,0))
        self.assertFalse(self.post(2,LAUNCH))
        self.assertEqual(a.lost,6)
        self.assertEqual(a.sorties,2)

    def test_fuel_return_can_not_be_overridden(self):
        self.post(0,MOVE_TO,POINT,0,350.,280.)
        self.advance(12.)
        g = self.a.groups[0]
        g['fuel_until'] = 13.
        self.advance(2.)
        self.assertTrue(g['fuel_warning'])
        self.assertFalse(self.post(0,MOVE_TO,POINT,0,400.,200.))
        self.assertEqual(g['route'][0]['id'],LAND)
        self.advance(20.)
        self.assertEqual(g['state'],READY)

    def test_both_carriers_can_win_with_only_native_orders(self):
        for sid, sequence in ((HAKURYU,[2,0,5,3,6,4]),(MIDWAY,[2,0,4,3,5])):
            self.start(sid)
            a,d = self.a,self.d
            # Exercise the same order sequence with reproducible dispersion.
            d.effects.dispersion_rng.seed(717)
            for i in sequence:
                if i:
                    self.assertTrue(self.post(i,ATTACK_SHIP))
                else:
                    self.assertTrue(self.post(0,ESCORT_PLANE,FRIEND_PLANE,a.groups[2]['plane_id']))
            # Send each returning group back up when its service finishes.
            # The second wave need not become ready on the same tick.
            self.advance(95.)
            for _ in xrange(24):
                if d.outcome:break
                for g in a.groups:
                    if g['state']==READY and g['kind']!='Fighter':
                        self.assertTrue(self.post(g['index'],ATTACK_SHIP))
                self.advance(5.)
            self.assertEqual(d.outcome,'win')
            self.assertEqual(d.stats['airDamage']+d.stats['fireDamage']+d.stats['floodDamage'],
                             d.enemy_full+d.enemy_repair.restored)
            self.assertEqual(d.stats['mainHits'],0)
            for key in ('bombHits','torpedoHits','planesDown','planesLost'):
                self.assertGreater(d.stats[key],0)
            self.assertEqual(d.tick(d.clock+1.),[])

    def test_all_flight_controls_use_their_own_manual_permission_and_complete_sorties(self):
        plans = allowed = strikes = groups = 0
        for sid,spec in CATALOG.items():
            for key in spec['groups']:
                plans += 1
                row = (True,0,struct.pack('<I',int(key)),_unfitted(True)[3])
                a = AirWing(int(sid),row)
                a.initial(self.w)
                a.effects = Effects(self.w)
                a.enemy_full = 50000
                a.patrol_at = 999.
                allowed += int(a.manual)
                for g in a.groups:
                    groups += 1
                    i = g['index']
                    trial = order(i,ATTACK_GROUND,POINT,0,10.,55.)
                    self.assertEqual(bool(a.handle(self.w,ASSIGN_ORDER,trial)),a.manual)
                    if g['kind']=='Fighter':
                        command = order(i,MOVE_TO,POINT,0,20.,135.)
                    else:
                        command = order(i,ATTACK_SHIP)
                        strikes += 1
                    self.assertTrue(a.handle(self.w,ASSIGN_ORDER,command))
                released = {}
                for step in xrange(1,601):
                    packets = a.tick(self.w,step*.5)
                    # 113 primes the visual action. Only 133 confirms release.
                    for packet in packets:
                        if packet['id'] == 133:
                            index = ord(raw(packet)[0])
                            self.assertNotIn(index,released)
                            released[index] = a.groups[index]['count']
                            self.assertGreater(released[index],0)
                    for g in a.groups:
                        if g['kind']=='Fighter' and g['state']==FLY and not g['route']:
                            a.handle(self.w,ASSIGN_ORDER,order(g['index'],LAND))
                    if all(g['state']==READY for g in a.groups):
                        break
                self.assertEqual(set(released),set(g['index'] for g in a.groups if g['kind']!='Fighter'),sid)
                self.assertEqual(a.effects.shots['airTorpedo']+a.effects.shots['bomb'],
                                 sum(released.values()),sid)
                self.assertTrue(all(g['state']==READY for g in a.groups),sid)
                self.assertEqual(a.sorties,len(a.groups))
                self.assertFalse(a.active)
        self.assertEqual((plans,allowed,groups,strikes),(120,107,654,426) if len(CATALOG)==81 else (79,68,432,279))

    def test_every_manual_plan_completes_the_point_attack_and_fighter_run(self):
        plans = strikes = fighters = 0
        for sid,spec in CATALOG.items():
            for key in spec['groups']:
                row = (True,0,struct.pack('<I',int(key)),_unfitted(True)[3])
                a = AirWing(int(sid),row)
                if not a.manual:
                    continue
                plans += 1
                a.initial(self.w)
                a.effects = Effects(self.w)
                a.enemy_full = 50000
                a.patrol_at = 999.
                expected = set()
                expected_runs = set()
                for g in a.groups:
                    i = g['index']
                    request = order(i,ATTACK_GROUND,POINT,0,40.,80.,(i*29+5)%255)
                    self.assertTrue(a.handle(self.w,ASSIGN_ORDER,request))
                    if g['kind']=='Fighter':
                        expected_runs.add(g['plane_id'])
                        fighters += 1
                    else:
                        expected.add(i)
                        strikes += 1
                released,runs = set(),set()
                for step in xrange(1,501):
                    for packet in a.tick(self.w,step*.5):
                        buf = raw(packet)
                        if packet['id']==133:
                            i,x,y,z,vx,vy,vz = struct.unpack('<B6f',buf)
                            self.assertEqual((x,y,z,vx,vy,vz),(40.,0.,80.,0.,0.,0.))
                            self.assertNotIn(i,released)
                            released.add(i)
                        elif packet['id']==125:
                            plane,form = struct.unpack('<qI',buf)
                            if form==16:
                                self.assertNotIn(plane,runs)
                                runs.add(plane)
                        elif packet['id'] in (148,149):
                            plane,disrupted,manual,count = struct.unpack_from('<qBBB',buf)
                            self.assertEqual((disrupted,manual),(0,1))
                            self.assertGreater(count,0)
                            self.assertEqual(len(buf),11+12*count)
                    for g in a.groups:
                        if g['kind']=='Fighter' and g['state']==FLY and not g['route']:
                            self.assertLess(g['ammo'],g['params']['ammo'])
                            a.handle(self.w,ASSIGN_ORDER,order(g['index'],LAND))
                    if all(g['state']==READY for g in a.groups):
                        break
                self.assertEqual(released,expected,(sid,key))
                self.assertEqual(runs,expected_runs,(sid,key))
                self.assertEqual(a.effects.shots['airTorpedo']+a.effects.shots['bomb'],
                                 sum(g['maximum'] for g in a.groups if g['kind']!='Fighter'))
                self.assertTrue(all(g['state']==READY for g in a.groups),(sid,key))
                self.assertFalse(a.active)
        self.assertEqual((plans,strikes,fighters),(107,385,208) if len(CATALOG)==81 else (68,242,135))

    def strafe_scene(self,ammo=None,height=13.):
        a = self.a
        a.patrol_at = 999.
        g = a.groups[0]
        self.post(0,LAUNCH)
        self.advance(15.,lambda:g['state']==FLY)
        self.post(0,ATTACK_GROUND,POINT,0,0.,29.,0)
        a.patrol = dict(plane_id=(1<<32)|a.enemy_id,icon=g['icon'],
                       pos=(0.,height,10.),count=3,kind='Fighter',registered=True)
        g.update(pos=(0.,13.,0.),yaw=0.,lock=((0.,0.,0.),(0.,0.,29.),0.,.3))
        g['strike'] = dict(manual=True)
        if ammo is not None:
            g['ammo'] = ammo
        a._prime(self.w,[],g)
        return a,g

    def test_nearly_empty_strafe_cannot_instantly_destroy_two_planes(self):
        a,g = self.strafe_scene(ammo=.01)
        a.clock += .25
        a._continue_attack(self.w,[],g,.25)
        self.assertEqual(a.down,0)
        self.assertEqual(g['ammo'],0.)

    def test_strafe_contact_uses_exposure_and_height_not_two_plane_cap(self):
        a,g = self.strafe_scene()
        # Keep the patrol in the sweep to exercise a complete burst.
        for _ in xrange(18):
            if a.patrol:
                a.patrol['pos'] = shift(g['pos'],0.,10.,0.,13.)
            a.clock += .25
            a._continue_attack(self.w,[],g,.25)
            if not a.patrol:
                break
        self.assertEqual(a.down,3)
        self.start()
        a,g = self.strafe_scene(height=100.)
        for _ in xrange(4):
            a.clock += .25
            a._continue_attack(self.w,[],g,.25)
        self.assertEqual(a.down,0)

    def test_waypoint_chain_edit_remove_and_cancel_keeps_unspent_payload(self):
        a = self.a
        a.patrol_at = 999.
        for i in range(5):
            self.assertTrue(self.post(2,MOVE_TO,POINT,0,100.+i*10.,180.,append=True))
        g = a.groups[2]
        self.assertFalse(self.post(2,MOVE_TO,POINT,0,0.,0.,append=True))
        keys = [o['uniqueID'] for o in g['route']]
        self.assertEqual(len(set(keys)),5)
        self.assertTrue(a.handle(self.w,CHANGE_GOAL,
                        order(2,MOVE_TO,POINT,0,80.,160.,edit=keys[2])))
        self.assertEqual(g['route'][2]['primaryGoal']['position'],(80.,0.,160.))
        self.assertTrue(a.handle(self.w,REMOVE_ORDER,cell('BB',2,keys[1])))
        self.assertEqual([o['uniqueID'] for o in g['route']],keys[:1]+keys[2:])
        self.advance(15.,lambda:g['state']==FLY)
        self.assertTrue(a.handle(self.w,CANCEL_ALL,cell('B',2)))
        self.assertFalse(g['route'])
        self.assertTrue(g['loaded'])
        self.assertFalse(g['spent'])
        self.assertEqual(self.d.damage,0)

    def test_fitted_midway_ap_drop_on_musashi_keeps_normal_penetration_ribbons(self):
        from test_arena_duel import MUSASHI
        row = _unfitted(True)
        row = row[:2]+(struct.pack('<I',3337498608),row[3])
        self.a = AirWing(MIDWAY,row)
        self.d = d = Duel(self.w,scene(MIDWAY)[0],scene(MUSASHI)[0],self.a)
        self.a.bomb_rng.seed(42)
        self.a.initial(self.w)
        d.initial()
        self.a.patrol_at = d.next_bot = 999.
        d._steer_bot = lambda:None
        d.bot.position = (0.,0.,50.)
        self.assertTrue(self.post(4,ATTACK_GROUND,POINT,0,0.,50.,0))
        packets = self.advance(50.,lambda:d.stats['bombHits']>0)
        # Two misses and a ricochet must not award penetration damage.
        self.assertEqual(d.hit_counts['armorBombpenetration'],3)
        self.assertEqual(d.hit_counts['armorBombricochet'],1)
        self.assertEqual(d.hit_counts['armorBombcitadel'],0)
        self.assertEqual(d.stats['bombHits'],4)
        self.assertEqual(d.damage,3*2640)
        self.assertEqual(d.effects.section_hp[2001]['Cas'],5060)
        self.assertEqual(packets.count(self.w.method('Avatar','onRibbon',[21])),3)
        self.assertEqual(packets.count(self.w.method('Avatar','onRibbon',[23])),1)

    def test_bow_on_ship_can_pass_between_manual_torpedo_lanes(self):
        self.a.patrol_at = self.d.next_bot = 999.
        self.d._steer_bot = lambda:None
        self.d.bot.position = (0.,0.,50.)
        self.assertTrue(self.post(2,ATTACK_GROUND,POINT,0,0.,50.,0))
        self.advance(65.)
        self.assertEqual(self.d.shots['airTorpedo'],4)
        self.assertEqual(self.d.stats['torpedoHits'],0)
        self.assertEqual(self.d.damage,0)

    def test_manual_bombs_and_torpedoes_hit_fixed_target_once_and_rearm(self):
        for index,metric,shot in ((5,'bombHits','bomb'),(2,'torpedoHits','airTorpedo')):
            self.start()
            a,d = self.a,self.d
            a.patrol_at = d.next_bot = 999.
            d._steer_bot = lambda:None
            d.enemy_fires.charges = 0
            d.bot.position = (0.,0.,50.)
            # A bow-on ship fits between the two center lanes of this drop.
            if shot=='airTorpedo':
                d.bot.yaw = math.pi/2.
            g = a.groups[index]
            maximum = g['maximum']
            self.assertTrue(self.post(index,ATTACK_GROUND,POINT,0,0.,50.,0))
            self.advance(55.,lambda:d.stats[metric]>0)
            self.assertGreater(d.stats[metric],0)
            self.assertLessEqual(d.stats[metric],maximum)
            self.assertEqual(d.shots[shot],maximum)
            self.assertFalse(g['loaded'])
            self.assertFalse(self.post(index,ATTACK_GROUND,POINT,0,0.,50.,0))
            self.advance(90.,lambda:g['state']==READY)
            self.assertEqual(g['state'],READY)
            self.assertEqual(d.shots[shot],maximum)
            self.assertTrue(self.post(index,ATTACK_GROUND,POINT,0,0.,50.,0))
            self.assertTrue(g['loaded'])
