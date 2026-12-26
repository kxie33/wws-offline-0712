"""Compare imported ships with a local modern client and stage per-ship combat profiles.

Run with Python 3 and the installed server, official directory, build and output
directory. The generated data and reports are local only. Never replace shared
projectile, ship or module IDs, hull meshes, account data or research prices.
"""
import argparse
import collections
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from arp_roster import params
from build_main_battery import FIELDS
from complete_import_torpedoes import CLIENT_PATH, ship_names

VISIBILITY = dict(ship='visibilityFactor', plane='visibilityFactorByPlane',
                  fireShip='visibilityCoefFire', firePlane='visibilityCoefFireByPlane',
                  gunPlane='visibilityCoefGKByPlane', smoke='visibilityFactorInSmoke',
                  gunSmoke='visibilityCoefGKInSmoke')
MOTION = ('maxSpeed', 'turningRadius', 'rudderTime')
SPREAD = ('idealRadius', 'minRadius', 'idealDistance', 'delim',
          'radiusOnZero', 'radiusOnDelim', 'radiusOnMax')
TIMING = ('numConsumables', 'workTime', 'reloadTime', 'regenerationHPSpeed', 'distShip',
          'distTorpedo', 'radius', 'lifeTime', 'startDelayTime', 'torpedoReloadTime',
          'boostCoeff', 'artilleryDistCoeff')


def select(obj, keys):
    return {k: getattr(obj, k) for k in keys}


def guns(part):
    return [(k, m) for k, m in sorted(vars(part).items()) if k.startswith('HP_') and getattr(m, 'ammoList', ())]


def dispersion(part, mount):
    return dict(select(mount, SPREAD), sigma=part.sigmaCount, taperDist=part.taperDist / 30.,
                normal=getattr(part, 'normalDistribution', True))


def resolve(ship, module, field, allowed=None):
    # Match the actual upgrade, then its position in the module chain.
    # Never use a modern module ID as a local inventory ID.
    units = [(name, u) for name, u in vars(ship.ShipUpgradeInfo).items()
             if getattr(u, 'ucType', '') == module['type'] and hasattr(u, 'components')]
    exact = [u for name, u in units if name == module['name']]
    same = [u for _, u in units if bool(u.prev) == bool(module.get('prev'))]
    for group in (exact, same, [u for _, u in units]):
        refs = {ref for u in group for ref in u.components.get(field, ())
                if allowed is None or ref in allowed}
        if len(refs) == 1:
            ref = refs.pop()
            return ref, next(u.components for u in group if ref in u.components.get(field, ()))
    return None, {}


@lru_cache(maxsize=None)
def nodes(model):
    # Use actual installed hardpoints, never the geometry of the template gun.
    result = {}
    for part in ('Bow', 'MidFront', 'MidBack', 'Stern'):
        path = model.with_name(model.stem + '_' + part + '_ports.visual')
        if not path.exists():
            continue
        for node in ET.parse(path).iter('node'):
            key = node.findtext('identifier') or ''
            if key.startswith('HP_'):
                x, _, z = map(float, node.findtext('transform/row2').split())
                side, _, forward = map(float, node.findtext('transform/row3').split())
                result[key] = [round(side, 5), round(forward, 5), round(math.degrees(math.atan2(x, z)), 4)]
    return result


def location(mount, field):
    hit = getattr(mount, field, None)
    return dict(hp=hit.maxHP, time=hit.autoRepairTime) if hit else {}


def main(part, local, layout, old_slots, report):
    mounts = guns(part)
    same = len(old_slots) == len(mounts)
    exact = all(k in layout and local.get(k, {}).get('$set', {}).get('numBarrels')
                for k, m in mounts)
    updates = dict(distance=part.maxDist / 30., delay=mounts[0][1].shotDelay,
                   small=mounts[0][1].barrelDiameter <= .139)
    if exact and any(local[k]['$set']['numBarrels'] != m.numBarrels for k, m in mounts):
        report.append('legacy barrel animation')
    if not exact and not same:
        raise ValueError('Unmatched main battery mount count: ' + mounts[0][0])
    slots = []
    for i, (k, mount) in enumerate(mounts):
        if exact:
            slots.append(layout[k] + [mount.rotationSpeed[0]] + list(mount.horizSector) + list(mount.deadZone))
        else:
            slots.append(old_slots[i][:3] + [mount.rotationSpeed[0]] + old_slots[i][4:])
    if not exact:
        report.append('legacy main positions')
    counts = [int(m.numBarrels) for _, m in mounts]
    updates.update(count=len(slots), mainSlots=slots, barrels=counts[0], mountBarrels=counts,
                   dispersion=[dispersion(part, m) for _, m in mounts],
                   moduleStats=[location(m, 'HitLocationArtillery') for _, m in mounts])
    return updates


