# coding: utf-8
"""F8 rewards. Use the port's one-use forms, writer lock and SQLite transaction."""
from __future__ import unicode_literals
import re
import time

import battle_economy as rules
import port_boxes
import port_items
from operation_tiers import BRACKETS, available, choice

TABS = (('income', '收益倍率'), ('resources', '战斗资源'), ('operations', '行动与编队'), ('flags', '信号旗补给'))
LABELS = ('银币', '舰船经验', '全局经验', '指挥官经验')
RESOURCES = ('金币', '煤炭', '钢铁')
FIELDS = ('每份奖励', '伤害分母', '起发伤害', '单局伤害奖励上限', '胜场奖励', '每日总上限',
          '3 杀', '5 杀', '7 杀', '9 杀', '11 杀')
GROUPS = {
    'income': rules.INCOME,
    'resources': [key + '_' + field for key in rules.CURRENCIES for field in rules.RULES],
    'operations': ['share'] + [band.key + '_' + field for band in BRACKETS
                               for field in ('rate',) + rules.CURRENCIES],
}


def value(params, key):
    values = params.get(key, [])
    if len(values) != 1:
        raise ValueError('请检查表单是否完整。')
    return values[0]


def parse(key, raw):
    if key in rules.INCOME:
        if not re.match(r'^[0-9]{1,3}(?:\.[0-9]{1,2})?\Z', raw):
            raise ValueError('倍率应为 0 至 100，最多保留两位小数。')
        whole, _, fraction = raw.partition('.')
        number = 100 * int(whole) + int((fraction + '00')[:2])
        if number > 10000:
            raise ValueError('倍率不能超过 100。')
        return number
    if not re.match(r'^[0-9]{1,10}\Z', raw):
        raise ValueError('请填写非负整数。')
    number = int(raw)
    if key.endswith('_step') and not number:
        raise ValueError('伤害分母必须大于 0。')
    if key.endswith('_rate') and not 0 <= number <= 500:
        raise ValueError('行动基础收益请填写 0 至 500。')
    if key == 'share' and number > 100:
        raise ValueError('编队分成不能超过 100%。')
    if key != 'signal' and number > 999999999:
        raise ValueError('资源数值最多九位。')
    return number


def purchase(state, params):
    signal = parse('signal', value(params, 'signal'))
    count = parse('count', value(params, 'count'))
    for key, label, price, _ in rules.SIGNALS:
        if signal == key and 1 <= count <= 100 and port_items.ITEMS.get(key, {}).get('kind') == 'Flags':
            stock = state['storage'].get(key, 0)
            if stock + count > 0xffffffff:
                raise ValueError('信号旗库存已满。')
            if state['wallet']['credits'] < price * count:
                raise ValueError('银币不足，无法购买。')
            port_items.debit(state, 'credits', price * count)
            state['storage'][key] = stock + count
            return '已购入 {} × {}，花费 {:,} 银币。'.format(label, count, price * count)
    raise ValueError('请选择收益旗，单次可购买 1 至 100 面。')


def apply(state, params):
    action = value(params, 'action')
    if action == 'buy':
        return purchase(state, params)
    profile = rules.profile(state)
    if value(params, 'revision') != str(profile['revision']):
        raise ValueError('方案已在其他页面更新，请核对后重试。')
    if action in ('enable', 'pause'):
        profile['enabled'] = action == 'enable'
        message = '已启用额外收益。' if profile['enabled'] else '额外收益已暂停，已保存的参数不变。'
    elif action == 'unlock':
        profile['locked'] = False
        message = '已解锁，可修改各页参数。'
    elif profile['locked']:
        raise ValueError('方案已锁定，请先解锁。')
    elif action in ('recommended', 'classic'):
        preset = rules.defaults(action == 'classic')
        profile['values'].update((key, preset[key]) for key in rules.INCOME)
        message = '已套用四项倍率，资源和行动设置保持不变。'
    elif action in ('save', 'lock'):
        tab = value(params, 'tab')
        if tab not in GROUPS:
            raise ValueError('未知收益设置。')
        changes = {key: parse(key, value(params, key)) for key in GROUPS[tab]}
        profile['values'].update(changes)
        profile['locked'] = action == 'lock'
        message = '已保存本页并锁定全部参数。' if profile['locked'] else '已保存本页参数。'
    else:
        raise ValueError('无效的操作。')
    profile['revision'] += 1
    state['battleEconomy'] = profile
    return message


