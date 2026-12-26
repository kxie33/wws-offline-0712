"""Stage missing surface torpedo modules and per-hull banks from two local clients."""
import argparse
import copy
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from arp_roster import params
from build_ship_stats import CLIENT_PATH, guns, nodes, resolve, torpedoes
from hiei_ui import mo_read, mo_write
from import_torpedoes import check, launcher, projectile
from native_surface_modules import MOD, digest, encode
from regional_research import check_grid


def read(path):
    return json.loads(path.read_bytes())


def unit(records, ship, parts, official, used, indices):
    # Start from a native stock unit, never another ship's purchased upgrade.
    template = 'PGUT706_TORP_BLACK_TIRPITZ'
    prefix = ship['index'][:2] + 'UT'
    index = next(prefix + '%03d' % i for i in range(999, 0, -1)
                 if prefix + '%03d' % i not in indices)
    indices.add(index)
    name = index + '_' + ship['index'] + '_TORP'
    uid = official.id
    if uid in used:
        uid = next(i for i in range(3210000000, 3211000000) if i not in used)
    used.add(uid)
    check(name not in records and str(uid) not in ship['modules'], name)
    records[name] = {'$template': template, 'name': name, 'index': index,
                     'id': uid, 'costXP': 0, 'costCR': 0, 'offlineResearchID': uid,
                     'typeinfo': dict(nation=ship['nation'], type='Unit', species='TorpedoesUnit')}
    parts['ShipUpgradeInfo']['$set'][name] = {
        '$derive': ['PGSB598_Black_Tirpitz', 'ShipUpgradeInfo', template], '$drop': [],
        '$set': dict(components=dict(torpedoes=[]), nextShips=[], prev='')}
    ship['modules'][str(uid)] = dict(type='_Torpedoes', name=name, prev=0, costXP=0,
                                     costCR=0, nextShips=[])
    return str(uid), name


def ammo_names(slots, gp, records, names, used, labels, classic, aliases):
    ammo = slots[0][1].ammoList
    check(1 <= len(ammo) <= 2 and all(g.ammoList == ammo for _, g in slots), 'Mixed tubes')
    items = [gp[n] for n in ammo]
    if len(items) == 2:
        first, other = items
        check(other.ammoType == 'torpedo_alternative' and other.id not in used, other.name)
        # The 0.7.12 renderer uses a regular torpedo for both choices.
        second = copy.deepcopy(records[names[first.id]])
        key = other.name + '_R'
        check(key not in records, key)
        second.update(id=other.id, name=key, index=other.index, ammoType='torpedo')
        for field in ('speed', 'maxDist', 'depth', 'visibilityFactor', 'armingTime', 'damage',
                      'alphaDamage', 'bulletDiametr', 'uwCritical', 'alertDist'):
            second[field] = getattr(other, field)
        names[other.id] = key
        records[key] = second
        used.add(other.id)
        labels.append((key, other.index, '%.2f km / %d kn' % (other.maxDist * .03, other.speed)))
    result = []
    for item in items:
        name = names[item.id]
        # A legacy ID can be shared with a different ship. Give mismatched
        # rounds an isolated numeric record, leaving all old users untouched.
        old = records.get(name, {})
        source = old.get('$template', name)
        attrs = dict(vars(classic[source]), **old)
        values = {field: getattr(item, field) for field in (
            'speed', 'maxDist', 'depth', 'visibilityFactor', 'armingTime', 'damage',
            'alphaDamage', 'bulletDiametr', 'uwCritical')}
        if any(attrs.get(k) != v for k, v in values.items()):
            if name not in aliases:
                key = name + '_Fitted'
                check(key not in records, key)
                uid = next(i for i in range(3211000000, 3212000000) if i not in used)
                used.add(uid)
                record = copy.deepcopy(old) or {'$template': source, 'index': item.index,
                    'typeinfo': dict(type='Projectile', species='Torpedo', nation=item.typeinfo.nation)}
                record.update(values, id=uid, name=key)
                records[key] = record
                aliases[name] = key
            name = aliases[name]
        result.append(name)
    return result


