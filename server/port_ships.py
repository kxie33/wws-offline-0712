"""Native 1219756 research, purchases, fitted modules and ship sales."""
import json
import os
import struct
import ship_market
from arena_balance import NA_PREMIUM, premium_gold
from ship_extensions import PACKAGE, BATTLE_UNITS

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'ships.json'), 'rb') as f:
    SHIPS = {int(k): v for k, v in json.load(f).items()}
SHIPS.update((int(sid), ship) for sid, ship in PACKAGE.get('port', {}).items())

import copy
import sekiryu
if sekiryu.BASE in SHIPS:
    if sekiryu.SHIP in SHIPS:
        raise ValueError('ARP Sekiryu already registered')
    carrier = SHIPS[sekiryu.SHIP] = copy.deepcopy(SHIPS[sekiryu.BASE])
    carrier.update(name=sekiryu.NAME,index='PJSA711',group='special',costCR=0,costGold=0,costXP=0,permoflages=[])
    carrier['abilities'][1] = [sekiryu.balance.KLEIN_ID]
    carrier['abilities'][2] = [sekiryu.FACTORY]

SIEGFRIED_E = 3247355696
if SIEGFRIED_E in SHIPS:
    raise ValueError('Event cruiser ID collision')
SHIPS[SIEGFRIED_E] = copy.deepcopy(SHIPS[3762206512])
SHIPS[SIEGFRIED_E].update(name='PGSC999_Siegfried_E',index='PGSC999',level=11,
                          group='retired',costGold=0,costCR=0,costXP=0)
ARP_YAMATO = 3560912592
if ARP_YAMATO in SHIPS:
    raise ValueError('ARP Yamato already registered')
SHIPS[ARP_YAMATO] = copy.deepcopy(SHIPS[4276041424])
SHIPS[ARP_YAMATO].update(name='PJSB700_ARP_Yamato', index='PJSB700', group='special',
                        costGold=0, costCR=0, costXP=0, permoflages=[4168642480])

SUPERSHIPS = {int(sid): row for sid, row in PACKAGE.get('superShips', {}).items()}
HIEI = 3552523984
from arena_balance import KLEIN_ID as HIEI_SHIELD
from arena_balance import NANO, NANO_PREMIUM, HIEI_RADAR
from arena_balance import REBUILD, REBUILD_PREMIUM
SHIPS[HIEI]['abilities'][1] = [REBUILD, REBUILD_PREMIUM]
SHIPS[HIEI]['level'] = 8
from arena_balance import MAYA, MAYA_DEFENSE
SHIPS[MAYA]['abilities'][1][0] = MAYA_DEFENSE
ARP_FIGHTERS = {}
SHIPS[HIEI]['costGold'] = 50000
SHIPS[3761190608].update(group='special',costGold=50000,costXP=0)
for _arp in (3552491216,3542005456):
    SHIPS[_arp]['costGold'] = 0
    SHIPS[_arp]['level'] = 9
    ARP_FIGHTERS[_arp] = tuple(SHIPS[_arp]['abilities'][2])
    SHIPS[_arp]['abilities'][2] = [HIEI_RADAR]
    SHIPS[_arp]['abilities'][4] = [HIEI_SHIELD]
    SHIPS[_arp]['abilities'][3] = [REBUILD,REBUILD_PREMIUM]
SHIPS[HIEI]['abilities'][0] = [NANO,NANO_PREMIUM]
SHIPS[HIEI]['abilities'][2] = [HIEI_RADAR]
SHIPS[HIEI]['abilities'][3] = [HIEI_SHIELD]
from arena_balance import FULL_REPAIRS
YAMATO_OLD = SHIPS[ARP_YAMATO]['abilities']
SHIPS[ARP_YAMATO]['abilities'] = [[NANO,NANO_PREMIUM],list(FULL_REPAIRS),
                                  [HIEI_RADAR],[HIEI_SHIELD],[]]

