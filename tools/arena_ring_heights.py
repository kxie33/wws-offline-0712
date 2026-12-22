"""Bake 05_Ring shell heights from the installed client's static coast models."""
import sys, math, json, base64, zlib
from array import array
from arena_maps_export import package_files, BUILD, get_xml, vector
from pathlib import Path
import re
import struct

def sections(b):
    off = len(b) - 4 - struct.unpack_from('<I', b, len(b) - 4)[0]
    ptr = 4
    while off < len(b) - 4:
        size, n = struct.unpack_from('<I16xI', b, off)
        yield (b[off + 24:off + 24 + n].decode().split('.')[-1], b[ptr:ptr + size])
        off += 24 + (n + 3 & ~3)
        ptr += size + 3 & ~3

def export(client, out):
    idx = (client / 'bin/1219756/idx/spaces_ring.idx').read_bytes()
    names = set((n.decode() for n in re.findall(b'[0-9a-f]{8}o\\.chunk|LNC[0-9]+_Ring\\.primitives', idx)))
    f = package_files(client, BUILD, 'spaces_ring', names)
    models = {}
    for n in names:
        if not n.endswith('primitives'):
            continue
        sec = dict(sections(f[n][2]))
        vb = sec['vertices']
        ib = sec['indices']
        nv = struct.unpack_from('<I', vb, 64)[0]
        stride = (len(vb) - 68) // nv
        verts = [struct.unpack_from('<3f', vb, 68 + i * stride) for i in range(nv)]
        ids = struct.unpack_from('<%dH' % struct.unpack_from('<I', ib, 64)[0], ib, 72)
        models[n] = (verts, list(zip(ids[::3], ids[1::3], ids[2::3])))

    def signed(s):
        return ((int(s, 16) + 32768) % 65536 - 32768) * 100
    if len(models) != 8:
        raise ValueError('Unexpected Ring coast model set')
    # Rasterize the highest triangle at each grid node. Duplicate shared tile edges.
    cells = 512
    scale = cells / 100.0
    tiles = {}
    instances = 0
    for n in sorted(names):
        if not n.endswith('chunk'):
            continue
        for model in get_xml(f, n).findall('model'):
            key = model.findtext('resource', '').strip().split('/')[-1].replace('.model', '.primitives')
            if key not in models:
                continue
            instances += 1
            v, tri = models[key]
            a, b, c, d = [vector(row.text) for row in model.find('transform')]
            ox, oz = (signed(n[:4]) + d[0], signed(n[4:8]) + d[2])
            pts = [((ox + x * a[0] + y * b[0] + z * c[0]) * scale, d[1] + x * a[1] + y * b[1] + z * c[1], (oz + x * a[2] + y * b[2] + z * c[2]) * scale) for x, y, z in v]
            for i, j, k in tri:
                X, Y, Z = pts[i]
                U, V, W = pts[j]
                A, B, C = pts[k]
                if max(Y, V, B) < -2:
                    continue
                det = (U - X) * (C - Z) - (A - X) * (W - Z)
                if abs(det) < 1e-10:
                    continue
                for z in range(math.ceil(min(Z, W, C)), math.floor(max(Z, W, C)) + 1):
                    for x in range(math.ceil(min(X, U, A)), math.floor(max(X, U, A)) + 1):
                        u = ((x - X) * (C - Z) - (z - Z) * (A - X)) / det
                        w = ((z - Z) * (U - X) - (x - X) * (W - Z)) / det
                        if u < 0 or w < 0 or u + w > 1:
                            continue
                        h = round(100 * (Y + u * (V - Y) + w * (B - Y)))
                        if h <= -200:
                            continue
                        for tx in range((x - 1) // cells, x // cells + 1):
                            for tz in range((z - 1) // cells, z // cells + 1):
                                if (tx, tz) not in tiles:
                                    tiles[tx, tz] = array('h', [-200]) * (cells + 1) ** 2
                                grid = tiles[tx, tz]
                                index = (z - tz * cells) * (cells + 1) + x - tx * cells
                                if grid[index] < h:
                                    grid[index] = h
    if instances != 482 or not tiles or sys.byteorder != 'little':
        raise ValueError(('Unexpected Ring geometry or platform', instances))
    out.mkdir(parents=True, exist_ok=True)
    (out / '05_Ring.json').write_text(json.dumps({'%d,%d' % key: [cells, base64.b64encode(zlib.compress(grid)).decode()] for key, grid in tiles.items()}))
    print(instances, len(tiles))
if __name__ == '__main__':
    export(Path(sys.argv[1]), Path(sys.argv[2]))
