"""RTS carrier production, redemption and client parameter isolation."""
import copy
import sys
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,os.path.join(ROOT,'server'))
sys.path.insert(0,os.path.join(ROOT,'tools'))
import arena_air
import arena_balance as balance
import native_balance
import native_bootstrap
import native_sekiryu
import port_arena
import port_arsenal
import port_catalog
import port_ships
import sekiryu
from arena_codec import select
from arena_duel import Duel
from arena_effects import PLAYER
from test_arena_fleet import ArenaCodec, MUSASHI, scene


@unittest.skipUnless(sekiryu.BASE in port_ships.SHIPS,'requires 1219756 XI pack')
class Sekiryu(unittest.TestCase):
    def setUp(self):
        self.state = state = native_bootstrap.starter(qa=True)
        self.card = next(c for c in port_catalog.cards(state,'armory') if c['sid']==sekiryu.SHIP)
        self.before = copy.deepcopy(state)
        port_arsenal.redeem(state,self.card['key'])
        ship = port_arena.native_ship(state,sekiryu.SHIP)
        self.air = arena_air.AirWing(sekiryu.SHIP,dict(state['ships'])[sekiryu.SHIP])
        self.duel = Duel(ArenaCodec(),ship,scene(MUSASHI)[0],self.air)
        self.use = self.duel.consumables.use

    def test_claim(self):
        self.assertIn('data-buy="1"',port_catalog.tile(self.card))
        self.assertEqual((self.card['currency'], self.card['price']), ('steel', 37500))
        balance = self.before['wallet']['steel']
        self.assertEqual(self.state['wallet'],dict(self.before['wallet'],steel=balance-37500))
        self.before['wallet']['steel'] = 37499
        self.assertRaises(ValueError,port_arsenal.redeem,self.before,self.card['key'])
        self.assertEqual(self.state['slots'],self.before['slots'])
        self.assertRaises(ValueError,port_arsenal.redeem,self.state,self.card['key'])
        self.assertEqual(len(self.air.groups),7)
        self.assertEqual(port_ships.SHIPS[sekiryu.BASE]['abilities'][2],[])
        self.assertEqual(port_ships.SHIPS[sekiryu.SHIP]['abilities'][2],[sekiryu.FACTORY])
        self.assertEqual(sum(self.duel.trainer.capacity.values()),120)

    def factory_response(self):
        w = self.duel.w
        packets = self.duel.handle(21, '\0'*4 + chr(19))
        self.assertEqual(packets[:3], [
            select(PLAYER), w.method('Vehicle', 'consumableUsed', [19, 1.]), select()])
        updates = packets[3:]
        self.assertTrue(updates)
        self.assertFalse(any(p['id'] == select(PLAYER)['id'] for p in updates))
        pool = ','.join('%s:%d' % item for item in sorted(self.air.pool.items()))
        deck = ','.join('%d:%d' % (g['index'], g['count']) for g in self.air.groups
                        if g['state'] <= arena_air.READY)
        self.assertEqual(updates[-1], w.method('Avatar', 'onChatMessage',
                         [0, 'offline_nanofactory', '', pool + '|' + deck]))
        return updates

    def test_missing_only_and_repeat(self):
        self.assertFalse(self.use(19))
        self.assertNotIn(19,self.duel.consumables.ready)
        full = dict(self.air.pool)
        self.air.pool['Dive'] -= 3
        self.assertEqual(len(self.factory_response()), 1)
        self.assertEqual(self.air.pool,full)
        self.assertFalse(self.duel.consumables.eclipse())
        self.assertEqual(self.duel.consumables.charges[19],-1)
        self.air.pool = dict.fromkeys(full,0)
        self.duel.clock = 300.
        self.assertFalse(self.use(19))
        for i,total in enumerate((36,72,92),1):
            self.duel.clock = i*301.
            self.assertTrue(self.use(19))
            self.assertEqual(sum(self.air.pool.values()),total)
            self.assertTrue(all(n<=full[k] for k,n in self.air.pool.items()))

    def test_private_strike_planes_and_payloads(self):
        data = arena_air.FLIGHT_DATA
        stock = {row[0]:data['planes'][str(row[1])]
                 for row in arena_air.CATALOG[str(sekiryu.BASE)]['icons'].values()}
        for group in self.air.groups:
            kind,plane = group['kind'],group['params']
            base = stock[kind]
            factor = 1. if kind=='Fighter' else 1.15
            self.assertAlmostEqual(arena_air.vitality_factor(group),factor)
            for key in ('vitality','vitalityAir'):
                self.assertAlmostEqual(plane[key],base[key]*factor)
            old,new = str(base['item']),str(plane['item'])
            if kind=='Fighter':
                self.assertEqual(old,new)
            elif kind=='Bomber':
                self.assertNotEqual(old,new)
                self.assertEqual((base['damage'],plane['damage']),(8567,9367))
                for key in ('torpedoDepth','torpedoVisibility','floodProjectiles'):
                    self.assertEqual(data[key][old],data[key][new])
            else:
                self.assertNotEqual(old,new)
                self.assertEqual(data['bombs'][old]['alphaDamage'],4600.)
                self.assertEqual(data['bombs'][new],dict(data['bombs'][old],alphaDamage=5600.))
                self.assertEqual(data['projectiles'][old],data['projectiles'][new])
                self.assertEqual(plane['bombDamageBonus'],1000)

    def test_strike_reaches_musashi_and_uses_armor_once(self):
        from arena_effects import Effects, BOMB, TORPEDO
        from arena_armor import HullArmor
        d = self.duel
        d.bot.armor = HullArmor(scene(MUSASHI)[0]['armor'])
        enemy = d.bot.position
        for kind,weapon,amount in (('Bomber',TORPEDO,9367),('Dive',BOMB,4675)):
            group = next(g for g in self.air.groups if g['kind']==kind)
            point = (enemy[0]-35.,-.14,enemy[2]) if kind=='Bomber' else enemy
            group.update(count=1,lock=(point,enemy,0.,1.),
                         strike=dict(manual=1,points=[point],aims=[enemy],locked_pos=enemy,
                                     velocity=(0.,0.,0.),target_full=60000))
            self.air.effects = d.effects = Effects(d.w)
            d.effects.armored = True
            self.air._release(d.w,[],group)
            event, = d.effects.pending
            self.assertEqual(event['item'],group['params']['item'])
            self.assertEqual(event['power'],amount)
            _,hits = d.effects.resolve(100.,d.player,d.bot)
            damage,count = hits[PLAYER,weapon,'air']
            self.assertEqual(count,1)
            if weapon==BOMB:
                self.assertEqual(damage,1848)  # 33% of 5600 on an intact section
                self.assertTrue(d.armor_feedback())
            else:
                self.assertGreater(damage,0)
                self.assertLess(damage,amount)

    def test_carrier_specialists(self):
        import port_crew, arena_skills
        _,rows,(assigned,_) = self.state['crews']
        pilots = [r for r in rows if r[1] in balance.SEKIRYU_CREWS]
        self.assertEqual(len(pilots),2)
        self.assertEqual(assigned[pilots[0][0]],sekiryu.SHIP)
        self.assertNotIn(pilots[1][0],assigned)
        self.assertFalse(port_crew.deliver_arp(self.state,sekiryu.SHIP))
        self.state['ships'] = [(k,v) for k,v in self.state['ships'] if k!=sekiryu.BASE]
        self.state['ships'].append((sekiryu.BASE,port_ships._unfitted(True)))
        for row in pilots:
            self.assertTrue(port_crew._compatible(self.state,sekiryu.SHIP,row[1]))
            self.assertFalse(port_crew._compatible(self.state,sekiryu.BASE,row[1]))
            air = arena_air.AirWing(sekiryu.SHIP,dict(self.state['ships'])[sekiryu.SHIP])
            skills = arena_skills.resolve(dict(paramsId=row[1],learnedSkills=(1<<9)|(1<<14),effectiveness=1.))
            service = air.groups[0]['params']['service']
            air.fit_skills(skills)
            self.assertAlmostEqual(air.groups[0]['params']['service'],service*.8)
            self.assertEqual([g['count'] for g in air.groups],[5,5,6,6,6,5,5])
            self.assertEqual(sum(air.pool.values()),82)
            self.assertEqual(set(g['icon'] for g in air.groups),set(i[2] for i in balance.SEKIRYU_PLANES))
        self.assertEqual(self.duel.consumables.charges[20],4)
        self.assertNotIn(2,self.duel.consumables.charges)

    def test_existing_commander_and_full_reserve(self):
        import port_crew
        state = self.state
        _,rows,(assigned,basket) = state['crews']
        rows = [row for row in rows if row[1] not in balance.SEKIRYU_CREWS]
        assigned = {k:v for k,v in assigned.items() if v!=sekiryu.SHIP}
        assigned[rows[0][0]] = sekiryu.SHIP
        cap = port_crew.reserve_count(rows,assigned,basket)
        state['crews'] = cap,rows,(assigned,basket)
        state['arpDelivered'].remove(sekiryu.SHIP)
        del state['arpSecondDelivered']
        self.assertTrue(port_crew.deliver_arp(state,sekiryu.SHIP))
        self.assertEqual(state['crews'][2][0],assigned)
        self.assertEqual(state['crews'][0],cap+2)
        self.assertFalse(port_crew.deliver_arp(state,sekiryu.SHIP))

    def test_stealth_outperforms_the_upgraded_standard_module(self):
        import port_items
        dedicated = next(k for k,v in balance.SEKIRYU_MODS.items() if v[1]==4)
        standard = next(k for k,v in port_items.ITEMS.items()
                        if v.get('name')==balance.SEKIRYU_MODS[dedicated][2])
        def stats(item=None):
            state = copy.deepcopy(self.state)
            if item:
                slots = dict(state['ships'])[sekiryu.SHIP][3][0]
                state['storage'][item] = 1
                port_items.equip_mod(state,'InstallModernization',dict(slot=4,modernizationID=item),
                                     port_ships.SHIPS[sekiryu.SHIP],slots)
            return port_arena.native_ship(state,sekiryu.SHIP)
        base, regular, solar = stats(), stats(standard), stats(dedicated)
        for source in ('ship','plane'):
            self.assertAlmostEqual(solar['visibility'][source],base['visibility'][source]*.80)
            self.assertLess(solar['visibility'][source],regular['visibility'][source])
        self.assertAlmostEqual(solar['targetShift'],base['targetShift']*1.20)
        self.assertGreater(solar['targetShift'],regular['targetShift'])

    def test_fitting_and_isolation(self):
        import port_items, arena_effects
        ship = port_ships.SHIPS[sekiryu.SHIP]
        row = dict(self.state['ships'])[sekiryu.SHIP]
        slots = row[3][0]
        self.assertEqual(port_items.modernization_slots(ship),8)
        for key,(_,slot,_,_,_) in balance.SEKIRYU_MODS.items():
            self.assertTrue(port_items.modernization_allowed(ship,slot,key))
            self.assertFalse(port_items.modernization_allowed(ship,(slot+1)%8,key))
            self.assertFalse(port_items.modernization_allowed(port_ships.SHIPS[sekiryu.BASE],slot,key))
            self.state['storage'][key] = 1
            port_items.equip_mod(self.state,'InstallModernization',dict(slot=slot,modernizationID=key),ship,slots)
        fitted = arena_air.AirWing(sekiryu.SHIP,row)
        self.assertAlmostEqual(fitted.prep_factor,self.air.prep_factor*.70)
        for old,new in zip(self.air.groups,fitted.groups):
            for key in ('move','loaded','attack','escort'):
                self.assertAlmostEqual(new['params'][key],old['params'][key]*1.20)
            for key in ('vitality','vitalityAir'):
                self.assertAlmostEqual(new['params'][key],old['params'][key]*1.30)
        port_arena.native_ship(self.state,sekiryu.SHIP)
        def rows(key,sid):
            return arena_effects.CATALOG[key][str(sid)].values()[0]
        for base,new in zip(rows('antiAir',sekiryu.BASE),rows('antiAir',sekiryu.SHIP)):
            self.assertAlmostEqual(new['strength'],base['strength']*1.25)
            self.assertAlmostEqual(new['range'],base['range']*1.15)
        for base,new in zip(rows('secondaries',sekiryu.BASE),rows('secondaries',sekiryu.SHIP)):
            self.assertAlmostEqual(new['distance'],base['distance']*1.2)
            self.assertEqual(new['dispersion'][0]['sigma'],1.6)
            self.assertAlmostEqual(new['dispersion'][0]['idealRadius'],base['dispersion'][0]['idealRadius']*.75)

    def test_disbanded_and_flying(self):
        self.air.initial(self.duel.w)
        first,second = self.air.groups[:2]
        first.update(state=arena_air.DISBANDED,count=0)
        second.update(state=arena_air.FLY,count=2)
        original = copy.deepcopy(second)
        self.air.pool['Fighter'] = 0
        updates = self.factory_response()
        self.assertIn(self.duel.w.method('Avatar', 'receive_squadronChangeState',
                      [first['index'], arena_air.PREPARING]), updates)
        self.assertEqual(first['state'],arena_air.PREPARING)
        self.assertEqual(first['count'],first['maximum'])
        self.assertEqual(second,original)
        self.assertFalse(sekiryu.production(self.air,self.duel.trainer.capacity))


