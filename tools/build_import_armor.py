"""Build a local fitted-armor index. Read both clients in place, never export meshes."""
import argparse
import hashlib
import json
import math
import struct
from collections import Counter, defaultdict
from pathlib import Path

from arena_sections_export import PARTS, profile, read_boxes
from arp_roster import params
from build_ship_stats import CLIENT_PATH, client_component, local_ref, resolve, ship_names
from ship_asset_builder import Packages, check, read


def local_section(path):
    if not path.is_file():
        return None
    raw = path.read_bytes()
    end = len(raw) - 4
    cursor = end - read('I', raw, end)[0]
    start = 4
    while cursor < end:
        size, n = read('I16xI', raw, cursor)
        cursor += 24
        name = raw[cursor:cursor + n]
        cursor += (n + 3) & ~3
        if name.endswith(b'.armor'):
            return start, raw[start:start + size]
        start += (size + 3) & ~3


def package_section(raw):
    _, _, _, _, cc, ac, _, _, _, _, co, ao = read('6I6Q', raw)
    results = []
    for base, count in ((co, cc), (ao, ac)):
        for address in range(base, base + count * 32, 32):
            size, n, offset, ptr = read('4Q', raw, address)
            name = address + 8 + offset
            if raw[name:name + n - 1].endswith(b'.armor'):
                start = address + ptr
                check(start + size <= len(raw), 'Truncated geometry')
                results.append((start, raw[start:start + size]))
    check(len(results) == 1, 'Ambiguous armor section')
    return results[0]


def signature(blob):
    """Only the per-section material ID may differ between equivalent models."""
    raw = bytearray(blob)
    magic, *bounds, count = read('I6fI', raw)
    check(magic == 0x80000001 and 0 < count < 10000 and all(map(math.isfinite, bounds)),
          'Invalid collision header')
    offset, ids = 32, []
    for _ in range(count):
        material, n = read('I24xI', raw, offset)
        check(n % 3 == 0 and n <= 1000000, 'Invalid triangle list')
        ids.append(material)
        struct.pack_into('<I', raw, offset, 0)
        offset += 32 + n * 16
    check(offset == len(raw), 'Invalid collision size')
    return ids, hashlib.sha256(raw).digest()


def locate(pack, root, model, classes):
    path = model[:-6] + '.geometry'
    start, raw = package_section(pack.get(path))
    ids, digest = signature(raw)
    relative = (CLIENT_PATH.parents[1] / model).with_suffix('.primitives')
    local = local_section(root / relative)
    mapping = {}
    reason = 'missing'
    if local:
        keys, other = signature(local[1])
        reason = 'different'
        if digest == other:
            mapping = dict(zip(ids, keys))
            check(len(set(zip(ids, keys))) == len(mapping) == len(set(keys)), model)
            for old, new in mapping.items():
                check(new & 65535 <= 110, model)
                classes[old & 65535].add(new & 65535)
            reason = 'exact' if ids == keys else 'renumbered'
    if mapping:
        offset, raw = local
        source = dict(local=relative.as_posix(), offset=offset, size=len(raw))
    else:
        file, offset, size, codec, _, expanded = pack.files[path.lower()]
        check(codec == 5, path)
        source = dict(package=file.resolve().as_posix(), offset=offset, size=size,
                      expanded=expanded, start=start, length=len(raw))
    source.update(bounds=read('6f', raw, 4), sha256=hashlib.sha256(raw).hexdigest())
    return ids, mapping, source, reason, digest


def reuse_verified_models(found, classes):
    """A variant may share every collision byte with another installed hull."""
    available = defaultdict(list)
    for ids, mapping, source, _, digest in found.values():
        if 'local' in source:
            available[digest].append((source, [mapping[i] for i in ids]))
    for model, (ids, _, source, reason, digest) in found.items():
        if 'package' not in source:
            continue
        for alternative, local in available[digest]:
            # Matching geometry alone does not establish a material role.
            if len(ids) != len(local) or not all(
                    (new & 65535) == (old & 65535) if old & 65535 <= 110
                    else classes[old & 65535] == {new & 65535}
                    for old, new in zip(ids, local)):
                continue
            mapping = dict(zip(ids, local))
            if len(set(zip(ids, local))) == len(mapping) == len(set(local)):
                found[model] = ids, mapping, alternative.copy(), 'alias', digest
                break


def translate(keys, mapping, classes):
    # Keep every distinct plate separate, including unused and zero-thickness ones.
    # A modern class outside the legacy table needs unambiguous paired evidence.
    occupied = set(mapping.values())
    for key in sorted(keys - set(mapping)):
        kind = key & 65535
        if kind > 110:
            check(len(classes[kind]) == 1, 'Unknown material %d' % kind)
            kind = next(iter(classes[kind]))
        value = (key & ~65535) | kind
        while value in occupied:
            value += 65536
        mapping[key] = value
        occupied.add(value)
    check(len(occupied) == len(mapping), 'Aliased armor materials')


