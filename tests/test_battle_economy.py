# coding: utf-8
"""Use isolated 1219756 dock data, with no service or player DB."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import arena_results
import battle_economy as eco
import native_bootstrap
import native_msgpack
import port_boxes
import port_changes
import port_items
import port_store
import reward_board


class Economy(unittest.TestCase):
    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        self.sid = self.state['activeShip']
        self.config = eco.profile(self.state)
        self.config['enabled'] = True
        self.state['battleEconomy'] = self.config

    def finish(self, i=1, **fields):
        event = dict(sid=self.sid, id=i, outcome='win', damage=12000, kills=2, seconds=120)
        event.update(fields)
        return arena_results.settle(self.state, event)

    def test_independent_multipliers_normal_progress_and_replay(self):
        result = self.finish()
        self.assertEqual([result[k] for k in eco.INCOME], [165000, 7000, 600, 8000])
        self.assertEqual(self.state['lootboxes']['lootExp'], 7000)
        self.assertEqual(dict(self.state['ships'])[self.sid][1], 7000)
        self.assertEqual(self.state['arenaTasks']['progress']['offline_experience'], 3000)
        self.assertEqual(self.state['wallet']['credits'], 500225000)
        self.assertEqual(self.state['wallet']['freeXP'], 20000600)
        self.assertEqual([self.state['wallet'][k] for k in eco.CURRENCIES], [100130, 1200015, 100008])
        self.state = port_store.restore(native_msgpack.dumps(self.state))
        before = copy.deepcopy(self.state)
        self.assertTrue(self.finish()['duplicate'])
        self.assertEqual(before, self.state)
        self.assertIn(u'钢铁', arena_results.render(self.state))

    def test_screenshot_rules_and_limits(self):
        values = eco.defaults(True)
        self.assertEqual([values[k] for k in eco.INCOME], [600, 1000, 1000, 800])
        def extra(damage, kills, won):
            return [eco.resource(values, k, damage, kills, won) for k in eco.CURRENCIES]
        self.assertEqual(extra(1999, 0, False), [0, 0, 0])
        self.assertEqual(extra(2000, 0, False), [20, 0, 0])
        self.assertEqual(extra(5999, 0, False), [59, 5, 0])
        self.assertEqual(extra(10000, 3, True), [160, 23, 12])
        self.assertEqual(extra(50000, 6, True), [610, 73, 37])
        self.assertEqual(extra(100000, 18, True), [2010, 303, 252])
        self.config['values'].update(gold_cap=40, gold_daily=75)
        self.finish(1)
        self.assertEqual(self.state['battleRewardsDaily']['gold'], 50)
        self.finish(2)
        self.assertEqual(self.state['battleRewardsDaily']['gold'], 75)
        self.state['battleRewardsDaily']['date'] = '2000-01-01'
        self.finish(3, estimated=True)
        self.assertEqual(self.state['battleRewardsDaily']['gold'], 40)

    def test_signal_stacking_no_double_count_or_inventory_passive_bonus(self):
        self.sid = native_bootstrap.SHIPS[0]  # Eight signal slots.
        del self.state['battleEconomy']
        for key, _, _, _ in eco.SIGNALS:
            self.assertEqual(port_items.ITEMS[key]['kind'], 'Flags')
            self.state['storage'][key] = 20
        result = self.finish()
        self.assertEqual([result[k] for k in eco.INCOME], [55000, 1000, 50, 1000])
        self.assertNotIn('battleEconomy', self.state)
        self.assertNotIn('battleRewardsDaily', self.state)
        for key in (4281167792, 4270682032, 4273827760, 4291653552, 4293750704):
            port_items.apply(self.state, 'InstallFlags', dict(shipID=self.sid, flagsID=key))
        result = self.finish(2)
        self.assertEqual([result[k] for k in eco.INCOME], [66000, 1500, 589, 4330])
        self.state['battleEconomy'] = self.config
        result = self.finish(3)
        self.assertEqual([result[k] for k in eco.INCOME], [198000, 10500, 7062, 34640])
        self.assertEqual(self.state['storage'][4270682032], 19)

    def test_zero_decimal_and_extreme_scales(self):
        self.config['values'].update(credits=0, xp=0, freeXP=115, crewXP=0)
        result = self.finish()
        self.assertEqual([result[k] for k in eco.INCOME], [0, 0, 58, 0])
        self.assertEqual(self.state['lootboxes']['lootExp'], 0)
        self.config['values'].update(credits=10000, xp=10000, freeXP=10000, crewXP=10000)
        self.state['wallet']['credits'] = 0xffffffff - 10
        result = self.finish(2, damage=200000, kills=6)
        self.assertEqual(result['credits'], 10)
        self.assertEqual(result['xp'], 630000)
        self.assertGreater(result['freeXP'], 5000)
        self.assertEqual(self.state['lootboxes']['lootExp'], sum(port_boxes.PRICES))

    def test_first_clear_is_persistent_per_card_and_not_spent_while_paused(self):
        self.config['enabled'] = False
        self.assertEqual(self.finish(battleMode='whale')['xp'], 1000)
        self.assertNotIn('operationClears', self.state)
        self.config['enabled'] = True
        for i, fields in enumerate([dict(estimated=True), dict(outcome='loss'), dict(outcome='left')], 2):
            self.assertNotIn('firstClear', self.finish(i, battleMode='whale', **fields))
        for i, mode in enumerate(('coast_trial', 'line_whale', 'whale', 'summit_whale'), 5):
            result = self.finish(i, battleMode=mode)
            self.assertEqual(result['xp'], (120 + 10 * (i - 5)) * 70)
            self.assertTrue(result['firstClear'])
            prizes = [n for tag, _, n, _ in result['taskLoot'] if tag == 'firstClear']
            self.assertEqual(prizes, list(eco.OPERATIONS[eco.BANDS[mode]][1:]))
        self.state = port_store.restore(native_msgpack.dumps(self.state))
        self.assertNotIn('firstClear', self.finish(9, battleMode='whale'))
        self.assertEqual(len(self.state['operationClears']), 4)
        self.assertIn(u'杀人鲸 140%', arena_results.render(self.state))
        board = reward_board.render(self.state, 'once', '', 'operations')
        self.assertEqual(board.count('/newport?band='), len(eco.BANDS) - 4)
        self.assertNotIn('band=summit&amp;action=whale', board)
        self.assertIn('band=summit&amp;action=newport', board)
        self.assertEqual(self.finish(10, battleMode='random')['modeRate'], 120)

    def test_validation(self):
        for val in ('1.234', '-1', '1e2', 'nan', '100.01', '', ' 0', '1\n'):
            self.assertRaises(ValueError, reward_board.parse, 'xp', val)
        self.assertEqual(reward_board.parse('xp', '0.01'), 1)
        self.assertRaises(ValueError, reward_board.parse, 'gold_step', '0')
        self.assertRaises(ValueError, reward_board.parse, 'share', '101')
        self.assertRaises(ValueError, reward_board.parse, 'coast_rate', '501')
        self.assertRaises(ValueError, reward_board.apply, self.state, dict(action=['buy'], signal=['1'], count=['1']))
        self.assertRaises(ValueError, reward_board.apply, self.state, dict(action=['buy'], signal=['4293750704'], count=['0']))
        self.state['wallet']['credits'] = 0
        self.assertRaises(ValueError, reward_board.apply, self.state, dict(action=['buy'], signal=['4293750704'], count=['1']))
        self.assertFalse(self.state['storage'])


class ExperienceBoxes(unittest.TestCase):
    def test_lifo_with_intervening_grants_and_renewal(self):
        state = port_boxes.seed(native_bootstrap.starter(qa=True), grant_test=True)
        self.addCleanup(setattr, port_boxes.random, 'randrange', port_boxes.random.randrange)
        def claim(draw):
            port_boxes.random.randrange = lambda limit: draw
            port_boxes.apply(state, 'BuyLootbox', dict(type=2))

        def check(kind, draw, expected):
            port_boxes.random.randrange = lambda limit: draw
            before = copy.deepcopy(state)
            port_boxes.handle(state, 1, 25, [kind])
            self.assertEqual(state['wallet']['gold'] - before['wallet']['gold'], expected)
            notice = port_changes.notice(u'')['resourceId']
            self.assertEqual(notice in [c.get('resourceId') for c in port_changes.updates(before,state)], bool(expected))
        claim(99)
        port_boxes._store(state, port_boxes._queue(state) + [5])
        claim(0)
        claim(99)
        self.assertTrue(port_boxes.earn(state, 100, 50000))
        state = port_store.restore(native_msgpack.dumps(state))
        before = copy.deepcopy(state)
        port_boxes.handle(state, 1, 25, [5])
        self.assertEqual(before, state)
        check(2, 49, 150)
        check(5, 99, 100)
        check(5, 0, 3000)
        check(2, 24, 50)
        self.assertEqual(state['boxClaims'], {})
        check(2, 0, 0)

    def test_thresholds_and_old_boxes(self):
        state = port_boxes.seed(native_bootstrap.starter(qa=True), grant_test=True)
        self.addCleanup(setattr, port_boxes.random, 'randrange', port_boxes.random.randrange)
        initial = state['wallet']['gold']
        port_boxes._store(state, [5])
        port_boxes.random.randrange = lambda limit: 4
        port_boxes.handle(state, 1, 25, [5])
        for chance, _ in port_boxes.XP_GOLD:
            port_boxes.random.randrange = lambda limit: chance
            port_boxes.apply(state, 'BuyLootbox', dict(type=1))
            port_boxes.handle(state, 1, 25, [1])
        self.assertEqual(state['wallet']['gold'], initial)
