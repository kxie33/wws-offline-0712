"""Resolve the assigned 1219756 commander once per battle. Python 2.7."""
import json
import arena_balance
import os

from ship_extensions import PACKAGE
from port_ships import SHIPS, NATIVE_RESEARCH

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'arena_skills.json'), 'rb') as f:
    DATA = json.load(f)
from copy import deepcopy
for _key, _row in list(DATA['hulls'].items()):
    if _key.startswith('4178556624/'):
        DATA['hulls']['3549411024/' + _key.split('/',1)[1]] = deepcopy(_row)
    if _key.startswith('3762206512/'):
        DATA['hulls']['3247355696/' + _key.split('/',1)[1]] = deepcopy(_row)
    if _key.startswith('4276041424/'):
        DATA['hulls']['3559864016/' + _key.split('/',1)[1]] = deepcopy(_row)
        DATA['hulls']['3560912592/' + _key.split('/',1)[1]] = deepcopy(_row)

_VISIBILITY = dict(AirCarrier='aircraftCarrierCoefficient', Battleship='battleshipCoefficient',
                   Cruiser='cruiserCoefficient', Destroyer='destroyerCoefficient',
                   Submarine='submarineCoefficient')


_ROOT_MODULES = frozenset(mid for ship in SHIPS.itervalues()
                          for mid,part in ship['modules'].iteritems() if not part['prev'])


def _fitted_system(sid, modules, slot, rows):
    """Fixed imports can renumber the unit while retaining the original hull profile."""
    mid = str(modules.get(slot))
    if mid in rows:
        return rows[mid]
    if not rows or slot not in modules or str(sid) not in PACKAGE.get('port',{}):
        return {}
    # Never substitute another upgrade in a researchable branch, or a
    # module from another hull. Require a single unambiguous stock profile.
    # Imported research options share their predecessor's physical mounts.
    overlay = NATIVE_RESEARCH.get(sid,{}).get('upgrades',{})
    units = [k for k,m in SHIPS[sid]['modules'].iteritems() if m['type']==slot and k not in overlay]
    if units != [mid]:
        return {}
    roots = _ROOT_MODULES.intersection(rows)
    return rows[next(iter(roots))] if len(roots)==1 else {}


def compact_crew(sid, crew):
    effectiveness, learned, params = 1., 0, 0
    if crew:
        params = crew[1]
        for skill in crew[5]:
            if 1 <= skill <= 64:
                learned |= 1 << (skill-1)
        if SHIPS[sid]['group'] in ('start','upgradeable') and (crew[6]!=sid or crew[8]>crew[9]):
            effectiveness = .5
    return dict(effectiveness=effectiveness, learnedSkills=learned, paramsId=params)


def resolve(profile):
    mask = profile['learnedSkills']
    if not mask:
        return {}
    overrides = DATA['overrides'].get(str(profile['paramsId']), {})
    factor = profile['effectiveness']
    skills = {}
    for key, base in DATA['default'].iteritems():
        skill = int(key)
        if not mask & (1 << (skill-1)):
            continue
        row = overrides.get(key, base)
        if factor < 1. and row['turnOffOnRetraining']:
            continue
        active = {}
        for field, value in row.iteritems():
            if field in ('isEpic','turnOffOnRetraining'):
                continue
            # Coefficients scale the departure from one. Flat bonuses scale
            # the departure from zero. Do not round fractional tier bonuses.
            neutral = 1. if 'Coefficient' in field or field.endswith('Coef') else 0.
            if field in ('atbaIdealRadiusHi','atbaIdealRadiusLo','burnTimePenalty'):
                neutral = 1.
            if field == 'fightersEfficiencyCoefficient':
                neutral = 0.
            value = arena_balance.skill(field,value)
            active[field] = value if factor == 1. else neutral+(value-neutral)*factor
        if profile['paramsId'] in arena_balance.KONGO_CREWS+(4283606736,):
            if skill == 5:
                active.update(reloadCoefficient=1.-.4*factor, controlDuration=1.+.35*factor)
            elif skill == 17:
                active.update(additionalConsumables=3*factor, hieiCooldown=1.-.3*factor)
        special = arena_balance.CAPTAIN_BONUSES.get(profile['paramsId'],{}).get(skill,{})
        for field,value in special.items():
            neutral = 0. if field in ('fighter','diveBomber','torpedoBomber','timeStep','additionalConsumables','torpedoSpeedBonus','bigGunBonus','smallGunBonus') else 1.
            active[field] = neutral+(value-neutral)*factor if factor!=1. else value
        skills[skill] = active
    return skills


