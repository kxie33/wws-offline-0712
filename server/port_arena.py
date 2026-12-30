# coding: utf-8
"""Local 1219756 dock, matchmaking, arena and return to port."""
from __future__ import print_function
import copy,json,math,os,pickle,random,struct,time,traceback,zlib
from arena_codec import ArenaCodec,message,select
from arena_fitting import apply_fitting, compact, concealment, sensor_consumables
from native_bootstrap import DEFAULT_PLAYER_NAME,ROOT,account_calls,account_stats,player_name_bytes,stream
from port_changes import call,blob
import port_ships,port_store,port_items,port_changes,port_campaigns,arena_results,port_modifiers
import port_tasks
from arena_air import AirWing, CATALOG as AIR_DECKS
from arena_armor import HullArmor
from arena_duel import Duel
from arena_effects import loadout,spawn_positions,spawn_yaws,fleet_spawn_positions,armor_belt_fixture,distance
import arena_weather
import arena_balance
import arena_skills
from arena_consumables import fitted
from arena_effects import CATALOG as BATTLE_CATALOG
import import_stats
import refit_yard
from BattleDefinitions import (choose_map, dock_map_keys, map_catalog, OCEAN_MAP, queue_setting, queue_mode,
    native_battle_type, practice_mode, room_display_mode, TEAM_SIZES, RANDOM_QUEUE, COOP_QUEUE)
from ship_extensions import air_target_count, extend, fit_batteries

with open(os.path.join(ROOT,'data','arena.json'),'rb') as f:CATALOG=json.load(f)
extend(CATALOG, 'arena')
IMPORTED_STATS = import_stats.load(BATTLE_CATALOG, port_ships.SHIPS, port_ships.ARP_CREWS)
import sekiryu
sekiryu.register(CATALOG.values())
from copy import deepcopy
for _table in CATALOG.values():
    if isinstance(_table, dict) and '3762206512' in _table:
        _table['3247355696'] = deepcopy(_table['3762206512'])
    if isinstance(_table, dict) and '4276041424' in _table:
        _table['3559864016'] = deepcopy(_table['4276041424'])
        _table['3560912592'] = deepcopy(_table['4276041424'])
refit_yard.prepare(CATALOG, IMPORTED_STATS)
PLAYER_FIELDS=('accountDBID avatarId clanColor clanID clanTag crewParams dogTag fragsCount id '
 'invitationsEnabled isAbuser isAlive isBot isClientLoaded isConnected isHidden isLeaver isPreBattleOwner '
 'killedBuildingsCount maxHealth name preBattleIdOnStart preBattleSign prebattleId rankInfoDump realm '
 'shipComponents shipId shipParamsId skinId teamId ttkStatus').split()
PLAYER_ID, PLAYER_FRAGS, PLAYER_ALIVE, PLAYER_MAX_HP = [
    PLAYER_FIELDS.index(field) for field in ('id','fragsCount','isAlive','maxHealth')]
POS=(-30.,0.,212.)
SELF=1001
ENEMY=2001
OPPOSITE=(-30.,0.,-15.)
LOGIC=500
DURATION=1200
COUNTDOWN_SECONDS=10
# 1219756 Avatar.send_CommonCMD includes the channel and two optional
# context fields. QuickCommandsController resolves the sender through
# getPlayerIdByAvatarId, despite the field being named PLAYER_ID.
LOCAL_AVATAR_ID=2
BIND_TO_VEHICLE=149
QUICK_COMMAND=159
CHAT_MESSAGE=162
RADIO_FIELDS=struct.Struct('<BBIQ')
RESULTS_DELAY_SECONDS=8
RETURN_DELAY_SECONDS=6
ACCOUNT_LOAD_TIMEOUT=2
# A cold HDD may still be reading the first map at the old 45s cutoff.
# This guard never starts play without the client's ready notification.
SLOW_LOAD_SECONDS=45
SCENE_LOAD_TIMEOUT=180
LOAD_CANCEL_GRACE=15.
LOAD_STAGES=('avatar','world','boarding')
LOAD_TIMEOUT_STAGES={'avatar':u'创建战斗','boarding':u'等待战场就绪'}
LOAD_FAILURE_STAGES=dict(LOAD_TIMEOUT_STAGES,world=u'加载场景')
LOAD_TIMEOUT_TEXT=u'战斗加载超时（%s），已返回港口。本局未结算，请重新排队。'
LOAD_FAILURE_TEXT=u'战斗加载中断（%s），已返回港口。本局未结算，请重新排队。'
RESULTS_AFTER_DOCK=.25
BATTLE_STARTED,BATTLE_COUNTDOWN,BATTLE_WAITING=0,1,2
# The 1219756 transport sends one position per ship per 7 Hz clock tick.
# Some installed refresh-rate patches raise SIMULATION_HZ to 63 on import.
# More than three samples per tick just builds a queue of obsolete positions.
MAX_SIMULATION_HZ=3*7
SIMULATION_HZ=MAX_SIMULATION_HZ
RANDOM_TEAM_SIZE=TEAM_SIZES[RANDOM_QUEUE]
COOP_TEAM_SIZE=TEAM_SIZES[COOP_QUEUE]
RANDOM_QUEUE_SECONDS=12
QUEUE_UPDATE_SECONDS=1
QUEUE_SHIP_TYPES=('AirCarrier','Battleship','Cruiser','Destroyer','Submarine')
# One roll for the entire match. Keep the guest out of the shared pool:
# a pool entry could also spawn on the player's side.
AUTHOR_BOT_NAME = u':蟑螂锅锅:'.encode('utf-8')
AUTHOR_CHANCE_PERCENT = 70
BOT_NAMES = (
    'Alder', 'Albatross', 'Bergen', 'Blackthorn', 'Bluefin', 'Breakwater', 'Cairn', 'Caldera',
    'Crosswind', 'Driftwood', 'Firecrest', 'Foxglove', 'Gannet', 'Glasswing', 'Hawthorn', 'Heron',
    'Ironbark', 'Juniper', 'Kestrel', 'Kingfisher', 'Lantern', 'Larkspur', 'Mariner', 'Mistral',
    'Narwhal', 'Northstar', 'Osprey', 'Peregrine', 'Plover', 'Raven', 'Redoubt', 'Riptide',
    'Sable', 'Sandpiper', 'Sequoia', 'Silverleaf', 'Skylark', 'Snowcap', 'Tern', 'Thistle',
    'Trident', 'Valiant', 'Weymouth', 'Whimbrel', 'Whitecap', 'Wildcat', 'Willow', 'Zephyr',
)
# The 1219756 results screen caches accountDBID -> display name across
# matches. Give each bot a stable account, independent of team and seat.
# Keep the old small IDs for the isolated practice scenarios only.
BOT_ACCOUNTS = {':%s:'%name:-101-i for i,name in enumerate(BOT_NAMES)}
BOT_ACCOUNTS[AUTHOR_BOT_NAME] = -100

def fleet_enabled():
    return practice_mode() and os.environ.get('WWS0712_QA_FLEET')=='1'
def pack(value):return pickle.dumps(value,2)
def create(identity,kind,props):
    return [message(4,'\0',True),message(5,struct.pack('<IH',identity,kind)+'\0'+props),select()]
