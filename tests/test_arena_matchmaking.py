# coding: utf-8
"""Daily entry points must never inherit the 1v1 or 2v2 test scene."""
from collections import Counter
import os
import pickle
import sqlite3
import struct
import unittest

from test_arena_duel import HAKURYU
import BattleDefinitions as modes
import native_bootstrap
import port_arena
import port_ships
import port_store


class Matchmaking(unittest.TestCase):
    def setUp(self):
        import port_web,tempfile
        # A saved F8 operation must not turn random queue tests into escort battles.
        fd,path=tempfile.mkstemp()
        os.close(fd)
        self.addCleanup(os.remove,path)
        self.addCleanup(setattr,port_web,'MODE_FILE',port_web.MODE_FILE)
        port_web.MODE_FILE=path
        old=os.environ.copy()
        self.addCleanup(lambda:(os.environ.clear(),os.environ.update(old)))
        for name in list(os.environ):
            if name.startswith('WWS0712_'):
                del os.environ[name]
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
        self.db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
        state=native_bootstrap.starter(qa=False)
        self.ships={1:state['ships'][0][0]}
        for sid,spec in sorted(port_ships.SHIPS.iteritems()):
            if spec['species']=='Cruiser' and (spec['group'] in port_ships.TREE_GROUPS or
                                              sid in port_ships.SUPERSHIPS):
                self.ships.setdefault(spec['level'],sid)
        self.assertEqual(sorted(self.ships),range(1,12))
        state['ships']=[(sid,port_ships._unfitted(True)) for sid in self.ships.values()+[HAKURYU]]
        port_store.save(self.db,state)

    def match(self,sid,queue):
        a=port_arena.Arena(self.db)
        size=12 if queue==1 else 8
        request='\2\1'+struct.pack('<qqii',sid,queue,0,-1)
        self.assertTrue(a.enqueue(request),(sid,queue))
        self.assertEqual(a.team_build_type,0 if queue==1 else 2)
        self.assertEqual(len(a.queue_roster),size*2)
        self.assertEqual(a.map_setting.matchGroup,'pvp' if queue==1 else 'cooperative')
        names,settings=modes.dock_maps()
        self.assertEqual(names[a.map_setting.mapId],a.map_setting.mapName)
        self.assertEqual(sum(vars(row)==vars(a.map_setting) for row in settings),1)
        self.assertEqual(a.battle_type,(10 if a.map_setting.scenario=='Standard' else 0)+
                         (9 if queue==1 else 7))
        ships=[dict((port_arena.PLAYER_FIELDS[i],v) for i,v in row)
               for row in port_arena.roster(a.ship,a.bot,a.extras)]
        self.assertEqual(Counter((r['teamId'],r['isBot']) for r in ships),
                         {(0,False):1,(0,True):size-1,(1,True):size})
        for name in ('shipId','avatarId','accountDBID','name'):
            self.assertEqual(len(set(r[name] for r in ships)),size*2)
        positions=list(a.spawns)+[e['position'] for e in a.extras]
        self.assertEqual(len(set(positions)),size*2)
        if a.terrain:
            self.assertTrue(all(a.terrain.water(p,10.) for p in positions))
        info=a.queue_update(a.queue_duration-2)['sequence'][0]['data'].decode('hex')
        self.assertEqual(ord(info[0]),queue)
        total,available,counts=pickle.loads(info[2:])
        self.assertEqual((total,available,sum(counts.values())),(size*2,)*3)
        return a

    def test_arms_race_is_named_only_in_the_room_without_changing_the_layout(self):
        for scenario, expected in [('ArmsRace',15), ('Domination',7), ('Standard',1)]:
            os.environ['WWS0712_RANDOM_BATTLE']=scenario
            a=self.match(self.ships[11],1)
            a.phase='preparing'
            a.at=a.clock()-1.
            arg=a.tick()['sequence'][0]
            self.assertEqual(arg['name'],'onGameRoomStateInit')
            self.assertEqual(struct.unpack('<hHHH',arg['data'].decode('hex')),
                             (a.map_setting.mapId,19 if expected==1 else 9,1200,expected))
            self.assertEqual(a.map_setting.gameMode,1 if expected==1 else 7)

    def test_both_daily_launchers_all_tiers(self):
        for tier,sid in sorted(self.ships.items()):
            for queue in (1,2):
                os.environ['WWS0712_FLEET']=str(tier%2)
                os.environ['WWS0712_QA_FLEET']='1'
                a=self.match(sid,queue)
                allowed=['standard','domination']
                if queue==1 and tier>=9:
                    allowed.append('arms_race')
                self.assertIn(a.objectives.mode,allowed)
                self.assertEqual([m[0] for m in modes.queue_modes(queue,tier)],allowed)
                following=modes.queue_mode(queue,tier,a.objectives.mode)
                self.assertNotEqual(following[0],a.objectives.mode)
                if queue==2:
                    self.assertEqual(a.ship['sid'],a.bot['sid'])
                    self.assertEqual([e['ship']['sid'] for e in a.extras if e['team']==0],
                                     [e['ship']['sid'] for e in a.extras if e['team']==1])

    def test_author_roll_is_per_match_and_prefers_one_sturdier_enemy(self):
        class Draw(object):
            def __init__(self,n):
                self.n=n
                self.rolls=0
            def randrange(self,stop):
                self.rolls+=1
                assert stop==100
                return self.n
            def sample(self,rows,k):
                assert len(rows)==k==2
                return rows
        self.assertNotIn('蟑螂锅锅',port_arena.BOT_NAMES)
        for n in range(100):
            hp=50 if n%2 else 150
            bot=dict(name=':First:',hp=hp)
            shared=dict(hp=100)
            ally=dict(name=':Ally:',team=0,ship=shared)
            foe=dict(name=':Foe:',team=1,ship=shared)
            draw=Draw(n)
            port_arena.assign_author(bot,[ally,foe],draw)
            self.assertEqual(draw.rolls,1)
            self.assertEqual(ally['name'],':Ally:')
            self.assertEqual(shared,dict(hp=100))
            self.assertEqual(bot['hp'],hp)
            self.assertEqual(bot['name'],':蟑螂锅锅:' if n<70 and hp>100 else ':First:')
            self.assertEqual(foe['name'],':蟑螂锅锅:' if n<70 and hp<100 else ':Foe:')

    def test_author_enemy_only_and_same_name_in_world_fleet_and_results(self):
        import arena_afterbattle, native_msgpack, zlib
        cached={}
        self.assertEqual(len(set(port_arena.BOT_ACCOUNTS.values())),1+len(port_arena.BOT_NAMES))
        self.addCleanup(setattr,port_arena,'AUTHOR_CHANCE_PERCENT',port_arena.AUTHOR_CHANCE_PERCENT)
        for queue,probability in ((2,100),(1,100),(2,0),(1,0)):
            port_arena.AUTHOR_CHANCE_PERCENT=probability
            a=self.match(self.ships[10],queue)
            rows=[dict((port_arena.PLAYER_FIELDS[i],v) for i,v in row)
                  for row in port_arena.roster(a.ship,a.bot,a.extras)]
            names={row['accountDBID']:row['name'] for row in rows if row['isBot']}
            special=[r for r in rows if r['name']==':蟑螂锅锅:']
            self.assertEqual(len(special),int(probability>0))
            for seat in special:
                self.assertEqual((seat['teamId'],seat['isBot']),(1,True))
            self.assertTrue(a.begin()['batchWire'])
            self.assertEqual(names,{v.account:v.name for v in a.duel.fleet.ships.values() if v.account<0})
            report=dict(id=a.identifier,sid=a.ship['sid'],seconds=45,outcome='win',
                        credits=0,xp=0,freeXP=0,crewXP=0)
            data=native_bootstrap.stream('receiveBattleResults',arena_afterbattle.build(a,report))
            results=native_msgpack.loads(zlib.decompress(data['data'].decode('hex')))[5]
            field=arena_afterbattle.FIELDS['player'].index('name')
            self.assertEqual(names,{account:row[field] for account,row in results.items() if account<0})
            # Native results reuse the first name seen for a given account.
            displayed=[cached.setdefault(k,row[field]) for k,row in results.items() if k<0]
            self.assertEqual(sorted(displayed),sorted(names.values()))
            for account,name in names.items():
                self.assertEqual(account,port_arena.BOT_ACCOUNTS[name])

    def test_auto_works_in_private_test_profile_and_legacy_launcher(self):
        os.environ.update(WWS0712_UI_TEST='1',WWS0712_QA_FLEET='1',WWS0712_RANDOM_BATTLE='Auto')
        for queue in (1,2):
            a=self.match(HAKURYU,queue)
            self.assertTrue(a.begin()['batchWire'])
            self.assertEqual(Counter(ship.team for ship in a.duel.fleet.ships.values()),
                             {0:12,1:12} if queue==1 else {0:8,1:8})
        os.environ.pop('WWS0712_RANDOM_BATTLE')
        os.environ['WWS0712_FLEET']='1'
        self.match(self.ships[1],2)

    def test_cooperative_ignores_random_only_scenario_and_map_overrides(self):
        # Ocean is eligible at tier I. Use a high-tier map that cannot win a
        # legitimate draw, so this specifically detects a leaked override.
        os.environ.update(WWS0712_RANDOM_BATTLE='ArmsRace',WWS0712_BATTLE_MAP='40_Okinawa')
        a=self.match(self.ships[1],2)
        self.assertIn(a.objectives.mode,('standard','domination'))
        self.assertNotEqual(a.map_key,'40_Okinawa')