def visibility_factor(skills, species):
    return skills.get(12,{}).get(_VISIBILITY.get(species),1.)


def reload_bonus(skills, hp, maximum):
    # CrewModifiers.getLastChanceReloadCoefficient runs on the client at
    # the beginning of a reload. Never multiply the wire modifier by it.
    value = skills.get(23)
    if value and maximum:
        missing = max(0.,1.-hp/float(maximum))
        return max(0.,1.-missing*value['timeStep']/value['hpStep'])
    return 1.


def flood_probability(skills, item, catalog, factors):
    base = catalog['floodProjectiles'].get(str(item),0.)
    if not base:
        return 0.
    # V2 signals add the departure from 1 to the attacker's chance. Apply
    # flooding resistance on the victim separately, as for unflagged hits.
    return max(0.,base*arena_balance.flood_factor(skills)+(factors.get('floodChanceFactor',1.)-1.))


def fire_probability(skills, item, catalog, factors=None):
    key = str(item)
    base = catalog['projectiles'].get(key,0.)
    if not base or (not skills and not factors):
        return base
    ammo = catalog['shells'].get(key)
    if not ammo and key not in catalog['bombs']:
        return base
    chance = base+skills.get(8,{}).get('probabilityBonus',0.)
    if ammo and ammo['ammoType']=='HE':
        size = 'Small' if ammo['bulletDiametr']<=.139 else 'Big'
        if 33 in skills:
            chance += skills[33]['chanceToSetOnFireBonus'+size]
        if factors:
            chance += factors.get('burnChanceFactor'+size,1.)-1.
    return max(0.,chance)


def _battery(gun, skills, small):
    if small:
        gun['distance'] *= skills.get(9,{}).get('smallGunRangeCoefficient',1.)
        field = 'reloadFactor' if 'mainSlots' in gun else 'delay'
        gun[field] *= skills.get(1,{}).get('smallGunReloadCoefficient',1.)
    if 33 in skills:
        gun['heFactor'] = skills[33]['thresholdPenetrationCoefficient'+('Small' if small else 'Big')]


