"""Read-only access to the 1219756 client's own GUI art, by catalog identifier."""
import json,os,struct,zlib
from scenario_catalog import SCENARIOS
from native_bootstrap import ROOT
from port_ships import SHIPS, REFITS
from ship_extensions import PACKAGE
from port_items import ITEMS

PATH=os.path.join(ROOT,'client/res_packages/gui_0001.pkg')
INDEX=os.path.join(ROOT,'client/bin/1219756/idx/gui.idx')

def index():
    with open(INDEX,'rb') as f:data=f.read()
    names,count,vols,_,na,fa,va=struct.unpack_from('<4I3Q',data,16)
    if data[:4]!='ISFP' or vols!=1:raise ValueError('Expected 1219756 GUI package')
    length,offset,volume=struct.unpack_from('<3Q',data,16+va)
    start=16+va+offset
    if data[start:start+length-1].split('/')[-1]!=os.path.basename(PATH):
        raise ValueError('Unexpected GUI volume')
    table={}
    for i in xrange(names):
        pos=16+na+32*i
        n,rel,key,parent=struct.unpack_from('<4Q',data,pos)
        table[key]=data[pos+rel:pos+rel+n-1],parent
    catalog={}
    for i in xrange(count):
        key,vol,offset,compression,_,size,crc,length=struct.unpack_from('<3Q4IQ',data,16+fa+i*48)
        name,parent=table[key]
        if not name.endswith(('.png','.jpg')):continue
        while parent in table:
            folder,parent=table[parent]
            name=folder+'/'+name
        if vol==volume and compression in (0,5) and length<=8*1024*1024:
            catalog[name.lower()]=(offset,compression,size,crc,length)
    return catalog

def manifest(catalog):
    art={}
    def bind(key,name):
        entry=catalog.get('gui/'+name.lower())
        if entry:art['/art/'+key]=entry
    for mode,asset in [('newport','pcvo004_op_01_04_s02_naval_defense'),
                       ('whale','pcvo002_op_01_02_s01_navalbase'),
                       ('raptor','pcvo003_op_01_03_s03_labyrinth'),
                       ('frontier','pcvo009_op_02_02_s06_atoll'),
                       ('aegis','pcvo001_op_01_01_37_ridge'),
                       ('narai','pcvo008_op_02_03_s07_advance'),
                       ('hermes','pcvo010_op_09_s09_lepve'),
                       ('cherry','pcvo011_op_10_s10_uss_cl')]:
        bind('operation-'+mode+'.png','pve/operation_briefing/'+asset+'.png')
    for op in SCENARIOS:
        if '/art/operation-'+op.mode+'.png' not in art:
            bind('operation-'+op.mode+'.png','maps_bg/'+op.KEY+'.png')
    bind('operation-annihilation.png','ship_previews/PJSB018.png')
    for sid,ship in SHIPS.items():
        bind('s%d.png'%sid,'ship_previews/'+ship['index']+'.png')
        nation=ship['nation']
        bind('n'+nation+'.png','nation_flags/big/flag_'+nation+'.png')
    folders={'Ability':'consumables/consumable_','Camouflage':'camouflages/',
             'Modernization':'modernization_icons/icon_modernization_','Flags':'signal_flags/',
             'Ensign':'ensigns/','Permoflage':'permoflages/','Skin':'permoflages/'}
    for key,item in ITEMS.items():
        if item['kind'] in folders:
            bind('i%d.png'%key,folders[item['kind']]+item['name']+'.png')
    for key,name in [('clan','almanac/almanac_clanbase'),('shop','profile/profile_account'),
            ('inventory','almanac/almanac_credits'),('armory','browser_bg'),
            ('base','almanac/almanac_default'),('naval','profile/profile_clubs'),
            ('carrier','almanac/almanac_cvbg')]:
        bind('bg-'+key+'.jpg','bg/'+name+'.jpg')
    for k in ('gold','credits','coal','steel','freexp','elitexp','oil','premium','barCapacity','Crew'):
        bind(k+'.png','reward_icons/icon_reward_'+('clanResource' if k=='oil' else k)+'.png')
    return art

