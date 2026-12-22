"""1219756 Ocean results for the native Account.receiveBattleResults UI.

Only construct the display payload for a settled match. All persistence,
inventory changes and reward grants belong to arena_results.settle().
"""
import json
import os

from BattleDefinitions import MapSetting
from arena_effects import PLAYER, BOT, BOMB, SECONDARY, BOMB_ARMOR_RIBBONS
from arena_results import TASKS
from native_bootstrap import ACCOUNT_THRESHOLDS, account_tier
import port_campaigns


ROOT = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(ROOT,'data','arena_afterbattle.json'),'rb') as _source:
    _schema = json.load(_source)
if _schema['build'] != '0.7.12.1219756':
    raise ValueError('Unexpected post-battle UI build')
FIELDS = _schema['fields']
MINE, OTHER = 1, -2  # accountDBID, distinct from ship entity IDs and player indices
WINNER = {'win':0, 'loss':1, 'draw':-1}
ATTACKS = (('mainHE','main_he'),('mainAP','main_ap'),('ship','tpd'),
           ('airTorpedo','tbomb'),('bomb','bomb'),('fire','fire'),('flood','flood'),('ram','ram'),
           ('secondaryHE','atba_he'),('secondaryAP','atba_ap'))
INCOMING = (('receivedHE','main_he'),('receivedAP','main_ap'),('receivedFire','fire'),('receivedTorpedo','tpd'),('receivedRam','ram'),
            ('receivedBomb','bomb'),('receivedAirTorpedo','tbomb'),
            ('receivedSecondaryHE','atba_he'),('receivedSecondaryAP','atba_ap'))
AIRCRAFT = (('Fighter','fighters'),('Bomber','tbombers'),('Dive','bombers'),
            ('Scout','scouts'),('FloatFighter','sfighters'))


def _pack(name,row):
    fields = FIELDS[name]
    if len(row) != len(fields) or not all(field in row for field in fields):
        raise ValueError('Invalid post-battle '+name+' fields')
    return [row[field] for field in fields]


def _zero(name):
    return dict.fromkeys(FIELDS[name],0)


def _economics(report,premium):
    # 1219756 computes the final figures itself using ceil(). The offline
    # economy floors rewards and applies caps and campaign grants before
    # display. Pass the actual totals through the active account column.
    # Other columns are estimates, with no additional wallet operations.
    def display(total,factor):
        if not total:
            return 0, factor
        base = max(1,int(round(total/factor)))
        # Place the product safely inside the target rounding interval.
        return base,(total-.25)/base
    xp, credits = report['xp'],report['credits']
    cr_factor = 1.5 if premium else 1.
    xp_factor = (1.,1.5,1.65)[premium]
    cr_base,cr_exact = display(credits,cr_factor)
    xp_base,xp_exact = display(xp,xp_factor)
    initial = _zero('initial')
    initial.update(credits=cr_base,exp=xp_base)
    costs = _zero('costs')
    costs.update(auto_repair_list=[],auto_exterior_list=[],auto_abilities_list=[],
                 auto_camo_list=[],auto_load_list=[],auto_repair_factor=1.,
                 exp_enabled=True,credits_enabled=True,free_exp_enabled=True,
                 crew_exp_enabled=bool(report['crewXP']),aogas_factor=1.,
                 free_exp_factor=0.,premium_credits_factor=cr_exact if premium==1 else 1.5,
                 premium_exp_factor=xp_exact if premium==1 else 1.5,
                 wows_premium_credits_factor=cr_exact if premium==2 else 1.5,
                 wows_premium_exp_factor=xp_exact if premium==2 else 1.65)
    subtotal = {key:dict(mod=[],base=[],sse=[]) for key in FIELDS['subtotal']}
    if report['freeXP'] and xp:
        costs['free_exp_factor'] = (report['freeXP']-.25)/xp
    elif report['freeXP']:
        subtotal['free_exp']['base'].append(['SHIP_BONUS_XP',0,True,report['freeXP']])
    if report['crewXP'] and report['crewXP'] != xp:
        subtotal['crew_exp']['base'].append(['SHIP_BONUS_XP',0,True,report['crewXP']-xp])
    return _pack('initial',initial),_pack('costs',costs),_pack('subtotal',subtotal)


