# coding: utf-8
"""Local pages for the native in-game browser. No online identity or network assets."""
from __future__ import unicode_literals
import BaseHTTPServer,SocketServer,threading,os,sqlite3,cgi,base64,copy,re,struct
from urlparse import urlsplit,parse_qs
import port_store,port_ships,port_items,port_changes,port_clan
import port_art,port_arsenal,port_modifiers
import operation_center
import client_locale,operation_voice
from native_bootstrap import ROOT

HOST='127.0.0.1:20714'
BASE='http://'+HOST
PAGES={'armory':'兵工厂','shop':'高级商店','inventory':'仓库','roster':'军团','guide':'港口指南','tech-tree':'新版科技线',
       'profile':'账号','results':'近期战绩','settings':'设置'}
FORM_PAGES=('roster','shop','armory','inventory','settings','tech-tree','division','rewards')
KINDS={'Flags':'信号旗','Camouflage':'涂装','Ability':'消耗品','Modernization':'升级品','Ensign':'旗帜'}
NATIONS={'Japan':'日本','USA':'美国','Germany':'德国','Russia':'苏联','United_Kingdom':'英国','Pan_Asia':'泛亚','Poland':'波兰','Commonwealth':'联邦','Italy':'意大利','France':'法国','Pan_America':'泛美','Spain':'西班牙'}
NATIONS.update(Europe='欧洲',Netherlands='荷兰')
LANGUAGE=client_locale.language()
TEXTS=client_locale.translations(LANGUAGE)

def title(v):
    for pattern in ('IDS_%s','IDS_TITLE_%s','IDS_DOCK_CONSUME_TITLE_%s','IDS_DOGTAG_%s_NAME'):
        for field in ('index','name'):
            if not v.get(field):continue
            key=(pattern%v[field].upper()).encode('ascii')
            text=TEXTS.ugettext(key)
            if text!=key:
                return cgi.escape(text.decode('utf8') if isinstance(text,str) else text,quote=True)
    if 'species' in v:
        from port_tech_tree import SHIPS_1511, GOLD_TARGETS
        ship=SHIPS_1511.get(v['index']) or GOLD_TARGETS.get(v['index'])
        if ship:
            return cgi.escape(ship['title'],quote=True)
    return cgi.escape(v['name'].split('_',1)[-1].replace('_',' '))

def offers(state,page):
    rows=[]
    if page=='shop':
        owned=dict(state['ships'])
        for sid,s in port_ships.SHIPS.items():
            if port_ships.shop_eligible(s):
                rows.append((sid, NATIONS.get(s['nation'],s['nation'])+'  /  '+str(s['level'])+' 级', title(s),
                             port_ships.shop_price(s),'金币','已入港' if owned.get(sid,[False])[0] else '购买'))
    elif page in ('armory','inventory'):
        for k,v in port_items.ITEMS.items():
            kind=v['kind']
            if kind not in KINDS:continue
            amount=state['storage'].get(k,0)
            if page=='inventory':
                if not amount:continue
                price=v['costCR']//2
                label='出售 1 件' if price and kind!='Ensign' else '仅展示'
            else:
                if not (v['costCR'] or v['costGold']) or not v.get('canBuy',True) or v.get('hidden') or v.get('slot',0)<0:continue
                price=v['costCR'] or v['costGold']
                label='购买 1 件'
            currency='金币' if page=='armory' and not v['costCR'] else '银币'
            rows.append((k,KINDS[kind]+'  /  库存 '+str(amount),title(v),price,currency,label))
    if page=='shop':
        family = set(port_ships.KONGO)|{port_ships.HIEI}
        return sorted(rows,key=lambda row:(row[0] not in family,row[1],row[2]))
    return sorted(rows,key=lambda row:(row[1],row[2]))