ART=manifest(index())

def operation_art(index_path):
    # An update to the optional modern client must never block port startup.
    result={}
    try:
        with open(index_path,'rb') as stream:
            data=json.load(stream)
        package=data['package']
        if os.path.basename(package)!='gui_0001.pkg' or os.path.getsize(package)!=data['size']:
            return result
        with open(package,'rb') as stream:
            for op in SCENARIOS:
                if op.mode not in data['entries']:
                    continue
                offset,codec,size,crc,length=data['entries'][op.mode]
                if not (0<size<=2097152 and 0<length<=2097152 and codec in (0,5)):
                    continue
                stream.seek(offset)
                raw=stream.read(size)
                if codec:
                    raw=zlib.decompressobj(-15).decompress(raw,length+1)
                if (raw.startswith(b'\xff\xd8') and len(raw)==length and
                        zlib.crc32(raw)&0xffffffff==crc):
                    result['/art/operation-'+op.mode+'.jpg']=(raw,)
    except (IOError,OSError,TypeError,ValueError,KeyError,OverflowError,zlib.error):
        pass
    return result

ART.update(operation_art(os.path.join(os.path.dirname(os.path.abspath(__file__)),'operation_art.json')))

def operation_url(mode):
    base='/art/operation-'+mode
    return base+('.jpg' if base+'.jpg' in ART else '.png')
if '/art/s3762206512.png' in ART:
    ART['/art/s3247355696.png']=ART['/art/s3762206512.png']
# Only fixed, catalogued filenames may be served outside gui_0001.pkg.
def _loose_art():
    root=os.path.join(ROOT,'client/bin/1219756/res_mods/0.7.12.0/gui')
    for nation in ('Spain','Europe','Netherlands'):
        flag=os.path.join(root,'nation_flags','big','flag_'+nation+'.png')
        if os.path.isfile(flag):
            ART['/art/n'+nation+'.png']=flag
    for key,item in ITEMS.items():
        if item['kind']!='Modernization' or not item['name'].replace('_','').isalnum():
            continue
        icon=os.path.join(root,'modernization_icons','icon_modernization_'+item['name']+'.png')
        if os.path.isfile(icon):
            ART['/art/i%d.png'%key]=icon
    ships = [3560912592,3559864016,3247355696]+([3549411024] if 3549411024 in SHIPS else [])
    ships.extend(int(key) for key in PACKAGE.get('port', {}))
    for sid in ships+list(REFITS):
        code=SHIPS[sid]['index']
        if len(code)!=7 or not code.isalnum():
            raise ValueError('Invalid imported artwork identifier')
        name=os.path.join(root,'ship_previews',code+'.png')
        if os.path.isfile(name):
            ART['/art/s%d.png'%sid]=name
    for sid,plan in REFITS.items():
        fallback = '/art/s%d.png'%plan['base']
        if fallback in ART:
            ART.setdefault('/art/s%d.png'%sid, ART[fallback])
    badge=os.path.join(root,'exteriors/skins/PJES319_Musashi_ARP.png')
    if os.path.isfile(badge):
        ART['/art/i3559864016.png']=badge
    if 4167593904 in ITEMS:
        name=os.path.join(root,'permoflages/PCEP121_Permo_11_lvl.png')
        if os.path.isfile(name):
            ART['/art/i4167593904.png']=name

_loose_art()

def load(path):
    if isinstance(ART[path],tuple) and len(ART[path])==1:
        return ART[path][0]
    if isinstance(ART[path],basestring):
        with open(ART[path],'rb') as stream:
            data=stream.read(1024*1024+1)
        if not data.startswith('\x89PNG\r\n\x1a\n') or len(data)>1024*1024:
            raise ValueError('Invalid XI artwork')
        return data
    offset,compression,size,crc,length=ART[path]
    with open(PATH,'rb') as f:
        f.seek(offset)
        data=f.read(size)
    if compression:data=zlib.decompress(data,-15)
    if len(data)!=length or (zlib.crc32(data)&0xffffffff)!=crc:
        raise ValueError('Corrupt 1219756 artwork')
    return data
