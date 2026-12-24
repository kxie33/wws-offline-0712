"""Stage surface module upgrades and locked previews over an existing 1219756 install."""
import argparse
import copy
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from arp_roster import params
from hiei_ui import mo_read, mo_write
from native_research import arrow, pos
from packages import package_files, require

MOD = Path('client/bin/1219756/res_mods/0.7.12.0')
LOBBY = MOD / 'gui/lobby'
CONTENT = MOD / 'content'
FIELDS = {'_Hull': 'hull', '_Suo': 'fireControl'}
STOCK_LABELS = {'_Hull': '_HULL', '_Suo': '_SUO', '_Engine': '_ENG'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=True, separators=(',', ':'), sort_keys=True).encode('ascii')


def add_unit(records, ship, gp, name, spec, port, used, panel, weapon=None):
    kind = spec['kind']
    field = FIELDS[kind] if kind in FIELDS else kind[1:].lower()
    official = gp[name]
    upgrade = getattr(ship.ShipUpgradeInfo, name)
    require((official.id, official.costXP, official.costCR, upgrade.prev, upgrade.ucType) ==
            (spec['id'], spec['xp'], spec['credits'], spec['previous'], kind)
            and official.costXP > 0 and official.costCR > 0, name)
    require(name not in records and official.id not in used, 'Unit collision: ' + name)
    used.add(official.id)
    # A few 15.08 imports have distinct client and server stock IDs.
    prev, = [int(k) for k, m in port['modules'].items() if m['type'] == kind and not m['prev']]
    parts = records[port['name']]['$components']
    rows = parts['ShipUpgradeInfo']['$set']
    base, = [k for k in rows if k in records and
             records[k]['typeinfo']['species'] == kind[1:] + 'Unit']
    client = copy.deepcopy(records[base])
    require(rows[base]['$set']['prev'] == '', 'Expected stock predecessor: ' + base)
    client.update(id=official.id, name=name, index=official.index,
                  costXP=official.costXP, costCR=official.costCR)
    records[name] = client
    row = rows[name] = copy.deepcopy(rows[base])
    values = row['$set']
    values.update(prev=base, nextShips=[])
    source, = values['components'][field]
    target, = upgrade.components[field]
    require(target not in parts, 'Component already present: ' + target)
    part = parts[target] = copy.deepcopy(parts[source])
    values['components'][field] = [target]
    modern = getattr(ship, target)
    module = dict(name=name, type=kind, costXP=official.costXP, costCR=official.costCR,
                  prev=prev, nextShips=[])
    if kind == '_Hull':
        # Retain the working 0.7.12 mesh, weapon slots, AA and armour geometry.
        module.update(health=int(modern.health), rudder=float(modern.rudderTime))
        part['$set'].update(health=modern.health, rudderTime=modern.rudderTime)
    elif kind == '_Suo':
        require(modern.maxDistCoef > 1, 'Expected upgraded fire control: ' + name)
        module.update(reach=modern.maxDistCoef, sigma=modern.sigmaCountCoef)
        part['$set'].update(maxDistCoef=modern.maxDistCoef, sigmaCountCoef=modern.sigmaCountCoef)
    else:
        require(weapon is not None and kind in ('_Artillery','_Torpedoes'), name)
        weapon(module, part['$set'], modern)
        # Both hulls must allow the stock and upgraded weapon components.
        for key, item in rows.items():
            if key in records and records[key]['typeinfo']['species']=='HullUnit':
                options = item['$set']['components'][field]
                require(options == [source], 'Unexpected weapon options on '+key)
                options.append(target)
    start = pos(panel.find("modules/module[@name='%s']" % base))
    end = (start[0], start[1]+1)
    ET.SubElement(panel.find('modules'), 'module', name=name, x=str(end[0]), y=str(end[1]))
    arrow(panel, base, name, start, end)
    return module


def module_labels(entries, names, labels, stock):
    # Match local ship names even where the regional client uses a pseudonym.
    for key, (code, original, paired) in stock.items():
        title = entries.get('IDS_'+code, code)
        if paired:
            entries[key] = title + ' (A)'
        elif key.endswith('_HULL'):
            entries[key] = title
        elif names.get(original):
            entries[key] = names[original]
    for name, (code, kind) in labels.items():
        key = 'IDS_'+name.upper()
        title = entries.get('IDS_'+code, code)
        suffix = {'_Suo':' FCS II','_Torpedoes':' Torpedoes II','_Artillery':' Artillery II'}
        entries[key] = title + ' (B)' if kind=='_Hull' else names.get(key) or title + suffix[kind]


