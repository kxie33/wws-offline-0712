"""Verify missing fixed-ship tubes against local game data, then stage a matched set.

Run after import_torpedoes.py with the installed server directory, official client
directory, official build and a separate output directory. Existing working banks,
inventory IDs and stock ammunition stay intact. Only the local offline files change.
"""
import argparse
import hashlib
import json
from pathlib import Path

from arp_roster import params
from import_torpedoes import TABLES, check, launcher, projectile

CLIENT_PATH = Path('client/bin/1219756/res_mods/0.7.12.0/content/offline_ships.json')
PACKAGE_PATH = Path('data/ship-extensions.json')
TUBES_PATH = Path('data/imported_torpedoes.json')


def fields(obj):
    return obj if isinstance(obj, dict) else vars(obj)


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def ship_names(official):
    # The importer renumbered Spanish, Dutch and Italian cruisers. A shared
    # index can refer to a completely different vessel on the other client.
    by_name = {}
    for name, obj in official.items():
        if getattr(getattr(obj, 'typeinfo', None), 'type', None) == 'Ship':
            key = (name.partition('_')[2].lower(), obj.level, obj.typeinfo.species)
            by_name.setdefault(key, []).append(name)
    return by_name


def components(ship, official, species):
    for name, unit in fields(ship.ShipUpgradeInfo).items():
        if name in official and official[name].typeinfo.species == species:
            yield from fields(unit).get('components', {}).get('torpedoes', [])


def slots(part):
    return sorted(k for k in part if k.startswith('HP_'))


def confirmed_loadout(parts, source, official, records, classic):
    hull = set(components(source, official, 'HullUnit'))
    units = set(components(source, official, 'TorpedoesUnit'))
    if not hull and not units:
        check(not any('Torpedoes' in k for k in parts), 'local launchers require review')
        return None
    names = [k for k in parts if 'Torpedoes' in k]
    check(len(names) == 1, 'no unique local component')
    name = names[0]
    local = parts[name]['$set']
    mounts = [local[key]['$set'] for key in slots(local)]
    check(0 < len(mounts) <= 32, 'invalid mount count')
    ammo = mounts[0]['ammoList']
    check(len(ammo) in (1, 2) and all(m['ammoList'] == ammo for m in mounts), 'mixed launchers')
    local_ammo = [records[n] if n in records else fields(classic[n]) for n in ammo]
    matched = []
    for key in hull & units:
        section = fields(getattr(source, key))
        if slots(section) != slots(local):
            continue
        guns = [fields(section[k]) for k in slots(section)]
        items = [fields(official[n]) for n in guns[0]['ammoList']]
        if [a['id'] for a in items] != [a['id'] for a in local_ammo]:
            continue
        for gun, mount in zip(guns, mounts):
            check(gun['ammoList'] == guns[0]['ammoList'], 'unequal official salvo')
            for prop in ('numBarrels','shotDelay','torpedoAngles','horizSector','deadZone','rotationSpeed'):
                check(json.loads(encoded(gun[prop])) == mount[prop], 'inconsistent ' + prop)
        matched.append(items)
    check(len(matched) == 1, 'no unique official launcher and ammunition pair')
    items = []
    for key, local_item, current in zip(ammo, local_ammo, matched[0]):
        item = current.copy()
        check(item['typeinfo'].species == 'Torpedo' and
              item['ammoType'] == ('torpedo_deepwater' if item['isDeepWater'] else 'torpedo'),
              'unknown torpedo type')
        item['ammoType'] = 'torpedo'  # 1219756 represents depth separately
        for field in ('alphaDamage','damage','depth','speed','maxDist','armingTime','uwCritical','visibilityFactor'):
            if field in local_item and local_item[field] != item[field]:
                # Shared legacy Irian torpedoes run at 68 instead of 69 knots.
                check(key == 'PZPT025_533_IRIAN' and field == 'speed' and key not in records,
                      'projectile disagreement on ' + field)
                item[field] = local_item[field]
        items.append(item)
    return name, mounts, items


