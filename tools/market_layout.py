"""Stage the two v121 research trees without obsolete native gold buttons."""
import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from arena_balance import NATIVE_COAL
from ship_market import OFFERS

LOBBY = Path('client/bin/1219756/res_mods/0.7.12.0/gui/lobby')


def stage(server, output):
    ships = json.loads((server / 'data/ships.json').read_bytes())
    names = {name for name, currency in OFFERS.values() if currency == 'coal'}
    ids = {sid for sid, s in ships.items() if s['index'] in NATIVE_COAL and s['name'] in names}
    if len(ids) != len(NATIVE_COAL):
        raise ValueError('Unexpected native coal ships')
    for filename in ('shipstree.xml', 'shipstree_NA.xml'):
        path = LOBBY / filename
        tree = ET.parse(server / path)
        if any(edge.get(key) in ids for edge in tree.iter('arrow') for key in ('item0', 'item1')):
            raise ValueError('Cannot remove research ships')
        removed = []
        for nation in tree.findall('nation'):
            nodes = nation.find('ships')
            for node in list(nodes):
                if node.get('shipid') in ids:
                    nodes.remove(node)
                    removed.append(node.get('shipid'))
            if nation.get('name') == 'Europe':
                # The Polish destroyer was the only premium in this column.
                types = nation.find('types')
                for title in list(types):
                    if title.get('nameIDS') == 'IDS_PREMIUM' and not any(
                            n.get('x') == title.get('x') for n in nodes):
                        types.remove(title)
        if sorted(removed) != sorted(ids):
            raise ValueError('Expected each native coal ship exactly once')
        (output / path).parent.mkdir(parents=True, exist_ok=True)
        with (output / path).open('xb') as stream:
            tree.write(stream, encoding='utf-8', short_empty_elements=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    stage(args.server, args.output)
