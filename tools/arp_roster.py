"""Match official ARP pairs to native 0.7.12 assets, emit only identifiers and labels."""
import argparse
import io
import json
import pickle
import zlib
from pathlib import Path
from xml.etree import ElementTree
from packages import package_files
from maya_assets import voice_paths, BANK

NAMES = {'Kongou':'金刚','Kirishima':'雾岛','Haruna':'榛名','Myoko':'妙高',
         'Ashigara':'足柄','Haguro':'羽黑','Nachi':'那智'}
CUSTOM = {'PJSB700','PJSB708','PJSC708','PJSC718'}


class Record:
    pass


class Reader(pickle.Unpickler):
    def find_class(self, module, name):
        if module == 'GameParams' and name in ('GPData','TypeInfo','GameParams','GameParamsManager','GameParameter'):
            return Record
        if (module,name) == ('copy_reg','_reconstructor'):
            return lambda *args: Record()
        if module == '__builtin__' and name in ('object','all','any','set','frozenset'):
            return dict(object=object, all=all, any=any, set=set, frozenset=frozenset)[name]
        raise ValueError((module,name))


def params(root, version):
    name = 'GameParams.data'
    raw = package_files(root,version,'system_data',{name})[name][2]
    return Reader(io.BytesIO(zlib.decompress(raw[::-1])),encoding='latin1').load()


def collect(server, modern, version):
    client = server/'client'
    legacy = params(client,'1219756')
    official = params(modern,version)['']
    dock = json.loads((server/'data/ships.json').read_bytes())
    mod = client/'bin/1219756/res_mods/0.7.12.0'
    bank = mod/BANK
    xml = (bank/'mod.xml').read_bytes() if (bank/'mod.xml').exists() else package_files(
        client,'1219756','sound_mods_official',{'mod.xml'},BANK.rstrip('/'))['mod.xml'][2]
    voices = {name:set() for name in NAMES}
    for _,crew,files,_,_ in voice_paths(ElementTree.fromstring(xml)):
        if crew in voices:
            voices[crew].update(files)
    clips = set.union(*voices.values())
    package_files(client,'1219756','sound_mods_official',clips,BANK.rstrip('/'))
    portraits = {name+'.png' for name in NAMES}
    package_files(client,'1219756','gui',portraits,'gui/crew_commander/base/Japan')
    catalog = {}
    models = set()
    for key,ship in sorted(official.items()):
        if not key.startswith('PJS') or getattr(ship,'peculiarity',None)!='arpeggio':
            continue
        if ship.group=='disabled' or ship.index in CUSTOM:
            continue
        name = key.split('_')[-1]
        if name not in NAMES or key not in legacy:
            raise ValueError('New hull requires manual review: '+key)
        old = legacy[key]
        crew, = [c for k,c in official.items() if k.startswith('PJW') and
                 getattr(getattr(c,'CrewPersonality',None),'personName',None)==name]
        local = legacy[crew.name]
        hull, = [x for x in old.peculiarityModels.values() if '/ship/' in x]
        stem = Path(hull).stem
        models.add(stem + '_MidBack.primitives' if stem.startswith('JSB') else stem + '.primitives')
        models.add(stem.replace('_TGS','_Arpeggio_Hull') + '_a.dds')
        row = dock[str(ship.id)]
        if not (old.id==ship.id and row['name']==key and row['level']==ship.level and
                row['group']=='peculiar' and not row['permoflages'] and row['costGold']>0 and
                local.id==crew.id and local.CrewPersonality.personName==name and
                local.CrewPersonality.peculiarity=='arpeggio' and voices[name]):
            raise ValueError('Incompatible pair: '+key)
        catalog[str(ship.id)] = dict(name=key, captain=crew.id, label='ARP '+NAMES[name]+' ('+name+')')
        print(ship.index,crew.index,hull.split('/')[-1],len(voices[name]))
    for f in (client/'bin/1219756/idx').glob('vehicles*.idx'):
        raw = f.read_bytes()
        present = {k for k in models if k.encode() in raw}
        if present:
            package_files(client,'1219756',f.stem,present)
            models -= present
    if models or len(catalog)!=len(NAMES):
        raise ValueError(('Incomplete native roster',models,len(catalog)))
    return catalog


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server',type=Path)
    parser.add_argument('modern',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--version',default='13699633')
    args = parser.parse_args()
    rows = collect(args.server,args.modern,args.version)
    args.output.write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n',encoding='ascii')
