"""Commander effects in the 1219756 battle, including combined and negative cases."""
import copy
import unittest
import arena_balance

from test_arena_duel import (ArenaCodec, AirWing, SHIMAKAZE, MIDWAY, MUSASHI, PLAYER, BOT,
                             SHIPS, native_ship, opponent, cell, _unfitted)
from arena_fleet import FleetDuel
from arena_air import (FLY, LAND, PREPARING, READY, returning, fighter_factor, vitality_factor,
                       _return_fire)
from arena_skills import DATA, resolve, fire_probability
from arena_effects import CATALOG
from arena_modules import MAIN_GUN, ENGINE, RUDDER, TUBE
from arena_consumables import CONTROL, SCOUT, SMOKE, SONAR
from port_crew import DEFAULT_CREW, TIERS, apply

HINDENBURG = 4179539760
FUSO = 4288624336
HE = 4282368720
TORP = 4293280464


def equipped(sid, skills=(), retrain=False, params=None):
    crew = (1,params or DEFAULT_CREW[SHIPS[sid]['nation']],'',0,20,list(skills),sid,
            0,100 if retrain else 0,0,0,[0,0,0])
    return native_ship(dict(ships=[(sid,_unfitted(True))],crews=(4,[crew],({1:sid},{}))),sid)


def fleet(sid, skills=()):
    return FleetDuel(ArenaCodec(),equipped(sid,skills),opponent(sid),
                     AirWing(sid,_unfitted(True)),[],armored=False)


