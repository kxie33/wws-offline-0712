# coding: utf-8
"""F8 operation brackets and battle-local draws. Never use a saved player ship as a bot."""
import random
from collections import namedtuple, defaultdict
from scenario_catalog import SCENARIOS

Bracket=namedtuple('Bracket','key label levels speed title summary image')
BRACKETS=(
    Bracket('coast',u'III–VI',(3,4,5,6),25,u'近岸行动',u'航线较短，每批至多三舰，适合低速舰船。','trial'),
    Bracket('line',u'VI–VII',(6,7),15,u'舰队行动',u'标准航线，适合练习护航、拦截和据点防御。','swarm'),
    Bracket('veteran',u'VIII–IX',(8,9),10,u'主力行动',u'完整行动目录，包含夜袭、营救和远海歼灭。','tokyo'),
    Bracket('summit',u'IX–XI',(9,10,11),10,u'巅峰行动',u'高阶混编，双方都有机会遇到超级战舰。','pacific'),
)
BY_KEY={b.key:b for b in BRACKETS}
DEFAULT=BY_KEY['veteran']
COASTAL=('trial','swarm','hive','tokyo','aegis','narai','hermes','arctic','pacific')
FULL=('newport','whale','raptor','annihilation','frontier')+tuple(op.mode for op in SCENARIOS)


def available(band):
    return COASTAL if band.key=='coast' else FULL


def choice(band,mode):
    # Preserve old F8 selections and recorded battle identifiers.
    return mode if band==DEFAULT else band.key+'_'+mode


def split(value):
    prefix,sep,mode=value.partition('_')
    if sep and prefix in BY_KEY and mode in available(BY_KEY[prefix]):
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
            if (sid in p.ARP_CREWS or level not in band.levels or str(sid) not in a.CATALOG['health']
                    or (row['group'] not in p.TREE_GROUPS and sid not in p.SUPERSHIPS)):
                continue
            self.pools[kind,level].append(sid)

    def pick(self,kind,side,require_smoke=False):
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
        bag=self.bags[key]
        if require_smoke:
            # Pick the harbor screen from the same shuffled tier. Leave
            # smoke-less destroyers in the bag for later reinforcements.
            from arena_consumables import SMOKE,fitted
            from port_ships import _unfitted
            for i in reversed(xrange(len(bag))):
                if SMOKE in fitted(bag[i],_unfitted(True)):
                    return bag.pop(i)
        return bag.pop()

    def replacement(self,code,side,ident):
        # The repair tender is an auxiliary, not a regular fighting ship.
        if code=='XX815':
            return None
        kind=code if len(code)==1 else code[1]
        if ident==1009:
            kind={'raptor':'A','hive':'A','hermes':'B'}.get(self.mode,kind)
        screen=self.mode=='whale' and side==1 and ident==2001 and kind=='D'
        return self.pick(dict(B='Battleship',C='Cruiser',D='Destroyer',A='AirCarrier')[kind],side,screen)
