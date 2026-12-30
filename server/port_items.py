# coding: utf-8
"""1219756 dock inventory, equipment and currency operations."""
import copy,json,os
from port_ships import NA_PREMIUM,SHIPS,SUPERSHIPS,REFITS
from ship_extensions import PACKAGE
from arena_balance import HIEI_MODS, KLEIN_ID, KLEIN_NAME

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'data','items.json'),'rb') as src:
    ITEMS={int(k):v for k,v in json.load(src).items()}
ITEMS.update((int(key), item) for key, item in PACKAGE.get('items', {}).items())

import sekiryu
if sekiryu.SHIP in SHIPS:
    ITEMS[sekiryu.SHIP] = dict(ITEMS[sekiryu.BASE],camo=False)
    ITEMS[sekiryu.FACTORY] = dict(ITEMS[4287798544],name=sekiryu.ABILITY,index='PXY332',hidden=True)

ITEMS[3247355696] = copy.deepcopy(ITEMS[3762206512])
ITEMS[3560912592] = copy.deepcopy(ITEMS[4276041424])
for _sid, _plan in REFITS.items():
    if _sid in ITEMS:
        raise ValueError('Conflicting refit inventory ID')
    ITEMS[_sid] = dict(ITEMS[_plan['base']])

from arena_balance import HIEI_ABILITIES, FIELD_ID, FIELD_NAME
from arena_balance import FULL_REPAIRS, FULL_NAMES
for _id,_name,_base in zip(FULL_REPAIRS,FULL_NAMES,(4291993520,4283604912)):
    ITEMS[_id]=dict(ITEMS[_base],name=_name,index=_name[:6],hidden=True)
ITEMS[FIELD_ID] = dict(ITEMS[4287798544],name=FIELD_NAME,index=FIELD_NAME[:6],hidden=True)
for _id, (_source,_label,_spec) in HIEI_ABILITIES.items():
    if _id in ITEMS:
        raise ValueError('Conflicting Hiei ability')
    ITEMS[_id] = dict(ITEMS[_source], name=_label, index=_label[:6], hidden=True)
ITEMS[KLEIN_ID] = dict(ITEMS[3957497104], name=KLEIN_NAME, index='PXY322')
from arena_balance import ARP_MODS, arp_mod_owners, MUSASHI, RED_TAKAO, RED_NAME, KONGO, SIGNATURES
ITEMS[MUSASHI] = copy.deepcopy(ITEMS[3560912592])
ITEMS[RED_TAKAO] = dict(ITEMS[3761696464],name=RED_NAME,index='PJES478',costGold=0)
ITEMS[3552491216]['camo'] = True
for _key, (_name, _slot, _, _price, _) in ARP_MODS.items():
    if _key in ITEMS:
        raise ValueError('Conflicting Hiei upgrade ID')
    ITEMS[_key] = dict(index=_name[:6], name=_name, slot=_slot, kind='Modernization',
                       costCR=_price, costGold=0, ships=arp_mod_owners(_key),
                       excludes=[], group=[], nation=[], shiptype=[], shiplevel=[])

from arena_balance import XI_MODS, UNIQUE_MODS, UNIQUE_VARIANTS
_hull_names = set(s['name'] for s in SHIPS.values())
for _key, (_name,_slot,_,_price,_,_owners) in UNIQUE_MODS.items():
    _ships = [owner for owner in _owners if owner in _hull_names]
    if _ships:
        if _key in ITEMS:
            raise ValueError('Conflicting unique upgrade ID')
        ITEMS[_key] = dict(index=_name[:6],name=_name,slot=_slot,kind='Modernization',
                           costCR=_price,costGold=0,ships=_ships,excludes=[],group=[],nation=[],
                           shiptype=[],shiplevel=[])
for _key, (_name,_slot,_,_price,_,_owners) in XI_MODS.items():
    if _key in ITEMS:
        raise ValueError('Conflicting XI upgrade ID')
    _ships = [SHIPS[s]['name'] for s in SUPERSHIPS if SHIPS[s]['index'] in _owners]
    if _ships:
        ITEMS[_key] = dict(index=_name[:6],name=_name,slot=_slot,kind='Modernization',
                           costCR=_price,costGold=0,ships=_ships,excludes=[],group=[],nation=[],
                           shiptype=[],shiplevel=[])