def native_ship(state,sid):
    row=dict(state['ships']).get(sid)
    if not row or not row[0] or sid in state.get('locked',{}):raise ValueError('No available ship')
    modules=port_ships._installed(port_ships.SHIPS[sid],row[2])
    selected=modules.copy()
    profile=IMPORTED_STATS.get(sid)
    upgrades=port_ships.NATIVE_RESEARCH.get(sid,{}).get('upgrades',{})
    improved=upgrades.get(str(modules['_Hull']))
    control=upgrades.get(str(modules.get('_Suo')))
    artillery=modules.get('_Artillery')
    battery=upgrades.get(str(artillery))
    torpedoes=upgrades.get(str(modules.get('_Torpedoes')))
    if battery:
        modules['_Artillery']=battery['prev']
    if improved:
        # The new hull retains the original mesh, weapon mounts and consumables.
        # compact() independently transmits the actual fitted module to the client.
        modules['_Hull']=improved['prev']
    hull=str(modules['_Hull'])
    hp=CATALOG['health'][str(sid)][hull]
    motion=CATALOG['motion'][str(sid)][hull]
    crew=next((r for r in state['crews'][1] if state['crews'][2][0].get(r[0])==sid),None)
    camo=next((k for k in row[3][1][0] if port_items.ITEMS[k]['kind']!='Flags'),0)
    stats=loadout(sid,modules)
    if battery:
        stats['guns']=dict(stats['guns'],**battery['guns'])
    if stats['guns'] and sid not in port_ships.ARP_CREWS:
        from arena_effects import MAIN_BATTERY
        from main_battery import fit
        stats['guns']=fit(MAIN_BATTERY,stats['guns'],sid,hull,artillery)
    if torpedoes:
        if not stats['tubes']:
            raise ValueError('Missing imported torpedo bank')
        # The new tube bank uses the stock launchers' damage and skill slots.
        modules['_Torpedoes']=torpedoes['prev']
    if improved:
        hp=improved['health']
        motion=[motion[0],motion[1],improved['rudder']]
    if control and stats['guns']:
        stats['guns']=dict(stats['guns'],fireControl={
            str(modules['_Suo']):(control['reach'],control['sigma'])})
    if sid==sekiryu.SHIP:
        hp=arena_balance.sekiryu_hp(hp)
    if sid==port_ships.SIEGFRIED_E:
        hp=42500
        motion=[40.]+list(motion[1:])
        stats['guns']=dict(stats['guns'],delay=15.,distance=20000./30.)
    if sid in (port_ships.ARP_YAMATO,port_ships.MUSASHI):
        from arena_balance import YAMATO_SHELLS, yamato_secondary
        stats['secondaries'] = [yamato_secondary(g,sid==port_ships.MUSASHI) for g in stats['secondaries']]
        stats['aa'] = [dict(z,range=z['range']*1.3,strength=z['strength']*1.4) for z in stats['aa']]
        stats['auras'] = [r*1.3 for r in stats['auras']]
        guns = stats['guns']
        ammo = [[YAMATO_SHELLS[item][0], speed*6 if kind=='AP' else 920., a, b]
                for (item,speed,a,b),kind in zip(guns['ammo'],guns['ammoTypes'])]
        stats['guns'] = dict(guns, ammo=ammo, delay=25., apReloadRatio=28./25.,
            mainSlots=[slot[:3]+[4.]+slot[4:] for slot in guns['mainSlots']],
            apVerticalFactor=.90, ammoSpread={'AP':.10,'HE':.65},
            dispersion=[dict(p,sigma=2.3) for p in guns['dispersion']])
        sections = stats['armor']['sections']
        healed = {k:dict(v,heal=1.) for k,v in sections['parts'].items()}
        hp = arena_balance.YAMATO_HP
        motion = [34.] + list(motion[1:])
        stats['armor'] = dict(stats['armor'],sections=dict(sections,parts=healed),
                              torpedoReduction=.85,fullTorpedoBelt=True)
    if sid == port_ships.HIEI or sid in port_ships.KONGO:
        hp = arena_balance.KONGO_HP
        sections = stats['armor']['sections']
        healed = {k:dict(v,heal=.50 if k=='Cit' else .75) for k,v in sections['parts'].items()}
        stats['armor'] = dict(stats['armor'],torpedoReduction=.45,sections=dict(sections,parts=healed))
        motion = [35.] + list(motion[1:])
        from arena_balance import HIEI_SHELLS, HIEI_AA
        stats['aa'] = [dict(range=r,strength=p,defensive=d) for r,p,d in HIEI_AA]
        stats['auras'] = [r for r,_,_ in HIEI_AA]
        guns = stats['guns']
        guns = dict(guns,mainSlots=[slot[:3]+[4.]+slot[4:] for slot in guns['mainSlots']])
        ammo = [[HIEI_SHELLS[item][0], speed*(6 if kind=='AP' else 1), a, b]
                for (item,speed,a,b),kind in zip(guns['ammo'],guns['ammoTypes'])]
        stats['guns'] = dict(guns, ammo=ammo, delay=15., apReloadRatio=25./15., apVerticalFactor=.90, ammoSpread={'AP':.1575,'HE':.70}, dispersion=[dict(p,sigma=2.1) for p in guns['dispersion']])
        stats['secondaries'] = [dict(g, distance=g['distance']*1.75, delay=g['delay']*.6)
                                for g in stats['secondaries']]
    from arena_balance import ARP_CRUISERS, MAYA, cruiser_stats
    if sid in ARP_CRUISERS:
        hp = arena_balance.CRUISER_HP
        motion = cruiser_stats(sid,stats,motion)
        stats['armor'] = dict(stats['armor'],torpedoReduction=.6)
    if sid in port_ships.MYOKO:
        from arena_balance import myoko_stats
        hp = arena_balance.MYOKO_HP
        motion = myoko_stats(stats,motion,sid)
    hp,motion=import_stats.fit(profile,selected,stats,hp,motion)
    motion=apply_fitting(stats,modules,row,motion)
    if sid in (port_ships.ARP_YAMATO,port_ships.MUSASHI):
        for gun in stats['secondaries']:
            gun['radiusFactor'] *= .2 if gun['ammo'][0][0] in (3339698896,3331310288) else .4
    if sid in (port_ships.HIEI,MAYA) or sid in port_ships.KONGO:
        for gun in stats['secondaries']:
            gun['radiusFactor'] *= .5
    crew_modifiers=arena_skills.compact_crew(sid,crew)
    skills=arena_skills.resolve(crew_modifiers)
    stats['visibility'],_=concealment(sid,row,stats['visibility'],profile=crew_modifiers,skills=skills)
    if sid in port_ships.MYOKO or sid==arena_balance.TAKAO:
        stats['visibility']['gunBloomSeconds']=8. if sid==arena_balance.TAKAO else 12.
    abilities=import_stats.abilities(profile,fitted(sid,row,modules))
    ship=dict(sid=sid,hp=hp,crew=crew[1] if crew else 0,crewModifiers=crew_modifiers,
                cd=compact(sid,row),camo=camo,motion=motion,species=port_ships.SHIPS[sid]['species'],
                consumables=sensor_consumables(row,abilities),**stats)
    tier = port_ships.SHIPS[sid]['level']
    if ship['guns']:
        ship['guns'] = dict(ship['guns'],shipTier=tier)
    ship['secondaries'] = [dict(g,shipTier=tier) for g in ship['secondaries']]
    return fit_batteries(arena_skills.configure(ship,modules,skills))

def opponent(sid):
    if armor_belt_fixture():
        return native_ship(dict(ships=[(sid,port_ships._unfitted(True))],crews=(0,[],({},))),sid)
    level=port_ships.SHIPS[sid]['level']
    choices=sorted((s==sid,model['index'],s) for s,model in port_ships.SHIPS.items()
         if model['level']==level and model['species']=='Cruiser' and model['group'] in port_ships.TREE_GROUPS)
    if not choices and level==11:
        choices=sorted((False,model['index'],s) for s,model in port_ships.SHIPS.items()
             if model['level']==10 and model['species']=='Cruiser' and model['group'] in port_ships.TREE_GROUPS)
    other=choices[0][2]
    return native_ship(dict(ships=[(other,port_ships._unfitted(True))],crews=(0,[],({},))),other)

def fleet_extras(sid,bot,wide=False):
    level=port_ships.SHIPS[sid]['level']
    choices=sorted((model['index'],key) for key,model in port_ships.SHIPS.items()
                   if model['level']==level and model['species']=='Battleship' and model['group'] in port_ships.TREE_GROUPS)
    other=choices[0][1] if choices else bot['sid']
    heavy=native_ship(dict(ships=[(other,port_ships._unfitted(True))],crews=(0,[],({},))),other)
    ally,enemy=fleet_spawn_positions()[2:] if wide else ((110.,0.,212.),(130.,0.,-65.))
    names = random.sample(BOT_NAMES,2)
    return [dict(id=1002,avatar=4,account=-3,name=':%s:'%names[0],team=0,ship=bot,position=ally,yaw=math.pi),
            dict(id=2002,avatar=5,account=-4,name=':%s:'%names[1],team=1,ship=heavy,position=enemy,yaw=0.)]


def assign_author(bot,extras,rng=random):
    """Give an existing enemy the guest name without changing either team's ships."""
    if rng.randrange(100)>=AUTHOR_CHANCE_PERCENT:
        return
    # The lead enemy is a separate ship record. The other names belong
    # to roster entries, never to the shared (sometimes mirrored) loadout.
    enemies=[(bot,bot['hp'])]
    enemies.extend((row,row['ship']['hp']) for row in extras if row['team']==1)
    # Prefer the sturdier of two random ships. Equal HP keeps the first draw.
    seat,_=max(rng.sample(enemies,2),key=lambda entry:entry[1])
    seat['name']=AUTHOR_BOT_NAME


ASYMMETRIC = {'asymmetric1':(9,2),'asymmetric2':(12,3)}


