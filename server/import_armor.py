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


def coordinate(value, anchors):
    a, b = anchors[0]
    if value < a:
        return b + (value-a)
    for x, y in anchors[1:]:
        if value == x:
            return y
        if value < x:
            return b + (value-a)*(y-b)/(x-a)
        a, b = x, y
    # Boxes and gun positions can extend beyond the mesh.
    return b + (value-a)


def transform(point, axes):
    return tuple(coordinate(x, axis) for x, axis in zip(point, axes))


def transform_box(box, axes):
    return transform(box[:3], axes) + transform(box[3:], axes)


def fit_template(spec, fallback):
    match = spec.get('rtsFit')
    if not match:
        return spec
    if fallback['species'] != 'AirCarrier' or fallback['mesh'] != match['template']:
        # The player installed a different visual template.
        return {k:v for k,v in spec.items() if k != 'rtsFit'}
    axes = match['axes']
    if len(axes) != 3 or any(not 2 <= len(axis) <= 4 or any(
            a >= x or b >= y for (a,b),(x,y) in zip(axis, axis[1:])) for axis in axes):
        raise ValueError('Invalid RTS hull anchors')
    if coordinate(0., axes[1]) != 0.:
        raise ValueError('Shifted waterline')
    # The same official mesh may also be in service on an unmodified hull.
    key = hashlib.sha256(json.dumps([spec['mesh'], match], sort_keys=True).encode('ascii')).hexdigest()
    parts = {k:dict(p, boxes=[transform_box(box, axes) for box in p['boxes']])
             for k,p in spec['sections']['parts'].items()}
    return dict(spec, mesh=key, sections=dict(spec['sections'], mesh=key, parts=parts),
                fittedBounds=transform_box(spec['source']['bounds'], axes))


def fit(spec, fallback):
    if not spec:
        return fallback
    try:
        read_source(spec['source'])
        spec = fit_template(spec, fallback)
    except (IOError, OSError, ValueError, zlib.error) as error:
        if spec['mesh'] not in _warned:
            print('Using previous armor for %s: %s' % (spec['mesh'], error))
            _warned.add(spec['mesh'])
        return fallback
    return dict(fallback, **spec)