def trade(state,page,item,amount=1):
    if type(amount) not in (int,long) or not 1<=amount<=100:raise ValueError('Invalid amount')
    if page=='shop' and item in port_items.PREMIUM_OFFERS:
        if amount!=1:raise ValueError('One subscription per order')
        days=port_items.PREMIUM_OFFERS[item]
        port_items.buy_premium(state,days)
        return '战舰高级账号 · %d 天'%days
    if page=='armory' and 0<item<1000:
        if amount!=1:raise ValueError('One bundle per order')
        receipt=port_arsenal.redeem(state,item)
        if receipt['kind']=='Ship':
            return title(port_ships.SHIPS[receipt['item']])
        return cgi.escape(receipt['name'])
    match=next((row for row in offers(state,page) if row[0]==item),None)
    if not match or match[-1] in ('已入港','仅展示'):raise ValueError('Unavailable offer')
    if page=='shop':
        if amount!=1:raise ValueError('One ship per order')
        port_ships.buy_special(state,item)
    elif page=='inventory':
        if amount>state['storage'][item] or state['wallet']['credits']+amount*match[3]>0xffffffff:
            raise ValueError('Inventory limit exceeded')
        state['storage'][item]-=amount
        state['wallet']['credits']+=match[3]*amount
    else:
        port_items.debit(state,'gold' if match[4]=='金币' else 'credits',match[3]*amount)
        state['storage'][item]=state['storage'].get(item,0)+amount
    return match[2]

from port_catalog import render
from collections import OrderedDict
import socket

class LocalHTTP(SocketServer.ThreadingMixIn,BaseHTTPServer.HTTPServer):
    daemon_threads=True
    request_queue_size=64
    def get_request(self):
        conn,addr=BaseHTTPServer.HTTPServer.get_request(self)
        conn.settimeout(5)
        return conn,addr

    def new_form(self,path):
        value=base64.urlsafe_b64encode(os.urandom(18))
        with self.writer:
            self.forms[value]=path
            while len(self.forms)>64:self.forms.popitem(last=False)
        return value

# F8 changes only the local random queue. Keep the preference separate from
# ship/account data and use the same lock for HTTP writes and queue reads.
_mode_lock=threading.RLock()
MODE_FILE=os.path.join(ROOT,'saves','f8-mode.txt')
MODES={'annihilation':'行动 · 远海歼灭','whale':'行动 · 杀人鲸','raptor':'行动 · 营救猛禽','frontier':'行动 · 终极前沿','newport':'行动 · 防守纽波特','random':'普通随机战','challenge':'极限挑战','asymmetric1':'不对称作战 I','asymmetric2':'不对称作战 II'}


MODES.update((key,'行动 · '+operation_center.label(key)) for key in operation_center.CHOICES)

def select_asymmetric(mode):
    if mode not in MODES:
        raise ValueError('Unknown queue mode')
    with _mode_lock:
        with open(MODE_FILE,'wb') as stream:
            stream.write(mode.encode('ascii'))


def selected_mode():
    with _mode_lock:
        if not os.path.isfile(MODE_FILE):
            return 'random'
        with open(MODE_FILE,'rb') as stream:
            mode=stream.read(32).decode('ascii','replace').strip()
        return mode if mode in MODES else 'random'


