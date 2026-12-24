"""Stage native 1219756 research additions using the installed reference catalog.

Run with Python 3.10+, NumPy and Pillow. Arguments are the offline server
directory, an empty staging directory and the local reference client root.
The client output is relative to res_mods/0.7.12.0. Pair it with the server
sidecar and scripts.zip rebuilt by native_balance.py from the same revision.
"""
from collections import Counter
from pathlib import Path
import argparse
import json
from xml.etree import ElementTree as ET

from packages import package_files

BUILD = '1219756'
CLASS = ['Destroyer', 'Cruiser', 'Battleship', 'AirCarrier']


def routes(reference, stock, pack, nations):
    """Match IDs and hull identities. Imported indexes can refer to other ships."""
    tech = reference['ships']
    port = pack['port']
    plan = {}
    for code, row in tech.items():
        sid = str(row['id'])
        if sid not in port or row['nation'] not in nations:
            continue
        ship = port[sid]
        if (row['group'] not in ('start','upgradeable','superShip')
                or row['species'] not in CLASS or ship['species'] != row['species']
                or ship['nation'] != row['nation'] or row['tier'] != ship['level']
                or row['name'].partition('_')[2] != ship['name'].partition('_')[2]):
            continue
        # Preserve the original US/Japanese RTS progression and detached variants.
        if row['species']=='AirCarrier' and row['tier']<11 and row['nation']!='Germany':
            continue
        if row['tier'] < 11 and ship['group'] != 'special':
            continue
        xp = row['xp']
        parent, mid = 0, 0
        if row['group'] != 'start':
            if len(row['parents']) != 1:
                continue
            base, required = next(iter(row['parents'].items()))
            parent = tech[base]['id']
            if row['tier']==11:
                spec = pack['superShips'][sid]
                parent = spec['predecessor'] or parent
                required = spec.get('prerequisiteModules') or required
                xp = (tech[base]['xp']*13 + 50000)//100000*10000
            prev = stock.get(str(parent)) or port.get(str(parent))
            if not prev or prev['nation'] != ship['nation']:
                continue
            choices = [m for m in required if str(m) in prev['modules']]
            if not choices and (str(parent) in port or row['tier']==11):
                # Single-hull ports lack the modern A/B module IDs.
                choices = [int(m) for m,v in prev['modules'].items() if v['type']=='_Hull']
            if len(choices)!=1 or xp<=0 or row['credits']<=0:
                raise ValueError('Ambiguous prerequisite or missing price for '+code)
            mid = choices[0]
        elif row['tier'] != 1 or xp or row['credits']:
            raise ValueError('Unexpected root '+code)
        plan[sid] = dict(code=code, name=ship['name'], parent=parent, module=mid,
                         xp=xp, credits=row['credits'])
    # Do not strand an orphan by removing its existing purchase route.
    reached = {k for k,v in stock.items() if v['group'] in ('start','upgradeable','upgradeableExclusive')}
    while True:
        more = {s for s,v in plan.items() if not v['parent'] or str(v['parent']) in reached}
        if more <= reached:
            return {s:plan[s] for s in sorted(more)}
        reached.update(more)


def arrow(root, source, target, start, end):
    edge = ET.SubElement(root.find('arrows'),'arrow',item0=source,item1=target)
    points = [start]
    if start[0]!=end[0] and start[1]!=end[1]:
        points.append((end[0],start[1]))
    for x,y in points+[end]:
        ET.SubElement(edge,'cell',x=str(x),y=str(y))


def pos(node):
    return int(node.get('x')),int(node.get('y'))


