# coding: utf-8
"""Single-player local clan. The web handler owns form nonces and DB commits."""
from __future__ import unicode_literals
import cgi
import json
import os
import re
import time
import unicodedata
from native_bootstrap import player_name


with open(os.path.join(os.path.dirname(os.path.abspath(__file__.decode('mbcs' if os.name=='nt' else 'utf-8') if isinstance(__file__,bytes) else __file__)), 'data', 'clan.json'), 'rb') as f:
    FACILITIES = json.load(f)
BY_CODE = {row['code']: row for row in FACILITIES}
NAMES = {
    'dry_dock': ('干船坞', '维护费用'), 'shipbuilding_factory': ('造船厂', '购舰费用'),
    'headquarters': ('军团总部', '成员上限'), 'academy': ('海军学院', '指挥官经验'),
    'coal_yard': ('煤炭港', '煤炭收益'), 'steel_yard': ('钢铁港', '钢铁收益'),
    'university': ('海军大学', '战舰经验'), 'design_department': ('设计局', '全局经验'),
    'monument': ('海战纪念柱', '基地装饰'),
}
# Only this independent daily supply and silver-to-oil exchange are offline
# additions. The upgrade prices, applicable tiers and modifiers come from 1219756.
SUPPLY = (
    ('dry_dock', 'credits', '银币', 10000), ('design_department', 'freeXP', '全局经验', 100),
    ('academy', 'eliteXP', '精英指挥官经验', 500), ('coal_yard', 'coal', '煤炭', 50),
    ('steel_yard', 'steel', '钢铁', 5),
)
DONATIONS = (100, 300, 700, 1000, 10000, 100000)
CREDITS_PER_OIL = 100
LEGACY = {'dock': 'shipbuilding_factory', 'design': 'design_department'}


def _today():
    return (int(time.time()) + 8 * 3600) // 86400


def _date(day):
    return time.strftime(b'%Y-%m-%d', time.gmtime(day * 86400)).decode('ascii')


def _text(value):
    if isinstance(value, unicode):
        return value
    if isinstance(value, str):
        try:
            return value.decode('utf-8')
        except UnicodeDecodeError:
            pass
    raise ValueError('请使用有效的中文或英文文本。')


def _field(params, key, default=None):
    if key not in params and default is not None:
        return default
    values = params.get(key)
    if not isinstance(values, list) or len(values) != 1:
        raise ValueError('请填好表单再提交。')
    return _text(values[0]).strip()


def _escape(value):
    return cgi.escape(_text(value), quote=True).replace("'", '&#39;')


def _identity(params):
    tag = _field(params, 'tag')
    if not re.match(r'^[a-zA-Z0-9]{2,5}\Z', tag):
        raise ValueError('标签需由 2 至 5 位英文字母或数字组成。')
    name = _field(params, 'name')
    if not 2 <= len(name) <= 32 or any(unicodedata.category(ch).startswith('C') for ch in name):
        raise ValueError('军团名称需为 2 至 32 个可显示字符。')
    about = _field(params, 'about', '').replace('\r\n', '\n').replace('\r', '\n')
    if len(about) > 160 or any(ch != '\n' and unicodedata.category(ch).startswith('C') for ch in about):
        raise ValueError('军团介绍最多 160 个可显示字符。')
    return dict(tag=tag.upper(), name=name, about=about)


def _benefits(clan):
    return [(key, label, rate * _level(clan, code))
            for code, key, label, rate in SUPPLY if _level(clan, code)]


def _level(clan, code):
    base = clan.get('base', {})
    if code in base:
        return base[code]
    return next((base.get(alias, 0) for alias, current in LEGACY.items() if code == current), 0)


def modifier(state, code, ship_level=None):
    """Newest applicable level overrides the previous value for that tier."""
    levels = BY_CODE[code]['levels']
    for stage in reversed(levels[:_level(state.get('localClan', {}), code)]):
        if stage['low'] is None or ship_level is not None and stage['low'] <= ship_level <= stage['high']:
            return stage['value']
    return 0


def purchase_cost(state, shipLevel, costCR):
    discount = modifier(state, 'shipbuilding_factory', shipLevel)
    return costCR * (100 - discount) // 100