def installed_upgrades(row):
    from arena_fitting import _fitting_modifiers
    fields={'GMShotDelay':'主炮装填时间','GMRotationSpeed':'主炮转速','GMIdealRadius':'主炮散布',
            'GMMaxDist':'主炮射程','GSShotDelay':'副炮装填时间','GSIdealRadius':'副炮散布',
            'GSMaxDist':'副炮射程','GTShotDelay':'鱼雷装填时间','GTRotationSpeed':'发射管转速',
            'AAAura':'防空伤害','AAMaxDist':'防空射程','SGRudderTime':'换舵时间','GMMaxHP':'主炮耐久',
            'burnProb':'起火概率','burnTime':'火灾持续时间','floodProb':'进水概率','floodTime':'进水持续时间',
            'visibilityDistCoeff':'被发现距离','shootShift':'敌方散布','engineForwardUpTime':'前进加速时间',
            'engineBackwardUpTime':'倒车加速时间','visionDistCoeff':'观察距离','visionTorpedoCoeff':'鱼雷发现距离',
            'visionXRayShipCoeff':'强制发现距离','GMCritProb':'主炮失效概率','GMRepairTime':'主炮修复时间',
            'engineCritProb':'引擎失效概率','engineRepairTime':'引擎修复时间',
            'SGCritProb':'舵机失效概率','SGRepairTime':'舵机修复时间','GTCritProb':'发射管失效概率',
            'xiWorkTime':'消耗品作用时间','xiRepairTime':'维修小组作用时间',
            'xiTorpedoSpeed':'鱼雷航速','xiAirTorpedoSpeed':'航空鱼雷航速',
            'airplanesFighterVitalityTime':'战斗机生命值','xiBomberHealth':'鱼雷机生命值',
            'xiDiveHealth':'俯冲轰炸机生命值','xiBoostBonus':'引擎增压额外航速',
            'xiSonarReload':'水听冷却时间','xiAirTorpedoDamage':'航空鱼雷伤害',
            'xiAirTorpedoArming':'航空鱼雷引信时间','xiAPDamage':'主炮 AP 伤害',
            'airplanesPrepareTime':'舰载机整备时间','airplanesSpeed':'舰载机速度',
            'airplanesBomberVitalityTime':'攻击机生命值','smokeGeneratorWorkTime':'发烟时间',
            'smokeGeneratorLifeTime':'烟幕存留时间','scoutWorkTime':'侦察机持续时间',
            'rlsSearchWorkTime':'雷达持续时间','sonarSearchWorkTime':'水听持续时间',
            'airDefenseDispWorkTime':'防御型对空火力持续时间'}
    rows=[]
    for index,item in enumerate(row[3][0]):
        if not item or item not in port_items.ITEMS:
            continue
        temp=port_ships._unfitted(True)
        temp[3][0].append(item)
        factors=_fitting_modifiers(temp)
        parts=['%s %+.2f%%'%(fields[k],(v-1.)*100) for k,v in sorted(factors.items())
               if k in fields and abs(v-1.)>.0001]
        from arena_balance import UNIQUE_CHARGES
        for kind,delta in sorted(UNIQUE_CHARGES.get(item,{}).items()):
            label={'*':'有限次消耗品','sonar':'水听','scout':'侦察机','fighter':'战斗机'}[kind]
            parts.append('%s 次数 %+d'%(label,delta))
        rows.append('<p>%d　%s<br>%s</p>'%(index+1,title(port_items.ITEMS[item]),
                    '　·　'.join(parts) or '无可显示的数值修正'))
    return ''.join(rows)


