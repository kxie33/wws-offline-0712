"""Synthetic layout checks for the Python 3 staging tool."""
import json
import os
import sys
import unittest
from xml.etree import ElementTree as ET

if sys.version_info.major == 3:
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
    from spanish_nation import CONTENT, LOBBY, MOD, move_branch, stage


@unittest.skipUnless(sys.version_info.major == 3, 'Python 3 staging tool')
class SpanishLayout(unittest.TestCase):
    def setUp(self):
        self.root = ET.fromstring(
            '<tree><nation name="Italy"><arrows/><ships/><types>'
            '<type x="2" nameIDS="IDS_OFFLINE_SPAIN"/>'
            '<type x="4" nameIDS="premium"/></types></nation></tree>')
        self.italy = self.root.find('nation')
        self.ids = [str(i) for i in range(101, 111)]
        for column, line in [('0', ['it1', 'it2']), ('2', self.ids), ('4', ['paid'])]:
            for tier, sid in enumerate(line):
                ET.SubElement(self.italy.find('ships'), 'ship', shipid=sid, x=column, y=str(tier))
                if tier:
                    arrow = ET.SubElement(self.italy.find('arrows'), 'arrow',
                                          item0=line[tier-1], item1=sid)
                    for row in (tier-1, tier):
                        ET.SubElement(arrow, 'cell', x=column, y=str(row))

    def test_move_preserves_other_branches_and_closes_gap(self):
        move_branch(self.root, self.ids)
        spain = self.root.find("nation[@name='Spain']")
        self.assertEqual([n.get('shipid') for n in spain.find('ships')], self.ids)
        self.assertEqual(len(spain.find('arrows')), 9)
        self.assertEqual([(n.get('shipid'), n.get('x')) for n in self.italy.find('ships')],
                         [('it1', '0'), ('it2', '0'), ('paid', '2')])
        self.assertEqual(self.italy.find('types/type').get('x'), '2')
        self.assertEqual(len(self.italy.find('arrows')), 1)
        with self.assertRaises(ValueError):
            move_branch(self.root, self.ids)

    def test_missing_connection_is_rejected(self):
        arrows = self.italy.find('arrows')
        arrows.remove(arrows[-1])
        with self.assertRaises(ValueError):
            move_branch(self.root, self.ids)

    def test_cross_nation_connection_is_rejected(self):
        ET.SubElement(self.italy.find('arrows'), 'arrow', item0='it1', item1=self.ids[1])
        with self.assertRaises(ValueError):
            move_branch(self.root, self.ids)

    def test_stage_adds_spain_without_overriding_shared_dock(self):
        with TemporaryDirectory() as tmp:
            server = Path(tmp) / 'server'
            official = Path(tmp) / 'official'
            output = Path(tmp) / 'output'
            official.mkdir()
            for folder in (Path('data'), CONTENT, LOBBY):
                (server / folder).mkdir(parents=True)
            for i in range(10):
                ET.SubElement(self.root, 'nation', name='other%d' % i)
            for path in ('shipstree.xml', 'shipstree_NA.xml'):
                ET.ElementTree(self.root).write(server / LOBBY / path)
            routes = {sid: dict(region='Spain', code='PSSC'+sid,
                                parent=int(self.ids[i-1]) if i else 0)
                      for i, sid in enumerate(self.ids)}
            for path in (Path('data'), CONTENT):
                (server / path / 'native-research.json').write_text(json.dumps(routes))
            (server / 'data/modern-tech-tree.json').write_text('{"build":"1.0"}')

            def flags(root, build, package, wanted, directory):
                return {key: [b'\x89PNG\r\n\x1a\n'] for key in wanted}

            with patch('spanish_nation.package_files', flags):
                stage(server, official, output)
            self.assertFalse((output / MOD / 'gui/unbound/dock.xml').exists())
            for path in ('shipstree.xml', 'shipstree_NA.xml'):
                tree = ET.parse(output / LOBBY / path)
                self.assertEqual(len(tree.findall('nation')), 12)
                self.assertEqual(len(tree.findall("nation[@name='Spain']/ships/ship")), 10)


if __name__ == '__main__':
    unittest.main()
