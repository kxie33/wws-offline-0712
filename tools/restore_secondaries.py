"""Stage fitted secondary batteries while preserving 1219756 visual slot limits."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path

from arp_roster import params
from build_ship_stats import CLIENT_PATH, FIELDS, dispersion, guns, nodes, resolve, select
from ship_asset_builder import Assets, Packages, PARTS, check


def read(p):
    return json.loads(p.read_bytes())


def client_slots(record, module, classic, records):
    # Count only active client guns. Carrier templates can drop individual
    # inherited hardpoints or omit an entire battery on the stock hull.
    base = classic[record.get('$template') or record['$base']]
    parts = record.get('$components', {})
    tree = parts.get('ShipUpgradeInfo', {}).get('$set', {})
    name = module['name']
    if name not in tree and not hasattr(base.ShipUpgradeInfo, name):
        name, = [k for k, row in tree.items()
                 if records.get(k, {}).get('typeinfo', {}).get('species') == 'HullUnit'
                 and bool(row['$set']['prev']) == bool(module['prev'])]
    fields = tree.get(name, {}).get('$set', {}).get('components')
    if fields is None:
        parent, _, original = tree.get(name, {}).get('$derive', (base.name, 'ShipUpgradeInfo', name))
        fields = getattr(classic[parent].ShipUpgradeInfo, original).components
    result = []
    for ref in fields['atba']:
        edits = parts.get(ref, {})
        parent, field = edits.get('$derive', (base.name, ref))
        active = {k: int(g.numBarrels) for k, g in guns(getattr(classic[parent], field))}
        for key in edits.get('$drop', []):
            active.pop(key, None)
        for key, row in edits.get('$set', {}).items():
            if key.startswith('HP_'):
                gun = row['$set']
                vessel, group, origin = row['$derive']
                original = getattr(getattr(classic[vessel], group), origin)
                active[key] = int(gun.get('numBarrels', original.numBarrels))
        result.extend(sorted(active.items()))
    check(len(result) <= 32 and all(1 <= count <= 4 for _, count in result), name)
    return result


def geometry(db, model):
    slots = {}
    for suffix in PARTS:
        visual = db.visual(model[:-6] + '_' + suffix + '.model')
        for name, _, matrix in visual['nodes']:
            if name.startswith('HP_'):
                slots[name] = [round(matrix[12], 5), round(matrix[14], 5),
                               round(math.degrees(math.atan2(matrix[8], matrix[10])), 4)]
    return slots


def match_slot(key, pos, client, visuals, spare):
    # Prefer exact names, then the nearest position on the same side.
    def rank(i):
        x, z = visuals[i][:2] if i < len(visuals) else (0., 0.)
        return client[i][0] != key, x * pos[0] < 0, (x - pos[0])**2 + (z - pos[1])**2, i
    for i, (name, _) in enumerate(client):
        if name == key:
            return i
    selected = min(spare or range(len(client)), key=rank)
    spare.discard(selected)
    return selected


def build(root, official, build_id, comparison):
    profiles = read(root / 'data/import-stats.json')
    check(profiles['build'] == build_id and set(profiles['ships']) == set(comparison), 'Profile mismatch')
    package = read(root / 'data/ship-extensions.json')
    research = read(root / 'data/native-research.json')
    records = read(root / CLIENT_PATH)['records']
    visuals = read(root / 'data/arena_visual_slots.json')
    gp = params(official, build_id)['']
    classic = params(root / 'client', '1219756')
    db = Assets(Packages(official, build_id, ('basecontent', 'system_data'), ('.bin',)))
    issues = {'secondary layout retained', 'secondary ammo retained', 'legacy secondary positions'}
    summary = []
    for sid, row in comparison.items():
        if not issues.intersection(row['issues']):
            continue
        ship = package['port'][sid]
        check(ship['name'] == row['name'] and '_ARP_' not in ship['name'] and sid != '3542005456', sid)
        record = records[ship['name']]
        modules = dict(ship['modules'], **research.get(sid, {}).get('upgrades', {}))
        source = gp[row['source']]
        for hid, body in profiles['ships'][sid]['hulls'].items():
            if 'secondary' in body and 'legacy secondary positions' not in row['issues']:
                continue
            module = modules[hid]
            base = hid if hid in ship['modules'] else str(module['prev'])
            ref, options = resolve(source, module, 'hull')
            check(ref == row['modules'][hid], sid)
            model = getattr(source, ref).model
            layout = geometry(db, model)
            local = nodes(root / CLIENT_PATH.parents[1] / model)
            client = client_slots(record, module, classic, records)
            old = package['battle']['secondaries'][sid][base]
            # Some RTS stock hulls have no native animation. Use the same
            # vessel's other hull solely for a known 1219756 projectile ID.
            effects = old or next(b for b in package['battle']['secondaries'][sid].values() if b)
            coords = visuals.get(sid + '/' + base, [])
            exact = {k for group in options['atba'] for k, _ in guns(getattr(source, group))}
            spare = {i for i, (key, _) in enumerate(client) if key not in exact}
            result = []
            for component in options['atba']:
                part = getattr(source, component)
                for key, gun in guns(part):
                    pos = layout[key]
                    if key in local:
                        check(max(abs(a - b) for a, b in zip(pos[:2], local[key][:2])) < .005, model)
                    ammo = gp[gun.ammoList[0]]
                    check(ammo.ammoType in ('HE', 'AP', 'CS'), ammo.name)
                    shell = select(ammo, FIELDS)
                    if ammo.ammoType == 'HE':
                        shell.update(inclusiveHE=True, burnProb=ammo.burnProb)
                    if ammo.ammoType == 'CS':
                        shell.update(alphaPiercingCS=ammo.alphaPiercingCS, burnProb=0.)
                    slot = match_slot(key, pos, client, coords, spare) if client else 0
                    # Only the tracer and the report category use the old ID.
                    effect = effects[min(slot, len(effects) - 1)]
                    item = effect['ammo'][0][0]
                    bank = dict(count=1, barrels=int(gun.numBarrels), delay=gun.shotDelay,
                                distance=part.maxDist / 30., dispersion=[dispersion(part, gun)],
                                ammoTypes=['HE' if ammo.ammoType == 'CS' else ammo.ammoType],
                                ammo=[[item, ammo.bulletSpeed, 0, 0]], small=gun.barrelDiameter <= .139,
                                power=int(ammo.alphaDamage / 3.), shellOverrides={str(item): shell},
                                visualSlot=pos + list(gun.horizSector) + list(gun.deadZone),
                                clientBarrels=[n for _, n in client], clientSlot=slot)
                    result.append(bank)
            check(0 < len(result) <= 32, ship['name'])
            body['secondary'] = result
            summary.append(dict(ship=sid, name=ship['name'], hull=hid, slots=len(client), count=len(result),
                                sap=any(next(iter(b['shellOverrides'].values()))['ammoType'] == 'CS'
                                        for b in result)))
    return profiles, summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('official', type=Path)
    parser.add_argument('build')
    parser.add_argument('comparison', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    stats, report = build(args.server, args.official, args.build, read(args.comparison))
    target = args.output / 'data/import-stats.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(stats, sort_keys=True, allow_nan=False, separators=(',', ':')), encoding='ascii')
    (args.output.parent / 'secondary.json').write_text(json.dumps(report), encoding='ascii')
    print(len(set(r['ship'] for r in report)), 'ships', len(report), 'hulls',
          sum(r['count'] for r in report), 'mounts', Counter(r['sap'] for r in report))
