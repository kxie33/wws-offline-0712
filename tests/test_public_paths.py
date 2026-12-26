"""Regression checks for the narrow ARP module-tree exception."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from check_public import ALLOWED, MODULE_TREES, valid_module_tree


class PublicPaths(unittest.TestCase):
    def test_only_three_known_module_trees(self):
        prefix = 'client_mods/0.7.12.0/gui/lobby/moduletree/'
        self.assertEqual(set(MODULE_TREES), {prefix + ship + '.xml'
                                             for ship in ('PJSB700', 'PJSB701', 'PJSC718')})
        for name, slots in MODULE_TREES.items():
            self.assertTrue(valid_module_tree((ROOT / name).read_bytes(), slots), name)
        for name in (prefix+'PJSB702.xml', prefix+'PJSB700.xml.bak', 'client_mods/scripts.zip'):
            self.assertNotIn(name, MODULE_TREES)
            self.assertIsNone(ALLOWED.fullmatch(name))

    def test_malformed_or_non_module_data_is_rejected(self):
        name, slots = next(iter(MODULE_TREES.items()))
        data = (ROOT / name).read_bytes()
        for change in (b'<bad', b'\xff', b'<!DOCTYPE module_tree>'+data,
                       data.replace(b'PJUA', b'PJUT'), data.replace(b'x="1"', b'x="0"'),
                       data.replace(b'<arrows />', b'<arrows><edge/></arrows>'),
                       data.replace(b'<ships />', b'<ships>text</ships>'),
                       data.replace(b'<modules>', b'<modules extra="1">'),
                       data.replace(b'</modules>', b'<module/></modules>')):
            self.assertFalse(valid_module_tree(change, slots), change)


if __name__ == '__main__':
    unittest.main()
