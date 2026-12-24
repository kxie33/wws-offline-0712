# coding: utf-8
"""Player-owned battle payouts. Multipliers are stored in hundredths, never floats."""
import time
import port_tasks
from operation_tiers import BRACKETS, available, choice

INCOME = ('credits', 'xp', 'freeXP', 'crewXP')
CURRENCIES = ('gold', 'coal', 'steel')
KILLS = (3, 5, 7, 9, 11)
RULES = ('unit', 'step', 'threshold', 'cap', 'win', 'daily') + tuple('k%d' % n for n in KILLS)
RESOURCES = {
    'gold': (1, 100, 2000, 0, 10, 0, 50, 100, 200, 500, 1000),
    'coal': (1, 1000, 5000, 0, 3, 0, 10, 20, 50, 100, 200),
    'steel': (1, 2000, 10000, 0, 2, 0, 5, 10, 25, 50, 200),
}
# Basic income percent, first win gold, coal and steel. One key per F8 card.
OPERATIONS = {
    'coast': (120, 100, 300, 30), 'line': (130, 150, 500, 50),
    'veteran': (140, 200, 750, 75), 'summit': (150, 250, 1000, 100),
}
BANDS = {choice(b, mode): b.key for b in BRACKETS for mode in available(b)}
MODE_RATES = {'random': 120, 'challenge': 120, 'asymmetric': 110,
              'asymmetric1': 110, 'asymmetric2': 110}

# 1219756 GameParams. Name, silver per flag, and additive percentage points
# in INCOME order. A mounted signal stays equipped under the local dock rules.
SIGNALS = (
    (4293750704, u'Zulu', 20000, (20, 0, 0, 0)),
    (4291653552, u'Equal Speed Charlie London', 30000, (0, 50, 0, 0)),
    (4281167792, u'Papa Papa', 40000, (0, 0, 300, 0)),
    (4279070640, u'Zulu Hotel', 30000, (0, 0, 0, 50)),
    (4273827760, u'龙', 100000, (0, 0, 0, 333)),
    (4272779184, u'双足飞龙', 85000, (50, 0, 0, 0)),
    (4271730608, u'红龙', 100000, (0, 100, 0, 100)),
    (4270682032, u'衔尾蛇', 125000, (0, 0, 777, 0)),
    (4269633456, u'九头蛇', 150000, (0, 50, 250, 150)),
    (4268584880, u'巴西利斯克', 100000, (30, 75, 0, 0)),
    (4267536304, u'斯库拉', 125000, (25, 50, 0, 150)),
    (4266487728, u'利维坦', 150000, (20, 50, 200, 100)),
)


def defaults(classic=False):
    values = dict(zip(INCOME, (600, 1000, 1000, 800) if classic else (300, 700, 1200, 800)))
    for key, rules in RESOURCES.items():
        values.update((key + '_' + field, n) for field, n in zip(RULES, rules))
    for band, rules in OPERATIONS.items():
        values.update((band + '_' + field, n) for field, n in zip(('rate',) + CURRENCIES, rules))
    values['share'] = 10
    return values


def profile(state):
    # Merely viewing the page must never initialize, enable or save a profile.
    saved = state.get('battleEconomy', {})
    values = defaults()
    values.update(saved.get('values', {}))
    return dict(enabled=saved.get('enabled', False), locked=saved.get('locked', False),
                revision=saved.get('revision', 0), values=values)


def mode_rate(mode, values):
    if mode in BANDS and values:
        return values[BANDS[mode] + '_rate']
    return MODE_RATES.get(mode, 100)


def income(row, base, values):
    """Apply the flags and settings to four independent, pre-bonus amounts."""
    mounted = set(row[3][1][0])
    bonuses = [effects for key, _, _, effects in SIGNALS if key in mounted]
    earned = []
    for i, key in enumerate(INCOME):
        percent = 100 + sum(effects[i] for effects in bonuses)
        rate = values[key] if values else 100
        earned.append((base[i] * percent * rate + 5000) // 10000)
    return earned


def resource(values, key, damage, kills, win):
    def rule(field):
        return values[key + '_' + field]
    earned = 0
    if damage >= rule('threshold'):
        earned = (damage // rule('step')) * rule('unit')
        if rule('cap'):
            earned = min(earned, rule('cap'))
    tier = next((n for n in reversed(KILLS) if kills >= n), None)
    return earned + (rule('k%d' % tier) if tier else 0) + (rule('win') if win else 0)


def today(state, now):
    day = time.strftime('%Y-%m-%d', time.gmtime(now + 8 * 3600))
    daily = state.get('battleRewardsDaily', {})
    return daily if daily.get('date') == day else dict(date=day)


def award(state, result, values, division, now, add):
    """Run only on a unique settled result, inside the dock transaction."""
    mode = result.get('battleMode')
    won = result['outcome'] == 'win' and not result.get('estimated')
    daily = today(state, now)
    for key in CURRENCIES:
        reward = resource(values, key, result['damage'], result['kills'], won)
        used = daily.get(key, 0)
        cap = values[key + '_daily']
        if cap:
            reward = min(reward, max(0, cap - used))
        if reward:
            paid = add(state['wallet'], key, reward)
            daily[key] = used + paid
            result.setdefault('taskLoot', []).append(['battle', key, paid, 1])
    state['battleRewardsDaily'] = daily
    if mode not in BANDS or result.get('estimated'):
        return
    if won and mode not in state.get('operationClears', []):
        for key in CURRENCIES:
            amount = values[BANDS[mode] + '_' + key]
            if amount:
                port_tasks.pay(state, result, 'firstClear', (key, amount), 1, add)
        state.setdefault('operationClears', []).append(mode)
        result['firstClear'] = True
    # Share a portion of the actual performance component only. No synthetic
    # player damage, frags, victory points, campaign progress or XP.
    if division and (result['damage'] or result['kills']) and values['share'] and values['credits']:
        points = sum(damage // 40 + 150 * kills for damage, kills in division)
        bonus = 50 * points * values['share'] // 100
        if bonus:
            result['divisionCredits'] = add(state['wallet'], 'credits', bonus)
            result.setdefault('taskLoot', []).append(['division', 'credits', result['divisionCredits'], 1])
