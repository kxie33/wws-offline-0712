"""Prepare an additive 15.08 overlay for a 1219756 installation. No live writes."""
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import hashlib
import json
import re
import zlib

PREFIX = 'WWS-Offline-0712/server/'
MOD = 'client/bin/1219756/res_mods/0.7.12.0/'
CLIENT = MOD+'content/offline_ships.json'
SERVER = 'data/ship-extensions.json'
LOCALE = MOD+'texts/zh_cn/LC_MESSAGES/global.mo'
YAMATO = '3560912592'
CODE = 'PJSB700'


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def safe_name(name):
    parts = name.split('/')
    check(not any(p in ('', '.', '..') or p.endswith((' ','.')) for p in parts)
          and not re.search(r'[\\:\x00]',name) and not PurePosixPath(name).is_absolute(), name)
    return name


def inventory(server, pack):
    files = {}
    for info in pack.infolist():
        if info.is_dir() or not info.filename.startswith(PREFIX):
            continue
        name = safe_name(info.filename[len(PREFIX):])
        key = name.lower()
        check(key not in files,'Duplicate entry '+name)
        f = server/name
        if not f.exists():
            kind = 'add'
        elif f.stat().st_size!=info.file_size or zlib.crc32(f.read_bytes())!=info.CRC:
            kind = 'change'
        else:
            kind = 'same'
        files[key] = (kind,name,info.file_size,info.CRC)
    return files


def extract_assets(pack, inventory, work):
    """Only stage new non-executable game resources. Never overlay existing art."""
    root = work/'server'
    total = 0
    manifest = {}
    for status,name,size,crc in inventory.values():
        if status!='add':
            continue
        safe_name(name)
        check(name.startswith((MOD+'content/gameplay/',MOD+'gui/')) and
              Path(name).suffix in ('.mfm','.dds','.png','.visual','.model','.primitives','.splash','.xml'),
              'Unexpected resource '+name)
        check(CODE.lower() not in name.lower(),'Unexpected Yamato override '+name)
        info = pack.getinfo(PREFIX+name)
        check((info.file_size,info.CRC)==(size,crc),'Archive changed '+name)
        file = root/name
        file.parent.mkdir(parents=True,exist_ok=True)
        if file.exists():
            check(file.stat().st_size==size and zlib.crc32(file.read_bytes())==crc,'Staging collision '+name)
        else:
            data = pack.read(info)
            with file.open('xb') as output:
                output.write(data)
        total += size
        manifest[name] = [size,crc]
        if len(manifest)%5000==0:
            print('Staged',len(manifest),total,flush=True)
    (work/'assets.json').write_text(json.dumps(manifest))
    print('New resources',len(manifest),total,flush=True)

