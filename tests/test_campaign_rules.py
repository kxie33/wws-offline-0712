"""Exercise the 1219756 campaign catalog in a disposable dock."""
import copy
import unittest
from collections import Counter
import arena_campaign as campaign
import arena_results
import native_bootstrap
import native_msgpack
import port_campaigns as port
import port_changes
import port_items
import port_ships
import port_store
from test_arena_fleet import fleet_scene


def event():
    return dict(battleMode='random',outcome='win',damage=500000,kills=10,
                xp=100000,credits=20000000,crewXP=150000,freeXP=50000,
                planesDown=100,fires=25,floods=25,completed=[],eliteXP=0)


def fit(state,sid):
    data = port_ships._unfitted(True)
    data[3][0].append(1)
    for kind in ('Flags','Camouflage'):
        data[3][1][0].append(next(k for k,v in port_items.ITEMS.items() if v['kind']==kind))
    port_ships._replace(state,sid,data)
    _,rows,(assignment,_) = state['crews']
    assignment[rows[0][0]] = sid
    rows[0] = rows[0][:4]+(10,)+rows[0][5:]


class CampaignRules(unittest.TestCase):
    def test_yamamoto_rank_and_xp_are_independent(self):
        state = native_bootstrap.starter(qa=True)
        rank, xp = 3905306544,3897966512
        for key in (rank,xp):
            port.handle(state,18,2,[key])
        duel = fleet_scene()
        duel.fleet.damage[1002,2001] = Counter(mainAP=40000)
        result = dict(event(),xp=12000)
        cruiser = dict(level=9,species='Cruiser')
        arena_results._campaigns(state,result,cruiser,duel)
        self.assertEqual(port.initial(state)[4][xp][2],12000)
        self.assertEqual(port.initial(state)[4][rank][2],0)
        duel.fleet.damage[1001,2001] = Counter(mainHE=70000)
        arena_results._campaigns(state,result,cruiser,duel)
        self.assertEqual(port.initial(state)[4][rank][2],1)
        arena_results._campaigns(state,dict(result,battleMode='coop'),cruiser,duel)
        self.assertEqual(port.initial(state)[4][xp][2],24000)
        arena_results._campaigns(state,result,dict(cruiser,level=8),duel)
        self.assertEqual(result['completed'],[xp])
        self.assertEqual(port.initial(state)[4][rank][2],1)

    def test_catalog_and_grants_roundtrip(self):
        self.assertEqual(set(campaign.RULES),set(port.TASK_MISSIONS))
        state = native_bootstrap.starter(qa=True)
        state['campaigns'] = {}
        for tid,rule in sorted(campaign.RULES.items()):
            metric,goal,single,stars,conditions,prizes = rule
            result = event()
            sid,ship = next((k,s) for k,s in port_ships.SHIPS.items()
                            if campaign.matches(s,conditions['isMyShip']))
            result['sid'] = sid
            fit(state,sid)
            self.assertIsNone(campaign.value(rule,dict(ship,level=1),result,{},state))
            # Supply positive examples of every event family. Check that each
            # exported filter resolves to a statistic, including compound tasks.
            hits = Counter(dict(damage=500000,kills=10,hits=300,fires=10,floods=5,
                                modules=25,disabled=10,citadel=10,detected=1))
            for key in ('damage','kills','hits','modules','disabled'):
                for weapon in ('main','atba','torps','planes','bomber','tbomber','fire',
                               'flood','air_defense','engine','steering'):
                    hits[key,weapon] = 10
            target = next(s for s in port_ships.SHIPS.values()
                          if campaign.matches(s,conditions[metric]))
            awards = set(campaign.choices(conditions[metric],'achievements')) or campaign.HEROIC
            ribbons = {'RIBBON_'+k:1 for k in ('BURN','FLOOD','DETECTED','BASE_CAPTURE',
                                              'BASE_CAPTURE_ASSIST','BASE_DEFENSE')}
            stats = dict(rank=1,alive=True,targets=[(target,hits)],ribbons=ribbons,
                         awards=awards,potential=1000000,scouting=20000,torps=10)
            self.assertGreater(campaign.value(rule,ship,result,stats,state),0,tid)
            before = copy.deepcopy(state)
            for prize in prizes:
                if prize[0]=='item':
                    self.assertIn(prize[1],port_items.ITEMS)
                campaign.grant(state,result,prize,arena_results._add)
            port_changes.updates(before,state)
        state = port_store.restore(native_msgpack.dumps(state))
        self.assertTrue(dict(state['ships'])[3554555600][0])
        self.assertIn(4211035056,state['dogTags'][1])
        for ident in (4275218128,4187138032):
            self.assertEqual([r[4] for r in state['crews'][1] if r[1]==ident],[15])

    def test_every_mission_can_be_cleared_by_repeating_normal_tasks(self):
        state = native_bootstrap.starter(qa=True)
        duel = fleet_scene()
        duel.fleet.hits[1001,2001] = Counter(mainHE=350,ship=15)
        duel.fleet.damage[1001,2001] = Counter(mainHE=250000,ship=100000)
        catalog = port_ships.SHIPS
        for c in port.CAMPAIGNS:
            for m in c['missions']:
                for tid in m['tasks']:
                    rule = campaign.RULES[tid]
                    if tid==m['main'] or not rule[3]:
                        continue
                    sid,ship = next((k,s) for k,s in catalog.items()
                                    if campaign.matches(s,rule[4]['isMyShip']))
                    result = dict(event(),sid=sid)
                    if (campaign.value(rule,ship,result,campaign.statistics(duel),state) or 0)>0:
                        break
                else:
                    self.fail(m['id'])
                for _ in range(m['stars']):
                    port.handle(state,18,2,[tid])
                    for _ in range(100):
                        arena_results._campaigns(state,result,ship,duel)
                        if tid not in state['campaigns']['activeTasks']:
                            break
                    self.assertNotIn(tid,state['campaigns']['activeTasks'])
                    if port.initial(state)[3][m['id']][1]>=m['stars']:
                        break
                key = m['main']
                port.handle(state,18,5,[key])
                port.handle(state,18,2,[key])
                fit(state,sid)
                arena_results._campaigns(state,dict(event(),sid=sid),dict(level=10,species='Cruiser'),duel)
                self.assertEqual(port.initial(state)[3][m['id']][0],port.COMPLETED)
            self.assertEqual(port.initial(state)[2][c['id']][0],port.COMPLETED)
