# coding: utf-8
"""F8 operation brackets and battle-local draws. Never use a saved player ship as a bot."""
import random
from collections import namedtuple, defaultdict

Bracket=namedtuple('Bracket','key label levels speed title summary image')
BRACKETS=(
    Bracket('coast',u'III–V',(3,4,5),25,u'近岸行动',u'短航程，小编队接战。适合初期舰船。','trial'),
    Bracket('line',u'VI–VII',(6,7),15,u'舰队行动',u'标准航线，适合练习护航、拦截和据点防御。','swarm'),
    Bracket('veteran',u'VIII–IX',(8,9),10,u'主力行动',u'完整行动目录，包含夜袭、营救和远海歼灭。','tokyo'),
    Bracket('summit',u'IX–XI',(9,10,11),10,u'巅峰行动',u'高阶混编，双方都有机会遇到超级战舰。','pacific'),
)
BY_KEY={b.key:b for b in BRACKETS}
DEFAULT=BY_KEY['veteran']
SHARED=('trial','swarm','hive','tokyo','aegis','narai')


def choice(band,mode):
    # Preserve old F8 selections and recorded battle identifiers.
    return mode if band==DEFAULT else band.key+'_'+mode


def split(value):
    prefix,sep,mode=value.partition('_')
    if sep and prefix in BY_KEY and mode in SHARED:
        return BY_KEY[prefix],mode
    return DEFAULT,value


class FleetDraw(object):
    """Shuffle within each class and tier, keeping scripted roles and wave sizes."""
    def __init__(self,band,mode):
        import port_ships as p,port_arena as a
        self.band,self.mode=band,mode
        self.pools=defaultdict(list)
        self.bags={}
        self.counts=[0,0]
        self.super_count=[0,0]
        for sid,row in sorted(p.SHIPS.items()):
            level,kind=row['level'],row['species']
            if (level not in band.levels or str(sid) not in a.CATALOG['health']
                    or (row['group'] not in p.TREE_GROUPS and sid not in p.SUPERSHIPS)):
                continue
            self.pools[kind,level].append(sid)

    def pick(self,kind,side):
        tiers=[t for t in self.band.levels if self.pools[kind,t]]
        # XI hulls are rare flagships, not a whole wave. At most one per
        # seven friendly hulls / two per fourteen attackers.
        limit=1 if not side else 2
        if 11 in tiers and len(tiers)>1:
            if (self.super_count[side]>=limit or
                    self.counts[side]<2+7*self.super_count[side] or random.random()<.55):
                tiers.remove(11)
        # Weaker escorts help a small low-tier team survive the first contacts.
        if self.band.key=='coast':
            tiers+=tiers[:1] if side else tiers[-1:]
        level=random.choice(tiers)
        self.counts[side]+=1
        self.super_count[side]+=int(level==11)
        key=side,kind,level
        if not self.bags.get(key):
            self.bags[key]=list(self.pools[kind,level])
            random.shuffle(self.bags[key])
        return self.bags[key].pop()

    def replacement(self,code,side,ident):
        # The tender, Romeo and the two named carrier objectives use their
        # original support or flight-deck configurations.
        if code=='XX815' or (self.mode=='newport' and ident==1009):
            return None
        kind=code if len(code)==1 else code[1]
        if kind=='A' and self.mode=='cherry':
            return None
        return self.pick(dict(B='Battleship',C='Cruiser',D='Destroyer',A='AirCarrier')[kind],side)
