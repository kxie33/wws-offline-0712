"""Stage NA and default native research layouts for the offline 1219756 dock."""
import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from packages import package_files

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from arena_balance import NATIVE_XI_LINKS

BUILD = '1219756'
MOD = Path('res_mods/0.7.12.0')


def connect(tree, origin, child):
    """Use the same vertical edge and end cell as the stock IX -> X path."""
    ships = tree.find('ships')
    arrows = tree.find('arrows')
    if origin is None or ships is None or arrows is None:
        raise ValueError('Missing native research layout for ' + child)
    x, y = origin.attrib['x'], origin.attrib['y']
    start = origin.get('name') or origin.attrib['shipid']
    end = str(int(y) + 1)
    if tree.tag not in ('nation', 'module_tree') or (tree.tag == 'nation' and y != '9'):
        raise ValueError('Expected a tier X origin for ' + child)
    if tree.tag == 'module_tree':
        # Some ships have a second upgrade in a different column.
        end = str(max(int(node.attrib['y']) for node in tree.findall('modules/module')) + 1)
    positions = [dict(x=x, y=y), dict(x=x, y=end)]
    edge = dict(item0=start, item1=child)
    cell = dict(shipid=child, **positions[-1])
    existing = [n.attrib for n in ships if n.get('shipid') == child]
    inbound = [a for a in arrows if a.get('item1') == child]
    if existing or inbound:
        if (existing != [cell] or len(inbound) != 1 or inbound[0].attrib != edge
                or [n.attrib for n in inbound[0]] != positions):
            raise ValueError('Conflicting research link for ' + child)
        return
    if any(s.get('x') == x and s.get('y') == end for s in ships):
        raise ValueError('Occupied research cell for ' + child)
    arrow = ET.SubElement(arrows, 'arrow', edge)
    for position in positions:
        ET.SubElement(arrow, 'cell', position)
    ET.SubElement(ships, 'ship', cell)


def layouts(server):
    client = server / 'client'
    build = client / 'bin' / BUILD
    ui = build / MOD / 'gui/lobby'
    stock = json.loads((server / 'data/ships.json').read_bytes())
    catalog = json.loads((server / 'data/ship-extensions.json').read_bytes())
    trees = {}
    for name in ('shipstree_NA.xml', 'shipstree.xml'):
        path = ui / name
        if not path.exists():
            path = build / 'res/gui/lobby' / name
        trees[Path(name)] = ET.parse(path).getroot()
    names = {stock[str(pid)]['index']+'.xml' for pid, _, _ in NATIVE_XI_LINKS}
    originals = package_files(client, BUILD, 'gui', names, directory='gui/lobby/moduletree')
    for parent, hull, target in NATIVE_XI_LINKS:
        pid, child = str(parent), str(target)
        vessel = stock[pid]
        next_ship = catalog['port'][child]
        spec = catalog['superShips'][child]
        required = vessel['modules'][str(hull)]
        if (spec['predecessor'] != parent or spec['prerequisiteModules'] != [hull]
                or required['type'] != '_Hull' or vessel['level'] != 10
                or next_ship['level'] != 11 or next_ship['group'] != 'upgradeable'
                or next_ship['nation'] != vessel['nation']):
            raise ValueError('Incompatible XI route for ' + child)
        for rel, root in trees.items():
            if root.tag == 'ship_tree':
                nation = root.find("nation[@name='%s']" % vessel['nation'])
                if nation is None:
                    raise ValueError('Missing nation in ' + str(rel))
                connect(nation, nation.find("ships/ship[@shipid='%s']" % pid), child)
        rel = Path('moduletree') / (vessel['index']+'.xml')
        source = ui / rel
        modules = ET.fromstring(source.read_bytes() if source.exists() else originals[rel.name][2])
        connect(modules, modules.find("modules/module[@name='%s']" % required['name']), child)
        trees[rel] = modules
        reverse = ET.parse(ui / 'moduletree' / (next_ship['index']+'.xml'))
        if reverse.find("ships/ship[@shipid='%s']" % pid) is None:
            raise ValueError('Missing XI return link for ' + child)
    return trees


def stage(server, output):
    if output.resolve().is_relative_to(server.resolve()):
        raise ValueError('Stage outside the installation')
    for rel, tree in layouts(server).items():
        path = output / 'gui/lobby' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        ET.indent(tree)
        data = ET.tostring(tree, encoding='utf-8', short_empty_elements=False)
        path.write_bytes(data)
        print(rel, len(data))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    stage(args.server, args.output)
