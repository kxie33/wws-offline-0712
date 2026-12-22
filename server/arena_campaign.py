"""Offline campaign evaluation. No battle objects are stored in the dock."""
from collections import Counter
import port_boxes
import port_crew
import port_ships
from campaign_rules import RULES

PLAYER = 1001
WEAPONS = {'mainAP':'main', 'mainHE':'main', 'secondaryAP':'atba',
           'secondaryHE':'atba', 'airTorpedo':'tbomber', 'bomb':'bomber', 'ship':'torps'}
INCOME = {'isTotalCredits':'credits','isTotalXP':'xp','isTotalFreeXP':'freeXP',
          'isTotalCrewXP':'crewXP','isKillPlanes':'planesDown'}
HEROIC = set(('PCH003_MainCaliber','PCH004_Dreadnought','PCH005_Support','PCH006_Withering'))


def choices(rule, field):
    return [v.strip() for v in rule.get(field,'').split(',') if v.strip()]


def matches(ship, rule):
    for field, key in (('class','species'),('nation','nation'),('shipLevel','level')):
        if field in rule and str(ship.get(key)) not in choices(rule,field):
            return False
    return True


def statistics(duel):
    """Aggregate the same per-attacker, per-target records used for battle results."""
    fleet = duel.fleet
    own = fleet.ships[PLAYER]
    scores = Counter()
    targets = []
    received = Counter()
    enemies = [s for s in fleet.ships.values() if s.team != own.team]
    for (owner,target), damage in fleet.damage.items():
        scores[owner] += sum(damage.values())
        if target == PLAYER:
            received.update(damage)
    # Bots have no XP account. Rank on the variable part of local base XP.
    def score(key):
        return scores[key] // 40 + 150 * fleet.kills[key]
    rank = 1 + sum(score(k)>score(PLAYER) for k,s in fleet.ships.items() if s.team==own.team)
    awards = set()
    significant = 0
    for victim in enemies:
        key = victim.identity
        pair = (PLAYER,key)
        row = Counter()
        for source, amounts in (('damage',fleet.damage),('hits',fleet.hits)):
            for channel,n in amounts.get(pair,{}).items():
                weapon = WEAPONS.get(channel,channel)
                row[source,weapon] += n
                row[source] += n
        row['fires'] = duel.fire_starts.get(pair+('fires',),0)
        row['floods'] = duel.fire_starts.get(pair+('floods',),0)
        row['detected'] = int(key in fleet.discovered)
        row.update(fleet.contacts.get(key,{}))
        if victim.killer == PLAYER:
            row['kills'] = 1
            channel = fleet.finisher.get(key)
            weapon = WEAPONS.get(channel,channel)
            row['kills',weapon] = 1
            if weapon in ('bomber','tbomber'):
                row['kills','planes'] = 1
            if channel == 'fire' and row['damage','fire'] >= victim.full*.4:
                awards.add('PCH012_Arsonist')
            if channel == 'flood' and row['damage','flood'] >= victim.full*.4:
                awards.add('PCH013_Liquidator')
        significant += row['damage'] >= victim.full*.2
        targets.append((port_ships.SHIPS.get(victim.ship['sid'],victim.ship),row))

    ribbons = Counter()
    if getattr(duel,'objectives',None) and hasattr(duel.objectives,'player_stats'):
        ribbons.update(duel.objectives.player_stats(PLAYER))
    ribbons['RIBBON_BURN'] = duel.stats.get('fires',0)
    ribbons['RIBBON_FLOOD'] = duel.stats.get('floods',0)
    ribbons['RIBBON_DETECTED'] = len(fleet.discovered)
    # Local equivalents of achievement triggers, never grant profile medals.
    if fleet.first_kill == PLAYER:
        awards.add('PCH016_FirstBlood')
    if fleet.devastating:
        awards.add('PCH011_InstantKill')
    if significant >= 6:
        awards.add('PCH005_Support')
    if sum(row['damage']>0 for _,row in targets)>=4 and scores[PLAYER]>=.3*sum(s.full for s in enemies):
        awards.add('PCH003_MainCaliber')
    if duel.stats.get('fireDamage',0)+duel.stats.get('floodDamage',0)>=60000:
        awards.add('PCH006_Withering')
    if own.hp>0:
        if sum(received.values())>=1.2*own.full and sum(t==PLAYER for a,t in fleet.damage)>=4:
            awards.add('PCH004_Dreadnought')
        if received['fire']>=.4*own.full:
            awards.add('PCH017_Fireproof')
        if received['flood']>=.4*own.full:
            awards.add('PCH018_Unsinkable')
    if duel.stats.get('planesDown',0)>=30:
        awards.add('PCH175_AirKing' if port_ships.SHIPS[own.ship['sid']]['species']=='AirCarrier'
                   else 'PCH174_AirDefenseExpert')
    return dict(rank=rank,alive=own.hp>0,targets=targets,ribbons=ribbons,awards=awards,
                potential=int(duel.effects.potential),scouting=fleet.scouting,
                torps=getattr(duel.effects,'detected_torps',0))


