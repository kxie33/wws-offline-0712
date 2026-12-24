# coding: utf-8
"""Local F8 clan office for the 1219756 embedded browser."""
from __future__ import unicode_literals
import time
import re
import port_art
import port_clan as base
import port_division as div
import port_ships
from port_catalog import RANK

VIEWS=(('recruit','招募中心'),('team','出战编队'),('members','成员管理'),('base','军团运营'))
KINDS=(('all','全部舰种'),)+div.CLASSES
CLAN_VIEWS=VIEWS[:3]

STYLE="""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>军团与 AI 编队</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#061a26;color:#effaff;font:16px/1.5 "Microsoft YaHei",sans-serif}
body:before{content:"";position:fixed;left:0;right:0;top:0;bottom:0;z-index:-1;background:linear-gradient(135deg,rgba(4,23,35,.75),#061b29),url(/art/bg-naval.jpg) center/cover}
main{width:94%;max-width:1370px;margin:auto;padding:3vh 0 6vh}h1,h2,h3,p,form{margin:0}
h1{font-size:28px;letter-spacing:1px}h2{font-size:20px}h3{font-size:17px}p,small{color:#b4cfdd;font-size:14px}
p{margin:7px 0;line-height:1.7}a,summary{color:#7be6db;text-decoration:none;cursor:pointer}a:hover{color:white}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:15px}header a{margin-left:20px}
"""
PANEL_CSS="""
.line,.tools,.tabs,.grid,.pills,.actions{display:flex;align-items:center}.line,.tools,.grid{justify-content:space-between}
.line,.tools,.grid,.pills,.actions{flex-wrap:wrap}
strong{color:#7fe6d2}b{color:#ffcf81}.bar,section,article{border:1px solid #30566b;background:rgba(9,37,54,.96)}
.bar{padding:14px 22px;border-left:4px solid #62dad2;background:linear-gradient(110deg,#103e52,#09283a)}
.bar small,.col small{display:block}.bar span{font-size:20px;font-weight:bold}.bar h2{max-width:44%;overflow-wrap:break-word}
.tabs{border-bottom:1px solid #456778;margin:15px 0}.tabs a{padding:12px 28px;color:#cae3ee;border-bottom:3px solid transparent}
.tabs .on,.tabs a:hover{border-color:#6be7dc;background:#153d51;color:#fff}
section{padding:16px 20px;margin:14px 0}.grid{align-items:stretch;justify-content:flex-start;margin:0 -0.65%}
article{margin:7px .65%;width:32%;padding:15px 18px;background:linear-gradient(155deg,#124057,#0b2b3e 75%)}
.hull{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #396477;padding:5px 0;margin:4px 0 10px}
.hull img{width:51%;height:74px;object-fit:contain}.hull strong{max-width:49%}
.fee{font-weight:bold;margin:7px 0}.fee small{font-weight:normal}.short{color:#ffac96}
article.rare{border-color:#d7aa64;background:linear-gradient(140deg,#493a37,#102f41 66%)}
.rare .hull strong,.rare .fee{color:#ffda91}.rare .label{font-size:13px;padding:2px 7px;background:#765329;color:#ffeaba}
button,input,select{border:1px solid #426e82;background:#061f30;color:#effaff;padding:7px 11px;font:15px "Microsoft YaHei";max-width:100%}
input:focus,select:focus{outline:1px solid #71daca}button{background:#155366;border-color:#448c9e;cursor:pointer;white-space:nowrap}
button:hover{background:#197675;border-color:#8af4e2}button.main{background:#a34913;border-color:#f5994f;font-weight:bold}
button.main:hover{background:#cf6221}button:disabled{cursor:default;background:#193846;border-color:#38566a;color:#83a3b1}
.pills{margin:8px 0}.pills input{position:absolute;opacity:0}.pills span{display:block;background:#0b2b3e;text-align:center;min-width:43px;
padding:6px;border:1px solid #406477;margin-right:5px;cursor:pointer}.pills input:checked+span{background:#185755;color:white;border-color:#76ebdf}
.pills input:disabled+span{opacity:.35;cursor:default}.pills input:focus+span{outline:1px solid white}
.actions>*{margin:3px 7px 3px 0}.tools{margin-top:8px}.tools label{font-size:14px;color:#bbd7e3;margin:4px 0}
.tools label input,.tools label select{display:block;margin-top:4px;width:100%}.tools .half{width:49%}
.hint{min-height:43px}.notice{background:#15475a;border-left:3px solid #f6cc7c;padding:10px 18px;margin:12px 0}
.member{border-top:1px solid #315569;padding:12px 0}.member .col{min-width:19%;overflow-wrap:anywhere}
.member img{width:94px;height:45px;object-fit:contain;vertical-align:middle;margin-right:10px}
.member summary{margin-top:6px;font-size:14px}.member details[open]{background:#0e3044;padding:12px 16px}
.position{font-size:18px;color:#9fe5de;margin-right:10px}.danger{background:#693638;border-color:#ac6868}
.welcome{max-width:900px;margin:7vh auto;padding:32px}.number{font-size:26px}.mini{padding:10px 16px}
@media(max-width:1050px){article{width:48.7%}.tabs a{padding:9px 18px}.bar h2{width:100%;max-width:none}
.member .col{min-width:30%}body,button,select,input{font-size:14px}.member img{display:none}}
"""
STYLE+=PANEL_CSS+"""
</style></head><body><main><header><h1>军团与 AI 编队</h1><nav><a href="/roster">海军基地</a>
<a href="/rewards?tab=operations">收益分成</a><a href="/asymmetric">返回战斗模式　›</a></nav></header>"""

