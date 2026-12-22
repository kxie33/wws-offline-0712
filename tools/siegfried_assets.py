"""Build the Siegfried E visuals for the 1219756 client in a staging directory."""
from pathlib import Path
import sys
import ship_asset_builder as ab


def launcher_armor(bounds):
    """Dock armor viewer requires a CM_PA section for every main battery mount."""
    import struct
    low, high = bounds[:3], bounds[3:]
    assert all(a < b for a, b in zip(low, high))
    raw = bytearray(struct.pack('<I6fII6fI', 0x80000001, *bounds, 1, 65571, *bounds, 36))
    for axis in range(3):
        for side in (0, 1):
            normal = [127] * 3
            normal[axis] = 254 * side
            corners = (0, 1, 3, 0, 3, 2) if side else (0, 3, 1, 0, 2, 3)
            for corner in corners:
                bits = [0] * 3
                bits[axis] = side
                bits[(axis+1)%3] = corner & 1
                bits[(axis+2)%3] = corner >> 1
                xyz = [bounds[i+3*bit] for i, bit in enumerate(bits)]
                raw.extend(struct.pack('<3f4B', *xyz, *normal, 0))
    return bytes(raw)


class EventBuilder(ab.Builder):
    def register(self, path, visual, geometry):
        if path.endswith('/RGR2023_Uran_Launcher.model') and not any(
                key.endswith('.armor') for key in geometry.extras):
            geometry.extras['CM_PA_united.armor'] = launcher_armor(visual['bounds'])
        super().register(path, visual, geometry)


def trial_art(game, output):
    """Adapt the particle atlas and RocketLauch jet to old scene-graph sprites."""
    from supership_effects import texture, DIRECTORY
    import io
    from PIL import Image
    import numpy as np
    pk = ab.Packages(game, includes=('particles',), extensions=('.atlas', '.dd0', '.dds'))
    flame = Image.open(io.BytesIO(pk.get('particles/animated/shipflame.dds')))
    # One frame from the 16 x 4 jet sheet. Animate its scale at runtime.
    flame = flame.crop((96, 128, 128, 256))
    for name, image, tint in [('ray', texture(pk, 'LightBeam'), (65,205,255)),
                              ('flare', texture(pk, 'glow_w'), (150,240,255)),
                              ('jet', flame, (255,145,45)),
                              ('wake', texture(pk, 'LightBeam'), (255,200,125))]:
        kind = 'glow' if name == 'flare' else 'beam'
        src = DIRECTORY + kind
        dst = 'content/gameplay/xi/trial/' + name
        pix = np.array(image.convert('RGBA'))
        mask = pix[:,:,3].astype('f4')
        if kind == 'beam':
            mask[:5] *= np.linspace(0,1,5)[:,None]
            mask[-5:] *= np.linspace(1,0,5)[:,None]
        pix[:,:,:3] = tint
        pix[:,:,3] = (mask * (2. if name == 'jet' else .5 if name == 'wake' else 1.)).clip(0,255)
        stream = io.BytesIO()
        Image.fromarray(pix).save(stream, 'DDS', pixel_format='DXT5')
        for ext in ('.model','.visual','.primitives','.dds','.mfm'):
            data = (output/(src+ext)).read_bytes()
            if ext == '.dds':
                data = stream.getvalue()
            elif ext != '.primitives':
                data = data.replace(src.encode(), dst.encode())
            path = output/(dst+ext)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)


def build(game, out):
    pk = ab.Packages(game, includes=('z_vehicles_events', 'system_data', 'vehicles_level9_ger', 'vehicles_level1'),
                     extensions=('.geometry', '.splash', '.dd0', '.dd1', '.dd2', '.dds', '.bin', '.data'))
    assets = ab.Assets(pk)
    paths = [assets.paths[i] for k, i in assets.keys.items() if k.endswith('.model') and
             any(x in k for x in ('gsc315_siegfried', 'bgm163_12in', 'rgr2023_uran'))]
    assert len(paths) == 9
    parts = [p for p in paths if Path(p).stem.split('_')[-1] in ab.PARTS]
    assert len(parts) == 4
    sources = {Path(p).stem.lower(): p for p in assets.paths.values()
               if '/misc/' in p and p.endswith('.model') and '/lods/' not in p}
    sources['uran'] = next(p for p in paths if p.endswith('Uran_Launcher.model'))
    details = ab.DeckDetails.__new__(ab.DeckDetails)
    details.library = {}
    queue = []
    wanted = {ab.prop_key(n) for p in parts for n, _, _ in assets.visual(p)['nodes'] if n.startswith('MP_')}
    for name in sorted(wanted | {'uran'}):
        if name not in sources:
            continue
        v = assets.visual(sources[name])
        if v['geometry'] not in pk:
            continue
        details.library[name] = (v['levels'], ab.Geometry(pk.get(v['geometry']), queue), ab.bind_matrices(v['nodes']))
    ab.Geometry.decode(queue)
    print('Skipped optional fittings:', sorted(wanted.difference(details.library)))

    class EventAssets:
        material = staticmethod(assets.material)

        def visual(self, path):
            v = assets.visual(path)
            nodes = []
            for n, parent, tf in v['nodes']:
                if n.startswith('MP_') and ab.prop_key(n) not in details.library:
                    continue
                if n == 'HP_GGM_4':
                    continue  # Modern shield origin, not a firing position.
                nodes.append((n, parent, tf))
                # Keep all Eugen template module IDs available to the 0.7.12 client.
                if n == 'HP_GGM_3':
                    for key, x, y, z in (
                        ('GD_12', -.42, .44, -4.), ('GD_13', .42, .44, -4.),
                        ('GF_9', 0., .44, -5.65),
                        ('GGA_19', -.49, .44, -4.55), ('GGA_20', .49, .44, -4.55),
                        ('GGA_21', -.43, .44, -5.15), ('GGA_22', .43, .44, -5.15)):
                        nodes.append(('HP_' + key, parent, (*ab.IDENTITY[:12], x, y, z, 1.)))
                if n == 'HP_AGR_1':
                    for key, x in [('GGA_23', -.21), ('GGA_24', .21)]:
                        nodes.append(('HP_' + key, parent, (*ab.IDENTITY[:12], x, .415, -6.65, 1.)))
                    nodes.append(('HP_GGM_4', parent, tf))
                if n == 'HP_AGR_2':
                    nodes.append(('MP_uran', parent, tf))
                if n in ('HP_GGT_1', 'HP_GGT_2'):
                    extra = list(tf)
                    extra[14] -= .66
                    nodes.append(('HP_GGT_' + str(int(n[-1])+2), parent, extra))
                if n == 'RGR2023_Uran':
                    nodes.extend([('Rotate_Y', parent, ab.IDENTITY), ('Rotate_X', 'Rotate_Y', ab.IDENTITY),
                                  ('Roll_Back1', 'Rotate_X', ab.IDENTITY), ('HP_gunFireEffect', n, ab.IDENTITY)])
                if n == 'Rotate_Y' and 'BGM163' in path:
                    nodes.append(('HP_GGA_1', n, (*ab.IDENTITY[:13], .103, -.05, 1.)))
            return dict(v, nodes=nodes)

    builder = EventBuilder(pk, EventAssets(), out)
    builder.details = details
    for p in paths:
        builder.plates[p] = {}
    builder.build(paths)
    assert not builder.missing, builder.missing
    trial_art(game, out)
    return builder


if __name__ == '__main__':
    build(Path(sys.argv[1]), Path(sys.argv[2]))
