# coding: utf-8
"""0.7.12 AccountCrewsCommon transactions and DockProxy.receiveChanges."""
import time
import sekiryu
from port_ships import SHIPS, AZUR_CREWS, ARP_CREWS, MAYA_SHIP


# 1219756 DefaultCrew parameters share the same skill tiers for all nations.
DEFAULT_CREW = {
    'Japan': 4293043920, 'USA': 4293044208, 'Germany': 4293044016,
    'United_Kingdom': 4293044176, 'Russia': 4293043664, 'France': 4293044048,
    'Italy': 4293043952, 'Poland': 4293043504, 'Commonwealth': 4293043568,
    'Pan_Asia': 4293043408, 'Pan_America': 4293043536, 'Events': 4293043472,
}


def crew_nation(sid):
    ship = SHIPS[sid]
    return ship.get('legacyNation',ship['nation'])


AZUR_NATION = {info['id']: DEFAULT_CREW[crew_nation(sid)]
               for sid, info in AZUR_CREWS.items()}
# Permanent campaign commanders retain their nation when reassigned.
AZUR_NATION.update({4275218128: DEFAULT_CREW['Japan'], 4187138032: DEFAULT_CREW['USA']})
PHOTO_COUNTS = dict(zip(
    ('Japan', 'Russia', 'USA', 'Germany', 'United_Kingdom', 'Poland', 'Pan_Asia',
     'France', 'Italy', 'Commonwealth', 'Events', 'Pan_America'),
    (26, 14, 23, 15, 9, 4, 3, 8, 3, 4, 1, 3)))
TIERS = {skill: tier for tier, skills in enumerate((
    (10, 11, 18, 19, 21, 28, 31, 32), (3, 5, 13, 16, 20, 23, 24, 30),
    (1, 2, 4, 7, 8, 17, 25, 29), (9, 12, 14, 15, 26, 27, 33, 34)), 1)
    for skill in skills}

# Indexed by level (1..20), from CommonCrew.ExperienceToReachNextLevel
# and ExperiencePenalties. Skill points are level minus one.
NEXT_LEVEL = (0, 1500, 2500, 4000, 6000, 9000, 14000, 21000, 30000, 41000,
              54000, 69000, 87000, 108000, 132000, 159000, 189000, 222000,
              259000, 300000)
PENALTIES = (0, 100, 1000, 1500, 2000, 3500, 5000, 7500, 10000, 15000, 20000,
             25000, 30000, 40000, 50000, 75000, 100000, 125000, 150000, 175000, 250000)
CREW_ACTIONS = frozenset((
    'HireCrew', 'HireDefaultCrew', 'IncreaseBarracksCapacity', 'AssignCrew',
    'DisembarkCrew', 'FireCrew', 'UnfireCrew', 'LearnCrewSkill', 'CrewLevelUp',
    'RedistributeCrewSkills', 'RetrainCrew', 'SetCrewVanity'))


def reserve_count(rows, assigned, basket):
    """Commanders ashore, excluding those awaiting dismissal."""
    return len(rows) - len(assigned) - len(basket)


def seed(state):
    """Grant the starting QA commanders 19 skill points once at creation."""
    capacity, rows, assignments = state['crews']
    state['crews'] = (capacity, [tuple(r[:4]) + (20,) + tuple(r[5:]) for r in rows],
                      assignments)
    return state


def deliver_azur(state, sid):
    """The bundled commander is a one-time grant, including existing owners."""
    return _deliver(state, sid, AZUR_CREWS.get(sid), 'azurDelivered')


def deliver_arp(state, sid):
    delivered = _deliver(state, sid, ARP_CREWS.get(sid), 'arpDelivered')
    if sid==sekiryu.SHIP:
        other = {'id':sekiryu.balance.SEKIRYU_CREWS[1]}
        return _deliver(state, sid, other, 'arpSecondDelivered') or delivered
    return delivered


def _deliver(state, sid, info, flag):
    if not info or sid in state.get(flag, ()):
        return False
    if (not dict(state['ships']).get(sid, (False,))[0] or sid in state.get('rents', {}) or
            sid in state.get('locked', {}) or sid in state.get('battleLocked', {})):
        return False
    capacity, rows, (assigned, basket) = state['crews']
    existing = [r[0] for r in rows if r[1] == info['id']]
    if existing and sid in ARP_CREWS and sid not in assigned.values():
        for cid in existing:
            if cid not in assigned and cid not in basket:
                assigned[cid] = sid
                break
    if not existing:
        cid = 1 + max([state.get('lastCrewID', 0)] + [r[0] for r in rows])
        row = (cid, info['id'], '', 0, 1, [], sid, 0, 0, 0, 0, [0, 0, 0])
        assigned = dict(assigned)
        if sid not in assigned.values():
            assigned[cid] = sid
        elif reserve_count(rows, assigned, basket) >= capacity:
            # Never evict an existing assignment or lose a grant to a full reserve.
            capacity += 1
        state['crews'] = (capacity, list(rows) + [row], (assigned, basket))
        state['lastCrewID'] = cid
    state.setdefault(flag, []).append(sid)
    return True


