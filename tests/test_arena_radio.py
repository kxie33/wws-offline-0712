# coding: utf-8
"""Exercise the offline fleet chat and its native delivery hook without a save."""
import os
import random
import struct
import sys
import unittest
from test_arena_fleet import fleet_scene, raw, PLAYER, BOT
from arena_radio import FleetChat, recollection
from arena_codec import packed_length
import arena_commands as commands
import arena_dialogue as dialogue
import port_arena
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
        self.duel.clock=now
        return self.chat.tick(now,self.fleet,self.duel.w,self.duel)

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

    def test_topics_change_with_seed_and_use_matching_replies(self):
        limits,openers=set(),set()
        for seed in range(150):
            chat=FleetChat(None,seed)
            limits.add(chat.limit)
            kind,line=chat.opening(self.fleet.ships[BOT],'ship')
            self.assertIn(kind,dialogue.GENERAL+('torpedo',))
            self.assertIn(line,dialogue.TOPICS[kind][0])
            self.assertIn(chat.reply(self.fleet.ships[2002],kind),dialogue.TOPICS[kind][1])
            openers.add(line)
        self.assertEqual(limits,set(range(4,10)))
        self.assertGreater(len(openers),15)

    def test_spontaneous_limit_does_not_mute_the_player(self):
        self.chat.limit=1
        self.sink(BOT)
        self.tick(0)
        self.assertTrue(self.tick(8))
        self.assertFalse(self.chat.pending)
        self.sink(1002)
        self.assertFalse(self.tick(200))
        self.fleet.ships[1002].hp=200
        self.chat.chat(201,u'谢谢你！')
        self.assertTrue(self.tick(204))
        self.assertEqual(self.chat.spoken,1)

    def arena(self):
        a=port_arena.Arena(None)
        a.duel=self.duel
        a.phase='running'
        a.fleet_chat=self.chat
        a.session=1
        return a

    def send(self,method,data):
        return self.arena().handle(dict(loginNumber=1,entityType=1,methodId=method,
                                        payload=data.encode('hex')))

    def say(self,text,channel='battle_team'):
        msg=text.encode('utf-8')
        out=self.send(162,packed_length(len(channel))+channel+packed_length(len(msg))+msg)
        self.assertIn(msg.strip(),raw(out['wireMessages'][-1]))

    def contacts(self):
        self.duel.sight.is_spotted=lambda team,s: True
        ally,near,far=[self.fleet.ships[k] for k in (1002,BOT,2002)]
        x,y,z=self.duel.player.position
        for s,offset in [(ally,-10.),(near,100.),(far,200.)]:
            s.driver.position=(x+offset,y,z)
        near.ship=dict(near.ship,species='Cruiser')
        far.ship=dict(far.ship,species='Destroyer')
        return ally,near,far

    def test_only_explicit_team_orders_control_guns(self):
        ally,near,far=self.contacts()
        for channel in ('battle_common','battle_prebattle'):
            self.say(u'集火驱逐',channel)
            self.assertIsNone(self.chat.request)
        for text in (u'别集火驱逐',u'集火驱逐吗',u'给我拉烟？',u'/掩护我',u'他说集火最近'):
            self.say(text)
            self.assertIsNone(self.chat.request)
        self.say(u' 集火 驱逐舰！')
        self.assertIsNone(ally.radio_focus)
        self.assertFalse(self.tick(.4))
        packets=self.tick(2)
        self.assertEqual(len(packets),2)
        self.assertIn('offline_fleet_team',raw(packets[-1]))
        self.assertIn(u'6.0 公里那艘驱逐舰'.encode('utf-8'),raw(packets[-1]))
        self.assertEqual(ally.radio_focus,(far.identity,20.))
        self.assertIs(self.duel._gun_target(ally,near,[near,far]),far)
        self.assertIsNone(ally.route_goal)
        self.chat.command(self.duel,2,0,near.avatar)
        self.assertIsNone(self.chat.request)
        self.say(u'集火谁？')
        self.assertIn(u'在打那艘驱逐舰'.encode('utf-8'),raw(self.tick(4)[-1]))
        self.assertEqual(ally.radio_focus,(far.identity,20.))

    def test_focus_priority_health_fraction_and_reachable_fallback(self):
        ally,near,far=self.contacts()
        near.hp,near.full=1000,2000
        far.hp,far.full=2000,10000
        self.say(u'集火最近')
        self.tick(2)
        self.assertEqual(ally.radio_focus[0],near.identity)
        self.tick(5)
        self.say(u'集火残血')
        self.tick(7)
        self.assertEqual(ally.radio_focus[0],far.identity)
        ally.blocked_until[far.identity]=20.
        self.tick(10)
        self.say(u'集火残血')
        self.tick(12)
        self.assertEqual(ally.radio_focus[0],near.identity)
        self.tick(15)
        self.say(u'集火驱逐')
        self.assertIn(u'暂时都打不到'.encode('utf-8'),raw(self.tick(17)[-1]))
        self.assertEqual(ally.radio_focus,(near.identity,30.))

    def test_status_rechecks_native_lock_and_does_not_reveal_unspotted_ships(self):
        ally,near,far=self.contacts()
        self.chat.command(self.duel,2,0,far.avatar)
        self.tick(2)
        self.say(u'集火谁')
        self.duel.sight.is_spotted=lambda team,s: s is near
        self.assertIn(dialogue.REPORTS['idle'].encode('utf-8'),raw(self.tick(4)[-1]))
        self.say(u'集火驱逐')
        self.assertIn(dialogue.REPORTS['no_contact'].encode('utf-8'),raw(self.tick(6)[-1]))
        self.duel.sight.is_spotted=lambda team,s: True
        self.tick(21)
        self.say(u'集火目标')
        self.assertIn(dialogue.REPORTS['idle'].encode('utf-8'),raw(self.tick(23)[-1]))

    def test_cancel_queued_and_active_orders_even_during_cooldown(self):
        ally,near,far=self.contacts()
        self.say(u'集火最近')
        self.say(u'取消集火')
        self.assertIn(dialogue.REPORTS['cancel'].encode('utf-8'),raw(self.tick(2)[-1]))
        self.assertIsNone(ally.radio_focus)
        self.tick(5)
        self.chat.command(self.duel,2,0,far.avatar)
        self.tick(7)
        self.assertEqual(ally.radio_focus[0],far.identity)
        self.say(u'自由开火')
        self.tick(9)
        self.assertIsNone(ally.radio_focus)
        self.assertIs(self.duel._gun_target(ally,near,[near,far]),near)

    def test_team_smoke_uses_real_consumable_and_respects_mission(self):
        from arena_consumables import NpcSmoke
        from test_arena_smoke import SPEC
        ally,near,far=self.contacts()
        ally.driver.position=self.duel.player.position
        ally.smoke_ai=NpcSmoke(dict(SPEC,numConsumables=2,reloadTime=30.))
        class Mission(object):
            scripted=True
            def stopped(self,s):
                return True
        self.duel.objectives=Mission()
        self.say(u'给我拉烟')
        self.assertIn(dialogue.REPORTS['no_smoke'].encode('utf-8'),raw(self.tick(2)[-1]))
        self.assertEqual(ally.smoke_ai.charges,2)
        self.duel.objectives=None
        self.tick(5)
        self.say(u'请求烟幕')
        packets=self.tick(7)
        self.assertIn(dialogue.REPORTS['smoke'].encode('utf-8'),raw(packets[-1]))
        self.assertIn(ally.identity,self.duel.smoke.generators)
        self.assertEqual(ally.smoke_ai.charges,1)
        self.tick(10)
        self.say(u'给我封烟')
        self.tick(12)
        self.assertEqual(ally.smoke_ai.charges,1)

    def test_team_cover_rechecks_threat_and_player_before_reply(self):
        ally,near,far=self.contacts()
        self.say(u'指令帮助')
        self.assertIn(u'给我拉烟'.encode('utf-8'),raw(self.tick(2)[-1]))
        self.say(u'掩护我')
        near.driver.position=far.driver.position=(10000.,0.,0.)
        self.assertIn(dialogue.REPORTS['no_threat'].encode('utf-8'),raw(self.tick(4)[-1]))
        self.tick(7)
        self.contacts()
        self.say(u'支援我')
        self.tick(9)
        self.assertEqual(ally.radio_focus[0],near.identity)
        self.tick(12)
        self.say(u'集火驱逐')
        self.sink(PLAYER)
        self.assertFalse(self.tick(14))
        self.assertEqual(ally.radio_focus[0],near.identity)

    def test_team_report_uses_current_battle_not_previous_sortie(self):
        ally,near,far=self.contacts()
        self.chat.members={ally.identity:dict(lastSortie=dict(kills=7))}
        self.say(u'这局战绩怎么样？','battle_common')
        self.assertIsNone(self.chat.request)
        self.say(u'这局战绩怎么样？')
        self.fleet.apply(ally.identity,near.identity,near.hp,'main','mainHE')
        self.fleet.apply(ally.identity,far.identity,53,'main','mainHE')
        ally.hp=ally.full//2
        line=raw(self.tick(2)[-1])
        self.assertIn(':Ally:',line)
        self.assertIn((u'打了 %d 伤害，收了 1 个'%(near.full+53)).encode('utf-8'),line)
        self.assertIn((u'还剩 %d/%d 血'%(ally.hp,ally.full)).encode('utf-8'),line)

    def test_native_chat_parsing_echo_and_keyword_cooldown(self):
        def pack(s):
            return packed_length(len(s))+s
        msg=(u'大家好！'+u'哈'*90).encode('utf-8')
        team=pack('battle_team')
        self.assertEqual(commands.decode_chat(team+pack(msg)),('battle_team',msg.decode('utf-8')))
        for invalid in ('',team,team+pack(msg)[:-1],team+'\xff',team+pack('\xff'),
                        team+pack(msg)+'x',pack('port')+pack(msg)):
            self.assertIsNone(commands.decode_chat(invalid))
        out=self.send(162,pack(msg)+team)
        self.assertIn(msg,raw(out['wireMessages'][-1]))
        self.assertEqual(self.chat.request[1],'hello')
        self.assertFalse(self.tick(.5))
        self.assertIn('offline_fleet_team',raw(self.tick(2.)[-1]))
        self.send(162,team+pack('gg'))
        self.assertFalse(self.chat.request)
        self.tick(30)
        self.send(162,pack('battle_prebattle')+pack('hello'))
        self.assertFalse(self.chat.request)
        self.send(162,team+pack('GGWP!'))
        self.assertEqual(self.chat.request[1],'gg')

    def test_chat_memory_only_uses_deployed_veterans(self):
        for text in (u'/hello',u'cheat_help',u'this',u'不要冲',u''):
            self.assertIsNone(dialogue.topic(text))
        self.chat.chat(1,u'还记得上把吗？')
        self.assertFalse(self.tick(4))
        self.chat.members={1002:dict(lastSortie=dict(kills=3))}
        self.chat.chat(15,u'上次战绩怎么样？')
        self.assertIn(u'收了3个'.encode('utf-8'),raw(self.tick(18)[1]))

    def test_focus_uses_avatar_and_expires_without_changing_routes(self):
        d=self.duel
        ally,enemy,default=[self.fleet.ships[k] for k in (1002,2002,BOT)]
        d.sight.is_spotted=lambda team,s: True
        signal=struct.pack('<BBIQ',1,2,0,enemy.avatar)
        out=self.send(159,signal)
        self.assertEqual(raw(out['wireMessages'][1]),struct.pack('<BiBIQ',1,2,2,0,enemy.avatar))
        self.assertEqual(self.chat.request[1:],('focus',enemy.identity))
        self.chat.command(d,3,100,0)
        self.assertEqual(self.chat.request[1:],('focus',enemy.identity))
        reply=self.tick(2)
        self.assertEqual(raw(reply[1]),struct.pack('<BiBIQ',0,ally.avatar,5,100,0))
        self.assertIs(d._gun_target(ally,default,[default,enemy]),enemy)
        self.assertIsNone(ally.route_goal)
        self.assertIsNone(default.radio_focus)
        d.clock=20.
        self.assertIs(d._gun_target(ally,default,[default,enemy]),default)
        self.assertIsNone(ally.radio_focus)

    def test_gun_focus_needs_visible_reachable_contact(self):
        d=self.duel
        ally,enemy,default=[self.fleet.ships[k] for k in (1002,2002,BOT)]
        self.assertIsNone(commands.intent(2,11,enemy.avatar,self.fleet))
        self.assertIsNone(commands.intent(2,0,enemy.identity,self.fleet))
        self.assertIsNone(commands.intent(255,0,enemy.avatar,self.fleet))
        d.sight.is_spotted=lambda team,s: False
        self.assertFalse(commands.respond(d,'focus',2002,{}))
        d.sight.is_spotted=lambda team,s: True
        ally.blocked_until[2002]=5.
        blocked=commands.respond(d,'focus',2002,{})
        self.assertEqual(raw(blocked[-1]),struct.pack('<BiBIQ',0,ally.avatar,6,100,0))
        self.assertIsNone(ally.radio_focus)
        ally.blocked_until.clear()
        commands.respond(d,'focus',2002,{})
        self.assertIs(d._gun_target(ally,default,[default]),default)
        self.assertIsNone(ally.radio_focus)
        self.chat.command(d,2,0,enemy.avatar)
        self.sink(2002)
        self.assertFalse(self.tick(2))

    def test_smoke_request_checks_position_and_real_charges(self):
        from arena_consumables import NpcSmoke
        from test_arena_smoke import SPEC
        d=self.duel
        ally=self.fleet.ships[1002]
        ally.smoke_ai=NpcSmoke(dict(SPEC,numConsumables=2,reloadTime=30.))
        commands.respond(d,'smoke',PLAYER,{})
        self.assertEqual(ally.smoke_ai.charges,2)
        ally.driver.position=d.player.position
        self.chat.command(d,14,100,0)
        self.assertTrue(self.tick(3))
        self.assertEqual(ally.smoke_ai.charges,1)
        self.assertIn(1002,d.smoke.generators)
        commands.respond(d,'smoke',PLAYER,{})
        self.assertEqual(ally.smoke_ai.charges,1)

    def test_cover_order_limits_responders_and_leaves_mission_ships_alone(self):
        from copy import copy
        d=self.duel
        d.sight.is_spotted=lambda team,s: True
        d.sight.in_view=lambda s,e: True
        for i in (1003,1004,1005):
            state=copy(self.fleet.ships[1002])
            state.driver=copy(state.driver)
            state.driver.identity=i
            state.avatar=i-997
            self.fleet.ships[i]=state
        class Mission(object):
            scripted=True
            def stopped(self,s):
                return False
            def priority(self,s,known):
                return known[0] if s.identity==1002 else None
        d.objectives=Mission()
        caster=self.fleet.ships[PLAYER]
        x,y,z=caster.position
        self.fleet.ships[BOT].driver.position=(x+60.,y,z)
        self.fleet.ships[2002].driver.position=(x+90.,y,z)
        for s in self.fleet.living(0):
            if s is not caster:
                s.driver.position=(x-10.,y,z)
        self.assertEqual(commands.intent(2,0,4,self.fleet),('cover',1002))
        self.assertEqual(commands.intent(3,100,0,self.fleet),('cover',PLAYER))
        response=commands.respond(d,'cover',PLAYER,{1005:{}})
        selected=[s.identity for s in self.fleet.living(0) if s.radio_focus]
        self.assertEqual(len(selected),2)
        self.assertIn(1005,selected)
        self.assertNotIn(1002,selected)
        self.assertEqual(raw(response[-1]),struct.pack('<BiBIQ',0,8,5,100,0))
        self.assertTrue(all(self.fleet.ships[k].radio_focus[0]==BOT for k in selected))
        commands.respond(d,'focus',2002,{1004:{}})
        self.assertEqual([s.radio_focus[0] for s in self.fleet.living(0) if s.radio_focus],[2002,2002])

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
