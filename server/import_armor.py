"""Optional collision index for fitted imported hulls (Python 2.7)."""
import hashlib
import json
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.abspath(__file__))
# Pin verified package sections for the session so an official update cannot
# invalidate an already fitted ship. Local loose files use a bounded cache.
_packages = {}
_local = {}
_warned = set()


def bind(profiles, build):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'import-armor.json')
    if not os.path.isfile(path):
        return
    with open(path, 'rb') as stream:
        data = json.load(stream)
    if (data.get('schema') != 1 or data['build'] != build or
            set(data['ships']) != set(map(str, profiles))):
        raise ValueError('Incompatible imported armor index')
    # import_stats has already checked the ship identity and excluded ARP.
    for sid, ship in profiles.items():
        row = data['ships'][str(sid)]
        if row['name'] != ship['name'] or set(row['hulls']) != set(ship['hulls']):
            raise ValueError('Incompatible armor hulls for ' + ship['name'])
        for hid, hull in ship['hulls'].items():
            spec = row['hulls'][hid]
            if (spec['mesh'] != spec['sections']['mesh'] or not spec['plates'] or
                    any(int(k) & 65535 > 110 or v < 0 for k, v in spec['plates'].items())):
                raise ValueError('Invalid armor table ' + hid)
            hull['armorProfile'] = dict(spec, source=data['sources'][spec['mesh']])


def read_source(source):
    """Read a single verified collision section without writing client assets."""
    packaged = 'package' in source
    cache = _packages if packaged else _local
    digest = source['sha256']
    if digest in cache:
        return cache[digest]
    if packaged:
        path = source['package']
        if (not os.path.isabs(path) or not path.endswith('.pkg') or
                os.path.basename(os.path.dirname(path)) != 'res_packages'):
            raise ValueError('Invalid vehicle package')
    else:
        relative = source['local']
        if (not relative.startswith('client/bin/1219756/res_mods/0.7.12.0/content/gameplay/')
                or not relative.endswith('.primitives') or '..' in relative or '\\' in relative):
            raise ValueError('Invalid collision model')
        path = os.path.join(ROOT, relative)
    if source['offset'] < 0 or not 0 < source['size'] <= 16777216:
        raise ValueError('Invalid collision range')
    with open(path, 'rb') as stream:
        stream.seek(source['offset'])
        raw = stream.read(source['size'])
    if packaged:
        if not 0 < source['expanded'] <= 16777216:
            raise ValueError('Oversized geometry')
        data = zlib.decompressobj(-15).decompress(raw, source['expanded'] + 1)
        if len(data) != source['expanded']:
            raise ValueError('Changed geometry size')
        start = source['start']
        raw = data[start:start + source['length']]
    if (hashlib.sha256(raw).hexdigest() != digest or len(raw) < 32 or
            list(struct.unpack_from('<6f', raw, 4)) != source['bounds']):
        raise ValueError('Collision section mismatch')
    if not packaged and len(cache) >= 32:
        cache.pop(next(iter(cache)))
    cache[digest] = raw
    return raw


def fit(spec, fallback):
    if not spec:
        return fallback
    try:
        read_source(spec['source'])
    except (IOError, OSError, ValueError, zlib.error) as error:
        if spec['mesh'] not in _warned:
            print('Using previous armor for %s: %s' % (spec['mesh'], error))
            _warned.add(spec['mesh'])
        return fallback
    return dict(fallback, **spec)