def component(slots, native, part, layout, ammo, models, log):
    base = 'PRSC518_Lazo'
    source = 'A_Torpedoes'
    # Derive from an existing native container to preserve its tuple and GPData types.
    result = {'$derive': [base, source], '$drop': [k for k in vars(native) if k.startswith('HP_')],
              '$set': dict(useGroups=False, useOneShot=part.useOneShot, groups=[], loaders=[])}
    check(not part.useGroups, 'Grouped tubes')
    for key, gun in slots:
        check(key in layout, 'Missing tube hardpoint ' + key)
        ref = [base, source, 'HP_RGT_1']
        fields = {k: getattr(gun, k) for k in (
            'barrelDiameter', 'deadZone', 'horizSector', 'id', 'index', 'name', 'numAmmos',
            'position', 'rotationSpeed', 'shootSector', 'shotDelay', 'timeBetweenShots',
            'timeToChangeAngle', 'timeToChangeSpeed', 'torpedoAngles', 'vertSector')}
        # Fixed tubes on modern British ships aim via a post-launch turn.
        # Represent that arc with the old client's straight-shot controls.
        if gun.horizSector == (-.1, .1) and gun.additionalAimSector != (0., 0.):
            fields['horizSector'] = gun.additionalAimSector
        model, dead = models(gun)
        if model != gun.model:
            log.append([key, gun.model, model])
        fields.update(numBarrels=int(gun.numBarrels), model=model, deadMesh=dead, ammoList=ammo,
                      typeinfo=dict(type='Gun', species='Torpedo', nation=gun.typeinfo.nation))
        fields['HitLocationTorpedo'] = {
            '$derive': ref + ['HitLocationTorpedo'], '$drop': [],
            '$set': dict(maxHP=gun.HitLocationTorpedo.maxHP, parentHL=None, splashBoxes=[])}
        result['$set'][key] = {'$derive': ref, '$set': fields, '$drop': []}
    return result


def visuals(classic, mod):
    known = {}
    default = {}
    for name, ship in sorted(classic.items()):
        if getattr(getattr(ship, 'typeinfo', None), 'type', '') != 'Ship':
            continue
        for field, obj in vars(ship).items():
            if 'Torpedoes' in field:
                for _, g in guns(obj):
                    known[g.model] = g.deadMesh
                    default.setdefault(g.numBarrels, (g.model, g.deadMesh))

    def choose(gun):
        if gun.model in known:
            return gun.model, known[gun.model]
        if (mod / gun.model).is_file() and (mod / gun.deadMesh).is_file():
            return gun.model, gun.deadMesh
        return default[gun.numBarrels]
    return choose


def bank_for(part, component, gp, layout, ids):
    slots = guns(part)
    objects = [gp[n] for n in slots[0][1].ammoList]
    ammo = [projectile(dict(vars(o), ammoType='torpedo')) for o in objects]
    for row, uid in zip(ammo, ids):
        row['id'] = uid
    mounts = [launcher(json.loads(json.dumps(component['$set'][k]['$set'])), ammo[0]) for k, _ in slots]
    for (key, gun), mount in zip(slots, mounts):
        if gun.horizSector == (-.1, .1) and gun.additionalAimSector != (0., 0.):
            mount['sector'] = [layout[key][2] + a for a in gun.additionalAimSector]
    bank = dict(count=len(slots), barrels=mounts[0]['barrels'], delay=mounts[0]['delay'],
                distance=0., launchers=mounts, ammoTypes=['torpedo'] * len(ammo),
                ignoreClasses=list(objects[0].ignoreClasses), single=part.useOneShot,
                ammo=[[o['id'], o['speed'], o['range'], o['arming']] for o in ammo])
    if len(ammo) > 1:
        bank.update(switchable=True, ammoPower=[o['damage'] for o in ammo])
    report = []
    patch = torpedoes(part, bank, gp, report)
    check(patch and not report, report)
    patch['bank'] = bank
    return patch


