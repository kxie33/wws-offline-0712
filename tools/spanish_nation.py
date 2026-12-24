"""Stage a separate Spain page on the local v114 research tree (Python 3)."""
import argparse
from collections import Counter
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from hiei_ui import mo_read, mo_write
from native_surface_modules import MOD, CONTENT, LOBBY, encode
from packages import package_files, require
from regional_research import check_grid


def move_branch(tree, ids):
    """Move, never duplicate, the single Spanish column and its internal edges."""
    require(tree.find("nation[@name='Spain']") is None, 'Spain already present')
    italy = tree.find("nation[@name='Italy']")
    section = ET.fromstring('<nation name="Spain"><arrows/><ships/><types/></nation>')
    tree.insert(list(tree).index(italy)+1,section)
    ships = italy.find('ships')
    column, = [int(n.get('x')) for n in ships if n.get('shipid')==ids[0]]
    for tier,sid in enumerate(ids):
        node = ships.find("ship[@shipid='%s']"%sid)
        require(node is not None and int(node.get('y'))==tier and int(node.get('x'))==column,sid)
        ships.remove(node)
        node.set('x','0')
        section.find('ships').append(node)
    links = list(zip(ids,ids[1:]))
    arrows = italy.find('arrows')
    for edge in list(arrows):
        pair = (edge.get('item0'),edge.get('item1'))
        if not set(ids).intersection(pair):
            continue
        links.remove(pair)
        arrows.remove(edge)
        for cell in edge:
            require(int(cell.get('x'))==column,'Unexpected Spanish turn')
            cell.set('x','0')
        section.find('arrows').append(edge)
    require(not links,'Missing Spanish link')
    labels = italy.find('types')
    label, = [n for n in labels if n.get('nameIDS')=='IDS_OFFLINE_SPAIN']
    labels.remove(label)
    ET.SubElement(section.find('types'),'type',id='1',nameIDS='IDS_CRUISER',x='0',y='-1')
    for node in list(ships)+list(labels)+italy.findall('arrows/arrow/cell'):
        x = int(node.get('x'))
        if x>column:
            node.set('x',str(x-2))
    check_grid(italy)
    check_grid(section)


def stage(server,official,output):
    server,official,output = server.resolve(strict=True),official.resolve(strict=True),output.resolve()
    require(not output.exists() and not any(output.is_relative_to(p) for p in (server,official)),
            'Use a fresh staging folder')
    files = {}
    manifests = [Path('data/native-research.json'),CONTENT/'native-research.json']
    plan,mirror = [json.loads((server/p).read_bytes()) for p in manifests]
    require(plan==mirror,'Unpaired native routes')
    branch = {r['code']:sid for sid,r in plan.items() if r.get('region')=='Spain'}
    ids = [branch['PSSC%d'%i] for i in range(101,111)]
    require(len(branch)==len(ids)==10 and len(set(ids))==10,'Expected 10 distinct Spanish cruisers')
    for i,sid in enumerate(ids):
        row = plan[sid]
        require(row['parent']==(int(ids[i-1]) if i else 0) and 'nation' not in row,sid)
        row['nation'] = 'Spain'
    for path in manifests:
        files[path] = encode(plan)
    for filename in ('shipstree.xml','shipstree_NA.xml'):
        path = LOBBY/filename
        tree = ET.parse(server/path).getroot()
        count = len(tree.findall('nation'))
        require(count==11,'Expected the v114 eleven-page layout')
        before = Counter(n.get('shipid') for n in tree.findall('nation/ships/ship'))
        move_branch(tree,ids)
        require(Counter(n.get('shipid') for n in tree.findall('nation/ships/ship'))==before,'Changed ships')
        ET.indent(tree)
        files[path] = ET.tostring(tree,encoding='utf-8',short_empty_elements=False)
    # Leave the shared research controller and its native repeat bindings
    # untouched. The v115 fallback could blank every nation's ship list.
    build = json.loads((server/'data/modern-tech-tree.json').read_bytes())['build'].split('.')[-1]
    for size in ('small','big','tiny','tree'):
        folder = 'gui/nation_flag_tree' if size=='tree' else 'gui/nation_flags/'+size
        name = 'Spain.png' if size=='tree' else 'flag_Spain.png'
        path = MOD/folder/name
        require(not (server/path).exists(),'Existing local flag '+str(path))
        raw = package_files(official,build,'gui',{name},folder)[name][-1]
        require(raw.startswith(b'\x89PNG\r\n\x1a\n'),name)
        files[path] = raw
    for mo in (server/MOD/'texts').glob('*/LC_MESSAGES/global.mo'):
        locale = mo.parents[1].name
        entries = mo_read(mo)
        title = entries.get('IDS_OFFLINE_SPAIN','').split(' · ')[0]
        entries['IDS_SPAIN'] = '西班牙' if locale.startswith('zh') else title or 'Spain'
        data = mo_write(entries)
        if data!=mo.read_bytes():
            files[mo.relative_to(server)] = data
    for path,data in files.items():
        target = output/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
    print('Spain:',len(ids),'ships,',len(files),'files, two native trees, stock dock')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('server','official','output'):
        parser.add_argument(key,type=Path)
    stage(**vars(parser.parse_args()))