TIMER="""<script>
(function(){
 var button=document.getElementById('refresh');
 if(!button)return;
 var end=Date.now()+Number(button.getAttribute('data-wait'))*1000;
 function tick(){
  var n=Math.ceil((end-Date.now())/1000);
  button.disabled=n>0;
  button.textContent=n>0?'等待 '+n+' 秒':'刷新候选人';
  if(n>0)setTimeout(tick,200);
 }
 tick();
})();
</script>"""


def title(sid):
    import port_web
    ship=port_ships.SHIPS.get(sid)
    return RANK[ship['level']]+' '+port_web.title(ship) if ship else '待换舰'


def art(sid):
    path='/art/s%d.png'%sid
    return '<img src="%s" alt="">'%path if path in port_art.ART else ''


def options(items,current=None):
    return ''.join('<option value="{}"{}>{}</option>'.format(key,' selected' if key==current else '',label)
                   for key,label in items)


def hidden(name,key):
    return '<input type="hidden" name="{}" value="{}">'.format(name,base._escape(str(key)))


def button(action,label,disabled=False,style=''):
    return '<button name="action" value="{}" class="{}"{}>{}</button>'.format(
        action,style,' disabled' if disabled else '',label)


class Office(object):
    def __init__(self,state,nonce,query,path='/division'):
        self.state=state
        self.nonce=nonce
        self.path=path
        self.coal=state['wallet'].get('coal',0)
        self.clan=state.get('localClan',{})
        self.members=self.clan.get('officers',[])
        self.queue=div.active(self.clan)
        self.limit=div.max_level(state)
        self.batch=self.clan.get('recruitment',{})
        self.capacity=base.capacity(state)
        self.view=query.get('view',['recruit'])[0]
        if self.view not in dict(VIEWS):
            self.view='recruit'
        self.filters={}
        for field,allowed in (('kind',div.LABEL),('status',('all','active','reserve')),
                              ('rank',tuple(str(i) for i in xrange(1,12)))):
            choice=query.get(field,['all'])[0]
            self.filters[field]=choice if choice in allowed else 'all'

    def form(self,body,member=None):
        path=self.path+'?view='+self.view
        if self.path=='/roster':
            body=hidden('officeView',self.view)+body
        if self.view=='members':
            path+=''.join('&amp;{}={}'.format(key,val) for key,val in sorted(self.filters.items()))
        return '<form method="post" action="{}">{}{}{}</form>'.format(
            path,hidden('form',self.nonce),hidden('uid',member['uid']) if member else '',body)

    def welcome(self):
        return ('<section class="welcome"><h2>建立本机军团</h2><p>初始 30 个名额包含军团长。招募 AI 成员后，'
                '可指定最多 11 名队友随你出战，也可以留在预备队。成员不会占用你的舰长或船位。</p>'+
                self.form('<div class="tools"><label>军团标签<input required name="tag" maxlength="5" placeholder="2–5 位字母或数字"></label>'
                          '<label>军团名称<input required name="name" maxlength="32" placeholder="2–32 个字符"></label>'+
                          button('create','免费创建军团',False,'main')+'</div>')+'</section>')

    def banner(self):
        header=('<div class="line bar"><h2>[{}]　{}</h2><div><small>军团人数（含你）</small><span>{} / {}</span></div>'
                '<div><small>出战编队{}</small><span>{} / {}</span></div><div><small>预备队</small><span>{}</span></div>'
                '<div><small>招募上限</small><span>{} 级</span></div><div><small>石油</small><span>{:,}</span></div></div>').format(
                    base._escape(self.clan['tag']),base._escape(self.clan['name']),len(self.members)+1,self.capacity,
                    ' · 已暂停' if self.clan.get('standby') else '',len(self.queue),div.LIMIT,
                    len(self.members)-len(self.queue),RANK[self.limit],self.clan['oil'])
        if self.path=='/roster':
            return header
        return header+'<nav class="tabs">'+''.join(
            '<a class="{}" href="/division?view={}">{}</a>'.format('on' if self.view==key else '',key,text)
            for key,text in VIEWS)+'</nav>'

    def recruit(self):
        level=min(self.limit,self.batch.get('level',self.limit))
        kind=self.batch.get('kind','all')
        wait=div.remaining(self.clan,time.time())
        pills=''.join('<label><input type="radio" name="level" value="{}"{}{}><span>{}</span></label>'.format(
            i,' checked' if level==i else '',' disabled' if i>self.limit else '',RANK[i]) for i in xrange(1,12))
        selector=('<div class="line"><div class="pills">{}</div><div class="actions"><select name="kind">{}</select>'
                  '<button id="refresh" class="main" name="action" value="refresh" data-wait="{}">刷新候选人</button>'
                  '</div></div>').format(pills,options(KINDS,kind),wait)
        out=['<section><div class="line"><h2>选择招募等级</h2><strong>可用煤炭　{:,}</strong></div>'.format(self.coal),
             self.form(selector),'<p>按当前港口最高舰船等级开放。免费刷新最多 6 人，冷却 4 秒。招募时一次扣费，出战不收费。</p>',
             '<p>VIII–XI 级有对应舰种时，每批有 {}% 概率出现一名 ARP 成员，费用为同级的 {} 倍。'
             '赤龙仅在 XI 级「全部舰种」中出现，需有空余的 AI 航母位才能派遣。</p>'.format(div.ARP_CHANCE,div.ARP_FACTOR),
             '<details><summary>各级招募费用与换舰规则</summary><p>'+
             '　·　'.join('{} 级 {:,}'.format(RANK[i],div.COAL[i]) for i in xrange(1,len(div.COAL)))+
             ' 煤炭。换舰只补正差价，降级、解聘不退煤炭。临时适配分房免费。</p></details></section>']
        if len(self.members)+1>=self.capacity:
            out.append('<div class="notice">名册已满。可在 <a href="/division?view=base">军团运营</a> 扩建总部或在成员管理中调整预备队。</div>')
        rows=self.batch.get('rows',[])
        if not rows:
            out.append('<section><h2>等待新一批候选人</h2><p>选好等级和舰种后点击「刷新候选人」。'
                       '可先加入预备队，也可以直接编入出战队列。</p></section>')
        else:
            out.append('<div class="line"><h2>本批候选人　{} 级 · {}</h2><small>剩余 {} 人　·　入队后可调整呼号与战术</small></div>'.format(
                RANK[self.batch['level']],dict(KINDS)[kind],len(rows)))
        out.append('<div class="grid">')
        for row in rows:
            sid=row['sid']
            role,hint=div.ORDERS[row['role']]
            cost=div.cost(sid)
            rare=sid in port_ships.ARP_CREWS
            full=len(self.members)+1>=self.capacity or self.batch['level']>self.limit or cost>self.coal
            actions=button('recruit','招募至预备队',full)+button('recruit_deploy','招募并编入',full or len(self.queue)>=div.LIMIT,'main')
            fee='<div class="fee">招募　{:,} 煤炭　{}</div>'.format(cost,
                '<small class="short">还差 {:,}</small>'.format(cost-self.coal) if cost>self.coal else '')
            out.append(('{}<div class="line"><h3>{}</h3>{}<small>{}</small></div><div class="hull"><strong>{}</strong>{}</div>'
                        '<p class="hint"><b>{}</b>　{}</p>{}{}</article>').format(
                            '<article class="rare">' if rare else '<article>',base._escape(row['name']),
                            '<span class="label">ARP · 稀有</span>' if rare else '',div.LABEL[row['kind']],title(sid),art(sid),role,hint,fee,
                            self.form('<div class="actions">'+actions+'</div>',row)))
        out.append('</div>'+TIMER)
        return ''.join(out)

    def identity(self,o):
        return ('<div class="col"><h3>{}</h3><small>{}　·　{}</small></div>'
                '<div class="col"><strong>{}</strong><small>{}</small></div>'
                '<div class="col">{} 场　{} 胜　{} 击沉<small>累计伤害 {:,}</small></div>').format(
                   base._escape(o['name']),div.LABEL[o['kind']],div.ORDERS[o['role']][0],title(o['sid']),
                   '僚舰 %02d'%o['slot'] if o['slot'] else '预备队',o['battles'],o['wins'],o['kills'],o['damage'])

    def team(self):
        paused=self.clan.get('standby',False)
        toggle=self.form(hidden('standby','no' if paused else 'yes')+button('toggle','恢复派遣' if paused else '暂停派遣'))
        out=['<section><div class="line"><h2>出战顺位</h2>'+toggle+'</div>',
             '<p>随机战最多 11 人，联合 7 人，不对称 5 人，极限挑战 3 人。行动保留维修、运输和任务舰。'
             '依次派遣适合本局的成员，原舰不符合分房时临时换用同舰种战舰。无对应舰种时跳过，空位由普通 AI 补齐。</p>'
             '<p>调整从下次排队生效。暂停时保留顺位，不派遣成员。赤龙仅替换已有的普通友方 AI 航母，行动任务舰保留。</p>']
        for o in self.queue:
            menu=options([(i,'第 %02d 位'%i) for i in xrange(1,len(self.queue)+1)],o['slot'])
            actions='<div class="actions"><select name="position">'+menu+'</select>'+button('move','调整')+button('reserve','调回预备队')+'</div>'
            out.append('<div class="member line"><b class="position">%02d</b>'%o['slot']+
                       art(o['sid'])+self.identity(o)+self.form(actions,o)+'</div>')
        out.append('<p>剩余 {0} 个位置　<a href="{1}?view=members&amp;status=reserve">从预备队调入或轮换　›</a>'
                   '　<a href="{1}?view=recruit">招募新成员　›</a></p></section>'.format(div.LIMIT-len(self.queue),self.path))
        return ''.join(out)

    def manage(self,o):
        fields=('<div class="tools"><label>成员呼号<input name="callsign" maxlength="12" required value="{}"></label>'
                '<label>战术偏好<select name="role">{}</select></label>').format(
                    base._escape(o['name']),options([(role,div.ORDERS[role][0]) for role in div.ROLES[o['kind']]],o['role']))
        choices=[]
        for c in self.batch.get('rows',[]):
            if c['kind']==o['kind'] and c['sid']!=o['sid']:
                delta=div.refit_cost(o['sid'],c['sid'])
                choices.append((c['uid'],title(c['sid'])+(' · 补 {:,} 煤炭'.format(delta) if delta else ' · 免费')))
        fields+=hidden('original',o['sid'])
        fields+='<label>从当前候选人换舰<select name="replacement">'+options([('','保留原舰')]+choices)+'</select></label>'
        fields+=button('edit','保存配置')+'</div>'
        result=[]
        last=o.get('lastSortie')
        if last:
            result.append('<small>上次出战　{}　·　伤害 {:,}　·　击沉 {}</small>'.format(
                title(last['sid']),last['damage'],last['kills']))
        result.extend(['<details><summary>调整呼号、战术与战舰</summary>',self.form(fields,o),
                       '<p>呼号限 2–12 位英文字母、数字、短横线或下划线。换舰会消耗同舰种候选人，保留战绩，只补正差价，降级不退款。可用煤炭 {:,}。</p>'.format(self.coal)])
        if not o['slot']:
            result.append(self.form('<div class="actions"><label><input type="checkbox" name="confirm" value="yes" required>'
                                    '确认删除此成员及其战绩</label>'+button('release','解聘',False,'danger')+'</div>',o))
        return ''.join(result)+'</details>'

    def roster(self):
        filters=self.filters
        criteria=(('kind',KINDS+(('AirCarrier','航空母舰'),)),('status',(('all','全部成员'),('active','出战中'),('reserve','预备队'))),
                  ('rank',[('all','全部等级')]+[(str(i),RANK[i]) for i in xrange(1,12)]))
        controls=''.join('<select name="{}">{}</select>'.format(key,options(values,filters[key])) for key,values in criteria)
        out=['<section><div class="line"><h2>成员管理</h2><form class="actions" method="get" action="'+self.path+'">'+
             hidden('view','members')+controls+'<button>筛选</button><a href="'+self.path+'?view=members">清除</a></form></div>',
             '<p>调入后排在队尾。轮换时直接接替所选队员的顺位，被替换的成员回到预备队。</p>']
        count=0
        for o in sorted(self.members,key=lambda m:(m['slot'] or div.LIMIT+1,m['name'])):
            rank=str(port_ships.SHIPS.get(o['sid'],{}).get('level',0))
            if (filters['kind'] not in ('all',o['kind']) or filters['rank'] not in ('all',rank) or
                    filters['status'] not in ('all','active' if o['slot'] else 'reserve')):
                continue
            count+=1
            action=button('reserve','调回预备队') if o['slot'] else button('deploy','编入分舰队',len(self.queue)>=div.LIMIT)
            if not o['slot'] and self.queue:
                menu=options([(m['uid'],'%02d · %s'%(m['slot'],base._escape(m['name']))) for m in self.queue])
                action+='<select name="other">'+menu+'</select>'+button('swap','轮换')
            out.append('<div class="member"><div class="line">'+self.identity(o)+
                       self.form('<div class="actions">'+action+'</div>',o)+'</div>'+self.manage(o)+'</div>')
        if not count:
            link=('<label class="switchLink" for="tab-recruit">前往招募中心　›</label>' if self.path=='/roster'
                  else '<a href="/division?view=recruit">前往招募中心　›</a>')
            out.append('<p>此列表暂无成员。'+link+'</p>')
        return ''.join(out)+'</section>'

    def operations(self):
        clan=self.clan
        benefits=base._benefits(clan)
        claimed=self.state.get('localClanClaimDay',-1)>=base._today()
        supplies=base._summary(benefits) if benefits else '建设收益设施后可领取每日补给。'
        donate=options([(v,'{:,} 银币换 {:,} 石油'.format(v*base.CREDITS_PER_OIL,v)) for v in base.DONATIONS])
        out=['<section><div class="line"><div><h2>今日补给</h2><p>'+supplies+'</p></div>'+
             self.form(button('claim','已领取' if claimed else '领取今日补给',claimed or not benefits,'main'))+'</div>',
             '<div class="line"><p>银币 {:,}　·　累计贡献 {:,} 石油</p>'.format(self.state['wallet']['credits'],clan['contributed'])+
             self.form('<div class="actions"><select name="oil">'+donate+'</select>'+button('donate','捐献')+'</div>')+'</div></section>',
             '<div class="line"><h2>基地设施</h2><a href="/roster">基地详情与军团资料　›</a></div><div class="grid">']
        for facility in base.FACILITIES:
            code=facility['code']
            n=base._level(clan,code)
            levels=facility['levels']
            name=base.NAMES[code][0]
            out.append('<article><div class="line"><h3>{}</h3><strong>{} / {}</strong></div>'.format(name,n,len(levels)))
            if n:
                out.append('<p>当前　{}</p>'.format(base._effect(facility,levels[n-1])))
            if n<len(levels):
                stage=levels[n]
                cost=stage['cost']
                out.append('<p>下一级　{}</p>'.format(base._effect(facility,stage)))
                out.append(self.form(hidden('facility',code)+hidden('level',n)+
                                     button('build','升级 · {:,} 石油'.format(cost),cost>clan['oil'])))
            else:
                out.append('<p>已达到最高等级</p>')
            out.append('</article>')
        totals=[sum(m[key] for m in self.members) for key in ('battles','wins','kills','damage')]
        out.append('</div><section><h2>在册成员累计战绩</h2><p>出战 {:,} 人次　·　胜利 {:,} 人次　·　击沉 {:,} 艘'
                   '　·　伤害 {:,}</p></section>'.format(*totals))
        return ''.join(out)



    def panel(self):
        if not self.clan:
            return self.welcome()
        views=dict(recruit=self.recruit,team=self.team,members=self.roster,base=self.operations)
        return self.banner()+views[self.view]()


