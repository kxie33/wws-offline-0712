"""Assemble standalone local ships from the installed catalog, once at startup."""
from copy import deepcopy
from refit_plans import (REFIT_PLANS, refit_gold, refit_unit, SAN_JUAN,
                         SAN_JUAN_ROUNDS, SAN_JUAN_RATE, SAN_JUAN_REACH, san_juan_round)


def register(ships):
    # Stock installations without the optional surface ship pack cannot
    # supply Vermont. The client loader uses the same prerequisite.
    if 4179572720 not in ships:
        return {}
    used = set(ships)
    used.update(int(k) for ship in ships.values() for k in ship['modules'])
    indices = {ship['index'] for ship in ships.values()}
    for sid, plan in REFIT_PLANS.items():
        base = ships[plan['base']]
        if sid in used or plan['code'] in indices or base['index'][:4] != plan['code'][:4]:
            raise ValueError('Unexpected refit ID or class '+plan['code'])
        used.add(sid)
        indices.add(plan['code'])
        units = {}
        for part in base['modules'].values():
            if not part['prev']:
                mid, _, name = refit_unit(plan, part['type'])
                if mid in used:
                    raise ValueError('Refit unit ID collision '+name)
                used.add(mid)
                units[str(mid)] = dict(part, name=name, nextShips=[], costCR=0, costXP=0)
        abilities = deepcopy(base['abilities'])
        for dest, (source, slot, count) in plan['slots'].items():
            abilities[dest] = ships[source]['abilities'][slot][:count]
            if len(abilities[dest]) != count:
                raise ValueError('Incomplete refit consumables '+plan['code'])
        ship = dict(deepcopy(base), name=plan['name'], index=plan['code'], group='special',
                    costCR=0, costXP=0, costGold=refit_gold(plan), refitBase=plan['base'],
                    modules=units, abilities=abilities, permoflages=base['permoflages'][:1])
        ship.pop('shopGold', None)
        ships[sid] = ship
    return REFIT_PLANS


def _main(receiver, donor):
    # Keep the hull's turret pivots and firing arcs. Use the new mounts'
    # barrels, traverse, projectile IDs, ballistics and dispersion.
    n = receiver['count']
    slots = donor['mainSlots']
    guns = dict(donor, count=n,
                mainSlots=[row[:3]+[slots[i % len(slots)][3]]+row[4:]
                           for i,row in enumerate(receiver['mainSlots'])])
    for field in ('mountBarrels','dispersion','moduleStats'):
        if field in donor:
            rows = donor[field]
            guns[field] = [rows[i % len(rows)] for i in range(n)]
    for field in ('auras','aa'):
        guns[field] = receiver.get(field, [])
    return guns


def _torpedoes(receiver, donor):
    # Both conversions have the same launcher and tube counts. Retain
    # the deck's closed sectors and the grouping of port/starboard banks.
    if (receiver['count'],receiver['barrels']) != (donor['count'],donor['barrels']):
        raise ValueError('Incompatible refit torpedo layout')
    launchers = [dict(new, sector=old['sector'], closed=old['closed'])
                 for old,new in zip(receiver['launchers'],donor['launchers'])]
    return dict(donor, launchers=launchers)


def _san_juan(catalog, stats):
    # Use the fitted main battery, including per-ship shell overrides. Give
    # the fire, flood, sight and AI lookups the same IDs used by the client.
    guns = stats['guns'] = deepcopy(stats['guns'])
    guns['distance'] *= SAN_JUAN_REACH
    guns['delay'] /= SAN_JUAN_RATE
    source = guns.get('shellOverrides', {})
    guns['shellOverrides'] = {}
    for row in guns['ammo']:
        old = str(row[0])
        key = SAN_JUAN_ROUNDS[row[0]][0]
        current = source.get(old) or catalog['shells'][old]
        shell = dict(current, fireKey=str(key), **san_juan_round(current))
        catalog['shells'][str(key)] = guns['shellOverrides'][str(key)] = shell
        catalog['projectiles'][str(key)] = shell.get('burnProb', 0.)
        row[:2] = [key, shell['bulletSpeed']]

    tubes = stats['tubes'] = deepcopy(stats['tubes'])
    row, = tubes['ammo']
    old = row[0]
    key = SAN_JUAN_ROUNDS[old][0]
    changes = san_juan_round(dict(ammoType='torpedo', speed=row[1]))
    row[:3] = [key, changes['speed'], changes['maxDist']]
    for mount in tubes['launchers']:
        mount['ammo'].update(id=key, speed=row[1], range=row[2])
    for table in ('torpedoDepth', 'torpedoVisibility', 'floodProjectiles'):
        catalog[table][str(key)] = catalog[table][str(old)]