def _campaign_progress(arena,report):
    before = getattr(arena,'campaign_before',{})
    after = getattr(arena,'campaign_after',{})
    if not before.get('activeTasks') or before == after:
        return {}
    old = port_campaigns.initial({'campaigns':before})[4]
    new = port_campaigns.initial({'campaigns':after})[4]
    rows = {}
    for tid in before['activeTasks']:
        if tid not in TASKS or tid in report.get('completed',()):
            continue
        if old[tid][0] != port_campaigns.ACTIVATED or new[tid][0] != port_campaigns.ACTIVATED:
            continue
        goal,single = TASKS[tid][1:3]
        previous,current = old[tid][2],new[tid][2]
        if not 0 < current < goal or current==previous or (current<previous and not single):
            continue
        # results_screen.xml divides progress by total. Its isDone state
        # tells the player to claim a reward. Completed local tasks have
        # already been claimed by settle(), so they have no pending row.
        rows[tid] = [False,goal,current]
    return rows


def _private(arena,report):
    row = _zero('private')
    premium = getattr(arena,'premium_type',0)
    previous=report.get('account_points_prev',ACCOUNT_THRESHOLDS[-1])
    initial,costs,subtotal = _economics(report,premium)
    row.update(killer_db_id=OTHER if not arena.duel.hp else 0,premium_type=premium,
               account_prev_tier=account_tier(previous),account_points_prev=previous,init_economics=initial,
               common_economics=costs,subtotal_economics=subtotal,tasks={},
               campaign_tasks=_campaign_progress(arena,report),
               mission_scores={},crew_dump=getattr(arena,'crew_before',None),
               pve_details={},arc_details={},individual_tasks=[])
    if hasattr(arena.duel,'fleet'):
        ships=arena.duel.fleet.ships
        killer=ships[PLAYER].killer
        row['killer_db_id']=ships[killer].account if killer else 0
    return _pack('private',row)


def _player(account,name,team,ship,driver,hp,seconds,killer,killer_ship):
    row = _zero('player')
    row.update(account_db_id=account,name=name,home_realm='na',team_id=team,
               vehicle_type_id=ship['sid'],clan_tag='',achievements=[],dogTagAchiev=[],
               rank_info_dump=None,is_hidden=False,max_health=ship['hp'],remained_hp=hp,
               is_alive=bool(hp),life_time_sec=seconds,distance=driver.travelled,
               killer_db_id=0 if hp else killer,killer_veh_id=0 if hp else killer_ship,
               interactions={},buildingInteractions={},is_abuser=False)
    return row


def _exchange(attacker,target,counters,duel):
    for key,category in counters:
        for prefix,data in (('hits_',duel.hit_counts),('damage_',duel.breakdown)):
            field = prefix+category
            attacker[field] = target['received_'+field] = data.get(key,0)
        if category not in ('fire','flood','ram'):
            attacker['shots_'+category] = duel.shots.get(key,0)
    attacker['ships_killed'] = int(not target['is_alive'])
    attacker['RIBBON_FRAG'] = attacker['ships_killed']
    # The 1219756 UI dereferences the parent
    # of each SubRibbon. The bare MAIN_CALIBER and BOMB have no parent.
    hits = attacker['hits_main_he']+attacker['hits_main_ap']
    attacker['RIBBON_MAIN_CALIBER_PENETRATION'] = attacker['pierced_hits_main'] = hits
    prefix = 'armorMain' if counters==ATTACKS else 'incomingMain'
    if getattr(duel.effects,'armored',False) and any(name.startswith(prefix) for name in duel.hit_counts):
        for result,field in (('overpenetration','OVER_PENETRATION'),('penetration','PENETRATION'),
                             ('shatter','NO_PENETRATION'),('ricochet','RICOCHET')):
            attacker['RIBBON_MAIN_CALIBER_'+field] = duel.hit_counts[prefix+result]
        attacker['RIBBON_CITADEL'] = duel.hit_counts[prefix+'citadel']
        attacker['pierced_hits_main'] = sum(duel.hit_counts[prefix+kind]
                                          for kind in ('overpenetration','penetration','citadel'))
    attacker['RIBBON_TORPEDO'] = attacker['hits_tpd']+attacker['hits_tbomb']
    attacker['RIBBON_BOMB_PENETRATION'] = attacker['hits_bomb']
    if counters==ATTACKS:
        attacker['RIBBON_CITADEL'] += duel.hit_counts['armorSecondarycitadel']
        for kind,(_,field) in BOMB_ARMOR_RIBBONS.items():
            if kind!='penetration':
                count = duel.hit_counts['armorBomb'+kind]
                attacker['RIBBON_BOMB_PENETRATION'] -= count
                attacker[field] += count
    attacker['RIBBON_SECONDARY_CALIBER'] = attacker['hits_atba_he']+attacker['hits_atba_ap']