class CommanderTests(unittest.TestCase):
    def test_each_available_skill_reaches_a_battle_via_normal_learning(self):
        self.assertEqual(set(map(int,DATA['default'])),set(TIERS))
        self.assertEqual(len(TIERS),32)
        sid = SHIMAKAZE
        for skill,tier in sorted(TIERS.items()):
            crew = (1,DEFAULT_CREW['Japan'],'',0,20,[],sid,0,0,0,0,[0,0,0])
            state = dict(ships=[(sid,_unfitted(True))],crews=(4,[crew],({1:sid},{})),wallet={})
            chosen = [28,3,25][:tier-1]+[skill]
            for value in chosen:
                self.assertTrue(apply(state,'LearnCrewSkill',dict(crewID=1,skillType=value)))
            ship = native_ship(state,sid)
            self.assertEqual(set(ship['skills']),set(chosen))
            self.assertEqual(ship['crewModifiers']['learnedSkills'],sum(1<<(s-1) for s in chosen))

    def test_unlearned_ship_and_catalog_are_immutable(self):
        normal = equipped(SHIMAKAZE)
        saved = copy.deepcopy(normal)
        boosted = equipped(SHIMAKAZE,[28,3,25,1,9,4,24])
        self.assertEqual(normal,saved)
        self.assertEqual(equipped(SHIMAKAZE),saved)
        self.assertEqual(boosted['hp']-normal['hp'],5250)
        self.assertEqual(boosted['guns']['distance'],normal['guns']['distance']*1.3)
        self.assertAlmostEqual(boosted['guns']['mainSlots'][0][3]-normal['guns']['mainSlots'][0][3],3.75)
        self.assertAlmostEqual(boosted['guns']['reloadFactor'],.85)
        self.assertAlmostEqual(boosted['aa'][0]['strength'],normal['aa'][0]['strength']*1.3)
        self.assertAlmostEqual(boosted['aa'][0]['range'],normal['aa'][0]['range']*1.3)
        self.assertAlmostEqual(boosted['tubes']['ammo'][0][1],normal['tubes']['ammo'][0][1]+8.)
        self.assertAlmostEqual(boosted['tubes']['ammo'][0][2],normal['tubes']['ammo'][0][2]*1.2)

    def test_retraining_only_scales_enabled_skills(self):
        ship = equipped(SHIMAKAZE,[28,3,25,14,23,4],True)
        self.assertEqual(set(ship['skills']),{3,25,4})
        self.assertAlmostEqual(ship['skills'][3]['bigGunBonus'],.525)
        self.assertAlmostEqual(ship['tubes']['reloadFactor'],.875)
        self.assertEqual(ship['hp'],17900+2625)
        self.assertEqual(ship['crewModifiers']['effectiveness'],.5)
        # A premium ship accepts a commander in retraining.
        self.assertIn(28,equipped(MUSASHI,[28],True)['skills'])

    def test_retraining_keeps_half_the_bonus_for_both_he_caliber_fields(self):
        for sid in (SHIMAKAZE,HINDENBURG):
            ship=equipped(sid,[28,3,8,33],True)
            self.assertNotIn(28,ship['skills'])
            self.assertEqual(ship['crewModifiers']['learnedSkills'],
                             sum(1<<(s-1) for s in (28,3,8,33)))
            self.assertAlmostEqual(ship['guns']['heFactor'],1.225)
            for size,pct in (('Big',-.0075),('Small',-.0025)):
                self.assertAlmostEqual(ship['skills'][33]['thresholdPenetrationCoefficient'+size],1.225)
                self.assertAlmostEqual(ship['skills'][33]['chanceToSetOnFireBonus'+size],pct)

    def test_concealment_matches_the_assigned_ship_class_in_both_channels(self):
        for sid,factor in ((SHIMAKAZE,.85),(HINDENBURG,.82),(FUSO,.79),(MIDWAY,.76)):
            ordinary=equipped(sid,[28,13,25])
            for training,ratio in ((False,factor),(True,(1.+factor)*.5)):
                skill=equipped(sid,[28,13,25,12],training)
                for name in ('ship','plane'):
                    self.assertAlmostEqual(skill['visibility'][name],ordinary['visibility'][name]*ratio)

    def test_special_commander_overrides_do_not_leak(self):
        for key,changes in DATA['overrides'].items():
            chosen = resolve(dict(paramsId=int(key),learnedSkills=(1<<34)-1,effectiveness=1.))
            for skill,row in changes.items():
                for field,value in row.items():
                    if field not in ('isEpic','turnOffOnRetraining'):
                        self.assertEqual(chosen[int(skill)][field],arena_balance.skill(field,value))
        self.assertAlmostEqual(equipped(SHIMAKAZE,[28,13])['skills'][13]['reloadCoefficient'],.925)

    def test_opening_launcher_deadline_matches_native_reload_then_samples_hp_again(self):
        for sid in (SHIMAKAZE,4179507152):
            for skills,scale in (([],1.),([28,23,4],.75)):
                d = fleet(sid,skills)
                d.start_batteries()
                wait = d.tubes['delay']*scale
                self.assertEqual(d.tube_ready,[wait]*len(d.tube_ready))
                d.cursor[2] = (1.,0.,0.)
                d.clock = wait-.001
                d.hp = d.full//2
                self.assertFalse(d.handle(40,cell('IB',1,1)))
                self.assertEqual(d.shots['ship'],0)
                d.clock = wait
                self.assertTrue(d.handle(40,cell('IB',1,1)))
                self.assertAlmostEqual(d.tube_ready[0]-d.clock,wait*(.85 if skills else 1.))
                self.assertEqual(d.tube_ready[1],wait)
                self.assertFalse(d.handle(40,cell('IB',1,1)))

    def test_switch_only_after_all_active_slots_loaded_and_missing_health_once(self):
        d = fleet(SHIMAKAZE,[21,23,1])
        d.start_batteries()
        d.clock = 1.
        d.gun_ready[0] = 0.
        d.handle(32,cell('I',1))
        self.assertAlmostEqual(d.gun_ready[0]-d.clock,4.879)
        d.clock = max(d.gun_ready)
        d.hp = d.full//2
        d.handle(32,cell('I',0))
        self.assertAlmostEqual(d.gun_ready[0]-d.clock,4.879*.25*.85)
        self.assertEqual(d.reload_modifiers(1.),[d.w.method('Vehicle',name,[1.])
                         for name in ('setModifierCoefArtilleryReload','setModifierCoefTorpedoesReload')])

    def test_vision_concealment_and_hydro(self):
        ship = equipped(SHIMAKAZE,[28,3,7,12])
        for attr in ('ship','plane'):
            self.assertAlmostEqual(ship['visibility'][attr],equipped(SHIMAKAZE)['visibility'][attr]*.85)
        for active in (False,True):
            d = fleet(HINDENBURG,[28,3,7] if active else [])
            reach = CATALOG['torpedoVisibility'][str(TORP)]*33.3333
            x,y,z = d.player.position
            self.assertEqual(d.sight.torpedo_visible(BOT,TORP,(x+reach*1.1,y,z)),active)
            self.assertTrue(d.handle(21,cell('B',SONAR)))
            base = equipped(HINDENBURG)['consumables'][SONAR]
            self.assertAlmostEqual(d.consumables.ship_search_range(SONAR),base['distShip'])
            self.assertAlmostEqual(d.consumables.ship_search_range(SONAR,'distTorpedo'),
                                   base['distTorpedo']*(1.375 if active else 1.))

    def test_crash_crew_cooldowns_smoke_and_charges(self):
        d = fleet(SHIMAKAZE,[28,5,13,30,17])
        cons = d.consumables
        self.assertEqual(cons.charges[CONTROL],-1)
        self.assertEqual(cons.charges[SMOKE],4)
        self.assertTrue(d.handle(21,cell('B',SMOKE)))
        self.assertFalse(d.handle(21,cell('B',SMOKE)))
        self.assertEqual(cons.charges[SMOKE],3)
        self.assertAlmostEqual(cons.ready[SMOKE]-cons.ends[SMOKE],240*.925)
        d.tick(1.)
        self.assertAlmostEqual(d.smoke.puffs[0].radius,19.5)
        self.assertTrue(cons.use(CONTROL,needs_damage=False))
        self.assertAlmostEqual(cons.ready[CONTROL]-cons.ends[CONTROL],60*.85*.925)
        self.assertEqual(cons.charges[CONTROL],-1)

    def test_engine_rudder_and_prevention_require_confirmed_damage(self):
        results = []
        for skills in ([],[18,20,2]):
            d = fleet(SHIMAKAZE,skills)
            m = d.player.modules
            count = []
            for key in (ENGINE,RUDDER,MAIN_GUN,TUBE):
                part = dict(m.parts)[key]
                box = part['boxes'][0]
                start = tuple((l+h)*.5 for l,h in zip(box[:3],box[3:]))
                hit = dict(target=PLAYER,damage=0,entry=start,kind='penetration')
                self.assertFalse(m.contact(d.w,0.,hit))
                hit['damage'] = 1
                for n in xrange(1,100):
                    m.contact(d.w,0.,hit)
                    if key in m.until:
                        break
                self.assertAlmostEqual(m.until[key],part['time']*(.775 if skills else 1.))
                count.append(n)
            results.append(count)
            self.assertEqual(d.player.rudder_factor,1./1.5 if skills else 0.)
            self.assertEqual(d.player.power_factor>0.,bool(skills))
            self.assertTrue(d.handle(21,cell('B',CONTROL)))
            self.assertFalse(m.until)
            self.assertEqual((d.player.power_factor,d.player.rudder_factor),(1.,1.))
        self.assertTrue(all(a<b for a,b in zip(*results)))

    def test_fire_prevention_uses_three_nodes_without_truncating_the_wire(self):
        for skills in ([],[28,5,2,14]):
            d = fleet(SHIMAKAZE,skills)
            f = d.fleet.ships[PLAYER].fire
            for i in range(150):
                f.impact(BOT,HE)
            self.assertEqual([round(t,2) for t in f.until],[23.25,23.25,0.,23.25] if skills else [30.]*4)
            self.assertTrue(f.impact(BOT,TORP))
            self.assertAlmostEqual(f.flood_until,69.75 if skills else 90.)
            self.assertTrue(d.handle(21,cell('B',CONTROL)))
            self.assertFalse(f.has_damage_over_time())

    def test_he_and_fire_chances_do_not_modify_stock_projectiles(self):
        d = fleet(SHIMAKAZE,[28,3,8,33])
        e = d.effects
        item = str(HE)
        before = copy.deepcopy(CATALOG['shells'][item])
        self.assertAlmostEqual(fire_probability(d.skills,HE,CATALOG),.125)
        self.assertEqual(fire_probability(d.skills,TORP,CATALOG),0.)
        idx = d.guns['ammoTypes'].index('HE')
        d.fire_group([0],d.bot.position,d.guns,idx,{})
        self.assertAlmostEqual(e.pending[0]['boosted']['alphaPiercingHE'],before['alphaPiercingHE']*1.45)
        self.assertEqual(CATALOG['shells'][item],before)
        big = equipped(HINDENBURG,[28,3,8,33])
        item = str(big['guns']['ammo'][big['guns']['ammoTypes'].index('HE')][0])
        self.assertAlmostEqual(fire_probability(big['skills'],item,CATALOG),CATALOG['projectiles'][item]+.025)

    def test_manual_secondary_needs_designation_at_both_tier_bands(self):
        for sid,factor in ((FUSO,.775),(MUSASHI,.1)):
            d = fleet(sid,[28,3,25,26])
            x,y,z = d.player.position
            d.bot.position = (x+90.,0.,z)
            d.vision(True)
            state = d.fleet.ships[PLAYER]
            self.assertTrue(state.ship['secondaries'])
            self.assertTrue(all(gun['radiusFactor']==factor for gun in state.ship['secondaries']))
            d._secondaries()
            self.assertFalse(any(state.secondary_targets))
            d.handle(44,cell('BBq12x',1,3,BOT))
            d._secondaries()
            self.assertIn(BOT,state.secondary_targets)
            d.handle(44,cell('BBq12x',1,0,BOT))
            d._secondaries()
            self.assertFalse(any(state.secondary_targets))

    def test_manual_aa_only_boosts_eligible_aura_components(self):
        zone = equipped(MUSASHI,[28,3,1,27])['aa']
        self.assertTrue(any(a['manual']>1. for a in zone))
        self.assertTrue(any(a['manual']==1. for a in zone))
        for old,new in zip(equipped(MUSASHI)['aa'],zone):
            self.assertAlmostEqual(new['strength'],old['strength']*1.3)
            self.assertTrue(1.<=new['manual']<=2.5)

    def test_sensors_publish_only_changes_and_ignore_carrier_direction(self):
        d = fleet(SHIMAKAZE,[28,19,3,25,34])
        d.bot_slots.target = None
        d.fleet.ships[BOT].main_slots.target = PLAYER
        self.assertEqual(len(d.skill_markers()),3)
        self.assertEqual(d.indications['priority'],1)
        self.assertFalse(d.skill_markers())
        d.effects.pending = [dict(at=6.,born=0.)]
        self.assertFalse(d.incoming_alert(BOT,300.,0))
        d.effects.pending[0]['at'] = 6.01
        self.assertTrue(d.incoming_alert(BOT,300.,0))
        self.assertFalse(d.incoming_alert(BOT,300.,1))
        self.assertFalse(fleet(MIDWAY,[10,5,4,34]).skill_markers())
        d.fleet.ships[BOT].hp = 0
        self.assertEqual(len(d.skill_markers()),3)

    def test_two_floatplanes_consume_one_charge_and_interrupt_only_on_last_loss(self):
        d = fleet(MUSASHI,[31])
        slots = d.air.catapults
        self.assertEqual(len(slots),2)
        base = fleet(MUSASHI).air.catapults[0]
        self.assertAlmostEqual(slots[0].group['params']['move'],base.group['params']['move']*.9)
        self.assertNotEqual(slots[0].group['plane_id'],slots[1].group['plane_id'])
        charges = d.consumables.charges[SCOUT]
        self.assertTrue(d.handle(21,cell('B',SCOUT)))
        self.assertEqual(d.consumables.charges[SCOUT],charges-1)
        for i,slot in enumerate(slots):
            d.air.float_loss(d.w,[],slot.group,BOT,1,'ship')
            self.assertEqual(d.air.catapult_lost,bool(i))

    def test_deck_groups_use_reserves_and_never_mutate_shared_params(self):
        stock = fleet(MIDWAY).air
        ac = fleet(MIDWAY,[10,5,4,15,24]).air
        self.assertEqual(sum(ac.pool.values())+sum(g['count'] for g in ac.groups),
                         sum(stock.pool.values())+sum(g['count'] for g in stock.groups))
        for g,base in zip(ac.groups,stock.groups):
            torp = g['kind']=='Bomber'
            self.assertEqual(g['count'],base['count']+(0 if torp else 1))
            p,q = g['params'],base['params']
            self.assertAlmostEqual(p['service'],q['service']*(.5525 if torp else .85))
            self.assertAlmostEqual(p['vitality'],q['vitality']*1.075)
            if torp:
                self.assertAlmostEqual(p['range'],q['range']*1.2)
                self.assertAlmostEqual(p['speed'],q['speed']+8.)
        self.assertEqual(fleet(MIDWAY).air.groups,stock.groups)

    def test_burning_deck_rescales_remaining_service_once(self):
        for skills in ([],[10,5,29]):
            d = fleet(MIDWAY,skills)
            ac = d.air
            group = ac.groups[2]
            group.update(state=PREPARING,ready_at=30.)
            ac.clock = 5.
            ac.deck_fire(True)
            ac.deck_fire(True)
            self.assertEqual(ac.deck_closed,not skills)
            self.assertEqual(group['ready_at'],42.5 if skills else 30.)
            ac.clock = 15.
            ac.deck_fire(False)
            self.assertEqual(group['ready_at'],15.+27.5/1.5 if skills else 30.)

    def test_dogfight_and_passive_credits_are_applied_per_attacker(self):
        stock = fleet(MIDWAY).air
        ac = fleet(MIDWAY,[11,16]).air
        fighter,torp,dive = ac.groups[::2]
        self.assertAlmostEqual(fighter['ammo'],stock.groups[0]['ammo']*1.15)
        self.assertAlmostEqual(fighter_factor(fighter,dive),1.15)
        self.assertEqual(fighter_factor(fighter,torp),1.)
        _return_fire(torp,fighter,.5)
        _return_fire(stock.groups[2],stock.groups[0],.5)
        self.assertAlmostEqual(fighter['passive_credit'],stock.groups[0]['passive_credit']*1.15)
        self.assertEqual(_return_fire(fighter,dive,10.),0)

    def test_return_bonus_stops_after_landing(self):
        ac = fleet(MIDWAY,[10,32]).air
        for g in ac.groups:
            g.update(state=FLY,route=[])
            self.assertAlmostEqual(vitality_factor(g),1.075)
            g['route'].append(dict(id=LAND))
            strike = g['kind']!='Fighter'
            self.assertEqual(returning(g),strike)
            self.assertAlmostEqual(vitality_factor(g),1.075*(2.125 if strike else 1.))
            g.update(state=READY,route=[])
            self.assertAlmostEqual(vitality_factor(g),1.075)
