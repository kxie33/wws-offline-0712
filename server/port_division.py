# coding: utf-8
"""Local clan officers and two Ocean wingmen. No writes to player ships or crews."""
from __future__ import unicode_literals
import os
import re
import port_clan
from ocean_tactics import ROLES

SLOTS=(1003,1006)
CLASSES=(('Destroyer','驱逐舰'),('Cruiser','巡洋舰'),('Battleship','战列舰'))
LABEL=dict(CLASSES)
ORDERS={
    'balanced':('均衡','按原有战术行动，兼顾推进与周旋。'),
    'rush':('突击','有友军掩护时短距离突进，过近时拉开。'),
    'torpedo':('雷击','优先寻找战列舰，在鱼雷射程内侧翼周旋。'),
    'scout':('侦察','先行接敌，保留撤退距离。'),
    'escort':('护航','优先在玩家前侧掩护，近敌时自行规避。'),
    'hunter':('猎杀','优先攻击射程内已发现的驱逐舰。'),
    'kite':('游击','在中远距离侧向交火，近敌时转出。'),
    'push':('突破','向目标推进，利用中近距离持续压制。'),
    'sniper':('狙击','优先攻击战列舰，尽量保留远射空间。'),
    'line':('战列线','跟随友军战列舰并错开航线，无领舰时自行推进。'),
}


def ships():
    from operation_tiers import FleetDraw,DEFAULT
    pools=FleetDraw(DEFAULT,'annihilation').pools
    return {kind:[sid for level in DEFAULT.levels for sid in pools[kind,level]]
            for kind in ROLES}


def apply(state,params):
    def value(key,default=None):
        return port_clan._field(params,key,default)
    action=value('action')
    if action=='create':
        return port_clan.apply(state,params)
    clan=state.get('localClan')
    if not clan:
        raise ValueError('请先创建军团。')
    officers=clan.get('officers',[])
    entry=None
    if action!='recruit':
        uid=value('uid')
        entry=next((o for o in officers if o['uid']==uid),None)
        if not entry:
            raise ValueError('成员已变更，请刷新名单。')
    if action in ('recruit','edit'):
        kind=value('kind')
        role=value('role')
        if kind not in ROLES or role not in ROLES[kind] or (entry and entry['kind']!=kind):
            raise ValueError('请为该舰种选择合适的战术。')
        selected=value('sid')
        sid=next((i for i in ships()[kind] if str(i)==selected),None)
        if not sid:
            raise ValueError('请选择可用的 VIII 或 IX 级战舰。')
        name=value('callsign')
        if not re.match(r'^[A-Za-z0-9_-]{2,12}\Z',name):
            raise ValueError('呼号限 2 至 12 位英文字母、数字、短横线或下划线。')
        if any(o is not entry and o['name'].lower()==name.lower() for o in officers):
            raise ValueError('军团内已有同名成员。')
        if action=='recruit':
            if len(officers)+1>=port_clan.capacity(state):
                raise ValueError('成员已满，请升级军团总部。')
            entry=dict(uid=os.urandom(8).encode('hex'),battles=0,wins=0,kills=0,damage=0,slot=0)
            clan.setdefault('officers',[]).append(entry)
        entry.update(name=name,kind=kind,role=role,sid=sid)
        return '已招募 %s，请在成员名单中安排出战。'%name if action=='recruit' else '已保存配置，下次出战生效。'
    if action=='deploy':
        taken={o['slot'] for o in officers}
        slot=next((i for i in (1,2) if i not in taken),None)
        if not slot or entry['slot']:
            raise ValueError('已在队中或编队已满，请先将成员调回预备队。')
        entry['slot']=slot
        return '已编入远海歼灭，下次出战生效。'
    if action=='reserve':
        entry['slot']=0
        return '已调回预备队。'
    if action=='release':
        if entry['slot'] or value('confirm','')!='yes':
            raise ValueError('请先调回预备队，勾选确认后再解聘。')
        officers.remove(entry)
        return '已解聘该成员。'
    raise ValueError('未知的成员操作。')


def muster(state,extras,draw=None):
    """Replace regular bots before the initial snapshot. Do not reuse a previous battle."""
    from operation_scenarios import fitted_ship
    selected=[o for o in state.get('localClan',{}).get('officers',[]) if o.get('slot') in (1,2)]
    if not selected:
        return {}
    roster={e['id']:e for e in extras if not e['team']}
    available=ships()
    crew={}
    for officer in selected:
        key=SLOTS[officer['slot']-1]
        kind=officer['kind']
        if (key not in roster or key in crew or officer['sid'] not in available.get(kind,())
                or officer['role'] not in ROLES[kind]):
            continue
        sid=officer['sid']
        if draw:
            import port_ships
            if port_ships.SHIPS[sid]['level'] not in draw.band.levels:
                sid=draw.pick(kind,0)
        ship=fitted_ship(sid)
        roster[key].update(ship=ship,name=(':AI_'+officer['name']+':').encode('ascii'))
        crew[key]=dict(uid=officer['uid'],role=officer['role'])
    return crew


