"""Build 1219756 coastline caches and a local index for optional briefing art."""
import argparse
import json
from pathlib import Path
import struct
import zlib

from arena_terrain_export import build

ART = dict(arctic='s12_WW2_OP1', tokyo='s13_WW2_OP2', pacific='s14_WW2_OP3',
           trial='op_15_low_lvl_1', swarm='op_16_low_lvl_2', hive='op_17_low_lvl_3')


def artwork(root, build_id):
    """Reference the user's package in place. No artwork is included in the patch."""
    index = (root/'bin'/build_id/'idx/gui.idx').read_bytes()
    package = (root/'res_packages/gui_0001.pkg').resolve(strict=True)
    count, files, volumes, _, names_at, files_at, _ = struct.unpack_from('<4I3Q',index,16)
    if index[:4]!=b'ISFP' or volumes!=1:
        raise ValueError('Unsupported GUI package')
    table = {}
    for p in range(16+names_at,16+names_at+count*32,32):
        size, offset, key, parent = struct.unpack_from('<4Q',index,p)
        table[key] = index[p+offset:p+offset+size-1].decode(),parent
    wanted = {'gui/maps_bg/'+name+'.jpg':mode for mode,name in ART.items()}
    entries = {}
    with package.open('rb') as f:
        for p in range(16+files_at,16+files_at+files*48,48):
            key,_,offset,codec,_,size,crc,length = struct.unpack_from('<3Q4IQ',index,p)
            name,parent = table[key]
            if not name.endswith('.jpg'):
                continue
            while parent in table:
                part,parent = table[parent]
                name = part+'/'+name
            if name not in wanted:
                continue
            f.seek(offset)
            raw = f.read(size)
            image = zlib.decompress(raw,-15) if codec==5 else raw
            if (codec not in (0,5) or not image.startswith(b'\xff\xd8') or
                    len(image)!=length or zlib.crc32(image)!=crc):
                raise ValueError('Invalid artwork for '+name)
            entries[wanted[name]] = [offset,codec,size,crc,length]
    if set(entries)!=set(ART):
        raise ValueError('Missing briefing backgrounds')
    return dict(package=str(package),size=package.stat().st_size,entries=entries)


def stage(client, output, official=None, build_id='13699633'):
    output.mkdir(parents=True,exist_ok=True)
    for package in ('advance','s09_LePVE','uss_cl'):
        name,terrain = build(str(client),package)
        target = output/(name.split('/')[-1]+'.json')
        target.write_text(json.dumps(terrain,separators=(',',':')),encoding='ascii')
        print(target.name,terrain['bounds'])
    if official:
        data = artwork(official,build_id)
        (output/'operation_art.json').write_text(json.dumps(data),encoding='ascii')
        print('Indexed original backgrounds:', sorted(data['entries']))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('client',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--official',type=Path)
    parser.add_argument('--build',default='13699633')
    args = parser.parse_args()
    stage(args.client,args.output,args.official,args.build)
