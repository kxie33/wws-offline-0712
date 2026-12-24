# coding: utf-8
"""Server-only checks for recruitment, assignments and slot-safe battle entry."""
import copy
import os
import sys
import unittest
from collections import Counter

sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','server'))
import native_bootstrap
import native_msgpack
import port_arena
import port_boxes
import port_changes
import port_division as dv
import port_ships
import port_store
import port_web
import test_arena_asymmetric as fixtures


def post(state,action,now=100,**values):
    params={k:[str(v)] for k,v in values.items()}
    params['action']=[action]
    return dv.apply(state,params,now=now)


def create(state):
    state['wallet']['coal']=100000
    post(state,'create',name='Squadron',tag='QA')
    return state['localClan']


def fill(state,level,kind='all'):
    clan=state['localClan']
    for batch in range(4):
        post(state,'refresh',110+batch*5,level=level,kind=kind)
        for c in list(clan['recruitment']['rows']):
            post(state,'recruit_deploy' if len(dv.active(clan))<11 else 'recruit',uid=c['uid'])
            if len(clan['officers'])==12:
                return
    raise AssertionError('Could not fill test fleet')


class Office(unittest.TestCase):
    def test_guest_price_and_exactly_once_payment(self):
        state=native_bootstrap.starter()
        state['ships'].append((dv.ships(8)['Cruiser'][0],port_ships._unfitted(True)))
        clan=create(state)
        saved=dv.ARP_CHANCE
        self.addCleanup(setattr,dv,'ARP_CHANCE',saved)
        dv.ARP_CHANCE=100
        post(state,'refresh',level=8,kind='Cruiser')
        rows=clan['recruitment']['rows']
        regular=rows[0]
        rare,=[o for o in rows if o['sid'] in port_ships.ARP_CREWS]
        self.assertEqual(rare['kind'],'Cruiser')
        price=dv.cost(regular['sid'])
        self.assertEqual((price,dv.cost(rare['sid'])),(1000,4000))
        self.assertEqual(state['wallet']['coal'],100000)
        state['wallet']['coal']=3999
        before=copy.deepcopy(state)
        self.assertRaises(ValueError,post,state,'recruit_deploy',uid=rare['uid'],cost=1)
        self.assertEqual(state,before)
        post(state,'recruit',uid=regular['uid'])
        self.assertEqual(state['wallet']['coal'],2999)
        before=copy.deepcopy(state)
        self.assertRaises(ValueError,post,state,'edit',uid=regular['uid'],replacement=rare['uid'])
        self.assertEqual(state,before)
        state['wallet']['coal']+=1
        post(state,'edit',uid=regular['uid'],replacement=rare['uid'])
        self.assertEqual(state['wallet']['coal'],0)
        self.assertEqual(clan['officers'][0]['sid'],rare['sid'])
        self.assertRaises(ValueError,post,state,'recruit',uid=rare['uid'])
        post(state,'deploy',uid=regular['uid'])
        post(state,'reserve',uid=regular['uid'])
        post(state,'release',uid=regular['uid'],confirm='yes')
        self.assertEqual(state['wallet']['coal'],0)

    def test_only_eligible_rare_batches_and_no_public_draws(self):
        import operation_tiers
        state=native_bootstrap.starter()
        state['ships'].append((dv.ships(11)['Cruiser'][0],port_ships._unfitted(True)))
        clan=create(state)
        self.addCleanup(setattr,dv,'ARP_CHANCE',dv.ARP_CHANCE)
        for chance in (0,100):
            dv.ARP_CHANCE=chance
            for level in range(7,12):
                for kind in ('all','Destroyer','Cruiser','Battleship'):
                    post(state,'refresh',clan.get('recruitment',{}).get('until',100),level=level,kind=kind)
                    rows=clan['recruitment']['rows']
                    pool=dv.ships(level)
                    available=sum(len(v) for k,v in pool.items() if kind in ('all',k))
                    self.assertEqual(len(rows),min(dv.BATCH,available))
                    rare=[o for o in rows if o['sid'] in port_ships.ARP_CREWS]
                    self.assertEqual(len(rare),int(bool(chance and dv.guests(level,kind))))
                    self.assertTrue(all(kind in ('all',o['kind']) for o in rows))
        self.assertEqual({sid for lv in range(8,12) for _,sid in dv.guests(lv,'all')},set(port_ships.ARP_CREWS))
        for band in operation_tiers.BRACKETS:
            draw=operation_tiers.FleetDraw(band,'newport')
            for ids in draw.pools.values():
                self.assertFalse(set(ids).intersection(port_ships.ARP_CREWS))
        for sid in port_ships.ARP_CREWS:
            for n in (8,12):
                _,extras,_=port_arena.random_fleet(sid,n,n==8)
                self.assertFalse(any(e['ship']['sid'] in port_ships.ARP_CREWS for e in extras if not e['team']))

    def test_refresh_uses_ownership_not_research_and_rechecks_on_hire(self):
        state=native_bootstrap.starter()
        clan=create(state)
        high=dv.ships(11)['Cruiser'][0]
        state['ships'].append((high,port_ships._unfitted(False)))
        self.assertEqual(dv.max_level(state),1)
        self.assertRaises(ValueError,post,state,'refresh',level=2)
        self.assertRaises(ValueError,post,state,'refresh',level=1,kind='Destroyer')
        post(state,'refresh',level=1)
        old=clan['recruitment']['rows']
        self.assertEqual(len(set(c['sid'] for c in old)),6)
        self.assertTrue(all(c['kind']=='Cruiser' for c in old))
        state=port_store.restore(native_msgpack.dumps(state))
        clan=state['localClan']
        self.assertRaises(ValueError,post,state,'refresh',103.99,level=1)
        self.assertEqual(clan['recruitment']['rows'],old)
        state['ships'][-1]=(high,port_ships._unfitted(True))
        post(state,'refresh',104,level=11)
        self.assertRaises(ValueError,post,state,'recruit',uid=old[0]['uid'])
        option=clan['recruitment']['rows'][0]
        state['ships'].pop()
        self.assertRaises(ValueError,post,state,'recruit',uid=option['uid'])
        self.assertNotIn('officers',clan)
        self.assertEqual(len(clan['recruitment']['rows']),6)

    def test_all_tiers_and_safe_roster_changes(self):
        state=native_bootstrap.starter()
        state['ships'].append((dv.ships(11)['Battleship'][0],port_ships._unfitted(True)))
        clan=create(state)
        for level in range(1,12):
            post(state,'refresh',level*4,level=level)
            rows=clan['recruitment']['rows']
            self.assertEqual(len(rows),6)
            self.assertTrue(all(port_ships.SHIPS[r['sid']]['level']==level for r in rows))
        fill(state,7)
        first,second=clan['officers'][:2]
        last=clan['officers'][-1]
        self.assertEqual(len(dv.lineup(state)),11)
        self.assertRaises(ValueError,post,state,'deploy',uid=last['uid'])
        post(state,'move',uid=second['uid'],position=1)
        self.assertEqual(dv.lineup(state)[:2],[second,first])
        post(state,'swap',uid=last['uid'],other=first['uid'])
        self.assertEqual((first['slot'],last['slot']),(0,2))
        post(state,'reserve',uid=second['uid'])
        self.assertEqual(last['slot'],1)
        self.assertRaises(ValueError,post,state,'release',uid=last['uid'],confirm='yes')
        post(state,'toggle',standby='yes')
        self.assertEqual(dv.lineup(state),[])
        post(state,'toggle',standby='no')
        self.assertEqual(len(dv.lineup(state)),10)

    def test_supercontainer_chance_and_slot_purchase(self):
        class Draw(object):
            def randrange(self,limit):
                return self.n
        draw=Draw()
        for chance in range(100):
            draw.n=chance
            self.assertEqual(port_boxes.extra_gold(5,None,draw),3000 if chance<4 else 0)
            self.assertEqual(port_boxes.extra_gold(5,3,draw),3000 if chance<4 else 150)
        state=native_bootstrap.starter()
        state['slots']=2000
        state['wallet']['gold']=300
        before=copy.deepcopy(state)
        self.assertTrue(port_ships.apply(state,'BuySlot',{}))
        self.assertEqual(state['slots'],2001)
        self.assertEqual(port_changes.changes(before,state)['moneyGL'],-300)
        self.assertRaises(ValueError,port_ships.apply,state,'BuySlot',{})
        self.assertEqual(state['slots'],2001)


