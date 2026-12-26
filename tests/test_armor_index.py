"""Python 3 builder checks using synthetic section and material IDs only."""
from collections import defaultdict
import os
import sys
import unittest


@unittest.skipUnless(sys.version_info[0] == 3, 'Python 3 index builder')
class SharedCollisionGeometry(unittest.TestCase):
    def match(self, source, target, signature='same', classes=None):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
        try:
            from build_import_armor import reuse_verified_models
        finally:
            sys.path.pop(0)
        models = {'local': (target, {k: k for k in target}, {'local': 'a'}, 'exact', 'same'),
                  'other': (source, {}, {'package': 'b'}, 'missing', signature)}
        reuse_verified_models(models, defaultdict(set, classes or {}))
        return models['other']

    def test_accepts_distinct_ordinals_and_consistent_repeats(self):
        row = self.match([61, 62, 61], [65597, 62, 65597])
        self.assertEqual(row[3], 'alias')
        self.assertEqual(row[1], {61: 65597, 62: 62})

    def test_rejects_wrong_shape_role_split_and_merge(self):
        self.assertEqual(self.match([61], [61], 'different')[3], 'missing')
        self.assertEqual(self.match([61], [62])[3], 'missing')
        self.assertEqual(self.match([61, 61], [61, 65597])[3], 'missing')
        self.assertEqual(self.match([61, 65597], [61, 61])[3], 'missing')

    def test_new_roles_require_unique_mapping(self):
        self.assertEqual(self.match([120], [61])[3], 'missing')
        self.assertEqual(self.match([120], [61], classes={120: {61, 62}})[3], 'missing')
        self.assertEqual(self.match([120], [61], classes={120: {61}})[3], 'alias')


if __name__ == '__main__':
    unittest.main()