def asymmetric_fleet(sid,mode):
    "Keep the native roster IDs but draw the two sides independently."
    tier=port_ships.SHIPS[sid]['level']
    enemies,gap=ASYMMETRIC[mode]
    if not gap<tier<=11:
        raise ValueError('Invalid tier for '+mode)
    spawns=((0.,0.,420.),(0.,0.,-420.))
    names=iter(random.sample(BOT_NAMES,5+enemies))
    extras=[]
    player_kind=port_ships.SHIPS[sid]['species']
    for team,level in enumerate((tier,tier-gap)):
        pools={}
        for key,spec in port_ships.SHIPS.iteritems():
            kind=spec['species']
            if (key in port_ships.ARP_CREWS or spec['level']!=level or spec['group'] not in port_ships.TREE_GROUPS or
                    str(key) not in CATALOG['health'] or kind not in ('Cruiser','Battleship','Destroyer','AirCarrier')):
                continue
            if kind=='AirCarrier' and str(key) not in AIR_DECKS:
                continue
            pools.setdefault(kind,[]).append(key)
        for pool in pools.itervalues():
            random.shuffle(pool)
            if sid in pool:
                pool.remove(sid)
                pool.append(sid)
        order=['Cruiser','Destroyer','Battleship','Cruiser','Battleship','Destroyer',
               'Cruiser','Battleship','Cruiser','Destroyer','Battleship','Cruiser']
        if team:
            order=order[:enemies]
        else:
            order=order[:6]
            order.remove(player_kind if player_kind in order else 'Cruiser')
        if 'AirCarrier' in pools and (team or player_kind!='AirCarrier'):
            order[-1]='AirCarrier'
        counts={}
        for slot,kind in enumerate(order,0 if team else 1):
            if kind not in pools:
                kind='Cruiser'
            index=counts.get(kind,0)
            key=pools[kind][index%len(pools[kind])]
            counts[kind]=index+1
            ship=native_ship(dict(ships=[(key,port_ships._unfitted(True))],crews=(0,[],({},))),key)
            name=':%s:'%next(names)
            if not slot:
                bot=dict(ship,name=name)
                continue
            extras.append(dict(id=(ENEMY if team else SELF)+slot,avatar=4+len(extras),
                               name=name,team=team,ship=ship,position=spawns[team],
                               yaw=0. if team else math.pi))
    assign_author(bot,extras)
    for entry in [bot]+extras:
        entry['account']=BOT_ACCOUNTS[entry['name']]
    return bot,extras,spawns


def battle_pools(levels):
    pools = {}
    for key,item in port_ships.SHIPS.iteritems():
        kind = item['species']
        if (key not in port_ships.ARP_CREWS and item['level'] in levels and item['group'] in port_ships.TREE_GROUPS
                and str(key) in CATALOG['health'] and kind in ('Battleship','Cruiser','Destroyer','AirCarrier')
                and (kind!='AirCarrier' or str(key) in AIR_DECKS)):
            pools.setdefault(item['level'],{}).setdefault(kind,[]).append(key)
    return pools


def challenge_fleet():
    pools = battle_pools((8,9,10))
    carriers = random.randint(0,2)
    kinds = ['AirCarrier']*carriers + ['Destroyer']*random.randint(0,4)
    kinds += [random.choice(('Battleship','Cruiser')) for _ in xrange(20-len(kinds))]
    random.shuffle(kinds)
    allies = [random.choice(pools[10].keys()) for _ in xrange(3)]
    names = iter(random.sample(BOT_NAMES,23))
    extras = []
    spawns = ((0.,0.,420.),(0.,0.,-420.))
    for team,order in enumerate((allies,kinds)):
        for slot,kind in enumerate(order,0 if team else 1):
            level = random.choice([t for t in pools if kind in pools[t]]) if team else 10
            key = random.choice(pools[level][kind])
            ship = native_ship(dict(ships=[(key,port_ships._unfitted(True))],crews=(0,[],({},))),key)
            name = ':%s:'%next(names)
            if slot==0:
                bot = dict(ship,name=name)
            else:
                extras.append(dict(id=(ENEMY if team else SELF)+slot,avatar=4+len(extras),
                                   name=name,team=team,ship=ship,position=spawns[team],
                                   yaw=0. if team else math.pi))
    assign_author(bot,extras)
    for entry in [bot]+extras:
        entry['account'] = BOT_ACCOUNTS[entry['name']]
    return bot,extras,spawns


def random_room(tier):
    # Protect starter ships even when the account is already fully leveled.
    if tier in (1,2):
        return (tier,)
    if 3 <= tier <= 5:
        return (tier-1, tier, tier+1)
    # Lower bound of a three-tier room. Preserve the relative odds at the edges.
    floors = [low for low in (tier-2,tier-1,tier-1,tier) if 1<=low<=9]
    low = random.choice(floors)
    return (low,low+1,low+2)