def configure(ship, modules, skills):
    """Update battle-owned copies only. Item and skill effects multiply once."""
    sid = ship['sid']
    tier = SHIPS[sid]['level']
    hull = DATA['hulls']['%s/%s' % (sid,modules['_Hull'])]
    primary = _fitted_system(sid,modules,'_Artillery',hull['guns'])
    tubes = hull['tubes'].get(str(modules.get('_Torpedoes')), {})
    if not tubes and ship['tubes'] and ship['tubes'].get('imported'):
        profile = _fitted_system(sid,modules,'_Torpedoes',hull['tubes'])
        if len(profile.get('locations',())) == ship['tubes']['count']:
            tubes = profile
    ship['skills'] = skills
    ship['systems'] = dict(engine=_fitted_system(sid,modules,'_Engine',hull['engine']),
                           rudder=hull['rudder'], guns=primary.get('locations',()),
                           tubes=tubes.get('locations',()))
    if sid == 3552523984 or sid in arena_balance.KONGO:
        import copy
        parts = ship['systems'] = copy.deepcopy(ship['systems'])
        for part in list(parts['guns'])+[parts['rudder'],parts['engine'].get('location')]:
            if part:
                part['hp'] *= 1.5
    if sid in arena_balance.MYOKO:
        ship['systems']['guns'] = [dict(g,armorMM=295. if sid==arena_balance.MYOKO_LEAD else 275.) for g in ship['systems']['guns']]
    if sid in (arena_balance.YAMATO,arena_balance.MUSASHI):
        # The battle module uses one threshold per turret. Use its weakest reinforced face.
        ship['systems']['guns'] = [dict(g,armorMM=285.) for g in ship['systems']['guns']]
    if sid in arena_balance.ARP_CRUISERS:
        ship['systems']['guns'] = [dict(g,armorMM=320.) for g in ship['systems']['guns']]
    main = ship.get('guns') or {}
    if main.get('moduleStats'):
        # Hit boxes belong to the local mesh. Never invent missing geometry.
        ship['systems']['guns'] = [dict(loc, **params) if loc else loc for loc,params in
                                   zip(ship['systems']['guns'], main['moduleStats'])]
    if not skills:
        return ship
    ship['hp'] += int(skills.get(25,{}).get('healthPerLevel',0)*tier)
    guns = ship['guns']
    if guns and 'small' in primary:
        small = guns.get('small', primary['small'])
        _battery(guns,skills,small)
        if 3 in skills:
            bonus = skills[3]['smallGunBonus' if small else 'bigGunBonus']
            guns['mainSlots'] = [slot[:3]+[slot[3]+bonus]+slot[4:] for slot in guns['mainSlots']]
    if ship['tubes']:
        bank = ship['tubes']
        bank['reloadFactor'] *= skills.get(4,{}).get('launcherCoefficient',1.)
        if 24 in skills:
            bonus = skills[24]
            bank['ammo'] = [[item,speed+bonus['torpedoSpeedBonus'],limit*bonus['torpedoRangeCoefficient'],arming]
                            for item,speed,limit,arming in bank['ammo']]
        expert = skills.get(4,{})
        if 'torpDamage' in expert:
            if sid==arena_balance.TAKAO and expert['torpVisibility']==.8:
                bank['ammo'] = [[arena_balance.STEALTH_TORP]+list(row[1:]) for row in bank['ammo']]
            bank['launchers'] = [dict(g,yawSpeed=g['yawSpeed']*expert['torpTraverse'],
                ammo=dict(g['ammo'],id=bank['ammo'][0][0],speed=bank['ammo'][0][1],
                          range=bank['ammo'][0][2],damage=int(round(g['ammo']['damage']*expert['torpDamage']))))
                for g in bank['launchers']]
    for i,gun in enumerate(ship['secondaries']):
        _battery(gun,skills,gun['small'] if 'small' in gun else hull['secondary'][i])
        if 'secondarySpread' in skills.get(9,{}):
            gun['radiusFactor'] *= skills[9]['secondarySpread']
            gun['sigmaFactor'] = gun.get('sigmaFactor',1.)*skills[9]['secondarySigma']
        if 26 in skills:
            gun['radiusFactor'] *= skills[26]['atbaIdealRadiusHi' if tier>=7 else 'atbaIdealRadiusLo']
    strength = skills.get(1,{}).get('airDefenceEfficiencyCoefficient',1.)
    reach = skills.get(9,{}).get('airDefenceRangeCoefficient',1.)
    eligible = primary.get('aa',[])+hull['aa']
    ship['auras'] = [radius*reach for radius in ship['auras']]
    for i,zone in enumerate(ship['aa']):
        zone['strength'] *= strength
        zone['range'] *= reach
        if 27 in skills:
            large = zone['large'] if 'large' in zone else eligible[i]
            zone['manual'] = 1.+large*(skills[27]['airDefenceSelectedTargetCoefficient']-1.)
    detect = skills.get(7,{}).get('rangeCoefficient',1.)
    ship['vision'] = (ship['vision'][0]*detect,ship['vision'][1])
    repair = skills.get(2,{}).get('critTimeCoefficient',1.)
    for node in ship['fire']:
        node[0] *= skills.get(14,{}).get('probabilityCoefficient',1.)
        node[2] *= repair
    if len(ship['flood'])==3:
        ship['flood'][2] *= repair
    for kind,spec in ship['consumables'].items():
        item = ship['consumables'][kind] = dict(spec)
        if spec['numConsumables']>0:
            item['numConsumables'] += int(skills.get(17,{}).get('additionalConsumables',0))
        item['reloadTime'] *= skills.get(13,{}).get('reloadCoefficient',1.)
        item['reloadTime'] *= skills.get(17,{}).get('hieiCooldown',1.)
        if spec['consumableType']=='crashCrew':
            item['reloadTime'] *= skills.get(5,{}).get('reloadCoefficient',1.)
            item['workTime'] *= skills.get(5,{}).get('controlDuration',1.)
        elif spec['consumableType']=='smokeGenerator':
            item['radius'] *= skills.get(30,{}).get('radiusCoefficient',1.)
        elif spec['consumableType']=='sonar':
            item['distTorpedo'] *= detect
    return ship