def link_unit(record, records, classic, ship, unit, part):
    """Connect an existing fixed tube to its own hull and native upgrade tree."""
    tree = record['$components']['ShipUpgradeInfo']
    rows = tree['$set']
    hulls = [r['$set']['components'] for k, r in rows.items()
             if records.get(k, {}).get('typeinfo', {}).get('species') == 'HullUnit']
    check(len(hulls) == 1 and hulls[0].get('torpedoes') in ([], [part]), 'unexpected hull')
    name = ship['modules'][unit]['name']
    check(str(records[name]['id']) == unit and records[name]['typeinfo']['species'] == 'TorpedoesUnit',
          'wrong local launcher module')
    selected = [k for k in rows if records.get(k, {}).get('typeinfo', {}).get('species') == 'TorpedoesUnit']
    if not selected:
        template = record['$template']
        root = records[name]['$template']
        check(root in tree['$drop'] and root in fields(classic[template].ShipUpgradeInfo),
              'missing legacy tube template')
        rows[name] = {'$derive': [template, 'ShipUpgradeInfo', root], '$drop': [],
                      '$set': dict(components=dict(torpedoes=[part]), nextShips=[], prev='')}
    else:
        check(selected == [name] and rows[name]['$set']['components']['torpedoes'] == [part],
              'contradictory tube upgrade')
    hulls[0]['torpedoes'] = [part]


def add_bank(overlay, key, mounts, items):
    ammo = [projectile(item) for item in items]
    launchers = [launcher(m, ammo[0]) for m in mounts]
    first = launchers[0]
    check(all(g['delay'] == first['delay'] for g in launchers), 'unequal reload')
    bank = dict(count=len(launchers), barrels=first['barrels'], delay=first['delay'], distance=0.,
                ammoTypes=['torpedo'] * len(items), launchers=launchers, ignoreClasses=[],
                ammo=[[a['id'], a['speed'], a['range'], a['arming']] for a in ammo])
    for item in items:
        token = str(item['id'])
        values = {k: item[field] for k, field in TABLES.items()}
        check(overlay['projectiles'].get(token, values) == values, 'conflicting projectile')
        overlay['projectiles'][token] = values
    if len(items) == 2:
        check(not items[0]['isDeepWater'] and items[1]['isDeepWater'], 'unsupported second ammunition')
        bank['ammoPower'] = [a['damage'] for a in ammo]
        bank['deepWaterIndex'] = 1
    elif items[0]['isDeepWater']:
        bank['ignoreClasses'] = ['Destroyer', 'Submarine']
    overlay['banks'][key] = bank


def complete(package, records, overlay, official, classic):
    lookup = ship_names(official)
    report = {}
    for sid, ship in sorted(package['port'].items()):
        units = [k for k, v in ship['modules'].items() if v['type'] == '_Torpedoes']
        hulls = [k for k, v in ship['modules'].items() if v['type'] == '_Hull']
        if len(units) != 1 or len(hulls) != 1:
            continue
        hull, unit = hulls[0], units[0]
        key = '/'.join((sid, hull, unit))
        if unit in package['battle']['ships'][sid][hull] or key in overlay['banks']:
            continue
        label = ship['name']
        choices = lookup.get((label.partition('_')[2].lower(), ship['level'], ship['species']), [])
        check(len(choices) == 1, 'unknown or ambiguous ship ' + label)
        source = official[choices[0]]
        record = records[label]
        section = confirmed_loadout(record['$components'], source, official, records, classic)
        report[sid] = dict(official=choices[0], restored=bool(section))
        if not section:
            continue
        part, mounts, items = section
        if len(items) == 2:
            check(label == 'PJSC610_Kitakami', 'unreviewed alternate torpedo bank')
            # Local game rule: a cruiser remains a legal deep-water target.
            records[mounts[0]['ammoList'][1]]['ignoreClasses'] = ['Destroyer', 'Submarine']
        link_unit(record, records, classic, ship, unit, part)
        add_bank(overlay, key, mounts, items)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('official', type=Path)
    parser.add_argument('build')
    parser.add_argument('stage', type=Path)
    opt = parser.parse_args()
    check(opt.stage.resolve() != opt.server.resolve(), 'use a separate staging directory')
    raw = (opt.server / CLIENT_PATH).read_bytes()
    package = json.loads((opt.server / PACKAGE_PATH).read_bytes())
    overlay = json.loads((opt.server / TUBES_PATH).read_bytes())
    check(overlay['version'] == 1 and overlay['clientSha256'] == package['clientSha256']
          == hashlib.sha256(raw).hexdigest(), 'client and server files do not match')
    client = json.loads(raw)
    report = complete(package, client['records'], overlay, params(opt.official, opt.build)[''],
                      params(opt.server / 'client', '1219756'))
    updated = encoded(client)
    overlay['clientSha256'] = package['clientSha256'] = hashlib.sha256(updated).hexdigest()
    for rel, body in ((CLIENT_PATH, updated), (PACKAGE_PATH, encoded(package)),
                      (TUBES_PATH, encoded(overlay)), (Path('verification.json'), encoded(report))):
        path = opt.stage / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    print('Checked',len(report),'added',sum(r['restored'] for r in report.values()))


if __name__ == '__main__':
    main()