def random_fleet(sid,team_size=RANDOM_TEAM_SIZE,cooperative=False,surface_only=False):
    """One local player, with both sides filled from fitted technology-tree ships."""
    if team_size not in (RANDOM_TEAM_SIZE,COOP_TEAM_SIZE):
        raise ValueError('Unsupported local team size')
    selected = port_ships.SHIPS[sid]
    tier = selected['level']
    species = selected['species']
    # Use the same public pool for the player's tier, fallback and adjacent tiers.
    pools=battle_pools((10,11) if cooperative and tier==11 else (tier,))
    def surface(level):
        return sorted((port_ships.SHIPS[key]['index'],key,kind)
                      for kind,ids in pools.get(level,{}).items() if kind!='AirCarrier' for key in ids)
    carriers=sorted(pools.get(tier,{}).get('AirCarrier',()),key=lambda key:port_ships.SHIPS[key]['index'])
    candidates=surface(tier)
    if cooperative and tier==11 and len(candidates)<team_size:
        candidates.extend(surface(10))
    if not candidates:
        raise ValueError('No regular surface ships for this battle tier')
    by_type = dict((name,[key for _,key,kind in candidates if kind==name])
                   for name in ('Cruiser','Battleship','Destroyer'))
    # A player carrier already fills the team's one flight deck. Lower
    # tiers without a compatible air group keep the surface lineup.
    if carriers:
        random.shuffle(carriers)
        by_type['AirCarrier'] = carriers
    ids = [key for _,key,_ in candidates]
    opposing = by_type.get(species) or by_type['Cruiser'] or ids
    mirror = sid if cooperative and species in by_type and (species!='AirCarrier' or str(sid) in AIR_DECKS) else next((key for key in opposing if key!=sid),opposing[0])
    fitted_ships = {}
    def stock(key):
        if key not in fitted_ships:
            fitted_ships[key] = native_ship(dict(ships=[(key,port_ships._unfitted(True))],crews=(0,[],({},))),key)
        return fitted_ships[key]
    spawns = ((0.,0.,420.),(0.,0.,-420.))
    extras = []
    templates = ('Destroyer','Battleship','Cruiser','Battleship','Destroyer','Cruiser',
                 'Battleship','Cruiser','Destroyer','Battleship','Cruiser')
    if cooperative:
        for pool in list(by_type.values())+[ids]:
            random.shuffle(pool)
            if sid in pool:
                pool.remove(sid)
                pool.append(sid)
    # Draw once per opposing pair. The player and carrier seats stay at
    # the chosen tier, including at the edges of the technology tree.
    adjacent = {} if cooperative else battle_pools([t for t in random_room(tier) if t!=tier])
    shifts = [level for level in adjacent for _ in xrange(3)]
    shifts += [tier]*(team_size-2-len(shifts))
    random.shuffle(shifts)
    counts = {}
    for slot,kind in enumerate(templates[:team_size-1],1):
        if slot==team_size-1 and carriers and species!='AirCarrier' and not surface_only:
            kind = 'AirCarrier'
        choices = by_type[kind] or ids
        if not cooperative and slot<=len(shifts) and shifts[slot-1]!=tier:
            pool = adjacent[shifts[slot-1]]
            choices = pool.get(kind) or pool.get('Cruiser') or pool['Battleship']
            choices = random.sample(choices,len(choices))
        group = kind if by_type[kind] else 'any'
        index = counts.get(group,0)
        counts[group] = index+1
        x = (1 if slot%2 else -1)*((slot+1)//2)*82.
        for team,first in enumerate((SELF,ENEMY)):
            seq = len(extras)
            ship = stock(choices[(index+(0 if cooperative else team))%len(choices)])
            extras.append(dict(id=first+slot,avatar=4+seq,
                               team=team,ship=ship,position=(x,0.,spawns[team][2]),
                               yaw=math.pi if team==0 else 0.))
    names = random.sample(BOT_NAMES,1+len(extras))
    for extra,name in zip(extras,names[1:]):
        extra['name'] = ':%s:' % name
    bot=dict(stock(mirror),name=':%s:'%names[0])
    assign_author(bot,extras)
    for entry in [bot]+extras:
        entry['account']=BOT_ACCOUNTS[entry['name']]
    return bot,extras,spawns


def place_fleet(spec,terrain,tier,ship,bot,extras):
    """Allocate original Random spawn objects to the local paired roster."""
    west,south,east,north=spec['playBounds']
    starters=[]
    for team,first in enumerate((ship,bot)):
        pool=[row for row in spec['spawns'] if row['team']==team and row['tag'].lower() in ('','random','battle_random')
              and min(tier,10) in row['shipLevels'] and west<row['position'][0]<east and south<row['position'][2]<north
              and (terrain is None or terrain.water(row['position'],10.))]
        entries=[None]+[row for row in extras if row['team']==team]
        # Reserve the scarce native carrier start before filling surface slots.
        entries.sort(key=lambda row:(first if row is None else row['ship'])['species']!='AirCarrier')
        used=[]
        for entry in entries:
            species=(first if entry is None else entry['ship'])['species']
            available=[row for row in pool if all(distance(row['position'],pos)>18. for pos in used)]
            if not available:
                raise ValueError('Insufficient original water spawns for '+spec['resource'])
            chosen=max(available,key=lambda row:(row['priorities'].get(species,0),row['guid']))
            position,yaw=tuple(chosen['position']),chosen['yaw']
            used.append(position)
            if entry is None:
                starters.append((position,yaw))
            else:
                entry.update(position=position,yaw=yaw)
    return tuple(row[0] for row in starters),tuple(row[1] for row in starters)


def arms_race_pickups(layout,terrain):
    """Pair the original pickups across the two starting sides."""
    sides=[{},{}]
    for row in layout:
        x,_,z=row['position']
        if abs(z)>=40. and terrain.water(row['position'],10.):
            sides[int(z<0.)][x,abs(z)]=(x,z,row['radius'])
    pairs=[]
    for key in sorted(set(sides[0]).intersection(sides[1])):
        ax,az,radius=sides[0][key]
        bx,bz,_=sides[1][key]
        pairs.append(((ax,az),(bx,bz),radius))
    return pairs


def arms_race_center(spec):
    row=spec['armsRaceCenter']
    x,_,z=row['position']
    return (x,z),row['radius']


def arms_race_water_pairs(spec,terrain,spawns,extras):
    """Lay out matched water pickups when the client has no usable PowerUP objects."""
    bounds=spec['playBounds']
    teams=[[spawns[team]]+[row['position'] for row in extras if row['team']==team] for team in (0,1)]
    centroids=[tuple(sum(point[axis] for point in fleet)/len(fleet) for axis in (0,2)) for fleet in teams]
    a,b=centroids
    length=math.hypot(a[0]-b[0],a[1]-b[1])
    fx,fz=(a[0]-b[0])/length,(a[1]-b[1])/length
    cx,cz=(a[0]+b[0])*.5,(a[1]+b[1])*.5
    radius=40.
    # Extend along the front, with a matched offset toward each fleet.
    rows=(.16,.26,.34)
    columns=(0.,-.15,.15,-.30,.30,-.45,.45)
    pairs=[]
    used=[]
    for row in rows:
        for column in columns:
            x,z=cx+column*length*fz,cz-column*length*fx
            starts=((x+row*length*fx,0.,z+row*length*fz),(x-row*length*fx,0.,z-row*length*fz))
            points=[terrain.nearest_water(start,clearance=12.,bounds=bounds,max_distance=72.) for start in starts]
            if any(point is None for point in points):
                continue
            if distance(points[0],points[1])<2.*radius:
                continue
            if any(distance(point,old)<2.*radius for point in points for old in used):
                continue
            if any((point[0]-cx)*fx*(1-2*team)+(point[2]-cz)*fz*(1-2*team)<=0.
                   for team,point in enumerate(points)):
                continue
            pair=tuple((point[0],point[2]) for point in points)
            pairs.append(pair+(radius,))
            used.extend(points)
    return pairs


def roster(ship,bot,extras=None,hide_enemies=False):
    player=dict(id=1,accountDBID=1,avatarId=LOCAL_AVATAR_ID,name=ship.get('playerName',DEFAULT_PLAYER_NAME.encode('ascii')),realm='na',shipId=SELF,
        shipParamsId=ship['sid'],skinId=ship['sid'],shipComponents=None,teamId=0,isAlive=True,
        crewParams=(ship['crew'],[False]*4),isBot=False,isConnected=True,isClientLoaded=True,
        prebattleId=0,preBattleIdOnStart=0,invitationsEnabled=False,isPreBattleOwner=True,
        maxHealth=ship['hp'],clanID=0,clanTag='',clanColor=0,fragsCount=0,isAbuser=False,
        isLeaver=False,isHidden=False,killedBuildingsCount=0,ttkStatus=0)
    enemy=dict(player,id=2,accountDBID=bot.get('account',-2),avatarId=3,name=bot.get('name',':Compass:'),shipId=ENEMY,shipParamsId=bot['sid'],
        skinId=bot['sid'],teamId=1,crewParams=(0,[False]*4),isBot=True,isPreBattleOwner=False,maxHealth=bot['hp'])
    players=[player,enemy]
    for index,extra in enumerate(extras or []):
        spec=extra['ship']
        players.append(dict(enemy,id=index+3,accountDBID=extra['account'],avatarId=extra['avatar'],
                       name=extra['name'],shipId=extra['id'],shipParamsId=spec['sid'],skinId=spec['sid'],
                       teamId=extra['team'],maxHealth=spec['hp']))
    if hide_enemies:
        for item in players:
            item['isHidden']=item['teamId']==1
    return [[(i,item[name]) for i,name in enumerate(PLAYER_FIELDS) if name in item] for item in players]

def hide_enemy_roster(objectives):
    return (getattr(objectives,'hide_enemy_roster',False) and
            os.environ.get('WWS0712_SHOW_OCEAN_ENEMIES')!='1')


def world(w,ship,bot,arena_id,queue=1,extras=None,spawns=None,battle_type=0,objectives=None,
          map_spec=None,spawn_headings=None,forecast=None):
    pos,opposite=(spawns or spawn_positions())[:2]
    own_yaw,enemy_yaw=spawn_headings or spawn_yaws()
    hide_enemies=hide_enemy_roster(objectives)
    participants=extras
    if hasattr(objectives,'prepare_roster'):
        participants=extras+objectives.prepare_roster(bot,extras)
    state=dict(arenaUniqueId=arena_id,teamBuildTypeId=2 if queue==2 else 0,playersStates=pack(roster(ship,bot,participants,hide_enemies)),buildingsInfo=pack([]))
    weather=arena_weather.params(w)
    avatar=dict(ownShipId=SELF,teamId=0,vehiclePosition=pos,isBattleStopped=0,
       weatherParams=weather,visibilityDistances=dict(byShip=2000.,byPlane=2000.,bySmoke=2000.))
    public=w.default(dict(kind='BATTLE_LOGIC_STATE'))
    public['weather']['globalWeather']['param']=(forecast.initial if forecast else
                                                  map_spec['defaultWeatherId'] if map_spec else CATALOG['weather'])
    if objectives:
        public.update(objectives.native_state())
    logic=dict(battleType=battle_type,duration=int(getattr(objectives,'duration',DURATION)),timeLeft=COUNTDOWN_SECONDS,battleStage=BATTLE_WAITING,state=public,
       prerequisiteShips=[dict(shipParamsId=s['sid'],maxUpgrades=0,camoParamsId=s['camo']) for s in [ship,bot]+[e['ship'] for e in extras or []]],
       # Global weather is set above. Prerequisites require local effects.
       prerequisiteWeathers=[])
    vehicle=dict(owner=2,shipConfig=dict(shipId=ship['sid'],cd=ship['cd']),
       teamId=0,isBot=0,isAlive=1,uiEnabled=1,health=float(ship['hp']),speedSignDir=1,
       airDefenseTargetId=[0]*air_target_count(ship),
       crewModifiersCompactParams=ship['crewModifiers'])
    result=[select(),w.method('Avatar','onArenaStateReceived',[state]),w.cell(1,pos,avatar),
            message(57,struct.pack('<IB',2,0),True),
            w.geometry(1,map_spec['resource']) if map_spec else w.geometry(1)]
    result+=w.entity('BattleLogic',LOGIC,1,(0.,0.,0.),0.,logic)
    result+=w.entity('Vehicle',SELF,2,pos,own_yaw,vehicle)
    enemy=dict(vehicle,owner=3,teamId=1,isBot=1,uiEnabled=0,health=float(bot['hp']),shipConfig=dict(shipId=bot['sid'],cd=bot['cd']),
        airDefenseTargetId=[0]*air_target_count(bot),targetLocalPos=0xffff,
        crewModifiersCompactParams=bot['crewModifiers'])
    result+=w.entity('Vehicle',ENEMY,3,opposite,enemy_yaw,enemy)
    for extra in extras or []:
        if getattr(objectives,'deferred_vehicle',lambda key:False)(extra['id']):
            continue
        spec=extra['ship']
        props=dict(enemy,owner=extra['avatar'],teamId=extra['team'],health=float(spec['hp']),
                   shipConfig=dict(shipId=spec['sid'],cd=spec['cd']),airDefenseTargetId=[0]*air_target_count(spec),
                   crewModifiersCompactParams=spec['crewModifiers'])
        result+=w.entity('Vehicle',extra['id'],extra['avatar'],extra['position'],extra['yaw'],props)
    return result+[select()]


def objective_updates(w, old, new):
    messages = []
    if old['missions']['teamsScore']!=new['missions']['teamsScore']:
        messages.append(w.nested_state('BattleLogic',old,('missions','teamsScore'),
                                       new['missions']['teamsScore']))
    for index,(former,current) in enumerate(zip(old['controlPoints'],new['controlPoints'])):
        for key in ('teamId','progress','invaderTeam','bothInside','hasInvaders','isEnabled','isVisible'):
            if former[key]!=current[key]:
                messages.append(w.nested_state('BattleLogic',old,('controlPoints',index,key),current[key]))
    old_zones,new_zones = old['interactiveZones'],new['interactiveZones']
    if old_zones!=new_zones:
        zones = list(old_zones)
        live = dict(old,interactiveZones=zones)
        new_names = {zone['name'] for zone in new_zones}
        for index in reversed(xrange(len(zones))):
            if zones[index]['name'] not in new_names:
                path = ('interactiveZones',index)
                messages.append(w.nested_state('BattleLogic',live,path,[],slice_end=index+1))
                zones.pop(index)
        for index,current in enumerate(new_zones):
            path = ('interactiveZones',index)
            if index==len(zones) or zones[index]['name']!=current['name']:
                messages.append(w.nested_state('BattleLogic',live,path,[current],slice_end=index))
                zones.insert(index,current)
            else:
                for key in ('radius','team0State','team1State','position'):
                    if zones[index][key]!=current[key]:
                        messages.append(w.nested_state('BattleLogic',live,path+(key,),current[key]))
    return [select(LOGIC)]+messages+[select()] if messages else []

class Arena(object):
    duration=DURATION
    def __init__(self,db,clock=None):
        self.w=ArenaCodec()
        self.db=db
        self.clock=clock or time.time
        self.simulation_hz=min(SIMULATION_HZ,MAX_SIMULATION_HZ)
        self.phase='port'
        self.at=0
        self.results_due=0.
        self.serial=0
        self.ship=None
        self.shell_dispersion={}
        self.extras=[]
        self.preloaded_armor={}
        self.armor_preload=iter(())
        self.spawns=None
        self.session=0
        self.login_maps=None
        # The native Account owns the transaction counter. Login survives a
        # battle, but the replacement Account starts allocating IDs at 1.
        self.account_generation=0
        self.load_timeout_stage=None
        self.load_failure_stage=None
        self.load_cancel_deadline=0.
        self.objectives=None
        self.objective_state=None
        self.public_roster={}
        self.fleet_chat=None
        self.map_key=None
        self.weather=None
        self.last_scenario={}
        self.map_spec,self.terrain,self.spawn_headings=None,None,None
    def enter(self,phase,sequence=None,wire=None,batch_wire=False):
        now=self.clock()
        if self.phase in LOAD_STAGES:
            print('arena loading',self.phase,'seconds',round(now-self.at,2),'next',phase,
                  'map',self.map_key)
        self.at=now
        self.slow_load_logged=False
        self.phase=phase
        print('arena phase',phase)
        response=dict(sequence=sequence or [],wireMessages=wire or [])
        if batch_wire:
            response['batchWire']=True
        return response
    def enqueue(self,raw):
        sid,queue,scenario,side=struct.unpack('<qqii',raw[2:])
        if self.phase!='port':return {}
        if queue not in TEAM_SIZES:return None
        if self.login_maps is not None and self.login_maps!=dock_map_keys():
            print('arena incompatible map lists',sid,'login',len(self.login_maps),'battle',len(dock_map_keys()))
            return dict(sequence=[call('onDequeued','\0'),port_changes.notice(
                u'港口与战斗的地图列表不一致，已取消排队。请退出游戏并重启离线端。')])
        self.objectives=None
        self.objective_state=None
        self.results_due=0.
        try:
            state=port_store.read(self.db)
            self.shell_dispersion=port_modifiers.dispersion_overrides(state)
            self.ship=native_ship(state,sid)
            self.ship['playerName']=player_name_bytes(state)
            tier=port_ships.SHIPS[sid]['level']
            import port_web
            self.battle_mode=port_web.selected_mode() if queue==RANDOM_QUEUE else 'coop'
            import newport, operations
            from operation_tiers import split,FleetDraw
            band,action=split(self.battle_mode)
            mission=operations.select(action,tier,band)
            operation=bool(mission or action=='newport')
            if mission:
                newport=mission
            self.duration=newport.DURATION if operation else DURATION
            challenge=self.battle_mode=='challenge'
            self.asymmetric=self.battle_mode in ASYMMETRIC
            if challenge:
                tier=10  # Use large-map spawn layouts even for a tier I player.
            if self.asymmetric and not ASYMMETRIC[self.battle_mode][1]<tier<=11:
                minimum='III' if self.battle_mode=='asymmetric1' else 'IV'
                return dict(sequence=[call('onDequeued','\0'),port_changes.notice(
                    u'当前不对称作战需 %s–XI 级舰船。请换船或按 F8 更改模式。'%minimum)])
            scenario_key=self.battle_mode if self.asymmetric or challenge or operation else queue
            previous_mode=self.last_scenario.get(scenario_key)
            if operation:
                from BattleDefinitions import RANDOM_MODES
                mode=RANDOM_MODES['Standard']
            elif self.asymmetric or challenge:
                from BattleDefinitions import RANDOM_MODES
                mode=random.choice([RANDOM_MODES[k] for k in ('Standard','Domination')
                                    if RANDOM_MODES[k][0]!=previous_mode])
            else:
                mode=queue_mode(queue,tier,previous_mode)
            self.random_battle=mode[0] if mode else None
            self.battle_type=native_battle_type(mode,queue)
            if self.random_battle:
                from arena_objectives import Objectives
                import port_division
                if self.random_battle=='arms_race' and tier not in (9,10,11):
                    return None
                if operation:
                    draw=FleetDraw(band,action)
                    self.bot,self.extras,self.spawns=newport.roster(band.levels[0],draw=draw)
                    sizes=(getattr(newport,'ALLIES',9),newport.ENEMIES)
                elif challenge:
                    self.bot,self.extras,self.spawns=challenge_fleet()
                    sizes=(4,20)
                elif self.asymmetric:
                    self.bot,self.extras,self.spawns=asymmetric_fleet(sid,self.battle_mode)
                    sizes=(6,ASYMMETRIC[self.battle_mode][0])
                else:
                    # A complete surface division fills the last pair of seats
                    # before drawing an optional AI carrier on either side.
                    full=port_division.surface_only(state,TEAM_SIZES[queue]-1)
                    self.bot,self.extras,self.spawns=random_fleet(sid,TEAM_SIZES[queue],queue==COOP_QUEUE,full)
                    sizes=(TEAM_SIZES[queue],)*2
                division=port_division.muster(state,self.extras,draw if operation else None)
                if any(1+sum(e['team']==side for e in self.extras)!=sizes[side] for side in (0,1)):
                    raise ValueError('Incomplete local battle roster')
            else:
                self.bot=opponent(sid)
                self.extras=fleet_extras(sid,self.bot,wide=True) if fleet_enabled() else []
                self.spawns=fleet_spawn_positions() if self.extras else None
            self.map_key=newport.KEY if operation else choose_map(mode,self.map_key,tier,queue)
            self.map_setting=queue_setting(mode,self.map_key,queue)
            self.map_spec,self.terrain,self.spawn_headings=None,None,None
            if mode:
                self.map_spec=map_catalog()[self.map_key]
            if self.map_key!=OCEAN_MAP:
                from arena_terrain import for_map
                self.terrain=for_map(self.map_spec['resource'])
            if operation:
                self.terrain=newport.terrain()
                lanes=mission if mission else newport.stations()
                self.spawns,self.spawn_headings=newport.deploy(self.map_spec,self.terrain,self.extras,lanes)
            elif self.terrain or (self.map_spec and self.random_battle!='arms_race'):
                self.spawns,self.spawn_headings=place_fleet(self.map_spec,self.terrain,tier,
                                                           self.ship,self.bot,self.extras)
            self.air=AirWing(sid,dict(state['ships'])[sid])
            self.air.ai_aa_multiplier=port_modifiers.ai_aa_multiplier(state)
            if not self.random_battle:
                names = {extra['name'][1:-1] for extra in self.extras}
                self.bot = dict(self.bot,name=':%s:' % random.choice([n for n in BOT_NAMES if n not in names]))
            previous=state.get('arenaHistory',[])
            self.identifier=max(int(time.time()*1000),previous[0]['id']+1 if previous else 1)
            if mode:
                layout=self.map_spec['layouts'].get(self.random_battle)
                pickups,center=None,None
                seed=self.identifier
                if self.terrain and self.random_battle=='arms_race':
                    pickups=arms_race_pickups(layout,self.terrain)
                    if len(pickups)<8:
                        pickups=arms_race_water_pairs(self.map_spec,self.terrain,self.spawns,self.extras)
                    if len(pickups)<8:
                        raise ValueError('Insufficient water pickup pairs for '+self.map_key)
                    center=arms_race_center(self.map_spec)
                    qa_seed=os.environ.get('WWS0712_QA_OBJECTIVE_SEED')
                    if qa_seed and os.environ.get('WWS0712_UI_TEST')=='1':
                        seed=long(qa_seed)
                        print('arena objectives seed',self.map_key,seed)
                self.objectives=(operations.mission_for(mission,draw) if mission else newport.Newport(lanes)) if operation else Objectives(self.random_battle,seed,DURATION,layout,pickups,center,
                                           score_only=queue==RANDOM_QUEUE)
                self.objectives.division=division
                if operation:
                    from operation_support import Support
                    goal=(mission.route[0] if hasattr(mission,'route') else mission.goal if mission
                          else (newport.BASE[0],0.,newport.BASE[1]))
                    self.objectives.supply=Support(band,self.spawns[0],goal,self.terrain,
                                                   self.map_spec['playBounds'])
            self.weather=arena_weather.choose(self.map_spec,tier,self.identifier,self.duration) if mode else None
            self.scene=world(self.w,self.ship,self.bot,self.identifier,queue,self.extras,self.spawns,
                             self.battle_type,self.objectives,self.map_spec,self.spawn_headings,self.weather)
            self.team_build_type=2 if queue==2 else 0
            self.deltas=[]
            self.report=None
            self.result_stream=None
            self.results_prepared=False
            self.load_timeout_stage=None
            self.load_failure_stage=None
            self.queued_after_results=None
            self.campaign_before,self.campaign_after={},{}
        except Exception:
            traceback.print_exc()
            return None
        self.queue=queue
        self.last_scenario[scenario_key]=self.random_battle
        self.queue_duration=RANDOM_QUEUE_SECONDS if self.random_battle else 3
        self.queue_update_at=.5
        self.queue_roster=[self.ship,self.bot]+[entry['ship'] for entry in self.extras]
        print('arena match',self.battle_mode,self.random_battle,self.map_key,
              'tier',tier,'players',len(self.queue_roster),'battleType',self.battle_type,
              'ship',sid,'match',self.identifier)
        self.preloaded_armor={}
        self.armor_preload=iter(zip([SELF,ENEMY]+[entry['id'] for entry in self.extras],self.queue_roster)
                                if self.extras else ())
        params=dict(maxWait=self.queue_duration,onlyFullBattles=bool(self.random_battle),useBots=True,mapId=self.map_setting.mapId,
                    scenario=self.map_setting.scenario,arcSideId=-1)
        return self.enter('queued',[call('onEnqueued',struct.pack('<BI',queue,sid)+blob(pack(params)))])
    def queue_update(self,elapsed):
        if elapsed>=self.queue_duration:
            return self.enter('preparing',[call('onPrepareingForBattle','')])
        if elapsed<self.queue_update_at:
            pending=next(self.armor_preload,None)
            if pending is not None:
                identity,ship=pending
                self.preloaded_armor[identity]=HullArmor(ship['armor'])
            return {}
        self.queue_update_at=elapsed+QUEUE_UPDATE_SECONDS
        # Start with the local player. Add the selected AI roster over the
        # queue interval, leaving time to display the full team before loading.
        fill_time=self.queue_duration-2
        added=int((len(self.queue_roster)-1)*min(1.,max(0.,(elapsed-1.)/max(1.,fill_time-1.))))
        counts=dict.fromkeys(QUEUE_SHIP_TYPES,0)
        for ship in self.queue_roster[:1+added]:
            # The native queue has no auxiliary column. Keep the repair
            # vessel in the world roster and armor preload only.
            if ship['species']=='Auxiliary':
                continue
            counts[ship['species']]+=1
        total=sum(counts.values())
        info=pack((total,total,counts))
        return dict(sequence=[call('onQueueInfoReceived',chr(self.queue)+blob(info))],transient=True)
    def settle_return_to_port(self):
        # Only an explicit Avatar return during play is eligible. Loading,
        # disconnect recovery and normal end-of-battle keep their own paths.
        if self.phase!='running' or self.report is not None or self.objectives is None:
            return
        if self.queue not in (RANDOM_QUEUE,COOP_QUEUE):
            return
        ours,theirs=self.objectives.scores
        outcome=self.duel.outcome or self.objectives.outcome
        estimated=not outcome
        if not outcome:
            outcome='win' if ours>theirs else 'loss' if ours<theirs else 'draw'
        print('arena end',self.identifier,'return_to_port',ours,theirs)
        self.settle(outcome,estimated=estimated)
        # The interrupted client has no onBattleEnd window. Deliver the same
        # account deltas and a notice without sending a late results screen.
        self.results_prepared=True
        report=self.report
        if not report['duplicate']:
            self.deltas.append(port_changes.notice(
                u'提前返港 · {}（{} 比 {}）  伤害 {:,}  击沉 {}  银币 +{:,}  舰船经验 +{:,}  全局经验 +{:,}'.format(
                    arena_results.OUTCOMES[outcome],ours,theirs,report['damage'],report['kills'],
                    report['credits'],report['xp'],report['freeXP'])))

    def leave(self):
        if self.phase=='queued':
            self.preloaded_armor.clear()
            self.armor_preload=iter(())
            return self.enter('port',[call('onDequeued','\0')])
        if self.phase=='running' and self.report is None:self.settle('left')
        if self.phase=='finished':
            # onBattleEnd has already created the post-battle window.
            # A second interruption event can discard its pending result.
            return self.enter('returning')
        if self.phase not in ('port','returning','account','results'):
            return self.enter('returning',wire=[select(),self.w.method('Avatar','onBattleInterrupted',[])])
        return {}
    def recover(self):
        if self.phase=='port':
            return self.enter('port',[call('onActionFailed',struct.pack('<hh',-1,294))])
        if self.phase in ('queued','preparing','room'):
            self.preloaded_armor.clear()
            self.armor_preload=iter(())
            return self.enter('port',[call('onDequeued','\0'),port_changes.notice(
                u'战斗准备中断，已取消排队。本局未结算，请重新排队。')])
        if self.phase in ('returning','account'):return self.dock()
        if self.phase in LOAD_STAGES:
            # On 1219756, replacing the Avatar before its world has been
            # initialized can leave the next Account without a working HUD.
            # Let the outstanding load reach its ready callback, but never
            # enter countdown, send a battle result or start the simulation.
            if self.load_failure_stage or self.load_timeout_stage:
                return self.leave()
            self.load_failure_stage=self.phase
            self.load_cancel_deadline=self.clock()+LOAD_CANCEL_GRACE
            return {}
        return self.enter('returning',wire=[select(),self.w.method('Avatar','onBattleInterrupted',[])])
    def settle(self,outcome,estimated=False):
        if self.report is not None:return
        battle_mode=getattr(self,'battle_mode','coop' if self.queue==COOP_QUEUE else 'random')
        result=dict(battleMode=battle_mode,id=self.identifier,sid=self.ship['sid'],outcome=outcome,estimated=estimated,damage=self.duel.damage,
            kills=getattr(self.duel,'kills',int(self.duel.enemy_hp==0)),seconds=min(DURATION,max(0,int(self.clock()-self.battle_started))),
            **self.duel.stats)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            before=port_store.read(self.db)
            _,rows,(assignment,_)=before['crews']
            self.crew_before=next((r for r in rows if assignment.get(r[0])==self.ship['sid']),None)
            wallet=before['wallet']
            self.premium_type=2 if wallet.get('wowsPremiumLeft') else 1 if wallet.get('premiumLeft') else 0
            state=copy.deepcopy(before)
            division=getattr(self.objectives,'division',None)
            report=arena_results.settle(state,result,self.duel,division)
            if not report['duplicate'] and outcome!='left' and division:
                from port_division import record
                record(state,division,self.duel.fleet,outcome)
            self.campaign_before=before.get('campaigns',{})
            self.campaign_after=state.get('campaigns',{})
            delta=port_changes.updates(before,state)
            if before.get('accountPoints')!=state.get('accountPoints'):
                delta.append(account_stats(state))
            if self.campaign_before!=self.campaign_after:
                delta.append(stream('onGetCampaigns',port_campaigns.initial(state)))
            if before.get('arenaTasks')!=state.get('arenaTasks'):
                delta.append(stream('receiveSSEState',port_tasks.initial(state)))
            if report.get('taskLoot') or report.get('boxRenewed'):
                notes=[]
                if report.get('taskLoot'):
                    notes.append(u'额外奖励　'+port_tasks.receipt(report))
                if report.get('firstClear'):
                    notes.append(u'行动首通')
                if report.get('divisionCredits'):
                    notes.append(u'含军团编队分成 {:,} 银币'.format(report['divisionCredits']))
                if report.get('boxRenewed'):
                    notes.append(u'集装箱已刷新，本场经验已计入新一轮。')
                delta.append(port_changes.notice(u'　'.join(notes)))
            if not report['duplicate']:port_store.save(self.db,state)
        self.report=report
        self.deltas=delta
        print('arena result',report)
    def handle(self,request):
        if self.session!=request['loginNumber']:
            if self.session and self.phase!='port':
                print('arena new login during',self.phase,'map',self.map_key,
                      'elapsed',round(self.clock()-self.at,2),'match',getattr(self,'identifier',None))
            self.phase='port'
            self.session=request['loginNumber']
            self.account_generation=0
            self.load_timeout_stage=None
            self.load_failure_stage=None
        entity,method=request['entityType'],request['methodId']
        raw=request['payload'].decode('hex')
        if entity==3:
            if method==152 and len(raw)==26 and raw[:2]=='\x02\x01':
                if self.phase=='results':
                    if self.queued_after_results is None:self.queued_after_results=raw
                    return {}
                return self.enqueue(raw)
            if self.phase=='queued' and method in (143,148,149,151,152) and raw.startswith('\x02\x02'):
                return self.leave()
            if self.phase=='account' and method==187:
                return self.dock()
            return None
        if entity!=1:return {}
        if (self.phase not in ('running','countdown') or method in (137,138,146,149)) and method not in (42,43,CHAT_MESSAGE):
            print('avatar',self.phase,method,len(raw),raw[:12].encode('hex'))
        if method==137 and not raw:
            self.settle_return_to_port()
            return self.leave()
        if self.phase=='avatar' and method==146 and not raw:
            return self.enter('world',wire=self.scene)
        if self.phase=='world' and (method==BIND_TO_VEHICLE or (method==15 and raw==struct.pack('<I',SELF))):
            return self.board()
        if self.phase=='running' and method==BIND_TO_VEHICLE:
            if self.duel.hp or len(raw)!=4:return {}
            # The UI sends a roster number, not an avatar or ship ID.
            # Entries 1 and 2 are the player's own ship and its opponent.
            index=struct.unpack('<I',raw)[0]-3
            if not 0<=index<len(self.extras):return {}
            target=self.extras[index]
            if target['team']!=0 or not self.duel.fleet.ships[target['id']].hp:return {}
            return dict(wireMessages=self.bind_vehicle(target['id']),battleInput=True)
        if self.phase in ('world','boarding') and (method==138 or (method==19 and raw=='\0'*4)):
            if self.load_failure_stage or self.load_timeout_stage:
                return self.leave()
            return self.begin()
        if method==CHAT_MESSAGE:
            if self.phase not in ('running','countdown'):return {}
            from arena_commands import decode_chat
            chat=decode_chat(raw)
            if not chat:return {}
            channel,text=chat
            if self.fleet_chat and self.phase=='running' and channel!='battle_prebattle':
                self.fleet_chat.chat(self.duel.clock,text,channel)
            args=[LOCAL_AVATAR_ID,channel,text.encode('utf-8'),'']
            return dict(wireMessages=[select(),self.w.method('Avatar','onChatMessage',args)],
                        battleInput=True)
        if method==QUICK_COMMAND:
            if self.phase!='running' or len(raw)!=RADIO_FIELDS.size:return {}
            public,command,first,second=RADIO_FIELDS.unpack(raw)
            if public not in (0,1):return {}
            if self.fleet_chat:
                self.fleet_chat.command(self.duel,command,first,second)
            args=[bool(public),LOCAL_AVATAR_ID,command,first,second]
            return dict(wireMessages=[select(),self.w.method('Avatar','receive_CommonCMD',args)],
                        battleInput=True)
        if self.phase=='running':
            if method in (14,15,18,21,22,27,30,32,34,35,40,45,46) and os.path.basename(port_store.DB)=='qa-0712-ui-test.sqlite3':
                print('ocean input',round(self.duel.clock,1),method,raw[4:].encode('hex'))
            result=self.air.handle(self.w,method,raw,feedback=True)
            if result is None:result=self.duel.handle(method,raw)
            if result:return dict(wireMessages=result,battleInput=True)
        return {}
    def bind_vehicle(self,identity):
        # The next avatar position applies the change of vehicle. Without
        # it the spectator camera remains attached to the wreck.
        return [message(23,struct.pack('<II',LOCAL_AVATAR_ID,identity),True),
                select(),message(30,'\0'*24,True)]
    def board(self):
        return self.enter('boarding',wire=self.bind_vehicle(SELF))
    def begin(self):
        from arena_radio import FleetChat
        self.fleet_chat=FleetChat(self.objectives,self.identifier) if self.extras else None
        self.remaining=COUNTDOWN_SECONDS
        if self.extras:
            from arena_fleet import FleetDuel
            bounds=self.map_spec['playBounds'] if self.map_spec else None
            self.duel=FleetDuel(self.w,self.ship,self.bot,self.air,self.extras,spawns=self.spawns,
                                spawn_headings=self.spawn_headings,terrain=self.terrain,bounds=bounds,
                                preloaded_armor=self.preloaded_armor)
        else:
            self.duel=Duel(self.w,self.ship,self.bot,self.air)
        self.duel.effects.trace_match=self.identifier
        self.duel.step_interval=1./self.simulation_hz
        self.preloaded_armor.clear()
        self.armor_preload=iter(())
        self.initial_routes=iter(())
        settings=self.shell_dispersion
        if settings:
            ships=[(SELF,self.ship),(ENEMY,self.bot)]+[(extra['id'],extra['ship']) for extra in self.extras]
            self.duel.effects.main_dispersion={identity:settings[ship['sid']]/100. for identity,ship in ships
                                               if ship['sid'] in settings}
        if self.objectives:
            self.duel.objectives=self.objectives
            if hasattr(self.objectives,"op"):
                self.duel.fleet.mission_objectives=True
            if getattr(self.objectives,'newport',False):
                self.objectives.deploy_wave(0.,self.duel.fleet.ships.values())
                for state in self.duel.fleet.ships.values():
                    if state.team:
                        self.duel.effects.damage_factors[state.identity]=.70
                        spread=self.duel.effects.main_dispersion
                        spread[state.identity]=spread.get(state.identity,1.)*1.35
            if getattr(self.objectives,'division',None):
                from port_division import assign_orders
                assign_orders(self.objectives.division,self.duel.fleet)
            self.objective_state=self.objectives.native_state()
            self.initial_routes=self.duel.prepare_initial_routes()
        # Fleet spectators use the live roster even on the practice map
        # without score zones. A hull animation alone leaves the old HUD.
        self.public_roster={}
        if self.extras:
            identities = [SELF,ENEMY]+[extra['id'] for extra in self.extras]
            self.public_roster = dict((key,(idx,0,True,self.duel.fleet.ships[key].full))
                                      for idx,key in enumerate(identities,1))
        for key,entry in sorted(getattr(self.objectives,'reinforcements',{}).items()):
            self.public_roster[key]=(len(self.public_roster)+1,0,True,entry['ship']['hp'])
        # The native chat waits for both the UI and the history snapshot.
        # Each offline battle starts with an empty team chat.
        initial=[select(),self.w.method('Avatar','onWorldStateReceived',[]),
                 self.w.method('Avatar','receiveChatHistory',[zlib.compress(pack([]))])]
        initial+=self.air.initial(self.w)+self.duel.initial()
        return self.enter('countdown',wire=initial+self.battle_clock(COUNTDOWN_SECONDS,BATTLE_COUNTDOWN),batch_wire=True)

    def battle_clock(self,seconds,stage=None):
        messages=[select(LOGIC),self.w.property('BattleLogic','timeLeft',seconds)]
        if stage is not None:
            messages.append(self.w.property('BattleLogic','battleStage',stage))
        return messages+[select()]

    def roster_updates(self):
        registry=self.duel.fleet
        rows=[]
        for identity,(index,old_kills,old_alive,old_max_hp) in sorted(self.public_roster.items()):
            # Reserve owners exist before their vehicles enter the world.
            if identity not in registry.ships:
                continue
            ship=registry.ships[identity]
            kills,alive,max_hp=registry.kills[identity],bool(ship.hp),ship.full
            row=[(PLAYER_ID,index)]
            if kills!=old_kills:
                row.append((PLAYER_FRAGS,kills))
            if alive!=old_alive:
                row.append((PLAYER_ALIVE,alive))
            if max_hp!=old_max_hp:
                row.append((PLAYER_MAX_HP,max_hp))
            if len(row)>1:
                self.public_roster[identity]=(index,kills,alive,max_hp)
                rows.append(row)
        if not rows:
            return []
        return [select(),self.w.method('Avatar','onGameRoomStateChanged',[pack(rows)])]
    def prepare_results(self):
        if self.results_prepared:
            return
        self.results_prepared=True
        if self.report and not self.report['duplicate'] and self.report['outcome']!='left':
            try:
                import arena_afterbattle
                value=arena_afterbattle.build(self,self.report)
                if value is not None:
                    self.result_stream=stream('receiveBattleResults',value)
            except Exception:
                # Presentation errors must never replay settlement or block port.
                traceback.print_exc()

    def dock(self):
        self.prepare_results()
        calls=account_calls(self.ship['sid'])
        sequence=[calls[-1]]+self.deltas+[calls[1]]
        if self.load_timeout_stage or self.load_failure_stage:
            # Loading can fail before the client leaves the queue screen.
            # Let the replacement Account close that screen before notifying.
            stage=LOAD_FAILURE_STAGES[self.load_timeout_stage or self.load_failure_stage]
            template=LOAD_TIMEOUT_TEXT if self.load_timeout_stage else LOAD_FAILURE_TEXT
            sequence.append(call('onDequeued','\0'))
            sequence.append(port_changes.notice(template % stage))
            self.load_timeout_stage=None
            self.load_failure_stage=None
        if self.result_stream is not None:
            self.results_due=max(self.results_due,self.clock()+RESULTS_AFTER_DOCK)
            return self.enter('results',sequence)
        return self.enter('port',sequence)
    def tick(self):
        elapsed=self.clock()-self.at
        if self.phase=='queued':
            return self.queue_update(elapsed)
        if self.phase=='preparing' and elapsed>=.55:
            display=room_display_mode(self.random_battle,self.map_setting)
            return self.enter('room',[call('onGameRoomStateInit',struct.pack('<hHHH',self.map_setting.mapId,
                                                                          self.battle_type,self.duration,display))])
        if self.phase=='room' and elapsed>=.65:
            return self.enter('avatar',wire=create(2,1,struct.pack('<Q',0)))
        if self.phase in LOAD_STAGES and (self.load_failure_stage or self.load_timeout_stage):
            if self.clock()>=self.load_cancel_deadline:
                return self.leave()
            if self.phase=='avatar' and elapsed>=2.:
                return self.enter('world',wire=self.scene)
            if self.phase=='world' and elapsed>=6.:
                return self.board()
            return {}
        if self.phase=='world' and elapsed>=12:return self.board()
        if self.phase in LOAD_TIMEOUT_STAGES:
            if elapsed>=SCENE_LOAD_TIMEOUT:
                print('arena load timeout',self.phase,'seconds',round(elapsed,2),'map',self.map_key)
                self.load_timeout_stage=self.phase
                if self.phase=='avatar':
                    # Match the interrupted load path. An Avatar that never
                    # received its initial scene cannot tear down the dock UI.
                    self.load_cancel_deadline=self.clock()+LOAD_CANCEL_GRACE
                    return self.enter('world',wire=self.scene)
                return self.leave()
            if elapsed>=SLOW_LOAD_SECONDS and not self.slow_load_logged:
                print('arena slow load',self.phase,'seconds',round(elapsed,2),'map',self.map_key)
                self.slow_load_logged=True
        if self.phase=='countdown':
            left=COUNTDOWN_SECONDS-int(elapsed)
            if left<=0:
                self.remaining=self.duration
                self.duel.start_batteries()
                self.battle_started_unix=time.time()
                out=self.enter('running',wire=self.battle_clock(self.duration,BATTLE_STARTED))
                self.battle_started=self.at
                return out
            if left!=self.remaining:
                self.remaining=left
                return dict(wireMessages=self.battle_clock(left),transient=True)
            next(self.initial_routes,None)
        if self.phase=='running':
            left=max(0,self.duration-int(elapsed))
            before_tick=self.duel.clock
            # Use the latest simulation deadline. Polling jitter must not
            # shift future samples or make a delayed step replay old packets.
            sample=int(elapsed*self.simulation_hz)/float(self.simulation_hz)
            updates=[]
            if left!=self.remaining:
                self.remaining=left
                updates+=self.battle_clock(left)
                if self.weather and left:
                    updates+=self.weather.update(self.w,LOGIC,self.duel,self.duration-left)
            updates+=self.duel.tick(sample)
            # Capture progress must follow fresh physics samples. Processing it
            # on every IPC poll floods the ordered native response queue.
            advanced=self.duel.clock>before_tick or not left
            if self.extras and not self.objectives and advanced:
                updates+=self.roster_updates()
            if self.objectives and advanced:
                qa=os.environ.get('WWS0712_UI_TEST')=='1'
                before=self.objectives.clock
                center=self.objectives.zones[0] if qa and self.random_battle=='arms_race' else None
                radius=int(math.ceil(center.radius)) if center and center.enabled else None
                events=self.objectives.tick(sample,self.duel.fleet.ships.values())
                if hasattr(self.objectives,'supply'):
                    events+=self.objectives.supply.tick(self.objectives,self.duel.fleet,
                                                        self.objectives.clock-before)
                bonuses=self.duel.apply_objective_bonuses(self.objectives.clock-before,
                    any(event['kind']=='pickup' for event in events))
                updates+=self.roster_updates()+bonuses
                for event in events:
                    kind=event['kind']
                    if kind=='newport':
                        import newport
                        if self.fleet_chat:
                            self.fleet_chat.announcement(self.duel.clock)
                        if 'fallback' in event:
                            if newport.announce(event['voice']):
                                continue
                            msg=event['fallback']
                        else:
                            newport.announce(event.get('voice'))
                            msg=event['text']
                        updates += [select(),self.w.method('Avatar','onChatMessage',[0,'offline_newport',msg,''])]
                        continue
                    if kind=='capture' and SELF in event['ribbons']:
                        ribbon={'RIBBON_BASE_CAPTURE':10,'RIBBON_BASE_CAPTURE_ASSIST':11}[event['ribbons'][SELF]]
                    elif kind=='defense' and event['ship']==SELF and event['ribbon']:
                        ribbon=9
                    else:
                        continue
                    updates += [select(),self.w.method('Avatar','onRibbon',[ribbon])]
                if qa:
                    for event in events:
                        if event['kind'] in ('capture','pickup'):
                            print('ocean objective',round(elapsed,2),event,tuple(self.objectives.scores))
                    if center and center.enabled and int(math.ceil(center.radius))!=radius:
                        print('arena center radius',round(elapsed,2),int(math.ceil(center.radius)))
                snapshot=self.objectives.native_state()
                if snapshot!=self.objective_state:
                    updates+=objective_updates(self.w,self.objective_state,snapshot)
                    self.objective_state=snapshot
            objective_result=self.objectives.outcome if self.objectives else None
            if not left or self.duel.outcome or objective_result:
                outcome=self.duel.outcome or objective_result or 'draw'
                if self.objectives:
                    a,b=self.objectives.scores
                    if not left and not (self.duel.outcome or objective_result):
                        outcome='win' if a>b else 'loss' if a<b else 'draw'
                    reason='elimination' if self.duel.outcome else self.objectives.reason or 'time'
                    alive=[len(self.duel.fleet.living(side)) for side in (0,1)]
                    print('arena end',self.identifier,reason,'scores',a,b,'alive',alive,'seconds',int(elapsed))
                if self.objectives and os.environ.get('WWS0712_UI_TEST')=='1':
                    print('arena objectives result',self.map_key,self.random_battle,round(elapsed,2),
                          self.objectives.reason,tuple(self.objectives.scores))
                finished_at=self.clock()
                self.results_due=finished_at+RESULTS_DELAY_SECONDS
                self.settle(outcome)
                updates+=[select(),self.w.method('Avatar','onBattleEnd',[{'win':0,'loss':1,'draw':-1}[outcome],0])]
                return self.enter('finished',wire=updates,batch_wire=True)
            if advanced and self.fleet_chat:
                updates+=self.fleet_chat.tick(self.duel.clock,self.duel.fleet,self.w,self.duel)
            if updates:
                # Local IPC only. Label the pose with the simulation deadline,
                # not the time it happened to finish crossing the worker queue.
                frame=dict(wireMessages=updates,transient=True)
                if advanced:
                    frame['motionTimeUs']=int(round(self.duel.clock*1000000.))
                return frame
        if self.phase=='finished':
            self.prepare_results()
            if elapsed>=RETURN_DELAY_SECONDS:return self.leave()
        if self.phase=='returning' and elapsed>=.65:
            props=blob(player_name_bytes(port_store.read(self.db)))+struct.pack('<qQ',1,0)
            response=self.enter('account',wire=create(1,3,props))
            # Rotate only when creating a new Account. A repeated ready
            # notification, the two-second dock timeout and cancelled queues
            # must all keep the current Account's receipts.
            self.account_generation+=1
            return response
        if self.phase=='account' and elapsed>=ACCOUNT_LOAD_TIMEOUT:
            return self.dock()
        if self.phase=='results' and self.clock()>=self.results_due:
            print('arena results sent',self.identifier)
            result,self.result_stream=self.result_stream,None
            response=self.enter('port',[result])
            if self.queued_after_results is not None:
                raw,self.queued_after_results=self.queued_after_results,None
                queued=self.enqueue(raw)
                if queued:
                    response['sequence']+=queued['sequence']
                else:
                    response['sequence'].append(call('onActionFailed',struct.pack('<hh',-1,294)))
            return response
        return {}
