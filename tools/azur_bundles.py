"""Stage the three local AL variants using the 1219756 commander and paint schemas."""
from collections import defaultdict
from copy import deepcopy
from io import BytesIO
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
import hashlib
import json
import re

from PIL import Image
from voice_events import match_voice, voice_paths
from ship_asset_builder import ROOT, SOURCE, Packages, add, check, dds_convert, dds_header, write


# The variant and base ships share the surface texture coordinates on these hulls.
# Re-use the legacy permanent finish IDs and select their pattern by variant name.
FAMILIES = {
    'PGSC890': ('PGW507_Azur_Hindenburg', 'PGW301_Azur_Hipper', 'GER_group_3',
                'GSC405_Hindenburg_AzurLane', 'GSC405_Hindenburg_AzurLane_DeckHouse',
                ('16171d', 'e31b35', 'ff7434', '959aa7')),
    'PISB708': ('PIW300_Azur_Littorio', 'PAW302_Azur_Enterprise', 'ITA_group_2',
                'ISB014_Roma_1943_Azur_Hull', 'ISB014_Roma_1943_Azur_Deckhouse',
                ('22202c', 'b32c2a', '297150', 'e6dcc7')),
    'PASB918': ('PAW474_Azur_Massachusetts', 'PAW302_Azur_Enterprise', 'USN_group_1',
                'ASB427_Massachusetts_Azur', None,
                ('151924', '354565', '77f7f8', 'e9e6ee')),
}
BANK = 'banks/OfficialMods/Azur_Lane/'
XML = BANK + 'mod.xml'


def parameters(client, package):
    """Generate the three native records without modifying any stock commander."""
    modern = (SOURCE/'server/data/params-local.raw.json').read_bytes()
    stock = json.loads((SOURCE/'research/rts-0712-params.full.json').read_bytes())
    ids = {s.get('id') for s in stock.values()}
    crews = {}
    for sid, ship in package['port'].items():
        if ship['index'] not in FAMILIES:
            continue
        name, template = FAMILIES[ship['index']][:2]
        start = modern.index(('"' + name + '":{').encode()) + len(name) + 3
        entry = json.JSONDecoder().raw_decode(modern[start:start+524288].decode('utf8','ignore'))[0]
        identity = entry['id']
        person = entry['CrewPersonality']['personName']
        nation = ship['nation']
        check(entry['name'] == name and name == entry['index'] + '_' + person and
              entry['typeinfo']['nation'] == nation and identity not in ids and
              entry['CrewPersonality']['peculiarity'] == 'azurlane', name)
        check(stock[template]['CrewPersonality']['isPerson'], template)
        source = [template, 'CrewPersonality']
        values = {'personName': person}
        if stock[template]['typeinfo']['nation'] != nation:
            values['ships'] = {'$derive': source + ['ships'], '$drop': [], '$set': {'nation': [nation]}}
        client['records'][name] = {
            '$base': template, 'id': identity, 'index': entry['index'], 'name': name,
            'typeinfo': {'type': 'Crew', 'nation': nation, 'species': None},
            '$components': {'CrewPersonality': {'$derive': source, '$drop': [], '$set': values}}}
        crews[sid] = dict(id=identity, person=person)
        ids.add(identity)
    check(len(crews) == len(FAMILIES), 'Missing AL ships')
    package['azurCrews'] = crews


def voices(people, put):
    opts = dict(includes=('sound_mods_official',), extensions=('.xml', '.wem'))
    old = Packages(ROOT/'server/client', '1219756', **opts)
    new = Packages(**opts)
    legacy = ET.fromstring(old.get(XML))
    references = defaultdict(set)
    clips = {}
    for key, crew, files, _, _ in voice_paths(ET.fromstring(new.get(XML))):
        if crew == 'Azur_Hipper':
            for f in files:
                if f.lower() != 'tishina.wem':
                    references[f.lower()].add(key)
        if crew in people:
            clips[key, crew] = files
    selected = set()
    counts = defaultdict(int)
    for key, crew, files, container, path in list(voice_paths(legacy)):
        if crew != 'Azur_Hipper':
            continue
        target = match_voice(key, files, references)
        if not target:
            continue
        for person in sorted(people):
            names = [n for n in clips[target, person] if n.lower() != 'tishina.wem']
            if not names:
                continue
            row = deepcopy(path)
            for state in row.findall('StateList/State'):
                if state.findtext('Name') == 'CrewName':
                    state.find('Value').text = person
            filelist = row.find('FilesList')
            filelist.clear()
            for name in names:
                check(re.fullmatch(r'[a-zA-Z0-9_]+\.wem', name) and
                      person.split('_', 1)[1].lower() in name.lower(), (key, person, name))
                add(ET.SubElement(filelist, 'File'), 'Name', name)
                selected.add(name)
            container.append(row)
            counts[person] += 1
    for name in sorted(selected):
        data = new.get(BANK + name)
        check(data[:4] == b'RIFF' and data[8:12] == b'WAVE', name)
        put(BANK + name, data)
    check(set(counts) == people and min(counts.values()) >= 115, dict(counts))
    ET.indent(legacy, space='    ')
    put(XML, b'<?xml version="1.0"?>\r\n' +
        ET.tostring(legacy, encoding='utf-8').replace(b'\n', b'\r\n') + b'\r\n')
    print('AL voices', dict(counts), len(selected), 'clips')


