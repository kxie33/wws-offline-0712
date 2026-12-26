"""Build old-client UI resources for the locally converted superships."""
from pathlib import Path
from io import BytesIO
from xml.etree import ElementTree as ET
import json
import struct
from PIL import Image

from locale_mo import mo_read, mo_write
from ship_asset_builder import Packages, ROOT, CACHE, MODERN, BUILD, check, write, xml, add
from convert_superships import STAGE, PERMANENT, read, DECK_TYPES


def translations(package):
    old=ROOT/'server/client/bin/1219756/res/texts/zh_cn/LC_MESSAGES/global.mo'
    current=mo_read(old)
    modern=mo_read(MODERN/'bin'/BUILD/'res/texts/zh_sg/LC_MESSAGES/global.mo')
    keys=set()
    client=read(STAGE/'content/offline_ships.json')
    for name,row in client['records'].items():
        if '$template' not in row and '$base' not in row:
            continue
        keys.add('IDS_'+name.upper())
        if row.get('index'):
            keys.add('IDS_'+row['index'].upper())
        for component in row.get('$components',{}).values():
            if not isinstance(component,dict):
                continue
            for hp,mount in component.get('$set',{}).items():
                if hp.startswith('HP_') and '$set' in mount and 'name' in mount['$set']:
                    keys.add('IDS_'+mount['$set']['name'].upper())
    for key in keys:
        if key in modern and key not in current:
            current[key]=modern[key]
    for crew in package.get('azurCrews',{}).values():
        for prefix in ('IDS_', 'IDS_SOUND_MOD_AZUR_LANE_'):
            key = prefix+crew['person'].upper()
            current[key] = modern[key]
    for sid,ship in package['port'].items():
        if sid in package['superShips']:
            continue
        prefix='IDS_'+ship['index'].upper()
        title=modern.get(prefix)
        check(bool(title),'Missing ship translation '+prefix)
        current[prefix]=title
        current['IDS_'+ship['name'].upper()]=title
        for suffix in ('_FULL','_DESCR','_NUMBER','_YEAR','_SHORT'):
            key=prefix+suffix
            if key in modern:
                current[key]=modern[key]
        for suffix in ('_FULL','_SHORT'):
            current.setdefault(prefix+suffix,title)
    for sid,extra in package['superShips'].items():
        ship=package['port'][sid]
        prefix='IDS_'+ship['index']
        title=modern.get(prefix) or extra.get('alias') or extra['title']
        for suffix in ('','_FULL','_DESCR','_NUMBER','_YEAR','_SHORT'):
            k=prefix+suffix
            if k in modern:
                current[k]=modern[k]
        current[prefix]=current[prefix+'_FULL']=title
        current.setdefault(prefix+'_SHORT',extra['shipName'][:5].upper())
        for unit in ship['modules'].values():
            k='IDS_'+unit['name'].upper()
            if unit['type'] in DECK_TYPES:
                current[k]={'_FlightControl':'RTS 飞行控制','_Fighter':'RTS 战斗机',
                    '_DiveBomber':'RTS 俯冲轰炸机','_TorpedoBomber':'RTS 鱼雷机'}[unit['type']]
            current.setdefault(k,title)
    current['IDS_'+PERMANENT.upper()]='超级战舰永久涂装'
    current['IDS_'+PERMANENT.upper()+'_DESCRIPTION']='为这艘超级战舰设计的永久涂装。购买后可在本舰反复安装。'
    current['IDS_GAMEMODE_OFFLINE_ARMS_RACE_TITLE']='军备竞赛'
    current['IDS_GAMEMODE_OFFLINE_ARMS_RACE_DESCRIPTION']=(
        '夺取增益区，强化全队。8 分钟后争夺中央区域，率先达到 %(score_count)s %(score_plural)s 的队伍获胜。')
    out=STAGE/'texts/zh_cn/LC_MESSAGES/global.mo'
    write(out,mo_write(current))
    check(mo_read(out)==current,'Translation round trip failed')


def module_tree(ship,extra):
    root=ET.Element('module_tree')
    arrow=ET.SubElement(root,'arrows')
    modules=ET.SubElement(root,'modules')
    ships=ET.SubElement(root,'ships')
    slots=['_FlightControl','_Hull','_Fighter','_TorpedoBomber','_DiveBomber','_Engine'] if ship['species']=='AirCarrier' else [
        '_Artillery','_Hull','_Torpedoes','_Suo','_Engine']
    slots=[k for k in slots if any(u['type']==k for u in ship['modules'].values())]
    for mod in sorted(ship['modules'].values(),key=lambda x:(slots.index(x['type']),x['prev'])):
        x=str(slots.index(mod['type']))
        parent=mod['prev']
        if parent:
            a=ET.SubElement(arrow,'arrow',item0=ship['modules'][str(parent)]['name'],item1=mod['name'])
            for y in ('0','1'):
                ET.SubElement(a,'cell',x=x,y=y)
        ET.SubElement(modules,'module',name=mod['name'],x=x,y='1' if parent else '0')
    if extra['predecessor']:
        ET.SubElement(ships,'ship',shipid=str(extra['predecessor']),x='1',y='-1')
    return xml(root)