def prepare(arena, profiles):
    """Register fitted stock tables before the first battle or AI selection."""
    import arena_effects as effects
    import arena_skills
    from arena_duel import SINGLE_SLOTS
    import import_stats
    import main_battery
    import port_ships
    import ship_extensions
    catalog = effects.CATALOG
    ships = port_ships.SHIPS
    systems = arena_skills.DATA['hulls']

    def stock(sid):
        return port_ships._stock(ships[sid])

    def primary(sid):
        units = stock(sid)
        guns = effects.loadout(sid, units)['guns']
        return main_battery.fit(effects.MAIN_BATTERY, guns, sid, units['_Hull'], units['_Artillery'])

    def hull_systems(sid):
        return systems['%s/%s' % (sid, stock(sid)['_Hull'])]

    for sid,plan in port_ships.REFITS.items():
        base = plan['base']
        before, after = stock(base), stock(sid)
        src, dst = str(base), str(sid)
        old, new = str(before['_Hull']), str(after['_Hull'])
        stats = effects.loadout(base, before)
        stats['guns'] = primary(base)
        profile = profiles.get(base)
        hp,motion = import_stats.fit(profile, before, stats, arena['health'][src][old],
                                     arena['motion'][src][old])
        if plan['speed']:
            motion = [plan['speed']]+list(motion[1:])
        arena['health'][dst] = {new:hp}
        arena['motion'][dst] = {new:motion}
        for table in (ship_extensions.BATTLE_BATTERIES, ship_extensions.BATTLE_AIR_SLOTS):
            if base in table:
                table[sid] = table[base]

        model = deepcopy(hull_systems(base))
        for field, kind in (('engine','_Engine'), ('guns','_Artillery'), ('tubes','_Torpedoes')):
            if kind in before:
                model[field] = {str(after[kind]):arena_skills._fitted_system(base,before,kind,model[field])}
        systems[dst+'/'+new] = model
        if plan['code'] == SAN_JUAN:
            _san_juan(catalog, stats)
        guns = stats['guns']
        if plan['main']:
            donor = plan['main']
            guns = _main(guns,primary(donor))
            small = hull_systems(donor)['guns'][str(stock(donor)['_Artillery'])]['small']
            guns['small'] = small
        control = guns.get('fireControl',{}).get(str(stock(plan['main'] or base)['_Suo']),(1.,1.))
        guns = dict(guns,fireControl={str(after['_Suo']):control})
        banks = {str(after['_Artillery']):guns}
        if stats['tubes']:
            donor = plan['tubes']
            bank = stats['tubes']
            if donor:
                bank = _torpedoes(bank,effects.loadout(donor,stock(donor))['tubes'])
            # useOneShot belongs to the hull's launcher controls, even when
            # the mounts come from a different ship.
            if ships[base]['index'] in SINGLE_SLOTS:
                bank = dict(bank, single=True)
            banks[str(after['_Torpedoes'])] = bank
        catalog['ships'][dst] = {new:banks}
        if plan['secondary']:
            donor = plan['secondary']
            bank = effects.loadout(donor,stock(donor))['secondaries'][0]
            # Yamato keeps its two triple 155 mm mounts. All mounts share
            # the converted battery's range in the native client.
            stats['secondaries'] = [
                dict(bank, visualSlot=g['visualSlot'], small=hull_systems(donor)['secondary'][0])
                if g['barrels']==2 else dict(g,distance=bank['distance'])
                for g in stats['secondaries']]
        for field,key in (('secondaries','secondaries'), ('visibility','visibility'),
                          ('armor','armor'), ('fires','fire'), ('floods','flood')):
            catalog[field][dst] = {new:stats[key]}
        catalog['defenses'][dst] = {new:stats['auras'][len(guns.get('auras',[])):]}
        catalog['antiAir'][dst] = {new:stats['aa'][len(guns.get('aa',[])):]}
        abilities = {}
        for slot,choices in enumerate(ships[sid]['abilities']):
            source = plan['slots'][slot][0] if slot in plan['slots'] else base
            for key in choices:
                spec = catalog['abilities'][str(source)][str(key)]
                abilities[str(key)] = import_stats.abilities(profiles.get(source), {0:spec})[0]
        catalog['abilities'][dst] = abilities
        if old in catalog['catapults'].get(src,{}):
            catalog['catapults'][dst] = {new:catalog['catapults'][src][old]}
