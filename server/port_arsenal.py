# coding: utf-8
"""Localized 1219756 PCOB bundles. Only the caller persists successful redemptions."""
import copy
import gettext
import os
import re
import port_crew
import port_items
import port_ships
import ship_market

ALASKA_OFFER = 220
ALASKA_SHIP = 3760109552
ALASKA_FINISH = 4180176816
ALASKA_FREE_XP = ship_market.FREE_XP[9]

PRICES = {ALASKA_OFFER: ('freeXP', ALASKA_FREE_XP)}
PRICES.update({i: ('steel', 3000) for i in (101, 102, 103)})
PRICES.update({i: ('coal', 12000) for i in range(104, 115) if i != 109})
PRICES.update({i: ('coal', 3000) for i in range(3, 9)})
PRICES.update({i: ('coal', 17000) for i in range(401, 408)})
PRICES.update({i: ('coal', 1200) for i in range(501, 518)})

_SHIPS = {
    201: ('PASC707', 'PAEP408'), 202: ('PASD709', 'PAEP509'),
    203: ('PASC710', 'PCEP120'), 204: ('PRSB505', 'PCEP103'),
    205: ('PFSD506', 'PCEP107'), 206: ('PJSC004', 'PCEP103'),
    208: ('PBSD503', 'PCEP103'),
    209: ('PRSC510', 'PREP412'), 210: ('PFSB518', 'PCEP109'),
    211: ('PFSB510', 'PCEP120'), 212: ('PASC503', 'PCEP103'),
}
# The three "special editions" match the anniversary forAll variants:
# +50% ship XP, -10% service cost, no extra commander XP. PCOB109 is absent.
_SKINS = {
    101: ('PASC707', 'PAEP907'), 102: ('PASD709', 'PAEP909'),
    103: ('PRSC510', 'PRES420'), 104: ('PGSB002', 'PGEP307'),
    105: ('PGSB002', 'PGEP306'), 106: ('PGSB002', 'PGES338'),
    107: ('PGSB507', 'PGEP510'), 108: ('PGSB507', 'PGEP509'),
    110: ('PFSB508', 'PFEP401'), 111: ('PFSB508', 'PFES338'),
    112: ('PFSB508', 'PFES328'), 113: ('PJSC038', 'PJEP442'),
    114: ('PJSC038', 'PJEP440'),
}
_STACKS = (
    (3, 'Camouflage', 'PCEC', (15, 45, 43, 26, 35, 25)),
    (401, 'Modernization', 'PCM', (42, 41, 40, 39, 38, 37, 36)),
    (501, 'Flags', 'PCEF', (8, 7, 9, 10, 14, 6, 5, 16, 17, 18, 19, 12, 1, 13, 3, 11, 15)),
)


def _clean(value):
    if isinstance(value, str):
        value = value.decode('utf-8')
    value = re.sub(u'<[^>]+>', u'', value)
    value = re.sub(u'(?m)^#{1,6} +', u'', value)
    return re.sub(u'\n{3,}', u'\n\n', value.replace(u'---', u'')).strip()


def _catalog():
    root = os.path.dirname(os.path.abspath(__file__.decode('mbcs' if os.name=='nt' else 'utf-8') if isinstance(__file__,bytes) else __file__))
    path = os.path.join(root, 'client/bin/1219756/res/texts/zh_cn/LC_MESSAGES/global.mo')
    with open(path, 'rb') as f:
        texts = gettext.GNUTranslations(f)._catalog
    # 210 and 211 have zero-padded SHIPBUNDLE suffixes in this build.
    keys = {int(k[24:27]): k for k in texts
            if isinstance(k, basestring) and re.match(r'^IDS_METASHOP_BUNDLE_PCOB[0-9]{3}_[A-Z]+[0-9]+$', k)}
    ships = {row['index']: key for key, row in port_ships.SHIPS.items()}
    items = {row['index']: key for key, row in port_items.ITEMS.items() if 'index' in row}
    stacks = {start + offset: (kind, prefix + '%03d' % number)
              for start, kind, prefix, indices in _STACKS
              for offset, number in enumerate(indices)}
    rows, finishes = {}, {}
    for number in sorted(set(PRICES) | set(_SHIPS)):
        if number == ALASKA_OFFER:
            # The ship and finish already ship in 1219756. Its release offer
            # belongs to 0.8.1 and has no 1219756 PCOB text record.
            if ALASKA_FINISH not in port_ships.SHIPS[ALASKA_SHIP]['permoflages']:
                raise ValueError('Invalid Alaska permanent finish')
            rows[number] = dict(id=number, name=u'阿拉斯加',
                                description=u'美国 IX 级大型巡洋舰，配备三座三联装 305 毫米主炮。',
                                kind='Ship', item=ALASKA_SHIP, ship=0, count=1)
            finishes[ALASKA_SHIP] = ALASKA_FINISH
            continue
        key = keys[number]
        name = _clean(texts[key])
        count = 1
        sid = 0
        if number in _SHIPS or number in _SKINS:
            ship_index, finish_index = _SHIPS.get(number) or _SKINS[number]
            target, finish = ships[ship_index], items[finish_index]
            if finish not in port_ships.SHIPS[target]['permoflages']:
                raise ValueError('Invalid ship finish for bundle %d' % number)
            if number in _SHIPS:
                kind, item = 'Ship', target
                finishes[target] = finish
            else:
                kind, item, sid = 'Skin', finish, target
        else:
            kind, index = stacks[number]
            item = items[index]
            if port_items.ITEMS[item]['kind'] != kind:
                raise ValueError('Incorrect item type for bundle %d' % number)
            if kind in ('Flags', 'Camouflage'):
                suffix = re.search(u'x([0-9]+)$', name)
                if not suffix:
                    raise ValueError('Missing stack size for bundle %d' % number)
                count = int(suffix.group(1))
                name = name[:suffix.start()].strip()
        rows[number] = dict(id=number, name=name, description=_clean(texts[key + '_DESCRIPTION']),
                            kind=kind, item=item, ship=sid, count=count)
    return rows, finishes