def dock_upgrades():
    """Constrain the picker to the available space. Hover tips stay short."""
    name = 'gui/unbound/dock.xml'
    stock = Packages(ROOT/'server/client', '1219756', ('gui',)).get(name)
    # Preserve the unbound expressions and the exact bytes of all unrelated blocks.
    text = stock.decode('utf-8').replace('\r\n','\n')
    picker = """\t\t\t<block>
\t\t\t\t<style>
\t\t\t\t\t<width value="100%"/>
\t\t\t\t</style>
\t\t\t\t<bind name="repeat" value="list; 'ModernizationSlotInfotipItem'"/>
\t\t\t</block>"""
    scroll = """\t\t\t<block>
\t\t\t\t<styleClass value="$DefaultScrollBar"/>
\t\t\t\t<style>
\t\t\t\t\t<width value="100%"/>
\t\t\t\t\t<maxHeight value="350"/>
\t\t\t\t\t<overflow value="scroll"/>
\t\t\t\t</style>
\t\t\t\t<block>
\t\t\t\t\t<style>
\t\t\t\t\t\t<width value="100%"/>
\t\t\t\t\t</style>
\t\t\t\t\t<bind name="repeat" value="list; 'ModernizationSlotInfotipItem'"/>
\t\t\t\t</block>
\t\t\t</block>"""
    tip = """<bind name="repeat" value="list; 'ModernizationSlotInfotipItem'; {_showInTooltip: true}"/>"""
    # The 1219756 client looks up precompiled bindings by their exact text.
    # Leave click, tooltip, pricing, context menu and repeat expressions intact.
    # The existing vertical menu uses 70px rows. Limit only its viewport.
    summary = """<block>
\t\t\t\t<style>
\t\t\t\t\t<width value="100%"/>
\t\t\t\t\t<maxHeight value="280"/>
\t\t\t\t\t<overflow value="hidden"/>
\t\t\t\t</style>
\t\t\t\t""" + tip + """
\t\t\t</block>"""
    item = text.index('<block className="ModernizationItem">')
    text = text[:item] + text[item:].replace('<marginRight value="5px"/>',
                                            '<marginRight value="2px"/>',1)
    check(text.count(picker)==text.count(tip)==1,'Unexpected 1219756 modernization panel')
    text = text.replace(picker,scroll).replace(tip,summary)
    def bindings(raw):
        return [tuple(sorted(b.attrib.items())) for b in ET.fromstring(raw).iter('bind')]
    check(bindings(stock)==bindings(text),'1219756 dock expressions changed')
    write(STAGE/name,text.replace('\n','\r\n').encode('utf8'))


def gui(package):
    dock_upgrades()
    pk=Packages(MODERN,BUILD,('gui',))
    for sid,ship in package['port'].items():
        code=ship['index']
        for folder in ('ship_previews','ship_previews_ds','ship_icons','ship_dead_icons','ship_own_icons'):
            name='gui/'+folder+'/'+code+'.png'
            image=pk.get(name)
            dimensions=struct.unpack_from('>II',image,16)
            check(dimensions==((214,126) if 'previews' in name else (122,22)),name)
            write(STAGE/name,image)
        config=ET.Element('data')
        for suffix in ('_h','_h_bg','_h_bgdead'):
            name='gui/ship_bars/'+code+suffix+'.png'
            bar=Image.open(BytesIO(pk.get(name))).convert('RGBA')
            check(bar.width<=186 and bar.height==48,name)
            frame=Image.new('RGBA',(186,48))
            frame.paste(bar,((186-bar.width)//2,0))
            buffer=BytesIO()
            frame.save(buffer,format='PNG')
            write(STAGE/name,buffer.getvalue())
            if suffix=='_h':
                l,t,r,b=frame.getchannel('A').getbbox()
                ET.SubElement(config,'health',left=str(l),top=str(t),right=str(186-r),bottom=str(48-b))
        write(STAGE/'gui/ship_bars'/code/'config.xml',xml(config))
        if sid in package['superShips']:
            write(STAGE/'gui/lobby/moduletree'/(code+'.xml'),module_tree(ship,package['superShips'][sid]))
    png=pk.get('gui/exteriors/permoflages/'+PERMANENT+'.png')
    write(STAGE/'gui/permoflages'/(PERMANENT+'.png'),png)
    write(STAGE/'gui/permoflages'/(PERMANENT+'_des.png'),png)


if __name__=='__main__':
    from supership_camouflage import generate
    catalog=read(STAGE/'data/ship-extensions.json')
    translations(catalog)
    gui(catalog)
    generate(STAGE)
    print('Built UI for',len(catalog['superShips']),'XI ships')