class BattleEntry(unittest.TestCase):
    def setUp(self):
        f=self.fixture=fixtures.Asymmetric('test_newport')
        f.setUp()
        self.addCleanup(f.doCleanups)
        with f.db as db:
            self.state=port_store.read(db)
            create(self.state)
            fill(self.state,8)
            self.state['battleEconomy']=dict(enabled=True)
            port_store.save(db,self.state)

    def launch(self,mode,tier,expected):
        port_web.select_asymmetric('random' if mode=='coop' else mode)
        a=self.fixture.launch(tier,2 if mode=='coop' else 1)
        members=a.objectives.division
        self.assertEqual(len(members),expected,mode)
        roster=[(e['id'],e['ship']['sid']) for e in a.extras if e['id'] in members]
        self.assertEqual(len(roster),expected)
        self.assertEqual(len({members[key]['uid'] for key,_ in roster}),expected)
        for key,sid in roster:
            o=next(o for o in dv.lineup(self.state) if o['uid']==members[key]['uid'])
            self.assertEqual(port_ships.SHIPS[sid]['species'],o['kind'])
            if port_ships.SHIPS[sid]['level']==8:
                self.assertEqual(sid,o['sid'])
        a.begin()
        a.duel.tick(.25)
        self.assertTrue(all(a.duel.fleet.ships[key].ocean.wingman for key,_ in roster))
        return a

    def test_queue_sizes_and_mirrored_tiers(self):
        for mode,tier,count in [('coop',8,7),('asymmetric1',8,5),('asymmetric2',9,5),('challenge',9,3),
                                ('random',3,11),('random',4,11),('random',5,11),('random',8,11),
                                ('random',11,11),('newport',9,6),('raptor',9,6),('coast_hive',6,5)]:
            a=self.launch(mode,tier,count)
            if mode=='random':
                def levels(first,team):
                    return Counter(port_ships.SHIPS[s['sid']]['level'] for s in
                                   [first]+[e['ship'] for e in a.extras if e['team']==team])
                ours=levels(a.ship,0)
                self.assertEqual(ours,levels(a.bot,1))
                if tier<=5:
                    self.assertEqual(ours,{tier-1:3,tier:6,tier+1:3})
        self.assertEqual(port_store.read(self.fixture.db)['localClan'],self.state['localClan'])

    def test_hired_guests_only_use_compatible_seats(self):
        import sekiryu
        clan=self.state['localClan']
        clan['officers']=[]
        self.addCleanup(setattr,dv,'ARP_CHANCE',dv.ARP_CHANCE)
        dv.ARP_CHANCE=100
        for level,kind in ((11,'all'),(9,'Cruiser')):
            post(self.state,'refresh',now=500-level*5,level=level,kind=kind)
            guest,=[o for o in clan['recruitment']['rows'] if o['sid'] in port_ships.ARP_CREWS]
            post(self.state,'recruit_deploy',uid=guest['uid'])
        air,cruiser=dv.lineup(self.state)
        self.assertEqual(air['sid'],sekiryu.SHIP)
        with self.fixture.db as db:
            port_store.save(db,self.state)
        def fleet(mode,tier,queue=1):
            port_web.select_asymmetric(mode)
            a=self.fixture.launch(tier,queue)
            actual={v['uid']:v['sid'] for v in a.objectives.division.values()}
            for e in a.extras:
                if not e['team'] and e['ship']['sid'] in port_ships.ARP_CREWS:
                    self.assertEqual(a.objectives.division[e['id']]['sid'],e['ship']['sid'])
            return a,actual
        a,actual=fleet('random',11)
        self.assertEqual(actual[air['uid']],sekiryu.SHIP)
        a.begin()
        a.duel.tick(.25)
        deck=next(k for k,v in a.objectives.division.items() if v['uid']==air['uid'])
        self.assertTrue(a.duel.fleet_air.wings[deck].groups)
        a,actual=fleet('random',9,2)
        self.assertEqual(actual[cruiser['uid']],cruiser['sid'])
        self.assertNotIn(actual[air['uid']],port_ships.ARP_CREWS)
        self.assertEqual(port_ships.SHIPS[actual[air['uid']]]['species'],'AirCarrier')
        a,actual=fleet('raptor',9)
        self.assertNotIn(air['uid'],actual)
        self.assertEqual(actual[cruiser['uid']],cruiser['sid'])
        a,actual=fleet('random',4)
        self.assertFalse(set(actual.values()).intersection(port_ships.ARP_CREWS))
        self.assertEqual(port_store.read(self.fixture.db)['localClan'],clan)

    def test_only_present_members_are_paid_and_recorded(self):
        a=self.launch('challenge',8,3)
        clan=self.state['localClan']
        before=dv.active(clan)
        key=next(k for k,v in a.objectives.division.items() if v['uid']==before[0]['uid'])
        with self.fixture.db as db:
            post(self.state,'swap',uid=clan['officers'][-1]['uid'],other=before[0]['uid'])
            port_store.save(db,self.state)
        a.duel.fleet.apply(key,2001,4000,'main','test')
        a.duel.damage=500
        a.phase='running'
        a.battle_started=a.clock()-100.
        a.settle('win')
        self.assertEqual(a.report['divisionCredits'],500)
        saved=port_store.read(self.fixture.db)['localClan']['officers']
        self.assertEqual([o['battles'] for o in saved],[1,1,1]+[0]*9)
        self.assertEqual(saved[0]['damage'],4000)
        self.assertEqual(port_ships.SHIPS[saved[0]['lastSortie']['sid']]['level'],10)
        self.assertEqual(port_ships.SHIPS[saved[0]['sid']]['level'],8)

    def test_team_exchange_reaches_running_battle_packets(self):
        a=self.launch('challenge',8,3)
        a.at-=60
        a.tick()
        self.assertEqual(a.phase,'running')
        key=next(iter(a.objectives.division))
        victim=a.duel.fleet.ships[key]
        a.duel.score(False,victim.hp,target=key,owner=2001,source='mainAP')
        lines=[]
        for _ in range(18):
            a.at-=1.
            packets=(a.tick() or {}).get('wireMessages',[])
            for msg in packets:
                data=msg['data'].decode('hex')
                if 'offline_fleet_team' in data:
                    lines.append(data)
        self.assertEqual(len(lines),2)
        self.assertIn(victim.name,lines[0])
        self.assertNotIn(victim.name,lines[1])
        self.assertIn(':AI_',lines[1])

    def test_shared_kill_memory_follows_uid_into_the_next_battle(self):
        a=self.launch('challenge',8,3)
        key,member=next(iter(a.objectives.division.items()))
        self.assertFalse(member['lastSortie'])
        fleet=a.duel.fleet
        fleet.apply(key,2001,1000,'main','mainHE')
        fleet.apply(1001,2001,fleet.ships[2001].hp,'main','mainAP')
        fleet.apply(1001,2002,fleet.ships[2002].hp,'main','mainAP')
        a.phase='running'
        a.battle_started=a.clock()-100.
        a.settle('win')
        saved=port_store.read(self.fixture.db)
        self.state=saved
        pos=next(o['slot'] for o in dv.lineup(saved) if o['uid']==member['uid'])
        post(saved,'move',uid=member['uid'],position='2' if pos==1 else '1')
        with self.fixture.db as db:
            port_store.save(db,saved)
        b=self.launch('challenge',8,3)
        for crew in b.fleet_chat.members.values():
            memory=crew['lastSortie']
            self.assertEqual(memory['jointKills'],int(crew['uid']==member['uid']))
            self.assertEqual(memory['outcome'],'win')
        self.assertFalse(member['lastSortie'])

    def test_incompatible_ships_do_not_change_starter_rooms(self):
        for tier,kinds in ((1,('Cruiser',)),(2,('Cruiser','Destroyer'))):
            expected=sum(o['kind'] in kinds for o in dv.lineup(self.state))
            a=self.launch('random',tier,expected)
            self.assertTrue(all(port_ships.SHIPS[e['ship']['sid']]['level']==tier for e in a.extras))
        with self.fixture.db as db:
            post(self.state,'toggle',standby='yes')
            port_store.save(db,self.state)
        self.launch('random',9,0)
