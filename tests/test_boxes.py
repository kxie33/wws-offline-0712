"""Native container claims and rewards, tested entirely in memory."""
import binascii
import cPickle
import copy
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import native_bootstrap
import native_msgpack
import port_boxes as boxes
import port_tiny


class TestBoxes(unittest.TestCase):
    def setUp(self):
        self.s = boxes.seed(native_bootstrap.starter(qa=True), grant_test=True)

    def claim(self, kind, draw=99):
        class FixedDraw(object):
            def randrange(self,limit):
                return draw
        before = copy.deepcopy(self.s)
        self.assertTrue(boxes.apply(self.s, 'BuyLootbox', {'type': kind},FixedDraw()))
        changes = boxes.changes(before, self.s)
        self.assertEqual(port_tiny.loads(port_tiny.dumps(changes))['lootboxes'], self.s['lootboxes'])
        calls = boxes.notifications(before, self.s)
        self.assertEqual(calls[0]['name'], 'onChangeLootbox')
        actual = self.s['lootboxes']['curBoxType']
        self.assertEqual(binascii.unhexlify(calls[0]['data']), '\x03add' + chr(actual) + chr(actual==5))

    def open_box(self, kind):
        before = copy.deepcopy(self.s)
        calls = boxes.handle(self.s, 1, 25, [kind])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]['name'], 'onGetLootboxRewards')
        self.assertEqual(boxes.notifications(before, self.s), [])
        raw = binascii.unhexlify(calls[0]['data'])
        self.assertEqual(ord(raw[0]), len(raw) - 1)
        self.assertLess(len(raw), 255)
        return cPickle.loads(raw[1:])

    def test_all_choices(self):
        for kind in (1, 2, 3, 4, 34):
            self.s = boxes.seed(native_bootstrap.starter(qa=True), grant_test=True)
            self.claim(kind)
            before = copy.deepcopy(self.s)
            actual, rewards = self.open_box(kind)
            self.assertEqual(actual, kind)
            self.assertTrue(1 <= len(rewards) <= 3)
            for tag, params in rewards:
                if tag == 'Item':
                    key = params['idx']
                    count = self.s['storage'][key] - before['storage'].get(key, 0)
                else:
                    self.assertEqual(tag, 'ResAdd')
                    key = {0: 'credits', 16: 'freeXP'}[params['type']]
                    count = self.s['wallet'][key] - before['wallet'][key]
                self.assertEqual(count, params['count'])
            self.assertEqual(self.s['lootboxes']['inStorage'], 0)
            self.assertEqual(self.s['lootboxes']['curBoxType'], 0)
            after = copy.deepcopy(self.s)
            self.assertEqual(self.open_box(kind), (0, None))
            self.assertEqual(after, self.s)

    def test_super_is_awarded_not_requested(self):
        for kind,threshold in ((1,3),(2,3),(3,3),(4,12),(34,3)):
            self.s = boxes.seed(native_bootstrap.starter(qa=True), grant_test=True)
            self.claim(kind,threshold)
            self.claim(kind,threshold-1)
            self.assertEqual(self.s['boxQueue'],[kind,5])
            self.assertTrue(self.s['lootboxes']['isLucky'])
            self.assertEqual(self.open_box(kind),(0,None))
            self.s = native_msgpack.loads(native_msgpack.dumps(self.s))
            actual,rewards = self.open_box(5)
            self.assertEqual(actual,5)
            self.assertEqual(len(rewards),3)
            self.assertEqual(self.open_box(kind)[0],kind)
        import arena_campaign
        arena_campaign.grant(self.s,{},('box','EPIC',2),None)
        self.assertEqual(self.s['boxQueue'],[5,5])

    def test_rewards_vary_and_have_valid_unique_items(self):
        import port_items
        rng = random.Random(93)
        for kind in (1,2,3,4,5,34):
            samples=set()
            for _ in range(100):
                rewards=boxes.roll(kind,rng)
                samples.add(tuple(rewards))
                self.assertEqual(len(rewards),len(set(row[:2] for row in rewards)))
                for tag,key,count in rewards:
                    self.assertGreater(count,0)
                    if tag=='Item':
                        self.assertIn(port_items.ITEMS[key]['kind'],('Flags','Ability'))
            self.assertGreater(len(samples),5)

    def test_native_timer_never_erases_claims_or_partial_xp(self):
        self.claim(2)
        b = self.s['lootboxes']
        b['dropAt']=90000
        boxes.refresh(self.s,1000)
        self.assertEqual(b['dropAt'],11800)
        boxes.refresh(self.s,11799)
        self.assertEqual((b['boughtToday'],b['lootExp']),(1,35000))
        boxes.refresh(self.s,11800)
        self.assertEqual((b['boughtToday'],b['lootExp'],b['dropAt']),(1,35000,22600))
        boxes.refresh(self.s,55001)
        self.assertEqual(b['dropAt'],65800)
        self.assertEqual((b['boughtToday'],b['lootExp']),(1,35000))
        self.assertEqual(self.open_box(2)[0],2)

    def test_three_claims_and_restart(self):
        for kind, remaining in [(1, 35000), (3, 24500), (4, 0)]:
            self.claim(kind)
            self.assertEqual(self.s['lootboxes']['lootExp'], remaining)
            self.s = boxes.seed(native_msgpack.loads(native_msgpack.dumps(self.s)), grant_test=True)
            self.assertEqual(self.s['lootboxes']['lootExp'], remaining)
        self.assertRaises(ValueError, boxes.apply, self.s, 'BuyLootbox', {'type': 1})
        after = copy.deepcopy(self.s)
        self.assertEqual(self.open_box(3), (0, None))
        self.assertEqual(after, self.s)
        for kind in [4, 3, 1]:
            self.assertEqual(self.s['lootboxes']['curBoxType'], kind)
            self.assertEqual(self.open_box(kind)[0], kind)
        boxes.seed(self.s, grant_test=True)
        self.assertEqual(self.s['lootboxes']['lootExp'], 0)
        self.assertEqual(self.s['lootboxes']['boughtToday'], 3)

    def test_rejected_operations(self):
        self.s['lootboxes']['lootExp'] = 1999
        before = copy.deepcopy(self.s)
        self.assertFalse(boxes.apply(self.s, 'BuySlot', {}))
        self.assertIsNone(boxes.handle(self.s, 2, 25, [1]))
        self.assertIsNone(boxes.handle(self.s, 1, 24, [1]))
        for kind in [1, 0, 5, None, '2', True]:
            self.assertRaises(ValueError, boxes.apply, self.s, 'BuyLootbox', {'type': kind})
        self.assertEqual(boxes.changes(before, self.s), {})
        self.assertEqual(before, self.s)


if __name__ == '__main__':
    unittest.main()
