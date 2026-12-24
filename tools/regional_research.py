"""Add European, Dutch and Spanish routes to a v113 1219756 installation."""
import argparse
import copy
import json
import math
import struct
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from arp_roster import params
from hiei_ui import mo_read, mo_write
from import_torpedoes import projectile, recover, TABLES
from native_research import routes, arrow, pos, simple_modules
from native_surface_modules import (MOD, LOBBY, CONTENT, add_unit, digest, encode,
                                    module_labels, STOCK_LABELS)
from packages import package_files, require

# Only the display pages are shared. The original ship and crew nations stay intact.
PAGES = {'Europe':'Poland', 'Netherlands':'Germany', 'Spain':'Italy'}
EXPECTED = {'Europe':24, 'Netherlands':13, 'Spain':10}


def plan_routes(tree, pack, old):
    virtual = {}
    for ref in tree['ships'].values():
        nation = ref['nation']
        if (nation not in PAGES or ref['group'] not in ('start','upgradeable','superShip')
                or ref['species'] not in ('Destroyer','Cruiser','Battleship')):
            continue
        sid = str(ref['id'])
        local = pack['port'][sid]
        require(local['nation'] in (('Germany','Poland') if nation=='Europe' else (PAGES[nation],)), sid)
        virtual[sid] = dict(local,nation=nation)
    plan = routes(tree, {}, dict(pack,port=virtual), set(PAGES))
    require(set(plan)==set(virtual) and not set(plan).intersection(old), 'Expected disconnected v113 routes')
    require(Counter(ship['nation'] for ship in virtual.values()) == EXPECTED, 'Unexpected regional catalog')
    for sid,row in plan.items():
        row['region'] = virtual[sid]['nation']
        if virtual[sid]['group']=='special':
            row['keepShop'] = True
    return plan