def _planes(attacker,target,losses):
    for kind,category in AIRCRAFT:
        by_ship = losses.get((kind,'ship'),0)
        by_fighter = losses.get((kind,'fighter'),0)
        by_float = losses.get((kind,'float'),0)
        total = by_ship+by_fighter+by_float
        attacker[category+'_killed_by_ship'] += by_ship
        attacker[category+'_killed_by_fighters'] += by_fighter
        attacker[category+'_killed_by_sfighters'] += by_float
        attacker['planes_killed_by_ship'] += by_ship
        attacker['planes_killed_by_plane'] += by_fighter+by_float
        attacker['planes_killed_by_fighters'] += by_fighter
        attacker['planes_killed_by_sfighters'] += by_float
        attacker[category+'_total_killed'] += total
        attacker['planes_killed_'+category] += total
        attacker['RIBBON_PLANE'] += total
        target['planes_lost_'+category] += total
        target['planes_lost'] += total


def _interactions(attacker,target):
    data = {k:attacker.get(k,0) for k in FIELDS['interaction']}
    data.update(fires=attacker['module_fires'],floods=attacker['module_floods'],citadels=attacker['RIBBON_CITADEL'])
    data.update(is_killed=not target['is_alive'],planes_killed=attacker['RIBBON_PLANE'])
    if any(data.itervalues()):
        attacker['interactions'][target['account_db_id']] = _pack('interaction',data)


def _fleet_players(arena,report):
    from collections import Counter
    from arena_air import BY_SHIP
    d=arena.duel
    ships=d.fleet.ships
    rows={}
    for identity,state in ships.items():
        killer=ships.get(state.killer)
        row=_player(state.account,state.name,state.team,state.ship,state.driver,state.hp,
                    report['seconds'],killer.account if killer else 0,state.killer)
        row['max_health']=state.full
        if getattr(d,'objectives',None):
            row.update(d.objectives.player_stats(identity))
        rows[identity]=row
    rows[PLAYER]['exp']=report['xp']
    categories=dict(ATTACKS)
    interactions={}
    pairs=set(d.fleet.hits)|set(d.fleet.damage)
    pairs.update((owner,target) for owner,target,stat in d.fire_starts)
    for owner,target in pairs:
        attacker,victim=rows[owner],rows[target]
        interaction=_zero('interaction')
        for channel,category in categories.items():
            for prefix,source in (('hits_',d.fleet.hits),('damage_',d.fleet.damage)):
                field=prefix+category
                value=source.get((owner,target),{}).get(channel,0)
                attacker[field]+=value
                victim['received_'+field]+=value
                interaction[field]=value
        for stat,ribbon in (('fires','BURN'),('floods','FLOOD')):
            count=d.fire_starts[(owner,target,stat)]
            attacker['module_'+stat]+=count
            attacker['RIBBON_'+ribbon]+=count
            interaction[stat]=count
        interaction['is_killed']=ships[target].killer==owner
        interactions[(owner,target)]=interaction
    for identity,state in ships.items():
        row=rows[identity]
        row['ships_killed']=row['RIBBON_FRAG']=d.fleet.kills[identity]
        shots=d.shots if identity==PLAYER else d.shots_by_owner[identity]
        for channel,category in ATTACKS:
            if category not in ('fire','flood','ram'):
                row['shots_'+category]=shots.get(channel,0)
        row['RIBBON_TORPEDO']=row['hits_tpd']+row['hits_tbomb']
        row['RIBBON_BOMB_PENETRATION']=row['hits_bomb']
        row['RIBBON_SECONDARY_CALIBER']=row['hits_atba_he']+row['hits_atba_ap']
    for (owner,target,kind,weapon),count in d.armor_counts.items():
        if weapon==SECONDARY:
            if kind=='citadel':
                rows[owner]['RIBBON_CITADEL']+=count
                interactions.setdefault((owner,target),_zero('interaction'))['citadels']+=count
            continue
        row=rows[owner]
        if weapon==BOMB:
            if kind!='penetration':
                row['RIBBON_BOMB_PENETRATION']-=count
                row[BOMB_ARMOR_RIBBONS[kind][1]]+=count
            if kind=='citadel':
                interactions.setdefault((owner,target),_zero('interaction'))['citadels']+=count
            continue
        field={'overpenetration':'RIBBON_MAIN_CALIBER_OVER_PENETRATION',
               'penetration':'RIBBON_MAIN_CALIBER_PENETRATION','shatter':'RIBBON_MAIN_CALIBER_NO_PENETRATION',
               'ricochet':'RIBBON_MAIN_CALIBER_RICOCHET','citadel':'RIBBON_CITADEL'}[kind]
        row[field]+=count
        if kind in ('overpenetration','penetration','citadel'):
            row['pierced_hits_main']+=count
        if kind=='citadel':
            interactions.setdefault((owner,target),_zero('interaction'))['citadels']+=count
    air_pairs={}
    if d.fleet_air:
        for (attacker,target,kind,reason),count in d.fleet_air.losses.items():
            owner=attacker&0xffffffff
            catapult=d.air.catapult and attacker==d.air.catapult.group['plane_id']
            source='ship' if reason==BY_SHIP else 'float' if catapult else 'fighter'
            air_pairs.setdefault((owner,target),Counter())[(kind,source)]+=count
    for (attacker,kind,reason),count in d.air.plane_kills.items():
        owner=attacker&0xffffffff
        if owner not in ships:
            continue
        catapult=d.air.catapult and attacker==d.air.catapult.group['plane_id']
        source='ship' if reason==BY_SHIP else 'float' if catapult else 'fighter'
        air_pairs.setdefault((owner,BOT),Counter())[(kind,source)]+=count
    for (attacker,kind,reason),count in d.air.plane_loss_attackers.items():
        owner=attacker&0xffffffff
        if owner not in ships:
            continue
        source='ship' if reason==BY_SHIP else 'float' if d.air.patrol_spec else 'fighter'
        air_pairs.setdefault((owner,PLAYER),Counter())[(kind,source)]+=count
    for (owner,target),losses in air_pairs.items():
        _planes(rows[owner],rows[target],losses)
        partial,unused=_zero('player'),_zero('player')
        _planes(partial,unused,losses)
        interaction=interactions.setdefault((owner,target),_zero('interaction'))
        for field in interaction:
            if field in partial:
                interaction[field]+=partial[field]
        interaction['planes_killed']+=partial['RIBBON_PLANE']
    if not d.effects.armored:
        for row in rows.values():
            row['RIBBON_MAIN_CALIBER_PENETRATION']=row['pierced_hits_main']=row['hits_main_he']+row['hits_main_ap']
    for (owner,target),interaction in interactions.items():
        if any(interaction.values()):
            rows[owner]['interactions'][ships[target].account]=_pack('interaction',interaction)
    return dict((ships[identity].account,_pack('player',row)) for identity,row in rows.items())


