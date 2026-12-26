"""End-to-end checks with local battle loadouts and throwaway inventory."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,os.path.join(ROOT,'server'))
sys.path.insert(0,os.path.join(ROOT,'tools'))

import arena_balance as rules
import port_items
import port_ships
from arena_codec import ArenaCodec
from arena_duel import Duel, Driver
from arena_effects import CATALOG, Effects, PLAYER
from arena_air import AirWing
from arena_modules import ENGINE
from port_arena import native_ship, opponent
from test_arena_duel import cell
from test_arena_skills import equipped

YAMATO, MONTANA = 4276041424, 4277090288
HULLS = {s['name']:sid for sid,s in port_ships.SHIPS.items()}
IDS = {s['index']:k for k,s in port_items.ITEMS.items() if s['kind']=='Modernization'}


def fit(sid,*codes):
    row=port_ships._unfitted(True)
    state=dict(ships=[(sid,row)],crews=(0,[],({},)),storage={},wallet=dict(credits=20000000))
    for code in codes:
        key=IDS[code]
        item=port_items.ITEMS[key]
        before=state['wallet']['credits']
        port_items.equip_mod(state,'BuyAndInstallModernization',
            dict(slot=item['slot'],modernizationID=key,currency='CR'),port_ships.SHIPS[sid],row[3][0])
        assert before-state['wallet']['credits']==item['costCR']
    return native_ship(state,sid),row


class UniqueUpgrades(unittest.TestCase):
    def test_armory_purchases_and_prices(self):
        import native_bootstrap
        import port_catalog
        import port_web
        state=native_bootstrap.starter(qa=True)
        port_items.seed(state)
        offers={c['key']:c for c in port_catalog.cards(state,'armory')}
        for key in {IDS['PCM046']} | (set(rules.UNIQUE_MODS) & set(port_items.ITEMS)):
            self.assertEqual((offers[key]['group'],offers[key]['price']),('supply',5000000))
            state['wallet']['credits']=5000000
            stock=state['storage'].get(key,0)
            port_web.trade(state,'armory',key)
            self.assertEqual(state['storage'][key],stock+1)
            self.assertEqual(state['wallet']['credits'],0)
            self.assertRaises(ValueError,port_web.trade,state,'armory',key)

    def test_yamato_real_slots_and_stacking(self):
        guns=fit(YAMATO,'PCM033','PCM046')[0]['guns']
        self.assertAlmostEqual(guns['radiusFactor'],.86*.76)
        self.assertAlmostEqual(guns['reloadFactor'],.85)
        self.assertAlmostEqual(guns['mainSlots'][0][3],3.*.9525)
        self.assertEqual(fit(YAMATO)[0]['guns']['radiusFactor'],1.)
        self.assertAlmostEqual(fit(MONTANA,'PCM029')[0]['guns']['radiusFactor'],.78)
        self.assertRaises(ValueError,fit,MONTANA,'PCM046')
        self.assertRaises(ValueError,fit,YAMATO,'PCM013','PCM046')

    def test_tradeoffs_apply_once(self):
        for field,raw,code,expected in (
                ('GMShotDelay',.88,'PCM013',.802),('GTCritProb',1.5,'PCM014',1.125),
                ('GTShotDelay',.75,'PCM057',.55),('GMMaxDist',.76,'PCM044',.94),
                ('airplanesSpeed',.95,'PCM061',.9875),('GMIdealRadius',.93,'PCM033',.86),
                ('GMShotDelay',1.15,'PCM058',1.075)):
            self.assertAlmostEqual(rules.upgrade(field,raw,code),expected)
        self.assertEqual(rules.XI_MODS[IDS['PCM108']][4],
                         dict(GMShotDelay=.7,burnTime=1.075,floodTime=1.075))

    def test_all_legendary_effects_reach_fitted_stats(self):
        from arena_fitting import _fitting_modifiers
        self.assertEqual(len(rules.LEGENDARY),20)
        for code,effects in rules.LEGENDARY.items():
            row=port_ships._unfitted(True)
            row[3][0].append(IDS[code])
            values=_fitting_modifiers(row)
            for key,value in effects.items():
                self.assertAlmostEqual(values[key],value,msg=(code,key))
        arp=next(v for v in rules.UNIQUE_MODS.values() if v[0]=='PCM115_Unique_ARPYamato')
        self.assertEqual(arp[4],
                         dict(GMIdealRadius=.75,GMRotationSpeed=.935))

    def test_all_available_hulls_and_preview_templates(self):
        import native_balance
        env=dict(vars(rules),load=lambda:None)
        exec native_balance.HOOK in env
        self.assertEqual(len(rules.UNIQUE_MODS),14)
        for key,(name,slot,template,price,effects,owners) in rules.UNIQUE_MODS.items():
            present=[h for h in owners if h in HULLS]
            if not present:
                self.assertNotIn(key,port_items.ITEMS)
                continue
            self.assertEqual(port_items.ITEMS[key]['ships'],present)
            preview=env['_balance_modernization'](key,dict(GMIdealRadius=.76,GMShotDelay=.85),present)
            self.assertEqual((preview['slot'],preview['costCR'],preview['ships']),(slot,5000000,present))
            self.assertEqual(preview['GMIdealRadius'],effects.get('GMIdealRadius',1.))
            self.assertEqual(preview['GMShotDelay'],effects.get('GMShotDelay',1.))
            self.assertFalse(any(k.startswith('xi') for k in preview))
            for h in present:
                sid=HULLS[h]
                loaded,row=fit(sid,name[:6])
                for field,value in effects.items():
                    self.assertAlmostEqual(loaded['componentFactors'][field],value)
                self.assertFalse(port_items.modernization_allowed(port_ships.SHIPS[YAMATO],slot,key))
                self.assertEqual(row[3][0][slot],key)
        for code,hull in rules.UNIQUE_VARIANTS.items():
            if hull in HULLS:
                fit(HULLS[hull],code)

    @unittest.skipUnless('PCM123' in IDS,'requires the imported ships')
    def test_consumables_match_the_local_hull(self):
        for code,kind,field,expected in (
            ('PCM112',7,'lifeTime',1.45),('PCM112',7,'workTime',2.25),
            ('PCM117',11,'reloadTime',.4),('PCM118',13,'workTime',.875),
            ('PCM121',1,'workTime',1.5)):
            sid=HULLS[rules.UNIQUE_MODS[IDS[code]][5][0]]
            before=fit(sid)[0]['consumables'][kind]
            after=fit(sid,code)[0]['consumables'][kind]
            self.assertAlmostEqual(after[field],before[field]*expected)
        for key,deltas in rules.UNIQUE_CHARGES.items():
            code=port_items.ITEMS[key]['index']
            sid=HULLS[port_items.ITEMS[key]['ships'][0]]
            before=fit(sid)[0]['consumables']
            after=fit(sid,code)[0]['consumables']
            self.assertNotEqual(before,after)
            for kind,spec in before.items():
                n=spec['numConsumables']
                delta=deltas.get(spec['consumableType'],deltas.get('*',0)) if n>0 else 0
                self.assertEqual(after[kind]['numConsumables'],n+delta)
        self.assertRaises(ValueError,fit,HULLS['PISC110_Castilla'],'PCM117')
        self.assertAlmostEqual(fit(4179506480,'PCM116')[0]['consumables'][3]['boostCoeff'],.2)

    @unittest.skipUnless('PCM119' in IDS,'requires the imported ships')
    def test_launchers_planes_and_ap_volley(self):
        tubes=fit(4179507152,'PCM110')[0]['tubes']
        self.assertAlmostEqual(tubes['ammo'][0][1],62.*1.2)
        self.assertAlmostEqual(tubes['launchers'][0]['ammo']['speed'],62.*1.2)
        for sid in (4179605296,3340744496):
            old=AirWing(sid,fit(sid)[1])
            new=AirWing(sid,fit(sid,'PCM119')[1])
            self.assertTrue(any(g['kind']=='Bomber' for g in new.groups))
            for a,b in zip(old.groups,new.groups):
                if a['kind']=='Bomber':
                    for k,f in [('damage',1.15),('arming',.85),('vitality',1.3)]:
                        self.assertAlmostEqual(b['params'][k],a['params'][k]*f)
                else:
                    self.assertEqual(a['params'],b['params'])
        ship=fit(3969824208,'PCM118')[0]
        guns=ship['guns']
        driver=Driver(ship['motion'],(-400.,0.,0.),0.,PLAYER)
        for i,kind in enumerate(guns['ammoTypes']):
            key=str(guns['ammo'][i][0])
            ammo=guns.get('shellOverrides',{}).get(key) or CATALOG['shells'][key]
            damage=ammo['alphaDamage']
            e=Effects(ArenaCodec())
            e.shells(0.,driver,(0.,0.,0.),guns,i,[0],300,modifiers={'GMDamageCoeff':1.})
            fired=e.pending[0]['boosted']
            self.assertAlmostEqual(fired['alphaDamage'],damage*(1.12 if kind=='AP' else 1.))
            self.assertEqual(ammo['alphaDamage'],damage)

    def test_learned_commander_skills_in_battle(self):
        for sid,who in ((YAMATO,4275218128),(MONTANA,4187138032)):
            normal=equipped(sid,[3,18,21])
            special=equipped(sid,[3,18,21],params=who)
            self.assertAlmostEqual(special['guns']['mainSlots'][0][3]-normal['guns']['mainSlots'][0][3],.45)
            d=Duel(ArenaCodec(),special,opponent(sid),AirWing(sid,port_ships._unfitted(True)))
            d.clock=10.
            d.gun_ready=[0.]*len(d.gun_ready)
            d.handle(32,cell('I',1-d.ammo))
            self.assertAlmostEqual(d.gun_ready[0]-d.clock,7.5 if sid==YAMATO else 3.)
            mods=d.player.modules
            engine=dict(mods.parts)[ENGINE]
            box=engine['boxes'][0]
            point=tuple((lo+hi)/2 for lo,hi in zip(box[:3],box[3:]))
            mods.contact(d.w,d.clock,dict(target=PLAYER,entry=point,damage=1,kind='penetration'))
            self.assertAlmostEqual(mods.credit[ENGINE],engine['chance'][0]*(.325 if sid==YAMATO else .55))