def layout(root, plan, ships, old):
    """Append branches between ordinary ships and the intact premium block."""
    occupied = {n.get('shipid') for n in root.findall('nation/ships/ship')}
    require(not occupied.intersection(plan), 'Regional branch already present')
    for region,page in PAGES.items():
        nation = root.find("nation[@name='%s']" % page)
        group = nation.find('ships')
        headers = nation.find('types')
        paid = headers.find("type[@id='4']")
        first = min(pos(n)[0] for n in group if n.get('shipid') not in old
                    and ships[n.get('shipid')]['group']=='special')
        require(first=={'Germany':16,'Italy':6,'Poland':0}[page], 'Unexpected v113 premium block')
        width = {'Europe':6,'Netherlands':4,'Spain':2}[region]
        for node in list(group)+[paid]+nation.findall('arrows/arrow/cell'):
            if pos(node)[0]>=first:
                node.set('x',str(pos(node)[0]+width))
        cells = {}
        branch = {sid:r for sid,r in plan.items() if r['region']==region}
        for sid,row in branch.items():
            code = row['code']
            if region=='Europe':
                offset = 0 if code.startswith('PWSB') else 4 if code.startswith('PWSD2') else 2
            else:
                offset = 2 if code.startswith('PHSC0') else 0
            cells[sid] = (first+offset,ships[sid]['level']-1)
            x,y = cells[sid]
            ET.SubElement(group,'ship',shipid=sid,x=str(x),y=str(y))
        if region=='Europe':
            labels = [(2,'BATTLESHIP',0),(1,'OFFLINE_EUROPE',2),(0,'DESTROYER',4)]
        else:
            labels = [(1,'OFFLINE_'+region.upper(),first+width//2-1)]
        for kind,label,x in labels:
            ET.SubElement(headers,'type',id=str(kind),nameIDS='IDS_'+label,x=str(x),y='-1')
        for sid,row in branch.items():
            parent = str(row['parent'])
            if parent!='0':
                arrow(nation,parent,sid,cells[parent],cells[sid])
        check_grid(nation)


def check_grid(panel):
    nodes = list(panel.find('ships'))
    if panel.find('modules') is not None:
        nodes += list(panel.find('modules'))
    cells = {node.get('shipid') or node.get('name'):pos(node) for node in nodes}
    require(len(nodes)==len(cells)==len(set(cells.values())), 'Duplicate node or cell')
    for edge in panel.find('arrows'):
        require(pos(edge[0])==cells[edge.get('item0')] and pos(edge[-1])==cells[edge.get('item1')],
                'Disconnected arrow')


def link_panels(plan, panels, port, tree, records):
    for sid,row in plan.items():
        if not row['parent']:
            continue
        pid = str(row['parent'])
        parent = plan[pid]
        ref = tree['ships'][parent['code']]
        required = tree['ships'][row['code']]['parents'][parent['code']]
        spec, = [m for m in ref['modules'].values() if m['id'] in required and row['code'] in m['next']]
        panel = panels[pid]
        if spec['previous']:
            mid = spec['id']
            source = parent['upgrades'][str(mid)]['name']
        else:
            mid, = [int(k) for k,v in port[pid]['modules'].items() if v['type']==spec['kind']]
            source, = [n.get('name') for n in panel.find('modules')
                       if records[n.get('name')]['typeinfo']['species']==spec['kind'][1:]+'Unit']
        row.update(module=mid,source=source)
        x,y = pos(panel.find("modules/module[@name='%s']" % source))
        ET.SubElement(panels[sid].find('ships'),'ship',shipid=pid,x='1',y='-1')
        ET.SubElement(panel.find('ships'),'ship',shipid=sid,x=str(x),y='2')
        arrow(panel,source,sid,(x,y),(x,2))
    for panel in panels.values():
        check_grid(panel)


def slots(part):
    return sorted(k for k in part if k.startswith('HP_'))


def battleship_tubes(server, ship, modern, ref, records, by_id, used, tubes, gp):
    """Restore missing stock units using the working Chios fixed-tube template."""
    if ship['species']!='Battleship' or any(m['type']=='_Torpedoes' for m in ship['modules'].values()):
        return
    name, = [k for k,v in ref['modules'].items() if v['kind']=='_Torpedoes']
    mid = gp[name].id
    sid = str(modern.id)
    base = 'PGSB017_TORP'
    code = ship['index']+'_TORP'
    require(not gp[name].costXP and mid not in used and code not in records,code)
    used.add(mid)
    ship['modules'][str(mid)] = dict(type='_Torpedoes',name=code,prev=0,nextShips=[],costXP=0,costCR=0)
    records[code] = dict(records[base],id=mid,index=code,name=code)
    parts = records[ship['name']]['$components']
    rows = parts['ShipUpgradeInfo']['$set']
    template = records['PGSB017_Chios']['$components']
    row = rows[code] = copy.deepcopy(template['ShipUpgradeInfo']['$set'][base])
    hull, = [k for k,v in ship['modules'].items() if v['type']=='_Hull']
    body = rows[ship['modules'][hull]['name']]['$set']['components']
    source, = getattr(modern.ShipUpgradeInfo,name).components['torpedoes']
    official = vars(getattr(modern,source))
    if not body.get('torpedoes'):
        require(source not in parts and len(slots(official))==4,code)
        body['torpedoes'] = [source]
        component = parts[source] = copy.deepcopy(template['A_Torpedoes'])
        mounts = component['$set']
        mounts.pop('HP_WGT_5')
        for key in slots(mounts):
            mount = mounts[key]['$set']
            gun = official[key]
            for field in set(mount)-{'HitLocationTorpedo','typeinfo','armor','ammoList'}:
                mount[field] = getattr(gun,field,mount[field])
            mount['ammoList'] = [by_id[gp[n].id] for n in gun.ammoList]
            mount['deadZone'] = list(gun.deadZone)
            # Laudon's double underwater tubes lack a legacy visual. Use the
            # adjacent invisible mount while retaining the actual barrel count.
            if 'WGT2054_Invisible_TA_Double' in gun.model:
                mount.update(model=official['HP_WGT_1'].model,deadMesh=official['HP_WGT_1'].deadMesh)
            require(all((server/MOD/mount[f]).is_file() for f in ('model','deadMesh')),code)
    component, = body['torpedoes']
    row['$set']['components']['torpedoes'] = [component]
    local = parts[component]['$set']
    require(slots(local)==slots(official),code)
    for key in slots(local):
        mount = local[key]['$set']
        gun = official[key]
        require(mount['ammoList']==[by_id[gp[n].id] for n in gun.ammoList]
                and mount['numBarrels']==gun.numBarrels and mount['shotDelay']==gun.shotDelay,code)
    bank,meta = recover(ship,sid,hull,str(mid),records,{},{},{})
    item = str(bank['ammo'][0][0])
    require(tubes['projectiles'].setdefault(item,meta)==meta,code)
    tubes['banks']['/'.join((sid,hull,str(mid)))] = bank


def fit_weapon(unit, local, modern, *, sid, port, records, by_id, pack, tubes, gp, server, main):
    """Use matched 1219756 mounts and official ammo, timing and firing sectors."""
    fields = vars(modern)
    require(slots(local)==slots(fields) and slots(local), 'Incompatible mount layout on '+sid)
    torps = unit['type']=='_Torpedoes'
    guns = [fields[key] for key in slots(fields)]
    first = guns[0]
    ammo = [gp[name] for name in first.ammoList]
    for key,gun in zip(slots(local),guns):
        mount = local[key]['$set']
        require(gun.ammoList==first.ammoList and gun.shotDelay==first.shotDelay and
                gun.numBarrels==mount['numBarrels'], 'Incompatible battery on '+sid)
        mount['ammoList'] = [by_id[a.id] for a in ammo]
        for f in ('shotDelay','rotationSpeed','horizSector','deadZone','barrelDiameter'):
            mount[f] = getattr(gun,f)
        if torps:
            mount['torpedoAngles'] = gun.torpedoAngles
        else:
            mount.update(name=gun.name,id=gun.id,index=gun.index)
            for f in ('model','deadMesh'):
                path = getattr(gun,f)
                require((server/MOD/path).is_file(), 'Missing 120 mm gun: '+path)
                mount[f] = path
    hull, = [k for k,v in port['modules'].items() if v['type']=='_Hull']
    if torps:
        base = tubes['banks']['/'.join((sid,hull,str(unit['prev'])))]
        bank = copy.deepcopy(base)
        item, = ammo
        stats = projectile(vars(item))
        require(stats==projectile(records[by_id[item.id]]) and len(guns)==bank['count'],sid)
        meta = {k:getattr(item,f) for k,f in TABLES.items()}
        require(tubes['projectiles'].setdefault(str(item.id),meta)==meta,sid)
        bank.update(delay=first.shotDelay, ammo=[[item.id,item.speed,item.maxDist,item.armingTime]])
        for gun,tube in zip(guns,bank['launchers']):
            tube.update(ammo=stats,delay=gun.shotDelay,sector=gun.horizSector,closed=gun.deadZone,
                        yawSpeed=gun.rotationSpeed[0],arcs=gun.torpedoAngles)
        tubes['banks']['/'.join((sid,hull,str(gp[unit['name']].id)))] = bank
        unit.update(speed=item.speed,range=item.maxDist)
    else:
        # The original Romulus server template used Blyskawica's four turrets.
        # Both of its actual batteries have three single mounts.
        battle = pack['battle']
        stock = battle['ships'][sid][hull][str(unit['prev'])]
        positions = {}
        for asset in pack['assets'][sid]:
            if not asset.endswith('_ports.visual'):
                continue
            for node in ET.parse(server/MOD/asset).iter('node'):
                key = node.findtext('identifier')
                if key in slots(local):
                    x,_,z = map(float,node.findtext('transform/row3').split())
                    a,_,b = map(float,node.findtext('transform/row2').split())
                    positions[key] = [round(x,4),round(z,4),round(math.degrees(math.atan2(a,b)),3)]
        require(len(positions)==len(guns)==3,'Romulus turret positions missing')
        keys = tuple(next(iter(battle['shells'].values())))
        def battery(part):
            mount = getattr(part,slots(vars(part))[0])
            visuals = []
            for key in slots(vars(part)):
                gun = getattr(part,key)
                visuals.append(positions[key]+[gun.rotationSpeed[0]]+list(gun.horizSector)+list(gun.deadZone))
            shells = [gp[k] for k in mount.ammoList]
            for a in shells:
                profile = {k:getattr(a,k) for k in keys}
                require(battle['shells'].setdefault(str(a.id),profile)==profile,a.name)
                if a.ammoType=='HE':
                    battle['projectiles'][str(a.id)] = a.burnProb
            return dict(count=3,barrels=1,mountBarrels=[1]*3,delay=mount.shotDelay,mainSlots=visuals,
                        distance=part.maxDist/30.,dispersion=stock['dispersion'][:3],
                        ammo=[[a.id,a.bulletSpeed,0,0] for a in shells],
                        ammoTypes=[a.ammoType for a in shells])
        stock.update(battery(gp[port['name']].A_Artillery))
        main['/'.join((sid,hull,str(unit['prev'])))] = stock.pop('mainSlots')
        unit.update(guns=battery(modern),caliber=round(first.barrelDiameter*1000))

def stage(server, official, output):
    from functools import partial
    server,official,output = server.resolve(strict=True),official.resolve(strict=True),output.resolve()
    require(not output.exists() and not any(output.is_relative_to(p) for p in (server,official)),
            'Use a fresh output folder outside the installations')

    def read(path):
        return json.loads((server/path).read_bytes())

    def write(path,data):
        path = output/path
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)

    tree = read('data/modern-tech-tree.json')
    build = tree['build'].split('.')[-1]
    old = read('data/native-research.json')
    require(old==read(CONTENT/'native-research.json'), 'Research manifests differ')
    pack = read('data/ship-extensions.json')
    port = pack['port']
    tubes = read('data/imported_torpedoes.json')
    main = read('data/arena_main_slots.json')
    raw = (server/CONTENT/'offline_ships.json').read_bytes()
    require(digest(raw)==pack['clientSha256']==tubes['clientSha256'], 'Unpaired catalogs')
    doc = json.loads(raw)
    records = doc['records']
    plan = plan_routes(tree,pack,old)
    gp = params(official,build)['']
    classic = params(server/'client','1219756')
    by_id = {v['id']:k for k,v in records.items()}
    used = set(by_id) | set(map(int,read('data/items.json'))) | {getattr(v,'id',None) for v in classic.values()}
    # The four earlier torpedoes are already present as stock on the following tiers.
    ammo = gp['PWPT007_Torped_M1947']
    require(ammo.id not in used and ammo.name not in records, 'M1947 ID collision')
    base = records[by_id[gp['PWPT006_Torped_M1943_mod1'].id]]
    records[ammo.name] = {k:getattr(ammo,k,v) if k!='typeinfo' else v for k,v in base.items()}
    used.add(ammo.id)
    by_id[ammo.id] = ammo.name
    panels,layouts,previews,stock,labels = {},{},{},{},{}
    for sid,row in plan.items():
        code = row['code']
        ship = port[sid]
        local = ship['index']
        ref = tree['ships'][code]
        modern = gp[ref['name']]
        require(str(modern.id)==sid and modern.level==ship['level'],code)
        battleship_tubes(server,ship,modern,ref,records,by_id,used,tubes,gp)
        for folder in ('ship_icons','ship_previews','ship_previews_ds'):
            path = MOD/'gui'/folder/(local+'.png')
            if not (server/path).is_file():
                require(folder=='ship_previews_ds','Unexpected missing image: '+local)
                previews[code+'.png'] = path
        path = LOBBY/'moduletree'/(local+'.xml')
        if ship['level']==11:
            panel = ET.parse(server/path).getroot()
            require(not len(panel.find('ships')), 'Already connected: '+local)
        else:
            require(not (server/path).exists(),'Existing panel: '+local)
            panel = simple_modules(ship,records[ship['name']])
        panels[sid] = layouts[path] = panel
        bases = [n.get('name') for n in panel.find('modules')]
        upgrades = {}
        weapon = partial(fit_weapon,sid=sid,port=ship,records=records,by_id=by_id,pack=pack,
                         tubes=tubes,gp=gp,server=server,main=main)
        for name,spec in sorted(ref['modules'].items(),key=lambda p:p[1]['kind']!='_Hull'):
            kind = spec['kind']
            if not spec['previous']:
                suffix = dict(STOCK_LABELS,_Torpedoes='_TORP',_Artillery='_ART').get(kind)
                for key in bases:
                    if suffix and key.startswith(local+'_') and key.endswith(suffix):
                        paired = kind=='_Hull' and any(m['previous']==name for m in ref['modules'].values())
                        stock['IDS_'+key.upper()] = (local,'IDS_'+name.upper(),paired)
                continue
            require(name not in classic,name)
            unit = add_unit(records,modern,gp,name,spec,ship,used,panel,weapon)
            upgrades[str(spec['id'])] = unit
            labels[name] = (local,kind)
        if upgrades:
            row['upgrades'] = upgrades
    link_panels(plan,panels,port,tree,records)
    for filename in ('shipstree.xml','shipstree_NA.xml'):
        path = LOBBY/filename
        root = ET.parse(server/path).getroot()
        layout(root,plan,dict(read('data/ships.json'),**port),old)
        layouts[path] = root
    images = package_files(official,build,'gui',set(previews),'gui/ship_previews_ds')
    require(set(images)==set(previews),'Incomplete locked previews')
    for name,(_,_,raw) in images.items():
        require(raw.startswith(b'\x89PNG\r\n\x1a\n') and struct.unpack_from('>II',raw,16)==(214,126),name)
        write(previews[name],raw)
    for path,panel in layouts.items():
        ET.indent(panel)
        write(path,ET.tostring(panel,encoding='utf-8',short_empty_elements=False))
    english = mo_read(official/'bin'/build/'res/texts/en/LC_MESSAGES/global.mo')
    for mo in (server/MOD/'texts').glob('*/LC_MESSAGES/global.mo'):
        lang = mo.parents[1].name
        src = official/'bin'/build/'res/texts'/('zh' if lang=='zh_cn' else lang)/'LC_MESSAGES/global.mo'
        names = mo_read(src) if src.exists() else english
        entries = mo_read(mo)
        module_labels(entries,names,labels,stock)
        for key,(_,original,_) in stock.items():
            if not entries.get(key) and english.get(original):
                entries[key] = english[original]
        entries['IDS_OFFLINE_EUROPE'] = '欧洲' if lang.startswith('zh') else 'Europe'
        for region,cn in [('Spain','西班牙'),('Netherlands','荷兰')]:
            title = cn if lang.startswith('zh') else names.get('IDS_'+region.upper()) or region
            entries['IDS_OFFLINE_'+region.upper()] = title+' · '+entries['IDS_CRUISER']
        key = 'IDS_'+ammo.name.upper()
        entries[key] = names.get(key) or 'Torped M1947'
        write(mo.relative_to(server),mo_write(entries))
    data = encode(doc)
    pack['clientSha256'] = tubes['clientSha256'] = digest(data)
    write(CONTENT/'offline_ships.json',data)
    write('data/ship-extensions.json',encode(pack))
    write('data/imported_torpedoes.json',encode(tubes))
    write('data/arena_main_slots.json',encode(main))
    for path in ('data/native-research.json',CONTENT/'native-research.json'):
        write(path,encode(dict(old,**plan)))
    print(len(plan),'ships,',len(images),'new previews,',Counter(kind for _,kind in labels.values()))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('server','official','output'):
        parser.add_argument(arg,type=Path)
    stage(**vars(parser.parse_args()))
