"""Ship-specific numeric profiles for the optional imported fleet (Python 2.7)."""
import json
import os
import import_armor


def load(catalog, ships, excluded):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'import-stats.json')
    if not os.path.isfile(path):
        return {}
    with open(path, 'rb') as stream:
        data = json.load(stream)
    if data.get('schema') != 1:
        raise ValueError('Unsupported ship profile version')
    profiles = {}
    for key, profile in data['ships'].items():
        sid = int(key)
        if sid in excluded or sid not in ships or ships[sid]['name'] != profile['name']:
            raise ValueError('Incompatible imported ship ' + key)
        for hull, body in profile['hulls'].items():
            if body['health'] <= 0 or min(body['motion']) <= 0:
                raise ValueError('Invalid imported hull ' + hull)
            for guns in body['guns'].values():
                if (not 0 < guns['count'] <= 32 or guns['delay'] <= 0 or guns['distance'] <= 0
                        or any(len(guns[field]) != guns['count']
                               for field in ('mainSlots', 'mountBarrels', 'dispersion'))):
                    raise ValueError('Invalid imported battery ' + hull)
            for i, bank in enumerate(body.get('secondary', [])):
                shell = bank['shellOverrides'][str(bank['ammo'][0][0])]
                status = 'secondary:%s/%s/%d' % (key, hull, i)
                shell['fireKey'] = status
                catalog['shells'][status] = shell
                catalog['projectiles'][status] = shell.get('burnProb', 0.)
        profiles[sid] = profile
    import_armor.bind(profiles, data.get('build'))
    return profiles


def tubes(original, patch):
    if not patch:
        return original
    # A hull upgrade can switch hardpoints, tube counts and even ammunition
    # without changing the installed torpedo module ID.
    if 'bank' in patch:
        bank = patch['bank']
        if (not original or bank['count'] != len(bank['launchers']) or
                not 0 < bank['count'] <= 32 or bank['ammo'] != patch['ammo'] or
                any(not 0 < m['barrels'] <= 32 for m in bank['launchers'])):
            raise ValueError('Invalid fitted torpedo bank')
        original = bank
    if (not original or [a[0] for a in original['ammo']] != [a[0] for a in patch['ammo']]
            or len(original['launchers']) != len(patch['speeds'])):
        raise ValueError('Incompatible imported torpedo bank')
    item, speed, reach, arming = patch['ammo'][0]
    ammo = dict(id=item, speed=speed, range=reach, arming=arming, damage=patch['power'][0])
    launchers = [dict(launcher, delay=delay, yawSpeed=rotation, arcs=arcs, ammo=ammo)
                 for launcher, (delay, rotation, arcs) in zip(original['launchers'], patch['speeds'])]
    updated = dict(original, ammo=patch['ammo'], launchers=launchers,
                   delay=launchers[0]['delay'], projectileStats=patch['meta'])
    if 'ammoPower' in original:
        updated['ammoPower'] = patch['power']
    return updated


def fit(profile, modules, stats, hp, motion):
    """Apply base values before all fitting bonuses, preserving client IDs."""
    if not profile:
        return hp, motion
    hull = profile['hulls'].get(str(modules['_Hull']))
    if not hull:
        return hp, motion
    guns = hull['guns'].get(str(modules.get('_Artillery')))
    if guns:
        stats['guns'] = dict(stats['guns'], fireControl=profile['control'], **guns)
    stats['tubes'] = tubes(stats['tubes'], hull['tubes'].get(str(modules.get('_Torpedoes'))))
    stats['visibility'] = dict(stats['visibility'], **hull['visibility'])
    if len(hull['fire']) == len(stats['fire']):
        stats['fire'] = hull['fire']
    if 'flood' in hull:
        stats['flood'] = hull['flood']
    if 'secondary' in hull:
        stats['secondaries'] = hull['secondary']
    if 'aa' in hull:
        stats['aa'] = hull['aa']
        # Keep the native target array width independent of the damage zones.
        ranges = [z['range'] for z in stats['aa']]
        stats['auras'] = [max(ranges or [0.])] * len(stats['auras'])
    armor = stats.get('armor')
    if armor:
        sections = armor['sections']
        parts = {k: dict(v, **hull['parts'].get(k, {})) for k, v in sections['parts'].items()}
        stats['armor'] = dict(armor, plates=hull.get('plates', armor['plates']),
                              sections=dict(sections, apLimit=hull['apLimit'], parts=parts))
        stats['armor'] = import_armor.fit(hull.get('armorProfile'), stats['armor'])
    return hull['health'], hull['motion']


def abilities(profile, selected):
    if not profile:
        return selected
    # Don't invent an activation slot for an ability the old client lacks.
    return {kind: dict(spec, **profile['abilities'].get(spec['consumableType'], {}))
            for kind, spec in selected.items()}


def flood_catalog(catalog, bank, item):
    meta = (bank or {}).get('projectileStats', {}).get(str(item))
    if not meta:
        return catalog
    return {'floodProjectiles': {str(item): meta['floodProjectiles']}}
