"""Build an optional, local 1219756 combat overlay from an installed ship package.

Python 3: python tools/import_torpedoes.py SERVER OUTPUT [--stock-pack ZIP] [--report CSV]
OUTPUT is the path for server/data/imported_torpedoes.json. Never edit client
records, port modules or base combat tables. Read only the named JSON in the ZIP.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile


TABLES = {'torpedoDepth': 'depth', 'torpedoVisibility': 'visibilityFactor',
          'floodProjectiles': 'uwCritical'}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def stock_catalog(path):
    if not path:
        return {}
    with ZipFile(path) as pack:
        files = [e for e in pack.infolist() if e.filename.split('/')[-1] == 'stock_weapon_catalog.json']
        check(len(files) == 1 and files[0].file_size <= 16 * 1024 * 1024, 'invalid stock catalog')
        return json.loads(pack.read(files[0]))['torpedoes']


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def projectile(row):
    check(row['ammoType'] == 'torpedo' and 0 < row['id'] <= 0xffffffff, 'not a torpedo')
    speed = row.get('speed', row.get('bulletSpeed'))
    check(all(positive(v) for v in (speed, row['maxDist'], row['armingTime'], row['alphaDamage'],
                                  row['depth'], row['visibilityFactor'], row['uwCritical'])),
          'incomplete projectile')
    return dict(id=row['id'], speed=speed, range=row['maxDist'], arming=row['armingTime'],
                damage=round(row['alphaDamage'] / 3.0 + row['damage']))


def resolve_ammo(name, records, stock, catalog, original):
    row = records.get(name)
    if row is not None:
        check(row['typeinfo']['species'] == 'Torpedo' and row['typeinfo']['type'] == 'Projectile',
              'wrong projectile class')
    if row is None or not {'depth', 'armingTime', 'damage', 'visibilityFactor', 'uwCritical'} <= row.keys():
        # Only inherit from an explicitly named stock projectile with matching
        # local depth, detection and flooding data. Never guess from caliber.
        base_name = name if row is None else row.get('$template')
        base = stock.get(base_name)
        check(base and base['name'] == base_name and base['species'] == 'Torpedo', 'unknown stock projectile')
        item = projectile(base)
        check(all(catalog[k].get(str(item['id'])) == base[f] for k, f in TABLES.items()),
              'unverified stock projectile')
        check(original.get(item['id'], item) == item, 'conflicting stock launcher')
        row = dict(base, **(row or {}))
    item = projectile(row)
    ignored = row.get('ignoreClasses', [])
    if row.get('isDeepWater') or row['depth'] > .14:
        check(row.get('isDeepWater') and 'Destroyer' in ignored, 'unknown deep-water target filter')
    check(set(ignored) <= {'Destroyer', 'Submarine', 'Auxiliary'}, 'unsupported target filter')
    return item, {k: row[f] for k, f in TABLES.items()}, ignored


def launcher(mount, ammo):
    check(mount['typeinfo']['species'] == 'Torpedo' and mount['typeinfo']['type'] == 'Gun',
          'wrong launcher class')
    barrels, yaw = mount['numBarrels'], mount['rotationSpeed'][0]
    check(positive(barrels) and barrels == int(barrels) and barrels <= 32
          and positive(yaw) and positive(mount['shotDelay']),
          'invalid launcher')
    arcs = mount['torpedoAngles']
    check(len(arcs) == 2 and all(math.isfinite(a) and 0 <= a <= 360 for a in arcs), 'invalid spread')
    for arc in [mount['horizSector']] + mount['deadZone']:
        check(len(arc) == 2 and all(math.isfinite(a) and abs(a) <= 360 for a in arc), 'invalid sector')
    return dict(sector=mount['horizSector'], closed=mount['deadZone'], yawSpeed=yaw,
                arcs=arcs, delay=mount['shotDelay'], barrels=int(barrels), ammo=ammo)


def recover(ship, sid, hull, unit, records, stock, catalog, original):
    entry = records[ship['name']]
    check(str(entry['id']) == sid, 'ship ID mismatch')
    parts = entry['$components']
    tree = parts['ShipUpgradeInfo']['$set']

    def component(mid, species):
        name = ship['modules'][mid]['name']
        ids = [k for k in tree if records.get(k, {}).get('typeinfo', {}).get('species') == species]
        check(ids == [name] and str(records[name]['id']) == mid, 'missing or ambiguous ' + species)
        return tree[name]['$set']['components'].get('torpedoes', [])

    refs = component(hull, 'HullUnit')
    check(len(refs) == 1 and refs == component(unit, 'TorpedoesUnit') and refs[0] in parts,
          'unverified hull/launcher link')
    slots = parts[refs[0]]['$set']
    mounts = [slots[k]['$set'] for k in sorted(slots) if k.startswith('HP_')]
    check(0 < len(mounts) <= 32 and not slots.get('useGroups') and not slots.get('useOneShot'),
          'unsupported launcher layout')
    names = mounts[0]['ammoList']
    check(len(names) == 1 and all(m['ammoList'] == names for m in mounts), 'multiple or missing ammo types')
    ammo, meta, ignored = resolve_ammo(names[0], records, stock, catalog, original)
    launchers = [launcher(m, ammo) for m in mounts]
    first = launchers[0]
    check(all(m['delay'] == first['delay'] for m in launchers), 'different reload times')
    bank = dict(count=len(launchers), barrels=first['barrels'], delay=first['delay'], distance=0.,
                ammoTypes=['torpedo'], ammo=[[ammo['id'], ammo['speed'], ammo['range'], ammo['arming']]],
                launchers=launchers, ignoreClasses=ignored)
    return bank, meta


def build(package, records, stock, catalog):
    original = {tube['ammo']['id']: tube['ammo'] for hulls in catalog['ships'].values()
                for units in hulls.values() for bank in units.values() for tube in bank.get('launchers', [])}
    result = dict(version=1, clientSha256=package['clientSha256'], banks={}, projectiles={})
    report = []
    for sid, ship in sorted(package['port'].items()):
        modules = ship['modules']
        hulls, units = ([k for k, v in modules.items() if v['type'] == slot]
                        for slot in ('_Hull', '_Torpedoes'))
        if not units or all(u in catalog['ships'].get(sid, {}).get(h, {}) for h in hulls for u in units):
            continue
        try:
            check(len(hulls) == len(units) == 1, 'ambiguous port modules')
            hull, unit = hulls[0], units[0]
            bank, meta = recover(ship, sid, hull, unit, records, stock, catalog, original)
            item = str(bank['ammo'][0][0])
            check(all(catalog[k].get(item, v) == v for k, v in meta.items()), 'incompatible projectile')
            check(result['projectiles'].get(item, meta) == meta, 'ambiguous projectile')
            result['banks']['/'.join((sid, hull, unit))] = bank
            result['projectiles'][item] = meta
            report.append((ship['index'], ship['name'], 'verified', bank['count'], item))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            report.append((ship['index'], ship['name'], 'pending', '', str(exc)))
    return result, report


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('server', type=Path)
    args.add_argument('output', type=Path)
    args.add_argument('--stock-pack', type=Path)
    args.add_argument('--report', type=Path)
    opts = args.parse_args()
    data = opts.server / 'data'
    package = json.loads((data / 'ship-extensions.json').read_bytes())
    client = (opts.server / 'client/bin/1219756/res_mods/0.7.12.0/content/offline_ships.json').read_bytes()
    check(hashlib.sha256(client).hexdigest() == package['clientSha256'], 'client/package mismatch')
    catalog = json.loads((data / 'arena_battle.json').read_bytes())
    for table, rows in package['battle'].items():
        catalog[table].update(rows)
    result, rows = build(package, json.loads(client)['records'], stock_catalog(opts.stock_pack), catalog)
    check(result['banks'], 'no verified launchers')
    opts.output.write_text(json.dumps(result, sort_keys=True, separators=(',', ':')), encoding='utf-8')
    if opts.report:
        with opts.report.open('w', newline='', encoding='utf-8-sig') as stream:
            writer = csv.writer(stream)
            writer.writerow(['index', 'ship', 'status', 'mounts', 'ammo ID or reason'])
            writer.writerows(rows)
    print('Verified %d of %d, %d pending' % (len(result['banks']), len(rows), len(rows) - len(result['banks'])))


if __name__ == '__main__':
    main()