for _item in ITEMS.values():
    if _item.get('kind')=='Modernization':
        _variant=UNIQUE_VARIANTS.get(_item['index'])
        if _variant in _hull_names and _variant not in _item['ships']:
            _item['ships'].append(_variant)
        _item['ships'].extend(PACKAGE.get('xiUpgrades',{}).get(_item['name'],[]))
        if 'PJSA111_Sekiryu' in _item['ships'] and _item['name'] in PACKAGE.get('xiUpgrades',{}):
            _item['ships'].append(sekiryu.NAME)

def seed_ensigns(state):
    # PCEE001-003 do not exist in the 1219756 catalog. These non-hidden
    # commemorative ensigns are reusable and remain owned while displayed.
    for key,v in ITEMS.items():
        if v['kind']=='Ensign' and v['index'] in ('PCEE011','PCEE012','PCEE013'):
            state['storage'].setdefault(key,1)
    return state

def seed(state):
    seed_ensigns(state)
    for key,v in sorted(ITEMS.items()):
        if v.get('hidden'):continue
        kind=v['kind']
        if kind=='Flags' or (kind=='Camouflage' and v['index'] in ('PCEC001','PCEC002','PCEC007')):
            state['storage'].setdefault(key,20)
        if kind in ('DogTagDoll','DogTagItem') and int(v['index'][-3:])<=6 and key not in state['dogTags'][1]:
            state['dogTags'][1].append(key)

class PurchaseError(ValueError):
    """A rejected purchase with a player-facing explanation."""
    def __init__(self,code,notice):
        ValueError.__init__(self,code)
        self.code,self.notice=code,notice


def require(cond):
    if not cond:raise ValueError('Invalid equipment, currency or inventory')

def item_id(a,field,kinds):
    key=a.get(field)
    require(type(key) in (int,long) and key in ITEMS and ITEMS[key]['kind'] in kinds)
    return key

def debit(state,name,cost):
    require(0<=cost<=state['wallet'][name])
    state['wallet'][name]-=cost

def take(state,item,buy,currency):
    v=ITEMS[item]
    if v.get('freeOfCharge'):return
    if buy:
        require(currency in ('GL','CR') and v.get('canBuy',True))
        price=v['costGold' if currency=='GL' else 'costCR']
        require(price>0)
        balance='gold' if currency=='GL' else 'credits'
        if v['kind']=='Modernization' and price>state['wallet'][balance]:
            unit=u'达布隆' if currency=='GL' else u'银币'
            raise PurchaseError('not_enough_'+balance,
                u'%s不足，购买该升级品还差 %s %s。'%(unit,format(price-state['wallet'][balance],','),unit))
        debit(state,balance,price)
    else:
        require(state['storage'].get(item,0)>0)
        state['storage'][item]-=1

def give(state,item):
    if item and not ITEMS[item].get('freeOfCharge'):
        state['storage'][item]=state['storage'].get(item,0)+1

_SUPER_NAMES=frozenset(SHIPS[sid]['name'] for sid in SUPERSHIPS)

def modernization_slots(ship):
    return 8 if ship['name'] in _SUPER_NAMES or ship['name']==sekiryu.NAME else 6

def modernization_allowed(ship,slot,key):
    v=ITEMS.get(key)
    if not v or v['kind']!='Modernization' or not 0<=slot<modernization_slots(ship):
        return False
    if ship['name']==sekiryu.NAME and slot>=6:
        return key in sekiryu.balance.SEKIRYU_MODS and v['slot']==slot
    if slot<6 and slot!=v['slot']:
        return False
    if key in XI_MODS or key in UNIQUE_MODS:
        return ship['name'] in v['ships']
    if ship['name'] in tuple(KONGO.values())+('PJSB708_Hiei_Arpeggio',) and key not in HIEI_MODS and key not in SIGNATURES:
        return False
    if ship['name'] in v['excludes']:
        return False
    if ship['name'] in _SUPER_NAMES:
        return ship['name'] in PACKAGE['xiUpgrades'].get(v['name'],())
    group='premium' if ship['index'] in NA_PREMIUM else ship['group']
    return (ship['name'] in v['ships'] or
            (ship['level'] in v['shiplevel'] and ship['species'] in v['shiptype'] and
             group in v['group'] and ship.get('legacyNation',ship['nation']) in v['nation']))

