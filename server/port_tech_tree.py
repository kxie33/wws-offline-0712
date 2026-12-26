# coding: utf-8
"""15.11 research paths and their playable counterparts in the 1219756 dock."""
from __future__ import unicode_literals

import cgi
import json
import os

from native_bootstrap import ROOT
import port_ships
from port_ships import SHIPS
from ship_extensions import PACKAGE


with open(os.path.join(ROOT, 'data', 'modern-tech-tree.json'), 'rb') as stream:
    tree = json.load(stream)
SHIPS_1511 = tree['ships']
ROUTES = port_ships.NATIVE_RESEARCH
for row in ROUTES.values():
    ship = SHIPS_1511[row['code']]
    ship.update(xp=row['xp'],credits=row['credits'])
TECH_TARGETS = {code: ship for code, ship in SHIPS_1511.items() if ship.get('scope') or ship['id'] in ROUTES}
GOLD_TARGETS = {code:ship for code,ship in tree.get('goldShips',{}).items() if ship['id'] not in ROUTES}
SUPPLEMENTAL = PACKAGE.get('port', {})
COUNTRIES = {
    'Commonwealth': '联邦', 'Europe': '欧洲', 'France': '法国', 'Germany': '德国',
    'Italy': '意大利', 'Japan': '日本', 'Netherlands': '荷兰', 'Pan_America': '泛美',
    'Pan_Asia': '泛亚', 'Russia': '苏联', 'Spain': '西班牙', 'USA': '美国', 'United_Kingdom': '英国',
}
CLASSES = {'AirCarrier': '航空母舰', 'Battleship': '战列舰', 'Cruiser': '巡洋舰',
           'Destroyer': '驱逐舰', 'Submarine': '潜艇'}
