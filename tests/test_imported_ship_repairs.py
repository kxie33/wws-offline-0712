"""Regression cases for fixed imports with remapped 1219756 module IDs."""
import copy
import os
import tempfile
import unittest
import json
import math
import struct

from test_arena_duel import (Duel, ArenaCodec, AirWing, MUSASHI, SHIMAKAZE,
                             _unfitted, native_ship, scene)
from arena_effects import CATALOG, IMPORTED_TUBES, _imported_torpedoes
from arena_skills import _fitted_system, _ROOT_MODULES
from arena_torpedoes import NpcTorpedoes
from port_ships import SHIPS, _stock
from ship_extensions import PACKAGE
from test_arena_skills import equipped


class ImportedCombat(unittest.TestCase):
    def test_exact_module_wins_and_ambiguous_roots_are_not_guessed(self):
        sid = 3320755920
        if str(sid) not in PACKAGE.get('port',{}):
            self.skipTest('requires the 15.8 ship package')
        fitted = _stock(SHIPS[sid])
        module = str(fitted['_Artillery'])
        first, second = sorted(_ROOT_MODULES - {module})[:2]
        choices = {first:'other', second:'second', module:'exact'}
        self.assertEqual(_fitted_system(sid, fitted, '_Artillery', choices), 'exact')
        del choices[module]
        self.assertEqual(_fitted_system(sid, fitted, '_Artillery', choices), {})

    def test_fixed_batteries_and_engines_with_commander(self):
        sid = 3320755920
        if str(sid) not in PACKAGE.get('port',{}):
            self.skipTest('requires the 15.8 ship package')
        ship = equipped(sid,[18,28])
        self.assertTrue(ship['skills'])
        # The Chikuma hybrid has four visual slots and five simulated mounts.
        self.assertEqual(ship['guns']['count'],5)
        self.assertEqual(len(ship['guns']['clientBarrels']),4)
        self.assertEqual(len(ship['systems']['guns']),4)
        self.assertTrue(ship['systems']['engine'])

    def test_stale_or_existing_banks_never_replace_native_data(self):
        package = dict(clientSha256='one', port={'1':{}})
        catalog = dict(ships={'1':{'2':{'3':{'stock':True}}}})
        expected = copy.deepcopy(catalog)
        handle, path = tempfile.mkstemp()
        self.addCleanup(os.remove, path)
        with os.fdopen(handle,'wb') as stream:
            json.dump(dict(version=1,clientSha256='one',banks={'1/2/3':{},'1/2/4':{}},projectiles={}),stream)
        self.assertEqual(_imported_torpedoes(catalog,package,path),({},{}))
        package['clientSha256'] = 'two'
        self.assertEqual(_imported_torpedoes(catalog,package,path),({},{}))
        self.assertEqual(catalog, expected)
        with open(path,'wb') as stream:
            stream.write('{"banks":')
        self.assertEqual(_imported_torpedoes(catalog,package,path),({},{}))

    @unittest.skipUnless(IMPORTED_TUBES, 'optional local torpedo overlay')
    def test_player_and_ai_can_launch_each_verified_mount(self):
        bot = scene(MUSASHI)[0]
        for (key,hull,unit),bank in sorted(IMPORTED_TUBES.items()):
            sid = int(key)
            row = _unfitted(True)
            ship = native_ship(dict(ships=[(sid,row)],crews=(0,[],({},))),sid)
            self.assertEqual(struct.unpack_from('<I',ship['cd'],12)[0],int(unit))
            self.assertEqual(ship['tubes']['ammo'],bank['ammo'])
            self.assertIn(len(ship['systems']['tubes']),(0,bank['count']))
            d = Duel(ArenaCodec(),ship,bot,AirWing(sid,row))
            d.clock = 500.
            d.cursor[2] = (1.,0.,0.)
            d.player.position = (0.,0.,0.)
            d.player.yaw = d.bot.speed = 0.
            for idx,launcher in enumerate(bank['launchers']):
                ammo = launcher['ammo']
                for table in ('torpedoDepth','torpedoVisibility','floodProjectiles'):
                    self.assertIn(str(ammo['id']), CATALOG[table])
                d.effects.pending = []
                self.assertTrue(d.launch(1<<idx,0))
                self.assertFalse(d.launch(1<<idx,0))
                self.assertEqual(len(d.effects.pending),launcher['barrels'])
                self.assertTrue(all(e['power']==ammo['damage'] and e['item']==ammo['id']
                                    for e in d.effects.pending))
                # Isolate this mount and sweep a stationary target through
                # the open sector. Allow enough time to traverse and reload.
                d.effects.pending = []
                ai = NpcTorpedoes(ship['tubes'])
                ai.ready = [999.]*bank['count']
                ai.ready[idx] = 0.
                gap = ammo['range']*.5
                for deg in xrange(-180,180,2):
                    yaw = math.radians(deg)
                    d.bot.position = (math.sin(yaw)*gap,0.,math.cos(yaw)*gap)
                    count, packets = ai.aim(d,d.player,d.bot,40.)
                    if count:
                        break
                self.assertEqual(count,launcher['barrels'],(key,idx))
                self.assertEqual(len(d.effects.pending),count)

    @unittest.skipUnless(IMPORTED_TUBES, 'optional local torpedo overlay')
    def test_deep_water_filter_excludes_destroyer_from_aim_and_contact(self):
        sid = next((int(k[0]) for k,b in IMPORTED_TUBES.items() if 'Destroyer' in b['ignoreClasses']), None)
        if not sid:
            self.skipTest('no verified deep water projectiles')
        ship = scene(sid)[0]
        d = Duel(ArenaCodec(),ship,scene(SHIMAKAZE)[0],AirWing(sid,_unfitted(True)))
        d.clock = 500.
        ai = NpcTorpedoes(ship['tubes'])
        d.bot.position = (0.,0.,0.)
        d.player.position = (-50.,0.,0.)
        self.assertEqual(ai.aim(d,d.player,d.bot,40.),(0,[]))
        self.assertEqual(ai.lead,{})
        d.cursor[2] = (1.,0.,0.)
        self.assertTrue(d.launch(1,0))
        for event in d.effects.pending:
            self.assertIsNone(d.effects._contact(event,d.clock+10.,d.bot))