def yamato_abilities(ids):
    result = list(ids)
    for slot, key in enumerate(ids[:3]):
        if slot==1 and key in (REBUILD,REBUILD_PREMIUM):
            result[slot]=FULL_REPAIRS[int(key==REBUILD_PREMIUM)]
        elif key in YAMATO_OLD[slot]:
            options = SHIPS[ARP_YAMATO]['abilities'][slot]
            result[slot] = options[int(slot<2 and key!=YAMATO_OLD[slot][0])]
    return result

MAYA_SHIP = 3542005456
ARP_CREWS = {ARP_YAMATO: {'id': 3855787728}, MAYA_SHIP: {'id': 3857884880}, 3552523984: {'id': 4283606736}, 3552491216: {'id': 4278363856}}
# Verified against the two local client versions by tools/arp_roster.py.
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'arp-roster.json'), 'rb') as f:
    ARP_ROSTER = {int(sid): pair for sid,pair in json.load(f).items()}
for _sid,_pair in ARP_ROSTER.items():
    if _sid in ARP_CREWS or SHIPS[_sid]['name'] != _pair['name'] or SHIPS[_sid]['permoflages']:
        raise ValueError('ARP roster mismatch: %s' % _sid)
    ARP_CREWS[_sid] = {'id': _pair['captain']}
from arena_balance import KONGO, kongo_gold, MYOKO, MUSASHI, MUSASHI_NAME, MUSASHI_CAPTAIN, RED_TAKAO
if MUSASHI in SHIPS:
    raise ValueError('Musashi ID collision')
SHIPS[MUSASHI] = copy.deepcopy(SHIPS[ARP_YAMATO])
SHIPS[MUSASHI].update(name=MUSASHI_NAME,index='PJSB701')
ARP_CREWS[MUSASHI] = {'id': MUSASHI_CAPTAIN}
if sekiryu.SHIP in SHIPS:
    ARP_CREWS[sekiryu.SHIP] = {'id':sekiryu.balance.SEKIRYU_CREWS[0]}
SHIPS[3552491216]['permoflages'] = [RED_TAKAO]
for _sid in KONGO:
    SHIPS[_sid].update(level=8,costGold=kongo_gold(_sid),abilities=copy.deepcopy(SHIPS[HIEI]['abilities']))
SHIPS[3555669712]['abilities'][4] = [4287798544]
from arena_balance import FIELD_ID, HARUNA
SHIPS[HARUNA]['abilities'][4] = [FIELD_ID]
for _sid in MYOKO:
    ARP_FIGHTERS[_sid] = tuple(SHIPS[_sid]['abilities'][2])
    SHIPS[_sid].update(level=8,costGold=35000,abilities=copy.deepcopy(SHIPS[3552491216]['abilities']))
AZUR_CREWS = {int(sid): row for sid, row in PACKAGE.get('azurCrews', {}).items()}


def _connect_native_superships():
    # Register after ARP variants have inherited the original stock modules.
    from arena_balance import NATIVE_XI_LINKS
    for parent, hull, child in NATIVE_XI_LINKS:
        spec = SUPERSHIPS.get(child)
        if not spec:
            continue
        if spec['predecessor'] != parent or spec.get('prerequisiteModules') != [hull]:
            raise ValueError('Unexpected XI research path for %s' % child)
        targets = SHIPS[parent]['modules'][str(hull)]['nextShips']
        if child not in targets:
            targets.append(child)


