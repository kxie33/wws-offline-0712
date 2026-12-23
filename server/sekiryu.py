"""ARP Sekiryu registration and capped, finite aircraft production."""
from copy import deepcopy
import arena_balance as balance

BASE = 4178556624
SHIP = 3549411024
NAME = 'PJSA711_ARP_Sekiryu'
FACTORY = 3945962768
ABILITY = 'PXY332_Nano_Factory'
SPEC = dict(consumableType='trigger6',numConsumables=-1,workTime=1.,reloadTime=300.)


def register(tables):
    for table in tables:
        if isinstance(table,dict) and str(BASE) in table:
            if str(SHIP) in table:
                raise ValueError('ARP Sekiryu ID conflict')
            table[str(SHIP)] = deepcopy(table[str(BASE)])


def airframes(table, flight, skills):
    if str(SHIP) not in table:
        return
    spec = table[str(SHIP)]
    for deck in spec['decks'].values():
        deck[0] = balance.SEKIRYU_CAPACITY
    by_module = {name[:4]:ident for name,_,ident,_,_,_ in balance.SEKIRYU_PLANES}
    families = {'Fighter':'PJUI','Dive':'PJUD','Bomber':'PJUB'}
    planes = flight['planes']
    for row in spec['icons'].values():
        source = str(row[1])
        family = families[row[0]]
        row[1] = by_module[family]
        for data in (planes,skills):
            if str(row[1]) in data:
                raise ValueError('Conflict in ARP aircraft catalog')
            data[str(row[1])] = deepcopy(data[source])
        if family not in balance.SEKIRYU_ORDNANCE:
            continue
        plane = planes[str(row[1])]
        plane['baseHealthFactor'] = balance.SEKIRYU_STRIKE_HEALTH
        for key in ('vitality','vitalityAir'):
            plane[key] *= plane['baseHealthFactor']
        item,_,bonus = balance.SEKIRYU_ORDNANCE[family]
        base = str(plane['item'])
        plane['item'] = item
        tables = (('bombs','projectiles') if row[0]=='Dive' else
                  ('torpedoDepth','torpedoVisibility','floodProjectiles'))
        for key in tables:
            if str(item) in flight[key]:
                raise ValueError('Conflict in ARP aircraft ordnance')
            flight[key][str(item)] = deepcopy(flight[key][base])
        if row[0]=='Dive':
            flight['bombs'][str(item)]['alphaDamage'] += bonus
            plane['bombDamageBonus'] = bonus
        else:
            plane['damage'] += bonus


def escorts(catalog):
    key = str(SHIP)
    if key not in catalog['secondaries']:
        return
    for guns in catalog['secondaries'][key].values():
        for gun in guns:
            gun['distance'] *= balance.SEKIRYU_GUN_RANGE
            for profile in gun['dispersion']:
                profile['idealRadius'] *= balance.SEKIRYU_RADIUS
                profile['sigma'] = balance.SEKIRYU_SIGMA
    for zones in catalog['antiAir'][key].values():
        for zone in zones:
            zone['range'] *= balance.SEKIRYU_AA_RANGE
            zone['strength'] *= balance.SEKIRYU_AA_DAMAGE
    for ranges in catalog['defenses'][key].values():
        ranges[:] = [r*balance.SEKIRYU_AA_RANGE for r in ranges]


def production(air, capacity):
    """Distribute 30% of total capacity proportionally to actual losses."""
    missing = {k:capacity[k]-air.pool[k] for k in capacity}
    for group in air.groups:
        missing[group['kind']] -= group['count']
    gaps = {k:n for k,n in missing.items() if n>0}
    total = sum(gaps.values())
    if not total:
        return {}
    count = min(total,(sum(capacity.values())*3+5)//10)
    shares = {k:n*count//total for k,n in gaps.items()}
    # Largest remainders with stable tie breaking. No unspent quota is banked.
    order = sorted(gaps,key=lambda k:(-(gaps[k]*count%total),k))
    for k in order[:count-sum(shares.values())]:
        shares[k] += 1
    return shares


def build(duel, out, shares):
    from arena_air import DISBANDED, READY
    air = duel.air
    for kind,number in shares.items():
        air.pool[kind] += number
    for group in air.groups:
        if (group['state'] in (DISBANDED,READY) and group['count']<group['maximum']
                and air.pool[group['kind']]):
            air._service(duel.w,out,group)
    pool = ','.join('%s:%d'%item for item in sorted(air.pool.items()))
    deck = ','.join('%d:%d'%(g['index'],g['count']) for g in air.groups if g['state']<=READY)
    out.append(duel.w.method('Avatar','onChatMessage',[0,'offline_nanofactory','',pool+'|'+deck]))
