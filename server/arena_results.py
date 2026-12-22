# coding: utf-8
"""Local co-op scoring. The caller owns the transaction and dock refresh."""
import time

import port_boxes
import port_campaigns
import port_clan
import port_crew
import port_ships
import port_tasks
from native_bootstrap import ACCOUNT_THRESHOLDS


LIMIT = 0xffffffff
HISTORY = 20
OUTCOMES = {'win': u'胜利', 'draw': u'平局', 'loss': u'失败', 'left': u'提前离开'}
DETAILS = (('received', u'承受伤害'), ('restored', u'恢复生命'), ('mainHits', u'主炮命中'), ('torpedoHits', u'鱼雷命中'),
           ('bombHits', u'炸弹命中'), ('airDamage', u'舰载机伤害'), ('sorties', u'编队出击'),
           ('planesDown', u'击落'), ('planesLost', u'损失飞机'),
           ('fires', u'引发火灾'), ('fireDamage', u'火灾伤害'),
           ('secondaryHits', u'副炮命中'), ('secondaryDamage', u'副炮伤害'),
           ('floods', u'引发进水'), ('floodDamage', u'进水伤害'))

# 1219756 GameParams PCQT tasks allowing COOPERATIVE, with an observable
# condition and an award the local inventory can represent. Tier range ends
# at X. The two ship-specific conditions are checked below. Do not infer
# PVP, target, hit or weapon statistics from total damage or give substitutes
# for unsupported historical containers and unique commanders.
# task ID: minimum tier, metric, goal, single battle, stars, grant, quantity
TASKS = {
    4286988208: (3, 'kills', 5, False, 2, 'freeXP', 200),
    4285939632: (3, 'xp', 2000, True, 4, 4284653488, 10),
    4274405296: (4, 'freeXP', 500, True, 5, 4289556400, 10),
    4252385200: (4, 'freeXP', 1000, False, 4, 4276973488, 10),
    4237705136: (4, 'crewXP', 25000, False, 5, 4289556400, 10),
    4227219376: (4, 'kills', 2, True, 2, 'credits', 50000),
    4220927920: (4, 'crewXP', 2500, True, 5, 4276973488, 10),
    4204150704: (5, 'credits', 500000, False, 5, 4284313520, 10),
    4187373488: (5, 'credits', 300000, True, 5, 4289556400, 10),
    4172693424: (5, 'xp', 20000, False, 5, 4276973488, 10),
    4154867632: (5, 'freeXP', 1500, False, 5, 4284313520, 10),
    3768991664: (8, 'crewXP', 50000, False, 1, 4279070640, 20),
    3767943088: (8, 'credits', 2500000, False, 1, 'credits', 1000000),
    3759554480: (8, 'crewXP', 60000, False, 1, 4279070640, 25),
    3758505904: (8, 'credits', 3000000, False, 1, 'credits', 1250000),
    3750117296: (8, 'crewXP', 75000, False, 1, 4279070640, 30),
    3749068720: (8, 'credits', 4000000, False, 1, 'credits', 1500000),
    3739631536: (8, 'crewXP', 85000, False, 1, 4279070640, 40),
    3738582960: (8, 'credits', 4500000, False, 1, 'credits', 1750000),
    3729145776: (8, 'crewXP', 100000, False, 1, 4279070640, 50),
    3728097200: (8, 'credits', 5000000, False, 1, 'credits', 2000000),
    3720757168: (10, 'credits', 10000000, False, 3, 4293750704, 30),
}


def _add(target, key, amount):
    old = target.get(key, 0)
    actual = min(amount, LIMIT - old)
    target[key] = old + actual
    return actual


def _campaigns(state, result, ship):
    saved = state.get('campaigns', {})
    active = saved.get('activeTasks', [])
    if not active:
        return
    snapshot = port_campaigns.initial(state)[4]
    # A campaign reward must not itself count as battle income.
    income = result.copy()
    for tid in list(active):
        if tid not in TASKS or snapshot[tid][0] != port_campaigns.ACTIVATED:
            continue
        level, key, goal, single, stars, grant, count = TASKS[tid]
        if ship['level'] < level:
            continue
        if tid in (4227219376, 3720757168) and ship['species'] != 'AirCarrier':
            continue
        if tid == 3720757168 and ship['nation'] != 'USA':
            continue
        progress = saved.setdefault('taskProgress', {})
        value = income[key] + (0 if single else progress.get(tid, 0))
        if value < goal:
            progress[tid] = value
            continue
        # The local port has no claim gateway. Auto-claim on completion.
        # Re-selecting a task earns stars again, but never repeats its loot.
        active.remove(tid)
        progress.pop(tid, None)
        mission = port_campaigns.TASK_MISSIONS[tid]
        totals = saved.setdefault('missionStars', {})
        mid = mission['id']
        totals[mid] = min(mission['stars'], totals.get(mid, 0) + stars)
        result['completed'].append(tid)
        looted = saved.setdefault('lootedTasks', [])
        if tid not in looted:
            looted.append(tid)
            if isinstance(grant, str):
                result[grant] += _add(state['wallet'], grant, count)
            else:
                _add(state['storage'], grant, count)


