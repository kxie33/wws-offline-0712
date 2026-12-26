"""Synthetic checks for the shared localization and voice bank helpers."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from locale_mo import mo_read, mo_write
from maya_assets import match_voice as match_maya
from voice_events import match_voice, voice_paths


class AssetTables(unittest.TestCase):
    def test_message_catalog_round_trip(self):
        entries = {'TITLE': '主炮', '': 'UTF-8', 'key\0keys': 'one\0many', 'BLANK': ''}
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'labels.mo'
            path.write_bytes(mo_write(entries))
            self.assertEqual(mo_read(path), entries)
            self.assertEqual(mo_write(mo_read(path)), path.read_bytes())
            path.write_bytes(bytes(28))
            with self.assertRaises(ValueError):
                mo_read(path)

    def test_paths_extract_crew_and_preserve_direction(self):
        root = ET.fromstring("""<ExternalEvent><Name>Play_quick_commands_receive</Name>
            <Container><Path><StateList>
            <State><Name>CrewName</Name><Value>Test</Value></State>
            <State><Name>Command</Name><Value>Help</Value></State>
            </StateList><FilesList><File><Name>help.wem</Name></File></FilesList>
            </Path></Container></ExternalEvent>""")
        (key, crew, files, container, path), = voice_paths(root)
        self.assertIs(container.find('Path'), path)
        self.assertEqual((crew, files), ('Test', ['help.wem']))
        self.assertEqual(key[1], (('Command', 'Help'),))
        for match in (match_voice, match_maya):
            self.assertEqual(match(key, files, {})[0], 'Play_VO_Quick_Commands_Receive')
            sent = ('Play_quick_commands', key[1])
            self.assertEqual(match(sent, files, {})[0], 'Play_VO_Quick_Commands')
            self.assertIsNone(match(('Other', ()), ['TISHINA.wem'], {}))

    def test_only_maya_selects_aircraft_type(self):
        fighters = (('Plane_Type', 'Fighter'),)
        key = ('Play_Pilots_Status', fighters)
        first = ('Play_VO_Pilots_Status', fighters)
        second = ('Play_VO_Pilots_Status', (('Plane_Type', 'Bomber'),))
        refs = {'plane.wem': {first, second}}
        self.assertEqual(match_maya(key, ['PLANE.wem'], refs), first)
        with self.assertRaises(ValueError):
            match_voice(key, ['PLANE.wem'], refs)
        self.assertIsNone(match_maya(('Play_Task_Hold', ()), [], {}))
        self.assertEqual(match_maya(('Play_Death', ()), [], {}), ('Play_VO_Damage_Death', ()))


if __name__ == '__main__':
    unittest.main()