_CATALOG, _FINISHES = _catalog()
for number, (sid, currency) in port_ships.ARMORY_SHIPS.items():
    ship = port_ships.SHIPS[sid]
    PRICES[number] = ship_market.price(currency, ship['level'])
    if number in _SHIPS:
        if _CATALOG[number]['item'] != sid:
            raise ValueError('PCOB ship identity mismatch')
        continue
    _CATALOG[number] = dict(id=number, name=ship['name'].split('_', 1)[1].replace('_', ' '),
                            description=u'', kind='Ship', item=sid, ship=0, count=1)
    _FINISHES[sid] = ship['permoflages'][0]

ARP_OFFERS = {
    224: (port_ships.MUSASHI, u'ARP 武藏', 'freeXP', ship_market.FREE_XP[10]),
    221: (port_ships.ARP_YAMATO, u'ARP 大和', 'freeXP', ship_market.FREE_XP[10]),
    222: (port_ships.ARP_TAKAO, u'ARP 高雄', 'coal', ship_market.TAKAO_COAL),
    223: (port_ships.MAYA_SHIP, u'ARP 摩耶', 'steel', ship_market.MAYA_STEEL),
}
for number,(sid,name,currency,price) in ARP_OFFERS.items():
    PRICES[number] = currency,price
    _CATALOG[number] = dict(id=number,name=name,description=u'含专属舰长与船位',
                            kind='Ship',item=sid,ship=0,count=1)


import sekiryu
if sekiryu.SHIP in port_ships.SHIPS:
    PRICES[225] = ('steel', 3 * PRICES[223][1])
    _CATALOG[225] = dict(id=225,name=u'ARP 赤龙',description=u'纳米工场、克莱因力场，附千早群像和伊欧娜',kind='Ship',
                         item=sekiryu.SHIP,ship=0,count=1)
    _FINISHES[sekiryu.SHIP] = None

SHIP_IDS = frozenset(row['item'] for row in _CATALOG.values() if row['kind']=='Ship')


def offers(state):
    owned = {sid for sid, data in state['ships'] if data[0]}
    redeemed = set(state.get('arsenalRedeemed', []))
    result = []
    for number, row in sorted(_CATALOG.items()):
        item, ship = row['item'], row['ship']
        currency, price = PRICES[number]
        purchased = number in redeemed
        if row['kind'] == 'Ship':
            purchased = purchased or item in owned
        elif row['kind'] == 'Skin':
            purchased = purchased or state['hold'].get(ship, {}).get(item, 0) > 0
        result.append(dict(row, currency=currency, price=price, owned=purchased,
                           requiresShip=bool(ship and ship not in owned)))
    return result


def _deliver_ship(state, sid):
    # Each ship bundle includes a berth occupied by this ship, leaving the
    # number of vacant slots unchanged, and a commander with three free points.
    if sid in port_ships.ARP_CREWS:
        finishes = port_ships.SHIPS[sid]['permoflages']
        port_ships.grant_bundle_ship(state,sid,finishes[0] if finishes and sid!=port_ships.ARP_TAKAO else None)
        if sid==port_ships.ARP_TAKAO:
            state['hold'].setdefault(sid,{})[port_ships.RED_TAKAO] = 1
        port_crew.deliver_arp(state,sid)
        return
    port_ships.grant_bundle_ship(state, sid, _FINISHES[sid])
    port_crew.apply(state, 'HireDefaultCrew', {'shipID': sid})
    rows = state['crews'][1]
    row = rows[-1]  # New commander ID is strictly greater than the previous maximum.
    rows[-1] = row[:4] + (4,) + row[5:]


def redeem(state, offer_id):
    if type(offer_id) not in (int, long) or offer_id not in _CATALOG:
        raise ValueError('Unknown arsenal offer')
    row = next(item for item in offers(state) if item['id'] == offer_id)
    if row['owned'] or row['requiresShip']:
        raise ValueError('Already redeemed or required ship missing')
    currency, price = row['currency'], row['price']
    if (currency not in ('coal', 'steel', 'freeXP') or type(price) not in (int, long)
            or price <= 0 or state['wallet'].get(currency, 0) < price):
        raise ValueError('Invalid price or insufficient resources')
    item = row['item']
    if row['kind'] == 'Ship':
        # If crew validation fails, neither the ship nor its finish is committed.
        staged = copy.deepcopy(state)
        _deliver_ship(staged, item)
        if item==sekiryu.SHIP:
            state['arpSecondDelivered'] = staged['arpSecondDelivered']
        if offer_id in ARP_OFFERS or item==sekiryu.SHIP:
            state['arpDelivered'] = staged['arpDelivered']
        for key in ('ships', 'storage', 'hold', 'crews', 'lastCrewID'):
            state[key] = staged[key]
    elif row['kind'] == 'Skin':
        state['hold'].setdefault(row['ship'], {})[item] = 1
    else:
        state['storage'][item] = state['storage'].get(item, 0) + row['count']
    state['wallet'][currency] -= price
    state.setdefault('arsenalRedeemed', []).append(offer_id)
    return dict(row, owned=True)
