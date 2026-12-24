"""Remove empty launcher rows from 1219756 research previews (Python 3)."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from native_surface_modules import CONTENT, LOBBY, digest, encode
from packages import require
from regional_research import check_grid


def empty_launcher(records, ship):
    """Match only a stock torpedo slot with no component on any hull."""
    parts = records[ship['name']].get('$components', {})
    rows = parts.get('ShipUpgradeInfo', {}).get('$set', {})
    candidates = [key for key, row in rows.items()
                  if records.get(key, {}).get('typeinfo', {}).get('species') == 'TorpedoesUnit'
                  and row.get('$set', {}).get('components') == {'torpedoes': []}]
    if not candidates:
        return
    key, = candidates
    values = rows[key]['$set']
    hulls = [row['$set']['components'] for name, row in rows.items()
             if records.get(name, {}).get('typeinfo', {}).get('species') == 'HullUnit']
    require(hulls and all(h.get('torpedoes') == [] and h.get('artillery') for h in hulls), key)
    require(values['prev'] == '' and values['nextShips'] == [] and
            not any(isinstance(r, dict) and r.get('$set', {}).get('prev') == key
                    for r in rows.values()), key)
    mid = str(records[key]['id'])
    unit = ship['modules'][mid]
    require(unit['name'] == key and unit['type'] == '_Torpedoes' and
            not any(unit[k] for k in ('costCR', 'costXP', 'prev', 'nextShips')), key)
    return key


def remove_node(panel, key):
    nodes = panel.find('modules')
    node, = [n for n in nodes if n.get('name') == key]
    require(node.get('y') == '0' and all(int(n.get('x')) < int(node.get('x'))
            for n in nodes if n is not node), key)
    require(all(key not in (a.get('item0'), a.get('item1')) for a in panel.find('arrows')), key)
    nodes.remove(node)
    check_grid(panel)


def stage(server, output):
    server, output = server.resolve(strict=True), output.resolve()
    require(not output.exists() and not output.is_relative_to(server), 'Use a fresh staging folder')
    client = CONTENT / 'offline_ships.json'
    package = Path('data/ship-extensions.json')
    torpedoes = Path('data/imported_torpedoes.json')
    raw = (server / client).read_bytes()
    catalog = json.loads(raw)
    records = catalog['records']
    pack = json.loads((server / package).read_bytes())
    tubes = json.loads((server / torpedoes).read_bytes())
    require(digest(raw) == pack['clientSha256'] == tubes['clientSha256'], 'Mismatched catalog')
    routes = json.loads((server / 'data/native-research.json').read_bytes())
    require(routes == json.loads((server / CONTENT / 'native-research.json').read_bytes()),
            'Mismatched research routes')
    files = {}
    for sid, route in routes.items():
        ship = pack['port'][sid]
        require(ship['name'] == route['name'], sid)
        key = empty_launcher(records, ship)
        if not key:
            continue
        mid = str(records[key]['id'])
        require(not any(k.startswith(sid + '/') for k in tubes['banks']) and
                not any(mid in options for options in pack['battle']['ships'][sid].values()) and
                not any(r.get('source') == key or str(r['module']) == mid
                        for r in routes.values()), key)
        path = LOBBY / 'moduletree' / (ship['index'] + '.xml')
        panel = ET.parse(server / path).getroot()
        remove_node(panel, key)
        # Leave the unit registered for old inventories. The server's existing
        # fixed-loadout mapping transmits only the remaining client slots.
        del records[ship['name']]['$components']['ShipUpgradeInfo']['$set'][key]
        ET.indent(panel)
        files[path] = ET.tostring(panel, encoding='utf-8', short_empty_elements=False)
        print(route['code'], key)
    require(files, 'No empty launcher rows found')
    files[client] = encode(catalog)
    pack['clientSha256'] = tubes['clientSha256'] = digest(files[client])
    files[package] = encode(pack)
    files[torpedoes] = encode(tubes)
    for path, data in files.items():
        dest = output / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    print(len(files) - 3, 'module trees repaired')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('output', type=Path)
    stage(**vars(parser.parse_args()))