def local_ref(components, ref, kind):
    if ref in components:
        return ref
    options = [k for k in components if kind in k]
    return options[0] if len(options) == 1 else None


def secondaries(ship, refs, components, layout, gp, records, classic, report):
    result = []
    for ref in refs:
        part = getattr(ship, ref)
        local = components.get(local_ref(components, ref, 'ATBA'), {}).get('$set', {})
        for key, gun in guns(part):
            mount = local.get(key, {}).get('$set', {})
            if key not in layout or not mount.get('ammoList') or mount.get('numBarrels') != gun.numBarrels:
                report.append('secondary layout retained')
                return None
            name = mount['ammoList'][0]
            item = records.get(name) or vars(classic[name])
            ammo = gp[gun.ammoList[0]]
            if ammo.ammoType not in ('HE', 'AP') or item['ammoType'] != ammo.ammoType:
                report.append('secondary ammo retained')
                return None
            shell = select(ammo, FIELDS)
            if ammo.ammoType == 'HE':
                shell.update(burnProb=ammo.burnProb, inclusiveHE=True)
            result.append(dict(count=1, barrels=int(gun.numBarrels), delay=gun.shotDelay,
                               distance=part.maxDist / 30., dispersion=[dispersion(part, gun)],
                               ammoTypes=[ammo.ammoType], ammo=[[item['id'], ammo.bulletSpeed, 0, 0]],
                               power=int(ammo.alphaDamage / 3.), small=gun.barrelDiameter <= .139,
                               shellOverrides={str(item['id']): shell},
                               visualSlot=layout[key] + list(gun.horizSector) + list(gun.deadZone)))
    if len(result) > 32:
        report.append('secondary slot limit')
        return None
    return result


def legacy_secondary(ship, refs, gp, original, slots):
    # A compatible inherited battery may have no standalone client edits.
    mounts = [(getattr(ship, ref), m) for ref in refs for _, m in guns(getattr(ship, ref))]
    if not slots or len(original) != len(mounts) or len(slots) != len(original):
        return None
    result = []
    for (part, gun), bank, slot in zip(mounts, original, slots):
        shell = gp[gun.ammoList[0]]
        if bank['barrels'] != gun.numBarrels or bank['ammoTypes'] != [shell.ammoType]:
            return None
        item = bank['ammo'][0][0]
        ammo = select(shell, FIELDS)
        if shell.ammoType == 'HE':
            ammo.update(burnProb=shell.burnProb, inclusiveHE=True)
        result.append(dict(bank, delay=gun.shotDelay, distance=part.maxDist / 30.,
                           dispersion=[dispersion(part, gun)], ammo=[[item, shell.bulletSpeed, 0, 0]],
                           power=int(shell.alphaDamage / 3.), small=gun.barrelDiameter <= .139,
                           shellOverrides={str(item): ammo}, visualSlot=slot))
    return result


def aa_zones(ship, refs):
    # The RTS simulation consumes the per-mount aura field, not modern flak
    # burst damage or an additional copy of the same guns for bubbles.
    zones = []
    for ref in refs:
        part = getattr(ship, ref)
        for key, zone in sorted(vars(part).items()):
            if not getattr(zone, 'guns', None) or 'Bubble' in key or not getattr(zone, 'maxDistance', 0):
                continue
            mounts = [getattr(part, k) for k in zone.guns]
            strength = sum(getattr(m, 'antiAirAuraStrength', 0.) for m in mounts)
            if strength > 0:
                zones.append(dict(range=zone.maxDistance / 30., strength=strength,
                                  defensive=bool(getattr(zone, 'enableBarrage', False)),
                                  large=any(getattr(m, 'barrelDiameter', 0.) >= .085 for m in mounts)))
    return zones


