"""1219756 dock equipment tests. No game process or on-disk save is used."""
import copy
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import native_bootstrap
import port_changes
import port_items
import port_ships
import port_store
import port_tiny

HAKU, MIDWAY, ATAGO, ENTERPRISE = 4277122768, 4279220208, 4255037136, 3762272240
MOD_0, MOD_1 = 4290957232, 4273131440
COMMON, PERMANENT, SKIN = 4293849008, 4168642480, 4170641392
FLAG, ENSIGN = 4293750704, 4283297712
PREMIUM, BASIC = 4284653488, 4293042096


class ItemTests(unittest.TestCase):
    def setUp(self):
        self.state = native_bootstrap.starter(qa=True)
        port_items.seed(self.state)
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE dock(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')
        self.db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')

    def reload(self):
        with self.db:
            port_store.save(self.db, self.state)
            self.state = port_store.read(self.db)

    def slots(self, sid=HAKU):
        return dict(self.state['ships'])[sid][3]

    def tx(self, op, sid=HAKU, **args):
        before = copy.deepcopy(self.state)
        args['shipID'] = sid
        self.assertTrue(port_items.apply(self.state, op, args))
        delta = port_changes.changes(before, self.state)
        return port_tiny.loads(port_tiny.dumps(delta))

    def refuse(self, op, sid=HAKU, **args):
        before = copy.deepcopy(self.state)
        args['shipID'] = sid
        self.assertRaises(ValueError, port_items.apply, self.state, op, args)
        self.assertEqual(self.state, before)

    def test_native_modernization_requests_and_resale(self):
        # Native requests 25252/21, /32 and /35 include a purchase into
        # slot 1 with slot 0 still empty, followed by two adjacent slots.
        port_ships.buy_special(self.state, ATAGO)
        credits = self.state['wallet']['credits']
        gold = self.state['wallet']['gold']
        first = self.tx('BuyAndInstallModernization', ATAGO, slot=1,
                        modernizationID=MOD_1, currency='CR')
        self.assertEqual(first['changedShips'][ATAGO]['slots'][0]['slots'],
                         [[[], 0], [[], MOD_1]])
        self.tx('BuyAndInstallModernization', slot=0, modernizationID=MOD_0, currency='CR')
        self.tx('BuyAndInstallModernization', slot=1, modernizationID=MOD_1, currency='CR')
        self.reload()
        self.assertEqual(self.slots(ATAGO)[0], [0, MOD_1])
        self.assertEqual(self.slots()[0], [MOD_0, MOD_1])
        self.assertEqual(self.state['wallet']['credits'], credits - 625000)
        self.refuse('BuyAndInstallModernization', slot=1, modernizationID=MOD_1, currency='CR')
        self.tx('UninstallModernization', slot=1)
        self.assertEqual(self.state['wallet']['gold'], gold - 25)
        self.assertEqual(self.state['storage'][MOD_1], 1)
        self.reload()
        self.tx('InstallModernization', MIDWAY, slot=1, modernizationID=MOD_1)
        self.assertEqual(self.state['storage'][MOD_1], 0)
        self.tx('SellModernization', MIDWAY, slot=1)
        self.reload()
        self.assertEqual(self.state['wallet']['credits'], credits - 500000)
        self.assertEqual(self.slots(MIDWAY)[0], [0, 0])
        self.refuse('SellModernization', MIDWAY, slot=1)

    def test_native_camouflage_purchase_and_replacement(self):
        # Same order as 34752/25, then 25252/37, across a save/reload.
        self.tx('InstallCamouflage', camouflageID=COMMON)
        self.tx('SetCamouflageAutorecharging', camouflageID=COMMON, currency='CR')
        self.reload()
        gold = self.state['wallet']['gold']
        self.assertEqual(self.state['storage'][COMMON], 19)
        before = copy.deepcopy(self.state)
        self.tx('BuyPermoflage', currency='GL', permoflageID=PERMANENT)
        self.tx('UninstallCamouflage')
        self.tx('InstallPermoflage', permoflageID=PERMANENT, verbal=False)
        diff = port_changes.changes(before, self.state)
        self.assertEqual(diff['hold'], {HAKU: {PERMANENT: 1}})
        self.assertEqual(diff['changedShips'][HAKU]['slots'][1]['slots'], [([], PERMANENT)])
        self.assertEqual(diff['storage'], {COMMON: 20})
        self.reload()
        self.assertEqual(self.slots()[1][0], [PERMANENT])
        self.assertEqual(self.state['wallet']['gold'], gold - 5000)
        self.refuse('InstallPermoflage', MIDWAY, permoflageID=PERMANENT)
        self.refuse('BuyPermoflage', currency='GL', permoflageID=PERMANENT)
        self.tx('UninstallCamouflage')
        self.tx('InstallPermoflage', permoflageID=PERMANENT)
        self.assertEqual(self.state['wallet']['gold'], gold - 5000)
        self.assertNotIn(PERMANENT, self.state['storage'])

    def test_permanent_skin_persists_on_its_own_ship(self):
        port_ships.buy_special(self.state, ENTERPRISE)
        original = self.slots(ENTERPRISE)[1][0][0]
        gold = self.state['wallet']['gold']
        self.tx('BuyPermoflage', ENTERPRISE, permoflageID=SKIN, currency='GL')
        self.tx('UninstallCamouflage', ENTERPRISE)
        self.tx('InstallPermoflage', ENTERPRISE, permoflageID=SKIN)
        self.reload()
        self.assertEqual(self.slots(ENTERPRISE)[1][0], [SKIN])
        self.assertEqual(self.state['hold'][ENTERPRISE], {SKIN: 1, original: 1})
        self.tx('UninstallCamouflage', ENTERPRISE)
        self.tx('InstallPermoflage', ENTERPRISE, permoflageID=original)
        self.assertEqual(self.state['wallet']['gold'], gold - 5000)
        self.refuse('BuyPermoflage', permoflageID=SKIN, currency='GL')
        self.refuse('BuyPermoflage', permoflageID=4179029712, currency='GL')

    def test_color_and_auto_resupply_follow_the_correct_exterior(self):
        self.tx('InstallCamouflage', camouflageID=COMMON)
        self.tx('InstallFlags', flagsID=FLAG)
        self.tx('SetFlagsAutorecharging', flagsID=FLAG, currency='GL')
        self.tx('SetShipAutoPurchasing', category='flags', enabled=True)
        self.tx('SetShipAutoRecharging', category='flags', enabled=True)
        self.assertEqual(self.slots()[1][1], 1 + 8 + 16)
        switch = self.tx('SwitchCamouflageColor', camouflageID=COMMON, value=1)
        self.assertEqual(switch['changedShips'][HAKU]['slots'][1]['colorSchemes'], {COMMON: 1})
        self.refuse('SwitchCamouflageColor', camouflageID=PERMANENT, value=0)
        self.tx('UninstallCamouflage')
        self.reload()
        self.assertEqual(self.slots()[1][1], 1 + 4 + 8)
        self.assertEqual(dict(self.slots()[1][2]), {COMMON: 1})
        self.tx('UninstallFlags', flagsID=FLAG)
        self.assertEqual(self.slots()[1][1], 1 + 4)
        self.assertEqual(self.state['storage'][FLAG], 20)

    def test_real_ensigns_and_consumables(self):
        port_items.seed_ensigns(self.state)
        self.assertEqual(self.state['storage'][ENSIGN], 1)
        self.tx('InstallEnsign', ensignID=ENSIGN)
        self.tx('InstallEnsign', MIDWAY, ensignID=ENSIGN)
        self.tx('UninstallEnsign', ensignID=ENSIGN)
        self.reload()
        self.assertEqual(self.slots(MIDWAY)[3], [ENSIGN])
        self.assertEqual(self.state['storage'][ENSIGN], 1)
        credits = self.state['wallet']['credits']
        self.tx('BuyAndInstallConsumable', slot=0, consumableID=PREMIUM, currency='CR')
        self.reload()
        self.assertEqual(self.slots()[2][0], [PREMIUM])
        self.tx('InstallDefaultConsumable', slot=0)
        self.assertEqual(self.slots()[2][0], [BASIC])
        self.assertEqual(self.state['storage'][PREMIUM], 1)
        self.tx('InstallConsumable', slot=0, consumableID=PREMIUM)
        self.assertEqual(self.state['wallet']['credits'], credits - 22500)
        self.assertEqual(self.state['storage'][PREMIUM], 0)

    def test_rejected_edits_do_not_change_slots_or_items(self):
        self.refuse('InstallModernization', slot=1, modernizationID=MOD_1)
        self.refuse('InstallModernization', slot=5, modernizationID=123)
        self.refuse('BuyAndInstallModernization', slot=0, modernizationID=MOD_1, currency='CR')
        self.refuse('BuyAndInstallModernization', 4293834736, slot=0, modernizationID=MOD_0, currency='CR')
        self.refuse('BuyPermoflage', permoflageID=PERMANENT, currency='CR')
        self.refuse('InstallConsumable', slot=1, consumableID=PREMIUM)
        self.refuse('SetShipAutoRecharging', category='camouflage', enabled='false')
        self.refuse('InstallEnsign', ensignID=1)
        self.state['wallet']['gold'] = 0
        self.refuse('BuyPermoflage', permoflageID=PERMANENT, currency='GL')
        self.state['locked'][HAKU] = 1
        self.refuse('InstallCamouflage', camouflageID=COMMON)

    def test_catalog_permanent_finishes(self):
        counts = {'Skin': 0, 'Permoflage': 0}
        for sid, ship in port_ships.SHIPS.items():
            if ship['group'] not in port_ships.TREE_GROUPS + ('special',):
                continue
            for key in ship['permoflages']:
                item = port_items.ITEMS[key]
                if not item['canBuy']:
                    continue
                self.state = native_bootstrap.starter(qa=True)
                self.state['ships'] = [(sid, port_ships._unfitted(True))]
                currency = 'GL' if item['costGold'] else 'CR'
                self.tx('BuyPermoflage', sid, permoflageID=key, currency=currency)
                self.tx('InstallPermoflage', sid, permoflageID=key)
                self.reload()
                self.tx('UninstallCamouflage', sid)
                self.tx('InstallPermoflage', sid, permoflageID=key)
                self.assertEqual(self.slots(sid)[1][0], [key])
                self.assertEqual(self.state['hold'][sid], {key: 1})
                counts[item['kind']] += 1
        extra = len(port_ships.REFITS)
        # San Juan inherits Atlanta's bundle-only permanent finish.
        expected = (48,415) if len(port_ships.SHIPS)-extra==1043 else (10,159)
        self.assertEqual(counts, {'Skin': expected[0], 'Permoflage': expected[1]})


if __name__ == '__main__':
    unittest.main()