def equip_mod(state,op,a,ship,slots):
    slot=a.get('slot')
    require(type(slot) in (int,long) and 0<=slot<modernization_slots(ship))
    old=slots[slot] if slot<len(slots) else 0
    if op in ('UninstallModernization','SellModernization'):
        require(old in ITEMS and ITEMS[old]['kind']=='Modernization')
        if op=='UninstallModernization':
            debit(state,'gold',25)
            give(state,old)
        else:
            state['wallet']['credits']+=(ITEMS[old]['costCR']+1500*ITEMS[old]['costGold'])//2
        slots[slot]=0
    else:
        key=item_id(a,'modernizationID',('Modernization',))
        if key in slots:
            raise PurchaseError('mod_already_installed',
                u'已拥有此升级品，已装在本舰第 %d 槽，无需重复购买。'%(slots.index(key)+1))
        if old:
            raise PurchaseError('mod_slot_occupied',
                u'本舰第 %d 槽已有其他升级品，请先拆卸或出售。'%(slot+1))
        require(modernization_allowed(ship,slot,key))
        take(state,key,op.startswith('Buy'),a.get('currency'))
        slots.extend([0]*max(0,slot+1-len(slots)))
        slots[slot]=key

def bit(mask,index,enabled):
    return mask | (1<<index) if enabled else mask & ~(1<<index)

def equip(state,op,a,sid,systems):
    ship=SHIPS[sid]
    if op in ('UninstallModernization','SellModernization','InstallModernization','BuyAndInstallModernization'):
        equip_mod(state,op,a,ship,systems[0])
        return
    if op in ('InstallEnsign','UninstallEnsign'):
        k=item_id(a,'ensignID',('Ensign',))
        require(state['storage'].get(k,0)>0)
        if op=='InstallEnsign':
            require(not systems[3])
            systems[3].append(k)
        else:
            require(k in systems[3])
            systems[3].remove(k)
        return
    cat=a.get('category')
    ability='Consumable' in op or cat=='consumables'
    idx=2 if ability else 1
    system=systems[idx]=list(systems[idx])
    items,mask=system[:2]
    count=1 if ability else 2
    width=len(ship['abilities']) if ability else len(items)
    if op in ('SetShipAutoPurchasing','SetShipAutoRecharging'):
        require(cat in ('flags','camouflage','consumables') and a.get('enabled') in (0,1))
        pos=int(cat=='camouflage')+(count+width if op=='SetShipAutoRecharging' else 0)
        system[1]=bit(mask,pos,a['enabled'])
        return
    if op in ('SetConsumableAutorecharging','SetFlagsAutorecharging','SetCamouflageAutorecharging'):
        if op=='SetConsumableAutorecharging':
            key=item_id(a,'consumableID',('Ability',))
        elif op=='SetFlagsAutorecharging':
            key=item_id(a,'flagsID',('Flags',))
        else:
            key=item_id(a,'camouflageID',('Camouflage','Permoflage','Skin'))
        require(key in items and a.get('currency') in ('GL','CR'))
        system[1]=bit(mask,count+items.index(key),a['currency']=='GL')
        return
    if op in ('InstallDefaultConsumable','InstallConsumable','BuyAndInstallConsumable'):
        pos=a.get('slot')
        require(type(pos) in (int,long) and 0<=pos<width and ship['abilities'][pos])
        key=(ship['abilities'][pos][0] if op=='InstallDefaultConsumable' else
             item_id(a,'consumableID',('Ability',)))
        require(key in ship['abilities'][pos])
        while len(items)<=pos:
            options=ship['abilities'][len(items)]
            items.append(options[0] if options else 0)
        if key==items[pos]:
            return
        take(state,key,op.startswith('Buy'),a.get('currency'))
        give(state,items[pos])
        items[pos]=key
        return
    camo=next((i for i in items if ITEMS[i]['kind'] in ('Camouflage','Permoflage','Skin')),None)
    if op=='SwitchCamouflageColor':
        require(camo and a.get('camouflageID')==camo and a.get('value') in (0,1))
        colors=dict(system[2])
        colors[camo]=a['value']
        system[2]=sorted(colors.items())
        return
    if op=='BuyPermoflage':
        key=item_id(a,'permoflageID',('Permoflage','Skin'))
        require(key in ship['permoflages'] and not state['hold'].get(sid,{}).get(key))
        take(state,key,True,a.get('currency'))
        state['hold'].setdefault(sid,{})[key]=1
        return
    gold=[k for i,k in enumerate(items) if mask & (4<<i)]
    if op in ('UninstallCamouflage','UninstallFlags'):
        key=camo if op=='UninstallCamouflage' else item_id(a,'flagsID',('Flags',))
        require(key and key in items)
        if ITEMS[key]['kind'] not in ('Permoflage','Skin'):give(state,key)
        items.remove(key)
    elif op in ('InstallFlags','BuyAndInstallFlags','InstallCamouflage','BuyAndInstallCamouflage','InstallPermoflage'):
        kind=op.split('Install')[-1]
        kinds=('Permoflage','Skin') if kind=='Permoflage' else (kind,)
        key=item_id(a,kind[0].lower()+kind[1:]+'ID',kinds)
        require(key not in items)
        if kind=='Flags':
            require(len(items)-int(bool(camo))<ITEMS[sid]['maxFlags'])
        else:
            require(not camo and ITEMS[sid]['camo'])
        if kind=='Permoflage':
            require(key in ship['permoflages'] and state['hold'].get(sid,{}).get(key))
        else:take(state,key,op.startswith('Buy'),a.get('currency'))
        items.append(key)
    else:raise ValueError('Unknown equipment action')
    system[1]=(mask&3)|((mask>>(width+2))<<(len(items)+2))|sum(4<<i for i,k in enumerate(items) if k in gold)