def _monthly(state, now):
    tasks = port_tasks.initial(state, now)[0]['tasks']
    start = next(iter(tasks.values()))['start']
    current = state.get('arenaTasks', {})
    if current.get('start') != start:
        current = dict(start=start, progress={})
    return current


def _advance(state, result, now):
    monthly = _monthly(state, now)
    progress = monthly['progress']
    metrics = {'isBattleCount': 1, 'isXP': result['xp']}
    for tid, _, kind, goal, limit, _, _ in port_tasks.OBJECTIVES:
        progress[tid] = min(goal * limit, progress.get(tid, 0) + metrics[kind])
    state['arenaTasks'] = monthly
    boxes = state['lootboxes']
    if now >= boxes['dropAt']:
        if boxes['dropAt']:
            boxes.update(boughtToday=0, lootExp=0)
        boxes['dropAt'] = ((now + 28800) // 86400 + 1) * 86400 - 28800
    cap = sum(port_boxes.PRICES[boxes['boughtToday']:])
    boxes['lootExp'] = min(cap, boxes['lootExp'] + result['xp'])


def _commander(state, result, xp):
    _, rows, (assigned, _) = state['crews']
    for index, original in enumerate(rows):
        if assigned.get(original[0]) != result['sid']:
            continue
        row = list(original)
        result['crewXP'] = xp
        if row[10]:
            # Retraining consumes XP first. Leftover XP counts toward levels.
            training = min(xp, row[8] - row[9])
            xp -= training
            row[9] += training
            if row[9] == row[8]:
                row[8:11] = [0, 0, 0]
        row[3] += xp
        while row[4] < 20 and row[3] >= port_crew.NEXT_LEVEL[row[4]]:
            row[3] -= port_crew.NEXT_LEVEL[row[4]]
            row[4] += 1
        if row[4] == 20:
            result['eliteXP'] = _add(state['wallet'], 'eliteXP', row[3])
            row[3] = 0
        rows[index] = tuple(row)
        return


def _score(state, result, index, row):
    sid = result['sid']
    ship = port_ships.SHIPS[sid]
    level = ship['level']
    wallet = state['wallet']
    # Local test economy, independent of historical live-server rates.
    points = {'win': 400, 'draw': 225, 'loss': 150}[result['outcome']]
    # PCQT019 needs 500 free XP in one sortie. Keep 10,000 base XP
    # attainable without a premium account or any clan facilities.
    points += result['damage'] // 40 + 150 * result['kills']
    premium = wallet.get('premiumLeft', 0) > 0
    naval = wallet.get('wowsPremiumLeft', 0) > 0
    credits = (5000 + 50 * points) * (150 if naval or premium else 100) // 100
    base = points * (165 if naval else 150 if premium else 100) // 100
    # Apply once before clan/commander bonuses. Quest and mod grants are separate.
    rate = {'random':120,'challenge':120,'newport':100,'asymmetric':110,'asymmetric1':110,'asymmetric2':110,'coop':100}.get(result.get('battleMode'),100)
    credits = credits * rate // 100
    base = base * rate // 100
    xp = base * (100 + port_clan.modifier(state, 'university', level)) // 100
    free = xp * (100 + port_clan.modifier(state, 'design_department', level)) // 2000
    crew = base * (100 + port_clan.modifier(state, 'academy')) // 100
    result['xp'] = min(xp, LIMIT - row[1])
    result['credits'] = _add(wallet, 'credits', credits)
    result['freeXP'] = _add(wallet, 'freeXP', free)
    # One completed local battle counts once. settle() filters duplicate
    # battle IDs and early exits before calling us. Leave legacy docks alone.
    if 'accountPoints' in state:
        result['account_points_prev']=state['accountPoints']
        state['accountPoints']=min(ACCOUNT_THRESHOLDS[-1],state['accountPoints']+1)
    state['ships'][index] = (sid, (row[0], row[1] + result['xp']) + row[2:])
    _commander(state, result, crew)
    _advance(state, result, int(time.time()))
    _campaigns(state, result, ship)


def settle(state, result):
    """Apply one finished local match. IDs must increase across restarts.

    A stale ID returns a zero grant, including after history truncation.
    Store only validated scalar fields, never the live arena object.
    """
    if not isinstance(result, dict):
        raise ValueError('Expected arena result')
    for field in ('id', 'sid', 'seconds', 'kills', 'damage'):
        value = result.get(field)
        types = (int, long, float) if field == 'damage' else (int, long)
        limit = 0xffffffffffffffff if field == 'id' else LIMIT
        if type(value) not in types or not 0 <= value <= limit:
            raise ValueError('Invalid result ' + field)
    if not isinstance(result.get('outcome'), basestring) or result['outcome'] not in OUTCOMES:
        raise ValueError('Invalid arena outcome')
    sid = result['sid']
    history = state.get('arenaHistory', [])
    summary = dict(id=result['id'], sid=sid, outcome=str(result['outcome']),
                   damage=int(result['damage']), kills=result['kills'], seconds=result['seconds'],
                   xp=0, credits=0, freeXP=0, crewXP=0, eliteXP=0, completed=[],
                   duplicate=bool(history and result['id'] <= history[0]['id']))
    if 'battleMode' in result:
        summary['battleMode'] = result['battleMode']
    for field, _ in DETAILS:
        if field in result:
            value = result[field]
            limit = summary['damage'] if field in ('airDamage','fireDamage','secondaryDamage','floodDamage') else LIMIT
            if type(value) not in (int, long) or not 0 <= value <= limit:
                raise ValueError('Invalid result ' + field)
            summary[field] = value
    if summary.get('restored',0)>summary.get('received',0):
        raise ValueError('Invalid result restored')
    if summary['duplicate']:
        return summary
    for index, (key, row) in enumerate(state['ships']):
        if key == sid and row[0] and sid in port_ships.SHIPS:
            if summary['outcome'] != 'left':
                _score(state, summary, index, row)
            state['arenaHistory'] = [summary] + history[:HISTORY - 1]
            return dict(summary, completed=list(summary['completed']))
    raise ValueError('Arena ship not owned')


def render(state):
    """Return a Unicode fragment for the fleet panel, with newest games first."""
    from port_web import title
    progress = _monthly(state, int(time.time()))['progress']
    tasks = [u'{}　{:,} / {:,}'.format(name.split(u' · ')[-1], progress.get(tid, 0), goal * limit)
             for tid, name, _, goal, limit, _, _ in port_tasks.OBJECTIVES]
    html = [u'<section class="arena-results"><h3>近期战绩</h3><p>本月任务　',
            u'　·　'.join(tasks), u'</p>']
    history = state.get('arenaHistory', [])
    if not history:
        return u''.join(html) + u'<p>暂无对局记录</p></section>'
    html.append(u'<table><thead><tr><th>战舰</th><th>结果</th><th>用时</th><th>伤害</th>'
                u'<th>击沉</th><th>银币</th><th>战舰经验</th><th>全局经验</th>'
                u'<th>指挥官经验</th></tr></thead>')
    for r in history:
        minutes, seconds = divmod(r['seconds'], 60)
        html.append(u'<tbody>')
        html.append((u'<tr><td>{}</td><td>{}</td><td>{}:{:02d}</td><td>{:,}</td>'
                     u'<td>{}</td><td>{:,}</td><td>{:,}</td><td>{:,}</td><td>{:,}</td></tr>').format(
                         title(port_ships.SHIPS[r['sid']]), OUTCOMES[r['outcome']], minutes, seconds,
                         r['damage'], r['kills'], r['credits'], r['xp'], r['freeXP'], r['crewXP']))
        # Missing observations in older saves are unknown, not zero.
        carrier = port_ships.SHIPS[r['sid']]['species'] == 'AirCarrier'
        details = [u'<span>{} <b>{:,}</b></span>'.format(label,r[key])
                   for key,label in DETAILS if key in r and
                   (r[key] or key=='received' or carrier and key not in ('mainHits','restored') or
                    not carrier and key=='mainHits')]
        if 'battleMode' in r:
            labels = {'coop':u'联合作战 100%', 'random':u'随机战 120%', 'asymmetric':u'不对称战斗 110%',
                      'annihilation':u'远海歼灭 100%', 'whale':u'杀人鲸 100%', 'raptor':u'营救猛禽 100%', 'frontier':u'终极前沿 100%',
                      'newport':u'防守纽波特 100%', 'challenge':u'极限挑战 120%', 'asymmetric1':u'不对称作战 I 110%', 'asymmetric2':u'不对称作战 II 110%'}
            if r['battleMode'] in labels:
                details.insert(0,u'<span><b>'+labels[r['battleMode']]+u'</b></span>')
        if details:
            html.append(u'<tr class="arena-detail"><td colspan="9">' + u''.join(details) + u'</td></tr>')
        html.append(u'</tbody>')
    return u''.join(html) + u'</table></section>'