def _native_research():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'native-research.json')
    if not os.path.isfile(path):
        _connect_native_superships()
        return {}
    with open(path,'rb') as stream:
        routes = {int(k):v for k,v in json.load(stream).items()}
    # Project the whole line before checking parent nations. The original
    # package still describes the stock 1219756 crew and equipment pools.
    expected = {
        'Pan_America': ({'PVSB018','PVSB019','PVSB010','PVSD010'}
                        | {'PVSD0%d'%i for i in range(13,20)}),
        'Spain': {'PSSC%d'%i for i in range(101,111)},
        'Netherlands': {'PHSC%d'%i for i in range(101,111)} | {'PHSC018','PHSC019','PHSC010'},
        'Europe': ({'PWSC101'} | {'PWSD%d'%i for i in range(102,112)}
                   | {'PWSD%d'%i for i in range(205,211)}
                   | {'PWSB0%d'%i for i in (14,15,16,17,18,19,10)}),
    }
    for nation,codes in expected.items():
        group = {sid:r for sid,r in routes.items() if r.get('nation')==nation}
        if not group:
            continue
        if (len(group)!=len(codes) or {r['code'] for r in group.values()}!=codes
                or any(r.get('region')!=nation for r in group.values())):
            raise ValueError('Incomplete research nation: '+nation)
        for sid,row in group.items():
            legacy = {'Spain':'Italy', 'Pan_America':'USA'}.get(nation,'Germany')
            if nation=='Europe' and row['code'].startswith('PWSD'):
                legacy = 'Poland'
            if SHIPS[sid]['nation']!=legacy:
                raise ValueError('Unexpected crew nation for '+row['code'])
            SHIPS[sid] = dict(SHIPS[sid],nation=nation,legacyNation=legacy)
    # Register upgrade nodes before attaching any outgoing research edges.
    # The supplemental package remains a catalog of the original battle rigs.
    known = {key for ship in SHIPS.values() for key in ship['modules']}
    for sid,row in routes.items():
        additions = row.get('upgrades')
        if not additions:
            continue
        ship = SHIPS[sid]
        modules = copy.deepcopy(ship['modules'])
        for key,unit in additions.items():
            stock = modules.get(str(unit['prev']))
            if (key in known or key!=str(int(key)) or not stock or stock['prev']
                    or stock['type']!=unit['type'] or unit['type'] not in ('_Hull','_Suo','_Torpedoes','_Artillery')
                    or unit['costCR']<=0 or unit['costXP']<=0):
                raise ValueError('Invalid imported module %s on %s' % (key,sid))
            modules[key] = unit
            known.add(key)
        SHIPS[sid] = dict(ship,modules=modules)
    for sid,row in routes.items():
        ship = SHIPS[sid]
        parent,mid = row['parent'],row['module']
        if (str(sid) not in PACKAGE['port'] or ship['name']!=row['name']
                or bool(parent)!=(ship['level']!=1) or row['xp']<0 or row['credits']<0):
            raise ValueError('Inconsistent native research route for %s' % sid)
        if parent:
            origin = SHIPS[parent]
            # The European tree uses two legacy commander pools. Only its two
            # documented branch crossings may link different 1219756 nations.
            european = (row.get('region')=='Europe' and routes.get(parent,{}).get('region')=='Europe'
                        and (routes[parent]['code'],row['code']) in
                        (('PWSC101','PWSD102'),('PWSD104','PWSB014')))
            if (not row['xp'] or (origin['nation']!=ship['nation'] and not european)
                    or (parent not in routes and origin['group'] not in ('start','upgradeable'))):
                raise ValueError('Invalid research parent for %s' % sid)
            targets = origin['modules'][str(mid)]['nextShips']
            if sid not in targets:
                targets.append(sid)
        if sid in SUPERSHIPS:
            SUPERSHIPS[sid] = dict(SUPERSHIPS[sid],predecessor=parent,prerequisiteModules=[mid])
        if row.get('keepShop') and ship['group']=='special':
            # Preserve the original bundle price separately from research and resale.
            ship['shopGold'] = ship['costGold']
        ship.update(group='upgradeable' if parent else 'start',costXP=row['xp'],
                    costCR=row['credits'],costGold=0)
    return routes


NATIVE_RESEARCH = _native_research()

ROOT_GROUPS = ('start', 'upgradeableExclusive')
TREE_GROUPS = ROOT_GROUPS + ('upgradeable',)
RESEARCH = ('ExploreRootShip', 'ExploreShip', 'ExploreShipWOFreeXP')
MODULE_RESEARCH = ('ExploreUserComponent', 'ExploreUserComponentWOFreeXP')
INSTALL = ('InstallUserComponent', 'BuyAndInstallUserComponent')
SELL = ('SellShip', 'FullSellShip')
SLOT_COST = 300

