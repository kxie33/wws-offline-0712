"""Stage the European and Dutch pages from the player's 15.11 XML (Python 3)."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from hiei_ui import mo_read, mo_write
from native_surface_modules import CONTENT, LOBBY, MOD, encode
from packages import package_files, require
from regional_research import check_grid

NATIONS = {'Europe': 24, 'Netherlands': 13}


def country(root, name):
    result, = [n for n in root.findall('nation') if n.get('name') == name]
    return result


def ship_ids(panel):
    return {n.get('shipid') for n in panel.find('ships')}


def branch_layout(source, ids, edges):
    """Retain the official bends, column labels and coordinates of available ships."""
    panel = deepcopy(source)
    for node in list(panel.find('ships')):
        if node.get('shipid') not in ids:
            panel.find('ships').remove(node)
    require(ship_ids(panel) == ids, 'Missing official ship')
    arrows = panel.find('arrows')
    for edge in list(arrows):
        if edge.get('item0') not in ids or edge.get('item1') not in ids:
            arrows.remove(edge)
    require(Counter((a.get('item0'), a.get('item1')) for a in arrows) == Counter(edges),
            'Official arrows disagree with playable prerequisites')
    check_grid(panel)
    return panel


def replace_pages(root, modern, routes):
    before = Counter(n.get('shipid') for n in root.findall('nation/ships/ship'))
    poland = country(root, 'Poland')
    germany = country(root, 'Germany')
    groups = {}
    for region, count in NATIONS.items():
        group = {k for k, r in routes.items() if r.get('region') == region}
        require(len(group) == count and group <= set(before), region)
        groups[region] = group
        # Keep the existing Polish premium destroyer in the official Europe column.
        ids = group | {'3769513264'} if region == 'Europe' else group
        if region == 'Europe':
            require(ship_ids(poland) == ids, 'Unexpected Polish layout')
        else:
            require(group <= ship_ids(germany), 'Dutch line absent from Germany')
        edges = [(str(routes[k]['parent']), k) for k in group if routes[k]['parent']]
        root.append(branch_layout(country(modern, region), ids, edges))
    root.remove(poland)

    # Close the two Dutch columns before the original German premium section.
    dutch = groups['Netherlands']
    for node in list(germany.find('ships')):
        if node.get('shipid') in dutch:
            require(node.get('x') in ('16','18'), 'Unexpected Dutch position')
            germany.find('ships').remove(node)
    for edge in list(germany.find('arrows')):
        if edge.get('item0') in dutch and edge.get('item1') in dutch:
            germany.find('arrows').remove(edge)
    types = germany.find('types')
    types.remove(types.find("type[@nameIDS='IDS_OFFLINE_NETHERLANDS']"))
    for cell in list(types) + list(germany.find('ships')) + germany.findall('arrows/arrow/cell'):
        if int(cell.get('x')) >= 20:
            cell.set('x', str(int(cell.get('x')) - 4))
    check_grid(germany)
    order = [n.get('name') for n in modern.findall('nation')]
    require(Counter(n.get('name') for n in root.findall('nation')) == Counter(order),
            'Unexpected country list')
    root[:] = sorted(root, key=lambda n: order.index(n.get('name')))
    require(Counter(n.get('shipid') for n in root.findall('nation/ships/ship')) == before,
            'Changed existing ships')


def stage(server, official, output):
    server, official = server.resolve(strict=True), official.resolve(strict=True)
    output = output.resolve()
    require(not output.exists() and not any(output.is_relative_to(p) for p in (server, official)),
            'Use a new output folder')
    build = json.loads((server / 'data/modern-tech-tree.json').read_bytes())['build'].split('.')[-1]
    res = official / 'bin' / build / 'res'
    manifests = [Path('data/native-research.json'), CONTENT / 'native-research.json']
    routes, mirror = [json.loads((server / p).read_bytes()) for p in manifests]
    require(routes == mirror, 'Mismatched routes')
    for row in routes.values():
        if row.get('region') in NATIONS:
            require('nation' not in row, 'Already migrated')
            row['nation'] = row['region']
    files = {p: encode(routes) for p in manifests}
    for filename, realm in [('shipstree.xml','ASIA'), ('shipstree_NA.xml','NA')]:
        path = LOBBY / filename
        root = ET.parse(server / path).getroot()
        modern = ET.parse(res / 'gui/lobby' / ('shipstree_' + realm + '.xml')).getroot()
        replace_pages(root, modern, routes)
        ET.indent(root)
        files[path] = ET.tostring(root, encoding='utf-8', short_empty_elements=False)
    for size in ('small', 'big', 'tiny', 'tree'):
        folder = 'gui/nation_flag_tree' if size == 'tree' else 'gui/nation_flags/' + size
        names = {('' if size == 'tree' else 'flag_') + n + '.png' for n in NATIONS}
        for name, (_, _, raw) in package_files(official, build, 'gui', names, folder).items():
            path = MOD / folder / name
            require(not (server / path).exists() and raw.startswith(b'\x89PNG\r\n\x1a\n'), name)
            files[path] = raw
    for mo in (server / MOD / 'texts').glob('*/LC_MESSAGES/global.mo'):
        locale = mo.parents[1].name
        reference = res / 'texts' / locale / 'LC_MESSAGES/global.mo'
        names = mo_read(reference) if reference.is_file() else {}
        entries = mo_read(mo)
        for nation, cn in [('Europe','欧洲'), ('Netherlands','荷兰')]:
            key = 'IDS_' + nation.upper()
            title = entries['IDS_OFFLINE_' + nation.upper()].split(' · ')[0]
            entries[key] = cn if locale.startswith('zh') else names.get(key) or title or nation
        data = mo_write(entries)
        if data != mo.read_bytes():
            files[mo.relative_to(server)] = data
    for path, data in files.items():
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(len(files), 'files, 13 nations,', sum(NATIONS.values()), 'research ships moved')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('server','official','output'):
        parser.add_argument(key, type=Path)
    stage(**vars(parser.parse_args()))