def capacity(state):
    # Headquarters I raises the initial 30 places to 35, including the player.
    return modifier(state,'headquarters') or 30


def _summary(benefits):
    return '　'.join('{} {:,}'.format(label, amount) for _, label, amount in benefits)


def apply(state, params):
    """Validate a single POST and mutate the passed state only after acceptance."""
    action = _field(params, 'action')
    clan = state.get('localClan')
    if action == 'create':
        if clan:
            raise ValueError('已加入本机军团。')
        clan = _identity(params)
        clan.update(founded=_today(), oil=0, contributed=0, base={})
        state['localClan'] = clan
        return '本机军团已创建。可免费刷新候选人，使用煤炭招募 AI 成员。'
    if not clan:
        raise ValueError('请先创建本机军团。')
    if action == 'edit':
        clan.update(_identity(params))
        return '军团资料已保存。'
    if action == 'donate':
        value = _field(params, 'oil')
        if value not in [str(n) for n in DONATIONS]:
            raise ValueError('请选择页面列出的捐献数量。')
        oil = int(value)
        cost = oil * CREDITS_PER_OIL
        if state['wallet']['credits'] < cost:
            raise ValueError('银币不足，未扣款。')
        state['wallet']['credits'] -= cost
        clan['oil'] += oil
        clan['contributed'] += oil
        return '已捐献 {:,} 银币，基地获得 {:,} 石油。'.format(cost, oil)
    if action == 'build':
        code = _field(params, 'facility')
        code = LEGACY.get(code, code)
        if code not in BY_CODE:
            raise ValueError('请选择有效的基地设施。')
        level = _level(clan, code)
        levels = BY_CODE[code]['levels']
        if level >= len(levels):
            raise ValueError('该设施已达到最高等级。')
        if _field(params, 'level') != str(level):
            raise ValueError('设施等级已变化，请重新确认。')
        cost = levels[level]['cost']
        if clan['oil'] < cost:
            raise ValueError('石油不足，请先捐献银币。')
        clan['oil'] -= cost
        clan['base'][code] = level + 1
        return '{}已升至 {} 级，消耗 {:,} 石油。'.format(NAMES[code][0], level + 1, cost)
    if action == 'claim':
        day = _today()
        if state.get('localClanClaimDay', -1) >= day:
            raise ValueError('今天已领取基地补给。')
        benefits = _benefits(clan)
        if not benefits:
            raise ValueError('请先建造干船坞、设计局、海军学院、煤炭港或钢铁港。')
        for key, _, amount in benefits:
            if state['wallet'].get(key, 0) + amount > 0xffffffff:
                raise ValueError('领取后将超过本机钱包上限。')
        for key, _, amount in benefits:
            state['wallet'][key] = state['wallet'].get(key, 0) + amount
        # Keep the date on the account so re-creating a clan cannot reset it.
        state['localClanClaimDay'] = day
        return '已领取今日补给。' + _summary(benefits)
    if action == 'disband':
        if (_field(params, 'confirm', '') != 'yes' or
                _field(params, 'confirmTag', '').upper() != _text(clan['tag'])):
            raise ValueError('请勾选解散确认，并输入当前军团标签。')
        del state['localClan']
        return '已退出并解散本机军团。已领补给仍保留在钱包中。'
    raise ValueError('未知的军团操作。')


def _form(nonce, action, contents):
    return ('<form method="post" action="/roster" accept-charset="UTF-8">'
            '<input type="hidden" name="form" value="{}">'
            '<input type="hidden" name="action" value="{}">{}'
            '</form>').format(_escape(nonce), action, contents)


def _identity_form(nonce, clan):
    return _form(nonce, 'edit' if clan else 'create', '''
        <label>军团标签　<small>2 至 5 位英文字母或数字</small>
          <input name="tag" maxlength="5" required value="{}" placeholder="例如 SEA"></label>
        <label>军团名称　<small>2 至 32 个字符</small>
          <input name="name" maxlength="32" required value="{}" placeholder="输入名称"></label>
        <label>军团介绍　<small>选填，最多 160 字</small>
          <textarea name="about" maxlength="160" rows="3">{}</textarea></label>
        <button>{}</button>'''.format(
            _escape(clan.get('tag', '')), _escape(clan.get('name', '')),
            _escape(clan.get('about', '')), '保存资料' if clan else '免费创建军团'))


