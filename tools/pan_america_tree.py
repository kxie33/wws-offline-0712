"""Stage the ten Pan-American cruisers on top of an installed 1219756 tree."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from native_research import BUILD, add_branches, arrow, pos, routes, simple_modules


def stage(server, output):
    server, output = server.resolve(strict=True), output.resolve()
    if output.is_relative_to(server) or output.exists():
        raise ValueError('Choose a new staging directory outside the server')
    overlay = Path('client/bin') / BUILD / 'res_mods/0.7.12.0'
    lobby = overlay / 'gui/lobby'
    content = overlay / 'content'
    manifests = [Path('data/native-research.json'), content / 'native-research.json']

    def read(path):
        return json.loads((server / path).read_bytes())

    old = read(manifests[0])
    if old != read(manifests[1]):
        raise ValueError('Mismatched research manifests')
    pack = read('data/ship-extensions.json')
    ships = pack['port']
    plan = routes(read('data/modern-tech-tree.json'), read('data/ships.json'), pack, {'Pan_America'})
    line = sorted(plan, key=lambda sid: ships[sid]['level'])
    if len(line) != 10 or set(line).intersection(old):
        raise ValueError('Expected ten disconnected cruisers')
    records = read(content / 'offline_ships.json')['records']
    layouts, panels = {}, {}
    for level, sid in enumerate(line, 1):
        ship, row = ships[sid], plan[sid]
        code = 'PVSC%03d' % (100 + level)
        if (row['code'] != code or ship['index'] != code or ship['level'] != level
                or ship['species'] != 'Cruiser' or ship['costGold'] <= 0 or not ship['permoflages']
                or row['parent'] != (int(line[level-2]) if level > 1 else 0)):
            raise ValueError('Unexpected ship or prerequisite: ' + code)
        row['keepShop'] = True
        path = lobby / 'moduletree' / (code + '.xml')
        if (server / path).exists():
            raise ValueError('Existing local module panel: ' + code)
        panel = simple_modules(ship, records[ship['name']])
        panels[sid] = layouts[path] = panel
        if not row['parent']:
            continue
        parent = str(row['parent'])
        prev = panels[parent]
        hull = ships[parent]['modules'][str(row['module'])]
        source = hull['name']
        node = prev.find("modules/module[@name='%s']" % source)
        if hull['type'] != '_Hull' or node is None:
            raise ValueError('Missing client prerequisite: ' + source)
        row['source'] = source
        x, y = pos(node)
        ET.SubElement(panel.find('ships'), 'ship', shipid=parent, x='1', y='-1')
        ET.SubElement(prev.find('ships'), 'ship', shipid=sid, x=str(x), y=str(y+1))
        arrow(prev, source, sid, (x, y), (x, y+1))

    for filename in ('shipstree.xml', 'shipstree_NA.xml'):
        path = lobby / filename
        tree = ET.parse(server / path).getroot()
        if (tree.find("nation[@name='Pan_America']") is not None or
                any(node.get('shipid') in plan for node in tree.findall('nation/ships/ship'))):
            raise ValueError('Conflicting branch in ' + filename)
        nation = ET.SubElement(tree, 'nation', name='Pan_America')
        for name in ('arrows', 'ships', 'types'):
            ET.SubElement(nation, name)
        add_branches(tree, plan, ships)
        layouts[path] = tree

    payload = json.dumps(dict(old, **plan), sort_keys=True, separators=(',', ':')).encode('ascii')
    for path in manifests:
        (output / path).parent.mkdir(parents=True, exist_ok=True)
        (output / path).write_bytes(payload)
    for path, root in layouts.items():
        ET.indent(root)
        (output / path).parent.mkdir(parents=True, exist_ok=True)
        (output / path).write_bytes(ET.tostring(root, encoding='utf-8', short_empty_elements=False))
    print('Preserved %d routes, staged %d cruisers and %d layouts' % (len(old), len(plan), len(layouts)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    stage(args.server, args.output)