def consumables(ship, gp):
    found = collections.defaultdict(list)
    for slot in vars(ship.ShipAbilities).values():
        for key, variant in getattr(slot, 'abils', []):
            spec = getattr(gp[key], variant)
            values = dict(vars(getattr(spec, 'logic', spec)), **vars(spec))
            found[spec.consumableType].append({k: values[k] for k in TIMING if k in values
                                               and isinstance(values[k], (int, float))})
    return {k: v[0] for k, v in found.items() if len(v) == 1}


def torpedoes(part, old, gp, report):
    mounts = guns(part)
    if not mounts:
        return None
    same = len(mounts) == len(old['launchers'])
    if not same or any(m.numBarrels != g['barrels'] for (_, m), g in zip(mounts, old['launchers'])):
        report.append('torpedo layout retained')
    names = mounts[0][1].ammoList
    if len(names) > 1 and len(old['ammo']) == 1 and gp[names[0]].id == old['ammo'][0][0]:
        names = names[:1]
        report.append('extra torpedo alternative unavailable')
    if len(names) != len(old['ammo']) or not all(m.ammoList[:len(names)] == names for _, m in mounts):
        report.append('torpedo alternatives retained')
        return None
    items, power, meta = [], [], {}
    for name, row in zip(names, old['ammo']):
        obj = gp[name]
        if obj.ammoType not in ('torpedo', 'torpedo_deepwater', 'torpedo_alternative') or not getattr(obj, 'speed', 0):
            report.append('unsupported torpedo')
            return None
        items.append([row[0], obj.speed, obj.maxDist, obj.armingTime])
        power.append(int(round(obj.alphaDamage / 3. + obj.damage)))
        meta[str(row[0])] = dict(torpedoDepth=obj.depth, torpedoVisibility=obj.visibilityFactor,
                                 floodProjectiles=obj.uwCritical, ignoreClasses=sorted(obj.ignoreClasses))
    speeds = [[m.shotDelay, m.rotationSpeed[0], m.torpedoAngles] for _, m in mounts]
    if not same:
        if not all(row == speeds[0] for row in speeds):
            return None
        speeds = [speeds[0]] * len(old['launchers'])
    return dict(ammo=items, power=power, speeds=speeds, meta=meta)


def hull_profile(ship, hull, spec, report):
    # Armor material numbers are mesh-local. A compatible name alone does
    # not establish that a Stalingrad mesh has Smolensk's plate numbering.
    profile = dict(health=int(hull.health), motion=[getattr(hull, k) for k in MOTION],
                   visibility={k: getattr(hull, p) for k, p in VISIBILITY.items()},
                   fire=[[chance, damage / 100., duration] for chance, damage, duration in hull.burnNodes],
                   apLimit=getattr(ship, 'apDamageLimitCoeff', 0.), parts={}, guns={}, tubes={})
    if getattr(hull, 'floodNodes', None) and len(set(map(tuple, hull.floodNodes))) == 1:
        profile['flood'] = list(hull.floodNodes[0])
    else:
        report.append('legacy flooding')
    for key in ('Hull', 'Cas', 'Cit', 'Bow', 'St', 'SS'):
        loc = getattr(hull, key, None)
        if loc:
            profile['parts'][key] = dict(hp=int(loc.maxHP), coeff=loc.volumeCoeff,
                                         heal=loc.regeneratedHPPart,
                                         transmit=getattr(loc, 'transmitHPDamageToParentFactor', 1.))
    if spec and hashlib.sha256(hull.model.encode()).hexdigest() == spec['mesh'] and (
            set(map(str, hull.armor)) == set(spec['plates'])):
        profile['plates'] = hull.armor
    else:
        report.append('legacy armor mesh')
    return profile


def client_component(record, module, field, classic):
    tree = record.get('$components', {}).get('ShipUpgradeInfo', {}).get('$set', {})
    parts = tree.get(module['name'], {}).get('$set', {}).get('components', {})
    derived = tree.get(module['name'], {}).get('$derive', ())
    if not parts and len(derived) == 3 and derived[1] == 'ShipUpgradeInfo':
        unit = getattr(classic[derived[0]].ShipUpgradeInfo, derived[2], None)
        parts = getattr(unit, 'components', {})
    base = classic.get(record.get('$base'))
    if not parts and base:
        unit = getattr(base.ShipUpgradeInfo, module['name'], None)
        parts = getattr(unit, 'components', {})
    refs = parts.get(field, [])
    if len(refs) == 1:
        return refs[0]


