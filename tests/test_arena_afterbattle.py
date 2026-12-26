"""1219756 result stream checks. All ships and rewards live in memory."""
import copy
import math
import os
import pickle
import sys
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server'))
import arena_afterbattle as results
import arena_results
import native_bootstrap
import native_msgpack
import port_campaigns
from arena_air import AirWing
from arena_codec import ArenaCodec
from arena_duel import Duel
from arena_effects import BOT, MAIN, PLAYER, TORPEDO, BOMB
from port_arena import native_ship, opponent


class Battle(object):
    identifier = 1797086493421
    battle_started = 1797086493.5
    at = battle_started + 166

    def __init__(self, premium=0, sid=4277122768):
        self.state = s = native_bootstrap.starter(qa=True)
        self.premium_type = premium
        s['wallet'].update(premiumLeft=int(premium==1),wowsPremiumLeft=int(premium==2))
        self.crew_before = next((r for r in s['crews'][1] if s['crews'][2][0].get(r[0])==sid),None)
        self.ship, self.bot = native_ship(s,sid), opponent(sid)
        air = AirWing(sid,dict(s['ships'])[sid])
        self.duel = Duel(ArenaCodec(),self.ship,self.bot,air)

    def finish(self, outcome):
        d = self.duel
        report = dict(id=self.identifier, sid=self.ship['sid'], seconds=159, outcome=outcome,
                      damage=d.damage, kills=getattr(d,'kills',int(not d.enemy_hp)), **d.stats)
        self.campaign_before = copy.deepcopy(self.state.get('campaigns',{}))
        settled = arena_results.settle(self.state,report)
        self.campaign_after = self.state.get('campaigns',{})
        return settled


def unpack(name, values):
    return dict(zip(results.FIELDS[name],values))


class ExactLead(object):
    """Keep collision and credit fixtures independent of tactical aim error."""
    def uniform(self, low, high):
        return 1.


