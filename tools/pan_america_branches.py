"""Extend the v120 Pan-American cruiser page with the two missing surface lines."""
import argparse
import json
from pathlib import Path
import struct
from xml.etree import ElementTree as ET

from arp_roster import params
from hiei_ui import mo_read, mo_write
from module_headers import typed_name, repair_panel
from native_research import simple_modules, arrow, pos
from native_surface_modules import CONTENT, LOBBY, MOD, add_unit, digest, encode, module_labels
from packages import package_files, require
from regional_pages import branch_layout, country, ship_ids
from regional_research import check_grid

BRANCHES = ('PVSD013 PVSD014 PVSD015 PVSD016 PVSD017 PVSD018 PVSD019 PVSD010 '
            'PVSB018 PVSB019 PVSB010').split()


def connect(routes, tree, port, records, panels):
    for code in BRANCHES:
        ref = tree[code]
        sid = str(ref['id'])
        (parent, required), = ref['parents'].items()
        pid = str(tree[parent]['id'])
        spec, = [m for m in tree[parent]['modules'].values()
                 if m['id'] in required and code in m['next']]
        panel = panels[pid]
        if spec['previous']:
            mid = spec['id']
            name = routes[pid]['upgrades'][str(mid)]['name']
        else:
            mid, = [int(key) for key, unit in port[pid]['modules'].items()
                    if unit['type'] == spec['kind'] and not unit['prev']]
            name, = [n.get('name') for n in panel.find('modules')
                     if records[n.get('name')]['id'] == mid]
        routes[sid].update(parent=int(pid), module=mid, source=name)
        start = pos(panel.find("modules/module[@name='%s']" % name))
        ET.SubElement(panel.find('ships'), 'ship', shipid=sid, x=str(start[0]), y='2')
        arrow(panel, name, sid, start, (start[0], 2))
        ET.SubElement(panels[sid].find('ships'), 'ship', shipid=pid, x='1', y='-1')
    for panel in panels.values():
        check_grid(panel)