def display_rounds(source, records, ships):
    # Only standalone imported definitions with an unambiguous modern value.
    # Never publish replacements for the global 0.7.12 projectiles.
    names = {v['id']: name for name, v in records.items() if v.get('ammoType') in ('AP', 'HE')}
    usage = collections.defaultdict(set)
    for key, bank in source['banks'].items():
        if key.split('/')[0] in ships:
            for item, name in bank['slots']:
                if name and item in names:
                    usage[item].add(name)
    result = {}
    for item, values in usage.items():
        if len(values) == 1:
            stats = source['rounds'][next(iter(values))]
            if records[names[item]]['ammoType'] == stats['ammoType']:
                result[str(item)] = dict(name=names[item], edits={k: v for k, v in stats.items()
                                                                 if k != 'ammoType'})
    return result


def build(root, gp, classic, gp_build):
    def data(name):
        return json.loads((root / 'data' / (name + '.json')).read_bytes())

    package = data('ship-extensions')
    battle = package['battle']
    research = data('native-research')
    banks = data('imported_torpedoes')['banks']
    positions = data('arena_main_slots')
    visuals = data('arena_visual_slots')
    records = json.loads((root / CLIENT_PATH).read_bytes())['records']
    lookup = ship_names(gp)
    skip = set(data('arp-roster')) | {'3542005456', '3552523984', '3552491216',
                                     '3559864016', '3560912592', '3549411024'}
    result, client, audit = {}, {}, {}
    for sid, ship in sorted(package['port'].items()):
        name = ship['name']
        if sid in skip or '_ARP_' in name:
            continue
        match = gp.get(name)
        if not match or str(match.id) != sid:
            names = lookup.get((name.partition('_')[2].lower(), ship['level'], ship['species']), [])
            if len(names) != 1:
                raise ValueError('Ambiguous ship ' + name)
            match = gp[names[0]]
        if match.typeinfo.species != ship['species']:
            raise ValueError('Wrong ship class ' + name)
        record = records[name]
        components = record.get('$components', {})
        modules = dict(ship['modules'], **research.get(sid, {}).get('upgrades', {}))
        report = []
        audit[sid] = dict(name=name, source=match.name, issues=report, modules={})
        profile = result[sid] = dict(name=name, hulls={}, control={}, abilities=consumables(match, gp))
        patches = {}
        client[sid] = dict(name=name, edits=patches)
        if ship['species'] == 'AirCarrier':
            report.append('RTS flight groups')
        if ship['level'] != match.level:
            report.append('legacy tier')
        local_types = {v['consumableType'] for v in battle.get('abilities', {}).get(sid, {}).values()}
        audit[sid]['unavailable'] = sorted(set(profile['abilities']) - local_types)
        audit[sid]['legacy'] = sorted(local_types - set(profile['abilities']))
        for mid, mod in modules.items():
            if mod['type'] != '_Suo':
                continue
            ref, _ = resolve(match, mod, 'fireControl')
            if ref:
                control = getattr(match, ref)
                profile['control'][mid] = [control.maxDistCoef, control.sigmaCountCoef]
                native = client_component(record, mod, 'fireControl', classic)
                if native:
                    patches[native] = select(control, ('maxDistCoef', 'sigmaCountCoef'))
            else:
                report.append('legacy fire control')
        for hid, mod in modules.items():
            if mod['type'] != '_Hull':
                continue
            base = hid if hid in ship['modules'] else str(mod['prev'])
            ref, choices = resolve(match, mod, 'hull')
            if not ref:
                report.append('no hull ' + hid)
                continue
            audit[sid]['modules'][hid] = ref
            hull = getattr(match, ref)
            spec = battle['armor'].get(sid, {}).get(base)
            hp = profile['hulls'][hid] = hull_profile(match, hull, spec, report)
            module_ref = client_component(record, mod, 'hull', classic)
            body = module_ref or local_ref(components, ref, 'Hull')
            local = components.get(body, {}).get('$set', {})
            layout = nodes((root / CLIENT_PATH).parents[1] / local['model']) if local.get('model') else {}
            if module_ref or (local and (base == hid or ref == body)):
                patches[body] = select(hull, MOTION + tuple(VISIBILITY.values()) + ('health',))
            options = battle['ships'].get(sid, {}).get(base, {})
            for mid, unit in modules.items():
                if unit['type'] == '_Artillery':
                    parent = mid if mid in options else str(unit['prev'])
                    art, _ = resolve(match, unit, 'artillery', choices.get('artillery', []))
                    if not art or parent not in options:
                        report.append('unmatched artillery')
                        continue
                    part = getattr(match, art)
                    art_name = client_component(record, unit, 'artillery', classic) or local_ref(components, art, 'Artillery')
                    local_art = components.get(art_name, {}).get('$set', {})
                    old_slots = positions['/'.join((sid, base, parent))]
                    hp['guns'][mid] = main(part, local_art, layout, old_slots, report)
                    audit[sid]['modules'][mid] = art
                    if art_name:
                        edits = patches[art_name] = select(part, ('maxDist', 'taperDist', 'sigmaCount'))
                        for key, gun in guns(part):
                            if key in local_art or not local_art:
                                edits[key] = select(gun, SPREAD + ('shotDelay', 'rotationSpeed'))
                elif unit['type'] == '_Torpedoes':
                    old = options.get(mid) or banks.get('/'.join((sid, base, mid)))
                    torp, _ = resolve(match, unit, 'torpedoes', choices.get('torpedoes', []))
                    if torp and old:
                        bank = torpedoes(getattr(match, torp), old, gp, report)
                        if bank:
                            hp['tubes'][mid] = bank
                            tube_name = client_component(record, unit, 'torpedoes', classic)
                            if tube_name:
                                updates = patches[tube_name] = {}
                                for key, gun in guns(getattr(match, torp)):
                                    updates[key] = select(gun, ('rotationSpeed', 'shotDelay'))
                            audit[sid]['modules'][mid] = torp
                    elif old or torp:
                        report.append('unmatched torpedo module')
            if choices.get('torpedoes') and not hp['tubes']:
                report.append('missing compatible launchers')
            refs = choices.get('atba', [])
            secondary = secondaries(match, refs, components, layout, gp, records, classic, report)
            if secondary is None:
                secondary = legacy_secondary(match, refs, gp, battle['secondaries'][sid][base],
                                             visuals.get(sid + '/' + base))
                if secondary:
                    report[-1] = 'legacy secondary positions'
            if secondary is not None:
                hp['secondary'] = secondary
                for sec in refs:
                    part = getattr(match, sec)
                    native = local_ref(components, sec, 'ATBA')
                    if not native:
                        continue
                    edits = patches[native] = select(part, ('maxDist', 'taperDist', 'sigmaCount'))
                    for key, gun in guns(part):
                        edits[key] = select(gun, SPREAD + ('shotDelay', 'rotationSpeed'))
            zones = aa_zones(match, choices.get('artillery', [])[:1] + refs + choices.get('airDefense', []))
            if zones or not choices.get('airDefense'):
                hp['aa'] = zones
            else:
                report.append('legacy AA')
        audit[sid]['issues'] = sorted(set(report))
    display = {s: v for s, v in client.items() if v['edits']}
    source = data('main-battery')
    if source.get('schema') != 1 or source.get('build') != str(gp_build):
        raise ValueError('Regenerate main-battery.json from the same official build first')
    display.update(display_rounds(source, records, result))
    return result, display, audit


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('official', type=Path)
    parser.add_argument('build')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    ships, client, audit = build(args.server, params(args.official, args.build)[''],
                                 params(args.server / 'client', '1219756'), args.build)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, value in [('import-stats', dict(schema=1, build=args.build, ships=ships)),
                        ('import-display', client), ('comparison', audit)]:
        (args.output / (name + '.json')).write_text(json.dumps(value, sort_keys=True, allow_nan=False),
                                                   encoding='utf-8')
    print(len(ships), 'ships,', len(client), 'client profiles')
    print(collections.Counter(item for entry in audit.values() for item in entry['issues']))


if __name__ == '__main__':
    run()
