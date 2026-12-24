"""Stage typed 1219756 module names on imported research panels (Python 3)."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from arp_roster import params
from hiei_ui import mo_read, mo_write
from native_surface_modules import CONTENT, LOBBY, MOD, digest, encode
from packages import require
from regional_research import check_grid

TYPES = dict(ART='UA', HULL='UH', ENG='UE', SUO='US', TORP='UT',
             FIGHTER='UI', TORPEDOBOMBER='UB', DIVEBOMBER='UD', FC='UF')


def typed_name(key, unit, reserved):
    # Stock 1219756 names carry their column type at positions 2 and 3.
    kind = TYPES[key.split('_')[-1]]
    prefix = unit['$template'][:4]
    require(prefix == key[:2] + kind and unit['typeinfo']['type'] == 'Unit', key)
    require(unit['name'] == unit['index'] == key, key)
    for number in range(999, 0, -1):
        index = prefix + '%03d' % number
        if index not in reserved:
            reserved.add(index)
            return index + '_' + key
    raise ValueError('No unused index for ' + prefix)


def repair_panel(panel, parts, mapping):
    rows = parts['ShipUpgradeInfo']['$set']
    modules = panel.find('modules')
    shown = {node.get('name') for node in modules}
    # Four Italian imports have real tubes but omit their stock torpedo cell.
    for key in sorted(set(rows) - shown):
        fields = rows[key]['$set']
        require(key.endswith('_TORP') and not fields['prev'], key)
        component, = fields['components']['torpedoes']
        require(any(k.startswith('HP_') for k in parts[component]['$set']), key)
        x = max(int(node.get('x')) for node in modules) + 1
        ET.SubElement(modules, 'module', name=key, x=str(x), y='0')
    for node in modules:
        key = node.get('name')
        node.set('name', mapping.get(key, key))
    for edge in panel.find('arrows'):
        for attr in ('item0', 'item1'):
            if edge.get(attr) in mapping:
                edge.set(attr, mapping[edge.get(attr)])
    for key, row in list(rows.items()):
        fields = row['$set']
        if fields['prev'] in mapping:
            fields['prev'] = mapping[fields['prev']]
        if key in mapping:
            rows[mapping[key]] = rows.pop(key)
    require({node.get('name') for node in modules} == set(rows), 'Panel and catalog differ')
    require(all(not row['$set']['prev'] or row['$set']['prev'] in rows
                for row in rows.values()), 'Missing prerequisite')
    check_grid(panel)


def stage(server, output):
    server, output = server.resolve(strict=True), output.resolve()
    require(not output.exists() and not output.is_relative_to(server), 'Use a new output folder')
    def read(path):
        return json.loads((server / path).read_bytes())

    client = CONTENT / 'offline_ships.json'
    port = Path('data/ship-extensions.json')
    banks = Path('data/imported_torpedoes.json')
    paths = [Path('data/native-research.json'), CONTENT / 'native-research.json']
    pack, tubes, routes = read(port), read(banks), read(paths[0])
    require(routes == read(paths[1]), 'Route mismatch')
    raw = (server / client).read_bytes()
    require(digest(raw) == pack['clientSha256'] == tubes['clientSha256'], 'Catalog mismatch')
    doc = json.loads(raw)
    records = doc['records']
    panels = {}
    names = set()
    for sid, route in routes.items():
        ship = pack['port'][sid]
        path = LOBBY / 'moduletree' / (ship['index'] + '.xml')
        panel = ET.parse(server / path).getroot()
        if all(n.get('name')[2] == 'U' for n in panel.find('modules')):
            continue
        require(route['name'] == ship['name'], sid)
        parts = records[ship['name']]['$components']
        rows = parts['ShipUpgradeInfo']['$set']
        names.update(k for k in rows if k[2] != 'U')
        panels[path] = panel, parts
    require(names, 'No untyped module names')
    locales = sorted((server / MOD / 'texts').glob('*/LC_MESSAGES/global.mo'))
    require(locales, 'Missing locales')
    reserved = {k[:7] for k in params(server / 'client', '1219756')}
    reserved.update(k[:7] for k in records)
    reserved.update(v.get('index', '') for v in records.values())
    for mo in locales:
        reserved.update(k[4:11] for k in mo_read(mo) if k.startswith('IDS_P') and k[6:7] == 'U')
    mapping = {key: typed_name(key, records[key], reserved) for key in sorted(names)}
    files = {}
    for path, (panel, parts) in panels.items():
        repair_panel(panel, parts, mapping)
        ET.indent(panel)
        files[path] = ET.tostring(panel, encoding='utf-8', short_empty_elements=False)
    for old, new in mapping.items():
        unit = records[new] = records.pop(old)
        unit.update(name=new, index=new[:7])
    for ship in pack['port'].values():
        for module in ship['modules'].values():
            key = module['name']
            if key in mapping:
                module['name'] = mapping[key]
    for route in routes.values():
        if route.get('source') in mapping:
            route['source'] = mapping[route['source']]
            parent = pack['port'][str(route['parent'])]
            source = route['source']
            require(source in records[parent['name']]['$components']['ShipUpgradeInfo']['$set'],
                    route['code'])
            # Client and server can use different numeric IDs for the same stock slot.
            stock = parent['modules'][str(route['module'])]
            require(stock['type'][1:] + 'Unit' == records[source]['typeinfo']['species'], source)
    # Reuse the v118 numeric lookup for stock and upgraded modules alike.
    for panel, parts in panels.values():
        for key in parts['ShipUpgradeInfo']['$set']:
            unit = records[key]
            require(unit.setdefault('offlineResearchID', unit['id']) == unit['id'], key)
    for mo in locales:
        entries = mo_read(mo)
        for old, new in mapping.items():
            text = (entries.get('IDS_' + old.upper()) or
                    entries.get('IDS_' + old[:7] + '_' + old.split('_')[-1]))
            require(text, (mo, old))
            for key in (new.upper(), new[:7]):
                require(entries.setdefault('IDS_' + key, text) == text, key)
        files[mo.relative_to(server)] = mo_write(entries)
    files[client] = encode(doc)
    pack['clientSha256'] = tubes['clientSha256'] = digest(files[client])
    files[port], files[banks] = encode(pack), encode(tubes)
    for path in paths:
        files[path] = encode(routes)
    for path, data in files.items():
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(len(panels), 'panels,', len(mapping), 'typed units,', len(files), 'files')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('output', type=Path)
    stage(**vars(parser.parse_args()))