def equipment_page(server):
    import port_arena,arena_balance,arena_effects
    db=sqlite3.connect(server.database)
    try:
        state=port_store.read(db)
    finally:
        db.close()
    port_store.select_ship(state)
    active=state.get('activeShip')
    owned=dict(state['ships'])
    cards=[]
    current=''
    if active in port_ships.SHIPS and owned.get(active,[False])[0] and active not in arena_balance.ARP_VISUAL_SHIPS:
        current='<h2>当前配件 · %s</h2>%s'%(title(port_ships.SHIPS[active]),
                    installed_upgrades(owned[active]) or '<p>尚未安装升级品</p>')
    for sid in sorted(arena_balance.ARP_VISUAL_SHIPS,key=lambda k:(k!=active,port_ships.SHIPS[k]['level'],k)):
        fitted=owned.get(sid,[False])[0] and sid not in state.get('locked',{})
        data=state if fitted else dict(ships=[(sid,port_ships._unfitted(True))],crews=(0,[],({},{})))
        ship=port_arena.native_ship(data,sid)
        guns=ship['guns']
        html=['<article><header><b>%s</b><small>%s</small></header>' % (
            title(port_ships.SHIPS[sid]),'当前出战' if sid==active and fitted else '已装备' if fitted else '基础配置')]
        html.append('<p>%d 耐久　·　%.1f 节　·　主炮 %.2f km</p>'%(
            ship['hp'],ship['motion'][0],guns['distance']*.03))
        html.append('<table><tr><th>主炮</th><th>装填</th><th>初速</th><th>单发伤害</th></tr>')
        for kind,ammo in zip(guns['ammoTypes'],guns['ammo']):
            delay=guns['delay']*guns['reloadFactor']*(guns['apReloadRatio'] if kind=='AP' else 1.)
            rounds=arena_balance.arp_salvos(guns,kind)
            shell=arena_effects.CATALOG['shells'][str(ammo[0])]
            html.append('<tr><td>%s%s</td><td>%.2f 秒</td><td>%d m/s</td><td>%d</td></tr>'%(
                kind,' ×%d'%rounds if rounds>1 else '',delay,ammo[1],shell['alphaDamage']))
        html.append('</table>')
        tubes=ship.get('tubes')
        if tubes:
            ammo=tubes['ammo'][0]
            html.append('<p>鱼雷　%.2f 秒　·　%.1f 节　·　%.1f km</p>'%(
                tubes['delay']*tubes['reloadFactor'],ammo[1],ammo[2]*.03))
        if sid in (arena_balance.MUSASHI,arena_balance.YAMATO):
            groups=set((g['ammoTypes'][0],g['ammo'][0][1],g['delay']) for g in ship['secondaries'])
            for kind,speed,delay in sorted(groups,reverse=True):
                html.append('<p>副炮 %s　%d m/s　·　%.2f 秒</p>'%(kind,speed,delay))
        for kind,label in [(0,'损害管制'),(9,'完全纳米舰体修复' if sid in (arena_balance.YAMATO,arena_balance.MUSASHI) else '船体纳米重构'),
                           (13,'海雾雷达'),(19,'维修领域' if sid==arena_balance.HARUNA else '日蚀'),(20,'克莱因力场')]:
            spec=ship['consumables'].get(kind)
            if spec:
                count=spec['numConsumables']
                html.append('<div>%s<span>%s　持续 %g 秒　冷却 %g 秒</span></div>'%(
                    label,'不限' if count<0 else '%d 次'%count,spec['workTime'],spec['reloadTime']))
        if fitted:
            html.append(installed_upgrades(owned[sid]))
        cards.append(''.join(html)+'</article>')
    return ("""<!doctype html><meta charset="utf-8"><style>
    body{background:#091e2b;color:#d3e5ea;font:16px Microsoft YaHei;margin:4% auto;width:94%;max-width:1440px}
    a,th,small{color:#75e6db}a,span,small{float:right}th{float:none}main{display:flex;flex-wrap:wrap}
    article{background:#103246;box-sizing:border-box;border-top:2px solid #49bfbc;padding:20px;margin:1%;width:48%}
    header{font-size:21px;color:white}table{width:100%;text-align:left;background:#0a2637}td,th,div{padding:7px}
    div{border-bottom:1px solid #305264}p{color:#a7c8d9}td:nth-child(2){color:#ffda80}
    @media(max-width:1050px){article{width:98%}}</style><a href="/asymmetric">返回战斗模式</a>
    """+current+"""<h1>ARP 装备参数</h1><p>按满耐久、无临时增益计算。已装备的舰船计入配件和舰长技能。连射时每轮间隔 1.5 秒，最后一轮打完后开始装填。</p>
    <p>海雾雷达可探测 16.5 km 内的舰船和 10 km 内的鱼雷。</p><main>""" + ''.join(cards)+'</main>').encode('utf8')