def embedded(state, current, query, tokens):
    """The dock browser may intercept navigations to its own clan URL."""
    tabs=(('base','军团'),)+CLAN_VIEWS
    out=[]
    css=[]
    for key,label in tabs:
        out.append('<input type="radio" name="clanTab" class="clanSwitch" id="tab-{}"{}>'.format(
            key,' checked' if key==current else ''))
        css.append('#tab-%s:checked~main #pane-%s{display:block}'%(key,key))
        css.append('#tab-%s:checked~header label[for="tab-%s"]{border-color:#5cf1db;color:white;background:#15475a}'%(key,key))
    # The F8 stylesheet also contains global selectors. Keep them off the base.
    def scope(match):
        selectors=match.group(2)
        if selectors.startswith('@'):
            return match.group(0)
        return match.group(1)+','.join('.clanOffice '+s.strip() for s in selectors.split(','))+'{'
    css.append(re.sub(r'(^|(?<=[{}]))\s*([^{}]+)\{',scope,PANEL_CSS))
    css.append('''.clanSwitch{position:absolute;left:-9999px}.clanPane{display:none}
      header nav label{line-height:46px;cursor:pointer;white-space:nowrap;padding:0 16px;
      color:#b4cbd2;border-bottom:2px solid transparent}header nav label:hover{color:white;background:#15475a}
      .clanOffice h2,.clanOffice h3,.clanOffice form{margin:0}.clanOffice p,.clanOffice small{font-size:14px;color:#b4cfdd}
      .clanOffice a,.clanOffice summary,.clan label.switchLink{color:#7be6db;text-decoration:none;cursor:pointer}
      .clanOffice a:hover,.clanOffice .switchLink:hover{color:white}.clanOffice .bar{margin-bottom:12px}
      .clanOffice .switchLink{color:#83f5de;cursor:pointer}''')
    out.append('<style>'+''.join(css)+'</style>')
    nav=''.join('<label for="tab-{}">{}</label>'.format(k,label) for k,label in tabs)
    panes=[]
    for key,label in sorted(tabs,key=lambda pair:pair[0]!=current):
        if key=='base':
            panel=base.render(state,tokens[key])
        else:
            office=Office(state,tokens[key],query if key==current else {'view':[key]},'/roster')
            panel='<div class="clanOffice">'+office.panel()+'</div>'
        panes.append('<div id="pane-{}" class="clanPane">{}</div>'.format(key,panel))
    return ''.join(out),nav,''.join(panes)+TIMER


def render(state,nonce,message,query):
    out=[STYLE]
    if message:
        out.append('<div class="notice">'+message+'</div>')
    out.append(Office(state,nonce,query).panel())
    return (''.join(out)+'</main></body></html>').encode('utf8')
