"""First launch and upgrades. All SQLite files live in a temporary folder."""
import copy
import os
import pickle
import sqlite3
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
import arena_results
import native_bootstrap as boot
import port_crew
import port_ships
import port_store


ERIE, CHESTER = 4293834736, 4292786160


def stats(state):
    stream = boot.initial_streams(state)[-1]
    assert stream['resourceId'] == 0x10d
    return pickle.loads(zlib.decompress(stream['data'].decode('hex')))[1][1]


def play(state, number, result='win'):
    return arena_results.settle(state, dict(id=number, sid=ERIE, outcome=result,
                                           seconds=90, damage=0, kills=0))


class BeginnerProfile(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix='0712-new-dock-')
        self.path = os.path.join(self.directory, 'player.sqlite3')
        self.prefs = os.path.join(self.directory, 'missing.xml')
        self.addCleanup(os.rmdir, self.directory)
        self.addCleanup(self.remove_profile)

    def remove_profile(self):
        if os.path.isfile(self.path):
            os.remove(self.path)

    def load(self, qa=False):
        return port_store.load_profile(self.path, self.prefs, qa=qa)

    def write(self, state):
        db = sqlite3.connect(self.path)
        try:
            with db:
                port_store.save(db, state)
        finally:
            db.close()

    def test_daily_only_erie_zero_commander_and_no_qa_grants(self):
        state = self.load()
        self.assertEqual([sid for sid, row in state['ships'] if row[0]], [ERIE])
        self.assertEqual((state['activeShip'], state['slots']), (ERIE, 3))
        self.assertEqual(state['wallet']['credits'], 10000)
        for currency in ('gold', 'freeXP', 'eliteXP', 'coal', 'steel'):
            self.assertEqual(state['wallet'][currency], 0)
        self.assertEqual(state['lootboxes']['lootExp'], 0)
        self.assertGreater(state['lootboxes']['dropAt'], 0)
        self.assertFalse(any(state['storage'].values()))
        self.assertEqual([r[4] - 1 for r in state['crews'][1]], [0])
        self.assertEqual(state['crews'][2][0], {1: ERIE})
        entry = stats(state)
        self.assertEqual([entry[key] for key in ('accTier','accPoints','accSeen','accSeenFeat')],
                         [1, 0, 1, 0])

    def test_test_grants_only_at_qa_creation(self):
        state = self.load(qa=True)
        self.assertEqual(sorted(sid for sid,row in state['ships'] if row[0]),sorted(boot.SHIPS))
        self.assertEqual([r[4] for r in state['crews'][1]], [20]*3)
        self.assertEqual(state['wallet']['gold'],100000)
        self.assertEqual(state['lootboxes']['lootExp'],37000)
        self.assertEqual(stats(state)['accTier'],15)
        state['wallet']['credits']=0
        state['lootboxes']['lootExp']=0
        self.write(state)
        restored=self.load(qa=True)
        self.assertEqual(restored['wallet']['credits'],0)
        self.assertEqual(restored['lootboxes']['lootExp'],0)

    def test_progress_is_persistent_and_settlement_is_idempotent(self):
        state = self.load()
        for n in range(1,6):
            report = play(state,n,('loss','win','draw')[n%3])
            self.assertEqual(report['account_points_prev'],n-1)
            self.assertTrue(play(state,n)['duplicate'])
            self.assertEqual(state['accountPoints'],n)
            self.assertEqual(stats(state)['accTier'],2 if n<5 else 3)
        play(state,6,'left')
        self.write(state)
        restored=self.load()
        self.assertEqual(stats(restored)['accPoints'],5)
        self.assertEqual(restored['wallet'],state['wallet'])
        self.assertEqual(restored['lootboxes'],state['lootboxes'])
        self.assertEqual(restored['crews'],state['crews'])
        self.assertNotIn('accountPoints',boot.DOCK_FIELDS)

    def test_newcomer_can_research_buy_hire_and_reopen(self):
        state = self.load()
        for n in range(3):
            play(state,n+1)
        self.assertTrue(port_ships.apply(state,'ExploreShip',dict(shipID=CHESTER,prevShipID=ERIE)))
        self.assertTrue(port_ships.apply(state,'BuyShip',dict(shipID=CHESTER)))
        self.assertTrue(port_crew.apply(state,'HireDefaultCrew',dict(shipID=CHESTER)))
        self.write(state)
        restored = self.load()
        self.assertTrue(dict(restored['ships'])[CHESTER][0])
        self.assertEqual(restored['slots'],2)
        self.assertIn(CHESTER,restored['crews'][2][0].values())
        # The first 1,000 XP and three sorties also complete monthly objectives.
        self.assertEqual(restored['wallet']['credits'],35700)
        self.assertEqual(restored['wallet']['gold'],30)

    def test_preexisting_dock_is_not_reset_or_reseeded(self):
        self.load()
        old = boot.starter(qa=True)
        old['wallet'].update(credits=39,gold=8,coal=0,steel=0)
        old['lootboxes']['lootExp']=17
        old['slots']=6
        old['playerName']='KeepMe'
        old['storage'][4293750704]=3
        old['arenaHistory']=[dict(id=1,outcome='left')]
        self.write(old)
        player=self.load()
        for key in ('wallet','activeShip','slots','crews','playerName','arenaHistory'):
            self.assertEqual(old[key],player[key])
        self.assertEqual(player['storage'][4293750704],3)
        self.assertEqual(player['lootboxes']['lootExp'],17)
        self.assertEqual(stats(player)['accTier'],15)
        self.assertEqual(sorted(sid for sid,row in player['ships'] if row[0]),sorted(boot.SHIPS))
        self.assertNotIn('accountPoints',player)

    def test_old_minimal_database_keeps_credits_and_selected_ship(self):
        db=sqlite3.connect(self.path)
        try:
            with db:
                db.execute('CREATE TABLE profile(id INTEGER PRIMARY KEY,credits INTEGER,activeShip INTEGER)')
                db.execute('INSERT INTO profile VALUES(1,10000,?)',(boot.SHIPS[2],))
        finally:
            db.close()
        state=self.load()
        self.assertEqual(state['wallet']['credits'],10000)
        self.assertEqual(state['activeShip'],boot.SHIPS[2])
        self.assertTrue(dict(state['ships'])[boot.SHIPS[2]][0])
        self.assertEqual(state['wallet']['gold'],0)

    def test_level_cap_and_failed_transactions_leave_progress_in_place(self):
        state=self.load()
        before=copy.deepcopy(state)
        self.assertRaises(ValueError,port_ships.apply,state,'BuySlot',{})
        self.assertEqual(state,before)
        state['accountPoints']=199
        play(state,1)
        play(state,2)
        self.assertEqual(state['accountPoints'],200)
        self.assertEqual(stats(state)['accTier'],15)
