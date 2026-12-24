"""Read equipped items and commanders for the 1219756 battle configuration."""
from collections import defaultdict
import struct

from arena_effects import CATALOG
import arena_skills
import arena_balance
from port_items import ITEMS, modernization_slots, modernization_allowed
from port_ships import SHIPS, _installed
from ship_extensions import BATTLE_UNITS


# Fill omissions in the compact 1219756 catalog. Keep the magazine factors
# as fitting data only. Equipping a flag never enables a detonation rule.
_SIGNALS = {
    4288507824: dict(collisionDamageApply=1.5, collisionDamageNerf=.8),  # Hotel Yankee
    4287459248: dict(regenerationHPSpeed=1.2),                         # India Delta
    4280119216: dict(abilReloadTimeFactor=.95),                        # November Foxtrot
    4278022064: dict(AAAura=1.1, AAPassiveAura=1.1),                  # November Echo Setteseven
    4276973488: dict(burnChanceFactorBig=1.01, burnChanceFactorSmall=1.005,
                     floodChanceFactor=1.04),                         # Victor Lima
    4275924912: dict(burnChanceFactorBig=1.01, burnChanceFactorSmall=1.005,
                     PMDetonationProb=1.05),                          # India X-Ray
    4274876336: dict(floodChanceFactor=1.15, PMDetonationProb=1.05),   # Juliet Whiskey Unaone
    4284313520: dict(PMDetonationProb=0.),                             # Juliet Charlie
}


# ShipConfig 56/36-37 uses the order of UNIT_TYPE_NAMES (m95445475, filter
# ITEM_TYPE_NAMES by the suffix 'Unit'), mapped to Defaults.ucType.
_TYPES = ('_Hull', '_Artillery', '_Torpedoes', '_Suo', '_Engine',
          '_FlightControl', '_Fighter', '_TorpedoBomber', '_DiveBomber')
_FINISHES = ('Camouflage', 'Permoflage', 'Skin')
_WORK_TIME = {'smokeGenerator':'smokeGeneratorWorkTime', 'sonar':'sonarSearchWorkTime',
              'rls':'rlsSearchWorkTime', 'scout':'scoutWorkTime','crashCrew':'crashCrewWorkTime',
              'speedBoosters':'speedBoosterWorkTime','airDefenseDisp':'airDefenseDispWorkTime'}


def _require(condition):
    if not condition:
        raise ValueError('Invalid 1219756 dock fitting')


def _kind(key):
    _require(key in ITEMS)
    return ITEMS[key]['kind']


def _counted(out, ids):
    out.append(len(ids))
    out.extend(ids)


def _fitting_modifiers(ship_data):
    modernizations, exterior, _, ensigns = ship_data[3]
    factors = defaultdict(lambda: 1.)
    # Native ShipConfig.getModernizations aggregates fitted upgrades,
    # then equipped exteriors and ensigns. Saved colors and purchase masks
    # do not modify the ship.
    for slots in (modernizations, exterior[0], ensigns):
        for key in slots:
            if slots is modernizations and key in arena_balance.ARP_MODS:
                for name, value in arena_balance.ARP_MODS[key][-1].items():
                    factors[name] *= value
                continue
            if slots is modernizations and (key in arena_balance.XI_MODS or key in arena_balance.UNIQUE_MODS):
                spec = arena_balance.XI_MODS.get(key) or arena_balance.UNIQUE_MODS[key]
                for name,value in spec[4].items():
                    factors[name] *= value
                continue
            values = CATALOG['fittingModifiers'].get(str(key), {})
            if slots is exterior[0] and key in _SIGNALS:
                # AAAura is already present in the original catalog.
                values = dict(_SIGNALS[key],**values)
            if slots is modernizations and key and ITEMS.get(key,{}).get('kind')=='Modernization':
                code = ITEMS[key]['name'][:6]
                combined = dict(arena_balance.EXTRA.get(code, {}))
                combined.update(values)
                for name,value in combined.items():
                    factors[name] *= arena_balance.upgrade(name,value,code)
            else:
                for name,value in values.items():
                    factors[name] *= value
    return factors


