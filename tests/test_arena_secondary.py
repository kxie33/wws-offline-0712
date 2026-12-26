"""Real fitted secondary batteries, P toggle and complete result accounting."""
import cStringIO
import json
import math
import os
import struct
import sys
import unittest

from test_arena_duel import ArenaCodec, Duel, MUSASHI, HAKURYU, scene, cell, raw
from test_arena_afterbattle import Battle, unpack
from arena_effects import CATALOG, PLAYER, BOT
from arena_secondary import SecondaryBatteries,slot_visible,secondary_targets,secondary_animation
from arena_fleet import FleetDuel
from port_ships import _unfitted
from port_arena import native_ship, opponent
import arena_afterbattle


class SecondaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = ArenaCodec()

    def setUp(self):
        self.addCleanup(setattr,sys,'stdout',sys.stdout)
        sys.stdout = cStringIO.StringIO()

    def battle(self):
        ship,bot,air = scene(MUSASHI)
        ship['secondaries'] = CATALOG['secondaries'][str(MUSASHI)][
            next(iter(CATALOG['secondaries'][str(MUSASHI)]))]
        d = Duel(self.w,ship,bot,air)
        d.next_bot = 10000.
        d._steer_bot = lambda:None
        return d

    def actual_animations(self,packets):
        method=self.w.method('Vehicle','shootATBAGuns',[0])['id']
        masks=[struct.unpack('<I',raw(p))[0] for p in packets if p['id']==method]
        return [[i for i in xrange(32) if mask & (1<<i)] for mask in masks]

    def test_animation_mask_is_not_an_ordinal_and_preserves_high_bits(self):
        for slots in ([],[0],[3],[1,3,5,7,8,10,12,14],[0,15,31]):
            packets=secondary_animation(self.w,PLAYER,sum(1<<i for i in slots))
            self.assertEqual(self.actual_animations(packets),[slots] if slots else [])

    def test_native_tracers_use_secondary_mount_bit_and_individual_reload(self):
        d = self.battle()
        d.player.yaw=math.pi/2
        packets = d.tick(.125)
        guns = d.secondaries.guns[PLAYER]
        # The two centerline models and the four right-side models are visible.
        active=[0,1,3,5,7,9]
        self.assertEqual(d.secondaries.targets[PLAYER],[BOT if i in active else 0 for i in range(len(guns))])
        self.assertEqual(self.actual_animations(packets),[active])
        self.assertEqual(len(d.effects.pending),sum(guns[i]['barrels'] for i in active))
        self.assertTrue(all(e['origin'][2]<=d.player.position[2]+1.e-6 for e in d.effects.pending))
        for p in packets:
            if p.get('lengthBytes')==1:
                self.assertLess(len(raw(p)),255)
        self.assertTrue(all(e['source']=='secondaryHE' for e in d.effects.pending))
        self.assertEqual([i for i,t in enumerate(d.secondaries.ready[PLAYER]) if t>.125],active)
        self.assertEqual(self.actual_animations(d.tick(.25)),[])
        self.assertEqual(d.shots['secondaryHE'],sum(guns[i]['barrels'] for i in active))
        shot = self.w.aliases['SHOT']
        fields = shot['fields']
        offset = sum(self.w.fixed_size(f['type']) for f in fields[:7])
        self.assertEqual([f['name'] for f in fields[5:8]],['salvoID','shotID','gunBarrelID'])
        salvo = sum(self.w.fixed_size(f['type']) for f in fields[:5])
        size = self.w.fixed_size(dict(kind='SHOT'))
        barrels = []
        ids = []
        for packet in packets:
            if packet['id']==141:
                buf = raw(packet)
                for i in range(ord(buf[0])):
                    volley,shot_id = struct.unpack_from('<iH',buf,1+i*size+salvo)
                    self.assertLess(volley,0)
                    ids.append(shot_id)
                    barrels.append(ord(buf[1+i*size+offset]))
        self.assertEqual(len(set(ids)),len(barrels))
        main = d.effects.shells(d.clock,d.player,d.bot.position,d.guns,0,[0],1)
        main_ids = [struct.unpack_from('<iH',raw(p),1+i*size+salvo)
                    for p in main if p['id']==141 for i in range(ord(raw(p)[0]))]
        self.assertEqual(len(main_ids),3)
        self.assertTrue(all(v>=0 and k not in ids for v,k in main_ids))
        self.assertEqual(barrels,[i|128|(b<<5) for i in active for b in range(guns[i]['barrels'])])

    def test_opposite_side_and_centerline_slots_do_not_share_reload(self):
        d=self.battle()
        d.player.yaw=math.pi/2
        d.tick(.125)
        previous=list(d.secondaries.ready[PLAYER])
        d.player.yaw=-math.pi/2
        self.assertEqual(self.actual_animations(d.tick(.25)),[[2,4,6,8]])
        self.assertEqual([i for i,k in enumerate(d.secondaries.targets[PLAYER]) if k],[0,1,2,4,6,8])
        self.assertEqual([i for i,t in enumerate(d.secondaries.ready[PLAYER]) if t!=previous[i]],[2,4,6,8])

    def test_manual_priority_selects_visible_enemy_without_changing_primary(self):
        ship,bot,air=scene(MUSASHI)
        ship['secondaries']=self.battle().secondaries.guns[PLAYER]
        extra=dict(id=2002,avatar=4,account=-3,name=':Other:',team=1,ship=bot,
                   position=(-80.,0.,0.),yaw=0.)
        d=FleetDuel(self.w,ship,bot,air,[extra],armored=False,
                    spawns=((0.,0.,0.),(50.,0.,0.)),spawn_headings=(0.,0.))
        d.sight.is_spotted=lambda team,s:s.visible
        own=d.fleet.ships[PLAYER]
        for s in d.fleet.living():s.visible=True
        d.passive_target=True
        d.goal=BOT
        def lock(kind,ident):
            d.handle(44,cell()+struct.pack('<BBq3f',1,kind,ident,0.,0.,0.))
        def active(expected):
            self.assertEqual(self.actual_animations(d._secondaries()),expected)
            return [(i,k) for i,k in enumerate(own.secondary_targets) if k]
        lock(3,2002)
        self.assertEqual(d.secondary_goal,2002)
        self.assertEqual(active([[0,1,2,4,6,8]]),[(i,2002) for i in (0,1,2,4,6,8)])
        self.assertEqual(d.goal,BOT)
        self.assertEqual(d.shots_by_owner[PLAYER]['secondaryHE'],15)
        self.assertTrue(all(e['origin'][0]<=0. for e in d.effects.pending))
        lock(0,0)
        self.assertEqual(d.secondary_goal,0)
        self.assertEqual(active([[3,5,7,9]]),[(i,BOT) for i in (0,1,3,5,7,9)])
        self.assertEqual(d.shots_by_owner[PLAYER]['secondaryHE'],24)
        d.fleet.ships[2002].visible=False
        lock(3,2002)
        self.assertEqual(d.secondary_goal,0)
        lock(3,PLAYER)
        self.assertEqual(d.secondary_goal,0)
        d.aa=False
        self.assertEqual(active([]),[])

    def test_two_brothers_shared_contact_blocked_then_clear(self):
        from arena_terrain import for_map
        from arena_effects import shift,distance
        from BattleDefinitions import map_catalog
        from port_ships import SHIPS
        if 4178491216 not in SHIPS:
            self.skipTest('XI ships are supplied with the installed expansion')
        terrain = for_map(map_catalog()['20_NE_two_brothers']['resource'])
        ship,unused,air = scene(4178491216)
        row = _unfitted(True)
        conde = native_ship(dict(ships=[(4178491216,row)],crews=(0,[],({},))),4178491216)
        satsuma = native_ship(dict(ships=[(4178523856,row)],crews=(0,[],({},))),4178523856)
        a = (50.,0.,170.)
        hidden = shift(a,math.radians(258.),7.9/.03)
        clear = shift(a,math.radians(274.),7.9/.03)
        ally = dict(id=1002,avatar=4,account=-3,name=':Spotter:',team=0,ship=ship,
                    position=shift(hidden,0.,35.),yaw=0.)
        d = FleetDuel(self.w,conde,satsuma,air,[ally],armored=False,
                      spawns=(a,clear),spawn_headings=(0.,0.),terrain=terrain)
        d.passive_target = True
        d.aa = True
        own,target = d.fleet.ships[PLAYER],d.fleet.ships[BOT]
        d.vision(True)
        self.assertTrue(target.visible)
        lock = cell('BBq3f',1,3,BOT,0.,0.,0.)
        d.handle(44,lock)
        self.assertEqual(d.secondary_goal,BOT)
        self.assertTrue(self.actual_animations(d._secondaries()))
        previous = list(own.secondary_ready)
        pending = len(d.effects.pending)
        d.goal = BOT
        d.clock = 40.
        d.bot.position = hidden
        d.vision()
        self.assertTrue(target.visible)
        self.assertAlmostEqual(distance(a,hidden)*.03,7.9)
        packets = d._secondaries()
        self.assertEqual((d.goal,d.secondary_goal),(BOT,0))
        self.assertFalse(any(own.secondary_targets))
        self.assertFalse(self.actual_animations(packets))
        self.assertIn(self.w.property('Vehicle','atbaTargets',[0]*len(conde['secondaries'])),packets)
        self.assertIn(self.w.method('Avatar','onChatMessage',[0,'offline_atba_clear','',str(BOT)]),packets)
        self.assertTrue(d.handle(44,lock))
        for i in xrange(60):
            d.clock += .2
            self.assertFalse(self.actual_animations(d._secondaries()))
        self.assertEqual((d.secondary_goal,own.secondary_ready,len(d.effects.pending)),(0,previous,pending))
        d.bot.position = clear
        d.vision()
        self.assertTrue(self.actual_animations(d._secondaries()))

    def test_smoke_blocks_duel_and_only_clear_fleet_contact_is_selected(self):
        from arena_smoke import SmokePuff
        def screen(x):
            return SmokePuff(100000,(x,0.,0.),dict(radius=10.,height=4.,startDelayTime=0.,
                lifeTime=10.,spawnPointEffect=0,livePointEffect=0),0.)
        d = self.battle()
        d.player.position,d.bot.position = (0.,0.,0.),(-60.,0.,0.)
        d.player.yaw = 0.
        d.passive_target = True
        d.sight.flags = lambda *args:1
        d.secondary_goal = BOT
        d.smoke.puffs.append(screen(-30.))
        d.secondaries.tick()
        self.assertEqual(d.secondary_goal,0)
        self.assertFalse(any(d.secondaries.targets[PLAYER]))
        d.smoke.puffs[:] = []
        d.secondaries.tick()
        self.assertTrue(any(d.secondaries.targets[PLAYER]))
        ship,bot,air = scene(MUSASHI)
        ship['secondaries'] = d.secondaries.guns[PLAYER]
        other = dict(id=2002,avatar=4,account=-3,name=':Other:',team=1,ship=bot,
                     position=(80.,0.,0.),yaw=0.)
        d = FleetDuel(self.w,ship,bot,air,[other],armored=False,spawns=((0.,0.,0.),(-60.,0.,0.)),spawn_headings=(0.,0.))
        d.sight.is_spotted = lambda *args:True
        d.smoke.puffs.append(screen(-30.))
        d.secondary_goal = BOT
        d._secondaries()
        self.assertEqual(d.secondary_goal,0)
        self.assertEqual(set(d.fleet.ships[PLAYER].secondary_targets)-{0},{2002})

    def test_duel_cannot_relock_a_hidden_marker_from_a_delayed_click(self):
        d = self.battle()
        lock = cell('BBq3f',1,3,BOT,0.,0.,0.)
        d.vision(True)
        d.handle(44,lock)
        self.assertEqual(d.secondary_goal,BOT)
        d.bot.position=(1500.,0.,-1500.)
        d.vision()
        self.assertEqual(d.secondary_goal,0)
        d.handle(44,lock)
        self.assertEqual(d.secondary_goal,0)

    def test_staged_hannover_mirrors_its_two_sets_of_eight(self):
        # The base installation may lack the optional XI catalog. Its display
        # layout is still shipped and can be checked without installing ships.
        from ship_extensions import ROOT
        path=os.path.join(ROOT,'data','arena_visual_slots.json')
        with open(path,'rb') as source:
            layout=json.load(source)['4178523952/3319541552']
        slots=[{'visualSlot':v} for v in layout]
        if '4178523952' in CATALOG['secondaries']:
            slots=CATALOG['secondaries']['4178523952']['3319541552']
            self.assertEqual([g['visualSlot'] for g in slots],layout)
        self.assertEqual(len(slots),16)
        for angle in (-90,90):
            visible=[g for g in slots if slot_visible(g,angle)]
            self.assertEqual(len(visible),8)
            self.assertTrue(all(g['visualSlot'][0]*angle>0 for g in visible))
        self.assertFalse(any(slot_visible(g,0) or slot_visible(g,180) for g in slots))

    def test_wrapped_and_excluded_model_intervals(self):
        slot={'visualSlot':[0,0,0,140,-140,[175,-175]]}
        self.assertTrue(slot_visible(slot,-155))
        self.assertTrue(slot_visible(slot,155))
        self.assertFalse(slot_visible(slot,180))
        self.assertFalse(slot_visible(slot,0))

    def encoded_barrels(self,packets):
        row = self.w.aliases['SHOT']['fields']
        offset = sum(self.w.fixed_size(field['type']) for field in row[:7])
        size = self.w.fixed_size(dict(kind='SHOT'))
        encoded = []
        for packet in packets:
            payload = raw(packet)
            encoded.extend(ord(payload[1+i*size+offset]) for i in range(ord(payload[0])))
        return encoded

    def test_mixed_main_battery_encodes_the_actual_barrels_per_mount(self):
        ship,bot,air = scene(4182718416)  # King George V: 4, 2, 4.
        d = Duel(self.w,ship,bot,air)
        packets = d.effects.shells(0.,d.player,d.bot.position,d.guns,0,[0,1,2],100)
        encoded = self.encoded_barrels(packets)
        self.assertEqual(encoded,[i | (barrel<<5) for i,count in enumerate((4,2,4))
                                  for barrel in range(count)])

    def fitted(self,code):
        from port_ships import SHIPS
        ids = {v['index']:sid for sid,v in SHIPS.items()}
        if code not in ids:
            self.skipTest('Requires supplemental ship catalog')
        sid = ids[code]
        return native_ship(dict(ships=[(sid,_unfitted(True))],crews=(0,[],({},{}))),sid)

    def test_client_aa_target_counts_at_spawn_reinforcement_and_retarget(self):
        from port_arena import world
        from ship_extensions import air_target_count
        spawned = {}
        class Capture(ArenaCodec):
            def entity(self, entity, entity_id, alias, position, yaw, values):
                if entity == 'Vehicle':
                    spawned[entity_id] = values['airDefenseTargetId']
                return ArenaCodec.entity(self,entity,entity_id,alias,position,yaw,values)

        w = Capture()
        hawke,drake,riga = map(self.fitted, ('PBSB208','PBSC209','PRSC209'))
        self.assertEqual([len(s['auras']) for s in (hawke,drake,riga)],[2,4,3])
        ally = dict(id=1002,avatar=4,account=-3,name=':Escort:',team=0,
                    position=(130.,0.,0.),yaw=0.,ship=self.fitted('PASB505'))
        world(w,hawke,drake,42,extras=[ally])
        d = FleetDuel(w,hawke,drake,scene(MUSASHI)[2],[ally],armored=False)
        entry = dict(id=2013,avatar=23,account=-2013,name=':Riga:',team=1,ship=riga)
        d.add_reinforcement(entry,(-180.,0.,125.),0.)
        d.enter_reinforcement(2013)
        self.assertEqual(spawned,{PLAYER:[0]*4,BOT:[0]*3,1002:[],2013:[0]*4})
        self.assertEqual(d.air.aa_zones[2013],riga['auras'])
        for key,targets in spawned.items():
            packets = []
            for target in ((6<<32)|PLAYER,0):
                d.air._track(w,packets,key,target)
                if targets:
                    self.assertIn(w.property('Vehicle','airDefenseTargetId',[target]*len(targets)),packets)
                else:
                    self.assertFalse(packets)
        # Inherited main aura, explicitly removed main aura, and no server AA.
        for code,count in (('PBSC719',3),('PBSC209',3),('PRSC523',1),('PJSA711',2)):
            self.assertEqual(air_target_count(self.fitted(code)),count)

    def test_carrier_secondary_slots_exclude_deleted_hardpoints(self):
        from arena_effects import client_mount
        from arena_secondary import client_targets
        d = self.battle()
        for code,count,slots in (('PASA008',18,14),('PASA920',18,8),('PGSA108',14,6),
                                 ('PJSA710',12,8),('PJSA920',12,8)):
            ship = self.fitted(code)
            guns = ship['secondaries']
            from port_arena import IMPORTED_STATS
            profile = IMPORTED_STATS.get(ship['sid'], {})
            if any('clientSlot' in bank for h in profile.get('hulls', {}).values()
                   for bank in h.get('secondary', [])):
                # These five modern batteries match the surviving animation
                # slots one-to-one, without inheriting the donor's extra guns.
                count = slots
            self.assertEqual(len(guns),count)
            self.assertEqual(client_targets(guns,[BOT]*count),[BOT]*slots)
            original = sorted(str(i+1) for i in range(count))
            kept = [i for i,k in enumerate(original) if int(k)<=slots]
            self.assertEqual([client_mount(guns[i],i) for i in kept],range(slots))
            for i,gun in enumerate(guns):
                slot = client_mount(gun,i)
                self.assertTrue(0<=slot<slots)
                packets = d.effects.shells(0.,d.player,d.bot.position,gun,0,[0],100,secondary=i)
                self.assertEqual(self.encoded_barrels(packets),
                                 [128 | slot | ((b%gun['clientBarrels'][slot])<<5)
                                  for b in range(gun['barrels'])])

    def test_fixed_hulls_keep_salvos_within_client_mounts_and_barrels(self):
        from arena_main_slots import firing_mask
        from arena_secondary import client_targets
        fitted = self.fitted

        d = self.battle()
        from port_arena import IMPORTED_STATS
        updated = bool(IMPORTED_STATS)
        count = 8 if updated else 10
        for code in ('PASB108','PASB109'):
            guns = fitted(code)['secondaries']
            self.assertEqual(len(guns),count)
            self.assertEqual(client_targets(guns,[0]*count),[0]*8)
            for i,gun in enumerate(guns):
                active = [0]*count
                active[i] = BOT
                targets = client_targets(guns,active)
                self.assertEqual(len(targets),8)
                packets = d.effects.shells(0.,d.player,d.bot.position,gun,0,[0],100,secondary=i)
                slot = targets.index(BOT)
                self.assertEqual(self.encoded_barrels(packets),
                                 [128 | slot | ((b%2)<<5) for b in range(gun['barrels'])])

        salvos = (6,9,6) if updated else (8,12,9)
        for code,count,barrels in zip(('PISD109','PBSC208','PGSC020'),salvos,(2,3,2)):
            ship = fitted(code)
            gun = ship['guns']
            mounts = range(gun['count'])
            self.assertEqual(firing_mask(gun,mounts),7)
            self.assertLessEqual(len(ship['systems']['guns']),3)
            packets = d.effects.shells(0.,d.player,d.bot.position,gun,0,mounts,100)
            encoded = self.encoded_barrels(packets)
            self.assertEqual(len(encoded),count)
            self.assertTrue(all((k&31)<3 and (k>>5)<barrels for k in encoded))
        guns = fitted('PGSC020')['secondaries']
        self.assertEqual(client_targets(guns,[BOT]*len(guns)),[BOT]*12 if updated else [BOT]*11+[0])
        self.assertEqual(fitted('PRSC610')['secondaries'],[])

    def test_p_toggle_and_range_clear_targets_and_resume(self):
        d = self.battle()
        d.handle(18,cell())
        d.tick(.125)
        self.assertFalse(d.effects.pending)
        d.handle(18,cell())
        d.tick(.25)
        self.assertTrue(d.effects.pending)
        count = d.shots['secondaryHE']
        d.handle(18,cell())
        packets = d.tick(.5)
        self.assertIn(self.w.property('Vehicle','atbaTargets',[0]*len(d.secondaries.guns[PLAYER])),packets)
        d.bot.position = (590.,0.,-590.)
        d.handle(18,cell())
        d.tick(20.)
        self.assertEqual(d.shots['secondaryHE'],count)

    def test_damage_and_native_statistics_are_separate_from_main_guns(self):
        d = self.battle()
        d.player.yaw=math.pi/2
        d.effects.dispersion_rng.seed(1)
        # Isolate accounting from whether a short random sequence grazes the bow.
        d.secondaries.guns[PLAYER] = [dict(g,radiusFactor=0.) for g in d.secondaries.guns[PLAYER]]
        for i in range(1,81):d.tick(i*.125)
        self.assertGreater(d.stats['secondaryHits'],0)
        self.assertGreater(d.stats['secondaryDamage'],0)
        self.assertEqual(d.stats['mainHits'],0)
        self.assertEqual(d.damage,d.stats['secondaryDamage']+d.stats['fireDamage'])
        self.assertIsNone(d.outcome)
        b = Battle()
        b.state['ships'].append((MUSASHI,_unfitted(True)))
        b.ship,b.bot = native_ship(b.state,MUSASHI),opponent(MUSASHI)
        b.duel = d
        r = b.finish('win')
        mine = unpack('player',arena_afterbattle.build(b,r)[5][1])
        self.assertEqual(mine['damage_atba_he'],r['secondaryDamage'])
        self.assertEqual(mine['RIBBON_SECONDARY_CALIBER'],r['secondaryHits'])
        self.assertEqual(mine['shots_atba_he'],d.shots['secondaryHE'])
        self.assertEqual(mine['RIBBON_MAIN_CALIBER_PENETRATION'],0)