def value(rule, ship, result, stats, state):
    metric, goal, single, stars, filters, prizes = rule
    mode = result.get('battleMode','coop')
    kind = 'PVP' if mode in ('random','challenge','asymmetric','asymmetric1','asymmetric2') else 'COOPERATIVE'
    if not matches(ship,filters['isMyShip']) or kind not in choices(filters['isBattleType'],'battleTypes'):
        return None
    if 'isAlive' in filters and not stats.get('alive'):
        return None
    if ('isBattleResult' in filters or metric=='isBattleResultCount') and result['outcome']!='win':
        return None
    if 'isTopXP' in filters and stats.get('rank',999)>int(filters['isTopXP']['rank']):
        return None
    if 'isUseCrews' in filters:
        _,rows,(assigned,_) = state['crews']
        if not any(assigned.get(row[0])==result['sid'] and row[4]-1>=int(filters['isUseCrews']['points']) for row in rows):
            return None
    if any(k in filters for k in ('isUseFlags','isUseCamouflage','isUseModernizations')):
        from port_items import ITEMS
        systems = dict(state['ships'])[result['sid']][3]
        kinds = set(ITEMS.get(i,{}).get('kind') for i in systems[1][0])
        if 'isUseFlags' in filters and 'Flags' not in kinds:
            return None
        if 'isUseCamouflage' in filters and not kinds.intersection(('Camouflage','Permoflage','Skin')):
            return None
        if 'isUseModernizations' in filters and not any(systems[0]):
            return None
    test = filters[metric]
    if metric in INCOME:
        return result.get(INCOME[metric],0)
    if metric in ('isBattleCount','isBattleResultCount'):
        return 1
    if metric=='isEarnBattleAchievements':
        awards = stats.get('awards',set())
        if 'achievements' in test:
            awards = awards.intersection(choices(test,'achievements'))
        if test.get('type')=='heroic':
            awards = awards.intersection(HEROIC)
        return len(awards)
    if metric=='isRibbons':
        if not test:
            base = sum(n for key,n in stats.get('ribbons',{}).items() if key.startswith('RIBBON_'))
            return base + sum(result.get(k,0) for k in ('mainHits','torpedoHits','bombHits',
                              'secondaryHits','planesDown','kills')) + sum(
                              row['citadel']+row['disabled'] for _,row in stats.get('targets',()))
        return sum(stats.get('ribbons',{}).get('RIBBON_'+name,0) for name in choices(test,'ribbons'))
    if metric in ('isPotentialDamage','isScoutingDamage','isSpot'):
        return stats.get({'isPotentialDamage':'potential','isScoutingDamage':'scouting','isSpot':'torps'}[metric],0)
    if not test and metric in ('isKillShips','isDamage','isStartFire','isStartFlood'):
        return result.get({'isKillShips':'kills','isDamage':'damage','isStartFire':'fires','isStartFlood':'floods'}[metric],0)
    field = {'isDamage':'damage','isKillShips':'kills','isKillShipsByWeapon':'kills',
             'isWeaponHits':'hits','isStartFire':'fires','isStartFlood':'floods',
             'isCitadelHits':'citadel','isSpotShips':'detected','isModuleHits':'modules',
             'isModuleKills':'disabled'}[metric]
    types = sum((choices(test,k) for k in ('damageTypes','killTypes','weaponTypes','moduleTypes')),[])
    return sum(sum(row[field,t] for t in types) if types else row[field]
               for target,row in stats.get('targets',()) if matches(target,test))


def commander(state, ident, sid, level):
    capacity, rows, (assigned,basket) = state['crews']
    if ident and any(row[1]==ident for row in rows):
        return
    cid = max([state.get('lastCrewID',0)]+[row[0] for row in rows])+1
    if not ident:
        ident = port_crew.DEFAULT_CREW['Japan']
    if port_crew.reserve_count(rows,assigned,basket)>=capacity:
        capacity += 1
    row = (cid,ident,'',0,level,[],sid,0,0,0,0,[0,0,0])
    state['crews'] = capacity,list(rows)+[row],(assigned,basket)
    state['lastCrewID'] = cid


def grant(state, result, prize, add):
    kind, n = prize[:2]
    if kind in ('CREDITS','GOLD','FREE_XP','ELITE_XP','WOWS_PREM'):
        key = {'CREDITS':'credits','GOLD':'gold','FREE_XP':'freeXP','ELITE_XP':'eliteXP',
               'WOWS_PREM':'wowsPremiumLeft'}[kind]
        amount = add(state['wallet'],key,n*86400 if kind=='WOWS_PREM' else n)
        if key in result:
            result[key] += amount
    elif kind=='SLOTS':
        state['slots'] += n
    elif kind=='BAR_CAPACITY':
        cap,rows,assign = state['crews']
        state['crews'] = cap+n,rows,assign
    elif kind=='item':
        add(state['storage'],n,prize[2])
    elif kind=='crew':
        commander(state,*prize[1:])
    elif kind=='ship':
        old = dict(state['ships']).get(n)
        if not old or not old[0]:
            port_ships._replace(state,n,port_ships._unfitted(True,old[1] if old else 0))
        else:
            state['slots'] += 1
        commander(state,None,n,prize[2])
    elif kind=='box':
        # Local boxes have a fixed reward pool, no event collection backend.
        port_boxes._store(state,port_boxes._queue(state)+[4 if n.lower()=='epic' else 34]*prize[2])
    elif kind=='badge':
        if n not in state['dogTags'][1]:
            state['dogTags'][1].append(n)
    elif kind=='unlock':
        # No native account gateway for the six commander cosmetic switches.
        state['campaigns'].setdefault('cosmetics',[]).append(prize)
    else:
        raise ValueError('Unknown campaign prize')
