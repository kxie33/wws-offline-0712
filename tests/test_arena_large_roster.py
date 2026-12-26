"""Exercise 24 ships through the existing world and result encoders."""
import math
import os
import pickle
import struct
import unittest
import zlib
from collections import Counter

from test_arena_duel import MUSASHI, raw, scene
from arena_afterbattle import FIELDS, build
from arena_codec import ArenaCodec
from arena_effects import BOT, OCEAN_HALF_SIZE, PLAYER
from arena_fleet import FleetDuel
from native_bootstrap import stream
from native_msgpack import loads
from port_arena import Arena, LOGIC, PLAYER_FIELDS, random_fleet, world


class LargeRoster(unittest.TestCase):
    def setUp(self):
        self.ship, self.bot, air = scene(MUSASHI)
        self.spawns = ((-480., 0., 420.), (-480., 0., -420.))
        self.extras = []
        for team, first_id in enumerate((PLAYER, BOT)):
            for slot in xrange(1, 12):
                self.extras.append(dict(
                    id=first_id + slot, avatar=4 + len(self.extras),
                    account=-3 - len(self.extras), name=':Fleet %d-%02d:' % (team, slot),
                    team=team, ship=self.bot, yaw=math.pi if team == 0 else 0.,
                    position=(-480. + 87. * slot, 0., self.spawns[team][2])))
        self.w = ArenaCodec()
        self.duel = FleetDuel(self.w, self.ship, self.bot, air, self.extras,
                              armored=False, spawns=self.spawns)
        self.duel.passive_target = True

    def test_loss_shows_a_wreck_but_removes_its_marker_without_spotting_it_again(self):
        from arena_duel import SINK_SECONDS
        d=self.duel
        d.vision(True)
        ally=d.fleet.ships[1002]
        frames=d.score(False,ally.hp,owner=BOT,target=1002)
        death=self.w.method('Vehicle','kill',[0,0,0,SINK_SECONDS,0,(.05,.14),ally.position,(0.,0.,-0.)])
        self.assertIn(death,frames)
        self.assertIn(self.w.method('Avatar','receiveVehicleDeath',[1002,BOT,0]),frames)
        self.assertFalse(d.score(False,1,owner=BOT,target=1002))
        vanished=self.w.method('Avatar','startDissapearing',[1002])
        packets=d.vision()
        self.assertNotIn(vanished,packets)
        self.assertIn(self.w.property('Vehicle','uiEnabled',0),packets)
        self.assertFalse(d.sight.visible[1002])
        # Both native phases matter. A long type-0 sinking can still be
        # visible after the short animation's entire 14 + 15 + 5 s.
        for seconds in (SINK_SECONDS+3., SINK_SECONDS+15., SINK_SECONDS+20.,
                        SINK_SECONDS+60., SINK_SECONDS+64.99):
            d.clock=seconds
            self.assertNotIn(vanished,d.vision())
        d.clock=SINK_SECONDS+65.
        self.assertIn(vanished,d.vision())
        self.assertNotIn(vanished,d.vision())
        own=d.fleet.ships[PLAYER]
        frames=d.score(False,own.hp,owner=BOT,target=PLAYER)
        self.assertIn(self.w.property('Vehicle','isAlive',0),frames)
        self.assertNotIn(self.w.method('Avatar','startDissapearing',[PLAYER]),d.vision())

    def test_refresh_during_or_after_sinking_cannot_restart_the_fade_timer(self):
        d=self.duel
        enemy=d.fleet.ships[BOT]
        x,y,z=d.player.position
        enemy.driver.position=(x,y,z-81.)
        d.vision(True)
        self.assertTrue(d.sight.visible[BOT])
        d.goal=d.secondary_goal=BOT
        d.score(True,enemy.hp,owner=PLAYER,target=BOT)
        hidden=self.w.method('Avatar','startDissapearing',[BOT])
        shown=self.w.method('Avatar','startAppearing',[BOT])
        self.assertNotIn(hidden,d.vision())
        self.assertFalse(d.goal or d.secondary_goal)
        self.assertNotIn(enemy,d.fleet.living())
        due=d.sight.wrecks[BOT]
        for now in (1.,6.,due-.01):
            d.clock=now
            packets=d.vision(True)
            self.assertNotIn(hidden,packets)
            self.assertNotIn(shown,packets)
            self.assertEqual(d.sight.wrecks[BOT],due)
        d.clock=due
        self.assertEqual(d.vision(True).count(hidden),1)
        self.assertNotIn(BOT,d.sight.wrecks)
        d.clock+=due+1.
        self.assertNotIn(hidden,d.vision(True))
        self.assertNotIn(BOT,d.sight.wrecks)

    def test_engine_effect_tracks_forward_reverse_and_stop(self):
        import arena_duel
        suppressed = getattr(arena_duel,'_stutter_fix',None)=='no-enginePower'
        driver=self.duel.player
        for rate,power in ((.5,5),(1.,10),(-.25,3),(0.,0)):
            driver.speed=rate*driver.maximum
            change=self.w.property('Vehicle','enginePower',power)
            updates=driver.motion_updates(self.w)
            self.assertIn(self.w.property('Vehicle','speedSignDir',-1 if rate<0 else 1),updates)
            if suppressed:
                self.assertFalse(any(p['id']==change['id'] for p in updates))
            else:
                self.assertIn(change,updates)
            self.assertNotIn(change,driver.motion_updates(self.w))

    def test_initial_world_uses_one_fragmented_roster_for_both_full_teams(self):
        packets = world(self.w, self.ship, self.bot, 999, extras=self.extras, spawns=self.spawns)
        roster_packet, = [packet for packet in packets if packet['id'] == 152]
        self.assertEqual(roster_packet['lengthBytes'], 1)
        payload = raw(roster_packet)
        self.assertGreater(len(payload), 1472)  # Requires multiple UDP packets.
        self.assertEqual(struct.unpack_from('<qb', payload), (999, 0))
        self.assertEqual(payload[9], '\xff')  # ARENA_STATE long BLOB length.
        length = struct.unpack('<I', payload[10:13] + '\0')[0]
        records = [dict((PLAYER_FIELDS[index], value) for index, value in row)
                   for row in pickle.loads(payload[13:13 + length])]
        self.assertEqual(Counter(row['teamId'] for row in records), {0: 12, 1: 12})
        self.assertEqual(len({row['id'] for row in records}), 24)
        self.assertEqual(len({row['avatarId'] for row in records}), 24)
        self.assertEqual(len({row['accountDBID'] for row in records}), 24)
        self.assertEqual(sum(not row['isBot'] for row in records), 1)

        states = self.duel.fleet.ships
        self.assertEqual({row['shipId']: (row['avatarId'], row['accountDBID'], row['teamId'])
                          for row in records},
                         {key: (ship.avatar, ship.account, ship.team) for key, ship in states.items()})
        aliases = [struct.unpack('<IB', raw(packet)) for packet in packets if packet['id'] == 16]
        self.assertEqual(len(aliases), 25)
        self.assertEqual(len({alias for _, alias in aliases}), 25)
        self.assertEqual({identity: alias for identity, alias in aliases if identity != LOGIC},
                         {identity: ship.avatar for identity, ship in states.items()})

        positions = {}
        for packet in packets:
            if packet['id'] != 12:
                continue
            body = raw(packet)
            identity = struct.unpack_from('<I', body, 1)[0]
            if identity != LOGIC:
                offset = body.index('bw.default') + len('bw.default')
                positions[identity] = struct.unpack_from('<3f', body, offset)
        self.assertEqual(positions, {identity: ship.position for identity, ship in states.items()})
        self.assertEqual(len(set(positions.values())), 24)
        self.assertTrue(all(max(abs(x), abs(z)) < OCEAN_HALF_SIZE
                            for x, _, z in positions.values()))

    def test_last_surviving_enemy_counts_and_results_keep_all_account_rows(self):
        duel = self.duel
        enemies = sorted(duel.fleet.living(1), key=lambda ship: ship.identity)
        last = enemies[-1]
        ally = duel.fleet.ships[PLAYER + 11]
        duel.score(True, 10, source='mainAP', target=last.identity)
        for ship in enemies[:-1]:
            duel.score(False, ship.hp, target=ship.identity, owner=ally.identity)
        self.assertIsNone(duel.outcome)
        self.assertEqual([ship.identity for ship in duel.fleet.living(1)], [last.identity])
        duel.score(True, last.hp, source='mainAP', target=last.identity)
        self.assertEqual(duel.outcome, 'win')

        class Arena(object):
            identifier = 999
            at = 100.

        arena = Arena()
        arena.duel, arena.ship, arena.bot = duel, self.ship, self.bot
        report = dict(id=arena.identifier, sid=self.ship['sid'], seconds=60,
                      outcome=duel.outcome, credits=0, xp=0, freeXP=0, crewXP=0)
        resource = stream('receiveBattleResults', build(arena, report))
        owner, identifier, _, common, _, rows, _ = loads(zlib.decompress(resource['data'].decode('hex')))
        self.assertEqual((owner, identifier), (1, arena.identifier))
        self.assertEqual(dict(zip(FIELDS['common'], common))['winner_team_id'], 0)
        players = {account: dict(zip(FIELDS['player'], values)) for account, values in rows.items()}
        self.assertEqual({account: row['team_id'] for account, row in players.items()},
                         {ship.account: ship.team for ship in duel.fleet.ships.values()})
        self.assertEqual(players[1]['ships_killed'], 1)
        self.assertEqual(players[ally.account]['ships_killed'], 11)
        self.assertEqual(players[enemies[0].account]['killer_db_id'], ally.account)
        self.assertEqual(players[last.account]['killer_db_id'], 1)
        self.assertEqual(set(players[1]['interactions']), {last.account})
        interaction = dict(zip(FIELDS['interaction'], players[1]['interactions'][last.account]))
        self.assertEqual(interaction['damage_main_ap'], last.full)

    def test_random_roster_uses_paired_tiers_and_balanced_surface_classes(self):
        from port_ships import SHIPS
        bot, extras, spawns = random_fleet(MUSASHI)
        self.assertEqual(len(extras),22)
        self.assertEqual(len({row['position'] for row in extras}|set(spawns)),24)
        sides = [{row['id']:row['ship'] for row in extras if row['team']==team} for team in (0,1)]
        self.assertEqual(Counter(ship['species'] for ship in sides[0].values()),
                         Counter(ship['species'] for ship in sides[1].values()))
        levels = [Counter(SHIPS[ship['sid']]['level'] for ship in side.values()) for side in sides]
        self.assertEqual(levels[0],levels[1])
        self.assertIn(set(levels[0]),({7,8,9},{8,9,10},{9,10,11}))
        self.assertEqual(sorted(levels[0].values()),[3,3,5])
        self.assertEqual(bot['species'],'Battleship')

    def test_live_roster_death_updates_standard_hud_frag_counts(self):
        arena = Arena(None)
        arena.duel = self.duel
        ids = [PLAYER,BOT]+[row['id'] for row in self.extras]
        arena.public_roster = dict((key,(index,0,True,self.duel.fleet.ships[key].full))
                                   for index,key in enumerate(ids,1))
        ally = self.duel.fleet.ships[PLAYER+1]
        target = self.duel.fleet.ships[BOT+1]
        self.assertFalse(arena.roster_updates())
        self.duel.score(False,target.hp,target=target.identity,owner=ally.identity)
        selector,packet = arena.roster_updates()
        self.assertEqual((selector['id'],packet['id']),(26,161))
        data = raw(packet)
        diffs = [dict((PLAYER_FIELDS[index],value) for index,value in row)
                 for row in pickle.loads(data[2:])]
        self.assertEqual(diffs,[dict(id=3,fragsCount=1),dict(id=14,isAlive=False)])
        self.assertFalse(arena.roster_updates())

    def test_health_buff_publishes_the_authoritative_maximum_in_a_sparse_roster_update(self):
        from arena_objectives import ARMS_RACE, Objectives
        arena = Arena(None)
        arena.duel = self.duel
        ship = self.duel.fleet.ships[PLAYER]
        maximum = ship.full
        ship.hp -= 500
        self.duel.hp = ship.hp
        arena.public_roster = {PLAYER:(1,0,True,maximum)}
        self.duel.objectives = Objectives(ARMS_RACE)
        self.duel.objectives.buffs[0]['health'] = 1
        self.duel.apply_objective_bonuses(.1,True)
        expected = int(round(maximum*1.05))
        self.assertEqual((ship.hp,ship.full),(expected-500,expected))
        _,packet = arena.roster_updates()
        self.assertEqual(pickle.loads(raw(packet)[2:]),[[(8,1),(19,expected)]])
        self.assertFalse(arena.roster_updates())

    def test_capture_progress_only_publishes_on_physics_ticks(self):
        import port_arena
        from arena_objectives import DOMINATION, Objectives
        from test_arena_session import Clock

        self.addCleanup(setattr,port_arena,'time',port_arena.time)
        clock = port_arena.time = Clock()
        arena = Arena(None)
        arena.duel = self.duel
        arena.duel.step_interval = 1./arena.simulation_hz
        arena.random_battle = DOMINATION
        arena.objectives = self.duel.objectives = Objectives(DOMINATION)
        arena.objective_state = arena.objectives.native_state()
        arena.remaining = port_arena.DURATION
        arena.enter('running')
        player = self.duel.fleet.ships[PLAYER]
        x,z = arena.objectives.zones[0].position
        player.driver.position = (x,0.,z)
        for poll in xrange(1,5):
            clock.now = arena.at + poll*.01
            self.assertFalse(arena.tick())
        self.assertEqual(arena.objectives.clock,0.)
        clock.now = arena.at + .05
        self.assertTrue(arena.tick()['transient'])
        self.assertGreater(arena.objectives.zones[0].progress,0.)
        for poll in xrange(1,5):
            clock.now = arena.at + .05 + poll*.01
            self.assertFalse(arena.tick())
        self.assertEqual(arena.objectives.clock,1./arena.simulation_hz)

    def test_mode_selection_uses_queue_one_and_arms_race_tier_gate(self):
        import sqlite3
        from port_store import save
        from native_bootstrap import starter
        from test_arena_duel import HAKURYU
        original = os.environ.copy()
        self.addCleanup(lambda:(os.environ.clear(),os.environ.update(original)))
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
        db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
        initial = starter(qa=True)
        save(db,initial)
        tier_one = initial['ships'][0][0]
        for selected,game_mode,mode in (('Standard',1,'standard'),('Domination',7,'domination'),
                                        ('ArmsRace',7,'arms_race')):
            os.environ['WWS0712_RANDOM_BATTLE'] = selected
            arena = Arena(db)
            if selected=='ArmsRace':
                self.assertIsNone(arena.enqueue('\2\1'+struct.pack('<qqii',tier_one,1,0,-1)))
                self.assertEqual(arena.phase,'port')
            self.assertTrue(arena.enqueue('\2\1'+struct.pack('<qqii',HAKURYU,1,0,-1)))
            self.assertEqual(arena.objectives.mode,mode)
            self.assertEqual(arena.map_setting.gameMode,game_mode)
            self.assertEqual(len(arena.extras),22)
        arena = Arena(db)
        self.assertTrue(arena.enqueue('\2\1'+struct.pack('<qqii',tier_one,2,0,-1)))
        self.assertIn(arena.objectives.mode,('standard','domination'))
        self.assertEqual(len(arena.extras),14)
        self.assertEqual(arena.team_build_type,2)

    def test_native_islands_scene_uses_original_terrain_and_dock_map_selection(self):
        import sqlite3
        from port_store import save
        from native_bootstrap import account_calls,starter
        from test_arena_duel import HAKURYU
        original = os.environ.copy()
        self.addCleanup(lambda:(os.environ.clear(),os.environ.update(original)))
        os.environ['WWS0712_RANDOM_BATTLE']='Domination'
        os.environ['WWS0712_BATTLE_MAP']='34_OC_islands'
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
        db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
        save(db,starter(qa=True))
        native = Arena(db)
        self.assertTrue(native.enqueue('\2\1'+struct.pack('<qqii',HAKURYU,1,0,-1)))
        call = account_calls(HAKURYU)[3]['data'].decode('hex')
        self.assertEqual(call[0],'\xff')
        size = struct.unpack('<I',call[1:4]+'\0')[0]
        maps,settings = pickle.loads(zlib.decompress(call[4:4+size]))
        from BattleDefinitions import OPERATION_MAPS, map_catalog
        expected = {row['resource'] for row in map_catalog().values() if row['rotation']}
        expected.update('spaces/'+key for key in OPERATION_MAPS)
        self.assertEqual(set(maps),expected)
        self.assertEqual(len(maps),len(expected))
        self.assertIn('spaces/s02_Naval_Defense',maps)
        self.assertEqual(maps[0],'spaces/00_CO_ocean')
        map_id = maps.index('spaces/34_OC_islands')
        self.assertEqual(map_id,native.map_setting.mapId)
        self.assertEqual([vars(row) for row in settings if row.mapId==map_id and
                          row.matchGroup=='pvp' and row.scenario=='Domination'],[vars(native.map_setting)])
        geometry, = [raw(packet) for packet in native.scene if packet['id']==9]
        self.assertIn('spaces/34_OC_islands',geometry)
        self.assertEqual([zone.position for zone in native.objectives.zones],[(0.,-160.),(0.,0.),(0.,160.)])
        for unused in xrange(24):
            self.assertFalse(native.queue_update(0.))
        armor = native.preloaded_armor.copy()
        self.assertEqual(len(armor),24)
        self.assertTrue(native.begin()['batchWire'])
        rows = native.duel.fleet.ships.values()
        self.assertEqual(Counter(ship.team for ship in rows),{0:12,1:12})
        self.assertTrue(all(native.terrain.water(ship.position,10.) for ship in rows))
        self.assertEqual(len({ship.position for ship in rows}),24)
        self.assertEqual(native.duel.player.bounds,[-400,-400,400,400])
        self.assertTrue(all(ship.driver.armor is armor[ship.identity] for ship in rows))
        native.clock=lambda: native.at+.01
        for unused in xrange(24):
            self.assertFalse(native.tick())
        self.assertTrue(all(ship.route_waypoint is not None for ship in rows if ship.identity!=PLAYER))
        self.assertEqual(native.duel.clock,0.)
        self.assertTrue(all(ship.speed==0 and ship.salvos==0 for ship in rows))

    def test_restored_layouts_bootstrap_complete_fleets_and_water_objectives(self):
        import sqlite3
        from BattleDefinitions import OCEAN_MAP, RANDOM_MODES, map_catalog
        from native_bootstrap import starter
        from port_ships import SHIPS, TREE_GROUPS
        from port_store import save

        original = os.environ.copy()
        self.addCleanup(lambda:(os.environ.clear(),os.environ.update(original)))
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
        db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
        state = starter(qa=True)
        ships = {}
        for sid,ship in sorted(SHIPS.iteritems()):
            if ship['group'] in TREE_GROUPS:
                ships.setdefault(ship['level'],sid)
        state['ships'] = [(sid,state['ships'][0][1]) for sid in set(ships.values())]
        save(db,state)

        for mode_name,(mode,_,_) in sorted(RANDOM_MODES.iteritems()):
            os.environ['WWS0712_RANDOM_BATTLE'] = mode_name
            for key,row in sorted(map_catalog().iteritems()):
                if mode not in row['rotation']:
                    continue
                tier = row['rotation'][mode][0]
                os.environ['WWS0712_BATTLE_MAP'] = key
                native = Arena(db)
                self.assertTrue(native.enqueue('\2\1'+struct.pack('<qqii',ships[tier],1,0,-1)),(key,mode))
                self.assertEqual(native.map_key,key)
                geometry, = [raw(packet) for packet in native.scene if packet['id']==9]
                self.assertIn(row['resource'].encode('ascii'),geometry)
                self.assertEqual(Counter(extra['team'] for extra in native.extras),{0:11,1:11})
                positions = list(native.spawns)+[extra['position'] for extra in native.extras]
                self.assertEqual(len(set(positions)),24)
                self.assertTrue(key==OCEAN_MAP or all(native.terrain.water(point,10.) for point in positions))
                if mode=='arms_race':
                    center = row['armsRaceCenter']
                    zone, = native.objectives.zones
                    pickups = native.objectives._pickups
                    self.assertEqual(len({p['position'] for p in pickups}),16)
                    if key==OCEAN_MAP:
                        self.assertIsNone(native.terrain)
                        self.assertEqual((zone.position,zone.radius),((0.,0.),160.))
                        positions = {p['position'] for p in pickups}
                        self.assertEqual(positions,{(-x,-z) for x,z in positions})
                        continue
                    self.assertEqual((zone.position,zone.radius),(tuple(center['position'][::2]),center['radius']))
                    self.assertTrue(all(native.terrain.water((p['position'][0],0.,p['position'][1]),10.)
                                        for p in pickups),(key,mode))
                else:
                    self.assertEqual([zone.owner for zone in native.objectives.zones],
                                     [point['team'] for point in row['layouts'][mode]])

    def test_random_rotation_respects_mode_tier_and_last_map(self):
        from BattleDefinitions import OCEAN_MAP, RANDOM_MODES, choose_map, map_catalog
        original = os.environ.copy()
        self.addCleanup(lambda:(os.environ.clear(),os.environ.update(original)))
        os.environ.pop('WWS0712_BATTLE_MAP',None)
        os.environ.pop('WWS0712_UI_TEST',None)

        for mode in RANDOM_MODES.values():
            for tier in xrange(9 if mode[0]=='arms_race' else 1,11):
                eligible = {key for key,row in map_catalog().iteritems()
                            if mode[0] in row['rotation'] and
                            row['rotation'][mode[0]][0]<=tier<=row['rotation'][mode[0]][1]}
                first = choose_map(mode,tier=tier)
                self.assertIn(first,eligible)
                following = choose_map(mode,previous=first,tier=tier)
                self.assertIn(following,eligible-{first} or eligible)

        os.environ['WWS0712_UI_TEST']='1'
        for mode in RANDOM_MODES.values():
            self.assertNotEqual(choose_map(mode,previous=OCEAN_MAP,tier=10),OCEAN_MAP)

    def test_random_match_reports_local_queue_and_allows_cancellation(self):
        from port_arena import QUEUE_SHIP_TYPES, RANDOM_QUEUE_SECONDS
        from port_changes import blob
        arena = Arena(None,lambda:0.)
        arena.enter('queued')
        arena.queue = 1
        arena.queue_duration = RANDOM_QUEUE_SECONDS
        arena.queue_update_at = .5
        classes = QUEUE_SHIP_TYPES[:-1]
        arena.queue_roster = [dict(species=classes[i%len(classes)]) for i in xrange(24)]
        self.assertEqual(arena.queue_update(0),{})
        for elapsed,expected in ((.5,1),(6,13),(10,24)):
            notice, = arena.queue_update(elapsed)['sequence']
            self.assertEqual(notice['name'],'onQueueInfoReceived')
            payload = notice['data'].decode('hex')
            encoded = payload[2:]
            self.assertEqual(payload,'\1'+blob(encoded))
            total,ranged,counts = pickle.loads(encoded)
            self.assertEqual((total,ranged,sum(counts.values())),(expected,)*3)
            self.assertEqual(set(counts),set(QUEUE_SHIP_TYPES))
            self.assertEqual(arena.phase,'queued')
        self.assertEqual(arena.leave()['sequence'][0]['name'],'onDequeued')
        self.assertEqual(arena.tick(),{})
        arena.enter('queued')
        self.assertEqual(arena.queue_update(RANDOM_QUEUE_SECONDS)['sequence'][0]['name'],'onPrepareingForBattle')