def apply_fitting(stats, modules, ship_data, motion):
    """Build battle-owned copies. Fitted bonuses never leak to another ship."""
    f = _fitting_modifiers(ship_data)
    stats['componentFactors'] = dict(f)
    guns = stats['guns']
    if guns:
        reach,sigma = guns.get('fireControl',{}).get(str(modules.get('_Suo')),(1.,1.))
        stats['guns'] = dict(guns, distance=guns['distance']*reach*f['GMMaxDist'],
                             sigmaFactor=sigma, radiusFactor=f['GMIdealRadius'],
                             reloadFactor=f['GMShotDelay'])
        if f['xiAPDamage']!=1.:
            stats['guns']['apDamageFactor']=f['xiAPDamage']
        if f['GMRotationSpeed']!=1. and 'mainSlots' in guns:
            stats['guns']['mainSlots'] = [slot[:3]+[slot[3]*f['GMRotationSpeed']]+slot[4:]
                                          for slot in guns['mainSlots']]
    if stats['tubes']:
        stats['tubes'] = dict(stats['tubes'],reloadFactor=f['GTShotDelay'])
        if f['xiTorpedoSpeed']!=1.:
            stats['tubes']['ammo'] = [[key,speed*f['xiTorpedoSpeed'],reach,arming]
                                     for key,speed,reach,arming in stats['tubes']['ammo']]
            stats['tubes']['launchers'] = [
                dict(g,ammo=dict(g['ammo'],speed=g['ammo']['speed']*f['xiTorpedoSpeed']))
                for g in stats['tubes']['launchers']]
        if arena_balance.TAKAO_LOOKOUT in ship_data[3][0]:
            stats['tubes']['launchers'] = [dict(g,arcs=[a*.8 for a in g['arcs']])
                                          for g in stats['tubes']['launchers']]
        if f['GTRotationSpeed']!=1. and 'launchers' in stats['tubes']:
            stats['tubes']['launchers'] = [dict(g,yawSpeed=g['yawSpeed']*f['GTRotationSpeed'])
                                           for g in stats['tubes']['launchers']]
    stats['secondaries'] = [dict(g, distance=g['distance']*f['GSMaxDist'],
                                 radiusFactor=f['GSIdealRadius'],delay=g['delay']*f['GSShotDelay'])
                            for g in stats['secondaries']]
    stats['targetShift'] = f['shootShift']
    stats['auras'] = [radius*f['AAMaxDist'] for radius in stats['auras']]
    stats['aa'] = [dict(zone,range=zone['range']*f['AAMaxDist'],strength=zone['strength']*f['AAAura'])
                   for zone in stats['aa']]
    stats['fire'] = [[node[0]*f['burnProb'],node[1],node[2]*f['burnTime']] for node in stats['fire']]
    flood = list(stats['flood'])
    if len(flood)==3:
        flood[0] *= f['floodProb']
        flood[2] *= f['floodTime']
        stats['flood'] = flood
    stats['acceleration'] = (f['engineForwardUpTime'],f['engineBackwardUpTime'])
    stats['vision'] = (f['visionTorpedoCoeff'],f['visionXRayShipCoeff'])
    return [motion[0]*f['speedCoef'],motion[1],motion[2]*f['SGRudderTime']]


def concealment(sid, ship_data, visibility, crew=None, profile=None, skills=None):
    """Return fitted concealment and the native compact commander fields."""
    if profile is None:
        profile = arena_skills.compact_crew(sid,crew)
    if skills is None:
        skills = arena_skills.resolve(profile)
    crew_factor = arena_skills.visibility_factor(skills, SHIPS[sid]['species'])
    factors = _fitting_modifiers(ship_data)
    result = dict(visibility)
    result['ship'] *= factors['visibilityDistCoeff']*factors['visibilityFactor']*crew_factor
    result['plane'] *= factors['visibilityDistCoeff']*factors['visibilityFactorByPlane']*crew_factor
    return result,profile


def sensor_consumables(ship_data, fitted):
    """Apply the installed timing modifiers to already selected consumables."""
    factors = _fitting_modifiers(ship_data)
    results = dict(fitted)
    for kind,spec in fitted.items():
        consumable = spec['consumableType']
        factor = factors['xiWorkTime'] * factors.get(_WORK_TIME.get(consumable),1.)
        if consumable=='regenCrew':
            factor *= factors['xiRepairTime']
        updated = dict(spec)
        if spec.get('numConsumables',0)>0:
            for key in ship_data[3][0]:
                delta=arena_balance.UNIQUE_CHARGES.get(key,{})
                updated['numConsumables']=max(1,updated['numConsumables']+delta.get(consumable,delta.get('*',0)))
        if consumable=='speedBoosters' and factors['xiBoostBonus']!=1.:
            updated['boostCoeff']+=factors['xiBoostBonus']-1.
        if consumable in _WORK_TIME or (factor!=1. and spec.get('workTime',0)>0):
            updated['workTime'] = spec['workTime']*factor
            if consumable == 'smokeGenerator':
                updated['lifeTime'] *= factors['smokeGeneratorLifeTime']
        if spec.get('reloadTime',0)>0:
            updated['reloadTime'] *= factors['abilReloadTimeFactor']
            if consumable=='sonar':
                updated['reloadTime'] *= factors['xiSonarReload']
        if spec.get('regenerationHPSpeed',0)>0:
            updated['regenerationHPSpeed'] *= factors['regenerationHPSpeed']
        results[kind] = updated
    return results


