"""Regression cases for fixed imports with remapped 1219756 module IDs."""
import copy
import os
import tempfile
import unittest
import json
import math
import struct

from test_arena_duel import (Duel, ArenaCodec, AirWing, MUSASHI, SHIMAKAZE, cell,
                             _unfitted, native_ship, scene)
from arena_effects import CATALOG, IMPORTED_TUBES, _imported_torpedoes
from arena_superships import ALTERNATE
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

    @unittest.skipUnless(('3655251664','3200004814','3200004817') in IMPORTED_TUBES, 'needs Kitakami')
    def test_kitakami_bot_reloads_on_range_and_target_class_changes(self):
        d = Duel(ArenaCodec(),scene(4182685648)[0],scene(3655251664)[0],AirWing(4182685648,_unfitted(True)))
        ai = d.bot_torpedoes
        d.bot.position,d.bot.yaw = (0.,0.,0.),0.
        d.player.position = (500.,0.,0.)
        d.clock = 100.
        count,change = ai.aim(d,d.bot,d.player,40.)
        self.assertEqual((count,len(change),ai.deep_selected),(0,12,True))
        self.assertEqual(ai.aim(d,d.bot,d.player,40.),(0,[]))
        d.clock = 181.
        self.assertEqual(ai.aim(d,d.bot,d.player,40.)[0],4)
        self.assertEqual(d.effects.pending[-1]['item'],4165354192)
        d.player.position = (150.,0.,0.)
        d.player.collider.species = 'Destroyer'
        count,change = ai.aim(d,d.bot,d.player,40.)
        self.assertEqual((count,len(change),ai.deep_selected),(0,12,False))
        d.clock += 81.
        self.assertEqual(ai.aim(d,d.bot,d.player,40.)[0],4)
        self.assertEqual(d.effects.pending[-1]['item'],4168499920)

    @unittest.skipUnless(('3655251664','3200004814','3200004817') in IMPORTED_TUBES, 'needs Kitakami')
    def test_kitakami_g_reload_and_first_eligible_contact(self):
        from arena_duel import Driver
        from arena_collision import HullCollider
        sid = 3655251664
        fiji = scene(4182685648)[0]
        for deep in (False,True):
            d = Duel(ArenaCodec(),scene(sid)[0],scene(SHIMAKAZE)[0],AirWing(sid,_unfitted(True)))
            self.assertEqual(d.xi.keys,'G')
            self.assertEqual(len(d.tube_ready),10)
            d.player.position = (-75.,0.,0.)
            d.bot.position = (0.,0.,0.)
            d.player.yaw = d.bot.yaw = 0.
            d.player.team, d.bot.team = 0,1
            d.player.hp, d.bot.hp = d.hp,d.enemy_hp
            cruiser = Driver(fiji['motion'],(75.,0.,0.),0.,2002)
            cruiser.hp, cruiser.team = fiji['hp'],1
            cruiser.collider = HullCollider(cruiser,fiji,1)
            cruiser.flood_chance = fiji['flood'][0]
            d.tube_choice = 0
            half = math.radians(d.tubes['launchers'][0]['arcs'][0]*.5)
            d.cursor[2] = (math.cos(half),0.,-math.sin(half))
            d.clock = 200.
            if deep:
                self.assertTrue(d.handle(21,cell('B',ALTERNATE)))
                self.assertEqual(d.xi.tube_index,1)
                self.assertTrue(all(t==281. for t in d.tube_ready))
                self.assertFalse(d.launch(1,0))
                d.clock = 282.
            self.assertTrue(d.launch(1,0))
            self.assertEqual(len(d.effects.pending),4)
            self.assertEqual(d.tube_choice,0)
            # Isolate the first straight track of the four. The destroyer
            # sits in front of a shallow cruiser on the same line of fire.
            event = d.effects.pending[0]
            self.assertEqual(event['item'],4165354192 if deep else 4168499920)
            self.assertEqual(event['power'],20967 if deep else 11833)
            self.assertAlmostEqual(event['vector'][2],0.)
            d.effects.pending = [event]
            _,hits = d.effects.resolve_many(d.clock+40.,[d.player,d.bot,cruiser])
            self.assertEqual([batch[1] for batch in hits],[cruiser.identity if deep else d.bot.identity])
