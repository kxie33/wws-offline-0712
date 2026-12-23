"""Exercise supplemental ship loading without a game installation."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
from native_ship_import import PATCH


class ShipImport(unittest.TestCase):
    def setUp(self):
        self.enabled = True
        self.events = []
        self.section = self
        self.asBinary = '{"schema":1,"build":1219756,"records":{}}'
        self.data = {}
        self.dataByID = {}
        for name in ('ResMgr', 'gc'):
            if name in sys.modules:
                self.addCleanup(sys.modules.__setitem__, name, sys.modules[name])
            else:
                self.addCleanup(sys.modules.pop, name, None)
            sys.modules[name] = self
        env = dict(load=self.original, GameParams=self)
        exec(compile(PATCH, 'supplemental-ships', 'exec'), env)
        self.load = env['load']

    def isenabled(self):
        return self.enabled

    def disable(self):
        self.enabled = False
        self.events.append('pause')

    def enable(self):
        self.enabled = True
        self.events.append('resume')

    def original(self):
        self.events.append('base')
        return 42

    def openSection(self, name):
        self.assertEqual(name, 'content/offline_ships.json')
        return self.section

    def test_scoped_to_optional_pack(self):
        self.assertEqual(self.load(), 42)
        self.assertEqual(self.events, ['base', 'pause', 'resume'])
        self.section = None
        self.assertEqual(self.load(), 42)
        self.assertEqual(self.events[-1], 'base')

    def test_rejected_pack_restores_collection(self):
        self.asBinary = '{"schema":2}'
        self.assertRaises(ValueError, self.load)
        self.assertTrue(self.enabled)
        self.assertEqual(self.events, ['base', 'pause', 'resume'])

    def test_respects_preexisting_pause(self):
        self.enabled = False
        self.assertEqual(self.load(), 42)
        self.assertFalse(self.enabled)
        self.assertEqual(self.events, ['base'])