def compact(sid, ship_data):
    """Return the inner raw BLOB. ArenaCodec adds the length and outer shipId."""
    _require(sid in SHIPS)
    ship = SHIPS[sid]
    owned, xp, packed, systems = ship_data
    _require(owned and isinstance(packed, str))
    fitted = _installed(ship, packed)
    _require(set(fitted).issubset(_TYPES))
    # Only the outgoing ShipConfig uses the client's replacement module IDs.
    # Inventory, combat stats and saved fittings still use the server IDs.
    units = BATTLE_UNITS.get(sid, fitted)
    words = [len(_TYPES)] + [units.get(kind, 0) for kind in _TYPES]

    # m61dc8260 33/1, 33/7-9: four ordered systems. For preallocated
    # systems 15/17 reads a prefix of existing slots. Preserve explicit
    # holes and let the client's own defaults fill unsaved trailing slots.
    mods, exterior, abilities, ensigns = systems
    count = modernization_slots(ship)
    _require(len(mods) <= count)
    for i, key in enumerate(mods):
        if key == 0:
            continue
        if count == 8 or key in arena_balance.ARP_MODS or key in arena_balance.UNIQUE_MODS:
            _require(key not in mods[:i] and modernization_allowed(ship, i, key))
        else:
            _require(_kind(key) == 'Modernization' and ITEMS[key]['slot'] == i)
    _counted(words, mods)

    # 23/7-8: dynamically allocated signals and finish, then the entire
    # colour map. An unequipped finish can still have a saved preference.
    ids, mask, pairs = exterior
    _require(len(set(ids)) == len(ids))
    flags = 0
    for key in ids:
        kind = _kind(key)
        _require(kind in _FINISHES or kind == 'Flags')
        if kind == 'Flags':
            flags += 1
        elif kind != 'Camouflage':
            _require(key in ship['permoflages'])
    _require(flags <= ship['maxEquippedFlags'] and len(ids) - flags <= 1)
    _counted(words, ids)
    words.append(mask)
    colors = dict(pairs)
    words.append(len(colors))
    for key, color in sorted(colors.items()):
        _require(_kind(key) in _FINISHES and color in (0, 1))
        words.extend((key, color))

    ids, mask = abilities
    if sid in (arena_balance.YAMATO,arena_balance.MUSASHI):
        from port_ships import yamato_abilities
        ids = yamato_abilities(ids)
    from port_ships import ARP_FIGHTERS, HIEI_RADAR
    if sid==arena_balance.MAYA and len(ids)>1 and ids[1]==4290944944:
        ids = list(ids)
        ids[1] = arena_balance.MAYA_DEFENSE
    if sid in ARP_FIGHTERS and len(ids)>3 and ids[3] in (4291993520,4283604912):
        ids=list(ids)
        ids[3]=ship['abilities'][3][int(ids[3]==4283604912)]
    if len(ids)>2 and ids[2] in ARP_FIGHTERS.get(sid,()):
        ids = list(ids)
        ids[2] = HIEI_RADAR
    if sid == 3552523984 and len(ids)>1 and ids[1] in (4291993520,4283604912):
        # Legacy fitted repairs can also arrive from a cached pre-migration row.
        ids = list(ids)
        ids[1] = ship['abilities'][1][int(ids[1]==4283604912)]
    width = sum(bool(options) for options in ship['abilities'])
    _require(len(ids) <= width)
    for i, key in enumerate(ids):
        _require(key == 0 or key in ship['abilities'][i])
    _counted(words, ids)
    words.append(mask)

    # 31/3-4: ensigns have a count but no purchase mask.
    _require(all(_kind(key) == 'Ensign' for key in ensigns))
    _counted(words, ensigns)
    _require(all(type(n) in (int, long) and 0 <= n <= 0xffffffff for n in words))
    return struct.pack('<%dI' % len(words), *words)