def expire(state, now=None):
    """Finish dismissals when the client's 300-second undo interval ends."""
    if now is None:
        now = time.time()
    capacity, rows, (assigned, basket) = state['crews']
    expired = set(cid for cid, deadline in basket.items() if deadline <= now)
    if not expired:
        return False
    state['lastCrewID'] = max(max(expired), state.get('lastCrewID', 0))
    basket = {cid: t for cid, t in basket.items() if cid not in expired}
    state['crews'] = (capacity, [r for r in rows if r[0] not in expired], (assigned, basket))
    return True


def _integer(value):
    if type(value) not in (int, long) or value < 0:
        raise ValueError('Invalid commander argument')
    return value


def _compatible(state, sid, params):
    default = _default(state, sid)
    # The imported Maya hull also accepts normal Japanese commanders.
    if params in sekiryu.balance.SEKIRYU_CREWS:
        return sid in ARP_CREWS
    if sid==sekiryu.SHIP:
        return AZUR_NATION.get(params,params)==default
    if sid==MAYA_SHIP and AZUR_NATION.get(params, params) == default:
        return True
    if sid in ARP_CREWS or params in [c['id'] for c in ARP_CREWS.values()]:
        return sid in ARP_CREWS and params in [c['id'] for c in ARP_CREWS.values()]
    return AZUR_NATION.get(params, params) == default


def _default(state, sid):
    if not dict(state['ships']).get(sid, (False,))[0] or sid not in SHIPS:
        raise ValueError('Ship is not owned')
    if sid in state.get('locked', {}) or sid in state.get('battleLocked', {}):
        raise ValueError('Ship locked')
    params = DEFAULT_CREW.get(crew_nation(sid))
    if not params:
        raise ValueError('No default commander for this nation')
    return params


def _pay(wallet, currency, cost):
    # Commander experience spends elite XP first, then convertible free XP.
    if currency == 'eliteXP':
        elite = min(wallet['eliteXP'], cost)
        if wallet['freeXP'] < cost - elite:
            raise ValueError('Insufficient commander XP')
        wallet['eliteXP'] -= elite
        wallet['freeXP'] -= cost - elite
    else:
        if wallet[currency] < cost:
            raise ValueError('Insufficient ' + currency)
        wallet[currency] -= cost


def _retrain(state, row, args):
    sid = _integer(args.get('specializationShipID'))
    kind = _integer(args.get('retrainingType'))
    if kind not in (1, 2, 3, 4) or not _compatible(state, sid, row[1]):
        raise ValueError('Invalid commander retraining')
    if SHIPS[sid]['group'] not in ('start', 'upgradeable'):
        raise ValueError('This ship does not require retraining')
    if state['crews'][2][0].get(row[0]) != sid:
        raise ValueError('Assign commander to the target ship first')
    if sid == row[6]:
        if not row[10] or row[10] >= kind:
            raise ValueError('Commander already trained or retraining')
        penalty, earned = row[8:10]
    else:
        penalty, earned = PENALTIES[row[4]], 0
    if kind == 2:
        _pay(state['wallet'], 'credits', 200000)
        earned += (penalty - earned) // 2
    elif kind in (3, 4):
        if kind == 3:
            _pay(state['wallet'], 'gold', 500)
        else:
            _pay(state['wallet'], 'eliteXP', penalty - earned)
        penalty = earned = kind = 0
    row[6] = sid
    row[8:11] = [penalty, earned, kind]


def _train(state, row, op, args):
    skills = row[5]
    used = sum(TIERS[s] for s in skills)
    if op == 'LearnCrewSkill':
        skill = _integer(args.get('skillType'))
        tier = TIERS.get(skill)
        if not tier or skill in skills or used + tier > row[4] - 1:
            raise ValueError('Invalid skill or insufficient skill points')
        if tier > 1 and not any(TIERS[s] == tier - 1 for s in skills):
            raise ValueError('Learn a skill on the previous tier first')
        row[5] = list(skills) + [skill]
    elif op == 'RedistributeCrewSkills':
        kind = _integer(args.get('resetType'))
        if kind not in (0, 1) or not used:
            raise ValueError('Invalid commander skill reset')
        currency, unit = (('gold', 25), ('eliteXP', 10000))[kind]
        _pay(state['wallet'], currency, used * unit)
        row[5] = []
    elif op == 'CrewLevelUp':
        level = _integer(args.get('level'))
        if not row[4] < level <= 20:
            raise ValueError('Invalid commander target level')
        cost = max(0, sum(NEXT_LEVEL[row[4]:level]) - row[3])
        _pay(state['wallet'], 'eliteXP', cost)
        row[3:5] = [0, level]
    elif op == 'RetrainCrew':
        _retrain(state, row, args)
    elif op == 'SetCrewVanity':
        index, value = _integer(args.get('vanityType')), args.get('value')
        if index >= len(row[11]) or type(value) not in (bool, int, long) or value not in (0, 1):
            raise ValueError('Invalid commander vanity')
        row[11] = list(row[11])
        row[11][index] = int(value)


