"""Stage numeric price lookup for the Spanish cruiser module previews (Python 3)."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from native_surface_modules import CONTENT, LOBBY, digest, encode
from packages import require


def mark_units(records, route, panel):
    """Use the existing RESEARCH_PRICES lookup without changing any costs or IDs."""
    rows = records[route['name']]['$components']['ShipUpgradeInfo']['$set']
    names = [node.get('name') for node in panel.findall('modules/module')]
    require(len(names) == len(rows) and set(names) == set(rows), route['code'])
    upgrades = route.get('upgrades', {})
    seen = set()
    for key in names:
        unit = records[key]
        mid = unit['id']
        require(unit['name'] == key and unit['typeinfo']['type'] == 'Unit'
                and isinstance(mid, int) and mid > 0, key)
        spec = upgrades.get(str(mid))
        if spec:
            require(spec['name'] == key and rows[key]['$set']['prev'] in rows, key)
            seen.add(str(mid))
        else:
            require(not rows[key]['$set']['prev'], key)
        for field in ('costXP', 'costCR'):
            require(unit[field] == (spec[field] if spec else 0), key)
        require(unit.setdefault('offlineResearchID', mid) == mid, key)
    require(seen == set(upgrades), route['code'])
    return names


def stage(server, output):
    server, output = server.resolve(strict=True), output.resolve()
    require(not output.exists() and not output.is_relative_to(server), 'Use a fresh output folder')
    client = CONTENT / 'offline_ships.json'
    package = Path('data/ship-extensions.json')
    torpedoes = Path('data/imported_torpedoes.json')
    raw = (server / client).read_bytes()
    catalog = json.loads(raw)
    pack = json.loads((server / package).read_bytes())
    tubes = json.loads((server / torpedoes).read_bytes())
    require(digest(raw) == pack['clientSha256'] == tubes['clientSha256'], 'Unpaired catalogs')
    routes = json.loads((server / 'data/native-research.json').read_bytes())
    require(routes == json.loads((server / CONTENT / 'native-research.json').read_bytes()),
            'Unpaired routes')
    marked = set()
    codes = set()
    for sid, route in routes.items():
        if route.get('region') != 'Spain' or not route['parent']:
            continue
        ship = pack['port'][sid]
        require(ship['name'] == route['name'] and str(catalog['records'][ship['name']]['id']) == sid, sid)
        panel = ET.parse(server / LOBBY / 'moduletree' / (ship['index'] + '.xml'))
        marked.update(mark_units(catalog['records'], route, panel))
        codes.add(route['code'])
    require(codes == {'PSSC%d' % i for i in range(102, 111)}, 'Expected Spanish tiers II-X')
    data = encode(catalog)
    require(data != raw, 'Already staged')
    pack['clientSha256'] = tubes['clientSha256'] = digest(data)
    for path, blob in ((client, data), (package, encode(pack)), (torpedoes, encode(tubes))):
        dest = output / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
    print(len(codes), 'ships,', len(marked), 'numeric module price keys')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('output', type=Path)
    stage(**vars(parser.parse_args()))