def asymmetric_page(server,params):
    msg='选择后持续生效，重启游戏也会保留。联合作战不受影响。'
    if params is not None:
        with server.writer:
            token=params.get('form',[])
            choice=params.get('choice',[])
            if len(token)==1 and server.forms.get(token[0])=='operation_voice':
                del server.forms[token[0]]
                voice=params.get('announcer',[])
                try:
                    operation_voice.choose(voice[0] if len(voice)==1 else '')
                    msg='行动语音已保存，战斗模式不变。'
                except (ValueError,IOError):
                    msg='语音保存失败，请检查语言包和保存目录。'
            elif (len(token)!=1 or server.forms.get(token[0])!='asymmetric' or
                    len(choice)!=1 or choice[0] not in MODES):
                msg='请求已失效，请重新选择。'
            else:
                del server.forms[token[0]]
                try:
                    select_asymmetric(choice[0])
                    msg='已保存。按 Esc 返回港口，选择「随机战」并点击「战斗！」。'
                except IOError:
                    msg='保存失败，请检查 saves 目录的写入权限。'
    current=selected_mode()
    cards=[]
    for key,teams,desc,rate in [('asymmetric1','6 对 9','III–XI 级　敌舰低 2 级',110),
                                ('asymmetric2','6 对 12','IV–XI 级　敌舰低 3 级',110),
                                ('challenge','4 对 20','不限等级　友舰 X 级　敌舰 VIII–X 级',120),
                                ('newport','纽波特防守','20 分钟 · 三波防守与三路总攻',100),
                                ('random','12 对 12','同级及相邻等级混合',120)]:
        if key=='newport':
            cards.append('<a href="/operations" class="%s"><b>行动</b><strong>选择行动</strong><span>III–XI 级 · 四个区间</span><small>选择难度和任务</small></a>' %
                         ('active' if current in operation_center.CHOICES else ''))
            continue
        cards.append('<button name="choice" value="%s" class="%s"><b>%s</b><strong>%s</strong>'
                     '<span>%s</span><small>基础收益 %d%%</small></button>'%
                     (key,'active' if key==current else '',MODES[key],teams,desc,rate))
    return (u"""<!doctype html><meta charset="utf-8"><style>
    body{background:#0b2131;color:#edf8ff;font:18px Microsoft YaHei;text-align:center;margin:10vh auto}
    h1{font-size:36px}p{line-height:1.7;color:#b8d5e3}em{color:#79e5d5;font-style:normal}
    button,a{display:inline-block;box-sizing:border-box;text-decoration:none;vertical-align:middle;padding:26px 8px;width:17%%;max-width:320px;margin:10px;border:1px solid #416779;
    background:#123448;color:white;font:18px Microsoft YaHei;cursor:pointer}
    button.active,button:hover,a.active,a:hover{background:#115556;border-color:#70f1dc}
    strong,b,small,span{display:block}strong{font-size:34px;margin:16px}small{color:#ffda80;margin-top:15px}
    </style><h1>战斗模式</h1><em>当前选择　%s</em>
    <form method="post" action="/asymmetric"><input type="hidden" name="form" value="%s">%s</form>
    <p>%s</p><a href="/division" style="width:auto;padding:12px 28px">军团与 AI 编队　›</a>
    <a href="/tasks" style="width:auto;padding:12px 28px">挑战与战役　›</a>
    <a href="/rewards" style="width:auto;padding:12px 28px">收益与信号旗　›</a>
    <a href="/arp-equipment" style="width:auto;padding:12px 28px">ARP 装备参数　›</a>
    %s
    <p>极限挑战　·　3 艘 X 级友舰　·　敌方至多 4 艘驱逐舰，0–2 艘航母<br>
    行动　·　可跨级参战。占领补给圈可提升航速、缩短装填时间。部分行动提供维修船，靠近可每秒恢复 0.5%% 耐久。<br>
    港口仍显示随机战。按 F8 可随时更改，选择普通随机战即可恢复。</p>
    """%(MODES[current],server.new_form('asymmetric'),''.join(cards),msg,
         operation_voice.form(server.new_form('operation_voice')))).encode('utf8')


