# coding: utf-8
"""Read-only SSE port checks for build 1219756 (Python 2.7)."""
import binascii
import calendar
import os
import pickle
import sys
import unittest
import zlib
from copy import deepcopy

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import port_tasks


class TestTasks(unittest.TestCase):
    def test_sse_collections(self):
        actions, progress = port_tasks.initial({})
        self.assertTrue(actions['isFull'])
        self.assertEqual(len(actions['tasks']), 8)
        self.assertEqual(progress, ({}, {}, {}, {}, {}))
        collections = set()
        for task_id, row in actions['tasks'].items():
            desc = row['desc']
            self.assertEqual(task_id, desc['id'])
            self.assertFalse(desc['epicId'])
            self.assertEqual(desc['stepped'], 0)
            self.assertTrue(desc['name']['zh_cn'].decode('utf-8').startswith(u'离线'))
            self.assertEqual(desc['name']['zh_cn'], desc['name']['zh_sg'])
            self.assertIn(desc['iconId'], (1, 2, 3))
            self.assertEqual(row['rewards'], [])
            for condition_id, kind, attributes in row['conditions']:
                self.assertEqual(condition_id, 1)
                self.assertIn(kind, ('isBattleCount', 'isXP', 'isDamage', 'isStartFire',
                                     'isKillShips', 'isKillPlanes', 'isBattleResultCount'))
                self.assertGreater(attributes['count'], 0)
            if desc['private']:
                collections.add('private')
            elif desc['limit'] > 1 or desc['isDaily']:
                collections.add('challenge')
            else:
                collections.add('task')
        self.assertEqual(collections, {'task', 'challenge', 'private'})

    def test_window_boundaries_utc_plus_eight(self):
        start = calendar.timegm((2024, 1, 31, 16, 0, 0))
        stop = calendar.timegm((2024, 2, 29, 16, 0, 0))
        for now in (start, stop - 1):
            actions = port_tasks.initial({}, now)[0]
            for item in actions['tasks'].values():
                self.assertEqual((item['start'], item['stop']), (start, stop))
        for item in port_tasks.initial({}, stop)[0]['tasks'].values():
            self.assertEqual(item['start'], stop)

    def test_refresh_without_claim_or_progress(self):
        state = {'wallet': {'credits': 1}, 'campaigns': {'activeTasks': [123]}}
        before = deepcopy(state)
        stream, = port_tasks.handle(state, 1, 5, [])
        self.assertEqual(stream['resourceId'], 261)
        raw = binascii.unhexlify(stream['data'])
        size, crc = pickle.loads(binascii.unhexlify(stream['description']))
        self.assertEqual((len(raw), zlib.crc32(raw) & 0xffffffff), (size, crc & 0xffffffff))
        actions, progress = pickle.loads(zlib.decompress(raw))
        self.assertEqual(len(actions['tasks']), 8)
        self.assertFalse(any(progress))
        self.assertIsNone(port_tasks.handle(state, 1, 6, [999]))
        self.assertIsNone(port_tasks.handle(state, 18, 5, []))
        self.assertEqual(state, before)


if __name__ == '__main__':
    unittest.main()
