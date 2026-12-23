# coding: utf-8
"""Read-only challenge ledger for the 0.7.12 in-game browser."""
from __future__ import unicode_literals

import epoch_campaign as epoch
import port_boxes
import port_tasks

TIERS = '0 I II III IV V VI VII VIII IX X XI'.split()
CLASSES = dict(Battleship='战列舰', Cruiser='巡洋舰', Destroyer='驱逐舰', AirCarrier='航空母舰')
LABELS = dict(ribbons='获得勋带', credits='获得银币', damage='造成伤害', main='主炮伤害',
              kills='击沉敌舰', xp='战舰经验', torpedoHits='鱼雷命中', baseXP='基础经验',
              wins='获得胜利', fireCitadel='引发火灾或命中装甲区', potential='潜在伤害',
              mainHits='主炮命中', capture='占领或协助占领', top5='本队经验前五',
              scouting='侦察协助伤害', fireDamage='火灾伤害', fireTorpedo='引发火灾或鱼雷命中',
              torps='鱼雷伤害', secondaryHits='副炮命中', crewXP='指挥官经验',
              top3='本队经验前三', citadel='命中装甲区', fires='引发火灾')
MONTHLY = dict(isBattleCount='场战斗', isXP='战舰经验', isDamage='点伤害', isKillShips='艘敌舰',
               isStartFire='次起火', isKillPlanes='架敌机', isBattleResultCount='场行动胜利')