def apply(state, op, args):
    if op not in CREW_ACTIONS:
        return False
    capacity, old_rows, (assigned, basket) = state['crews']
    rows = {r[0]: r for r in old_rows}
    assigned, basket = dict(assigned), dict(basket)
    wallet = state['wallet']
    if op == 'IncreaseBarracksCapacity':
        cost = 100
        if wallet['gold'] < cost:
            from port_items import PurchaseError
            raise PurchaseError('not_enough_gold',
                                u'金币不足，扩充舰长预备队还差 %d 金币。' % (cost - wallet['gold']))
        _pay(wallet, 'gold', cost)
        state['crews'] = (capacity + 4, old_rows, (assigned, basket))
        return True
    hiring = op in ('HireDefaultCrew', 'HireCrew')
    if hiring:
        ship = _integer(args.get('shipID'))
        if ship in ARP_CREWS and ship not in (MAYA_SHIP,sekiryu.SHIP):
            raise ValueError('ARP commander required')
        params = _default(state, ship)
        training = _integer(args.get('training', 0))
        if _integer(args.get('crewParamsID', 0)) not in (0, params) or training > 2:
            raise ValueError('Invalid commander or training type')
        appearance = _integer(args.get('UIDataInt', 0))
        name = args.get('UIDataStr', '\x010\x030')
        nation = next(n for n, ident in DEFAULT_CREW.items() if ident == params)
        if not isinstance(name, basestring) or len(name) > 32 or appearance >= PHOTO_COUNTS[nation]:
            raise ValueError('Invalid commander appearance')
        if name.startswith('\x01'):
            parts = name[1:].split('\x03')
            name_count = 1 if nation == 'Events' else 30
            if len(parts) != 2 or not all(p.isdigit() and int(p) < name_count for p in parts):
                raise ValueError('Invalid commander name')
        cid = max([state.get('lastCrewID', 0)] + list(rows)) + 1
        row = [cid, params, name, 0, (1, 2, 4)[training], [], ship, appearance, 0, 0, 0, [0, 0, 0]]
    else:
        cid = _integer(args.get('crewID'))
        if cid not in rows or (cid in basket and op != 'UnfireCrew'):
            raise ValueError('Unknown or dismissed commander')
        if cid in assigned:
            _default(state, assigned[cid])
        row = list(rows[cid])
    if hiring or op == 'AssignCrew':
        ship = _integer(args.get('shipID'))
        if not _compatible(state, ship, row[1]):
            raise ValueError('Commander nation does not match ship')
        assigned = {k: v for k, v in assigned.items() if v != ship}
        assigned[cid] = ship
    elif op == 'DisembarkCrew':
        if not assigned.pop(cid, None):
            raise ValueError('Commander already in reserve')
    elif op == 'FireCrew':
        assigned.pop(cid, None)
        basket[cid] = int(time.time()) + 300
    elif op == 'UnfireCrew':
        if basket.get(cid, 0) <= time.time():
            raise ValueError('Dismissal cannot be cancelled')
        del basket[cid]
    else:
        _train(state, row, op, args)
    rows[cid] = tuple(row)
    if reserve_count(rows, assigned, basket) > capacity:
        raise ValueError('Commander reserve is full')
    if hiring:
        currency, cost = (('credits', 0), ('credits', 7500), ('gold', 25))[training]
        _pay(wallet, currency, cost)
        state['lastCrewID'] = cid
    state['crews'] = (capacity, [rows[k] for k in sorted(rows)], (assigned, basket))
    return True


def changes(before, after):
    """CommonCrew.difference fields, plus CrewsAssignments.difference (zero clears)."""
    cap, previous, old_maps = before['crews']
    new_cap, current, new_maps = after['crews']
    old = {r[0]: r for r in previous}
    new = {r[0]: r for r in current}
    fields = ('uis', 'exp', 'level', 'skills', 'spec', 'uii', 'adapt_penalty',
              'adapt_earned', 'retraining', 'vanities')
    delta = {}
    if cap != new_cap:
        delta['barracksCapacity'] = new_cap - cap
    if set(new) - set(old):
        delta['addedCrews'] = {k: new[k] for k in set(new) - set(old)}
    if set(old) - set(new):
        delta['removedCrews'] = sorted(set(old) - set(new))
    for cid in set(new) & set(old):
        row = {key: new[cid][i] for i, key in enumerate(fields, 2)
               if old[cid][i] != new[cid][i]}
        if row:
            delta.setdefault('changedCrews', {})[cid] = row
    if old_maps != new_maps:
        delta['crewsAssignments'] = tuple(
            {k: b.get(k, 0) for k in set(a) | set(b) if a.get(k) != b.get(k)}
            for a, b in zip(old_maps, new_maps))
    return delta