class Handler(BaseHTTPServer.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def log_error(self,format,*args):
        import sys
        sys.stderr.write('port http %s\n'%(format%args))
    def do_GET(self):self.page(False)
    def do_POST(self):self.page(True)
    def reply(self,body,mime,cache='no-store'):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control',cache)
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        try:self.wfile.write(body)
        except socket.error:pass  # The player closed CEF during an image request.
    def submit(self,db,path,params):
        forms=params.get('form',[])
        with self.server.writer:
            if len(forms)!=1 or self.server.forms.get(forms[0])!=path:
                return '页面已过期或已提交，请检查余额与库存。'
            del self.server.forms[forms[0]]
            try:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    before=port_store.read(db)
                    state=copy.deepcopy(before)
                    locate=path=='shop' and params.get('operation')==['locate']
                    if locate:
                        item=int(params['item'][0])
                        ship=port_ships.SHIPS[item]
                        if (not port_ships.shop_eligible(ship) or not dict(state['ships']).get(item,(False,))[0] or
                                item in state.get('locked',{}) or item in state.get('battleLocked',{})):
                            return '这艘舰船尚未入港或正在战斗，暂时无法选中。'
                        state['activeShip']=item
                        msg='已请求选中 %s（%s）。关闭商店后若仍未看到，请清除港口的舰船筛选。'%(title(ship),ship['index'])
                    elif path=='shop' and params.get('operation') not in (None,['buy']):
                        raise ValueError('Invalid shop action')
                    elif path=='roster':
                        msg=port_clan.apply(state,params)
                    elif path=='division':
                        import port_division
                        msg=port_division.apply(state,params)
                    elif path=='rewards':
                        import reward_board
                        msg=reward_board.apply(state,params)
                    elif path=='settings':
                        msg=port_modifiers.apply(state,params)
                    elif path=='tech-tree':
                        from port_tech_tree import apply as apply_research
                        msg=apply_research(state,params)
                    else:
                        item=int(params['item'][0])
                        amount=int(params.get('amount',['1'])[0])
                        name=trade(state,path,item,amount)
                        msg={'inventory':'已出售','shop':'已购买','armory':'已入库'}[path]+'　'+name
                        if path=='shop' and item in port_items.PREMIUM_OFFERS:
                            msg+='。已生效，剩余时间可在高级账号分类查看。'
                        elif path=='shop':
                            state['activeShip']=item
                            msg+='（%s）。已入港。若被筛选隐藏，请在港口重置筛选。'%port_ships.SHIPS[item]['index']
                        if amount>1:msg+=' × '+str(amount)
                    calls=port_changes.updates(before,state)
                    if locate and before['activeShip']==item:
                        calls.append(port_changes.call('receiveActiveShip',struct.pack('<I',item)))
                    port_store.save(db,state)
                if calls:self.server.notify(calls)
                return msg
            except (ValueError,KeyError,OverflowError) as exc:
                if path in ('roster','division','rewards') and exc.args and isinstance(exc.args[0],unicode):
                    return cgi.escape(exc.args[0])
                if path=='settings':
                    if params.get('operation')==['playerName']:
                        return port_modifiers.PLAYER_NAME_GUIDE
                    return '无法保存，请检查数值范围或科技树舰船。'
                if path=='tech-tree':
                    return '无法完成，请检查舰船适配、前置配件、经验、银币和船位。'
                return '无法完成，请检查余额、库存、适用战舰和空位。'
    def page(self,write):
        if self.headers.get('Host')!=self.server.host:return self.send_error(400)
        target=urlsplit(self.path)
        resource=target.path
        if not write:
            if resource=='/arp-equipment':
                return self.reply(equipment_page(self.server),'text/html; charset=utf-8')
            if resource in ('/operations','/operations-card'):
                return self.reply(operation_center.lobby(self.server),'text/html; charset=utf-8')
            if resource=='/newport':
                band=parse_qs(target.query).get('band',['veteran'])[0]
                if band not in operation_center.BY_KEY:
                    return self.send_error(404)
                preview=parse_qs(target.query).get('action',[None])[0]
                return self.reply(operation_center.page(self.server,None,band,preview),'text/html; charset=utf-8')
            if resource=='/newport-briefing.png':
                with open(os.path.join(ROOT,'newport_briefing.png'),'rb') as image:
                    return self.reply(image.read(),'image/png')
            if resource in port_art.ART:
                return self.reply(port_art.load(resource),'image/png' if resource.endswith('.png') else 'image/jpeg','private, max-age=86400')
            if resource in ('/port.js','/port.css'):
                with open(os.path.join(ROOT,resource[1:]),'rb') as f:body=f.read()
                return self.reply(body,'text/css; charset=utf-8' if resource.endswith('.css') else 'application/javascript; charset=utf-8')
            if resource=='/favicon.ico':
                self.send_response(204)
                self.end_headers()
                return
        path=resource.strip('/')
        if path.startswith('roster/'):path='roster'
        if path not in ('asymmetric','newport','division','tasks','rewards') and path not in PAGES:return self.send_error(404)
        params=None
        if write:
            if path not in ('asymmetric','newport') and path not in FORM_PAGES:return self.send_error(405)
            base='http://'+self.server.host
            if self.headers.get('Origin',base)!=base or not self.headers.get('Referer',base+'/').startswith(base+'/'):
                return self.send_error(403)
            try:n=int(self.headers.get('Content-Length','0'))
            except ValueError:return self.send_error(400)
            if not 0<n<=(4096 if path in ('roster','settings','division','rewards') else 256):return self.send_error(400)
            if self.headers.gettype()!='application/x-www-form-urlencoded':return self.send_error(415)
            params=parse_qs(self.rfile.read(n),keep_blank_values=True)
        if path=='newport':
            return self.reply(operation_center.page(self.server,params),'text/html; charset=utf-8')
        if path=='asymmetric':
            return self.reply(asymmetric_page(self.server,params),'text/html; charset=utf-8')
        # Keep the native Clans panel's URL and chrome. Its three AI tabs
        # use the exact same action handler and one-shot forms as F8.
        form_path=path
        office=None
        if path=='roster':
            import division_board
            query=parse_qs(target.query)
            if write and 'officeView' in params:
                query['view']=params['officeView']
            if query.get('view',[''])[0] in dict(division_board.CLAN_VIEWS):
                office=query
                form_path='division'
        db=sqlite3.connect(self.server.database)
        try:
            msg=self.submit(db,form_path,params) if write else ''
            state=port_store.read(db)
        finally:db.close()
        if path=='tasks':
            import task_board
            tab=parse_qs(target.query).get('chapter',['monthly'])[0]
            return self.reply(task_board.render(state,tab),'text/html; charset=utf-8')
        if path=='roster':
            tokens={'base':self.server.new_form('roster')}
            for tab,label in division_board.CLAN_VIEWS:
                tokens[tab]=self.server.new_form('division')
            return self.reply(render(state,path,'',msg,office,clan_tokens=tokens),'text/html; charset=utf-8')
        nonce=self.server.new_form(form_path) if form_path in FORM_PAGES else ''
        if path=='rewards':
            import reward_board
            tab=parse_qs(target.query).get('tab',['income'])[0]
            return self.reply(reward_board.render(state,nonce,msg,tab),'text/html; charset=utf-8')
        if path=='division':
            import division_board
            return self.reply(division_board.render(state,nonce,msg,parse_qs(target.query)),'text/html; charset=utf-8')
        branch=False
        if path=='tech-tree':
            from port_tech_tree import SHOP_LINES
            lines=parse_qs(target.query).get('line',[])
            if len(lines)==1 and lines[0] in SHOP_LINES:
                branch=lines[0]
        self.reply(render(state,path,nonce,msg,office,branch),'text/html; charset=utf-8')

def start(notify,port=20714,database=None):
    http=LocalHTTP((b'127.0.0.1',port),Handler)
    http.host='127.0.0.1:%d'%http.server_port
    http.database=database or port_store.DB
    http.writer=threading.Lock()
    http.forms=OrderedDict()
    http.notify=notify
    thread=threading.Thread(target=http.serve_forever)
    thread.daemon=True
    thread.start()
    return http

