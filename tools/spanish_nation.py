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


def replace(text, old, new, count=1):
    require(text.count(old)==count,'Unexpected 1219756 binding: '+old)
    return text.replace(old,new)


def patch_dock(raw,ids,original_count):
    """Supply native controls if the old controller omits a non-enumerated nation.

    A real controller-provided Spain button takes precedence. The alternate
    button feeds the same ShipTreeElement class the original numeric IDs.
    No new client type codes or independent copies of the ships are needed.
    """
    source = raw.decode('utf-8')
    nl = '\r\n' if '\r\n' in source else '\n'
    source = source.replace('\r\n','\n')

    def block(name):
        key = '<block className="'+name+'">'
        require(source.count(key)==1, name)
        start = source.index(key)
        end = '\n\t</block>'
        return source[start:source.index(end,start)+len(end)]

    original = block('NationButton')
    click = """<bind name="event" value="'buttonClick'; onNationButtonClick; labelTF"/>"""
    event = """<bind name="dispatch" value="'buttonClick'; 'offlineNationChanged'; {_spanishTab: %s}"/>"""
    extra = replace(original,'className="NationButton"','className="OfflineSpainButton"')
    extra = replace(extra,click,event%'true',2)
    regular = replace(original,click,click+'\n\t\t\t'+event%'false',2)
    source = replace(source,original,regular+'\n\t'+extra)
    inset = block('ShipResearchInset')
    marker = '<bind name="controller" value="lesta.dialogs.dock.controllers.ControllerResearchInset"/>'
    panel = replace(inset,marker,marker+"""
        <bind name="var" value="{_spanishTab: false}"/>
        <bind name="catch" value="'offlineNationChanged'"/>
        <bind name="watch" value="'_treeCountry'; _spanishTab ? 'Spain' : currentNationName"/>""")
    panel = replace(panel,'_currentNationName: currentNationName','_currentNationName: _treeCountry')
    buttons = """<bind name="repeat" value="nations; 'NationButton'; {currentNationName: currentNationName, onNationButtonClick: onNationButtonClick}"/>"""
    panel = replace(panel,buttons,"""<block>
                <bind name="repeat" value="nations; 'NationButton'; {currentNationName: _treeCountry, onNationButtonClick: onNationButtonClick}"/>
            </block>
            <block>
                <bind name="instance" value="'OfflineSpainButton'; nations.length == %d ? {labelTF: 'Spain', currentNationName: _treeCountry} : null"/>
            </block>""" % original_count)
    nodes = ', '.join('{shipId: %s, x: 0, y: %d}'%(sid,i) for i,sid in enumerate(ids))
    panel = replace(panel,"currentTreeNodes; 'ShipTreeElement'",
                    "(_spanishTab ? ["+nodes+"] : currentTreeNodes); 'ShipTreeElement'")
    panel = replace(panel,"currentBranchTypes; 'BranchTypeLabel'",
                    "(_spanishTab ? [{x: 0, y: -1, nameIDS: 'IDS_CRUISER'}] : currentBranchTypes); 'BranchTypeLabel'")
    panel = replace(panel,'(maxNodesHorizontal + 1) * blockWidth',
                    '(_spanishTab ? 2 : (maxNodesHorizontal + 1)) * blockWidth',2)
    panel = replace(panel,'(maxNodesHorizontal &gt; 10 ?', '(!_spanishTab &amp;&amp; maxNodesHorizontal &gt; 10 ?')
    arrows = '<bind name="controller" value="lesta.dialogs.dock.controllers.ControllerArrowsPainter;'
    panel = replace(panel,arrows,'<bind name="visible" value="!_spanishTab"/>\n\t\t\t\t\t'+arrows)
    # Only the alternate presentation needs its own connector marks.
    connector = """<block>
                    <style>
                        <position value="absolute"/>
                        <hitTest value="false"/>
                        <width value="2px"/>
                        <height value="12px"/>
                        <backgroundColor value="0x99FFFFFF"/>
                    </style>
                    <bind name="visible" value="_spanishTab"/>
                    <bind name="left" value="blockWidth - 1"/>
                    <bind name="top" value="54 + blockHeight * %d"/>
                </block>"""
    marker = '\n\t\t\t\t<block>\n\t\t\t\t\t<bind name="visible" value="!_spanishTab"/>'
    panel = replace(panel,marker,''.join('\n\t\t\t\t'+connector%i for i in range(1,len(ids)))+marker)
    updated = replace(source,inset,panel).replace('\n',nl).encode('utf-8')
    ET.fromstring(updated)
    return updated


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
    dock = MOD/'gui/unbound/dock.xml'
    files[dock] = patch_dock((server/dock).read_bytes(),ids,count)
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
    print('Spain:',len(ids),'ships,',len(files),'files, two native trees and one dock')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('server','official','output'):
        parser.add_argument(key,type=Path)
    stage(**vars(parser.parse_args()))
