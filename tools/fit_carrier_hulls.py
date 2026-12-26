"""Stage numeric envelope corrections for imported carriers on stock RTS templates."""
import argparse
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

from arp_roster import params
from build_ship_stats import CLIENT_PATH, client_component
from ship_asset_builder import check


def envelope(raw):
    bounds = struct.unpack_from('<6f', raw, 4)
    offset = 32
    points = []
    decks = Counter()
    for _ in range(struct.unpack_from('<I', raw, 28)[0]):
        count = struct.unpack_from('<I', raw, offset + 28)[0]
        offset += 32
        for i in range(offset, offset + count * 16, 48):
            a, b, c = struct.iter_unpack('<3f4x', raw[i:i + 48])
            # The flight deck is the dominant horizontal surface above water.
            if a[1] > .4 and max(abs(a[1] - p[1]) for p in (b, c)) < .002:
                area = abs((b[0]-a[0])*(c[2]-a[2]) - (c[0]-a[0])*(b[2]-a[2]))
                decks[round(a[1], 3)] += area
            for (x, y, z), (u, v, w) in ((a, b), (b, c), (c, a)):
                if y == 0:
                    points.append((x, z))
                elif y * v < 0:
                    t = y / (y - v)
                    points.append((x + t * (u - x), z + t * (w - z)))
        offset += count * 16
    check(offset == len(raw) and points, 'Invalid waterline')
    x, z = zip(*points)
    # A hangar floor can be larger than an armored flight deck (Essex).
    largest = max(decks.values())
    deck, area = max((y, a) for y, a in decks.items() if a >= .5 * largest)
    check(area > 2 and bounds[1] < 0 < deck < bounds[4], 'Unknown flight deck')
    return ((bounds[0], min(x), max(x), bounds[3]), (bounds[1], 0., deck, bounds[4]),
            (bounds[2], min(z), max(z), bounds[5]))


def axis(src, dst):
    # A nearly vertical side can share an extremum with the waterline.
    # Keep a small positive slope so adjacent plates never collapse.
    anchors = [(src[0], dst[0])]
    for i, j in ((1, 0), (2, 3)):
        span = src[i] - src[j]
        if abs(span) > .01 and (dst[i] - dst[j]) / span <= 8:
            slope = max(.025, (dst[i] - dst[j]) / span)
            anchors.append((src[i], dst[i] if slope > .025 else dst[j] + span * slope))
    anchors.append((src[3], dst[3]))
    return anchors


def stock_model(record, module, classic):
    parts = record.get('$components', {})
    base = classic[record.get('$base') or record['$template']]
    ref = client_component(record, module, 'hull', classic)
    if ref and ref not in parts:
        return getattr(base, ref).model


def stage(root, index, report):
    def data(name):
        return json.loads((root / 'data' / (name + '.json')).read_bytes())

    records = json.loads((root / CLIENT_PATH).read_bytes())['records']
    classic = params(root / 'client', '1219756')
    fleet = data('ship-extensions')['port']
    research = data('native-research')
    changed = []
    for row in report:
        sid, hid = row['ship'], row['hull']
        ship = fleet[sid]
        if ship['species'] != 'AirCarrier':
            continue
        name = ship['name']
        check(name == row['name'] == index['ships'][sid]['name'] and
              '_ARP_' not in name and sid != '3542005456', name)
        spec = index['ships'][sid]['hulls'][hid]
        spec.pop('rtsFit', None)
        source = index['sources'][spec['mesh']]
        if 'local' not in source or row['reason'] not in ('exact', 'renumbered'):
            continue
        module = dict(ship['modules'], **research.get(sid, {}).get('upgrades', {}))[hid]
        template = stock_model(records[name], module, classic)
        if not template or template == row['model']:
            continue
        path = (CLIENT_PATH.parents[1] / row['model']).with_suffix('.primitives')
        check(path.as_posix() == source['local'], name)
        with (root / path).open('rb') as stream:
            stream.seek(source['offset'])
            raw = stream.read(source['size'])
        check(hashlib.sha256(raw).hexdigest() == source['sha256'], name)
        key = hashlib.sha256(template.encode()).hexdigest()
        target = (root / 'data/armor' / (key + '.armor')).read_bytes()
        src, dst = envelope(raw), envelope(target)
        spec['rtsFit'] = dict(template=key, axes=[axis(a, b) for a, b in zip(src, dst)])
        changed.append(dict(ship=sid, hull=hid, template=template, before=src, target=dst))
    return changed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('index', type=Path)
    parser.add_argument('comparison', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    index = json.loads(args.index.read_bytes())
    report = stage(args.server, index, json.loads(args.comparison.read_bytes()))
    args.output.mkdir(parents=True, exist_ok=True)
    for name, obj in [('import-armor', index), ('carriers', report)]:
        (args.output / (name + '.json')).write_text(
            json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':')), encoding='ascii')
    print(len({r['ship'] for r in report}), 'carriers,', len(report), 'hulls')