class ClientHook(unittest.TestCase):
    def test_dock_preview_uses_the_installed_slot_for_every_upgrade(self):
        import port_items
        env = dict(vars(balance), load=lambda:None)
        exec native_balance.HOOK in env
        template = dict(slot=0, ships=['PJSA111_Sekiryu'])
        allowed = [{} for i in range(8)]
        for key in balance.ARP_MODS:
            client = env['_balance_modernization'](key, template)
            server = port_items.ITEMS[key]
            self.assertEqual(client['slot'],server['slot'])
            self.assertEqual(client['ships'],server['ships'])
            if sekiryu.NAME in client['ships']:
                self.assertEqual(client['ships'],[sekiryu.NAME])
                allowed[client['slot']][key] = client
            else:
                self.assertLess(client['slot'],6)
        self.assertEqual(map(len,allowed),[1]*8)
        # The preview reads the declared slot before any upgrade is installed.
        for key,(_,slot,_,_,_) in balance.SEKIRYU_MODS.items():
            self.assertEqual(allowed[slot][key]['id'],key)
        self.assertEqual(template,dict(slot=0,ships=['PJSA111_Sekiryu']))

    def test_carrier_control_and_hp(self):
        base=[70.]*3 if sekiryu.BASE in port_arena.IMPORTED_STATS else [90.,60.,60.]
        for sid,hp,reloads in [(sekiryu.SHIP,81995,[72.,48.,48.]),(sekiryu.BASE,71300,base)]:
            for item,seconds in zip(port_ships.SHIPS[sid]['abilities'][0],reloads):
                row=port_ships._unfitted(True)
                row[3][2][0].append(item)
                ship=port_arena.native_ship(dict(ships=[(sid,row)],crews=(0,[],({},))),sid)
                self.assertEqual(ship['hp'],hp)
                self.assertEqual(ship['consumables'][0]['reloadTime'],seconds)
                self.assertEqual(ship['consumables'][0]['workTime'],30.)

    def test_independent_ship(self):
        class Params(object):
            data = {'PJSA111_Sekiryu':dict(A_Hull={'model':'base','health':71300.},ShipUpgradeInfo={},
                        ShipAbilities={'AbilitySlot0':{'abils':[('control','CV')]},'AbilitySlot2':{'abils':[]}}),
                    'control':dict(id=10,CV=dict(reloadTime=90.)),
                    'PXY006_CrashAll':dict(Default={'workTime':10.}),
                    'PCM003_Airplanes_Mod_I':dict(id=23,ships=['PJSA111_Sekiryu'])}
            dataByID = {}
        source = Params.data['PJSA111_Sekiryu']
        source['ShipAbilities']['AbilitySlot1'] = {'abils':[('stock','Default')]}
        source.update(A_AirArmament={'planesReserveCapacity':100},A_ATBA={'maxDist':5000.},A_AirDefense={})
        Params.data[balance.KLEIN_NAME] = {'H2018_PVP':dict(balance.KLEIN)}
        for ident in balance.SEKIRYU_CREWS:
            Params.dataByID[ident] = dict(name=str(ident),CrewPersonality=dict(ships=dict(ships=[])))
        for key,stock,_,_,_,_ in balance.SEKIRYU_PLANES:
            Params.data[stock] = dict(vitalityTime=20.,vitalityTimeAir=15.,bombName=stock+'_ammo')
            Params.data[stock+'_ammo'] = dict(alphaDamage=4600.,damage=600.)
            source[key] = dict(planeType=stock)
        env = dict(vars(balance),GameParams=Params,load=lambda:None,_balance_previous={})
        exec native_sekiryu.PARAMS in env
        env['load']()
        env['load']()
        for key,stock,ident,_,_,_ in balance.SEKIRYU_PLANES:
            plane = Params.dataByID[ident]
            original = Params.data[stock]
            self.assertEqual(original['vitalityTime'],20.)
            self.assertEqual(Params.data[original['bombName']],dict(alphaDamage=4600.,damage=600.))
            if key.startswith('PJUI'):
                self.assertEqual(plane['vitalityTime'],20.)
                self.assertEqual(plane['bombName'],original['bombName'])
                continue
            self.assertAlmostEqual(plane['vitalityTime'],23.)
            self.assertAlmostEqual(plane['vitalityTimeAir'],17.25)
            payload = Params.data[plane['bombName']]
            self.assertIs(payload,Params.dataByID[balance.SEKIRYU_ORDNANCE[key[:4]][0]])
            if key.startswith('PJUB'):
                self.assertEqual((payload['alphaDamage'],payload['damage']),(4600.,1400.))
            else:
                self.assertEqual(payload['alphaDamage'],5600.)
        self.assertEqual(Params.dataByID[sekiryu.FACTORY]['Default']['reloadTime'],300.)
        self.assertEqual(Params.dataByID[sekiryu.SHIP]['A_Hull']['health'],81995.)
        self.assertEqual(source['A_Hull']['health'],71300.)
        key,mode = Params.dataByID[sekiryu.SHIP]['ShipAbilities']['AbilitySlot0']['abils'][0]
        self.assertEqual(Params.data[key][mode]['reloadTime'],72.)
        self.assertEqual(Params.data[key]['CV']['reloadTime'],90.)
        self.assertEqual(Params.dataByID[sekiryu.SHIP]['ShipAbilities']['AbilitySlot2']['abils'],
                         [(sekiryu.ABILITY,'Default')])
        self.assertEqual(Params.data['PJSA111_Sekiryu']['A_Hull']['model'],'base')
        self.assertEqual(Params.dataByID[balance.KLEIN_ID]['Sekiryu']['numConsumables'],4)
        self.assertEqual(Params.dataByID[balance.KLEIN_ID]['H2018_PVP']['numConsumables'],5)
        self.assertEqual(Params.dataByID[sekiryu.SHIP]['A_AirArmament']['deckPlaceCount'],38)
        self.assertEqual(source['A_AirArmament']['planesReserveCapacity'],100)
        self.assertEqual(Params.dataByID[23]['ships'].count(sekiryu.NAME),1)