HEADER = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>挑战与战役</title>
<style>
*{box-sizing:border-box}body{background:#051b28;color:#effaff;margin:0;font:15px/1.5 "Microsoft YaHei",sans-serif}
body:before{content:"";position:fixed;top:0;bottom:0;left:0;right:0;z-index:-1;
background:linear-gradient(140deg,rgba(3,27,44,.82),#041521),url(/art/bg-naval.jpg) center/cover}
main{max-width:1190px;margin:auto;padding:2% 3%}header,nav,section{display:flex;align-items:center}
header,section{justify-content:space-between}a{color:#79eee8;text-decoration:none}a:hover{color:white}
h1,h2{margin:0}h1{font-size:27px}h2{font-size:21px}p,small{color:#b1cdd8}p{margin:6px 0 16px}
nav{margin:20px 0;background:#0d3043}nav a{flex:1;padding:12px;text-align:center;
border-bottom:3px solid #25495a;color:#c1dbe7}nav a:hover,nav .active{background:#165163;border-color:#67ece0;color:white}
small{display:block;font-size:13px}strong{color:#ffdb89}table{width:100%;border-collapse:collapse;
background:rgba(11,44,62,.76)}th,td{padding:9px 14px;text-align:left;border-bottom:1px solid #315363}
th{font-size:13px;color:#a8c9d7;background:#0a2637}td:first-child{width:28%}td:nth-child(2){width:29%}
td:last-child,th:last-child{text-align:right;white-space:nowrap}tr:hover{background:#123f52}
i{display:block;height:4px;background:#365467;margin:5px 0}i b{display:block;height:100%;background:#4fe2d5}
.done{color:#74ecde}.locked{color:#97abb6}.final td{border-top:2px solid #bb9a58}
@media(max-width:950px){main{padding:14px}nav a,td,th{padding:8px}body{font-size:14px}}
</style><main><header><h1>挑战与战役</h1><div><a href="/results">近期战绩</a>
<a href="/operations">返回行动中心　›</a></div></header><nav>"""


def row(name, notes, value, goal, reward, status, final=False, locked=False):
    style = 'done' if value >= goal else 'locked' if locked else ''
    return ('<tr class="{}"><td>{}<small>{}</small></td><td>{:,} / {:,}'
            '<i><b style="width:{}%"></b></i></td><td><strong>{}</strong></td>'
            '<td class="{}">{}</td></tr>').format(
                'final' if final else '', name, notes, value, goal,
                min(100, value * 100 // goal), reward, style, status)


def table(rewards):
    return ('<table><thead><tr><th>目标</th><th>累计进度</th><th>{}</th>'
            '<th>状态</th></tr></thead><tbody>').format(rewards)


def monthly(state):
    boxes = state['lootboxes']
    bought = boxes['boughtToday']
    hint = ('下场结算刷新' if bought == len(port_boxes.PRICES) else
            '下一箱　{:,} / {:,} 经验'.format(boxes['lootExp'], port_boxes.PRICES[bought]))
    yield '<section><h2>本月挑战</h2><strong>已领 {} / 3 箱　·　{}</strong></section>'.format(bought, hint)
    yield ('<p>每月 1 日零点（北京时间）更新挑战，达标自动发奖。领满三箱后，下场结算开启新一轮并计入当场经验。'
           '港口倒计时不影响领取。</p>')
    yield table('每档奖励')
    saved = port_tasks.monthly(state, port_tasks.window()[0])
    for key, name, kind, goal, limit, _, _ in port_tasks.OBJECTIVES:
        paid = saved.get('paid', {}).get(key, 0)
        value = saved['progress'].get(key, 0)
        status = '已领完' if paid == limit else '已领 {} / {} 档'.format(paid, limit)
        if paid < value // goal:
            status = '下场结算补发'
        currency, amount = port_tasks.REWARDS[key]
        yield row(name.split(' · ')[-1], '每档 {:,} {}'.format(goal, MONTHLY[kind]), value,
                  goal * limit, '{:,} {}'.format(amount, port_tasks.CURRENCY[currency]), status)


def campaign(index, progress, unlocked):
    from port_web import title
    import port_items
    ch = epoch.CHAPTERS[index-1]
    stars = epoch.stars(progress, ch)
    ready = stars >= ch.required
    badge = '完成上一章后开启' if index > unlocked else '已获 {} ★　·　最终任务需要 {} ★'.format(stars, ch.required)
    yield '<section><h2>五个时代　/　{}</h2><strong>{}</strong></section>'.format(ch.title, badge)
    yield ('<p>符合舰种和等级即可累计，奖励自动入库，不占原战役槽位。集齐星星后的下一场可推进最终任务。'
           '已解锁章节可随时补做，每项只领奖一次。</p>')
    yield table('完成奖励')
    for task in ch.tasks:
        value = progress.get(task.number, 0)
        locked = index > unlocked or (not task.stars and not ready)
        status = ('已领取' if value == task.goal else '未解锁' if locked else '进行中' if value else '可推进')
        tiers = task.levels
        levels = (TIERS[tiers[0]]+'–'+TIERS[tiers[-1]] if tiers[-1]-tiers[0]+1 == len(tiers)
                  else '、'.join(TIERS[i] for i in tiers))
        kinds = ' / '.join(CLASSES[c] for c in task.classes) or '全部舰种'
        prize = title(port_items.ITEMS[epoch.SIGNALS[task.signal]]) if task.signal else '资源箱'
        reward = '{} × {}'.format(prize, task.count)
        if task.stars:
            reward += '　{} ★'.format(task.stars)
        elif task.number == 693:
            reward += '　+ 超级集装箱'
        label = ('' if task.stars else '最终任务 · ') + LABELS[task.metric]
        yield row(label, levels + ' 级　' + kinds, value, task.goal, reward, status, not task.stars, locked)


def render(state, tab='monthly'):
    progress = state.get('epochProgress', {})
    unlocked = len(list(epoch.unlocked(progress)))
    pages = [('monthly', '本月挑战', '循环任务')]
    for i, ch in enumerate(epoch.CHAPTERS, 1):
        completed = sum(progress.get(t.number, 0) >= t.goal for t in ch.tasks)
        hint = '预览' if i > unlocked else '{} / {}'.format(completed, len(ch.tasks))
        pages.append((str(i), ch.title, '第 {} 章　{}'.format(i, hint)))
    index = next((i for i, page in enumerate(pages) if page[0] == tab), 0)
    html = [HEADER]
    for i, (key, label, hint) in enumerate(pages):
        html.append('<a class="{}" href="/tasks?chapter={}">{}<small>{}</small></a>'.format(
            'active' if i == index else '', key, label, hint))
    html.append('</nav>')
    html.extend(campaign(index, progress, unlocked) if index else monthly(state))
    html.append('</tbody></table></main></html>')
    return ''.join(html).encode('utf-8')
