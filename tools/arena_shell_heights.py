"""Build optional shell-only height tiles from a local 1219756 client (Python 3)."""
import base64
import io
import json
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import arena_terrain_export as terrain

OPERATIONS = ('naval_base','naval_defense','labyrinth','atoll','advance','s09_LePVE','uss_cl')


def export(client, output, package):
    if package == 'ring':
        import arena_ring_heights
        return arena_ring_heights.export(Path(client), output)
    tiles = {}
    for world, name, data in terrain.resources(str(client), package):
        match = terrain.CHUNK_FILE.match(name)
        if not match:
            continue
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            raw = archive.read('terrain2/heights')
        magic, size, depth, _, version, low, high, _ = struct.unpack_from('<4s4I2fI',raw)
        if high < 0:
            continue
        if magic != b'hmp\0' or size != depth or size not in (133,261) or version != 4:
            raise ValueError((world,name,size,depth))
        values = terrain.png_rgba(raw[36:],size)
        cells = size-5
        # Native level zero has two extra vertices around each edge.
        samples = [max(-32000,min(32000,round(v/10.)))
                   for row in range(2,size-2)
                   for v in values[row*size+2:(row+1)*size-2]]
        blob = struct.pack('<%dh'%len(samples),*samples)
        x,z = map(terrain.signed_hex,match.groups())
        tiles['%d,%d'%(x,z)] = [cells,base64.b64encode(zlib.compress(blob)).decode('ascii')]
    path = output/(world.split('/')[-1]+'.json')
    path.write_text(json.dumps(tiles,separators=(',',':')),encoding='ascii')
    print(world,len(tiles),path.stat().st_size,flush=True)


if __name__ == '__main__':
    dest = Path(sys.argv[2])
    dest.mkdir(parents=True,exist_ok=True)
    for package in sys.argv[3:] or terrain.PACKAGES+OPERATIONS:
        export(sys.argv[1],dest,package)