PREMIUM_PRICES = {1:250,3:650,7:1250,30:2500,180:13500,360:24000}
# Local catalog keys do not overlap ship IDs or armory bundles.
PREMIUM_OFFERS = {9000+days:days for days in PREMIUM_PRICES}


def buy_premium(state, days, naval=True):
    require(type(days) in (int,long) and days in PREMIUM_PRICES)
    key = 'wowsPremiumLeft' if naval else 'premiumLeft'
    duration = state['wallet'][key] + days*86400
    require(duration <= 0x7fffffff)
    debit(state,'gold',PREMIUM_PRICES[days])
    state['wallet'][key] = duration


def apply(state,op,a):
    if op=='SaveDogTag':
        doll=a['dollID']
        unlocked=state['dogTags'][1]
        require(doll in unlocked and ITEMS[doll]['kind']=='DogTagDoll')
        slots={}
        for k in a['slots']:
            require(k in unlocked and ITEMS[k]['kind']=='DogTagItem')
            slots[ITEMS[k]['itemType']]=k
        state['dogTags']=({'dollID':doll,'slots':slots},unlocked)
    elif op in ('ExchangeMoney','TransferEliteExperience','TransferExperience'):
        n=a['GL']
        require(type(n) in (int,long) and n>0)
        debit(state,'gold',n)
        if op=='ExchangeMoney':state['wallet']['credits']+=n*1500
        else:
            left=n*25
            if op=='TransferEliteExperience':debit(state,'eliteXP',left)
            else:
                for sid in a['shipIDs']:
                    pos=[s for s,_ in state['ships']].index(sid)
                    ship=dict(state['ships'])[sid]
                    spent=min(left,ship[1])
                    state['ships'][pos]=(sid,(ship[0],ship[1]-spent,ship[2],ship[3]))
                    left-=spent
                require(not left)
            state['wallet']['freeXP']+=n*25
    elif op in ('BuyPremiumAccount','BuyWOWSPremiumAccount'):
        days=int(str(a['type']).split('_')[-1])
        buy_premium(state,days,op=='BuyWOWSPremiumAccount')
    elif 'shipID' in a:
        sid=item_id(a,'shipID',('Ship',))
        ship=dict(state['ships']).get(sid)
        require(ship and ship[0] and sid not in state['locked'] and sid not in state['battleLocked'])
        # A failed request must not append placeholder slots or convert tuple
        # dumps into lists in the caller's state. Commit only validated slots.
        systems=copy.deepcopy(ship[3])
        equip(state,op,a,sid,systems)
        ship[3][:]=systems
    else:return False
    return True