STYLE = '''<style>
.clan{color:#e6f3f6;font-size:14px;line-height:1.5;overflow-wrap:break-word;background:#102936;
 background:linear-gradient(95deg,rgba(4,21,30,.93),rgba(7,32,45,.5)),url(/art/bg-clan.jpg) center/cover;
 border:1px solid #426774;padding:15px;min-height:383px}
.clan *{box-sizing:border-box;border-radius:0}.clan form{margin:0}
.clan button,.clan select{color:#f1fffe;font:inherit;border:1px solid #3d988d;
 background:linear-gradient(#176a65,#12514f);padding:5px 12px;float:none;cursor:pointer}
.clan select{background:#13303a;border-color:#54717c}
.clan button:hover{background:#1f8379}.clan button:disabled{background:#233c45;color:#97acb5;border-color:#45616e;cursor:default}
.clan label{display:block;margin:8px 0}.clan small{font-size:13px;color:#a7c5d0}
.clan input:not([type=checkbox]),.clan textarea{display:block;margin-top:4px;padding:7px;width:100%;
 background:#071e2a;border:1px solid #4d7681;color:#f2faf8;font:inherit}
.clan input:focus,.clan textarea:focus{outline:1px solid #4ed2c2}
.clan .mark{font-size:24px;font-weight:400;line-height:1.4;margin-bottom:8px}
.clan .mark b,.clan b{color:#f5c476;font-weight:500}
.clan .entry{display:flex;align-items:center;justify-content:space-between;max-width:980px;margin:auto}
.clan .welcome{width:49%;padding:6px 24px}.clan .enter{width:47%;padding:12px 20px;
 background:rgba(5,27,37,.87);border:1px solid #547784;border-top:2px solid #66c9bc}
.clan .enter button{width:100%;height:39px;margin:4px 0}
.clan .edit{max-width:540px}.clan .intro{white-space:pre-wrap;margin:8px 0}
.clan .leave button{background:#763a37;border-color:#b57768}
.clan .leave button:hover{background:#a24c44}.clan summary{cursor:pointer;color:#9ae1d7}
.clan .symbol{height:28px;width:28px;object-fit:contain;vertical-align:middle;margin:-4px 3px 0 0}
.clan .panel{display:flex;align-items:flex-start}
.clan .sidebar{width:26%;padding:8px 16px 5px 3px}
.clan .buildings{width:74%;display:flex;flex-wrap:wrap}
.clan .facility{width:32.3%;margin:0 0 8px 1%;background:rgba(5,25,36,.88);
 border:1px solid #426774;padding:9px 12px}
.clan .facility:hover{border-color:#60c9bd;background:rgba(8,42,50,.95)}
.clan .title{font-size:16px;font-weight:500}.clan .rank{float:right;color:#a7c5d0}
.clan .effect{padding:4px 0;color:#f4d59c;font-size:13px}
.clan .facility button{width:100%;padding:3px 5px}.clan .bars{display:flex;margin:6px 0 1px}
.clan .bars i{height:3px;flex:1;margin-right:3px;background:#41616f}.clan .bars .lit{background:#56d6bf}
.clan .line{padding:9px 0;border-top:1px solid #365765;margin-top:8px}
.clan .summary{padding:9px 12px;background:rgba(3,22,30,.73);border:1px solid #425f6c;margin-top:8px}
.clan .summary table{font-size:13px;border-collapse:collapse;width:100%;margin:8px 0}
.clan td,.clan th{text-align:left;padding:4px;border-bottom:1px solid #254758}
.clan .oil button{width:100%;margin-top:5px}.clan .oil select{width:100%;margin:6px 0 0}
.clan .value{color:#66dbc3}.clan .take{float:right}.clan .supply{overflow:hidden}
@media(max-width:900px){.clan .facility{width:49%}.clan .sidebar{width:32%}.clan .buildings{width:68%}}
@media(max-width:660px){.clan .panel,.clan .entry{display:block}.clan .enter,.clan .welcome,
.clan .sidebar,.clan .buildings{width:100%}.clan .facility{width:100%;margin-left:0}}
</style>'''