# Resolve the local, playable roster once. All purchase paths use the same split.
ARMORY_SHIPS = ship_market.resolve(SHIPS)
ARMORY_NAMES = frozenset(SHIPS[sid]['name'] for sid, currency in ARMORY_SHIPS.values())
import refit_yard
REFITS = refit_yard.register(SHIPS)


def _stock(ship):
    return {m['type']: int(mid) for mid, m in ship['modules'].items() if not m['prev']}


# A few imports replaced their stock units in the client only. Keep saved
# fittings in server IDs and translate at the dock and battle boundaries.
_CLIENT_STOCK = {}
_SERVER_STOCK = {}
for _sid, _units in BATTLE_UNITS.items():
    if NATIVE_RESEARCH.get(_sid, {}).get('upgrades'):
        _base = _stock(SHIPS[_sid])
        _SERVER_STOCK[_sid] = {mid:_base[kind] for kind,mid in _units.items()}
        _CLIENT_STOCK.update((_base[kind],mid) for kind,mid in _units.items())


def client_storage(storage):
    return {_CLIENT_STOCK.get(mid,mid):count for mid,count in storage.items()}


def client_units(sid, fitted):
    if sid not in BATTLE_UNITS:
        return fitted
    units = dict(BATTLE_UNITS[sid])
    for kind,mid in fitted.items():
        if str(mid) in NATIVE_RESEARCH.get(sid,{}).get('upgrades',{}):
            units[kind] = mid
    return units


def client_ship(sid, data):
    if not data[2] or sid not in _SERVER_STOCK:
        return data
    units = client_units(sid, _installed(SHIPS[sid],data[2]))
    packed = struct.pack('<%dI' % len(units), *sorted(units.values()))
    return (data[0],data[1],packed,data[3])


def seed(state):
    # ExploringAndStorage treats a key with count zero as researched.
    for sid, data in state['ships']:
        for mid in _stock(SHIPS[sid]).values():
            state['storage'].setdefault(mid, 0)
    return state


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _number(args, key):
    value = args.get(key)
    _require(type(value) in (int, long) and 0 < value <= 0xffffffff, 'Invalid ' + key)
    return value


def _replace(state, sid, data):
    for index, (existing, _) in enumerate(state['ships']):
        if existing == sid:
            state['ships'][index] = (sid, data)
            return
    state['ships'].append((sid, data))


def _unfitted(owned=False, xp=0):
    return (owned, xp, '', [[], ([], 0, []), ([], 0), []])


def unlock_branch(state, sid):
    """Unlock a tree ship and its incoming path without buying ships or modules."""
    if SHIPS[sid]['group'] not in TREE_GROUPS:
        raise ValueError('Not a technology tree ship')
    incoming = {}
    for parent, ship in SHIPS.iteritems():
        if ship['group'] not in TREE_GROUPS:
            continue
        for mid, module in ship['modules'].iteritems():
            for next_ship in module['nextShips']:
                incoming.setdefault(next_ship, []).append((not module['prev'],parent,int(mid)))
    known = dict(state['ships'])
    storage = state['storage']

    def unlock(target, visiting):
        ship = SHIPS[target]
        if target in visiting:
            raise ValueError('Cycle in technology tree')
        if target in SUPERSHIPS:
            parent = SUPERSHIPS[target]['predecessor']
            if parent:
                unlock(parent, visiting | {target})
                for mid in SUPERSHIPS[target].get('prerequisiteModules', []):
                    for ancestor in _chain(SHIPS[parent]['modules'], mid):
                        storage.setdefault(ancestor, 0)
        elif ship['group'] not in ROOT_GROUPS:
            options = incoming.get(target, ())
            detached = False
            if not options and str(target) in PACKAGE.get('port', {}):
                from port_tech_tree import editor_parents, EXTRA_RTS
                detached = target in EXTRA_RTS
                options = editor_parents(target)
            if not options and not detached:
                raise ValueError('Missing technology tree branch')
            if options:
                _,parent,mid = max(options, key=lambda row: (row[1] in known, row[0], -row[1], -row[2]))
                unlock(parent, visiting | {target})
                for ancestor in _chain(SHIPS[parent]['modules'], mid):
                    storage.setdefault(ancestor, 0)
        if target not in known:
            known[target] = row = _unfitted()
            state['ships'].append((target, row))
        for mid in _stock(ship).values():
            storage.setdefault(mid, 0)

    unlock(sid, set())