def build(root, official, version):
    def data(name):
        return json.loads((root / 'data' / (name + '.json')).read_bytes())

    stats = data('import-stats')
    check(stats['build'] == version, 'Rebuild ship stats for this version first')
    fleet = data('ship-extensions')['port']
    research = data('native-research')
    records = json.loads((root / CLIENT_PATH).read_bytes())['records']
    classic = params(root / 'client', '1219756')
    gp = params(official, version)['']
    names = ship_names(gp)
    pack = Packages(official, version, ('vehicles',), ('.geometry', '.splash'))
    groups = defaultdict(list)
    excluded = set(data('arp-roster')) | {'3542005456', '3552523984', '3552491216',
                                          '3559864016', '3560912592', '3549411024'}
    for sid, entry in stats['ships'].items():
        ship = fleet[sid]
        name = entry['name']
        check(sid not in excluded and '_ARP_' not in name and name == ship['name'], name)
        match = gp.get(name)
        if not match or str(match.id) != sid:
            candidates = names[name.partition('_')[2].lower(), ship['level'], ship['species']]
            check(len(candidates) == 1, name)
            match = gp[candidates[0]]
        check(match.typeinfo.species == ship['species'], name)
        modules = dict(ship['modules'], **research.get(sid, {}).get('upgrades', {}))
        for hid, body in entry['hulls'].items():
            mod = modules[hid]
            ref, _ = resolve(match, mod, 'hull')
            hull = getattr(match, ref)
            check(int(hull.health) == body['health'] and hull.model.startswith('content/gameplay/'), ref)
            native = client_component(records[name], mod, 'hull', classic)
            if not native and (not mod.get('prev') or ref in records[name].get('$components', {})):
                native = local_ref(records[name].get('$components', {}), ref, 'Hull')
            groups[hull.model].append((sid, hid, hull, native))

    classes = defaultdict(set)
    found = {m: locate(pack, root, m, classes) for m in groups}
    reuse_verified_models(found, classes)
    ships, sources, display, report = {}, {}, {}, []
    for model, group in groups.items():
        ids, mapping, source, reason, _ = found[model]
        translate(set(ids).union(*(set(h.armor) for _, _, h, _ in group)), mapping, classes)
        if 'package' in source:
            source['materials'] = [mapping[i] for i in ids]
        # Distinct namespace from the path hashes used by stock and ARP ships.
        ident = json.dumps([model, source['sha256'], source.get('materials')]).encode()
        mesh = hashlib.sha256(ident).hexdigest()
        sources[mesh] = source
        boxes = read_boxes(pack.get(model[:-6] + '.splash'))
        for sid, hid, hull, native in group:
            name = fleet[sid]['name']
            entry = ships.setdefault(sid, dict(name=name, hulls={}))
            parts = {k: vars(getattr(hull, k)) for k in PARTS if getattr(hull, k, None)}
            limit = stats['ships'][sid]['hulls'][hid]['apLimit']
            sections = profile(dict(name=name, hull=parts, apDamageLimitCoeff=limit),
                               dict(ref='hull', mesh=mesh), boxes, Counter())
            plates = {mapping[i]: v for i, v in hull.armor.items()}
            check(all(v >= 0 for v in plates.values()), name)
            entry['hulls'][hid] = dict(mesh=mesh, sections=sections, plates=plates)
            fields = records[name].get('$components', {}).get(native, {}).get('$set', {})
            visible = reason in ('exact', 'renumbered') and fields.get('model') == model
            if visible:
                views = display.setdefault(sid, dict(name=name, hulls={}))['hulls']
                patch = dict(model=model, plates=plates)
                check(views.setdefault(native, patch) == patch, 'Shared display conflict ' + name)
            report.append(dict(ship=sid, hull=hid, name=name, reason=reason, model=model,
                               missing=sorted(set(ids) - set(hull.armor)), display=visible))
    return dict(schema=1, build=version, ships=ships, sources=sources), display, report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    parser.add_argument('official', type=Path)
    parser.add_argument('build')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    index, client, audit = build(args.server, args.official, args.build)
    args.output.mkdir(parents=True, exist_ok=True)
    for key, obj in [('import-armor', index), ('armor-display', client), ('comparison', audit)]:
        (args.output / (key + '.json')).write_text(json.dumps(obj, sort_keys=True, allow_nan=False),
                                                   encoding='utf-8')
    print(len(index['ships']), 'ships,', len(index['sources']), 'meshes,', len(audit), 'hulls')
    print(Counter(row['reason'] for row in audit), sum(row['display'] for row in audit), 'views')
