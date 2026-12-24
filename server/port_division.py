# coding: utf-8
"""Local clan recruitment and persistent deployment order. No writes to player ships or crews."""
from __future__ import unicode_literals
import math
import random
import time
import os
import re
import port_clan
from ocean_tactics import ROLES

# Keep the first two legacy Ocean identities and fill normal ally seats only.
SLOTS=(1003,1006,1002,1004,1005,1007,1009,1008,1010,1011,1012)
LIMIT=len(SLOTS)
BATCH,COOLDOWN=6,4
CALLSIGNS=('Falcon','Keel','Vega','Frost','Lynx','Raven','Nova','Coral','Orion','Echo',
           'Drake','Kite','Surf','Dawn','Talon','Luna','Gale','Reef','Lance','Sky')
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


def max_level(state):
    import port_ships
    return max([port_ships.SHIPS[sid]['level'] for sid,row in state['ships']
                if row[0] and sid in port_ships.SHIPS] or [0])


def ships(level):
    """Only the normal queue's usable surface ships, including fitted XI hulls."""
    from port_arena import battle_pools
    pool=battle_pools([level]).get(level,{})
    return {kind:sorted(pool.get(kind,())) for kind in ROLES}


def remaining(clan,now):
    # Wall time survives a port restart. Bound a backwards clock jump.
    until=clan.get('recruitment',{}).get('until',0)
    delta=until-now
    return int(math.ceil(delta)) if 0<delta<=COOLDOWN else 0


def refresh(state,params,now):
    clan=state['localClan']
    wait=remaining(clan,now)
    if wait:
        raise ValueError('请等待 %d 秒后再刷新。'%wait)
    raw=port_clan._field(params,'level')
    if raw not in [str(i) for i in xrange(1,max_level(state)+1)]:
        raise ValueError('招募等级不能超过当前拥有的最高等级战舰。')
    level=int(raw)
    kind=port_clan._field(params,'kind','all')
    if kind!='all' and kind not in ROLES:
        raise ValueError('未知的舰种。')
    rng=random.SystemRandom()
    pool=ships(level)
    groups=[k for k,_ in CLASSES if pool[k] and kind in (k,'all')]
    if not groups:
        raise ValueError('该等级没有可用的此类战舰，请改选其他舰种。')
    names={o['name'].lower() for o in clan.get('officers',[])}
    rows=[]
    # Rotate classes before drawing a second ship of any class.
    for group in groups:
        rng.shuffle(pool[group])
    while groups and len(rows)<BATCH:
        group=groups.pop(0)
        sid=pool[group].pop()
        if pool[group]:
            groups.append(group)
        while True:
            name='%s%02d'%(rng.choice(CALLSIGNS),rng.randrange(1,100))
            if name.lower() not in names:
                names.add(name.lower())
                break
        rows.append(dict(uid=os.urandom(8).encode('hex'),kind=group,sid=sid,
                         role=rng.choice(ROLES[group]),name=name))
    clan['recruitment']=dict(rows=rows,level=level,kind=kind,until=now+COOLDOWN)
    return '已刷新 %d 名候选人。'%len(rows)


def active(clan):
    return sorted((o for o in clan.get('officers',[]) if 1<=o.get('slot',0)<=LIMIT),
                  key=lambda o:o['slot'])


def reorder(queue):
    for i,o in enumerate(queue,1):
        o['slot']=i


def apply(state,params,now=None):
    def value(key,default=None):
        return port_clan._field(params,key,default)
    action=value('action')
    if action in ('create','claim','donate','build'):
        return port_clan.apply(state,params)
    clan=state.get('localClan')
    if not clan:
        raise ValueError('请先创建军团。')
    if action=='refresh':
        return refresh(state,params,time.time() if now is None else now)
    if action=='toggle':
        clan['standby']=value('standby')=='yes'
        return '已暂停派遣，保留编队。' if clan['standby'] else '已恢复派遣。'
    officers=clan.get('officers',[])
    hiring=action in ('recruit','recruit_deploy')
    candidates=clan.get('recruitment',{}).get('rows',[])
    uid=value('uid')
    entry=next((o for o in (candidates if hiring else officers) if o['uid']==uid),None)
    if not entry:
        raise ValueError('候选人已被招募或名单已更新，请重新选择。' if hiring else '成员已变更，请刷新名单。')
    if hiring or action=='edit':
        kind=entry['kind']
        role=value('role',entry['role'])
        if role not in ROLES[kind]:
            raise ValueError('请为该舰种选择合适的战术。')
        name=value('callsign',entry['name'])
        if not re.match(r'^[A-Za-z0-9_-]{2,12}\Z',name):
            raise ValueError('呼号限 2 至 12 位英文字母、数字、短横线或下划线。')
        if any(o is not entry and o['name'].lower()==name.lower() for o in officers):
            raise ValueError('军团内已有同名成员。')
        deploy=action=='recruit_deploy'
        if deploy and len(active(clan))>=LIMIT:
            raise ValueError('编队已满，可先招募至预备队。')
        replacement=value('replacement','') if not hiring else ''
        if hiring or replacement:
            ticket=entry if hiring else next((r for r in candidates if r['uid']==replacement and r['kind']==kind),None)
            if not ticket:
                raise ValueError('换舰人选已变更，请重新选择。')
            level=clan['recruitment']['level']
            if level>max_level(state) or ticket['sid'] not in ships(level)[kind]:
                raise ValueError('该战舰已超出当前招募等级，请重新刷新。')
        if hiring:
            if len(officers)+1>=port_clan.capacity(state):
                raise ValueError('成员已满，请升级军团总部或管理预备队。')
            # The ticket selects a server-side candidate. Never accept a client-supplied hull.
            candidates.remove(entry)
            entry.update(battles=0,wins=0,kills=0,damage=0,slot=0)
            if deploy:
                reorder(active(clan)+[entry])
            clan.setdefault('officers',[]).append(entry)
        elif replacement:
            candidates.remove(ticket)
            entry['sid']=ticket['sid']
        entry.update(name=name,role=role)
        if deploy:
            return '已招募 %s，编入第 %d 顺位。'%(name,entry['slot'])
        return '已招募 %s，已加入预备队。'%name if hiring else '配置已保存，下次出战生效。'
    queue=active(clan)
    if action=='deploy':
        if entry['slot'] or len(queue)>=LIMIT:
            raise ValueError('已在队中或编队已满，请先将成员调回预备队。')
        reorder(queue+[entry])
        return '已编入分舰队，下次出战生效。'
    if action=='reserve' and entry['slot']:
        entry['slot']=0
        reorder(active(clan))
        return '已调回预备队。'
    if action=='move' and entry in queue:
        pos=int(value('position'))
        if not 1<=pos<=len(queue):
            raise ValueError('请选择当前编队内的顺位。')
        queue.remove(entry)
        queue.insert(pos-1,entry)
        reorder(queue)
        return '出战顺位已更新。'
    if action=='swap' and not entry['slot']:
        target=next((o for o in queue if o['uid']==value('other')),None)
        if not target:
            raise ValueError('原成员已不在出战编队，请重新选择。')
        entry['slot'],target['slot']=target['slot'],0
        return '已完成轮换，双方战绩保留。'
    if action=='release':
        if entry['slot'] or value('confirm','')!='yes':
            raise ValueError('请先调回预备队，勾选确认后再解聘。')
        officers.remove(entry)
        return '已解聘该成员。'
    raise ValueError('未知的成员操作或当前编队已变更。')