def seed_premium(state):
    """Expose the NA client premium tree as researched without granting ownership."""
    known = dict(state['ships'])
    for sid, ship in sorted(SHIPS.items()):
        if ship['index'] not in NA_PREMIUM or ship['group'] != 'special':
            continue
        if sid not in known:
            state['ships'].append((sid, _unfitted()))
        for mid in _stock(ship).values():
            state['storage'].setdefault(mid, 0)
    return state


ARP_TAKAO = 3552491216
ARP_HIEI = 3552523984
ARP_FINISHLESS = ((sekiryu.SHIP,) if sekiryu.SHIP in SHIPS else ()) + (ARP_TAKAO, ARP_HIEI) + tuple(sorted(ARP_ROSTER))
ARP_SHOP_NAMES = frozenset(SHIPS[sid]['name'] for sid in ARP_FINISHLESS)


def shop_price(ship):
    if ship['name'] in ARMORY_NAMES:
        return 0
    if ship['name'] in ARP_SHOP_NAMES or ship.get('refitBase'):
        return ship['costGold']
    if ship['group']=='special' and ship['costGold'] > 0:
        return premium_gold(ship['level'], ship['species'])
    # Keep research shortcuts independent of the premium ship rate.
    return ship.get('shopGold',0)


def shop_eligible(ship):
    return bool(ship and shop_price(ship)>0)


def buy_special(state, sid):
    """Purchase a catalog special ship from the local shop or NA premium tree."""
    _require(type(sid) in (int, long), 'Invalid ship ID')
    ship = SHIPS.get(sid)
    _require(shop_eligible(ship),
             'Not a purchasable special ship')
    _require(state['slots'] > 0, 'No free ship slot')
    price = shop_price(ship)
    _require(state['wallet']['gold'] >= price, 'Insufficient gold')
    # In this build the native finish is first, except HSF Harekaze where
    # PJES508 is second. Permanent finishes are held separately per ship.
    camo = None if sid in ARP_FINISHLESS else ship['permoflages'][1 if ship['index'] == 'PJSD708' else 0]
    grant_bundle_ship(state, sid, camo)
    if sid in ARP_CREWS:
        import port_crew
        port_crew.deliver_arp(state, sid)
    if sid in AZUR_CREWS:
        import port_crew
        port_crew.deliver_azur(state, sid)
    state['wallet']['gold'] -= price
    state['slots'] -= 1
    return True


def grant_bundle_ship(state, sid, camo):
    """Deliver the ship and its finish. The caller accounts for cost and berth."""
    ship = SHIPS.get(sid)
    _require(ship and (camo in ship['permoflages'] or (sid in ARP_FINISHLESS and camo is None)), 'Invalid ship finish')
    old = dict(state['ships']).get(sid)
    _require(not old or not old[0], 'Ship already owned')
    _require(sid not in state.get('locked', {}) and sid not in state.get('battleLocked', {})
             and sid not in state.get('rents', {}), 'Ship locked or rented')
    data = _unfitted(True, old[1] if old else 0)
    if camo is not None:
        data[3][1][0].append(camo)
        state.setdefault('hold', {}).setdefault(sid, {})[camo] = 1
    for key, module in ship['modules'].items():
        if key in NATIVE_RESEARCH.get(sid, {}).get('upgrades', {}):
            continue  # A shop shortcut to a research ship still starts stock.
        mid = int(key)
        # Free alternate configurations are included with a special ship.
        state['storage'][mid] = max(state['storage'].get(mid, 0), int(bool(module['prev'])))
    _replace(state, sid, data)


