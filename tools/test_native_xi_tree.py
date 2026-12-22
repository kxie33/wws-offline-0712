"""Synthetic tests for the two native XI research layouts (Python 3)."""
import unittest
from xml.etree import ElementTree as ET

from native_xi_tree import connect


class ResearchLayout(unittest.TestCase):
    def test_append_once_and_preserve_neighbors(self):
        nation = ET.fromstring('<nation><arrows/><ships><ship shipid="20" x="2" y="9"/>'
                               '<ship shipid="22" x="4" y="9"/></ships></nation>')
        for _ in range(2):
            connect(nation, nation.find('ships/ship'), '21')
        self.assertEqual([s.get('shipid') for s in nation.find('ships')], ['20', '22', '21'])
        self.assertEqual(nation.find("ships/ship[@shipid='21']").get('y'), '10')
        arrow, = nation.findall('arrows/arrow')
        self.assertEqual(arrow.attrib, dict(item0='20', item1='21'))
        self.assertEqual([n.attrib for n in arrow], [dict(x='2', y='9'), dict(x='2', y='10')])

    def test_module_link_and_occupied_cell(self):
        layout = ET.fromstring('<module_tree><arrows/><modules><module name="H" x="1" y="0"/>'
                               '</modules><ships><ship shipid="19" x="1" y="-1"/></ships></module_tree>')
        source = layout.find('modules/module')
        connect(layout, source, '21')
        self.assertEqual(layout.find('arrows/arrow').attrib, dict(item0='H', item1='21'))
        self.assertEqual(layout.find("ships/ship[@shipid='21']").get('y'), '1')
        with self.assertRaises(ValueError):
            connect(layout, source, '23')
        with self.assertRaises(ValueError):
            connect(layout, None, '24')


if __name__ == '__main__':
    unittest.main()