def encoded(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode('utf-8')


def merge_rows(local,incoming,skip=()):
    """Keep all local rows. Report unexpected changes rather than accept a downgrade."""
    result = dict(local)
    for key,value in incoming.items():
        if key in skip:
            continue
        check(key not in local or local[key]==value,'Local data differs at '+key)
        result[key] = value
    return result


def repair_air(package,records,stock):
    """Bind renamed FC units to their actual 0.7.12 template (not a chosen default)."""
    controls = package['battle']['control']
    repaired = []
    for sid,deck in package['air'].items():
        modules = package['port'][sid]['modules']
        for key in ('icons','groups','decks'):
            deck[key] = {mid:row for mid,row in deck[key].items() if mid in modules}
        for mid,m in modules.items():
            if m['type']!='_FlightControl':
                continue
            check(mid in deck['groups'],'Missing air group '+mid)
            if mid in controls or mid in stock['control']:
                continue
            record = records[m['name']]
            check(record['id']==int(mid) and record['typeinfo']['species']=='FlightControlUnit',mid)
            template = record['$template']
            base = records[package['port'][sid]['name']]['$template']
            source = next(row for row in stock['ships'].values() if row['name']==base)
            original = next(k for k,v in source['modules'].items() if v['name']==template)
            check(stock['air'][str(stock['ids'][base])]['groups'][original]==deck['groups'][mid],
                  'Flight group mismatch '+mid)
            controls[mid] = stock['control'][original]
            repaired.append(mid)
    return repaired


def merge_data(server,pack,repair,work):
    from hiei_ui import mo_read,mo_write
    stage = work/'server'
    check(stage.resolve()!=server.resolve(),'Use a separate staging directory')
    outputs = {}

    def emit(rel,data):
        old = (server/rel).read_bytes()
        if old==data:
            return
        target = stage/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
        outputs[rel] = [hashlib.sha256(content).hexdigest() for content in (old,data)]

    def local(name):
        return json.loads((server/name).read_bytes())

    def read(archive,name):
        return json.loads(archive.read(PREFIX+name))

    # Start with the repaired tables. Our old overlay already has the ten
    # repaired XI definitions. They must agree before adding new records.
    package = read(repair,SERVER)
    raw = repair.read(PREFIX+CLIENT)
    check(hashlib.sha256(raw).hexdigest()==package['clientSha256'],'Damaged repair package')
    original = read(pack,SERVER)
    for k in set(original)|set(package):
        check(k=='clientSha256' or original[k]==package[k],'Wrong 15.08 pack: '+k)
    document = json.loads(raw)
    old_document = local(CLIENT)
    current = local(SERVER)
    check(YAMATO not in current['port'] and package['port'][YAMATO]['index']==CODE,
          'Expected our runtime ARP Yamato')
    removed = {CODE+'_ARP_Yamato'} | {m['name'] for m in package['port'][YAMATO]['modules'].values()}
    check(all(k.startswith(CODE+'_') and k in document['records'] for k in removed),'Unexpected Yamato modules')
    records = merge_rows(old_document['records'],document['records'],removed)
    check(not any(k.startswith(CODE+'_') for k in records),'Duplicate Yamato record')
    check(len({v['id'] for v in records.values()})==len(records),'Duplicate supplemental IDs')
    for k,v in old_document.items():
        if k!='records':
            check(document[k]==v,'Different client metadata '+k)
    document['records'] = records
    client = encoded(document)
    emit(CLIENT,client)
    for field in ('port','items','assets','air','superShips','azurCrews','xiUpgrades'):
        package[field] = merge_rows(current[field],package[field],{YAMATO})
    for field in ('arena','battle'):
        for table in set(current[field])|set(package[field]):
            package[field][table] = merge_rows(current[field].get(table,{}),package[field].get(table,{}),{YAMATO})
    stock = local('data/ships.json')
    fixes = repair_air(package,records,dict(ships=stock,ids={v['name']:k for k,v in stock.items()},
                     control=local('data/arena_battle.json')['control'],air=local('data/arena_air.json')))
    print('Rebound flight controls',len(fixes))
    package['clientSha256'] = hashlib.sha256(client).hexdigest()
    emit(SERVER,encoded(package))
    additions = package['port'].keys()-current['port'].keys()
    for field in ('arena_air','arena_main_slots','arena_visual_slots','arena_sections','arena_skills','modern-tech-tree'):
        rel = 'data/'+field+'.json'
        old,src = local(rel),read(pack,rel)
        if field=='modern-tech-tree':
            # These are offer descriptions. Never change our existing
            # research links, custom prices or local ship/commander names.
            codes = {package['port'][key]['index'] for key in additions}
            for code,row in src['goldShips'].items():
                if code!=CODE and (code in codes or code not in old['goldShips']):
                    old['goldShips'][code] = row
            result = old
        elif field=='arena_air':
            check(src==old,'Stock RTS decks differ')
            continue
        else:
            dest = old['hulls'] if field=='arena_skills' else old
            incoming = src['hulls'] if field=='arena_skills' else src
            skip = {k for k in incoming if k.split('/')[0]==YAMATO}
            combined = merge_rows(dest,incoming,skip)
            if field=='arena_skills':
                old['hulls'] = combined
                result = old
            else:
                result = combined
        emit(rel,encoded(result))

    source_mo = work/'sideload.mo'
    source_mo.write_bytes(pack.read(PREFIX+LOCALE))
    strings = mo_read(server/LOCALE)
    translations = mo_read(source_mo)
    # 15.08 reuses the US code PASA510 for Malta. Its translation was
    # copied from Roosevelt (PASA008), even though their IDs differ.
    malta = package['port'].get('3760175056',{})
    if malta.get('name')=='PASA510_Malta' and translations.get('IDS_PASA510')==translations.get('IDS_PASA008'):
        reference = read(pack,'data/modern-tech-tree.json')['goldShips']['PBSA510']
        check(reference['id']==3760175056, 'Unexpected Malta alias')
        translations['IDS_PASA510'] = translations['IDS_PASA510_FULL'] = reference['title']
        translations['IDS_PASA510_DESCR'] = '马耳他号航空母舰。离线版采用中途岛级的旧版编队指挥系统。'
        for field in ('NUMBER','YEAR'):
            translations.pop('IDS_PASA510_'+field,None)
    for key,text in translations.items():
        if CODE not in key:
            strings.setdefault(key,text)
    emit(LOCALE,mo_write(strings))
    # Refuse to replace edited local sources. The installed version has
    # an extra Windows code page guard, which must also survive the merge.
    previous = {
        'port_ships.py': '91a87abf784a86bd0bc6c2156de78860551f04604fbac827f3b9392ead9b59e3',
        'port_tech_tree.py': '54d0b816a9611515fca2b51f5aba17058dd045a18880164b35aa498038d3d6f1',
        'ship_extensions.py': 'b15564b474e631f66fa5e2ca5c655689f798014f06cf0d8103165617a8baaff6',
    }
    guard = b"__file__.decode('mbcs' if os.name=='nt' else 'utf-8') if isinstance(__file__,bytes) else __file__"
    for path,digest in previous.items():
        original = (server/path).read_bytes()
        check(hashlib.sha256(original.replace(b'\r\n',b'\n')).hexdigest()==digest,
              'Review local changes before staging '+path)
        source = (Path(__file__).resolve().parents[1]/'server'/path).read_bytes().replace(b'\r\n',b'\n')
        if guard in original:
            check(b'os.path.abspath(__file__)' in source and original.count(guard)==1,path)
            source = source.replace(b'os.path.abspath(__file__)',b'os.path.abspath('+guard+b')',1)
        emit(path,source.replace(b'\n',b'\r\n') if b'\r\n' in original else source)
    (work/'updates.json').write_text(json.dumps(outputs,indent=2))
    (work/'added.json').write_bytes(encoded(sorted(additions)))
    print('Additional ships',len(additions),'aircraft carriers',len(additions & package['air'].keys()))
    return package


# In this build six carriers use five converted hulls (two share Shinano).
# Keep the RTS deckPlaceCount of each base, independent of hangar capacity.
# Hull, old RTS deck size, stern/bow limits, port/starboard spacing.
PARKING = {
    'JSA301_Shinano_1944': (32, -7.55, 2.15, -.50, .48),
    'ASA013_Essex_1945': (30, -8.15, 3.50, -.58, .32),
    'ASA009_Roosevelt_1947': (30, -7.55, 2.30, -.48, .37),
    'GSA004_Parseval_1945': (26, -6.55, 3.30, -.45, .27),
    'ASA026_Yorktown_1945': (36, -7.75, 4.45, -.52, .28),
}


def adapt_parking(work):
    """Add numbered RTS plane mounts only to new hulls. Keep part boundaries."""
    from copy import deepcopy
    import xml.etree.ElementTree as ET

    manifest = work/'assets.json'
    assets = json.loads(manifest.read_bytes())
    for hull,(count,stern,bow,left,right) in PARKING.items():
        parts,slots = {},{}
        for rel in assets:
            if '/'+hull+'/' not in rel or not rel.endswith('_ports.visual'):
                continue
            tree = ET.parse(work/'server'/rel)
            for parent in tree.iter('node'):
                for node in parent.findall('node'):
                    key = node.findtext('identifier','').strip()
                    if not re.fullmatch('HP_Deck_[0-9]+',key):
                        continue
                    idx = int(key[8:])
                    check(idx not in slots, 'Duplicate deck mount '+hull)
                    _,y,z = node.findtext('transform/row3').split()
                    parts[rel] = tree
                    slots[idx] = (float(z),parent,node,y)
        check(slots and sorted(slots)==list(range(len(slots))) and len(slots)<=count,hull)
        for _,parent,node,_ in slots.values():
            parent.remove(node)
        for i in range(count):
            z = stern+(bow-stern)*(i//2)/(count//2-1)+.12*(i%2)
            _,parent,source,y = min(slots.values(),key=lambda row:abs(row[0]-z))
            node = deepcopy(source)
            node.find('identifier').text = 'HP_Deck_%02d'%i
            node.find('transform/row3').text = '%.2f %s %.4f'%(left if i%2 else right,y,z)
            parent.append(node)
        for rel,tree in parts.items():
            data = ET.tostring(tree.getroot(),encoding='utf-8',short_empty_elements=False)
            (work/'server'/rel).write_bytes(data)
            assets[rel] = [len(data),zlib.crc32(data)]
        print(hull,len(slots),'->',count)
    manifest.write_text(json.dumps(assets))


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('server','pack','repair','work'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    server,work = args.server.resolve(),args.work.resolve()
    check(server.is_dir() and server not in work.parents and not work.exists(),
          'Use a fresh output directory outside the installation')
    work.mkdir(parents=True)
    with ZipFile(args.pack) as pack, ZipFile(args.repair) as repair:
        files = inventory(server,pack)
        merge_data(server,pack,repair,work)
        extract_assets(pack,files,work)
        adapt_parking(work)


if __name__=='__main__':
    main()
