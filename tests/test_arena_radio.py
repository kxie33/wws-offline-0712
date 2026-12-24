# coding: utf-8
"""Exercise the offline fleet chat and its native delivery hook without a save."""
import os
import random
import sys
import unittest
from test_arena_fleet import fleet_scene, raw, PLAYER, BOT
from arena_radio import FleetChat, recollection
import newport
import operations
import operation_scenarios

sys.path.insert(0,os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'tools'))
from native_fleet_chat import AVATAR


class RadioTests(unittest.TestCase):
    def setUp(self):
        self.duel=fleet_scene()
        self.fleet=self.duel.fleet
        self.chat=FleetChat(None,71)

    def tick(self,now):
        return self.chat.tick(now,self.fleet,self.duel.w)

    def sink(self,key):
        s=self.fleet.ships[key]
        self.assertTrue(self.fleet.apply(PLAYER if s.team else BOT,key,s.hp,'main','mainHE')[1])

    def test_no_idle_chatter_or_global_rng_use(self):
        before=random.getstate()
        for t in range(100):
            self.assertFalse(self.tick(t))
        self.sink(PLAYER)
        self.assertFalse(self.tick(100))
        self.assertIsNone(self.chat.pending)
        self.sink(1002)
        self.assertFalse(self.tick(101))
        self.chat.quiet(104)
        self.assertFalse(self.tick(108))
        message=raw(self.tick(112)[1])
        self.assertIn('offline_fleet_team',message)
        self.assertIn(':Ally:',message)
        self.assertIn(next(iter(self.chat.lines)).encode('utf-8'),message)
        self.assertEqual(random.getstate(),before)

    def test_all_operations_mute_enemies_including_new_waves(self):
        for cls in (newport.Newport,operations.Mission,operations.Annihilation,
                    operation_scenarios.ScenarioMission):
            self.chat=FleetChat(cls,41)
            self.fleet=fleet_scene().fleet
            self.sink(BOT)
            self.assertFalse(self.tick(10))
            self.sink(2002)
            self.assertFalse(self.tick(15))
            self.assertIsNone(self.chat.pending)
            self.sink(1002)
            self.assertFalse(self.tick(21))
            self.assertIn('offline_fleet_team',raw(self.tick(28)[1]))
            self.assertEqual(self.chat.speakers,{1002})

    def test_reply_from_living_teammate_and_match_limit(self):
        self.sink(BOT)
        self.tick(20)
        first=raw(self.tick(27)[1])
        self.assertIn('offline_fleet_all',first)
        self.assertIn(self.fleet.ships[BOT].name,first)
        self.assertTrue(self.chat.pending)
        self.assertIn(':Second:',raw(self.tick(36)[1]))
        self.sink(1002)
        self.tick(150)
        self.assertIn('offline_fleet_team',raw(self.tick(160)[1]))
        self.sink(2002)
        self.assertFalse(self.tick(300))
        self.assertIsNone(self.chat.pending)
        self.assertEqual(self.chat.exchanges,2)

    def test_scripted_ships_and_stale_lines_stay_quiet(self):
        s=self.fleet.ships[1002]
        for name in (':Repair:',':Romeo:',':Flagship:'):
            s.name=name
            self.assertFalse(self.chat.eligible(s))
        s.name=':Ally:'
        s.ship=dict(s.ship,species='Auxiliary')
        self.assertFalse(self.chat.eligible(s))
        s.ship.update(species='Cruiser',transport=True)
        self.assertFalse(self.chat.eligible(s))
        self.sink(BOT)
        self.tick(5)
        self.assertTrue(self.chat.pending)
        self.chat.quiet(10)
        self.assertFalse(self.tick(11))
        self.assertFalse(self.tick(32))
        self.assertIsNone(self.chat.pending)

    def test_no_reply_if_responder_sank_or_went_into_reserve(self):
        for state in ('sunk','reserve'):
            self.chat=FleetChat(None,71)
            self.fleet=fleet_scene().fleet
            self.sink(BOT)
            self.tick(1)
            self.tick(8)
            self.assertTrue(self.chat.pending)
            if state=='sunk':
                self.sink(2002)
            else:
                self.fleet.ships[2002].reserve=True
            self.assertFalse(self.tick(17))
            self.assertEqual(self.chat.speakers,{BOT})

    def test_individual_memory_and_legacy_records(self):
        self.assertIsNone(recollection({},True))
        self.assertIsNone(recollection({'lastSortie':{'kills':0}},True))
        member={'role':'scout','lastSortie':{'kills':1,'jointKills':1,'outcome':'win'}}
        self.chat.members={1002:member}
        self.sink(1002)
        self.tick(0)
        self.assertIn(recollection(member,False).encode('utf-8'),raw(self.tick(7)[1]))
        self.assertNotEqual(recollection(member,True),recollection(member,False))

    def test_client_channels_and_existing_handlers(self):
        seen=[]
        class Avatar(object):
            def onChatMessage(self,*args):
                return 'forwarded'
        env=dict(PlayerAvatar=Avatar,onBattleChatMessage=lambda *args:seen.append(args))
        exec AVATAR in env
        a=Avatar()
        for channel,expected in [('offline_fleet_all','battle_common'),('offline_fleet_team','battle_team')]:
            a.onChatMessage(0,channel,'message',':Ally:')
            self.assertEqual(seen[-1],(0,':Ally:','message',expected,None))
        for sender,channel in [(0,'offline_newport'),(0,'offline_nanofactory'),(2,'offline_fleet_team')]:
            self.assertEqual(a.onChatMessage(sender,channel,'',''),'forwarded')
        self.assertEqual(len(seen),2)