def extend_panel(panel, routes, sid, additions, modern):
    # Make room below the original stock row, including any side branches.
    for node in panel.find('ships'):
        if pos(node)[1] < 0:
            continue
        child = node.get('shipid')
        route = routes[child]
        require(str(route['parent']) == sid, 'Unexpected child: ' + child)
        edge = panel.find("arrows/arrow[@item1='%s']" % child)
        require(edge is not None and edge.get('item0') == route['source'], 'Broken link: ' + child)
        panel.find('arrows').remove(edge)
        for mid, unit in additions.items():
            if route['code'] in modern[unit['name']]['next']:
                route.update(module=int(mid), source=unit['name'])
        src = route['source']
        start = pos(panel.find("modules/module[@name='%s']" % src))
        x, y = pos(node)
        node.set('y', str(max(2, y+1)))
        arrow(panel, src, child, start, pos(node))
    cells = list(panel.find('modules')) + list(panel.find('ships'))
    require(len(cells) == len(set(map(pos, cells))), 'Layout collision: ' + sid)


def stage(server, official, output):
    server, official, output = server.resolve(strict=True), official.resolve(strict=True), output.resolve()
    require(not output.exists() and not any(output.is_relative_to(p) for p in (server, official)),
            'Use a new directory outside both installations')

    def read(name):
        return json.loads((server / name).read_bytes())

    def write(path, data):
        path = output / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    tree = read('data/modern-tech-tree.json')
    build = tree['build'].split('.')[-1]
    routes = read('data/native-research.json')
    require(routes == read(CONTENT/'native-research.json'), 'Different client and server routes')
    pack = read('data/ship-extensions.json')
    tubes = read('data/imported_torpedoes.json')
    raw = (server/CONTENT/'offline_ships.json').read_bytes()
    require(digest(raw) == pack['clientSha256'] == tubes['clientSha256'], 'Catalog mismatch')
    document = json.loads(raw)
    records = document['records']
    classic = params(server/'client', '1219756')
    gp = params(official, build)['']
    used = {getattr(r, 'id', None) for r in classic.values()} | {r['id'] for r in records.values()}
    used.update(map(int, read('data/items.json')))
    previews, labels, stock, counts = {}, {}, {}, Counter()
    for sid, route in routes.items():
        require('upgrades' not in route, 'Use the pre-upgrade server installation')
        port = pack['port'][sid]
        ref = tree['ships'][route['code']]
        ship = gp[ref['name']]
        require(str(ship.id) == sid and port['name'] == route['name'] and
                ship.name.partition('_')[2] == port['name'].partition('_')[2], route['code'])
        local = port['index']
        dest = MOD/'gui/ship_previews_ds'/(local+'.png')
        if not (server/dest).exists():
            previews[route['code']+'.png'] = dest
        if port['species'] == 'AirCarrier':
            continue
        # Only relabel per-ship generated units. Leave shared 1219756 units alone.
        rows = records[port['name']].get('$components',{}).get('ShipUpgradeInfo',{}).get('$set',{})
        previous = {spec['previous'] for spec in ref['modules'].values() if spec['kind']=='_Hull'}
        for name,spec in ref['modules'].items():
            suffix = STOCK_LABELS.get(spec['kind'])
            if suffix and not spec['previous']:
                for base in rows:
                    if base.startswith(local+'_') and base.endswith(suffix):
                        stock['IDS_'+base.upper()] = (local,'IDS_'+name.upper(),name in previous)
        path = LOBBY/'moduletree'/(local+'.xml')
        panel = ET.parse(server/path).getroot()
        additions = {}
        for name, spec in ref['modules'].items():
            if not spec['previous'] or spec['kind'] not in FIELDS:
                continue
            require(name not in classic, name)
            unit = add_unit(records, ship, gp, name, spec, port, used, panel)
            additions[str(spec['id'])] = unit
            counts[spec['kind']] += 1
            labels[name] = (local, spec['kind'])
        if additions:
            route['upgrades'] = additions
            extend_panel(panel, routes, sid, additions, ref['modules'])
            ET.indent(panel)
            write(path, ET.tostring(panel, encoding='utf-8', short_empty_elements=False))

    for name, (_, _, raw) in package_files(official, build, 'gui', set(previews), 'gui/ship_previews_ds').items():
        require(raw.startswith(b'\x89PNG\r\n\x1a\n') and struct.unpack_from('>II',raw,16)==(214,126), name)
        write(previews[name], raw)
    texts = official/'bin'/build/'res/texts'
    for mo in (server/MOD/'texts').glob('*/LC_MESSAGES/global.mo'):
        locale = mo.parents[1].name
        source = texts/('zh' if locale=='zh_cn' else locale)/'LC_MESSAGES/global.mo'
        names = mo_read(source) if source.exists() else {}
        entries = mo_read(mo)
        module_labels(entries, names, labels, stock)
        write(mo.relative_to(server), mo_write(entries))
    data = encode(document)
    pack['clientSha256'] = tubes['clientSha256'] = digest(data)
    write(CONTENT/'offline_ships.json',data)
    write('data/ship-extensions.json',encode(pack))
    write('data/imported_torpedoes.json',encode(tubes))
    for path in ('data/native-research.json',CONTENT/'native-research.json'):
        write(path,encode(routes))
    print(len(previews),'previews,',counts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('server','official','output'):
        parser.add_argument(arg,type=Path)
    stage(**vars(parser.parse_args()))
