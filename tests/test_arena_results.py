# coding: utf-8
"""Settlement tests. Only synthetic profiles and in-memory serialization."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import arena_results as results
import native_bootstrap
import native_msgpack
import port_boxes
import port_campaigns
import port_changes
import port_store
import port_tiny


class ArenaResultsTests(unittest.TestCase):
    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        self.sid = self.state['activeShip']

    def finish(self, number=1, **changes):
        event = dict(id=number, sid=self.sid, outcome='win', seconds=123, kills=2, damage=12000.5)
        event.update(changes)
        return results.settle(self.state, event)

    def reload(self):
        self.state = port_store.restore(native_msgpack.dumps(self.state))

    def activate(self, *tasks):
        for tid in tasks:
            port_campaigns.handle(self.state, 18, 2, [tid])

    def test_dock_delta_after_win_draw_loss(self):
        xp = 0
        for i, (outcome, earned) in enumerate((('win', 1000), ('draw', 825), ('loss', 750))):
            before = copy.deepcopy(self.state)
            result = self.finish(i, outcome=outcome)
            self.assertEqual(result['xp'], earned)
            self.assertEqual(result['credits'], 5000 + 50 * earned)
            self.assertEqual(result['freeXP'], earned // 20)
            self.assertEqual(result['crewXP'], earned)
            xp += earned
            self.assertEqual(dict(self.state['ships'])[self.sid][1], xp)
            bonus = (20000, 0, 70000)[i]
            self.assertEqual(sum(n for _, currency, n, _ in result.get('taskLoot', [])
                                 if currency == 'credits'), bonus)
            self.assertEqual(self.state['wallet']['credits'], before['wallet']['credits'] + result['credits'] + bonus)
            self.assertEqual(self.state['wallet']['gold'] - before['wallet']['gold'], (0, 0, 30)[i])
            delta = port_changes.changes(before, self.state)
            self.assertEqual(delta['moneyCR'], result['credits'] + bonus)
            self.assertEqual(delta['moneyXP'], result['freeXP'])
            self.assertEqual(delta['changedShips'], {self.sid: {'exp': xp}})
            self.assertEqual(delta['lootboxes']['lootExp'], xp)
            self.assertEqual(delta['changedCrews'][2]['exp'], xp if xp < 1500 else xp - 1500)
            self.assertEqual(port_tiny.loads(port_tiny.dumps(delta)), delta)
            self.assertEqual(port_changes.updates(before, self.state)[0]['name'], 'receiveChanges')
        self.assertEqual(self.state['crews'][1][1][4], 2)

    def test_early_exit_and_duplicate_even_after_reload_and_eviction(self):
        self.activate(4286988208)
        before = copy.deepcopy(self.state)
        left = self.finish(1789000000000, outcome='left')
        self.assertFalse(any(left[k] for k in ('credits', 'xp', 'freeXP', 'eliteXP', 'crewXP')))
        self.assertEqual(port_changes.updates(before, self.state), [])
        self.assertEqual(dict((k, v) for k, v in self.state.items() if k != 'arenaHistory'), before)
        self.assertTrue(self.finish(1789000000000)['duplicate'])
        for i in range(1, results.HISTORY + 3):
            self.finish(1789000000000 + i)
        self.reload()
        self.assertEqual(len(self.state['arenaHistory']), results.HISTORY)
        before = copy.deepcopy(self.state)
        for event_id in (1789000000000, 1789000000001, before['arenaHistory'][0]['id']):
            replay = self.finish(event_id)
            self.assertTrue(replay['duplicate'])
            self.assertEqual(replay['credits'], 0)
            self.assertEqual(self.state, before)

    def test_reject_malformed_and_unowned_without_mutation(self):
        before = copy.deepcopy(self.state)
        for field, value in (('sid', 3553540080), ('outcome', 'unknown'), ('damage', float('nan')),
                             ('damage', float('inf')), ('damage', -1), ('kills', False),
                             ('kills', 2.5), ('seconds', -1), ('id', 2 ** 64), ('id', True)):
            self.assertRaises(ValueError, self.finish, **{field: value})
            self.assertEqual(self.state, before)

    def test_elite_and_retraining_with_clan_and_premium(self):
        self.state['localClan'] = dict(base=dict(university=6, academy=5, design_department=6))
        self.state['wallet'].update(premiumLeft=123, wowsPremiumLeft=123)
        row = list(self.state['crews'][1][1])
        row[4] = 20
        row[8:11] = [3000, 1000, 1]
        self.state['crews'][1][1] = tuple(row)
        first = self.finish()
        self.assertEqual(first['xp'], 1650 * 105 // 100)
        self.assertEqual(first['credits'], 82500)
        self.assertEqual(first['freeXP'], first['xp'] * 125 // 2000)
        self.assertEqual(first['crewXP'], 1815)
        self.assertEqual(first['eliteXP'], 0)
        self.assertEqual(self.state['crews'][1][1][8:11], (3000, 2815, 1))
        second = self.finish(2)
        self.assertEqual(self.state['crews'][1][1][8:11], (0, 0, 0))
        self.assertEqual(second['eliteXP'], 1630)
        self.assertEqual(self.state['wallet']['eliteXP'], 3001630)

    def test_no_crew_and_dock_integer_caps(self):
        self.state['crews'][2][0].pop(2)
        self.state['wallet'].update(credits=0xffffffff - 100, freeXP=0xffffffff)
        sid, row = self.state['ships'][1]
        self.state['ships'][1] = sid, (True, 0xffffffff - 1) + row[2:]
        before = copy.deepcopy(self.state)
        summary = self.finish()
        self.assertEqual((summary['crewXP'], summary['credits'], summary['freeXP'], summary['xp']),
                         (0, 100, 0, 1))
        self.assertEqual(self.state['crews'], before['crews'])
        self.assertTrue(port_changes.updates(before, self.state))

    def test_monthly_objectives_and_daily_containers(self):
        self.state['lootboxes'].update(dropAt=1, boughtToday=3)
        self.state['arenaTasks'] = dict(start=0, progress={'offline_sorties': 3})
        self.finish()
        self.assertEqual(self.state['arenaTasks']['progress']['offline_sorties'], 1)
        self.assertEqual(self.state['lootboxes']['boughtToday'], 0)
        self.assertEqual(self.state['lootboxes']['lootExp'], 1000)
        self.finish(2)
        self.assertTrue(port_boxes.apply(self.state, 'BuyLootbox', {'type': 1}))
        for i in range(3, 15):
            self.finish(i, damage=200000)
        self.assertEqual(self.state['lootboxes']['lootExp'], sum(port_boxes.PRICES[1:]))
        self.assertEqual(self.state['lootboxes']['inStorage'], 1)
        self.assertEqual(self.state['arenaTasks']['progress'],
                         dict(offline_sorties=3, offline_experience=3000, offline_personal=10,
                              offline_salvos=1000000, offline_hunt=28, offline_ops=0,
                              offline_aa=0, offline_fire=0))

    def test_campaign_tier_single_battle_reselect_and_once_only_loot(self):
        kills, xp = 4286988208, 4285939632
        self.activate(kills, xp)
        self.finish(sid=native_bootstrap.SHIPS[0], damage=150000, kills=6)
        self.assertNotIn('taskProgress', self.state['campaigns'])
        self.finish(2)
        self.reload()
        self.finish(3)
        snapshot = port_campaigns.initial(self.state)
        self.assertEqual(snapshot[4][kills], (port_campaigns.ACTIVATED, False, 4))
        self.assertEqual(snapshot[4][xp], (port_campaigns.ACTIVATED, False, 1000))
        before = copy.deepcopy(self.state)
        r = self.finish(4, damage=52000)
        self.assertEqual(r['completed'], [kills, xp])
        self.assertEqual(r['freeXP'], 100 + 200)
        self.assertEqual(port_changes.changes(before, self.state)['storage'], {4284653488: 10})
        self.assertEqual(self.state['campaigns']['activeTasks'], [])
        self.assertEqual(port_campaigns.initial(self.state)[4][kills], (port_campaigns.OPENED, True, 0))
        mission = port_campaigns.TASK_MISSIONS[kills]
        self.assertEqual(self.state['campaigns']['missionStars'][mission['id']], mission['stars'])
        port_campaigns.handle(self.state, 18, 5, [mission['main']])
        self.activate(kills, mission['main'])
        repeat = self.finish(5, kills=5)
        self.assertEqual(repeat['freeXP'], repeat['xp'] // 20)
        self.assertEqual(self.state['campaigns']['activeTasks'], [mission['main']])

    def test_operation_tier_survives_profile_restore(self):
        self.finish(battleMode='coast_narai')
        self.reload()
        self.assertIn(u'III–VI 级 · 那莱 100%', results.render(self.state))

    def test_fleet_html_is_read_only_and_newest_first(self):
        self.assertIn(u'暂无对局记录', results.render(self.state))
        self.finish()
        self.finish(2, outcome='left')
        self.reload()
        before = copy.deepcopy(self.state)
        html = results.render(self.state)
        self.assertIsInstance(html, unicode)
        self.assertLess(html.index(u'提前离开'), html.index(u'胜利'))
        for text in (u'白龙', u'本月任务', u'12,000', u'2:03'):
            self.assertIn(text, html)
        self.assertEqual(self.state, before)

    def test_coop_income_and_kill_grants_are_reachable_without_premium(self):
        # Start with each preceding mission cleared. Check every rule in
        # isolation using the US tier X starter to satisfy both ship filters.
        unlocked = [m['main'] for c in port_campaigns.CAMPAIGNS for m in c['missions']]
        checked = 0
        for tid, task in results.TASKS.items():
            metric, target, single, stars, filters, prizes = task
            if ('COOPERATIVE' not in filters['isBattleType']['battleTypes'] or
                    not (metric.startswith('isTotal') or metric == 'isKillShips') or
                    prizes[0][0] not in ('item','FREE_XP','CREDITS')):
                continue
            checked += 1
            amount = prizes[0][-1]
            grant = prizes[0][1] if prizes[0][0]=='item' else {'FREE_XP':'freeXP','CREDITS':'credits'}[prizes[0][0]]
            self.state = native_bootstrap.starter(qa=True)
            self.state['campaigns'] = dict(lootedTasks=list(unlocked))
            self.activate(tid)
            for i in range(1 if single else 25):
                before = copy.deepcopy(self.state)
                summary = self.finish(i, sid=native_bootstrap.SHIPS[2], damage=400000, kills=6)
                if summary['completed']:
                    break
            self.assertEqual(summary['completed'], [tid], tid)
            if isinstance(grant, str):
                base = dict(credits=570000, freeXP=565)
                self.assertEqual(summary[grant], base[grant] + amount, tid)
            else:
                self.assertEqual(self.state['storage'][grant], amount, tid)
            self.assertTrue(port_changes.updates(before, self.state), tid)
        self.assertEqual(checked,22)


if __name__ == '__main__':
    unittest.main()
