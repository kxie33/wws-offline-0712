"""Use the daily launcher's in-memory dock, never the player's save."""
import copy
import os
import tempfile
import struct
import unittest
import test_arena_matchmaking as mm
import port_web
import arena_results


class Asymmetric(unittest.TestCase):
    def setUp(self):
        self.fixture=mm.Matchmaking('test_both_daily_launchers_all_tiers')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        fd,path=tempfile.mkstemp()
        os.close(fd)
        self.addCleanup(os.remove,path)
        self.addCleanup(setattr,port_web,'MODE_FILE',port_web.MODE_FILE)
        port_web.MODE_FILE=path
        self.db=self.fixture.db

    def launch(self,tier,queue=1):
        a=mm.port_arena.Arena(self.db)
        raw='\2\1'+struct.pack('<qqii',self.fixture.ships[tier],queue,0,-1)
        self.assertTrue(a.enqueue(raw))
        return a

    def test_raptor_rescue(self):
        port_web.select_asymmetric('raptor')
        a=self.launch(9)
        for i in range(1,int(a.queue_duration*10)):
            a.queue_update(i/10.)
        a.queue_update(a.queue_duration)
        for _ in range(2):
            a.at-=1
            a.tick()
        a.begin()
        op=a.objectives
        fleet=a.duel.fleet
        c,tender=fleet.ships[1009],fleet.ships[1008]
        self.assertEqual(c.ship['species'],'AirCarrier')
        self.assertFalse(a.duel.fleet_air)
        self.assertEqual(c.hp,int(c.full*.55))
        def advance(dt):
            events=op.tick(op.clock+dt,fleet.ships.values())
            a.duel.apply_objective_bonuses(dt,False)
            return [e.get('voice') for e in events]
        self.assertNotIn('r15',advance(20))
        self.assertEqual(op.repaired,0.)
        tender.driver.position=c.position
        advance(45)
        self.assertFalse(op.underway)
        self.assertGreater(c.hp,c.full*.75)
        tender.driver.position=op.op.start
        advance(10)
        self.assertEqual(op.repaired,45.)
        tender.hp=0
        fleet.ships[1001].driver.position=c.position
        self.assertIn('r15',advance(90))
        self.assertTrue(op.underway)
        self.assertIsNone(op.repair_center)
        c.driver.position=op.op.goal
        advance(1)
        self.assertEqual(op.outcome,'win')
        import operations
        op=operations.Mission(operations.RAPTOR)
        c.hp=0
        self.assertIn('raptor_sunk',advance(1))
        self.assertEqual(op.outcome,'loss')

    def test_open_sea_registers_unique_reinforcements(self):
        port_web.select_asymmetric('annihilation')
        a=self.launch(9)
        self.assertEqual(a.map_key,'00_CO_ocean')
        for i in range(1,int(a.queue_duration*10)):
            a.queue_update(i/10.)
        a.queue_update(a.queue_duration)
        for _ in range(2):
            a.at-=1
            a.tick()
        a.begin()
        d,op=a.duel,a.objectives
        from arena_fleet import WRECK_LIFETIME
        from port_arena import roster,PLAYER_FIELDS
        from arena_codec import message
        for hidden in (True,False):
            rows=roster(a.ship,a.bot,a.extras,hidden)
            self.assertEqual(len(rows),33)
            for row in rows:
                fields=dict((PLAYER_FIELDS[k],v) for k,v in row)
                self.assertEqual(fields['isHidden'],hidden and fields['teamId']==1)
        from port_arena import pack
        participants=a.extras+[op.reinforcements[k] for k in sorted(op.reinforcements)]
        players=roster(a.ship,a.bot,participants,True)
        self.assertEqual(len(players),81)
        self.assertIn(pack(players).encode('hex'),a.scene[1]['data'])
        self.assertEqual(sum(frame['id']==12 for frame in a.scene),18)  # logic + 9 allies + 8 enemies
        for row in players:
            fields=dict((PLAYER_FIELDS[k],v) for k,v in row)
            self.assertEqual(a.public_roster[fields['shipId']][0],fields['id'])
        last={}
        for wave in range(9):
            self.assertEqual(len(d.fleet.ships),max(33,9+8*(wave+1)))
            self.assertEqual(len(d.fleet.living(1)),8)
            self.assertTrue(all(s.ocean is not None for s in d.fleet.living(1)))
            self.assertEqual(len(set(s.ocean for s in d.fleet.ships.values() if s.team and s.ocean)),8*(wave+1))
            for s in d.fleet.living(1):
                self.assertNotIn(s.identity,last)
                self.assertEqual(s.hp,s.full)
                self.assertIn(s.identity,a.public_roster)
                self.assertIn(s.identity,d.sight.profiles)
                d.score(True,s.hp+1,target=s.identity,owner=1001)
                last[s.identity]=s,d.clock
            d.tick(d.clock+1.)
            op.tick(d.clock,d.fleet.ships.values())
            if wave!=8:
                self.assertFalse(op.outcome)
                a.roster_updates()
                if wave>=2:
                    first=2001+(wave-2)*8
                    self.assertGreater(op.next_at-1.-last[first][1],WRECK_LIFETIME)
                    leave=message(18,struct.pack('<I',first))
                    self.assertIn(leave,d.tick(op.next_at-1.))
                    self.assertFalse(d.fleet.living(1))
                    self.assertFalse(a.roster_updates())
                frames=d.tick(op.next_at+.1)
                if wave>=2:
                    self.assertNotIn(leave,frames)
                    self.assertFalse(a.roster_updates())
                enemy=d.fleet.living(1)[0]
                self.assertFalse(enemy.visible)
                x,y,z=d.player.position
                enemy.driver.position=(x,y,z-60.)
                d.tick(d.clock+1.6)
                self.assertTrue(enemy.visible)
                raw='\0'*4+struct.pack('<BBq',0,1,enemy.identity)+'\0'*12
                d.handle(44,raw)
                self.assertEqual(d.goal,enemy.identity)
                op.tick(d.clock,d.fleet.ships.values())
        for attr in ('account','name','avatar'):
            self.assertEqual(len(set(getattr(s,attr) for s in d.fleet.ships.values())),81)
        self.assertEqual((op.outcome,op.sunk,d.kills),('win',72,72))
        from arena_afterbattle import _fleet_players
        self.assertEqual(len(_fleet_players(a,dict(seconds=int(d.clock),xp=0))),81)

    def test_ocean_rotation(self):
        import BattleDefinitions as bd
        for key,tier in [('Standard',3),('Domination',8),('ArmsRace',9)]:
            self.assertIn(bd.OCEAN_MAP,bd.random_map_options(bd.RANDOM_MODES[key]))
            os.environ['WWS0712_BATTLE_MAP']=bd.OCEAN_MAP
            os.environ['WWS0712_RANDOM_BATTLE']=key
            a=self.launch(tier)
            self.assertEqual((a.map_key,a.objectives.mode),(bd.OCEAN_MAP,bd.RANDOM_MODES[key][0]))

    def test_newport(self):
        port_web.select_asymmetric('newport')
        a=self.launch(6)
        self.assertEqual(a.map_key,'s02_Naval_Defense')
        self.assertIn('Auxiliary',[s['species'] for s in a.queue_roster])
        for i in range(1,int(a.queue_duration*10)):
            a.queue_update(i/10.)
        a.queue_update(a.queue_duration)
        self.assertEqual(a.phase,'preparing')
        a.at-=1
        a.tick()
        self.assertEqual(a.phase,'room')
        a.at-=1
        a.tick()
        self.assertEqual(a.phase,'avatar')
        a.begin()
        self.assertEqual(len(a.duel.fleet.ships),33)
        a.at-=60
        a.tick()
        for _ in range(20):
            a.at-=.25
            a.tick()
        self.assertEqual(a.objectives.wave,0)
        ring=a.objectives.native_state()['interactiveZones'][0]
        self.assertEqual(ring['name'],'newport_repair')
        self.assertEqual(ring['radius'],100.)
        op=a.objectives
        fleet=a.duel.fleet
        ships=list(fleet.ships.values())
        self.assertEqual(len(fleet.living(1)),4)
        self.assertEqual(fleet.apply(1001,2005,500,0,'main'),(0,False))
        self.assertEqual(len(set(s.position for s in ships)),33)
        self.assertEqual(abs(op.lanes[0]-op.lanes[1]),1)
        self.assertEqual(abs(op.lanes[1]-op.lanes[2]),1)
        self.assertIn('10s',op.tick(170,ships)[-1]['text'])
        self.assertFalse(op.tick(170.1,ships))
        for t,n in [(180,9),(360,15)]:
            op.deploy_wave(t,ships)
            self.assertEqual(len(fleet.living(1)),n)
            op.tick(t,ships)
        self.assertTrue(fleet.ships[1009].reserve)
        failed=type(op)()
        failed.deploy_wave(600,ships)
        self.assertFalse(failed.success)
        self.assertEqual(len(fleet.living(1)),24)
        op.deploy_wave(590,ships)
        for enemy in fleet.living(1):
            enemy.hp=0
        op.deploy_wave(600,ships)
        self.assertTrue(op.success)
        self.assertFalse(fleet.ships[1009].reserve)
        self.assertEqual(len(fleet.living(1)),2)
        self.assertEqual(op.tick(600,ships)[-1]['voice'],'romeo')
        op.deploy_wave(660,ships)
        self.assertEqual(len(fleet.living(1)),9)
        self.assertEqual(op.tick(660,ships)[-1]['voice'],'assault')
        player=fleet.ships[1001]
        player.driver.position=fleet.ships[1008].position
        player.hp-=1000
        old=player.hp
        a.duel.apply_objective_bonuses(1.,False)
        self.assertGreater(player.hp,old)
        self.assertEqual(player.hp,a.duel.hp)
        fleet.ships[1008].hp=0
        self.assertFalse(list(op.support(fleet,1.)))
        lost=type(op)()
        from collections import namedtuple
        Target=namedtuple('Target','identity team hp position')
        lost.tick(91,[Target(1001,0,100,(0.,0.,0.)),Target(2001,1,100,(550.,0.,-580.))])
        self.assertEqual(lost.outcome,'loss')
        op.tick(1080,ships)
        self.assertIsNone(op.outcome)
        op.tick(op.duration,ships)
        self.assertEqual(op.outcome,'win')

    def test_rosters_and_modes(self):
        for mode,gap,n in [('asymmetric1',2,9),('asymmetric2',3,12)]:
            port_web.select_asymmetric(mode)
            self.check_tiers(mode,gap,n)

    def check_tiers(self,mode,gap,n):
        for tier in xrange(gap+1,12):
            a=self.launch(tier)
            self.assertTrue(a.asymmetric)
            self.assertIn(a.random_battle,('standard','domination'))
            self.assertEqual(len(a.queue_roster),6+n)
            self.assertEqual(len(set(list(a.spawns)+[e['position'] for e in a.extras])),6+n)
            rows=mm.port_arena.roster(a.ship,a.bot,a.extras)
            players=[dict((mm.port_arena.PLAYER_FIELDS[i],v) for i,v in row) for row in rows]
            for field in ('shipId','avatarId','accountDBID','name'):
                self.assertEqual(len(set(p[field] for p in players)),6+n)
            self.assertEqual(mm.Counter((p['teamId'],mm.port_ships.SHIPS[p['shipParamsId']]['level'])
                                       for p in players),{(0,tier):6,(1,tier-gap):n})
            a.begin()
            a.duel.tick(.1)
            self.assertEqual(len(a.duel.fleet.ships),6+n)
            self.assertEqual(port_web.selected_mode(),mode)

    def test_challenge_allows_low_and_high_tiers(self):
        port_web.select_asymmetric('challenge')
        for tier in (1,8,11):
            a=self.launch(tier)
            self.assertEqual(len(a.queue_roster),24)
            allies=[e['ship'] for e in a.extras if not e['team']]
            enemies=[a.bot]+[e['ship'] for e in a.extras if e['team']]
            level=lambda s:mm.port_ships.SHIPS[s['sid']]['level']
            self.assertEqual(map(level,allies),[10]*3)
            self.assertEqual(len(enemies),20)
            self.assertTrue(all(8<=level(s)<=10 for s in enemies))
            self.assertLessEqual(sum(s['species']=='Destroyer' for s in enemies),4)
            self.assertLessEqual(sum(s['species']=='AirCarrier' for s in enemies),2)
            a.begin()
            a.duel.tick(.1)
            self.assertEqual(len(a.duel.fleet.ships),24)

    def test_random_tier_pairs(self):
        for tier,sid in self.fixture.ships.items():
            bot,extras,_=mm.port_arena.random_fleet(sid)
            def levels(side,first):
                return sorted(mm.port_ships.SHIPS[k]['level'] for k in [first]+[
                    e['ship']['sid'] for e in extras if e['team']==side])
            own=levels(0,sid)
            self.assertEqual(own,levels(1,bot['sid']))
            if tier<=2:
                self.assertEqual(own,[tier]*12)
                continue
            if 3<=tier<=5:
                self.assertEqual(set(own),{tier-1,tier,tier+1})
            self.assertEqual(set(own),set(range(min(own),min(own)+3)))
            self.assertIn(tier,own)
            self.assertEqual(own.count(tier),6)

    def test_low_tier_and_cancel(self):
        for mode,minimum in [('asymmetric1',3),('asymmetric2',4)]:
            port_web.select_asymmetric(mode)
            for tier in xrange(1,minimum):
                self.assertEqual(self.launch(tier).phase,'port')
            coop=self.launch(3,2)
            self.assertEqual(len(coop.queue_roster),16)
            self.assertFalse(coop.objectives.score_only)
            self.assertEqual(port_web.selected_mode(),mode)
            self.assertTrue(self.launch(minimum).objectives.score_only)
        port_web.select_asymmetric('random')
        self.assertEqual(len(self.launch(3).queue_roster),24)

    def test_rates(self):
        initial=mm.port_store.read(self.db)
        for mode,rate in [('coop',100),('asymmetric1',110),('asymmetric2',110),('random',120),('challenge',120)]:
            state=copy.deepcopy(initial)
            state['wallet'].update(premiumLeft=0,wowsPremiumLeft=0)
            event=dict(id=1,sid=self.fixture.ships[3],outcome='win',seconds=200,
                       damage=24000,kills=0,battleMode=mode)
            report=arena_results.settle(state,event)
            self.assertEqual((report['credits'],report['xp'],report['freeXP']),
                             (550*rate,10*rate,rate//2))
            self.assertTrue(arena_results.settle(state,event)['duplicate'])

    def test_return_and_full_settlement(self):
        for tier,queue,mode in [(3,1,'asymmetric1'),(4,1,'asymmetric2'),(4,1,'random'),(5,2,'coop'),(8,1,'challenge')]:
            port_web.select_asymmetric('random' if queue==2 else mode)
            a=self.launch(tier,queue)
            a.begin()
            a.phase='running'
            a.battle_started=a.clock()-90.
            a.duel.damage=12000
            a.objectives.scores=[390,350]
            if mode.startswith('asymmetric'):
                a.settle_return_to_port()
            else:
                a.settle('win')
            self.assertEqual(a.report['battleMode'],mode)
            self.assertEqual(a.report['outcome'],'win')
            self.assertEqual(mm.port_store.read(self.db)['arenaHistory'][0]['battleMode'],mode)
