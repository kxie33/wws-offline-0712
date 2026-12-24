# coding: utf-8
"""Local co-op scoring. The caller owns the transaction and dock refresh."""
import time

import arena_campaign
import battle_economy
import epoch_campaign
from campaign_rules import RULES as TASKS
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

def _add(target, key, amount):
    old = target.get(key, 0)
    actual = min(amount, LIMIT - old)
    target[key] = old + actual
    return actual


def _campaigns(state, result, ship, duel=None, stats=None):
    saved = state.get('campaigns', {})
    active = saved.get('activeTasks', [])
    if not active:
        return
    snapshot = port_campaigns.initial(state)[4]
    # A campaign reward must not itself count as battle income.
    income = result.copy()
    if stats is None:
        stats = arena_campaign.statistics(duel) if getattr(duel,'fleet',None) else {}
    for tid in list(active):
        if tid not in TASKS or snapshot[tid][0] != port_campaigns.ACTIVATED:
            continue
        rule = TASKS[tid]
        goal, single, stars, _, prizes = rule[1:]
        earned = arena_campaign.value(rule, ship, income, stats, state)
        if earned is None:
            continue
        progress = saved.setdefault('taskProgress', {})
        value = int(earned) + (0 if single else progress.get(tid, 0))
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
            for prize in prizes:
                arena_campaign.grant(state,result,prize,_add)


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


def _score(state, result, index, row, duel=None, division=None):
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
    settings = battle_economy.profile(state)
    values = settings['values'] if settings['enabled'] else None
    rate = battle_economy.mode_rate(result.get('battleMode'), values)
    if values:
        result['modeRate'] = rate
    credits = credits * rate // 100
    base = base * rate // 100
    xp = base * (100 + port_clan.modifier(state, 'university', level)) // 100
    free = xp * (100 + port_clan.modifier(state, 'design_department', level)) // 2000
    crew = base * (100 + port_clan.modifier(state, 'academy')) // 100
    credits, xp, free, crew = battle_economy.income(row, (credits, xp, free, crew), values)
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
    now = int(time.time())
    if port_boxes.earn(state, result['xp'], now):
        result['boxRenewed'] = True
    # Keep side prizes separate from battle earnings and the daily box counter.
    # Only native campaign rewards may modify the report's income fields.
    stats = arena_campaign.statistics(duel) if getattr(duel,'fleet',None) else {}
    if values:
        shares = []
        if division:
            from port_division import contributions
            shares = [(d, k) for _, d, k in contributions(state, division, duel.fleet)]
        battle_economy.award(state, result, values, shares, now, _add)
    port_tasks.advance(state, result, now, _add)
    epoch_campaign.advance(state, result, ship, stats, points, _add)
    _campaigns(state, result, ship, duel, stats)


def settle(state, result, duel=None, division=None):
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
    if result.get('estimated'):
        summary['estimated'] = True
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
                _score(state, summary, index, row, duel, division)
            state['arenaHistory'] = [summary] + history[:HISTORY - 1]
            return dict(summary, completed=list(summary['completed']))
    raise ValueError('Arena ship not owned')


def render(state):
    """Return a Unicode fragment for the fleet panel, with newest games first."""
    from port_web import title
    progress = port_tasks.monthly(state, port_tasks.window()[0])['progress']
    tasks = [u'{}　{:,} / {:,}'.format(name.split(u' · ')[-1], progress.get(tid, 0), goal * limit)
             for tid, name, _, goal, limit, _, _ in port_tasks.OBJECTIVES[:3]]
    html = [u'<section class="arena-results"><h3>近期战绩</h3><p>本月任务　',
            u'　·　'.join(tasks), u'</p><p><a href="/tasks">查看挑战和五个时代战役　›</a>　任务奖励单独入账。</p>']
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
            from scenario_catalog import SCENARIOS
            labels.update((op.mode,op.brief[1]+u' 100%') for op in SCENARIOS)
            from operation_tiers import split
            band,mode=split(r['battleMode'])
            if mode!=r['battleMode'] and mode in labels:
                labels[r['battleMode']]=band.label+u' 级 · '+labels[mode]
            if r['battleMode'] in labels:
                label = labels[r['battleMode']]
                if 'modeRate' in r:
                    label = label.rsplit(' ', 1)[0] + u' %d%%' % r['modeRate']
                details.insert(0,u'<span><b>'+label+u'</b></span>')
        if r.get('firstClear'):
            details.append(u'<span><b>行动首通</b></span>')
        if r.get('divisionCredits'):
            details.append(u'<span>额外奖励含编队分成 {:,} 银币</span>'.format(r['divisionCredits']))
        if r.get('taskLoot'):
            details.append(u'<span>额外奖励　<b>'+port_tasks.receipt(r)+u'</b></span>')
        if r.get('estimated'):
            details.append(u'<span>提前返港 · 预估胜负不计入挑战胜场和五个时代的胜场或排名</span>')
        if r.get('boxRenewed'):
            details.append(u'<span>已开启新一轮集装箱</span>')
        if details:
            html.append(u'<tr class="arena-detail"><td colspan="9">' + u''.join(details) + u'</td></tr>')
        html.append(u'</tbody>')
    return u''.join(html) + u'</table></section>'