def color_mask(data, palette):
    """Quantize the supplied diffuse artwork to a 1219756 four-channel paint mask."""
    import numpy as np
    image = Image.open(BytesIO(data)).convert('RGB')
    colors = np.array([list(bytes.fromhex(c)) for c in palette], dtype=np.float32)
    # The 1219756 shader uses black for color0 and RGB weights for colors 1..3.
    # Blend the two nearest palette entries at anti-aliased edges.
    indices = np.array([[0,0,0], [255,0,0], [0,255,0], [0,0,255]], dtype=np.float32)
    encoded = np.empty((image.height, image.width, 3), dtype=np.uint8)
    for start in range(0, image.height, 64):
        end = min(image.height, start + 64)
        pixels = np.asarray(image.crop((0, start, image.width, end)), dtype=np.float32)
        delta = pixels[:,:,None,:] - colors
        dist = np.einsum('ijkl,ijkl->ijk', delta, delta)
        a, b = np.argsort(dist, axis=2)[:,:,:2].transpose(2, 0, 1)
        edge = colors[b] - colors[a]
        along = ((pixels - colors[a]) * edge).sum(axis=2) / (edge * edge).sum(axis=2)
        t = np.clip(along, 0., 1.)[:,:,None]
        encoded[start:end] = np.rint(indices[a]*(1-t) + indices[b]*t)
    image = Image.fromarray(encoded)
    levels = []
    while True:
        buf = BytesIO()
        image.save(buf, format='DDS', pixel_format='DXT1')
        levels.append(buf.getvalue()[128:])
        if image.size == (1,1):
            break
        image = image.resize((max(1,image.width//2), max(1,image.height//2)), Image.Resampling.BOX)
    return dds_header(encoded.shape[1], encoded.shape[0], b'DXT1', len(levels)) + b''.join(levels)


def paints(raw, catalog, pk, put):
    from supership_camouflage import field, serialized
    root = ET.fromstring(raw)
    colors, layouts = [], []
    for sid in sorted(catalog['azurCrews']):
        ship = catalog['port'][sid]
        code = ship['index']
        _, _, group, hull, deck, palette = FAMILIES[code]
        target = ship['name']
        pattern = rb'(<name>\s*'+group.encode()+rb'\s*</name>\s*<ships>[^<]*)(</ships>)'
        raw, count = re.subn(pattern, lambda m:m[1]+b' '+target.encode()+m[2], raw)
        check(count == 1, group)
        row = ET.Element('colorScheme')
        scheme = 'colorSchemeAL_' + code
        add(row,'name',scheme)
        for i, rgb in enumerate(palette):
            color = ' '.join('%.4f' % ((n/255.)**2.2) for n in bytes.fromhex(rgb))
            add(row, 'color'+str(i), color + ' 1.000')
        colors.append(row)
        paint = ET.Element('camouflage')
        add(paint, 'annotation', 'AL ' + code)
        add(paint, 'name', 'camo_permanent_1')
        add(paint, 'targetShip', target)
        add(paint, 'tiled', 'false')
        uv = ET.SubElement(paint, 'UV')
        add(uv,'Tile','1 1')
        add(uv,'Gun','1 1')
        atlas = ET.SubElement(paint,'Textures')
        for part, original in (('Hull',hull), ('DeckHouse',deck)):
            if not original:
                continue
            file = original + '_a.dds'
            source, = [p for p in pk.paths.values() if PurePosixPath(p).name.lower() == file.lower()]
            path = 'content/gameplay/azur/camouflage/'+code+'_'+part+'.dds'
            put(path, color_mask(dds_convert(pk, source, 2048), palette))
            add(atlas, part, path)
        add(atlas,'Gun','content/gameplay/common/camouflage/textures/Black_gun_camo_01.dds')
        add(paint,'colorSchemes',scheme)
        layouts.append(paint)
    for tag, items in ((b'ColorSchemes',colors), (b'Camouflages',layouts)):
        close = b'</'+tag+b'>'
        check(raw.count(close)==1, tag)
        raw = raw.replace(close, serialized(items)+b'\t'+close)
    merged = ET.fromstring(raw)
    check(len(merged.find('Camouflages')) == len(root.find('Camouflages')) + 3, 'AL paint count')
    for row in layouts:
        name = field(row,'targetShip')
        check(sum(field(c,'targetShip') == name for c in merged.iter('camouflage')) == 1, name)
    return raw


def resources(stage, catalog, raw):
    manifest = {}

    def put(name, data):
        check(name not in manifest, name)
        write(stage/name, data)
        manifest[name] = hashlib.sha256(data).hexdigest()

    pk = Packages(includes=('vehicles','gui'))
    people = set()
    for sid, info in catalog['azurCrews'].items():
        person = info['person']
        people.add(person)
        path = 'gui/crew_commander/base/'+catalog['port'][sid]['nation']+'/'+person+'.png'
        data = pk.get(path)
        check(Image.open(BytesIO(data)).size == (160,147), person)
        put(path, data)
    check(len(people)==3, 'Incomplete AL commander list')
    voices(people,put)
    raw = paints(raw, catalog, pk, put)
    write(stage/'azur-files.json', json.dumps(manifest, sort_keys=True, indent=2).encode('ascii'))
    return raw