def lineup(state):
    clan=state.get('localClan',{})
    return [] if clan.get('standby') else active(clan)


def muster(state, extras, draw=None):
    """Keep native identities, positions and the level distribution of normal queues."""
    import port_arena,port_ships
    from operation_scenarios import fitted_ship
    selected=lineup(state)
    if not selected:
        return {}
    roster={e['id']:e for e in extras if not e['team']}
    seats=[]
    for key in SLOTS:
        e=roster.get(key)
        if not e:
            continue
        ship=e['ship']
        if draw and (key==1008 or key==1009 and e['name']!=':Vanguard:' or
                     e['name']==':Flagship:' or any(ship.get(k) for k in ('transport','escort_only','anchored'))):
            continue
        if ship['species'] in ROLES or ship['species']=='AirCarrier':
            seats.append(key)
    levels={key:port_ships.SHIPS[roster[key]['ship']['sid']]['level'] for key in seats}
    pools=port_arena.battle_pools(set(levels.values()))
    crew={}
    # Choose by deployment order first. In III rooms a battleship cannot
    # substitute at II, so fit constrained members before flexible cruisers.
    pending=[]
    for officer in selected:
        if len(pending)==len(seats):
            break
        kind=officer['kind']
        sid=officer['sid']
        if sid not in port_ships.SHIPS or officer['role'] not in ROLES.get(kind,()):
            continue
        original=port_ships.SHIPS[sid]['level']
        usable=[k for k in seats if pools.get(levels[k],{}).get(kind)]
        if not usable or sum(o['kind']==kind for _,o in pending)>=len(usable):
            continue
        rank=(len(usable),original not in levels.values()) if not draw else (0,False)
        pending.append((rank,officer))
    for _,officer in sorted(pending,key=lambda row:row[0]):
        kind,sid=officer['kind'],officer['sid']
        original=port_ships.SHIPS[sid]['level']
        usable=[k for k in seats if pools.get(levels[k],{}).get(kind)]
        if not usable:
            continue
        if draw:
            key=min(usable,key=lambda k:(original==11)!=(levels[k]==11))
            # Keep the operation's quota of XI flagships and scripted vessels.
            if original in draw.band.levels and original<11 and levels[key]<11:
                level=original
                candidates=draw.pools[kind,level]
            else:
                level=levels[key]
                candidates=pools[level][kind]
        else:
            def priority(k):
                assigned=roster[k]['ship']['species']
                return (assigned=='AirCarrier',levels[k]!=original,assigned!=kind,abs(levels[k]-original))
            key=min(usable,key=priority)
            level=levels[key]
            candidates=pools[level][kind]
        if not candidates:
            continue
        if sid not in candidates:
            sid=random.choice(candidates)
        seats.remove(key)
        roster[key].update(ship=fitted_ship(sid),name=(':AI_'+officer['name']+':').encode('ascii'))
        crew[key]=dict(uid=officer['uid'],role=officer['role'],sid=sid)
    return crew


def assign_orders(division, fleet):
    from ocean_tactics import Pilot
    for key,member in division.items():
        ship=fleet.ships[key]
        if ship.ocean is None:
            ship.ocean=Pilot(member['role'],ship,True)


def contributions(state,division,fleet):
    """Use the identities at queue time even if a slot has since been reassigned."""
    members={o['uid']:o for o in state.get('localClan',{}).get('officers',[])}
    for key,member in division.items():
        o=members.get(member['uid'])
        if o and key in fleet.ships:
            damage=int(sum(sum(hits.values()) for (owner,_),hits in fleet.damage.items() if owner==key))
            yield o,damage,fleet.kills.get(key,0)


def record(state,division,fleet,outcome):
    deployed={member['uid']:member['sid'] for member in division.values()}
    for o,damage,kills in contributions(state,division,fleet):
        o['battles']+=1
        o['wins']+=int(outcome=='win')
        o['kills']+=kills
        o['damage']+=damage
        o['lastSortie']=dict(sid=deployed[o['uid']],damage=damage,kills=kills)