def build(arena,report):
    """Return the seven fields expected by Account 57/43, or no new result."""
    if not report or report.get('duplicate') or report['outcome']=='left':
        return None
    uid = arena.identifier
    if report['id']!=uid or report['sid']!=arena.ship['sid']:
        raise ValueError('Report does not match the active Ocean battle')
    d = arena.duel
    seconds = report['seconds']
    # Arena.at advances on every phase change, including the trip to port.
    started = int(getattr(arena,'battle_started_unix',getattr(arena,'battle_started',arena.at)))
    from native_bootstrap import DEFAULT_PLAYER_NAME
    own = _player(MINE,arena.ship.get('playerName',DEFAULT_PLAYER_NAME.encode('ascii')),0,arena.ship,d.player,d.hp,seconds,OTHER,BOT)
    bot = _player(OTHER,arena.bot.get('name',':Compass:'),1,arena.bot,d.bot,d.enemy_hp,seconds,MINE,PLAYER)
    own['exp'] = report['xp']
    _exchange(own,bot,ATTACKS,d)
    own['RIBBON_BURN'] = d.stats['fires']
    own['module_fires'] = d.stats['fires']
    own['RIBBON_FLOOD'] = own['module_floods'] = d.stats['floods']
    _exchange(bot,own,INCOMING,d)
    kind,source = ('FloatFighter','float') if d.air.patrol_spec else ('Fighter','fighter')
    _planes(own,bot,{(kind,'ship'):d.hit_counts.get('planesDownByShip',0),
                     (kind,source):d.hit_counts.get('planesDownByFighter',0)})
    _planes(bot,own,d.air.losses)
    _interactions(own,bot)
    _interactions(bot,own)
    players = {row['account_db_id']:_pack('player',row) for row in (own,bot)}
    if hasattr(d,'fleet'):
        players=_fleet_players(arena,report)
    setting = getattr(arena,'map_setting',None) or MapSetting()
    map_spec = getattr(arena,'map_spec',None)
    weather_preset = map_spec['defaultWeatherId'] if map_spec else 4291086256
    if getattr(arena,'weather',None):
        weather_preset = arena.weather.initial
    common = _zero('common')
    common.update(arena_id=uid,start_dt=started,winner_team_id=WINNER[report['outcome']],
                  duration_sec=seconds,team_build_type_id=getattr(arena,'team_build_type',0),
                  map_type_id=setting.mapId,scenario_name=setting.scenario,game_mode=setting.gameMode,
                  sse_info={},battle_logic_info={},weather_preset_id=weather_preset,pve_info={})
    return (MINE,uid,started+seconds,_pack('common',common),
            _private(arena,report),players,{})