def _icon(key):
    return '<img class="symbol" src="/art/{}.png" alt="">'.format(key.lower())


def _effect(row, stage):
    code = row['code']
    caption = NAMES[code][1]
    if code == 'monument':
        return '海战纪念柱 · 仅装饰'
    if code == 'headquarters':
        return '成员上限 {} 人'.format(stage['value'])
    scope = '{}–{} 级 '.format(stage['low'], stage['high']) if stage['low'] else ''
    sign = '−' if row['bonus'].endswith('_discount') else '+'
    return '{}{} {}{}%'.format(scope, caption, sign, stage['value'])


def _facility(clan, nonce, row):
    code, stages = row['code'], row['levels']
    level = _level(clan, code)
    if level < len(stages):
        stage = stages[level]
        cost = stage['cost']
        title = ('升级' if level else '建造') + ('　{:,} 石油'.format(cost) if cost else '　免费')
        control = _form(nonce, 'build',
            '<input type="hidden" name="facility" value="{}"><input type="hidden" name="level" value="{}">'
            '<button {}>{}</button>'.format(code, level, 'disabled' if clan['oil'] < cost else '', title))
        effect = '下级　' + _effect(row, stage)
    else:
        control = '<button disabled>已达最高等级</button>'
        effect = _effect(row, stages[-1])
    bars = ''.join('<i class="{}"></i>'.format('lit' if i < level else '') for i in range(len(stages)))
    return '''<div class="facility"><span class="rank">{} / {}</span><span class="title">{}</span>
        <div class="bars">{}</div><div class="effect">{}</div>{}</div>'''.format(
            level, len(stages), NAMES[code][0], bars, effect, control)


def _rules(clan):
    rows = []
    for facility in FACILITIES:
        code = facility['code']
        level = _level(clan, code)
        for i, stage in enumerate(facility['levels'], 1):
            status = '已建成' if i <= level else '可建设' if i == level + 1 and clan['oil'] >= stage['cost'] else (
                '石油不足' if i == level + 1 else '需先完成上一级')
            rows.append('<tr><td>{}</td><td>{}</td><td>{:,}</td><td>{}</td><td>{}</td></tr>'.format(
                NAMES[code][0], i, stage['cost'], _effect(facility, stage), status))
    return '''<details class="summary"><summary>设施等级与原版加成　/　查看全部 40 级</summary>
        <p>各设施独立升级。同一舰级按已建成的最高适用等级计算，百分比不叠加。
        造船厂折扣适用于科技树银币购舰，预览显示原价，实际扣款时结算。
        海军大学增加战舰经验，设计局增加全局经验，海军学院增加指挥官经验，均在对局结束时结算。
        军团总部提高成员上限，军团长占用一席。其余原版百分比仅供查看，基地补给按「本机补给规则」计算。</p>
        <table><tr><th>设施</th><th>等级</th><th>石油</th><th>原版效果</th><th>条件</th></tr>{}</table>
        </details>'''.format(''.join(rows))