def _pay_xp(state, sid, xp, free):
    wallet = state['wallet']
    source = dict(state['ships']).get(sid)
    use = min(source[1], xp) if source else 0
    deficit = xp - use
    _require(not deficit or free and deficit <= wallet['freeXP'], 'Insufficient XP')
    if use:
        _replace(state, sid, (source[0], source[1] - use, source[2], source[3]))
    wallet['freeXP'] -= deficit


def _explore(state, op, args, sid, ship):
    prev = None
    if op == 'ExploreRootShip':
        _require(ship['group'] in ROOT_GROUPS, 'Not a root ship')
    else:
        prev = _number(args, 'prevShipID')
        _require(prev in dict(state['ships']), 'Previous ship not researched')
        _require(any(sid in module['nextShips'] and
                     (not module['prev'] or int(key) in state['storage'])
                     for key, module in SHIPS[prev]['modules'].items()),
                 'Missing research path or prerequisite module')
    complete_research(state, sid, prev, ship['costXP'], not op.endswith('WOFreeXP'))


def complete_research(state, sid, previous, xp, free):
    _require(sid not in dict(state['ships']), 'Ship already researched')
    _pay_xp(state, previous, xp, free)
    _replace(state, sid, _unfitted())
    for mid in _stock(SHIPS[sid]).values():
        state['storage'].setdefault(mid, 0)


def purchase(state, sid, credits):
    import port_clan
    ship = SHIPS[sid]
    data = dict(state['ships']).get(sid)
    _require(data and not data[0], 'Ship already owned or unresearched')
    _require(sid not in state.get('locked', {}) and sid not in state.get('battleLocked', {}),
             'Ship locked')
    _require(state['slots'] > 0, 'No free ship slot')
    price = port_clan.purchase_cost(state, ship['level'], credits)
    _require(0 <= price <= state['wallet']['credits'], 'Insufficient credits')
    state['wallet']['credits'] -= price
    state['slots'] -= 1
    _replace(state, sid, _unfitted(True, data[1]))