STYLE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>收益与信号旗</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#f0f8fc;background:#071c2b;font:16px/1.55 "Microsoft YaHei",sans-serif}
body:before{content:"";position:fixed;top:0;right:0;bottom:0;left:0;z-index:-1;background:linear-gradient(125deg,rgba(6,31,47,.84),#061725),url(/art/bg-naval.jpg) center/cover}
main{margin:0 auto;padding:3vh 0 6vh;width:94%;max-width:1240px}a{text-decoration:none;color:#7de7df}
h1,h2,p,form{margin:0}h1{font-size:30px;letter-spacing:2px}h2{font-size:19px;margin-bottom:9px}
header,.row,.boxes,nav,.tools{display:flex;align-items:center;justify-content:space-between}
header{padding:8px 0 18px}header a{margin-left:24px}.row{background:#0d3247;padding:16px 22px;border-left:4px solid #59dcd3}
.row.off{border-color:#ecb861}.off strong,b{color:#ffcf7c}strong{color:#7cf2db}
small,p{color:#afcbd9;font-size:15px}p{margin:8px 0}small{display:block;margin-top:4px}
button,input{font:16px "Microsoft YaHei";padding:9px 14px;color:#edf9ff;background:#0a2534;border:1px solid #407084}
button{cursor:pointer;border-color:#45808d;background:#123f51}button:hover,a:hover{color:white;background:#15646b}
button.primary{border-color:#76ecda;background:#12675f;font-weight:bold}
button+button,.tools form+form{margin-left:10px}input{width:124px;text-align:right;padding:6px 10px}
input:focus{outline:1px solid #74ebe2}input[readonly]{color:#b7cbd6;background:#123044}
nav{justify-content:flex-start;border-bottom:1px solid #396074;margin-top:18px}
nav a{display:block;color:#bdd2df;padding:12px 30px;border-bottom:3px solid transparent}
nav a.on{background:#153b50;color:white;border-color:#6ce7d8;font-weight:bold}
section{background:rgba(9,37,54,.96);border:1px solid #315467;padding:20px 24px;margin:15px 0}
.boxes{align-items:stretch;margin:18px 0}.card{width:24%;padding:16px;background:#0f3449;border:1px solid #295369}
.card label{display:block;margin-bottom:12px}.card input{font-size:25px;width:75%;margin-right:10px;color:#ffdc97}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:right;padding:6px 10px;border-bottom:1px solid #284b60}
th{font-weight:normal;color:#a0c5d7}th:first-child,td:first-child{text-align:left}
th img,td img{vertical-align:middle;width:36px;height:36px;object-fit:contain;margin-right:9px}
td input{max-width:100%;width:115px}td form{white-space:nowrap}td form input{width:70px}
.notice{padding:10px 20px;margin-top:14px;background:#184353;color:#ffe3aa}
.end{justify-content:flex-end;margin:18px 0 4px}.end small{margin-right:auto}
@media(max-width:920px){body,button,input,small,p,table{font-size:14px}nav a{padding:10px 16px}
.card,section{padding:10px}td,th{padding:5px}.row{padding:10px}.card input{font-size:18px}header a{margin-left:10px}}
</style><main><header><h1>收益与信号旗</h1><div><a href="/results">近期战绩</a>
<a href="/armory">兵工厂</a><a href="/asymmetric">返回战斗模式　›</a></div></header>"""


def render(state, nonce, message, tab):
    from port_art import ART
    if tab not in dict(TABS):
        tab = 'income'
    profile = rules.profile(state)
    locked, active = profile['locked'], profile['enabled']
    values = profile['values']

    def form():
        return ('<form method="post" action="/rewards?tab={}"><input type="hidden" name="form" value="{}">'
                '<input type="hidden" name="revision" value="{}"><input type="hidden" name="tab" value="{}">'
                ).format(tab, nonce, profile['revision'], tab)

    def button(action, label, primary=False):
        return '<button name="action" value="{}"{}>{}</button>'.format(
            action, ' class="primary"' if primary else '', label)

    def field(key):
        amount = values[key]
        text = ('%.2f' % (amount / 100.)).rstrip('0').rstrip('.') if key in rules.INCOME else str(amount)
        return '<input name="{}" value="{}" maxlength="9"{}>'.format(key, text, ' readonly' if locked else '')

    def icon(key):
        path = '/art/{}.png'.format(key)
        return '<img src="{}" alt="">'.format(path) if path in ART else ''

    html = [STYLE, '<div class="row{}"><div><strong>额外收益{}</strong>　·　参数{}'
            '<small>暂停时保留基础结算、信号旗、经验箱和已有任务。启停使用已保存的方案。</small></div>'
            '<div class="tools">'.format('' if active else ' off', '已启用' if active else '已暂停',
                                        '已锁定' if locked else '可编辑')]
    if locked:
        html.append(form() + button('unlock', '解锁参数') + '</form>')
    html.append(form() + (button('pause', '暂停额外收益') if active else button('enable', '启用额外收益', True))
                + '</form></div></div>')
    if message:
        html.append('<div class="notice">' + message + '</div>')
    html.append('<nav>' + ''.join('<a class="{}" href="/rewards?tab={}">{}</a>'.format(
        'on' if tab == key else '', key, label) for key, label in TABS) + '</nav>')
    wallet = state['wallet']
    if tab == 'flags':
        html.append('<section><h2>收益旗补给　·　余额 <b>{:,}</b> 银币</h2>'
                    '<p>在港口外观页装舰后生效。同项加成相加，装在其他舰船或仅存在仓库中的旗不计。'
                    '沿用离线版装舰规则，战后不自动扣旗。</p>'.format(wallet['credits']))
        html.append('<table><tr><th>信号旗</th><th>收益加成</th><th>库存</th><th>单价（银币）</th><th>购买数量</th></tr>')
        for key, name, price, effects in rules.SIGNALS:
            info = '　'.join('{} +{}%'.format(k, v) for k, v in zip(LABELS, effects) if v)
            html.append(('<tr><td>{}{}</td><td>{}</td><td>{:,}</td><td>{:,}</td><td>{}'
                         '<input type="hidden" name="signal" value="{}">'
                         '<input name="count" value="1" maxlength="3"> {}</form></td></tr>').format(
                             icon('i%d' % key), name, info, state['storage'].get(key, 0), price,
                             form(), key, button('buy', '购买')))
        html.append('</table></section>')
        return (''.join(html) + '</main></html>').encode('utf8')

    html.append('<section>' + form())
    if tab == 'income':
        html.append('<h2>单场结算倍率</h2><p>输入 0 至 100，最多两位小数。1 保持原收益，0 停发该项战斗收益。'
                    '四项分别乘算，舰船经验倍率不会再乘进全局或指挥官经验。</p><div class="boxes">')
        for key, label in zip(rules.INCOME, LABELS):
            html.append('<div class="card"><label>{}</label>{} 倍</div>'.format(label, field(key)))
        html.append('</div>')
        if not locked:
            html.append(button('recommended', '套用推荐　3 / 7 / 12 / 8') +
                        button('classic', '套用旧版　6 / 10 / 10 / 8'))
        html.append('<p>仅调整结算倍率。高级账号、军团、行动基础收益和装舰信号旗仍生效。'
                    '舰船经验同步计入集装箱与经验挑战，基础经验任务不变。</p>')
    elif tab == 'resources':
        daily = rules.today(state, time.time())
        html.append('<h2>每场额外资源</h2><p>达到起发伤害后，用总伤害除以分母，取整后乘每份奖励。'
                    '击杀只取最高一档，胜场奖励另加。两项上限填 0 表示不限。提前返港只计实际伤害和击杀。</p>')
        html.append('<table><tr><th>奖励条件</th>')
        for key, name in zip(rules.CURRENCIES, RESOURCES):
            html.append('<th>{}{}　<b>{:,}</b></th>'.format(icon(key), name, wallet.get(key, 0)))
        html.append('</tr>')
        for name, label in zip(rules.RULES, FIELDS):
            html.append('<tr><td>{}</td>'.format(label) + ''.join(
                '<td>{}</td>'.format(field(key + '_' + name)) for key in rules.CURRENCIES) + '</tr>')
        html.append('<tr><td>今日战斗资源已领</td>' + ''.join(
            '<td>{:,}</td>'.format(daily.get(key, 0)) for key in rules.CURRENCIES) + '</tr></table>'
            '<small>每天北京时间零点重计，首通、挑战和箱子不占此额度。</small>')
    elif tab == 'operations':
        from operation_center import CATALOG
        html.append('<h2>行动基础收益与首通</h2><p>基础收益作用于银币和三种经验，每档可填 0 至 500%。'
                    '每个等级的每张行动卡单独计首通。暂停、提前返港和失败都不会用掉首通。</p>'
                    '<table><tr><th>行动等级</th><th>已首通</th><th>基础收益 %</th>'
                    '<th>首通金币</th><th>首通煤炭</th><th>首通钢铁</th></tr>')
        pending = []
        for band in BRACKETS:
            cards = available(band)
            unclaimed = [k for k in cards if choice(band, k) not in state.get('operationClears', [])]
            pending.append('<p><b>{}</b>　{}</p>'.format(band.label, '　'.join(
                '<a href="/newport?band={}&amp;action={}">{}</a>'.format(band.key, k, CATALOG[k][1])
                for k in unclaimed) or '已全部首通'))
            html.append('<tr><td>{}　{}</td><td>{} / {}</td>'.format(band.label, band.title, len(cards)-len(unclaimed), len(cards)) +
                        ''.join('<td>{}</td>'.format(field(band.key + '_' + key))
                                for key in ('rate',) + rules.CURRENCIES) + '</tr>')
        html.append('</table><p>军团编队银币分成　{} %　<a href="/division">管理编队　›</a></p>'.format(field('share')))
        html.append('<small>玩家有伤害或击杀并完成战斗后，按出战军团成员的伤害和击杀折算基础银币，'
                    '取 0 至 100%。分成不再叠加倍率，银币倍率为 0 时停发。</small>')
    if not locked:
        html.append('<div class="tools end"><small>切换页面或启停前请先保存。锁定后仍可暂停。</small>' +
                    button('lock', '保存并锁定全部参数') + button('save', '保存本页', True) + '</div>')
    html.append('</form></section>')
    if tab == 'operations':
        html.append('<section><h2>尚未首通　·　选择行动查看简报</h2>' + ''.join(pending) + '</section>')
    if tab == 'income':
        sample = '　'.join('{} +{:,}'.format(label, rules.resource(values, key, 50000, 3, True))
                          for key, label in zip(rules.CURRENCIES, RESOURCES))
        html.append('<section><h2>已保存方案预览</h2><p>胜利、50,000 伤害、击沉 3 艘　·　'
                    '启用后额外获得 <b>{}</b>（未扣每日限额）。</p>'.format(sample))
        html.append('<p>经验箱独立掉落　·　' + '　/　'.join(
            '第 {} 箱 {}% 得 {} 金币'.format(i + 1, chance, amount)
            for i, (chance, amount) in enumerate(port_boxes.XP_GOLD)) + '</p>'
            '<small>所有超级集装箱有 {}% 概率获得 {:,} 金币。经验箱升级后未中奖仍可获得对应保底，'
            '两笔不叠加。保留原掉落，额外金币通过港口通知显示。</small></section>'.format(
                port_boxes.SUPER_GOLD_CHANCE, port_boxes.SUPER_GOLD))
    return (''.join(html) + '</main></html>').encode('utf8')