def add_branches(tree, plan, ships):
    for nation in tree.findall('nation'):
        pending = {s for s in plan if ships[s]['nation']==nation.get('name')}
        if not pending:
            continue
        group = nation.find('ships')
        existing = {n.get('shipid'):n for n in group}
        if pending <= set(existing):
            continue
        if pending.intersection(existing):
            raise ValueError('Use the original ship tree as input')
        paid = [n for k,n in existing.items() if ships[k]['group'] in ('special','upgradeableExclusive')]
        start = max((pos(n)[0] for n in group if n not in paid),default=-2)+2
        columns = {}
        # Extend straight branches first. Forks occupy independent columns.
        for sid in sorted(pending,key=lambda s:(ships[s]['level'],plan[s]['code'])):
            row = plan[sid]
            parent = str(row['parent'])
            same = parent in pending and ships[parent]['species']==ships[sid]['species']
            if same and parent not in columns:
                raise ValueError('Missing parent '+parent)
            if same and not any(columns[k]==columns[parent] and ships[k]['level']==ships[sid]['level']
                                for k in columns):
                x = columns[parent]
            elif ships[sid]['level']==11 and parent in existing:
                x = pos(existing[parent])[0]
            else:
                x = start
                start += 2
            columns[sid] = x
            kind = CLASS.index(ships[sid]['species'])
            if not any(n.get('id')==str(kind) for n in nation.findall('types/type')):
                label = ('DESTROYER','CRUISER','BATTLESHIP','CARRIER')[kind]
                ET.SubElement(nation.find('types'),'type',id=str(kind),
                              nameIDS='IDS_'+label,x=str(x),y='-1')
        for sid,x in columns.items():
            existing[sid] = ET.SubElement(group,'ship',shipid=sid,x=str(x),y=str(ships[sid]['level']-1))
        # Keep branches of a class adjacent and shift the entire premium block
        # together, including the free-XP ships that share its columns.
        kinds = {pos(n)[0]:CLASS.index(ships[k]['species']) for k,n in existing.items() if n not in paid}
        order = sorted(kinds,key=lambda x:(-kinds[x],x))
        coords = {old:i*2 for i,old in enumerate(order)}
        for n in nation.findall('arrows/arrow/cell'):
            n.set('x',str(coords[pos(n)[0]]))
        first_paid = min((pos(n)[0] for n in paid), default=start)
        for n in group:
            x = pos(n)[0]
            n.set('x',str(x+start-first_paid if n in paid else coords[x]))
        for n in nation.findall('types/type'):
            kind = int(n.get('id'))
            if kind==4:
                n.set('x',str(pos(n)[0]+start-first_paid))
            else:
                xs = [coords[x] for x in order if kinds[x]==kind]
                n.set('x',str((min(xs)+max(xs))//2))
        if len(set(map(pos,group))) != len(group):
            raise ValueError('Ship layout collision in '+nation.get('name'))
        for sid in columns:
            parent = str(plan[sid]['parent'])
            if parent!='0':
                arrow(nation,parent,sid,pos(existing[parent]),pos(existing[sid]))
        for edge in nation.find('arrows'):
            if (pos(existing[edge.get('item0')])!=pos(edge[0])
                    or pos(existing[edge.get('item1')])!=pos(edge[-1])):
                raise ValueError('Disconnected research arrow in '+nation.get('name'))


def simple_modules(ship, record):
    # Use the client component keys. Some ports retained a different numeric
    # module ID on the server while preserving the same stock hull.
    patch = record['$components']['ShipUpgradeInfo']['$set']
    keys = sorted(k for k,v in patch.items() if isinstance(v,dict) and '$derive' in v)
    hull = [k for k in keys if k.endswith('_HULL')]
    if len(hull)!=1:
        raise ValueError('Missing native hull for '+ship['name'])
    keys.insert(1,keys.pop(keys.index(hull[0])))
    root = ET.fromstring('<module_tree><arrows/><modules/><ships/></module_tree>')
    for i,k in enumerate(keys):
        ET.SubElement(root.find('modules'),'module',name=k,x=str(i),y='0')
    return root


def stage_upgrades(mod, output):
    from sekiryu_airwing import balance, badge
    from hiei_ui import mo_read, mo_write
    locale = Path('texts/zh_cn/LC_MESSAGES/global.mo')
    entries = mo_read(mod/locale)
    icons = output/'gui/modernization_icons'
    icons.mkdir(exist_ok=True,parents=True)
    labels = {
        'Movement': ('轮机与舵机防护','引擎与舵机失效概率和修复时间均降低 20%。'),
        'Torpedo': ('鱼雷发射系统','鱼雷航速 +5%，发射管转速 +20%，发射管失效概率 -40%。'),
        'Duration': ('消耗品延时','舰船消耗品作用时间 +10%。'),
        'Auxiliary': ('副武器系统','持续防空伤害 +15%，副炮装填时间 -20%。'),
        'Fighter': ('战斗机防护','战斗机生命值 +7.5%。'),
        'TorpedoBomber': ('鱼雷机防护','鱼雷机生命值 +7.5%。'),
        'DiveBomber': ('俯冲轰炸机防护','俯冲轰炸机生命值 +7.5%。'),
        'AirTorpedo': ('航空鱼雷推进','航空鱼雷航速 +5%。'),
        'Satsuma': ('萨摩精密火控',''),
        'Maine': ('缅因损管与操舵','转舵时间 -30%，舵机修复时间 -70%，火灾和进水持续时间 -10%。'),
        'Patrie': ('祖国快速装填',''),
        'Clausewitz': ('克劳塞维茨生存系统','维修小组作用时间 +20%，转舵时间 -20%，火灾和进水持续时间 -50%。')}
    for code,slot,_,_,_,owners in balance.XI_MODS.values():
        title, desc = labels[code.split('_')[-1]]
        prefix = '超战专属改型 · ' if len(owners)==1 else '超战 · '
        entries['IDS_TITLE_'+code.upper()] = prefix+title
        entries['IDS_DESC_'+code.upper()] = desc
        badge(slot).save(icons/('icon_modernization_'+code+'.png'))
    from unique_upgrades import update
    update(entries,'zh_cn')
    for code,slot,_,_,_,_ in balance.UNIQUE_MODS.values():
        badge(slot).save(icons/('icon_modernization_'+code+'.png'))
    (output/locale).parent.mkdir(exist_ok=True,parents=True)
    (output/locale).write_bytes(mo_write(entries))


def stage(server, output, official):
    from arp_roster import params
    if output.resolve().is_relative_to(server.resolve()):
        raise ValueError('Stage outside the installation')
    client = server/'client'
    base = client/'bin'/BUILD
    mod = base/'res_mods/0.7.12.0'
    def read(name):
        return json.loads((server/'data'/(name+'.json')).read_bytes())
    reference, stock, pack = map(read,('modern-tech-tree','ships','ship-extensions'))
    ships = dict(stock,**pack['port'])
    records = json.loads((mod/'content/offline_ships.json').read_bytes())['records']
    ui = Path('gui/lobby')
    layouts = {ui/n:ET.parse(base/'res'/ui/n).getroot() for n in ('shipstree_NA.xml','shipstree.xml')}
    nations = set.intersection(*[{n.get('name') for n in t.findall('nation')} for t in layouts.values()])
    plan = routes(reference,stock,pack,nations)
    # The sideload catalog also lists many standard research ships for gold.
    # Independently check their identities and categories in the installed client.
    modern = params(official, reference['build'].split('.')[-1])['']
    for sid,row in plan.items():
        spec = reference['ships'][row['code']]
        ship = modern[spec['name']]
        if (ship.id!=int(sid) or ship.group!=spec['group'] or ship.ShipUpgradeInfo.costGold
                or ship.ShipUpgradeInfo.costXP!=spec['xp'] or ship.ShipUpgradeInfo.costCR!=row['credits']):
            raise ValueError('Check official acquisition route: '+row['code'])
    del modern
    stage_upgrades(mod, output/'client')
    for layout in layouts.values():
        add_branches(layout,plan,ships)
    involved = set(plan)|{str(v['parent']) for v in plan.values() if v['parent']}
    sources = {}
    for sid in involved:
        ship = ships[sid]
        if sid in stock:
            sources[sid] = ship['index']+'.xml'
        elif sid not in pack['superShips'] and '$base' in records[ship['name']]:
            sources[sid] = records[ship['name']]['$base'].split('_')[0]+'.xml'
    original = package_files(client,BUILD,'gui',set(sources.values()),directory='gui/lobby/moduletree')
    modules = {}
    for sid in sorted(involved):
        ship = ships[sid]
        path = ui/'moduletree'/(ship['index']+'.xml')
        if sid in sources:
            panel = ET.fromstring(original[sources[sid]][2])
        elif sid in pack['superShips']:
            panel = ET.parse(mod/path).getroot()
        else:
            panel = simple_modules(ship,records[ship['name']])
        if sid in plan:
            panel.find('ships').clear()
            for a in list(panel.find('arrows')):
                if a.get('item1').isdigit() or a.get('item0').isdigit():
                    panel.find('arrows').remove(a)
            if plan[sid]['parent']:
                ET.SubElement(panel.find('ships'),'ship',shipid=str(plan[sid]['parent']),x='1',y='-1')
        modules[sid] = layouts[path] = panel
    for sid,row in plan.items():
        if not row['parent']:
            continue
        parent = str(row['parent'])
        panel = modules[parent]
        module = ships[parent]['modules'][str(row['module'])]
        options = {n.get('name'):n for n in panel.find('modules')}
        key = module['name']
        if key not in options and module['type']=='_Hull' and parent in plan:
            key, = [k for k in options if k.endswith('_HULL')]
        row['source'] = key
        origin = pos(options[key])
        used = {pos(n) for n in list(panel.find('modules'))+list(panel.find('ships'))}
        dest = (origin[0],max(y for x,y in used if x==origin[0])+1)
        if dest[1]>origin[1]+1:
            dest = (max(x for x,y in used)+1,origin[1])
        ET.SubElement(panel.find('ships'),'ship',shipid=sid,x=str(dest[0]),y=str(dest[1]))
        arrow(panel,key,sid,origin,dest)
    for rel,root in layouts.items():
        if root.tag=='module_tree':
            cells = list(root.find('modules'))+list(root.find('ships'))
            if len(set(map(pos,cells)))!=len(cells):
                raise ValueError('Module layout collision in '+str(rel))
        ET.indent(root)
        path = output/'client'/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(ET.tostring(root,encoding='utf-8',short_empty_elements=False))
    encoded = json.dumps(plan,sort_keys=True,separators=(',',':'))
    for name in ('server/data/native-research.json','client/content/native-research.json'):
        path = output/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(encoded,encoding='ascii')
    print(len(plan),Counter(ships[k]['nation'] for k in plan))
    print('XI',[(r['code'],r['xp']) for k,r in plan.items() if k in pack['superShips']])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('official',type=Path)
    args = parser.parse_args()
    stage(args.server,args.output,args.official)
