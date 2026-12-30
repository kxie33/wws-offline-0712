"""Exercise the optional ship pack with a temporary in-memory account."""
import math
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import native_bootstrap
import port_arena
import port_crew
import port_items
import port_ships
from arena_air import AirWing
from arena_armor import shell_result
from arena_codec import ArenaCodec
from arena_consumables import BOOST, RAPID, SMOKE, SONAR, RADAR, REPAIR
from arena_duel import Duel, PLAYER


@unittest.skipUnless(port_ships.REFITS, 'requires the imported surface ships')
class RefitTests(unittest.TestCase):
    def setUp(self):
        self.state = port_ships.seed(native_bootstrap.starter(qa=True))
        self.state['wallet']['gold'] = 66875
        self.state['slots'] = 11

    def test_delivery_sale_and_repurchase_are_independent(self):
        state = self.state
        self.assertEqual(len(port_ships.REFITS), 11)
        old = dict(state['ships'])
        units = set()
        for sid, plan in port_ships.REFITS.items():
            ship = port_ships.SHIPS[sid]
            self.assertEqual(ship['group'], 'special')
            self.assertNotIn(ship['name'], port_ships.ARMORY_NAMES)
            self.assertEqual(ship['level'], port_ships.SHIPS[plan['base']]['level'])
            price = 2275 if plan['code']=='PASC971' else {'B':8500,'C':5950,'D':5100}[plan['code'][3]]
            self.assertEqual(port_ships.shop_price(ship), price)
            self.assertTrue(port_ships.buy_special(state, sid))
            for mid, part in ship['modules'].items():
                self.assertFalse(part['prev'] or part['nextShips'])
                self.assertNotIn(mid, units)
                units.add(mid)
            self.assertEqual(state['hold'][sid], {ship['permoflages'][0]:1})
        self.assertEqual(len(units), 51)
        self.assertEqual((state['wallet']['gold'], state['slots']), (0, 0))
        for sid in port_ships.REFITS:
            port_ships.apply(state, 'SellShip', {'shipID':sid})
            self.assertFalse(dict(state['ships'])[sid][0])
        self.assertEqual(state['slots'], 11)
        state['wallet']['gold'] = 66875
        for sid, plan in port_ships.REFITS.items():
            port_ships.buy_special(state, sid)
            base = plan['base']
            self.assertEqual(dict(state['ships']).get(base), old.get(base))
        self.assertEqual((state['wallet']['gold'], state['slots']), (0, 0))

    def test_native_fittings_and_both_salvos(self):
        layouts = {'PASB961': (4,3,40.), 'PASD962': (3,3,5.5), 'PJSB963': (3,4,28.),
                   'PRSD964': (4,2,4.6), 'PASB965': (4,3,29.), 'PASC966': (3,3,5.5),
                   'PGSC967': (4,3,13.7), 'PFSC968': (3,3,20.), 'PBSC969': (5,2,4.6),
                   'PZSD970': (3,2,5.), 'PASC971': (8,2,5./1.2)}
        codec = ArenaCodec()
        for sid, plan in port_ships.REFITS.items():
            port_ships.buy_special(self.state, sid)
            row = dict(self.state['ships'])[sid]
            code = plan['code']
            count, barrels, delay = layouts[code]
            for ammo in range(2):
                spec = port_arena.native_ship(self.state, sid)
                units = port_ships._stock(port_ships.SHIPS[sid])
                self.assertEqual(set(struct.unpack('<10I', spec['cd'][:40])[1:])-{0}, set(units.values()))
                guns = spec['guns']
                self.assertEqual(guns['mountBarrels'], [barrels]*count)
                self.assertEqual(guns['delay'], delay)
                self.assertEqual(list(guns['ammoTypes']), ['HE','AP'])
                self.assertEqual(len(spec['systems']['guns']), count)
                if code=='PASB961':
                    self.assertEqual(spec['motion'][0], 38.)
                    self.assertIn(3, spec['consumables'])
                if code=='PJSB963':
                    self.assertEqual(sorted(b['barrels'] for b in spec['secondaries']), [2]*12+[3]*2)
                    self.assertEqual({b['distance'] for b in spec['secondaries']}, {200.})
                if code=='PASC966':
                    self.assertEqual(set(spec['consumables']), {0,2,7,9})
                bot = port_arena.opponent(sid)
                self.assertTrue(port_arena.world(codec, spec, bot, 999))
                duel = Duel(codec, spec, bot, AirWing(sid,row))
                duel.effects.main_dispersion[PLAYER] = 0.
                duel.ammo = ammo
                duel.cursor[0] = duel.bot.position
                self.assertTrue(duel.click(True))
                self.assertEqual(len(duel.effects.pending), count*barrels)
                self.assertFalse(duel.click(True))
                duel.tick(6.)
                self.assertGreater(duel.stats['mainHits'], 0, code)

    def test_san_juan_isolated_projectiles_and_reload(self):
        atlanta, san_juan = 4288591856, 3276716016
        for sid in (atlanta, san_juan):
            port_ships.buy_special(self.state, sid)
        base = port_arena.native_ship(self.state, atlanta)
        ship = port_arena.native_ship(self.state, san_juan)
        for field in ('hp','motion','consumables','armor'):
            self.assertEqual(ship[field], base[field])
        guns = ship['guns']
        self.assertAlmostEqual(guns['distance']*30., 13344.)
        self.assertAlmostEqual(base['guns']['distance']*30., 11120.)
        self.assertEqual(base['guns']['delay'], 5.)
        for row, old in zip(guns['ammo'], base['guns']['ammo']):
            self.assertNotEqual(row[0], old[0])
            self.assertAlmostEqual(row[1], 1029.6)
            self.assertEqual(old[1], 792.)
            shell = guns['shellOverrides'][str(row[0])]
            source = base['guns']['shellOverrides'][str(old[0])]
            self.assertEqual(shell['bulletSpeed'], row[1])
            self.assertEqual(shell['alphaDamage'], source['alphaDamage'])
            if shell['ammoType']=='HE':
                self.assertAlmostEqual(shell['alphaPiercingHE'], 28.35)
                self.assertEqual(source['alphaPiercingHE'], 21.)
                self.assertEqual(shell['burnProb'], source['burnProb'])
                for plate,kind in ((28.,'penetration'), (29.,'shatter')):
                    hit = dict(plate=plate,angle=0.,at=0.,name='Cas_Belt',material=65597)
                    self.assertEqual(shell_result(shell,[hit],800.)['kind'], kind)
        torp, = ship['tubes']['ammo']
        self.assertEqual(base['tubes']['ammo'][0][1:3], [65.,150.])
        self.assertNotEqual(torp[0], base['tubes']['ammo'][0][0])
        self.assertEqual(torp[1], 68.)
        self.assertAlmostEqual(torp[2]*30., 7000.)
        for launcher in ship['tubes']['launchers']:
            ammo = launcher['ammo']
            self.assertEqual([ammo['id'],ammo['speed'],ammo['range']], torp[:3])
        row = dict(self.state['ships'])[san_juan]
        duel = Duel(ArenaCodec(), ship, port_arena.opponent(san_juan), AirWing(san_juan,row))
        duel.cursor[0] = duel.bot.position
        self.assertTrue(duel.click(True))
        self.assertAlmostEqual(duel.gun_ready[0]-duel.clock, 5./1.2)
        duel.effects.pending = []
        self.assertTrue(duel.launch(1, 0, (1.,0.,0.)))
        self.assertEqual(len(duel.effects.pending), 4)
        for trail in duel.effects.pending:
            self.assertEqual(trail['item'], torp[0])
            dx,_,dz = trail['vector']
            travel = math.hypot(dx,dz)*(trail['at']-trail['born'])
            self.assertAlmostEqual(travel*30., 7000.)

    def test_crew_upgrade_and_secondary_fire(self):
        for sid,plan in port_ships.REFITS.items():
            port_ships.buy_special(self.state, sid)
            self.assertTrue(port_crew.apply(self.state, 'HireDefaultCrew', dict(shipID=sid)))
            ship = port_ships.SHIPS[sid]
            key = next(k for k in sorted(port_items.ITEMS) if port_items.modernization_allowed(ship, 0, k))
            self.state['storage'][key] = 1
            port_items.apply(self.state, 'InstallModernization', dict(shipID=sid, slot=0, modernizationID=key))
            row = dict(self.state['ships'])[sid]
            self.assertEqual(row[3][0][0], key)
            spec = port_arena.native_ship(self.state, sid)
            self.assertTrue(spec['crew'])
            if plan['secondary']:
                duel = Duel(ArenaCodec(), spec, port_arena.opponent(sid), AirWing(sid,row))
                # Start at 4.5 km, inside all three secondary ranges.
                duel.player.position = (0.,0.,150.)
                duel.bot.position = (0.,0.,0.)
                duel.player.yaw = math.pi/2
                duel.tick(.125)
                self.assertGreater(duel.shots['secondaryHE'], 0, plan['code'])

    def test_converted_launchers_and_consumables(self):
        actions = {'PASB961':(BOOST,), 'PJSB963':(RAPID,), 'PASB965':(SONAR,),
                   'PASC966':(SMOKE,REPAIR), 'PFSC968':(RADAR,BOOST),
                   'PBSC969':(RADAR,), 'PZSD970':(SONAR,)}
        for sid, plan in port_ships.REFITS.items():
            code = plan['code']
            port_ships.buy_special(self.state, sid)
            spec = port_arena.native_ship(self.state, sid)
            row = dict(self.state['ships'])[sid]
            codec = ArenaCodec()
            duel = Duel(codec, spec, port_arena.opponent(sid), AirWing(sid,row))
            duel.air.initial(codec)
            duel.initial()
            for kind in actions.get(code, ()):
                if kind==REPAIR:
                    duel.score(False, 3000)
                self.assertTrue(duel.consumables.use(kind), (code,kind))
                self.assertFalse(duel.consumables.use(kind))
            if not spec['tubes']:
                continue
            self.assertEqual(duel.single_slots, code=='PBSC969')
            if plan['tubes']:
                donor = plan['tubes']
                other = port_arena.native_ship(dict(ships=[(donor,port_ships._unfitted(True))],
                                                   crews=(0,[],({},))), donor)
                self.assertEqual(spec['tubes']['ammo'], other['tubes']['ammo'])
            duel.clock = 500.
            duel.tube_choice = 0
            for i in range(spec['tubes']['count']):
                duel.effects.pending = []
                self.assertTrue(duel.launch(1<<i, 0, (1.,0.,0.)))
                self.assertEqual(len(duel.effects.pending), 1 if duel.single_slots else spec['tubes']['barrels'])


if __name__=='__main__':
    unittest.main()
