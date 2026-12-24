"""Local container cycles, claims and one-shot random grants."""
import binascii
import cPickle
import random
import struct
import time

# GameEconomicParams._LOOT_PRICES_LIST stores increments. The client adds
# the cumulative price of previously claimed containers to the remaining XP.
PRICES = (2000, 10500, 24500)
# Extra gold (chance in percent, amount) by XP claim order. The client
# renders up to three existing drops, so this uses the wallet notice channel.
XP_GOLD = ((25, 50), (35, 100), (50, 150))
SUPER_GOLD_CHANCE, SUPER_GOLD = 4, 3000
INTERVAL = 3 * 3600
CHOICES = (1, 2, 3, 4, 34)
SUPER = 5
NORMAL_CHANCE, LUCKY_CHANCE = 3, 12
ZULU, EQUAL_SPEED, SIERRA_MIKE = 4293750704, 4291653552, 4289556400
DAMAGE_CONTROL, REPAIR_PARTY, DEFENSIVE_AA = 4284653488, 4283604912, 4282556336
CREDITS, FREE_XP = 0, 16
SIGNALS = (ZULU, EQUAL_SPEED, SIERRA_MIKE, 4285362096, 4286410672, 4287459248,
           4284313520, 4283264944, 4280119216)
SUPPLIES = (DAMAGE_CONTROL, REPAIR_PARTY, DEFENSIVE_AA, 4279410608, 4280459184,
            4278362032, 4281507760)
RARE = (4266487728, 4267536304, 4268584880, 4269633456, 4270682032)
RESOURCE_KEYS = {CREDITS:'credits', FREE_XP:'freeXP'}