TIERS = ('', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI')
PAN_CRUISERS = ['PVSC%03d'%n for n in range(101,111)]
PAN_DESTROYERS = ['PVSD0%d'%i for i in range(13,20)] + ['PVSD010']
PAN_BATTLESHIPS = ['PVSB018','PVSB019','PVSB010']
if not all(code in TECH_TARGETS and ROUTES.get(TECH_TARGETS[code]['id'],{}).get('code')==code
           for code in PAN_CRUISERS):
    PAN_CRUISERS = []


def shop_lines():
    """Only expose lines backed by complete native routes on this installation."""
    lines = {}
    if PAN_CRUISERS:
        groups = [('巡洋舰',PAN_CRUISERS)]
        if set(PAN_DESTROYERS + PAN_BATTLESHIPS) == {
                r['code'] for r in ROUTES.values() if r.get('region')=='Pan_America'}:
            groups.extend([('驱逐舰',PAN_DESTROYERS),('战列舰',PAN_BATTLESHIPS)])
        lines['pan-america'] = ('Pan_America','泛美',groups)
    for region,page,groups in (
            ('Europe','波兰',[('驱逐舰',['PWSC101']+['PWSD1%02d'%i for i in range(2,12)]),
                              ('驱逐舰分支',['PWSD2%02d'%i for i in range(5,11)]),
                              ('战列舰',['PWSB01%d'%(i%10) for i in range(4,11)])]),
            ('Netherlands','德国',[('巡洋舰',['PHSC1%02d'%i for i in range(1,11)]),
                                   ('巡洋舰分支',['PHSC018','PHSC019','PHSC010'])]),
            ('Spain','意大利',[('巡洋舰',['PSSC1%02d'%i for i in range(1,11)])])):
        codes = {code for _,group in groups for code in group}
        if codes == {r['code'] for r in ROUTES.values() if r.get('region')==region}:
            if all(SHIPS[TECH_TARGETS[code]['id']]['nation']==region for code in codes):
                page = COUNTRIES[region]
            lines[region.lower()] = (region,page,groups)
    return lines


SHOP_LINES = shop_lines()


def display_name(ship):
    # The reference list and port do not always assign a code to the same hull.
    from port_catalog import text
    return text('IDS_'+ship['name'].upper()) or ship['title']


def ship_label(code):
    ship = SHIPS_1511[code] if code in SHIPS_1511 else GOLD_TARGETS[code]
    return '%s %s' % (TIERS[ship['tier']], display_name(ship))


def parent_link(code):
    label = cgi.escape(ship_label(code))
    if code in TECH_TARGETS:
        return '<a href="#%s">%s</a>' % (code, label)
    return label


# In the 15.08 catalog some RTS carriers use the old research economy
# but have no incoming edge in the modern tech tree. Use port IDs: several
# 15.08 codes are reused by a different ship in the 15.11 reference table.
_tree_ids = {(code,row['id']) for code,row in TECH_TARGETS.items()}
_linked = {target for row in SHIPS.values() for mod in row['modules'].values()
           for target in mod['nextShips']}
EXTRA_RTS = {int(sid):ship for sid,ship in SUPPLEMENTAL.items()
             if ship['species']=='AirCarrier' and ship['group']=='upgradeable'
             and (ship['index'],int(sid)) not in _tree_ids and int(sid) not in _linked
             and ship['costXP']>0 and ship['costCR']>0}


def carrier_section(state, dock, nonce):
    from port_web import title
    lines = ['<h2 id="side-carriers">扩展航母 · RTS</h2>',
             '<p>使用全局经验研发，使用银币购买。沿用旧版编队指挥与投弹操作。</p>',
             '<table><thead><tr><th>舰船</th><th>编号</th><th>状态</th></tr></thead><tbody>']
    for sid,ship in sorted(EXTRA_RTS.items(),key=lambda pair:(pair[1]['level'],pair[1]['index'])):
        if dock.get(sid,(False,))[0]:
            action = '已入港'
        else:
            buy = sid in dock
            label = ('购买 · %s 银币' % format(ship['costCR'],',') if buy else
                     '研发 · %s 全局经验' % format(ship['costXP'],','))
            action = ('<form method="post" action="/tech-tree#rts-%d">'
                      '<input type="hidden" name="form" value="%s">'
                      '<input type="hidden" name="ship" value="rts-%d">'
                      '<button name="operation" value="%s">%s</button></form>') % (
                          sid,nonce,sid,'buy' if buy else 'research',label)
        lines.append('<tr id="rts-%d"><th><img src="/art/s%d.png" width="107" height="63" alt="">'
                     '%s %s</th><td>%s</td><td>%s</td></tr>' % (
                         sid,sid,TIERS[ship['level']],title(ship),ship['index'],action))
    return ''.join(lines)+'</tbody></table>'


def installed_id(ship):
    if ship['group'] != 'earlyAccess':
        if str(ship['id']) in SUPPLEMENTAL:
            return ship['id']
        return ship['native']


def editor_parents(sid):
    """Only for F9's full-branch unlock. Never create an uninstalled ship.

    Some intervening nodes (e.g. PASA028) may be absent or offered only
    in the premium shop. Walk past those nodes to the nearest
    playable parent. Regular research still checks the normal prerequisites.
    """
    if str(sid) not in SUPPLEMENTAL:
        return []
    spec=TECH_TARGETS.get(SHIPS[sid]['index'])
    if not spec or spec['id']!=sid or spec['species']!='AirCarrier':
        return []
    pending=[spec]
    seen=set()
    while pending:
        next_level=[]
        options=[]
        for child in pending:
            if child['id'] in seen:
                continue
            seen.add(child['id'])
            for code,required in sorted(child['parents'].items()):
                parent=SHIPS_1511[code]
                pid=installed_id(parent)
                if pid is None or (pid in SHIPS and SHIPS[pid]['group']=='special'):
                    next_level.append(parent)
                    continue
                if pid not in SHIPS or SHIPS[pid]['group'] not in port_ships.TREE_GROUPS:
                    continue
                fitted=SHIPS[pid]['modules']
                kinds={m['kind'] for m in parent['modules'].values() if m['id'] in required}
                mids=[int(m) for m in required if str(m) in fitted]
                if not mids:
                    # Renamed RTS hulls have their own original module IDs.
                    mids=[int(m) for m,v in fitted.items() if v['type'] in kinds]
                if mids:
                    mid=max(mids,key=lambda m:(len(list(port_ships._chain(fitted,m))),-m))
                    options.append((not fitted[str(mid)]['prev'],pid,mid))
        if options:
            return options
        pending=next_level
    return []


def available_parents(ship, dock, storage):
    if ship['id'] in ROUTES:
        row = ROUTES[ship['id']]
        parent = row['parent']
        if parent and parent in dock:
            mid = row['module']
            if not SHIPS[parent]['modules'][str(mid)]['prev'] or mid in storage:
                yield next(iter(ship['parents'])),parent
        return
    for code, modules in sorted(ship['parents'].items()):
        parent = SHIPS_1511[code]
        sid = installed_id(parent)
        if sid not in dock and parent['historical'] in dock:
            sid = parent['historical']
        if sid not in dock:
            continue
        fitted = SHIPS[sid]['modules']
        # A renamed RTS entry can use the same class of prerequisite module
        # while its 1219756 module has a different ID.
        exact = [str(mid) for mid in modules if str(mid) in fitted]
        kinds = {record['kind'] for record in parent['modules'].values() if record['id'] in modules}
        allowed = exact or [mid for mid, record in fitted.items() if record['type'] in kinds]
        if not modules or any(not fitted[mid]['prev'] or int(mid) in storage for mid in allowed):
            yield code, sid


def field(params, name):
    values = params.get(name, [])
    if len(values) != 1:
        raise ValueError('Missing or repeated ship field')
    return values[0]


def apply(state, params):
    code = field(params, 'ship')
    if code.startswith('rts-'):
        sid = int(code[4:])
        ship = EXTRA_RTS[sid]
        operation = field(params,'operation')
        if operation=='research':
            port_ships.complete_research(state,sid,None,ship['costXP'],True)
            return '航母已研发，可以使用银币购买。'
        if operation=='buy':
            port_ships.purchase(state,sid,ship['costCR'])
            return '航母已入港。'
        raise ValueError('Invalid carrier operation')
    ship = TECH_TARGETS[code]
    sid = installed_id(ship)
    if sid in EXTRA_RTS:
        raise ValueError('Use the dedicated RTS entry')
    if sid in SHIPS and SHIPS[sid]['group']=='special':
        raise ValueError('This ship is available from the premium shop')
    if sid is None:
        raise ValueError('No native ship for this line entry')
    operation = field(params, 'operation')
    if sid in ROUTES and operation in ('module-research','module-fit'):
        key = field(params,'module')
        if key not in ROUTES[sid].get('upgrades',{}):
            raise ValueError('Unknown research module')
        fit = operation=='module-fit'
        port_ships.apply(state,'BuyAndInstallUserComponent' if fit else 'ExploreUserComponent',
                         dict(shipID=sid,ucID=int(key)))
        return '配件已安装' if fit else '配件已研发'
    if sid in ROUTES and operation in ('research','unlock-super'):
        if operation!='research':
            raise ValueError('Use regular research for a connected branch')
        args = dict(shipID=sid)
        if ROUTES[sid]['parent']:
            choices = dict(available_parents(ship,dict(state['ships']),state['storage']))
            code = field(params,'parent')
            if code not in choices:
                raise ValueError('Missing predecessor or required module')
            args['prevShipID'] = choices[code]
        port_ships.apply(state,'ExploreShip' if 'prevShipID' in args else 'ExploreRootShip',args)
        return '舰船已研发'
    if operation == 'unlock-super' and sid in port_ships.SUPERSHIPS:
        if sid in dict(state['ships']):
            raise ValueError('Ship already researched')
        port_ships.unlock_branch(state, sid)
        return '已完成离线研发，可用银币购买。'
    if operation == 'buy':
        port_ships.purchase(state, sid, ship['credits'])
        if sid in port_ships.SUPERSHIPS:
            import port_crew
            port_crew.apply(state, 'HireDefaultCrew', {'shipID': sid})
            return '超级战舰已入港，初始指挥官已就位。'
        return '舰船已入港'
    if operation != 'research':
        raise ValueError('Unknown ship operation')
    previous = None
    if ship['group'] != 'start':
        choices = dict(available_parents(ship, dict(state['ships']), state['storage']))
        previous = choices[field(params, 'parent')]
    port_ships.complete_research(state, sid, previous, ship['xp'], True)
    return '舰船已研发'


def compatibility(ship, dock):
    if ship['group'] == 'earlyAccess':
        return '15.11 抢先体验'
    if str(ship['id']) in SUPPLEMENTAL:
        row = dock.get(ship['id'])
        if ship['id'] in port_ships.SUPERSHIPS:
            return '已入港' if row and row[0] else '已研发' if row else '已接入 · %s 银币' % format(ship['credits'], ',')
        if ship['historical']:
            status = '已入港' if row and row[0] else '已研发' if row else '已接入'
            historic = SHIPS[ship['historical']]
            pending = ship['parents'] and all(installed_id(SHIPS_1511[parent]) is None
                                              and SHIPS_1511[parent]['historical'] is None
                                              for parent in ship['parents'])
            suffix = '，等待前置舰船接入' if pending and not row else ''
            return '0.7.12 有旧 RTS 航母配置（%s 级） · 新版编号%s%s' % (TIERS[historic['level']], status, suffix)
        if ship['id'] in ROUTES and not row:
            return '科技树已接入 · %s 经验' % format(ship['xp'], ',')
        return '0.7.12 已入港' if row and row[0] else '已研发' if row else '0.7.12 已接入'
    if ship['native'] is not None:
        if not ship['sharedHullModules']:
            return '已有舰船编号，缺少同编号舰体配件'
        if ship['native'] in dock:
            return '0.7.12 已入港' if dock[ship['native']][0] else '0.7.12 已研发'
        return '0.7.12 科技树舰船'
    if ship['historical'] is not None:
        old = SHIPS[ship['historical']]
        row = dock.get(ship['historical'])
        status = '，已入港' if row and row[0] else '，已研发' if row else ''
        return '有旧 RTS 航母（%s 级，%s%s）' % (TIERS[old['level']], old['index'], status)
    return '缺少 0.7.12 舰体与战斗适配'


def gold_compatibility(ship, dock):
    sid = installed_id(ship)
    if sid is None:
        if any(model['sharedPath'] for hull in ship.get('models', {}).values() for model in hull):
            return '有同路径旧版舰体，待适配配装或等级'
        return '缺少 0.7.12 舰体与战斗适配'
    if sid in EXTRA_RTS:
        return '<a href="#rts-%d">扩展航母 · RTS</a>' % sid
    if dock.get(sid, (False,))[0]:
        return '0.7.12 已入港'
    old = SHIPS[sid]
    from port_arsenal import SHIP_IDS
    if sid in SHIP_IDS:
        return '<a href="/armory">兵工厂兑换</a>'
    if port_ships.shop_eligible(old):
        if sid in port_ships.AZUR_CREWS:
            return '0.7.12 舰体、联动涂装、首购舰长及角色语音 · <a href="/shop">高级商店</a>'
        if str(sid) in SUPPLEMENTAL and ship['historical']:
            source = '0.7.12 RTS' if ship['species'] == 'AirCarrier' else '0.7.12 原始舰体与涂装'
            return '%s · <a href="/shop">高级商店</a>' % source
        return '<a href="/shop">0.7.12 高级商店</a>'
    return '沿用 0.7.12 原有舰船类别'


def actions(ship, code, state, dock, nonce):
    sid = installed_id(ship)
    if sid is None or dock.get(sid, (False,))[0]:
        return ''
    if sid in EXTRA_RTS:
        return '<a href="#rts-%d">扩展航母 · RTS</a>' % sid
    if SHIPS[sid]['group']=='special':
        return '<a href="/shop">前往高级商店</a>'
    if sid in dock:
        controls = '<button name="operation" value="buy">购买 · %s 银币</button>' % format(ship['credits'], ',')
    else:
        parent_options = list(available_parents(ship, dock, state['storage']))
        if ship['group'] != 'start' and not parent_options:
            return ''
        controls = ''
        if parent_options:
            options = ''.join('<option value="%s">%s</option>' % (parent, cgi.escape(ship_label(parent)))
                              for parent, unused in parent_options)
            controls = '<select name="parent" aria-label="研发前置">%s</select>' % options
        controls += '<button name="operation" value="research">研发 · %s 经验</button>' % format(ship['xp'], ',')
    return ('<form method="post" action="/tech-tree#%s"><input type="hidden" name="form" value="%s">'
            '<input type="hidden" name="ship" value="%s">%s</form>') % (code, nonce, code, controls)


def module_actions(ship, code, state, dock, nonce, path='/tech-tree'):
    sid = installed_id(ship)
    units = ROUTES.get(sid,{}).get('upgrades',{})
    if not units or sid not in dock:
        return ''
    owned, unused, packed, systems = dock[sid]
    fitted = port_ships._installed(SHIPS[sid],packed) if owned else {}
    rows = []
    for key,unit in sorted(units.items(),key=lambda pair:pair[1]['type']):
        mid = int(key)
        if unit['type']=='_Hull':
            label = 'B 舰体 · %s HP'%format(unit['health'],',')
        elif unit['type']=='_Torpedoes':
            label = '鱼雷 · %g 节 / %g 公里'%(unit['speed'],round(unit['range']*.03,1))
        elif unit['type']=='_Artillery':
            label = '主炮 · %d 毫米'%unit['caliber']
        else:
            label = '火控 · 射程 +%.0f%%'%((unit['reach']-1)*100)
        if mid in fitted.values():
            rows.append('<div class="unitAction">%s · 已安装</div>'%label)
            continue
        if mid not in state['storage']:
            op, text = 'module-research','研发 · %s 经验'%format(unit['costXP'],',')
        elif not owned:
            rows.append('<div class="unitAction">%s · 已研发</div>'%label)
            continue
        else:
            op = 'module-fit'
            text = '从仓库安装' if state['storage'][mid] else '安装 · %s 银币'%format(unit['costCR'],',')
        rows.append('<form class="unitAction" method="post" action="%s#%s">%s'
                    '<input type="hidden" name="form" value="%s">'
                    '<input type="hidden" name="ship" value="%s">'
                    '<input type="hidden" name="module" value="%s">'
                    '<button name="operation" value="%s">%s</button></form>'%(
                        path,code,label,nonce,code,key,op,text))
    return ''.join(rows)


def shop_tree(state, nonce, line):
    region,page,groups = SHOP_LINES[line]
    path = '/tech-tree?line='+line
    dock = dict(state['ships'])
    codes = [c for _,group in groups for c in group]
    total = sum(TECH_TARGETS[c]['id'] in dock for c in codes)
    rows = ['<section class="panLine"><div class="panNav"><a href="/shop">‹ 返回高级商店</a>'
            '<a href="/tech-tree#%s">查看全部科技线 ›</a></div>'
            '<div class="panSummary"><div><small>原生科技树 · %s页</small><h1>%s科技树</h1></div>'
            '<div>已研发 <b>%d / %d</b>　全局经验 <b>%s</b></div></div>'
            '<p>从 I 级免费起步。研发优先使用前一艘舰的经验，差额由全局经验补足。银币购舰占用 1 个船位。</p>'
            %(region,page,COUNTRIES[region],total,len(codes),format(state['wallet']['freeXP'],','))]
    for title,group in groups:
        parent = ROUTES[TECH_TARGETS[group[0]]['id']]['parent']
        if parent:
            title += '　从 %s 分出'%parent_link(ROUTES[parent]['code'])
        rows.append('<h3>%s</h3><div class="panPath">'%title)
        rows.extend(shop_cards(group,path,state,dock,nonce))
        rows.append('</div>')
    return ''.join(rows)+'</section>'


def shop_cards(group,path,state,dock,nonce):
    import port_clan
    from port_crew import crew_nation
    from port_web import NATIONS
    for code in group:
        ship = TECH_TARGETS[code]
        sid = ship['id']
        route = ROUTES[sid]
        parent = route['parent']
        owned = dock.get(sid,(False,))[0]
        price = port_clan.purchase_cost(state,ship['tier'],route['credits'])
        xp = route['xp']
        action = ''
        if owned:
            style, hint = 'owned', '已入港'
        elif sid in dock:
            style, hint = 'ready', '已研发'
            action = '<button name="operation" value="buy">%s</button>' % (
                '购买 · %s 银币'%format(price,',') if price else '免费入港')
        elif parent and not list(available_parents(ship,dock,state['storage'])):
            style, hint = 'locked', '先研发 ' + TIERS[SHIPS[parent]['level']] + ' 级'
            if route.get('region'):
                hint += ' ' + cgi.escape(display_name(TECH_TARGETS[ROUTES[parent]['code']]))
            if parent in dock:
                kind = SHIPS[parent]['modules'][str(route['module'])]['type']
                hint += ' '+{'_Hull':'B 舰体','_Suo':'升级火控'}[kind]
        else:
            used = min(dock[parent][1],xp) if parent else 0
            style, hint = 'ready', '需 %s 全局经验'%format(xp-used,',') if parent else '起始舰'
            if parent:
                action = '<input type="hidden" name="parent" value="%s">' % ROUTES[parent]['code']
            action += '<button name="operation" value="research">%s</button>' % (
                '研发 · %s 经验'%format(xp,',') if xp else '免费研发')
        if action:
            action = ('<form method="post" action="%s#%s">'
                      '<input type="hidden" name="form" value="%s">'
                      '<input type="hidden" name="ship" value="%s">%s</form>')%(path,code,nonce,code,action)
        crew = ' · %s舰长'%NATIONS[crew_nation(sid)] if route.get('region') else ''
        yield ('<article class="%s" id="%s"><div class="panTier">%s<small>%s</small></div>'
                    '<img src="/art/s%d.png" alt=""><h2>%s</h2><small>%s</small>%s%s</article>'%(
                        style,code,TIERS[ship['tier']],code,sid,cgi.escape(display_name(ship)),hint+crew,
                        action or '<div class="panCost">%s</div>'%(
                            '舰船经验 %s'%format(dock[sid][1],',') if owned else '%s 经验'%format(xp,',')),
                        module_actions(ship,code,state,dock,nonce,path)))


def super_section(state, dock, nonce):
    ranks = ('Battleship', 'Cruiser', 'Destroyer', 'AirCarrier')
    group = [(code, ship) for code, ship in TECH_TARGETS.items() if ship['group'] == 'superShip']
    if not group:
        return ''
    lines = ['<h2 id="superships">XI 级超级战舰</h2>',
             '<p>每艘占用 1 个船位，购买后配备初始指挥官。共 8 个升级槽，前 6 槽按类别装配，'
             '第 7、8 槽可自选本舰适用的升级品，同一件不能重复安装。航母使用 0.7.12 RTS 编队。'
             '已接入科技树的舰船先使用前置舰船经验，不足时使用全局经验。仅未接入的路线保留离线研发。</p>',
             '<table class="superShips"><thead><tr><th scope="col">舰船</th><th scope="col">国家与舰种</th>'
             '<th scope="col">原版前置</th><th scope="col">入港</th></tr></thead><tbody>']
    for code, ship in sorted(group, key=lambda row: (ranks.index(row[1]['species']), row[0])):
        sid = ship['id']
        spec = port_ships.SUPERSHIPS.get(sid, {})
        parent = ', '.join(parent_link(p) for p in sorted(ship['parents']))
        label = cgi.escape(ship_label(code))
        alias = spec.get('alias')
        if alias and alias!=ship['title'] and display_name(ship)==ship['title']:
            label += ' / ' + cgi.escape(alias)
        nation = COUNTRIES[ship['nation']]
        status = compatibility(ship, dock)
        action = actions(ship, code, state, dock, nonce)
        if sid in ROUTES and sid not in dock:
            status += ' · %s 经验' % format(ship['xp'], ',')
        elif spec and sid not in dock:
            action += ('<form method="post" action="/tech-tree#%s"><input type="hidden" name="form" value="%s">'
                       '<input type="hidden" name="ship" value="%s">'
                       '<button name="operation" value="unlock-super">离线研发</button></form>') % (code, nonce, code)
            if not spec['predecessor']:
                parent += '<br><small>前置暂未移植</small>'
        image = '<img src="/art/s%d.png" width="107" height="63" alt="">' % sid if spec else ''
        lines.append('<tr id="%s"><th scope="row">%s%s<br><small>%s</small></th><td>%s<br>%s</td>'
                     '<td>%s</td><td>%s%s</td></tr>' % (code, image, label, code, nation,
                     CLASSES[ship['species']], parent, status, action))
    return ''.join(lines) + '</tbody></table>'


def render(state, nonce):
    dock = dict(state['ships'])
    nations = sorted(COUNTRIES, key=COUNTRIES.get)
    previews = sum(ship['group'] == 'earlyAccess' for ship in TECH_TARGETS.values())
    sections = ['<section class="guideText techTree"><h1>15.11 舰船移植</h1>',
                '<p>科技线与移植参考共 %d 艘正式舰和 %d 艘抢先体验舰。'
                '航母采用 0.7.12 RTS。</p>' % (len(TECH_TARGETS) - previews, previews),
                '<div class="techNations" aria-label="按国家查看">']
    sections.append('<a href="#superships">XI 级超级战舰（%d）</a>' % len(port_ships.SUPERSHIPS))
    if EXTRA_RTS:
        sections.append('<a href="#side-carriers">扩展航母（%d）</a>' % len(EXTRA_RTS))
    sections.append('<a href="#gold-ships">特别舰船（%d）</a>' % len(GOLD_TARGETS))
    sections.extend('<a href="#%s">%s</a>' % (nation, COUNTRIES[nation]) for nation in nations)
    sections.append('</div>')
    sections.append(super_section(state, dock, nonce))
    for nation in nations:
        ships = sorted(((code, ship) for code, ship in TECH_TARGETS.items()
                        if ship['nation'] == nation and ship['group'] != 'superShip'),
                       key=lambda pair: (pair[1]['species'], pair[1]['tier'], pair[0]))
        sections.append('<h2 id="%s">%s</h2><table><thead><tr>'
                        '<th scope="col">舰船</th><th scope="col">舰种</th>'
                        '<th scope="col">直接前置</th><th scope="col">0.7.12 状态</th>'
                        '</tr></thead><tbody>' % (nation, COUNTRIES[nation]))
        for code, ship in ships:
            branches = ', '.join(parent_link(parent) for parent in sorted(ship['parents']))
            sections.append('<tr id="%s"><th scope="row">%s <small>%s</small></th><td>%s</td>'
                            '<td>%s</td><td>%s%s</td></tr>' % (code, cgi.escape(ship_label(code)), code,
                              CLASSES[ship['species']], branches or '—', compatibility(ship, dock),
                              actions(ship, code, state, dock, nonce) +
                              module_actions(ship, code, state, dock, nonce)))
        sections.append('</tbody></table>')
    if EXTRA_RTS:
        sections.append(carrier_section(state,dock,nonce))
    sections.append('<h2 id="gold-ships">特别舰船</h2>'
                    '<table><thead><tr><th scope="col">舰船</th><th scope="col">国家</th>'
                    '<th scope="col">舰种</th><th scope="col">0.7.12 状态</th></tr></thead><tbody>')
    for code, ship in sorted(GOLD_TARGETS.items(), key=lambda pair: (
            COUNTRIES.get(pair[1]['nation'], pair[1]['nation']), pair[1]['species'], pair[1]['tier'], pair[0])):
        nation = COUNTRIES.get(ship['nation'], ship['nation'])
        sections.append('<tr id="%s"><th scope="row">%s <small>%s</small></th><td>%s</td>'
                        '<td>%s</td><td>%s</td></tr>' % ('gold-'+code if code in TECH_TARGETS else code,
                            cgi.escape('%s %s' % (TIERS[ship['tier']],display_name(ship))), code,
                            cgi.escape(nation), CLASSES[ship['species']], gold_compatibility(ship, dock)))
    sections.append('</tbody></table></section>')
    return ''.join(sections)
