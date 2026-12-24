"""Exercise the real fleet damage path, without a saved profile."""
import unittest
from test_arena_duel import ArenaCodec, PLAYER, BOT, HAKURYU, SHIMAKAZE, scene
from test_arena_skills import equipped
from arena_air import PREPARING
from arena_fleet import FleetDuel
from arena_talents import YAMAMOTO, HALSEY, FIRST_BLOOD, WARRIOR, DOUBLE_KILL, SUPPORT

YAMATO,MONTANA = 4276041424,4277090288


def battle(captain, sid=YAMATO):
    _,bot,air = scene(sid)
    player = equipped(sid,params=captain)
    extras = [dict(id=2000+i,avatar=i+2,account=-i,name=':Ship%d:'%i,team=1,
                   ship=bot,position=(i*70.,0.,-250.),yaw=0.) for i in range(2,9)]
    d = FleetDuel(ArenaCodec(),player,bot,air,extras,armored=False)
    d.passive_target = True
    return d


def sink(d,target):
    return d.score(True,d.fleet.ships[target].hp+1,target=target,source='fire')


class Legendary(unittest.TestCase):
    def test_real_operation_keeps_talent_progress_across_waves(self):
        import port_web
        from test_arena_asymmetric import Asymmetric
        for captain in (YAMAMOTO,HALSEY):
            fixture=Asymmetric('test_open_sea_registers_unique_reinforcements')
            fixture.setUp()
            self.addCleanup(fixture.doCleanups)
            port_web.select_asymmetric('annihilation')
            a=fixture.launch(9)
            for i in range(1,int(a.queue_duration*10)):
                a.queue_update(i/10.)
            a.queue_update(a.queue_duration)
            for _ in range(2):
                a.at-=1
                a.tick()
            a.ship['crew']=captain
            a.begin()
            d,op=a.duel,a.objectives
            ally=next(s.identity for s in d.fleet.living(0) if s.identity!=PLAYER)
            first=d.fleet.living(1)
            for i,s in enumerate(first):
                d.score(i<3,s.hp,target=s.identity,owner=PLAYER if i<3 else ally)
            self.assertEqual(d.kills,3)
            self.assertEqual(d.main_reload(),1.)
            d.tick(d.clock+1.)
            op.tick(d.clock,d.fleet.ships.values())
            a.roster_updates()
            d.tick(op.next_at+.1)
            second=d.fleet.living(1)
            self.assertEqual(len(second),8)
            for s in second[:3]:
                sink(d,s.identity)
            medals = {FIRST_BLOOD,WARRIOR} if captain==YAMAMOTO else {DOUBLE_KILL,SUPPORT}
            self.assertEqual(d.talents.activated,medals)
            self.assertAlmostEqual(d.talents.main,.66 if captain==YAMAMOTO else .8)

    def test_first_blood_exhausted_and_unlimited(self):
        d = battle(YAMAMOTO)
        c = d.consumables
        self.assertTrue(any(n<0 for n in c.charges.values()))
        finite = next(k for k,n in c.charges.items() if n>0)
        c.charges[finite] = 0
        expected = {k:n+int(n>=0) for k,n in c.charges.items()}
        out = sink(d,BOT)
        self.assertIn(d.w.method('Vehicle','onSkillActivated',[FIRST_BLOOD]),out)
        self.assertEqual(c.charges,expected)
        sink(d,2002)
        self.assertEqual(c.charges,expected)
        d = battle(YAMAMOTO)
        d.trainer.toggle(d,8)
        expected = {k:n+int(n>=0) for k,n in d.trainer.saved_charges.items()}
        sink(d,BOT)
        d.trainer.toggle(d,8)
        self.assertEqual(d.consumables.charges,expected)

    def test_first_blood_is_global_and_allows_simultaneous_sinks(self):
        for delay,active in ((.7,True),(.71,False)):
            d = battle(YAMAMOTO)
            ally = dict(id=1002,avatar=32,team=0,account=-32,name=':Ally:',ship=d.fleet.ships[BOT].ship)
            d.add_reinforcement(ally,(-400.,0.,0.),0.)
            d.score(False,d.enemy_full,target=BOT,owner=1002)
            d.clock=delay
            sink(d,2002)
            self.assertEqual(FIRST_BLOOD in d.talents.activated,active)
            self.assertEqual(d.kills,1)

    def test_second_wind_once_and_healing_window(self):
        d = battle(YAMAMOTO)
        d.score(False,int(.7*d.full),source='mainAP')
        before = d.hp
        for key in range(2001,2005):
            sink(d,key)
        self.assertEqual(d.talents.main,1.)
        d.clock = 11.
        d.gun_ready[0]=21.
        out=sink(d,2005)
        self.assertIn(d.w.method('Vehicle','onSkillActivated',[WARRIOR]),out)
        self.assertAlmostEqual(d.gun_ready[0],17.6)
        d.tick(12.)
        self.assertEqual(d.hp,before+int(.004*d.full))
        self.assertEqual(d.fleet.ships[PLAYER].hp,d.hp)
        sink(d,2006)
        self.assertEqual(d.talents.heal_until,131.)
        self.assertAlmostEqual(d.main_reload(),.66)
        self.assertEqual(d.player_reload(),1.)
        d.talents.recover(d,12.)  # zero elapsed time
        d.clock=145.
        d.talents.recover(d,12.)
        self.assertEqual(d.hp,before+int(.48*d.full))
        self.assertEqual(d.stats['restored'],d.hp-before)
        self.assertLessEqual(d.consumables.recoverable,d.full-d.hp)
        d.hp=0
        self.assertFalse(d.talents.recover(d,130.))
        self.assertEqual(d.hp,0)

    def test_torpedoes_and_aircraft_service(self):
        for sid in (SHIMAKAZE,HAKURYU):
            d=battle(YAMAMOTO,sid)
            d.clock=5.
            if d.air.groups:
                g=d.air.groups[0]
                g.update(state=PREPARING,ready_at=55.)
                prep=d.air.prep_factor
            else:
                d.tube_ready[0]=55.
            for key in range(2001,2006):
                sink(d,key)
            if d.air.groups:
                self.assertAlmostEqual(d.air.prep_factor,prep*.84)
                self.assertAlmostEqual(g['ready_at'],47.)
            else:
                self.assertAlmostEqual(d.tube_ready[0],47.)
                d.reload_group(0)
                self.assertAlmostEqual(d.tube_ready[0],5.+.84*d.torp_reload)

    def test_halsey_accumulates_actual_damage_and_counts_each_hull_once(self):
        d=battle(HALSEY,MONTANA)
        for key in range(2001,2007):
            threshold=(d.fleet.ships[key].full+4)//5
            d.score(True,threshold-1,target=key)
            if key<2006:
                d.score(True,5,target=key,source='flood')
        self.assertEqual(len(d.talents.support),5)
        self.assertEqual(d.main_reload(),1.)
        out=d.score(True,1,target=2006,source='fire')
        self.assertIn(d.w.method('Vehicle','onSkillActivated',[SUPPORT]),out)
        self.assertAlmostEqual(d.main_reload(),.8)
        self.assertAlmostEqual(d.torpedo_reload(),.9)
        d.score(True,threshold,target=2007)
        d.player.reload_factor=.9
        self.assertAlmostEqual(d.main_reload(),.72)
        self.assertAlmostEqual(d.torpedo_reload(),.81)

    def test_double_strike_stacks_and_leaves_gun_bloom_alone(self):
        d=battle(HALSEY,MONTANA)
        own=d.fleet.ships[PLAYER]
        normal=d.sight.limits(own)
        for t,key in ((0,BOT),(10.1,2002),(20.1,2003),(70.,2004),(80.,2005)):
            d.clock=t
            sink(d,key)
            if key==2002:
                self.assertNotIn(DOUBLE_KILL,d.talents.activated)
        for base,boosted in zip(normal,d.sight.limits(own)):
            self.assertAlmostEqual(boosted,base*.81)
        d.sight.fired(PLAYER)
        self.assertGreaterEqual(d.sight.limits(own)[0],d.guns['distance']*.03)
        other=battle(HALSEY,MONTANA)
        self.assertEqual(other.talents.concealment,1.)

    def test_ordinary_commander_and_posthumous_kills(self):
        for who in (None,YAMAMOTO,HALSEY):
            d=battle(who)
            if who:
                d.score(False,d.hp,settle=False)
            for key in range(2001,2007):
                sink(d,key)
            self.assertFalse(d.talents.activated)
