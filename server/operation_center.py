# coding: utf-8
"""Operations browser for the offline port. Queue requests run on the game worker."""
from __future__ import unicode_literals, print_function
import sqlite3
import struct
import threading
import time
import traceback

import port_store
import port_ships
import port_art
from scenario_catalog import SCENARIOS
from operation_tiers import BRACKETS,BY_KEY,available,choice

MISSIONS = (
    ('newport','防守纽波特海军基地','基地防御',20,'在外围拦截三波敌舰，守住基地。防线未破时，接应罗密欧。靠近维修船可每秒恢复 0.5% 耐久。'),
    ('whale','杀人鲸','港口突袭',25,'清除港内六艘守军，从大岛东侧沿水道北上，迎击东北增援后转向西。进入西北撤离圈即可获胜。本次行动没有维修船。'),
    ('raptor','营救猛禽','航路护送',25,'掩护维修船靠近受损航母猛禽号，在 3 公里内累计维修 90 秒，再护送航母向东撤离。维修船沉没后，友舰可接替抢修。'),
    ('annihilation','远海歼灭','海上截击',30,'掩护维修船，歼灭九波敌舰。双方 AI 各有战术偏好，最多可带 7 名军团成员出战。'),
    ('frontier','终极前沿','机场防御',25,'挡住四波来袭舰队，优先拦截进入南方机场防区的敌舰。守到超时或全歼敌军。'),
)+tuple(op.brief for op in SCENARIOS)
KEYS = tuple(row[0] for row in MISSIONS)
CATALOG={row[0]:row for row in MISSIONS}
CHOICES={choice(b,key):(b,key) for b in BRACKETS for key in available(b)}


def label(value):
    band,key=CHOICES[value]
    return '%s 级 · %s'%(band.label,CATALOG[key][1])


def active(db):
    state = port_store.read(db)
    port_store.select_ship(state)
    sid = state['activeShip']
    if sid not in port_ships.SHIPS or not dict(state['ships']).get(sid,(False,))[0] or sid in state.get('locked',{}):
        return None
    return sid


class Launch(object):
    def __init__(self, mode, sid):
        self.mode, self.sid = mode, sid
        self.done = threading.Event()
        self.deadline = time.time()+3
        self.message = '未能进入排队，请返回港口再试。'

    def submit(self, arena):
        import port_web
        from BattleDefinitions import RANDOM_QUEUE
        try:
            if not arena or arena.phase!='port' or time.time()>self.deadline:
                return {}
            if self.sid != active(arena.db):
                self.message = '出战舰船已变更，请核对下方舰船后重新确认。'
                return {}
            with port_web._mode_lock:
                port_web.select_asymmetric(self.mode)
                raw = b'\x02\x01'+struct.pack(b'<qqii',self.sid,RANDOM_QUEUE,0,-1)
                result = arena.enqueue(raw)
            if arena.phase=='queued':
                self.message = '已加入排队。若简报仍在显示，按 Esc 返回游戏。'
            print('operation launch',self.mode,self.sid,arena.phase)
            return result or {}
        except Exception:
            traceback.print_exc()
            return {}
        finally:
            self.done.set()


def current_ship(server):
    db=sqlite3.connect(server.database)
    try:
        return active(db)
    finally:
        db.close()


def lobby(server):
    import port_web
    sid=current_ship(server)
    ship=port_ships.SHIPS.get(sid)
    saved=port_web.selected_mode()
    current=CHOICES.get(saved)
    cards=[]
    for band in BRACKETS:
        selected=current and current[0]==band
        fit=ship and ship['level'] in band.levels
        badge='当前选择' if selected else '适合当前舰船' if fit else ''
        cards.append('''<a class="option %s" href="/newport?band=%s">
<div class="preview"><img src="%s" alt="">%s</div>
<section><small>%s</small><h2>%s <em>级</em></h2><p>%s</p>
<div class="link">%d 项行动　<span>查看简报　›</span></div></section></a>'''%(
            'selected' if selected else '',band.key,port_art.operation_url(band.image),
            '<b>'+badge+'</b>' if badge else '',band.title,band.label,band.summary,
            len(available(band))))
    vessel=('%s 级　%s'%(ship['level'],port_web.title(ship))) if ship else '未选择'
    return (LOBBY%(''.join(cards),vessel,label(saved) if current else '未选择行动')).encode('utf8')