def stage(root, official, version, audit, output):
    package = read(root / 'data/ship-extensions.json')
    overlay = read(root / 'data/imported_torpedoes.json')
    stats = read(root / 'data/import-stats.json')
    routes = read(root / 'data/native-research.json')
    raw = (root / CLIENT_PATH).read_bytes()
    check(digest(raw) == package['clientSha256'] == overlay['clientSha256'], 'Mismatched install')
    check(stats['build'] == version and set(audit) == set(stats['ships']), 'Mismatched comparison')
    doc = json.loads(raw)
    records = doc['records']
    gp = params(official, version)['']
    classic = params(root / 'client', '1219756')
    choose = visuals(classic, root / MOD)
    names = {v.id: k for k, v in classic.items() if hasattr(v, 'id')}
    names.update({v['id']: k for k, v in records.items()})
    used = set(names)
    indices = {k[:7] for k in list(classic) + list(records)}
    locales = sorted((root / MOD / 'texts').glob('*/LC_MESSAGES/global.mo'))
    for mo in locales:
        indices.update(k[4:11] for k in mo_read(mo) if k.startswith('IDS_P') and k[6:8] == 'UT')
    catalog = read(root / 'data/arena_battle.json')
    excluded = set(read(root / 'data/arp-roster.json')) | {'3542005456'}
    labels, files, report, aliases = [], {}, {}, {}
    reasons = {'missing compatible launchers', 'torpedo layout retained',
               'extra torpedo alternative unavailable'}
    for sid, row in sorted(audit.items()):
        if not reasons.intersection(row['issues']):
            continue
        check(sid not in excluded, sid)
        ship = package['port'][sid]
        match = gp[row['source']]
        check(ship['name'] == row['name'] and '_ARP_' not in ship['name']
              and match.typeinfo.species == ship['species'], sid)
        parts = records[ship['name']]['$components']
        tree = parts['ShipUpgradeInfo']['$set']
        units = [(key, v['name']) for key, v in ship['modules'].items() if v['type'] == '_Torpedoes']
        added = not units
        if added:
            check('missing compatible launchers' in row['issues'], sid)
            key, = [k for k, u in vars(match.ShipUpgradeInfo).items()
                    if getattr(u, 'ucType', '') == '_Torpedoes']
            uid, name = unit(records, ship, parts, gp[key], used, indices)
            path = MOD / 'gui/lobby/moduletree' / (ship['index'] + '.xml')
            if (root / path).exists():
                panel = ET.parse(root / path).getroot()
                section = panel.find('modules')
                x = max(int(o.get('x')) for o in section) + 1
                ET.SubElement(section, 'module', name=name, x=str(x), y='0')
                check_grid(panel)
                check({o.get('name') for o in section} == set(tree), name)
                ET.indent(panel)
                files[path] = ET.tostring(panel, encoding='utf-8', short_empty_elements=False)
        else:
            (uid, name), = units
        ship_report = report[sid] = dict(name=ship['name'], added=added, unit=uid, hulls={})
        modules = dict(ship['modules'], **routes.get(sid, {}).get('upgrades', {}))
        options = []
        for hid, hull in stats['ships'][sid]['hulls'].items():
            mod = modules[hid]
            ref, choices = resolve(match, mod, 'hull')
            check(row['modules'][hid] == ref, ref)
            torp, = choices['torpedoes']
            part = getattr(match, torp)
            slots = guns(part)
            client_name, = [k for k, v in tree.items() if
                            records.get(k, {}).get('typeinfo', {}).get('species') == 'HullUnit'
                            and bool(v['$set']['prev']) == bool(mod['prev'])]
            components = tree[client_name]['$set']['components']
            client_hull, = components['hull']
            layout = nodes(root / MOD / parts[client_hull]['$set']['model'])
            ammo = ammo_names(slots, gp, records, names, used, labels, classic, aliases)
            log = []
            body = component(slots, classic['PRSC518_Lazo'].A_Torpedoes, part, layout, ammo, choose, log)
            if torp not in options:
                parts[torp] = body
                options.append(torp)
            check(parts[torp] == body, torp)
            components['torpedoes'] = [torp]
            ids = [records[n]['id'] if n in records else classic[n].id for n in ammo]
            patch = bank_for(part, body, gp, layout, ids)
            hull['tubes'][uid] = patch
            for token, meta in patch['meta'].items():
                for field in ('torpedoDepth', 'torpedoVisibility', 'floodProjectiles'):
                    if token not in catalog[field]:
                        package['battle'][field].setdefault(token, meta[field])
            if not mod['prev']:
                bank = patch['bank']
                tag = '/'.join((sid, hid, uid))
                if bank['ignoreClasses']:
                    check(added and len(ammo) == 1, 'Ambiguous deep water filter')
                    overlay['banks'][tag] = bank
                    for token, meta in patch['meta'].items():
                        overlay['projectiles'][token] = {k: v for k, v in meta.items() if k != 'ignoreClasses'}
                else:
                    package['battle']['ships'][sid][hid][uid] = bank
                    overlay['banks'].pop(tag, None)
                if added:
                    g = slots[0][1]
                    labels.append((name, records[name]['index'], '%d mm %dx%d' % (
                        round(g.barrelDiameter * 1000), len(slots), g.numBarrels)))
            ship_report['hulls'][hid] = dict(official=torp, mounts=[int(g.numBarrels) for _, g in slots],
                                             ammo=ammo, visuals=log)
        tree[name]['$set']['components']['torpedoes'] = options
    for mo in locales:
        entries = mo_read(mo)
        for name, index, label in labels:
            for key in (name, index):
                entries.setdefault('IDS_' + key.upper(), label)
        files[mo.relative_to(root)] = mo_write(entries)
    files[CLIENT_PATH] = encode(doc)
    package['clientSha256'] = overlay['clientSha256'] = digest(files[CLIENT_PATH])
    for filename, data in [('ship-extensions', package), ('imported_torpedoes', overlay),
                           ('import-stats', stats)]:
        files[Path('data') / (filename + '.json')] = encode(data)
    for rel, value in files.items():
        path = output / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('official', type=Path)
    parser.add_argument('version')
    parser.add_argument('comparison', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    results = stage(args.server, args.official, args.version, read(args.comparison), args.output)
    (args.output.parent / 'torpedoes.json').write_bytes(encode(results))
    print(len(results), 'ships', sum(len(s['hulls']) for s in results.values()), 'hulls')