class PostBattleTests(unittest.TestCase):
    def test_bot_lead_error_is_stable_while_training_and_ends_on_launch(self):
        import random
        from arena_torpedoes import NpcTorpedoes
        d = Battle().duel
        rack = NpcTorpedoes(opponent(4269717488)['tubes'], random.Random(7))
        d.bot.position,d.bot.yaw = (0.,0.,0.),0.
        d.player.position,d.player.speed,d.player.yaw = (75.,0.,0.),20.,0.
        rack.aim(d,d.bot,d.player,.1)
        estimate = rack.lead[0]
        self.assertNotEqual(estimate[1],1.)
        self.assertTrue(.47 <= estimate[1] <= .90)
        rack.aim(d,d.bot,d.player,.1)
        self.assertEqual(estimate,rack.lead[0])
        d.clock = max(rack.ready)+1.
        count,_ = rack.aim(d,d.bot,d.player,100.)
        self.assertGreater(count,0)
        self.assertNotIn(0,rack.lead)

    def test_restored_map_keeps_its_advertised_identity_and_weather_in_the_result(self):
        from BattleDefinitions import RANDOM_MODES, map_catalog, random_map

        battle = Battle()
        key = '37_Ridge'
        battle.map_spec = map_catalog()[key]
        battle.map_setting = random_map(RANDOM_MODES['Standard'],key)
        common = unpack('common',results.build(battle,battle.finish('draw'))[3])
        self.assertGreater(common['map_type_id'],0)
        self.assertEqual(common['map_type_id'],battle.map_setting.mapId)
        self.assertEqual(common['weather_preset_id'],battle.map_spec['defaultWeatherId'])
        self.assertEqual((common['game_mode'],common['scenario_name']),(1,'Standard'))

    def test_duel_bot_torpedo_waits_for_the_launcher_and_hits_a_moving_ship(self):
        b = Battle()
        b.bot = opponent(4269717488)  # The tier IV opponent starts with torpedoes.
        b.duel = d = Duel(b.duel.w,b.ship,b.bot,b.duel.air)
        d.passive_target = False
        d._steer_bot = lambda: None
        d.next_bot = 10000.
        d.bot.position,d.bot.yaw = (0.,0.,0.),0.
        d.player.position,d.player.yaw = (0.,0.,75.),0.
        rack = d.bot_torpedoes
        rack.rng = ExactLead()
        launcher = rack.launchers[0]
        delay = launcher['delay']
        reload_message = d.w.method('Vehicle','startTorpedoTubeReload',[0])
        d.tick(delay)
        self.assertEqual(d.shots['receivedTorpedo'],0)  # Bow dead zone.
        d.player.position = (launcher['ammo']['range']+20.,0.,0.)
        d.tick(delay+.5)
        self.assertEqual(d.shots['receivedTorpedo'],0)
        d.player.position = (75.,0.,0.)
        d.player.speed = 20.
        d.player.throttle = d.player.speed/d.player.maximum
        self.assertNotIn(reload_message,d.tick(delay+1.))
        self.assertLess(rack.yaws[0],90.)
        for step in xrange(9,200):
            packets = d.tick(delay+step*.125)
            if reload_message in packets:
                break
        self.assertIn(reload_message,packets)
        self.assertGreater(rack.ready[0],d.clock)
        launched = [e for e in d.effects.pending if e['kind']==TORPEDO]
        self.assertEqual(len(launched),launcher['barrels'])
        self.assertTrue(all(e['owner']==BOT and e['item']==launcher['ammo']['id'] for e in launched))
        self.assertEqual(launched[0]['armed']-d.clock,launcher['ammo']['arming'])
        d.tick(d.clock+.5)
        self.assertEqual(d.hp,d.full)
        for step in xrange(180):
            d.tick(d.clock+.125)
            if d.hp<d.full:
                break
        self.assertLess(d.hp,d.full)
        self.assertEqual(d.stats['received'],d.full-d.hp)
        self.assertEqual(d.stats['torpedoHits'],0)
        players = results.build(b,b.finish(d.outcome or 'draw'))[5]
        own,bot = (unpack('player',players[key]) for key in (1,-2))
        self.assertEqual(own['received_damage_tpd'],d.full-d.hp)
        self.assertEqual(bot['damage_tpd'],own['received_damage_tpd'])
        self.assertEqual(bot['shots_tpd'],d.shots['receivedTorpedo'])
        self.assertEqual(own['shots_tpd'],0)

    def test_fleet_bot_torpedo_credits_its_own_shooter_and_actual_colliding_ally(self):
        from arena_fleet import FleetDuel
        b = Battle()
        b.bot = opponent(4269717488)
        extras = [dict(id=1002,avatar=4,account=-3,name=':Ally:',team=0,ship=b.bot,position=(75.,0.,0.),yaw=0.),
                  dict(id=2002,avatar=5,account=-4,name=':Attacker:',team=1,ship=b.bot,position=(0.,0.,0.),yaw=0.)]
        b.duel = d = FleetDuel(b.duel.w,b.ship,b.bot,b.duel.air,extras,armored=False)
        d.passive_target = False
        d.player.position,d.bot.position = (450.,0.,-450.),(-450.,0.,450.)
        near = d.fleet.ships[1002]
        # Start at cruising speed so the predicted intercept actually crosses
        # the fitted hull. Accelerating from rest cleared the stern by a gap.
        near.driver.speed = .35*near.driver.maximum
        near.driver.throttle = .35
        # Hold the crossing course instead of letting the victim evade.
        d._navigate = lambda state, target, known: None
        d.fleet.ships[2002].torpedoes.rng = ExactLead()
        for state in d.fleet.ships.values():
            state.next_shot = 10000.
        for identity in (BOT,1002):
            ready = d.fleet.ships[identity].torpedoes.ready
            ready[:] = [10000.]*len(ready)
        d.clock = max(d.fleet.ships[2002].torpedoes.ready)
        for step in xrange(200):
            d.tick(d.clock+.25)
            if d.fleet.damage.get((2002,1002),{}).get('ship'):
                break
        self.assertLess(near.hp,near.full)
        self.assertEqual(d.hp,d.full)
        players = results.build(b,b.finish(d.outcome or 'draw'))[5]
        own,ally,attacker = (unpack('player',players[key]) for key in (1,-3,-4))
        self.assertEqual(own['shots_tpd'],0)
        self.assertEqual(own['received_damage_tpd'],0)
        self.assertGreater(attacker['shots_tpd'],0)
        self.assertGreater(attacker['damage_tpd'],0)
        self.assertEqual(attacker['damage_tpd'],ally['received_damage_tpd'])

    def test_fleet_results_keep_per_target_damage_and_actual_killer(self):
        from test_arena_fleet import fleet_scene
        b=Battle()
        b.duel=d=fleet_scene(4277122768)
        b.ship,b.bot=d.fleet.ships[1001].ship,d.fleet.ships[2001].ship
        d.score(True,500,source='mainAP',target=2001)
        d.score(True,900,source='mainHE',target=2002)
        d.score(False,300,target=1001,owner=2002)
        d.score(False,700,target=2002,owner=1002)
        report=b.finish('draw')
        players=results.build(b,report)[5]
        self.assertEqual(set(players),(set((1,-2,-3,-4))))
        mine,ally,second=(unpack('player',players[k]) for k in (1,-3,-4))
        self.assertEqual((mine['damage_main_ap'],mine['damage_main_he']),(500,900))
        self.assertEqual(mine['received_damage_main_he'],300)
        self.assertEqual(ally['damage_main_he'],700)
        self.assertEqual(second['received_damage_main_he'],1600)
        interaction=unpack('interaction',mine['interactions'][-4])
        self.assertEqual(interaction['damage_main_he'],900)
        self.assertEqual(interaction['damage_main_ap'],0)

    def test_fleet_allied_kill_is_not_player_frag(self):
        from test_arena_fleet import fleet_scene
        b=Battle()
        b.duel=d=fleet_scene(4277122768)
        b.ship,b.bot=d.fleet.ships[1001].ship,d.fleet.ships[2001].ship
        d.score(True,d.enemy_full,target=2001)
        d.score(False,d.fleet.ships[2002].full,target=2002,owner=1002)
        self.assertEqual(d.outcome,'win')
        report=b.finish('win')
        players=results.build(b,report)[5]
        mine,ally,second=(unpack('player',players[k]) for k in (1,-3,-4))
        self.assertEqual((mine['ships_killed'],ally['ships_killed']),(1,1))
        self.assertEqual(second['killer_db_id'],-3)
        self.assertEqual(report['kills'],1)

    def test_armor_blocked_hits_do_not_become_penetration_ribbons_in_results(self):
        battle = Battle(sid=4293834736)
        d = battle.duel
        d.effects.armored = True
        d.effects.armor_contacts = [dict(owner=1001,kind=k,damage=0,source='mainAP')
                                   for k in ('shatter','ricochet')]
        d.armor_feedback()
        report = battle.finish('draw')
        mine = unpack('player',results.build(battle,report)[5][1])
        self.assertEqual(mine['hits_main_ap'],2)
        self.assertEqual(mine['RIBBON_MAIN_CALIBER_NO_PENETRATION'],1)
        self.assertEqual(mine['RIBBON_MAIN_CALIBER_RICOCHET'],1)
        self.assertEqual(mine['RIBBON_MAIN_CALIBER_PENETRATION'],0)
        self.assertEqual(mine['pierced_hits_main'],0)

    def test_main_citadel_and_penetration_match_live_and_results(self):
        battle = Battle(sid=4293834736)
        d = battle.duel
        d.effects.armored = True
        hit = dict(owner=PLAYER,target=BOT,weapon=MAIN,source='mainAP')
        d.effects.armor_contacts = [dict(hit,kind='citadel',damage=1200),
                                    dict(hit,kind='penetration',damage=400)]
        d.shots['mainAP'] = 2
        packets = d.armor_feedback() + d.score(True,1600,MAIN,count=2,source='mainAP')
        ribbons = [d.w.method('Avatar','onRibbon',[i]) for i in (8,15)]
        self.assertEqual([p for p in packets if p['id']==ribbons[0]['id']],ribbons)
        mine = unpack('player',results.build(battle,battle.finish('draw'))[5][1])
        self.assertEqual((mine['RIBBON_CITADEL'],mine['RIBBON_MAIN_CALIBER_PENETRATION']),(1,1))
        self.assertEqual((mine['hits_main_ap'],mine['pierced_hits_main'],mine['damage_main_ap']),(2,2,1600))

    def test_outgoing_secondary_and_incoming_ap_citadel_in_detailed_results(self):
        from arena_effects import SECONDARY
        battle = Battle(sid=4293834736)
        d = battle.duel
        d.effects.armor_contacts = [
            dict(owner=PLAYER,target=BOT,weapon=SECONDARY,kind='citadel',damage=400,source='secondaryHE'),
            dict(owner=BOT,target=PLAYER,weapon=MAIN,kind='citadel',damage=300,source='mainAP'),
            dict(owner=BOT,target=PLAYER,weapon=MAIN,kind='shatter',damage=0,source='mainAP')]
        d.shots.update(secondaryHE=1,receivedAP=2)
        # Local damage popups can accompany the ribbons for these contacts.
        ribbons = [d.w.method('Avatar','onRibbon',[i]) for i in (13,8)]
        self.assertEqual([msg for msg in d.armor_feedback() if msg['id']==ribbons[0]['id']],ribbons)
        d.score(True,400,SECONDARY,source='secondaryHE')
        d.score(False,300,MAIN,source='mainAP')
        players = results.build(battle,battle.finish('draw'))[5]
        mine,bot = (unpack('player',players[key]) for key in (1,-2))
        self.assertEqual((mine['hits_atba_he'],mine['RIBBON_CITADEL'],mine['pierced_hits_main']),(1,1,0))
        self.assertEqual((bot['shots_main_ap'],bot['hits_main_ap'],bot['damage_main_ap']),(2,2,300))
        self.assertEqual((mine['received_damage_main_ap'],mine['received_damage_main_he']),(300,0))
        self.assertEqual((bot['RIBBON_CITADEL'],bot['RIBBON_MAIN_CALIBER_NO_PENETRATION']),(1,1))
        self.assertEqual(unpack('interaction',mine['interactions'][-2])['citadels'],1)
        self.assertEqual(unpack('interaction',bot['interactions'][1])['citadels'],1)

    def test_surface_scout_loss_and_fighter_interception_use_separate_columns(self):
        battle = Battle()
        d = battle.duel
        d.air.patrol_spec = {'plane':4269637616}
        d.air.losses.update({('Scout','float'):1,('FloatFighter','float'):1})
        d.hit_counts.update(planesDownByShip=1,planesDownByFighter=1)
        d.stats.update(planesDown=2,planesLost=2)
        report = battle.finish('draw')
        players = results.build(battle,report)[5]
        mine,bot = (unpack('player',players[key]) for key in (1,-2))
        self.assertEqual((mine['planes_lost_scouts'],mine['planes_lost_sfighters']),(1,1))
        self.assertEqual((bot['planes_lost_sfighters'],bot['planes_lost_fighters']),(2,0))
        self.assertEqual((mine['sfighters_killed_by_ship'],mine['sfighters_killed_by_sfighters']),(1,1))
        self.assertEqual(bot['scouts_killed_by_sfighters'],1)
        self.assertEqual(bot['sfighters_killed_by_sfighters'],1)
        self.assertEqual((bot['planes_killed_by_plane'],mine['planes_killed_by_plane']),(2,1))
        self.assertEqual(mine['RIBBON_PLANE'],2)
        self.assertEqual(bot['RIBBON_PLANE'],2)

    def test_1219756_stream_and_carrier_details(self):
        battle = Battle()
        d = battle.duel
        d.score(False,850,MAIN,3,'main')
        d.score(False,150,MAIN,1,'fire')
        d.score(True,10000,TORPEDO,2,'air')
        d.score(True,d.enemy_full,BOMB,1,'air')
        d.player.travelled = 3.45
        d.shots.update(airTorpedo=6,bomb=4,receivedHE=12)
        d.hit_counts.update(planesDownByShip=2,planesDownByFighter=1)
        d.air.losses.update({('Fighter','ship'):1,('Bomber','fighter'):2,('Dive','ship'):1})
        d.stats.update(planesDown=3,planesLost=4)
        r = battle.finish('win')
        before = copy.deepcopy((battle.state,r))
        packet = native_bootstrap.stream('receiveBattleResults',results.build(battle,r))
        self.assertEqual(before,(battle.state,r))
        self.assertEqual(packet['resourceId'],0x0102)
        compressed = packet['data'].decode('hex')
        size, crc = pickle.loads(packet['description'].decode('hex'))
        self.assertEqual(size,len(compressed))
        self.assertEqual(crc & 0xffffffff,zlib.crc32(compressed) & 0xffffffff)
        owner, uid, end, common, private, players, buildings = native_msgpack.loads(zlib.decompress(compressed))
        self.assertEqual((owner,uid,end,buildings),(1,r['id'],int(battle.battle_started)+159,{}))
        self.assertEqual((len(common),len(private),len(players[1]),len(players[-2])),(16,31,199,199))
        self.assertEqual(common[:10],[uid,0,0,int(battle.battle_started),0,0,0,159,0,'Standard'])
        self.assertEqual([len(row) for row in private[7:10]],[5,32,6])
        self.assertEqual(private[27][0],battle.crew_before[0])
        self.assertEqual(players[1][:2],[1,'OfflinePlayer'])
        self.assertEqual(players[1][6:8],[0,r['sid']])
        self.assertEqual(players[-2][:2],[-2,':Compass:'])
        self.assertEqual(players[1][22],3.45)
        self.assertEqual(players[1][37:39],[4,6])
        self.assertEqual(players[1][44:46],[1,2])
        self.assertEqual(players[1][67:69],[r['damage']-10000,10000])
        self.assertEqual(players[1][175:181],[0,2,0,3,0,1])
        self.assertEqual(players[1][175+21],1)
        own, bot = (unpack('player',players[k]) for k in (1,-2))
        self.assertEqual(own['received_damage_main_he']+own['received_damage_fire'],r['received'])
        self.assertEqual(bot['received_damage_bomb']+bot['received_damage_tbomb'],r['airDamage'])
        self.assertEqual(bot['shots_main_he'],12)
        self.assertEqual((bot['is_alive'],bot['killer_db_id']),(False,1))
        self.assertEqual((own['planes_lost'],bot['planes_lost']),(4,3))
        self.assertEqual(len(own['interactions'][-2]),88)
        attack = unpack('interaction',own['interactions'][-2])
        self.assertEqual((attack['is_killed'],attack['planes_killed']),(True,3))
        self.assertEqual((attack['fighters_killed_by_ship'],attack['fighters_killed_by_fighters']),(2,1))
        reverse = unpack('interaction',bot['interactions'][1])
        self.assertEqual((reverse['fighters_killed_by_ship'],reverse['bombers_killed_by_ship'],
                          reverse['tbombers_killed_by_fighters']),(1,1,2))

    def test_surface_damage_and_bound_subribbon(self):
        battle = Battle(sid=4293834736)
        d = battle.duel
        d.shots.update(mainHE=7,mainAP=8,ship=3)
        d.score(True,500,MAIN,2,'mainHE')
        d.score(True,1200,MAIN,3,'mainAP')
        d.score(True,2500,TORPEDO,1,'ship')
        d.score(False,d.full,MAIN,1,'main')
        r = battle.finish('loss')
        value = results.build(battle,r)
        self.assertEqual((value[3][4],value[4][1]),(1,-2))
        own = unpack('player',value[5][1])
        self.assertEqual((own['shots_main_he'],own['shots_main_ap'],own['shots_tpd']),(7,8,3))
        self.assertEqual((own['damage_main_he'],own['damage_main_ap'],own['damage_tpd']),(500,1200,2500))
        self.assertEqual((own['RIBBON_MAIN_CALIBER'],own['RIBBON_MAIN_CALIBER_PENETRATION']),(0,5))
        self.assertEqual((own['RIBBON_TORPEDO'],own['RIBBON_FRAG']),(1,0))

    def test_active_account_rewards_use_actual_grants(self):
        for premium in (0,1,2):
            for outcome, winner in (('win',0),('loss',1),('draw',-1)):
                battle = Battle(premium)
                r = battle.finish(outcome)
                for report in (r,dict(r,xp=0,credits=0,freeXP=200),dict(r,crewXP=r['xp']-13)):
                    value = results.build(battle,report)
                    self.assertEqual(value[3][4],winner)
                    self.assertEqual(value[4][4],premium)
                    initial, costs, subtotal = value[4][7:10]
                    credits, xp = initial[0], initial[3]
                    if premium:
                        credits = int(math.ceil(credits*costs[11+premium*2]))
                        xp = int(math.ceil(xp*costs[12+premium*2]))
                    free = int(math.ceil(xp*costs[10]))+sum(b[3] for b in subtotal[1]['base'])
                    crew = xp+sum(b[3] for b in subtotal[4]['base']) if costs[25] else 0
                    self.assertEqual((credits,xp,free,crew),tuple(report[k] for k in ('credits','xp','freeXP','crewXP')))

    def test_no_data_or_duplicate_grant(self):
        battle = Battle()
        self.assertIsNone(results.build(battle,None))
        self.assertIsNone(results.build(battle,battle.finish('left')))
        self.assertIsNone(results.build(battle,battle.finish('win')))
        battle = Battle()
        r = battle.finish('draw')
        value = results.build(battle,r)
        self.assertEqual(value[5][1][152],{})
        self.assertEqual(value[5][-2][152],{})
        self.assertRaises(ValueError,results.build,battle,dict(r,id=r['id']+1))
        self.assertRaises(ValueError,results.build,battle,dict(r,sid=0))

    def test_campaign_shows_progress_and_no_pending_claim_for_auto_loot(self):
        kills, xp = 4286988208, 4285939632
        for previous in (2,4):
            battle = Battle()
            for tid in (kills,xp):
                port_campaigns.handle(battle.state,18,2,[tid])
            battle.state['campaigns']['taskProgress'] = {kills:previous,xp:1900}
            d = battle.duel
            d.score(True,d.enemy_full,BOMB,1,'air')
            report = battle.finish('win')
            snapshot = copy.deepcopy(battle.state)
            packet = native_bootstrap.stream('receiveBattleResults',results.build(battle,report))
            private = native_msgpack.loads(zlib.decompress(packet['data'].decode('hex')))[4]
            self.assertEqual(private[10],{})
            self.assertEqual(private[11][xp],[False,2000,report['xp']])
            if previous==2:
                self.assertEqual(private[11][kills],[False,5,3])
                self.assertEqual(report['completed'],[])
            else:
                self.assertEqual(report['completed'],[kills])
                self.assertIn(kills,battle.state['campaigns']['lootedTasks'])
                self.assertNotIn(kills,private[11])
                self.assertEqual(report['freeXP'],report['xp']//20+200)
            self.assertEqual(battle.state,snapshot)

    def test_unchanged_or_ineligible_campaign_task_is_not_shown(self):
        battle = Battle(sid=4293834736)
        port_campaigns.handle(battle.state,18,2,[4286988208])
        battle.state['campaigns']['taskProgress'] = {4286988208:2}
        report = battle.finish('draw')
        self.assertEqual(results.build(battle,report)[4][11],{})


if __name__ == '__main__':
    unittest.main()