LOBBY="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>行动中心</title>
<style>
*{box-sizing:border-box}body{margin:0;font:16px "Microsoft YaHei",sans-serif;color:#edf8ff;background:#061926}
body:before{content:"";position:fixed;top:0;bottom:0;left:0;right:0;z-index:-1;background:linear-gradient(150deg,rgba(4,29,46,.7),#041621),url(/art/bg-naval.jpg) center/cover}
main{margin:auto;padding:7vh 0;width:93%%;max-width:1500px}header,footer,.options,.link{display:flex;align-items:center;justify-content:space-between}
header{border-bottom:1px solid #4a747f;padding-bottom:15px}h1{margin:0;font-size:32px;letter-spacing:4px}
a,small,span{color:#81e7e5;text-decoration:none}p{color:#c0d9df;line-height:1.7}
.options{align-items:stretch;margin:4vh 0}.option{width:24%%;background:#0b2b3d;border:1px solid #46697a;transition:.16s}
.preview{position:relative;background:linear-gradient(#183e50,#0b2b3d)}img{display:block;width:100%%;height:23vh;max-height:250px;object-fit:cover}
b{position:absolute;top:10px;left:10px;background:#123443;color:#ffe0a6;padding:6px 12px;font-size:13px}
.option.selected,.option:hover,.option:focus{border-color:#68ebdf;background:#104454}
.selected b{background:#73ede0;color:#062d3c}.option:hover{transform:translateY(-4px)}
section{padding:20px}section p{font-size:15px;min-height:5.1em;margin:8px 0}
h2{color:white;margin:5px 0;font:600 36px Georgia}em{font:16px "Microsoft YaHei"}
small{font-size:15px;letter-spacing:2px}.link{border-top:1px solid #366071;padding-top:14px;color:#f4efd9;font-size:14px}
footer{background:#0b293a;padding:16px;border-left:3px solid #65d8ce}
@media(max-width:950px){.options{flex-wrap:wrap}.option{width:49%%;margin-bottom:10px}img{height:15vh}}
@media(max-height:780px){main{padding:3vh 0}section{padding:13px}.options{margin:2vh 0}h2{font-size:29px}}
</style><main><header><h1>行动中心</h1><a href="/tasks">挑战与战役　›</a><a href="/asymmetric">返回战斗模式　›</a></header>
<p>选择作战等级。区间决定双方 AI 主力舰艇的等级，剧情目标与支援舰除外。你的舰船可以跨级参战。</p>
<div class="options">%s</div><footer><div><small>出战舰船　</small>%s</div>
<div><small>已保存　</small>%s</div></footer></main></html>"""


def page(server,params,band_key='veteran',preview=None):
    import port_web
    message = ''
    if params is not None:
        mode = params.get('choice',[])
        token = params.get('form',[])
        with server.writer:
            record = server.forms.pop(token[0],None) if len(token)==1 else None
        valid=isinstance(record,tuple) and len(record)==3 and record[0]=='operations'
        if valid:
            band_key=record[2]
        if not (valid and record[1] and len(mode)==1 and mode[0] in CHOICES
                and CHOICES[mode[0]][0].key==band_key):
            message = '请求已失效，请重新选择行动。'
        elif params.get('intent') == ['save']:
            port_web.select_asymmetric(mode[0])
            message = '已保存。按 Esc 返回港口，选择随机战并点击战斗！'
        elif params.get('intent') != ['launch']:
            message = '请选择出战方式。'
        else:
            job = Launch(mode[0],record[1])
            server.notify(job)
            job.done.wait(4)
            message = job.message if job.done.is_set() else '尚未收到排队确认，请按 Esc 检查港口状态。'
    sid=current_ship(server)
    ship = port_web.title(port_ships.SHIPS[sid]) if sid else '请在港口选择可出战的舰船'
    current = port_web.selected_mode()
    band=BY_KEY[band_key]
    keys=available(band)
    checked=current if current in CHOICES and CHOICES[current][0]==band else choice(band,keys[0])
    if params is None and preview in keys:
        checked=choice(band,preview)
    cards = []
    for key in keys:
        _,name,kind,minutes,description=CATALOG[key]
        value=choice(band,key)
        if key=='trial':
            description={'coast':'突破两轮拦截，击沉敌方战列舰，控制沉船附近海域 30 秒。',
                         'line':'迎击两波来敌，留意第二波战列舰的增援。消灭全部敌舰。'}.get(band.key,'突破三轮拦截，击沉运输驱逐舰和航母。')
        if checked==value:
            selected=(name,description)
        cards.append('''<label><input type="radio" name="choice" value="%s" %s>
<article><div class="art"><img src="%s" alt=""><i>✓</i></div>
<div class="copy"><h2>%s</h2><small>%s　·　%d 分钟</small><p>%s</p></div></article></label>''' %
                     (value,'checked' if checked==value else '',port_art.operation_url(key),name,kind,minutes,description))
    return (HTML % (band.label,server.new_form(('operations',sid,band.key)),selected[0],selected[1],
                    band.speed,'short' if band.key=='coast' else 'full',''.join(cards),ship,
                    message or '选择行动后直接出战。下次随机战将沿用此选择，可按 F8 更改。',
                    '' if sid else 'disabled')).encode('utf8')


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>行动简报</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#082232;color:#f6fbff;font:16px "Microsoft YaHei",sans-serif}
body:before{content:"";position:fixed;inset:0;top:0;bottom:0;left:0;right:0;z-index:-1;background:linear-gradient(145deg,rgba(5,27,42,.78),#061926),url(/art/bg-naval.jpg) center/cover}
main{width:94%%;max-width:1580px;margin:auto;padding:1vh 0}header,footer,.cards{display:flex;align-items:center}
header,footer{justify-content:space-between;border-bottom:1px solid #497481;padding:9px 0}
h1{font-size:25px;margin:0;letter-spacing:4px}a,small{color:#81e7e5;text-decoration:none}
a:hover{color:white}.cards{align-items:stretch}label{width:20%%;padding:4px 5px;cursor:pointer;position:relative}
input{position:absolute;opacity:0}article{height:100%%;background:rgba(9,39,53,.94);border:2px solid #365d6c;transition:.16s}
label:hover article,input:focus+article{border-color:#8cd4da}input:checked+article{background:#104552;border-color:#60f5ea;box-shadow:0 0 20px #093a46}
.art{text-align:center;position:relative;background:linear-gradient(#1b4356,#0f2b3a)}
img{display:block;width:100%%;height:10vh;object-fit:contain}
i{position:absolute;top:12px;right:12px;background:#61eee3;color:#08323a;font:bold 21px Arial;padding:5px 9px;display:none}input:checked+article i{display:block}
p{line-height:1.65;margin:0;color:#c2d8df;font-size:15px}
footer{border:0;border-top:1px solid #497481}footer p{margin-top:6px}button{cursor:pointer;border:1px solid #ffd79d;background:linear-gradient(#f69f41,#ce5218);color:white;padding:14px 46px;font:bold 22px "Microsoft YaHei";white-space:nowrap}
.actions{display:flex;align-items:center}.save{padding:14px 20px;color:#affff9;border:0;background:transparent;font-size:16px}button:hover{filter:brightness(1.15)}button:disabled{opacity:.6}strong{font-size:20px}
.route{display:none;background:#0e3042;border-left:3px solid #54c7cc;padding:4px 10px;margin:6px 0;align-items:center}
.route section{flex:1;text-align:center;padding:3px}.route h2{color:#acebe9}.route small{color:#ffc97c}
.brief{padding:10px 14px;background:#0c3144;border-left:3px solid #74e9dd;margin-top:10px}
.brief h2{color:#8df4ee;margin-bottom:4px}.cards{position:relative;flex-wrap:wrap;margin:1vh -5px;max-height:58vh;overflow-y:auto}
.copy{text-align:center;padding:6px 2px}.copy p{display:none}h2{font-size:17px;margin:0 0 3px}
.supply{color:#ffda92;margin:5px 0 0;font-size:14px}.short label{width:33.333%%}.short img{height:16vh}
@media(max-width:980px){label{width:33.333%%}button{padding:10px 18px}.save{padding:8px}}
@media(max-height:850px){.cards{max-height:58vh}img{height:9vh}.short img{height:15vh}.brief{padding:6px 10px}.brief p{font-size:14px}.copy{padding:4px 2px}}
@media(max-height:735px){.full img{height:8vh}.full small{font-size:12px}.copy h2{font-size:16px}.brief p{font-size:13px}header,footer{padding:5px 0}}
</style><main><header><h1>%s 级　行动简报</h1><a href="/division?view=team">出战编队</a><a href="/operations">切换等级　›</a></header>
<form action="/newport" method="post">
<input type="hidden" name="form" value="%s">
<div class="brief"><h2 id="title">%s</h2><p id="details">%s</p>
<p class="supply">补给圈内无敌舰时，连续驻留 6 秒即可占领。首圈限前 4 分钟，航速 +%d%%。次圈武器装填时间 −10%%。全队作战舰受益至本局结束。</p></div>
<div class="cards %s">%s</div>
<aside class="route" id="route"><div><h2>远海歼灭 · 来袭方向</h2><a href="/division?view=team">管理军团编队　›</a></div>
<section><small>第 1 / 4 / 7 波</small><h2>西北 ↘</h2></section>
<section><small>第 2 / 5 / 8 波</small><h2>正北 ↓</h2></section>
<section><small>第 3 / 6 / 9 波</small><h2>东北 ↙</h2></section></aside>
<footer><div><small>出战舰船　</small><strong>%s</strong><p>%s</p></div><div class="actions"><button class="save" name="intent" value="save">仅选择</button><button name="intent" value="launch" %s>进入行动</button></div></footer>
</form></main><script>
function showRoute(){
 var active=document.querySelector('input[name="choice"]:checked'), card=active.parentNode;
 document.getElementById('route').style.display=/(^|_)annihilation$/.test(active.value)?'flex':'none';
 document.getElementById('title').textContent=card.querySelector('h2').textContent;
 document.getElementById('details').textContent=card.querySelector('p').textContent;
 var box=card.parentNode;
 if(card.offsetTop<box.scrollTop || card.offsetTop+card.offsetHeight>box.scrollTop+box.clientHeight)
   box.scrollTop=card.offsetTop;
}
document.querySelector('form').addEventListener('change',showRoute);showRoute()
</script></html>"""