def contributions(state,division,fleet):
    """Use the identities at queue time even if a slot has since been reassigned."""
    members={o['uid']:o for o in state.get('localClan',{}).get('officers',[])}
    for key,member in division.items():
        o=members.get(member['uid'])
        if o and key in fleet.ships:
            damage=int(sum(sum(hits.values()) for (owner,_),hits in fleet.damage.items() if owner==key))
            yield o,damage,fleet.kills.get(key,0)


def record(state,division,fleet,outcome):
    for o,damage,kills in contributions(state,division,fleet):
        o['battles']+=1
        o['wins']+=int(outcome=='win')
        o['kills']+=kills
        o['damage']+=damage



STYLE="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>军团与 AI 编队</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#071d2b;color:#ecf9ff;font:16px "Microsoft YaHei",sans-serif}
body:before{content:"";position:fixed;top:0;left:0;bottom:0;right:0;z-index:-1;background:linear-gradient(145deg,rgba(5,30,47,.82),#061724),url(/art/bg-naval.jpg) center/cover}
main{margin:auto;width:94%;max-width:1400px;padding:3vh 0}header,.row,nav,.forms,.cards{display:flex;align-items:center;justify-content:space-between}
header,.row{border-bottom:1px solid #365367;padding:10px 0}h1,h2,p,form{margin:0}
h1{font-size:28px;letter-spacing:3px}h2{font-size:19px}p{color:#bcd4df;line-height:1.65;margin:8px 0;font-size:15px}
a,summary,.teal{color:#7ce9dc;text-decoration:none;cursor:pointer}nav a{margin-left:26px}
small{color:#adcdd9;font-size:14px}b{color:#f8d496}strong{font-size:19px}section{margin:16px 0;background:rgba(10,43,61,.94);padding:14px 20px;border:1px solid #34566a}
.cards{align-items:stretch;margin:14px 0}.card{width:49.35%;border:1px solid #397687;background:#0c3346;padding:17px;position:relative;min-height:120px}
.empty{border:1px dashed #508191;background:#0a2636}.card img{width:42%;height:78%;position:absolute;right:10px;top:6%;object-fit:contain}
.card strong{display:block;margin:7px 0;max-width:60%}.card a{font-size:14px}
select,input,button{font:15px "Microsoft YaHei";color:#ebf7ff;background:#071f30;border:1px solid #43697c;padding:8px 12px}
button{background:#126166;border-color:#4fc5bd;cursor:pointer;white-space:nowrap}button:hover,a:hover{color:white;background:#19817f}
button.primary{background:#cd611c;border-color:#ffa950;font-weight:bold;padding:8px 25px}
button:disabled{background:#21404d;color:#7393a2;border-color:#375666;cursor:default}
.tabs a{margin-left:8px;padding:6px 18px;border-bottom:2px solid transparent}.tabs .selected{border-color:#6ce8d5;color:white;background:#175264}
.forms{justify-content:flex-start;margin-top:14px;flex-wrap:wrap}.forms label{flex:1;margin:0 12px 6px 0;min-width:160px}
.forms label.boat{flex:1.8}.forms input,.forms select{display:block;margin:4px 0;width:100%}.forms button{margin-top:12px}
.rules{display:flex;color:#b8d2df;font-size:14px;line-height:1.65}.rules div{width:25%;padding:0 14px;border-left:2px solid #366778}
.rules span{display:block;color:#8beee2}.notice{border-left:4px solid #79eddb;background:#15505c;padding:10px 15px;margin-top:12px}
.member{padding:9px 0;border-bottom:1px solid #2e505f}.member .row{border:0;padding:0}.identity{width:26%}.stats{width:32%}
.member small{display:block;margin-top:4px}.member summary{float:right;margin:-34px 128px 0 0}
.release{color:#e3b698;text-align:right}.release button{background:#603438;border-color:#c37462;margin-left:15px}
.welcome{margin:7vh auto;max-width:870px;padding:35px}.welcome h2{font-size:26px}input::placeholder{color:#93adbd}
@media(max-width:1050px){.card img{width:34%}.member summary{margin:10px 0;float:none}.rules{flex-wrap:wrap}.rules div{width:50%}.row{flex-wrap:wrap}.stats{font-size:14px}}
</style><main><header><h1>军团与 AI 编队</h1><nav><a href="/roster">海军基地</a><a href="/asymmetric">返回战斗模式</a></nav></header>"""


def render(state,nonce,message,kind):
    import port_web,port_ships,port_art
    kind=kind if kind in ROLES else 'Destroyer'
    def form(action,content,o=None):
        hidden='<input type="hidden" name="uid" value="%s">'%o['uid'] if o else ''
        return ('<form method="post" action="/division?kind=%s">'
                '<input type="hidden" name="form" value="%s">'
                '<input type="hidden" name="action" value="%s">%s%s</form>'%(
                    kind,nonce,action,hidden,content))
    out=[STYLE]
    if message:
        out.append('<div class="notice">%s</div>'%message)
    clan=state.get('localClan')
    if not clan:
        out.append('<section class="welcome"><h2>组建你的第一支分舰队</h2>'
                   '<p>创建本机军团后，可免费招募驱逐舰、巡洋舰和战列舰成员。选择两名成员随你参加远海歼灭，'
                   '也可以保留随机队友。军团与战绩保存在本机存档中。</p>')
        out.append(form('create','<div class="forms"><label>军团标签<input required name="tag" maxlength="5" placeholder="2–5 位字母或数字"></label>'
                        '<label class="boat">军团名称<input required name="name" maxlength="32" placeholder="2–32 个字符"></label>'
                        '<button class="primary">免费创建军团</button></div>'))
        return (''.join(out)+'</section></main></html>').encode('utf8')
    officers=clan.get('officers',[])
    pool=ships()
    def title(sid):
        vessel=port_ships.SHIPS.get(sid)
        if not vessel:
            return '请重新选择战舰'
        return ('VIII' if vessel['level']==8 else 'IX')+' '+port_web.title(vessel)
    def configure(species,o=None):
        def options(items,current):
            return ''.join('<option value="%s"%s>%s</option>'%(
                key,' selected' if current==key else '',value) for key,value in items)
        data=o or {}
        fields=('<div class="forms"><input type="hidden" name="kind" value="%s">'
                '<label>成员呼号<input required maxlength="12" name="callsign" value="%s" placeholder="如 Raven_01"></label>'
                '<label class="boat">战舰<select name="sid">%s</select></label>'
                '<label>战术偏好<select name="role">%s</select></label>'
                '<button class="primary">%s</button></div>')%(
                    species,port_clan._escape(data.get('name','')),
                    options([(sid,title(sid)) for sid in pool[species]],data.get('sid')),
                    options([(k,ORDERS[k][0]) for k in ROLES[species]],data.get('role')),
                    '保存配置' if o else '免费招募')
        return form('edit' if o else 'recruit',fields,o)
    division={o['slot']:o for o in officers if o['slot']}
    out.append('<div class="row"><h2>[%s] %s　<small>成员 %d / %d，含军团长</small></h2>'
               '<a href="/newport?band=veteran&action=annihilation">前往远海歼灭简报　›</a></div>'%(
                    port_clan._escape(clan['tag']),port_clan._escape(clan['name']),len(officers)+1,port_clan.capacity(state)))
    out.append('<p>编队仅在「远海歼灭」生效。成员战舰不在所选等级范围内时，会临时换用同舰种的适级战舰。改动从下次排队起生效。</p><div class="cards">')
    for slot in (1,2):
        o=division.get(slot)
        if not o:
            out.append('<div class="card empty"><small>僚舰 0%d</small><strong>随机友军</strong><a href="#members">从成员名单中选择　›</a></div>'%slot)
            continue
        path='/art/s%d.png'%o['sid']
        art='<img src="%s" alt="">'%path if path in port_art.ART else ''
        out.append('<div class="card">%s<small>僚舰 0%d　·　%s</small><strong>%s　<b>%s</b></strong>'
                   '<a href="#m%s">%s　›</a></div>'%(art,slot,LABEL[o['kind']],port_clan._escape(o['name']),
                   ORDERS[o['role']][0],o['uid'],title(o['sid'])))
    out.append('</div><section><div class="row"><h2>招募成员</h2><div class="tabs">')
    for code,name in CLASSES:
        out.append('<a href="/division?kind=%s" class="%s">%s</a>'%(code,'selected' if kind==code else '',name))
    out.append('</div></div>'+configure(kind))
    out.append('<div class="rules">'+''.join('<div><span>%s</span>%s</div>'%ORDERS[k] for k in ROLES[kind])+'</div>')
    out.append('<p>呼号限 2–12 位英文、数字、短横线或下划线。成员使用独立的标准配置，不占用你的舰船、舰长或船位。</p></section>')
    out.append('<section id="members"><h2>成员名单　<small>已编入 %d / 2</small></h2>'%len(division))
    if not officers:
        out.append('<p>招募第一名成员后，在这里安排出战、调整战术、查看战绩。</p>')
    for o in sorted(officers,key=lambda x:x['slot'] or 3):
        active=o['slot']
        out.append('<div class="member" id="m%s"><div class="row"><div class="identity"><strong>%s</strong>　<b>%s</b>'
                   '<small>%s　·　%s</small></div><div class="stats">%d 场　%d 胜　%d 击沉<small>累计伤害 %s</small></div>'%(
                   o['uid'],port_clan._escape(o['name']),ORDERS[o['role']][0],title(o['sid']),
                   '僚舰 0%d'%active if active else '预备队',o['battles'],o['wins'],o['kills'],'{:,}'.format(o['damage'])))
        out.append(form('reserve' if active else 'deploy','<button %s>%s</button>'%(
            'disabled' if not active and len(division)==2 else '','调回预备队' if active else '编入分舰队'),o))
        out.append('</div><details><summary>管理成员</summary>'+configure(o['kind'],o))
        if not active:
            out.append(form('release','<div class="release"><label><input type="checkbox" name="confirm" value="yes" required>'
                            '确认删除该成员及其战绩</label><button>解聘</button></div>',o))
        out.append('</details></div>')
    return (''.join(out)+'</section></main></html>').encode('utf8')