def render(state, nonce, message=''):
    """Unicode fragment for the local browser, no scripts or remote assets."""
    parts = [STYLE, '<div class="clan">']
    if message:
        parts.append('<strong>{}</strong>'.format(_escape(message)))
    clan = state.get('localClan')
    if not clan:
        parts.append('''<div class="entry"><div class="welcome">
          <small>单人模式　 /　 海军基地</small>
          <div class="mark">建立你的<b>军团</b></div>
          <div>担任军团长，建设九类设施。造船厂提供科技树购舰折扣，海军大学、设计局和海军学院提高对局经验收益。</div>
          <div class="line">{} 捐献银币，积累石油</div>
          <div>{} {} 建设资源港，领取每日补给</div>
          <div class="line"><small>仅保存在本机测试档中。免费创建，无需联网或邀请其他成员。</small></div>
          </div><div class="enter">{}</div></div></div>'''.format(
              _icon('oil'), _icon('coal'), _icon('steel'), _identity_form(nonce, {})))
        return ''.join(parts)
    import port_division
    deployed=len(port_division.active(clan))
    parts.append('''<div class="panel"><div class="sidebar"><small>海军基地　 /　 本机单人军团</small>
        <div class="mark"><b>[{}]</b>　{}</div>
        <small>成立于 {}　·　成员 {} / {} 人</small>
        <div class="line"><a href="/roster?view=team" style="color:#83f5de">{} {} / {}　·　预备 {}　›</a>
        <br><a href="/roster?view=recruit" style="color:#83f5de">招募 AI 成员　›</a></div>
        <div class="line">{}　<span class="value">军团长</span>
        <br><small>个人累计贡献　{:,} 石油</small></div>
        <div class="line">{} 可用石油　<b>{:,}</b></div><div class="oil">'''.format(
            _escape(clan['tag']), _escape(clan['name']), _date(clan['founded']),
            1+len(clan.get('officers',[])),capacity(state),
            '暂停派遣' if clan.get('standby') else '出战',deployed,port_division.LIMIT,
            len(clan.get('officers',[]))-deployed,_escape(player_name(state)),
            clan['contributed'], _icon('oil'), clan['oil']))
    parts.append(_form(nonce, 'donate', '<select name="oil">' + ''.join(
        '<option value="{}">{:,} 银币　兑换 {:,} 石油</option>'.format(n, n*CREDITS_PER_OIL, n)
        for n in DONATIONS) + '</select><button>捐献银币</button>'))
    discount = modifier(state, 'shipbuilding_factory', 1)
    if discount:
        level = _level(clan, 'shipbuilding_factory')
        upper = BY_CODE['shipbuilding_factory']['levels'][level - 1]['high']
        parts.append('<div class="effect">I–{} 级购舰 −{}%　<small>结算时生效</small></div>'.format(
            {6: 'VI', 8: 'VIII', 10: 'X'}[upper], discount))
    parts.append('''<small>离线兑换价　100 银币换 1 石油，捐献后无法退还。</small></div>
      <div class="line"><small>科技树购舰预览显示原价，造船厂折扣在扣款时生效。战舰、全局和指挥官经验加成在对局结束时生效。</small></div>
      </div><div class="buildings">''')
    parts.extend(_facility(clan, nonce, row) for row in FACILITIES)
    parts.append('</div></div>')
    benefits = _benefits(clan)
    claimed = state.get('localClanClaimDay', -1) >= _today()
    parts.append('<div class="summary supply"><div class="take">' + _form(nonce, 'claim',
        '<button {}>{}</button>'.format('disabled' if claimed or not benefits else '',
                                       '今天已领取' if claimed else '领取今日补给')) + '</div>')
    parts.append('<span class="title">离线基地补给</span>　' + (
        '　'.join('{}{} <b>{:,}</b>'.format(_icon(k), label, n) for k, label, n in benefits)
        if benefits else '<small>建造干船坞、设计局、海军学院、煤炭港或钢铁港即可领取。</small>'))
    parts.append('''<details><summary>本机补给规则</summary>
        <small>独立于战斗结算。干船坞每级增加 10,000 银币，设计局每级 100 全局经验，海军学院每级 500 精英指挥官经验，
        煤炭港每级 50 煤炭，钢铁港每级 5 钢铁。每个存档每天领取一次，北京时间零点刷新，未领不累积。</small>
        </details></div>''')
    parts.append(_rules(clan))
    parts.append('''<details class="summary"><summary>军团资料与成员　/　编辑名称、标签和介绍</summary>
        <div class="intro">{}</div><div class="edit">{}</div></details>'''.format(
        _escape(clan['about'] or '暂无军团介绍'), _identity_form(nonce, clan)))
    parts.append('<details class="summary leave"><summary>退出并解散军团</summary><div class="edit">'
                 '<p>退出后将永久删除军团、AI 成员及战绩、基地、贡献记录和剩余石油，已捐献的银币不会退回。</p>')
    parts.append(_form(nonce, 'disband',
        '<label>输入当前军团标签 <b>{}</b> 确认<input name="confirmTag" maxlength="5" required></label>'
        '<label><input type="checkbox" name="confirm" value="yes" required> 我确认解散军团并放弃剩余石油</label>'
        '<button>确认解散</button>'.format(_escape(clan['tag']))))
    parts.append('</div></details></div>')
    return ''.join(parts)
