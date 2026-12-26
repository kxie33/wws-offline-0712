"""Build a local main battery overlay. Both clients and generated records stay local."""
import argparse
import collections
import json
from pathlib import Path

from arp_roster import params
from complete_import_torpedoes import CLIENT_PATH, ship_names

FIELDS = ('bulletSpeed bulletKrupp bulletMass bulletDiametr bulletAirDrag '
          'bulletRicochetAt bulletAlwaysRicochetAt bulletCapNormalizeMaxAngle '
          'bulletDetonator bulletDetonatorThreshold alphaDamage alphaPiercingHE ammoType').split()
GROUPS = {'upgradeable', 'start', 'special', 'specialUnsellable', 'peculiar'}


def weapons(ship, module=None):
    units = vars(ship.ShipUpgradeInfo)
    parts = set()
    for unit in ([units[module]] if module in units else units.values()):
        parts.update(getattr(unit, 'components', {}).get('artillery', []))
    return {name for part in parts for gun in vars(getattr(ship, part)).values()
            for name in getattr(gun, 'ammoList', [])}


def mounted(record, upgraded):
    parts = {k: v for k, v in record.get('$components', {}).items() if 'Artillery' in k}
    if len(parts) > 1:
        parts = {k: v for k, v in parts.items() if k.startswith('B_' if upgraded else 'A_')}
    lists = {tuple(value['$set']['ammoList']) for part in parts.values()
             for key, value in part['$set'].items() if key.startswith('HP_')
             and isinstance(value, dict) and 'ammoList' in value.get('$set', {})}
    if len(lists) > 1:
        raise ValueError('mixed artillery on ' + record['name'])
    return next(iter(lists), ())


def identify(name, item, choices, official):
    # Never trust an index alone. Imported projectiles may have a new suffix and ID.
    exact = [k for k in choices if name == k or name.startswith(k + '_')]
    if len(exact) == 1:
        return exact[0]
    ids = [k for k in choices if official[k].id == item]
    if len(ids) == 1:
        return ids[0]
    if len(choices) == 1:
        return next(iter(choices))


def resolve_slots(slots, choices, official, shells, native, original, row, rounds, tracers=()):
    """Resolve in client order. Never let a SAP alias claim an AP or HE slot."""
    # Italy uses AP/HE aliases for SAP in 1219756, sometimes two identical
    # labels. Require the mounted CS projectile ID before taking a slot.
    sap = {official[k].id: k for k in choices if official[k].ammoType == 'CS'
           and row['ship'].startswith('PI') and tracers}
    mapped = []
    for local, item, kind in slots:
        if item in sap and local:
            mapped.append([item, sap[item]])
            continue
        match = identify(local, item, choices, official)
        if not match and sum(slot[2] == kind for slot in slots) == 1:
            compatible = [k for k in choices if official[k].ammoType == kind]
            match = identify(local, item, compatible, official)
        if not match or kind not in ('AP', 'HE') or official[match].ammoType != kind:
            mapped.append(None)
            continue
        # Original modules may no longer exist (e.g. the old 457 mm option).
        # Small nominal diameter corrections are still allowed.
        if not native and abs(shells[str(item)]['bulletDiametr'] - official[match].bulletDiametr) > .01:
            row['status'] = 'retired caliber'
            return
        mapped.append([item, match])

    types = [official[v[1]].ammoType for v in mapped if v]
    if not types:
        return
    spare = [kind for kind in original if kind not in types]
    if len(set(types)) != len(types) or mapped.count(None) > len(spare):
        row['status'] = 'ambiguous'
        return
    slots_out = []
    for value in mapped:
        if not value:
            slots_out.append([spare.pop(0), None])
            continue
        item, match = value
        obj = official[match]
        stats = {field: getattr(obj, field) for field in FIELDS}
        if obj.ammoType == 'HE':
            stats['burnProb'] = obj.burnProb
        elif obj.ammoType == 'CS':
            tracer = min(tracers, key=lambda pair: (abs(pair[0]-obj.bulletDiametr), pair[1]))
            stats.update(alphaPiercingCS=obj.alphaPiercingCS, burnProb=0., tracerID=tracer[1])
        rounds[match] = stats
        slots_out.append([item, match])
    row.update(status='matched' if all(mapped) else 'partial', matched=slots_out)
    return slots_out


def build(root, official, classic):
    def data(filename):
        return json.loads((root / 'data' / filename).read_bytes())

    records = json.loads((root / CLIENT_PATH).read_bytes())['records']
    package = data('ship-extensions.json')
    ships = {**data('ships.json'), **package['port']}
    battle = data('arena_battle.json')
    skip = set(data('arp-roster.json')) | {'3560912592', '3559864016'}
    shells = {**battle['shells'], **package['battle']['shells']}
    # Send a known stock AP tracer, independent of the client selection ID.
    tracers = [(v.bulletDiametr, v.id) for v in classic.values()
               if getattr(v, 'ammoType', '') == 'AP' and v.typeinfo.species == 'Artillery'
               and v.alphaDamage > 500 and str(v.id) in battle['shells']
               and battle['shells'][str(v.id)]['ammoType'] == 'AP']
    research = data('native-research.json')
    lookup = ship_names(official)
    banks, rounds, report = {}, {}, {}
    for sid, hulls in sorted({**battle['ships'], **package['battle']['ships']}.items()):
        ship = ships[sid]
        label = ship['name']
        if (ship['group'] not in GROUPS or sid in skip or '_ARP_' in label
                or 'Arpeggio' in label or ship['species'] == 'AirCarrier'):
            continue
        source = official.get(label)
        if not source or str(source.id) != sid:
            names = lookup.get((label.partition('_')[2].lower(), ship['level'], ship['species']), [])
            source = official[names[0]] if len(names) == 1 else None
        for hull, options in hulls.items():
            upgrades = {k: u['guns'] for k, u in research.get(sid, {}).get('upgrades', {}).items()
                        if 'guns' in u and str(u['prev']) in options}
            for art, guns in sorted({**options, **upgrades}.items()):
                if 'launchers' in guns:
                    continue
                key = '/'.join((sid, hull, art))
                row = report[key] = dict(ship=label, status='unknown ship')
                if not source:
                    continue
                name = ship['modules'].get(art, {}).get('name')
                choices = weapons(source, name) or weapons(source)
                native = mounted(records.get(label, {}), art in upgrades)
                original = dict(zip(guns['ammoTypes'], guns['ammo']))
                slots = []
                for local in native:
                    obj = records.get(local) or vars(classic[local])
                    slots.append((local, obj['id'], obj['ammoType']))
                if not slots:
                    slots = [('', item[0], kind) for kind, item in original.items()]
                row.update(status='unsupported', slots=slots, choices=sorted(choices))
                resolved = resolve_slots(slots, choices, official, shells, native, original, row, rounds, tracers)
                if resolved:
                    banks[key] = dict(slots=resolved, previous=[a[0] for a in guns['ammo']])
    return dict(schema=1, banks=banks, rounds=rounds), report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('official', type=Path)
    parser.add_argument('build')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    overlay, report = build(args.server, params(args.official, args.build)[''],
                            params(args.server / 'client', '1219756'))
    overlay['build'] = args.build
    args.output.mkdir(parents=True, exist_ok=True)
    for name, value in [('main-battery', overlay), ('matching', report)]:
        (args.output / (name + '.json')).write_text(json.dumps(value, sort_keys=True), encoding='utf-8')
    print(collections.Counter(row['status'] for row in report.values()))


if __name__ == '__main__':
    main()
