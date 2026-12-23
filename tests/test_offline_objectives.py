# coding: utf-8
"""Settlement and campaign checks using isolated 0.7.12 docks."""
import copy
import unittest

import arena_results
import epoch_campaign as epoch
import native_bootstrap
import native_msgpack
import port_boxes
import port_changes
import port_items
import port_store
import port_tasks
import task_board


class Objectives(unittest.TestCase):
    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        self.sid = self.state['activeShip']

    def settle(self, number, **fields):
        event = dict(id=number, sid=self.sid, seconds=123, damage=0, kills=0,
                     outcome='win', battleMode='random')
        event.update(fields)
        return arena_results.settle(self.state, event)

    def reload(self):
        self.state = port_store.restore(native_msgpack.dumps(self.state))

    def test_legacy_progress_paid_once_and_month_change(self):
        start, stop = port_tasks.window()
        self.state['arenaTasks'] = dict(start=start, progress=dict(
            offline_sorties=3, offline_experience=3000, offline_personal=10))
        before = copy.deepcopy(self.state)
        self.assertIn(u'下场结算补发', task_board.render(self.state).decode('utf8'))
        self.assertEqual(port_tasks.initial(self.state)[0]['tasks']['offline_experience']
                         ['desc']['name']['zh_cn'].count('3000/3000'), 1)
        self.assertEqual(before, self.state)
        self.assertNotIn('taskLoot', self.settle(1, outcome='left'))
        result = self.settle(2)
        self.assertEqual(result['taskLoot'], [['offline_sorties','gold',30,1],
                         ['offline_experience','credits',60000,3],['offline_personal','freeXP',1000,1]])
        self.reload()
        self.assertEqual(self.state['arenaHistory'][0],result)
        self.assertTrue(self.settle(2)['duplicate'])
        self.assertNotIn('taskLoot', self.settle(3))
        self.assertEqual(port_tasks.monthly(self.state,stop)['progress'], {})
        self.assertEqual(self.state['arenaTasks']['paid']['offline_experience'], 3)
        port_tasks.advance(self.state, dict(outcome='loss', xp=1000, damage=0, kills=0),
                           stop, arena_results._add)
        self.assertEqual(self.state['arenaTasks']['paid'], {'offline_experience':1})

    def test_challenges_multiple_milestones_and_operation_victories(self):
        report = self.settle(1, damage=650000, kills=13, fires=21, planesDown=45)
        loot = {key:amount for key, _, amount, _ in report['taskLoot']}
        self.assertEqual(loot, dict(offline_salvos=1500,offline_hunt=100000,offline_fire=60000,
                                    offline_aa=900,offline_experience=60000))
        self.assertIn(u'全局经验 +2,400',port_tasks.receipt(report))
        self.assertEqual(self.state['lootboxes']['lootExp'],report['xp'])
        self.settle(2, battleMode='whale', outcome='draw')
        self.settle(3, battleMode='newport', outcome='loss')
        self.settle(4, battleMode='line_aegis')
        self.settle(5, battleMode='newport')
        self.assertNotIn('offline_ops', self.state['arenaTasks']['paid'])
        self.assertIn(['offline_ops','gold',50,1], self.settle(6,battleMode='whale')['taskLoot'])

    def test_estimated_outcome_has_income_but_no_final_rank_or_operation_win(self):
        result = self.settle(1, battleMode='whale', estimated=True, damage=100000)
        self.assertGreater(result['credits'],0)
        self.assertEqual(self.state['arenaTasks']['progress']['offline_ops'],0)
        earned = epoch.metrics(result,dict(rank=1),2900)
        self.assertEqual((earned['wins'],earned['top3'],earned['top5']), (0,0,0))
        self.assertEqual(earned['damage'],100000)

    def test_boxes_renew_on_next_real_result_only(self):
        boxes = self.state['lootboxes']
        boxes.update(boughtToday=0, lootExp=sum(port_boxes.PRICES))
        for kind in (1,2,34):
            self.assertTrue(port_boxes.apply(self.state,'BuyLootbox',dict(type=kind)))
        queue = list(port_boxes._queue(self.state))
        port_boxes.refresh(self.state,boxes['dropAt']+36000)
        self.assertEqual(boxes['boughtToday'],3)
        self.settle(1,outcome='left')
        self.assertEqual(boxes['boughtToday'],3)
        before = copy.deepcopy(self.state)
        report = self.settle(2,damage=90000)
        self.assertTrue(report['boxRenewed'])
        self.assertEqual(port_changes.changes(before,self.state)['lootboxes']['boughtToday'],0)
        self.assertEqual(boxes['lootExp'],report['xp'])
        self.assertEqual(port_boxes._queue(self.state),queue)
        self.assertTrue(port_boxes.apply(self.state,'BuyLootbox',dict(type=1)))
        self.reload()
        self.assertTrue(self.settle(2)['duplicate'])
        self.assertEqual(self.state['lootboxes']['boughtToday'],1)
        self.assertEqual(self.state['lootboxes']['lootExp'],report['xp']-port_boxes.PRICES[0])

    def play(self, level, kind, stats=None, **data):
        result = dict(outcome='win')
        result.update(data)
        epoch.advance(self.state,result,dict(level=level,species=kind),stats or {},
                      25000,arena_results._add)
        return result.get('taskLoot', [])

    def test_chapter_gate_and_ship_restrictions(self):
        self.assertFalse(self.play(5,'Battleship',damage=600000,kills=10))
        self.assertNotIn('epochProgress',self.state)
        self.play(4,'Battleship',damage=600000,kills=10,mainHits=205,credits=750000,xp=6500)
        self.assertEqual(set(self.state['epochProgress']),{644,645,646,648})
        self.assertEqual(self.play(4,'Battleship'),[[652,'boxes',1,1]])
        self.reload()
        self.assertNotIn(653,self.state['epochProgress'])
        # The same sortie completes an old side objective and a new one.
        self.assertEqual(self.play(3,'Cruiser',xp=6500),[[649,'signals',5,1],[658,'signals',6,1]])
        self.assertEqual(self.state['epochProgress'][653],1)
        self.assertNotIn(662,self.state['epochProgress'])
        self.assertFalse(self.play(3,'Cruiser',xp=6500))

    def test_all_objectives_pay_once_and_survive_save(self):
        self.state['campaigns'] = dict(activeTasks=[4286988208], taskProgress={4286988208:2})
        before = copy.deepcopy(self.state)
        row = {('damage','main'):2000000,('damage','torps'):1000000,'citadel':25}
        stats = dict(rank=3,scouting=300000,potential=17000000,targets=[({},row)],
                     ribbons=dict(RIBBON_BASE_CAPTURE=3,RIBBON_BASE_CAPTURE_ASSIST=5))
        data = dict(damage=2000000, kills=40, xp=90000, crewXP=60000, credits=8000000,
                    mainHits=1800, torpedoHits=30, secondaryHits=1000, fireDamage=90000, fires=70)
        paid = []
        for ch in epoch.CHAPTERS:
            for kind in ('Battleship','Cruiser','Destroyer','AirCarrier'):
                level = next(t for t in ch.levels if t%2==0)
                for i in range(19):
                    paid.extend(self.play(level,kind,stats,**data))
            self.reload()
        tasks = [t for ch in epoch.CHAPTERS for t in ch.tasks]
        self.assertEqual([t.number for t in tasks],range(644,694))
        self.assertEqual(self.state['epochProgress'],{t.number:t.goal for t in tasks})
        self.assertEqual(len(paid),51)
        self.assertEqual(port_boxes._queue(self.state),[34]*30+[port_boxes.SUPER])
        for flag,item in epoch.SIGNALS.items():
            self.assertEqual(port_items.ITEMS[item]['kind'],'Flags')
            self.assertEqual(self.state['storage'][item] - before['storage'].get(item,0),
                             sum(t.count for t in tasks if t.signal==flag))
        self.assertTrue(port_changes.updates(before,self.state))
        self.assertFalse(self.play(10,'AirCarrier',stats,**data))
        self.assertEqual(before['campaigns'],self.state['campaigns'])

    def test_board_read_only_and_rank(self):
        self.assertEqual(epoch.metrics(dict(outcome='win'),dict(rank=4),1)['top3'],0)
        self.assertEqual(epoch.metrics(dict(outcome='loss'),dict(rank=5),1)['top5'],1)
        before = copy.deepcopy(self.state)
        self.assertEqual(task_board.render(self.state,'<bad>'),task_board.render(self.state))
        self.assertIn(u'行动胜场',task_board.render(self.state).decode('utf8'))
        for i,ch in enumerate(epoch.CHAPTERS,1):
            page = task_board.render(self.state,str(i)).decode('utf8')
            self.assertIn(ch.title,page)
            self.assertEqual(page.count('<tr class='),len(ch.tasks))
            self.assertEqual(page.count(u'完成上一章后开启'),int(i>1))
        self.assertEqual(before,self.state)