def _installed(ship, packed):
    config = _stock(ship)
    _require(len(packed) % 4 == 0, 'Invalid fitted module data')
    for mid in struct.unpack('<%dI' % (len(packed) // 4), packed):
        module = ship['modules'].get(str(mid))
        _require(module, 'Fitted module absent from this ship')
        config[module['type']] = mid
    return config


def _chain(modules, mid):
    while mid:
        yield mid
        mid = modules[str(mid)]['prev']


def _fit(ship, current, mid):
    """Fit required earlier branches and remove upgrades invalidated by a downgrade."""
    modules = ship['modules']
    result = current.copy()
    requested = modules[str(mid)]['type']
    result[requested] = mid
    for ancestor in _chain(modules, mid):
        kind = modules[str(ancestor)]['type']
        if ancestor not in _chain(modules, result[kind]):
            result[kind] = ancestor
    stock = _stock(ship)
    for kind, fitted in list(result.items()):
        for ancestor in _chain(modules, fitted):
            needed = modules[str(ancestor)]['type']
            if ancestor not in _chain(modules, result[needed]):
                result[kind] = stock[kind]
                break
    return result


def _module(state, op, args, sid, ship, data):
    mid = _number(args, 'ucID')
    mid = _SERVER_STOCK.get(sid,{}).get(mid,mid)
    module = ship['modules'].get(str(mid))
    _require(module, 'Module not available on this ship')
    storage = state['storage']
    if op in MODULE_RESEARCH:
        prev = module['prev']
        # The old dock can include a free base module again in a research batch.
        if not prev and not module['costXP'] and mid in storage:
            return
        _require(mid not in storage, 'Module already researched')
        if prev:
            _require(not ship['modules'][str(prev)]['prev'] or prev in storage, 'Missing earlier module')
        _pay_xp(state, sid, module['costXP'], not op.endswith('WOFreeXP'))
        storage[mid] = 0
        return
    _require(data[0], 'Ship not owned')
    current = _installed(ship, data[2])
    _require(mid not in current.values(), 'Module already fitted')
    fitted = _fit(ship, current, mid)
    changes = storage.copy()
    price = 0
    for kind, new_id in fitted.items():
        old_id = current[kind]
        if old_id == new_id:
            continue
        item = ship['modules'][str(new_id)]
        _require(not item['prev'] or new_id in storage, 'Module not researched')
        if changes.get(new_id, 0):
            changes[new_id] -= 1
        else:
            _require(op == 'BuyAndInstallUserComponent', 'Module not in storage')
            price += item['costCR']
        changes[old_id] = changes.get(old_id, 0) + 1
    _require(price <= state['wallet']['credits'], 'Insufficient credits')
    state['wallet']['credits'] -= price
    storage.update(changes)
    packed = struct.pack('<%dI' % len(fitted), *sorted(fitted.values()))
    _replace(state, sid, (True, data[1], packed, data[3]))


def _sell(state, op, sid, ship, data):
    remaining = [key for key, row in state['ships'] if key != sid and row[0]]
    _require(data[0] and remaining, 'Cannot sell last ship or unowned ship')
    _require(sid not in state['crews'][2][0].values(), 'Crew still assigned')
    _require(sid not in state.get('rents', {}), 'Cannot sell rented ship')
    installed = _installed(ship, data[2])
    storage = state['storage'].copy()
    base = ship['costCR'] + 1500 * ship['costGold']
    # Stock components belong to the hull. Unfitted stock is consumed on sale.
    for kind, mid in _stock(ship).items():
        fitted = installed[kind]
        if fitted != mid:
            if storage.get(mid, 0):
                storage[mid] -= 1
            else:
                base -= ship['modules'][str(mid)]['costCR']
            storage[fitted] = storage.get(fitted, 0) + 1
    upgrades = 0
    if op == 'FullSellShip':
        for key, module in ship['modules'].items():
            mid = int(key)
            if module['prev'] and storage.get(mid, 0):
                upgrades += module['costCR']
                storage[mid] -= 1
    mods = [mid for mid in data[3][0] if mid]
    mod_cost = 0
    if mods:
        from port_items import ITEMS
        for mid in mods:
            _require(mid in ITEMS, 'Unknown modernization')
            mod_cost += max(0, ITEMS[mid]['costCR']) + 1500 * max(0, ITEMS[mid]['costGold'])
    state['wallet']['credits'] += max(0, base) // 2 + upgrades // 2 + mod_cost // 2
    state['storage'].update(storage)
    _replace(state, sid, _unfitted(False, data[1]))
    state['slots'] += 1
    if state['activeShip'] == sid:
        state['activeShip'] = remaining[0]


def apply(state, op, args):
    if op == 'BuySlot':
        _require(state['wallet']['gold'] >= SLOT_COST, 'Insufficient gold')
        state['wallet']['gold'] -= SLOT_COST
        state['slots'] += 1
        return True
    if op not in RESEARCH + MODULE_RESEARCH + INSTALL + SELL + ('BuyShip',):
        return False
    sid = _number(args, 'shipID')
    ship = SHIPS.get(sid)
    _require(ship and ship['group'] in TREE_GROUPS + ('special',), 'Unsupported ship')
    data = dict(state['ships']).get(sid)
    if ship['group'] == 'special':
        if op == 'BuyShip':
            _require(ship['index'] in NA_PREMIUM, 'Ship available in local shop only')
            return buy_special(state, sid)
        _require(op not in RESEARCH and data and data[0], 'Special ship not owned')
    if op in RESEARCH:
        _require(not data, 'Ship already researched')
        _explore(state, op, args, sid, ship)
        return True
    _require(data, 'Ship not researched')
    _require(sid not in state.get('locked', {}) and sid not in state.get('battleLocked', {}),
             'Ship locked')
    if op == 'BuyShip':
        purchase(state, sid, ship['costCR'])
    elif op in SELL:
        _sell(state, op, sid, ship, data)
    else:
        _module(state, op, args, sid, ship, data)
    return True