def refresh(state, now=None):
    """Maintain the client's countdown without expiring partially earned claims."""
    boxes = state['lootboxes']
    now = int(time.time() if now is None else now)
    due = boxes['dropAt']
    if not due or due > now + INTERVAL:
        boxes['dropAt'] = now + INTERVAL
    elif now >= due:
        next_drop = due + ((now - due) // INTERVAL + 1) * INTERVAL
        boxes['dropAt'] = next_drop


def earn(state, xp, now):
    """Only a settled battle starts the next set. Stored boxes are independent."""
    refresh(state, now)
    boxes = state['lootboxes']
    renewed = boxes['boughtToday'] == len(PRICES)
    if renewed:
        boxes.update(boughtToday=0, lootExp=0, dropAt=now + INTERVAL)
    cap = sum(PRICES[boxes['boughtToday']:])
    boxes['lootExp'] = min(cap, boxes['lootExp'] + xp)
    return renewed


def roll(kind, rng=random):
    """Generate a single manifest shared by the animation and the save."""
    def items(pool, n, amounts):
        return [('Item', key, rng.choice(amounts)) for key in rng.sample(pool,n)]

    if kind == SUPER:
        # At least one currency, plus a rare signal and a different bonus.
        choices = [('ResAdd', CREDITS, rng.choice((300000,500000,750000,1000000))),
                   ('ResAdd', FREE_XP, rng.choice((2500,5000,7500,10000)))]
        rng.shuffle(choices)
        bonus = rng.choice([choices[1], ('Item',rng.choice(SUPPLIES),rng.choice((15,20,30)))])
        return [choices[0],bonus] + items(RARE,1,(10,15,25))
    if kind == 2:
        return items(SIGNALS,3,(3,4,5,6))
    if kind == 3:
        return items(SUPPLIES,3,(2,3,4,5))
    if kind == 4:
        return [rng.choice([('ResAdd',CREDITS,rng.choice((50000,100000,150000))),
                            ('ResAdd',FREE_XP,rng.choice((500,750,1250))),
                            ('Item',rng.choice(RARE),rng.choice((3,5,7)))])]
    reward = (CREDITS, (50000,75000,100000,150000)) if kind == 1 else (FREE_XP, (500,750,1000,1500))
    return [('ResAdd',reward[0],rng.choice(reward[1]))] + items(SIGNALS+SUPPLIES,2,(2,3,4))


def seed(state,grant_test=False):
    """Initialize the timer. Only a new, explicitly isolated QA dock gets free claims."""
    refresh(state)
    if state.get('qaBoxesInitialized'):
        return state
    boxes = state['lootboxes']
    if grant_test and not boxes['boughtToday'] and not boxes['inStorage']:
        boxes['lootExp'] = max(boxes['lootExp'], sum(PRICES))
    state['qaBoxesInitialized'] = True
    return state


def _queue(state):
    boxes = state['lootboxes']
    queue = state.get('boxQueue', [boxes['curBoxType']] * boxes['inStorage'])
    if len(queue) != boxes['inStorage'] or (queue and queue[-1] != boxes['curBoxType']):
        raise ValueError('Inconsistent container storage')
    return queue


def _store(state, queue):
    state['boxQueue'] = queue
    current = queue[-1] if queue else 0
    state['lootboxes'].update(inStorage=len(queue), curBoxType=current, isLucky=current == SUPER)


def apply(state, op, args, rng=random):
    if op != 'BuyLootbox':
        return False
    kind = args.get('type')
    if type(kind) not in (int, long) or kind not in CHOICES:
        raise ValueError('Unavailable container type')
    refresh(state)
    boxes = state['lootboxes']
    bought = boxes['boughtToday']
    if not 0 <= bought < len(PRICES) or boxes['lootExp'] < PRICES[bought]:
        raise ValueError('Insufficient container XP or daily limit reached')
    if rng.randrange(100) < (LUCKY_CHANCE if kind == 4 else NORMAL_CHANCE):
        kind = SUPER
    _store(state, _queue(state) + [kind])
    # The same LIFO queue also contains campaign grants. Keep the claim
    # number on the storage position across renewals and intervening prizes.
    state.setdefault('boxClaims', {})[boxes['inStorage']] = bought + 1
    boxes['lootExp'] -= PRICES[bought]
    boxes['boughtToday'] += 1
    return True


def _call(name, data):
    return dict(name=name, data=binascii.hexlify(data))


def changes(before, after):
    if before['lootboxes'] != after['lootboxes']:
        return {'lootboxes': after['lootboxes'].copy()}
    return {}


def notifications(before, after):
    boxes = after['lootboxes']
    if boxes['inStorage'] > before['lootboxes']['inStorage']:
        return [_call('onChangeLootbox', struct.pack('<4pBB', 'add', boxes['curBoxType'],
                                                      boxes['isLucky']))]
    # onGetLootboxRewards plays the opening animation. A simultaneous
    # 'remove' notification would lower the platform before it can open.
    return []


def _response(kind, rewards):
    data = cPickle.dumps((kind, rewards), 2)
    if len(data) >= 254:
        raise ValueError('Container callback exceeds single byte frame')
    return [_call('onGetLootboxRewards', chr(len(data)) + data)]


def extra_gold(kind, slot, rng=random):
    # All supercontainers participate. A jackpot replaces the XP guarantee,
    # so there is exactly one gold grant and one notification per opening.
    if kind == SUPER:
        if rng.randrange(100) < SUPER_GOLD_CHANCE:
            return SUPER_GOLD
        return XP_GOLD[slot - 1][1] if slot else 0
    if slot:
        chance, gold = XP_GOLD[slot - 1]
        if rng.randrange(100) < chance:
            return gold
    return 0


def handle(state, gateway, command, args):
    if (gateway, command) != (1, 25):
        return None
    queue = _queue(state)
    # The client takes a transaction lock before cmdI1, even for a stale
    # selection. A None rewards payload releases it and reports the failure.
    if (not queue or len(args) != 1 or type(args[0]) not in (int, long)
            or args[0] != queue[-1] or args[0] not in CHOICES+(SUPER,)):
        return _response(0, None)
    kind = queue[-1]
    manifest = roll(kind)
    rewards = [(tag, {'idx' if tag == 'Item' else 'type': key, 'count': count})
               for tag, key, count in manifest]
    calls = _response(kind, rewards)
    grants = []
    for tag, key, count in manifest:
        account, field = (state['storage'],key) if tag == 'Item' else (state['wallet'],RESOURCE_KEYS[key])
        total = account.get(field,0) + count
        if total > 0xffffffff:
            return _response(0, None)
        grants.append((account,field,total))
    for account,field,total in grants:
        account[field] = total
    slot = state.get('boxClaims', {}).pop(len(queue), None)
    gold = extra_gold(kind, slot)
    if gold:
        wallet = state['wallet']
        wallet['gold'] = min(0xffffffff, wallet.get('gold', 0) + gold)
    _store(state, queue[:-1])
    return calls