def stage(server, official, output):
    server, official = server.resolve(strict=True), official.resolve(strict=True)
    output = output.resolve()
    require(not output.exists() and not any(output.is_relative_to(p) for p in (server, official)),
            'Use a new output directory')

    def read(path):
        return json.loads((server / path).read_bytes())

    catalog = read('data/modern-tech-tree.json')
    build = catalog['build'].split('.')[-1]
    tree = catalog['ships']
    res = official / 'bin' / build / 'res'
    manifests = [Path('data/native-research.json'), CONTENT / 'native-research.json']
    routes = read(manifests[0])
    require(routes == read(manifests[1]), 'Route mismatch')
    client = CONTENT / 'offline_ships.json'
    pack = read('data/ship-extensions.json')
    port = pack['port']
    tubes = read('data/imported_torpedoes.json')
    raw = (server / client).read_bytes()
    require(pack['clientSha256'] == tubes['clientSha256'] == digest(raw), 'Catalog mismatch')
    doc = json.loads(raw)
    records = doc['records']
    classic = params(server / 'client', '1219756')
    gp = params(official, build)['']
    used = {r['id'] for r in records.values()} | set(map(int, read('data/items.json')))
    used.update(getattr(v, 'id', None) for v in classic.values())
    locales = sorted((server / MOD / 'texts').glob('*/LC_MESSAGES/global.mo'))
    reserved = {k[:7] for k in classic} | {k[:7] for k in records}
    for mo in locales:
        reserved.update(k[4:11] for k in mo_read(mo) if k.startswith('IDS_P') and k[6:7] == 'U')
    files, panels, previews, labels, stock, renamed = {}, {}, {}, {}, {}, {}
    for code in ('PVSC103', 'PVSC107'):
        sid = str(tree[code]['id'])
        panels[sid] = ET.parse(server / LOBBY / 'moduletree' / (code + '.xml')).getroot()
    for code in BRANCHES:
        ref = tree[code]
        sid = str(ref['id'])
        ship = port[sid]
        local = ship['index']
        record = records[ship['name']]
        require(sid not in routes and ship['nation'] == 'USA' and ship['group'] == 'special'
                and ref['nation'] == 'Pan_America' and ref['tier'] == ship['level']
                and ref['species'] == ship['species'] and record['id'] == ref['id']
                and ref['name'].partition('_')[2] == ship['name'].partition('_')[2], code)
        require(not (server / LOBBY / 'moduletree' / (local + '.xml')).exists(), code)
        for folder in ('ship_icons', 'ship_previews'):
            require((server / MOD / 'gui' / folder / (local + '.png')).is_file(), local)
        previews[code + '.png'] = MOD / 'gui/ship_previews_ds' / (local + '.png')
        panel = panels[sid] = simple_modules(ship, record)
        route = routes[sid] = dict(name=ship['name'], code=code, xp=ref['xp'], credits=ref['credits'],
                                   keepShop=True, nation='Pan_America', region='Pan_America')
        parts = record['$components']
        rows = parts['ShipUpgradeInfo']['$set']
        mapping = {key: typed_name(key, records[key], reserved) for key in sorted(rows)}
        for name, spec in ref['modules'].items():
            kind = spec['kind']
            if spec['previous']:
                require(kind in ('_Suo', '_Hull') and name not in classic, name)
                unit = add_unit(records, gp[ref['name']], gp, name, spec, ship, used, panel)
                route.setdefault('upgrades', {})[str(spec['id'])] = unit
                labels[name] = (local, kind)
            else:
                key, = [m['name'] for m in ship['modules'].values() if m['type'] == kind]
                paired = kind == '_Hull' and any(u['previous'] == name for u in ref['modules'].values())
                stock['IDS_' + key] = (local, 'IDS_' + name.upper(), paired)
        repair_panel(panel, parts, mapping)
        for unit in ship['modules'].values():
            old = unit['name']
            new = unit['name'] = mapping[old]
            row = records[new] = records.pop(old)
            row.update(name=new, index=new[:7])
        renamed.update(mapping)
        for key in rows:
            records[key]['offlineResearchID'] = records[key]['id']
    connect(routes, tree, port, records, panels)
    for sid, panel in panels.items():
        ET.indent(panel)
        path = LOBBY / 'moduletree' / (port[sid]['index'] + '.xml')
        files[path] = ET.tostring(panel, encoding='utf-8', short_empty_elements=False)
    group = {k for k, r in routes.items() if r['code'].startswith(('PVSC', 'PVSB', 'PVSD'))}
    require(len(group) == 21, 'Expected three Pan-American lines')
    edges = [(str(routes[k]['parent']), k) for k in group if routes[k]['parent']]
    for filename, realm in [('shipstree.xml','ASIA'), ('shipstree_NA.xml','NA')]:
        path = LOBBY / filename
        root = ET.parse(server / path).getroot()
        old = country(root, 'Pan_America')
        modern = ET.parse(res / 'gui/lobby' / ('shipstree_' + realm + '.xml'))
        new = branch_layout(country(modern, 'Pan_America'), group, edges)
        require(ship_ids(old) < group and len(ship_ids(old)) == 10, 'Unexpected original page')
        root[list(root).index(old)] = new
        ids = [n.get('shipid') for n in root.findall('nation/ships/ship')]
        require(len(ids) == len(set(ids)), 'Duplicated ships')
        ET.indent(root)
        files[path] = ET.tostring(root, encoding='utf-8', short_empty_elements=False)
    for key, (_, _, data) in package_files(official, build, 'gui', set(previews), 'gui/ship_previews_ds').items():
        require(not (server / previews[key]).exists() and struct.unpack_from('>II', data, 16) == (214,126), key)
        files[previews[key]] = data
    english = mo_read(res / 'texts/en/LC_MESSAGES/global.mo')
    for mo in locales:
        locale = mo.parents[1].name
        source = res / 'texts' / ('zh' if locale == 'zh_cn' else locale) / 'LC_MESSAGES/global.mo'
        names = mo_read(source) if source.exists() else english
        entries = mo_read(mo)
        module_labels(entries, names, labels, stock)
        for old, new in renamed.items():
            value = entries.get('IDS_' + old) or english[stock['IDS_' + old][1]]
            entries['IDS_' + new] = entries['IDS_' + new[:7]] = value
        files[mo.relative_to(server)] = mo_write(entries)
    files[client] = encode(doc)
    pack['clientSha256'] = tubes['clientSha256'] = digest(files[client])
    files[Path('data/ship-extensions.json')] = encode(pack)
    files[Path('data/imported_torpedoes.json')] = encode(tubes)
    for path in manifests:
        files[path] = encode(routes)
    for path, data in files.items():
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(len(files), 'files,', len(previews), 'additional ships,', len(labels), 'upgrades')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('server','official','output'):
        parser.add_argument(key, type=Path)
    stage(**vars(parser.parse_args()))
