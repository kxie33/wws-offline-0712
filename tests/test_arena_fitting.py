"""In-memory 1219756 ShipConfig.cd tests. No database or client."""
import copy
import json
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import native_bootstrap
import native_msgpack
import port_items
import port_ships
import ship_extensions
from arena_codec import ArenaCodec
from arena_effects import CATALOG, IMPORTED_TUBES
from arena_fitting import compact, concealment, sensor_consumables


START = 4293834736
PREFIX = (9, 4293668848, 4292849648, 0, 4293308400, 4293767152, 0, 0, 0, 0)
CAMO, FLAG, ENSIGN = 4293849008, 4282216368, 4283297712
CONCEALMENT, HAKURYU, MUSASHI = 4265791408, 4277122768, 3761190608


def unpack(data):
    return struct.unpack('<%dI' % (len(data) // 4), data)


class BattleCatalogTests(unittest.TestCase):
    """Check the actual base and extension data loaded by the offline client."""
    def test_ocean_boarding_preserves_server_modules(self):
        # Brest drops the template torpedo unit. The verified Amalfi tree
        # retains the port tube but replaces all four other client IDs.
        restored = ('4181636848','3200006466','3200006464') in IMPORTED_TUBES
        cases = ((4075730768, (3200006148, 3200006150, 0, 3200006147, 3200006149)),
                 (4181636848, (3200015002, 3200015000, 3200006464 if restored else 0, 3200015003, 3200015001)))
        if not all(sid in port_ships.SHIPS for sid, _ in cases):
            self.skipTest('Supplemental cruisers unavailable')
        for sid, expected in cases:
            ship = port_ships.SHIPS[sid]
            stock = port_ships._stock(ship)
            data = list(port_ships._unfitted(True))
            data[2] = struct.pack('<I', stock['_Hull'])
            self.assertEqual(unpack(compact(sid, data))[1:6], expected)
            self.assertEqual(port_ships._installed(ship, data[2]), stock)

    def test_profiles_match_all_client_slots(self):
        def check(row, key):
            profiles = row.get('dispersion')
            self.assertTrue(profiles, key)
            self.assertEqual(len(profiles), row['count'], key)
            self.assertTrue(all(isinstance(p, dict) and p for p in profiles), key)

        for sid, hulls in CATALOG['ships'].iteritems():
            for hull, modules in hulls.iteritems():
                for module, row in modules.iteritems():
                    if 'launchers' not in row:
                        check(row, (sid, hull, module))
        for sid, hulls in CATALOG['secondaries'].iteritems():
            for hull, slots in hulls.iteritems():
                for n, row in enumerate(slots):
                    check(row, (sid, hull, n))

    def test_port_upgrades_have_battle_entries(self):
        # A missing entry silently falls back to no effect in battle.
        required = {
            '4290957232': ('airplanesAntiAirAura',),
            '4273131440': ('burnProb', 'floodProb'),
            '4251111344': ('sonarSearchWorkTime',),
            '4253208496': ('crashCrewWorkTime',),
        }
        for item, names in required.iteritems():
            modifiers = CATALOG['fittingModifiers'][item]
            for name in names:
                self.assertIn(name, modifiers, item)
                self.assertNotEqual(modifiers[name], 1, (item, name))


class ArenaFittingTests(unittest.TestCase):
    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        port_items.seed(self.state)

    def dock(self, sid=START):
        return dict(self.state['ships'])[sid]

    def equip(self, op, **kwargs):
        self.assertTrue(port_items.apply(self.state, op, dict(kwargs, shipID=START)))

    def test_default_order_and_outer_blob(self):
        cd = compact(START, self.dock())
        self.assertIs(type(cd), str)
        self.assertEqual(unpack(cd), PREFIX + (0,) * 7)
        wire = ArenaCodec()
        self.assertEqual(wire.encode(dict(kind='SHIP_CONFIG'), dict(shipId=START, cd=cd)),
                         struct.pack('<BIB', 1, START, 68) + cd)

    def test_port_equipment_round_trip(self):
        self.equip('BuyAndInstallModernization', slot=0, modernizationID=4262645680, currency='CR')
        self.equip('InstallFlags', flagsID=FLAG)
        self.equip('InstallCamouflage', camouflageID=CAMO)
        self.equip('SwitchCamouflageColor', camouflageID=CAMO, value=1)
        self.equip('SetFlagsAutorecharging', flagsID=FLAG, currency='GL')
        self.equip('InstallDefaultConsumable', slot=0)
        self.equip('SetShipAutoPurchasing', category='consumables', enabled=1)
        self.equip('InstallEnsign', ensignID=ENSIGN)
        snapshot = copy.deepcopy(self.state)
        data = compact(START, self.dock())
        self.assertEqual(unpack(data), PREFIX + (1, 4262645680, 2, FLAG, CAMO, 4, 1, CAMO, 1,
                                                1, 4293042096, 1, 1, ENSIGN))
        self.assertEqual(self.state, snapshot)
        recovered = native_msgpack.loads(native_msgpack.dumps(self.dock()))
        self.assertEqual(compact(START, recovered), data)

    def test_color_preferences_do_not_equip_items(self):
        self.equip('InstallCamouflage', camouflageID=CAMO)
        self.equip('SwitchCamouflageColor', camouflageID=CAMO, value=1)
        self.equip('UninstallCamouflage')
        self.assertEqual(unpack(compact(START, self.dock())), PREFIX + (0, 0, 0, 1, CAMO, 1, 0, 0, 0))

    def test_concealment_composes_equipped_ship_air_and_commander_coefficients(self):
        for name, values in (
            ('BuyAndInstallModernization', dict(slot=4,modernizationID=CONCEALMENT,currency='CR')),
            ('InstallCamouflage',dict(camouflageID=CAMO)),
        ):
            self.assertTrue(port_items.apply(self.state, name, dict(values,shipID=HAKURYU)))
        row = self.dock(HAKURYU)
        crew = list(self.state['crews'][1][1])
        crew[5] = [12,34,34]
        profile = dict(ship=10.,plane=8.,fireShip=3.,firePlane=2.,smoke=2.,gunSmoke=5.)
        fitted, native = concealment(HAKURYU, row, profile, crew)
        self.assertAlmostEqual(fitted['ship'], 10.*.85*.97*.76)
        self.assertAlmostEqual(fitted['plane'], 8.*.85*.76)
        self.assertEqual([fitted[k] for k in ('fireShip','firePlane','smoke','gunSmoke')],[3.,2.,2.,5.])
        self.assertEqual(profile['ship'],10.)
        self.assertEqual(native,dict(effectiveness=1.,learnedSkills=(1 << 11) | (1 << 33),paramsId=crew[1]))
        wire = ArenaCodec()
        self.assertEqual(wire.encode(dict(kind='CREW_MODIFIERS_COMPACT_PARAMS'), native),
                         struct.pack('<fQI',1.,(1 << 11) | (1 << 33),crew[1]))

    def test_concealment_retraining_depends_on_ship_group_and_progress(self):
        profile = dict(ship=10.,plane=8.)
        crew = list(self.state['crews'][1][1])
        crew[5:11] = ([12], 4279220208, 0, 0, 0, 0)
        row = self.dock(HAKURYU)
        fitted,native = concealment(HAKURYU, row, profile, crew)
        self.assertEqual(native['effectiveness'],.5)
        self.assertAlmostEqual(fitted['ship'],8.8)
        crew[6],crew[8],crew[9] = HAKURYU, 1000, 900
        self.assertEqual(concealment(HAKURYU,row,profile,crew)[1]['effectiveness'],.5)
        special,native = concealment(MUSASHI,port_ships._unfitted(True),profile,crew)
        self.assertEqual(native['effectiveness'],1.)
        self.assertAlmostEqual(special['ship'],7.9)
        crew[9] = 1000
        self.assertEqual(concealment(HAKURYU,row,profile,crew)[1]['effectiveness'],1.)

    def test_saved_color_and_unequipped_upgrade_do_not_affect_concealment(self):
        self.equip('InstallCamouflage', camouflageID=CAMO)
        self.equip('SwitchCamouflageColor', camouflageID=CAMO, value=1)
        self.equip('UninstallCamouflage')
        profile = dict(ship=10.,plane=8.)
        self.assertEqual(concealment(START,self.dock(),profile),
                         (profile,dict(effectiveness=1.,learnedSkills=0,paramsId=0)))

    def test_sensor_upgrade_changes_only_matching_fitted_timing(self):
        hydro, smoke, radar = 4251111344, 4255305648, 4250062768
        row = port_ships._unfitted(True)
        row[3][0].extend((0,hydro,smoke))
        equipped = {7:dict(consumableType='smokeGenerator',workTime=20.,lifeTime=80.,radius=15.),
                    11:dict(consumableType='sonar',workTime=60.,distShip=200.,distTorpedo=100.),
                    13:dict(consumableType='rls',workTime=20.,distShip=300.)}
        modified = sensor_consumables(row,equipped)
        self.assertEqual((round(modified[7]['workTime'],6),modified[7]['lifeTime']), (29.,78.))
        self.assertEqual((modified[11]['workTime'],modified[11]['distTorpedo']), (78.,100.))
        self.assertEqual(modified[13], equipped[13])
        self.assertEqual((equipped[7]['workTime'],equipped[11]['workTime']), (20.,60.))
        row[3][0][1] = radar
        self.assertEqual(sensor_consumables(row,equipped)[13]['workTime'],26.)

    def test_selected_components_and_actual_bundle_skin(self):
        sid, skin = 3552458448, 3761696464
        port_ships.grant_bundle_ship(self.state, sid, skin)
        owned, xp, _, systems = self.dock(sid)
        row = (owned, xp, struct.pack('<I', 3473682128), systems)
        words = unpack(compact(sid, row))
        self.assertEqual(words[:2], (9, 3473682128))
        self.assertEqual(words[10:], (0, 1, skin, 0, 0, 0, 0, 0))

    def test_catalog_and_native_finishes(self):
        types = ('_Hull', '_Artillery', '_Torpedoes', '_Suo', '_Engine',
                 '_FlightControl', '_Fighter', '_TorpedoBomber', '_DiveBomber')
        records = {}
        if ship_extensions.PACKAGE:
            with open(ship_extensions.CLIENT_DATA, 'rb') as stream:
                records = json.load(stream)['records']
        count = 0
        for sid, ship in port_ships.SHIPS.items():
            row = port_ships._unfitted(True)
            words = unpack(compact(sid, row))
            self.assertEqual(words[0], 9)
            expected = {spec['type']: int(key) for key, spec in ship['modules'].items() if not spec['prev']}
            # For fixed imports, check the wire slots independently against the
            # client's own upgrade tree, including hull-mounted torpedoes.
            record = records.get(ship['name'], {})
            tree = record.get('$components', {}).get('ShipUpgradeInfo', {}).get('$set', {})
            units = [records[k] for k in tree if k in records and records[k]['typeinfo']['type'] == 'Unit']
            if units and record['group'] == 'special' and ship['species'] != 'AirCarrier':
                # The client template retains its original group. Researchable
                # variants must point to stock, never displace it on first fit.
                upgrades = port_ships.NATIVE_RESEARCH.get(sid,{}).get('upgrades',{})
                variants = [u for u in units if tree[u['name']]['$set'].get('prev')]
                self.assertEqual({str(u['id']) for u in variants},set(upgrades),ship['name'])
                for unit in variants:
                    base = tree[unit['name']]['$set']['prev']
                    self.assertEqual(records[base]['typeinfo']['species'],unit['typeinfo']['species'])
                    self.assertFalse(tree[base]['$set']['prev'])
                units = [u for u in units if u not in variants]
                expected = {'_' + unit['typeinfo']['species'][:-4]: unit['id'] for unit in units}
                self.assertEqual(len(expected), len(units), ship['name'])
            self.assertEqual({k: v for k, v in zip(types, words[1:10]) if v}, expected, ship['name'])
            for key in ship['permoflages']:
                row[3][1][0][:] = [key]
                self.assertEqual(unpack(compact(sid, row))[10:], (0, 1, key, 0, 0, 0, 0, 0))
                count += 1
        extra = len(port_ships.REFITS)
        self.assertEqual((len(port_ships.SHIPS)-extra, count-extra), (1043, 1348) if ship_extensions.PACKAGE else (471, 474))

    def test_invalid_rows_do_not_emit_misleading_data(self):
        row = self.dock()
        for packed in ('\0', struct.pack('<I', 3473682128)):
            self.assertRaises(ValueError, compact, START, (True, 0, packed, row[3]))
        for ids in ([ENSIGN], [FLAG, FLAG], [3761696464], [CAMO, 4292800432]):
            row[3][1] = (ids, 0, [])
            self.assertRaises(ValueError, compact, START, row)
        self.assertRaises(ValueError, compact, START, port_ships._unfitted(False))


if __name__ == '__main__':
    unittest.main()
