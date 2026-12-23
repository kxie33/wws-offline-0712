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

MISSIONS = (
    ('newport','防守纽波特海军基地','基地防御',20,'在外围拦截三波敌舰，守住基地。防线未破时，接应罗密欧。靠近维修船可每秒恢复 0.5% 耐久。'),
    ('whale','杀人鲸','港口突袭',25,'突入港湾，歼灭两批守军。清港后向西北撤离，无需追击增援。'),
    ('raptor','营救猛禽','航路护送',25,'掩护维修船靠近受损航母猛禽号，在 3 公里内累计维修 90 秒，再护送航母向东撤离。维修船沉没后，友舰可接替抢修。'),
    ('annihilation','远海歼灭','海上截击',30,'歼灭九波敌舰。西北、正北、东北轮流出现增援。掩护维修船，在时限内清除全部目标。'),
    ('frontier','终极前沿','机场防御',25,'挡住四波来袭舰队，优先拦截进入南方机场防区的敌舰。守到超时或全歼敌军。'),
)+tuple(op.brief for op in SCENARIOS)
KEYS = tuple(row[0] for row in MISSIONS)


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


def page(server,params):
    import port_web
    message = ''
    if params is not None:
        mode = params.get('choice',[])
        token = params.get('form',[])
        with server.writer:
            record = server.forms.pop(token[0],None) if len(token)==1 else None
        if not (isinstance(record,tuple) and record[0]=='operations' and record[1]
                and len(mode)==1 and mode[0] in KEYS):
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
    db = sqlite3.connect(server.database)
    try:
        sid = active(db)
    finally:
        db.close()
    ship = port_web.title(port_ships.SHIPS[sid]) if sid else '请在港口选择可出战的舰船'
    current = port_web.selected_mode()
    checked = current if current in KEYS else KEYS[0]
    cards = []
    for key,name,kind,minutes,description in MISSIONS:
        if checked==key:
            selected=(name,description)
        cards.append('''<label><input type="radio" name="choice" value="%s" %s>
<article><div class="art"><img src="%s" alt=""><i>✓</i></div>
<div class="copy"><h2>%s</h2><small>%s　·　%d 分钟</small><p>%s</p></div></article></label>''' %
                     (key,'checked' if checked==key else '',port_art.operation_url(key),name,kind,minutes,description))
    return (HTML % (server.new_form(('operations',sid)),selected[0],selected[1],''.join(cards),ship,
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
@media(max-width:980px){label{width:33.333%%}button{padding:10px 18px}.save{padding:8px}}
@media(max-height:780px){.cards{max-height:49vh}img{height:9vh}.brief{padding:6px 10px}.brief p{font-size:14px}}
</style><main><header><h1>行动简报</h1><a href="/asymmetric">返回战斗模式　›</a></header>
<form action="/newport" method="post">
<input type="hidden" name="form" value="%s">
<div class="brief"><h2 id="title">%s</h2><p id="details">%s</p></div>
<div class="cards">%s</div>
<aside class="route" id="route"><div><h2>远海歼灭 · 来袭方向</h2><p>清场后整备，留意下一波方向。</p></div>
<section><small>第 1 / 4 / 7 波</small><h2>西北 ↘</h2></section>
<section><small>第 2 / 5 / 8 波</small><h2>正北 ↓</h2></section>
<section><small>第 3 / 6 / 9 波</small><h2>东北 ↙</h2></section></aside>
<footer><div><small>出战舰船　</small><strong>%s</strong><p>%s</p></div><div class="actions"><button class="save" name="intent" value="save">仅选择</button><button name="intent" value="launch" %s>进入行动</button></div></footer>
</form></main><script>
function showRoute(){
 var active=document.querySelector('input[name="choice"]:checked'), card=active.parentNode;
 document.getElementById('route').style.display=active.value=='annihilation'?'flex':'none';
 document.getElementById('title').textContent=card.querySelector('h2').textContent;
 document.getElementById('details').textContent=card.querySelector('p').textContent;
 var box=card.parentNode;
 if(card.offsetTop<box.scrollTop || card.offsetTop+card.offsetHeight>box.scrollTop+box.clientHeight)
   box.scrollTop=card.offsetTop;
}
document.querySelector('form').addEventListener('change',showRoute);showRoute()
</script></html>"""
