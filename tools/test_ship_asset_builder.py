"""Python 3 tests for converting supplied carrier visuals to 1219756.

Run from the project root with python tools/test_ship_asset_builder.py.
The optional resource test reads staged models only, never a running client.
"""
from collections import Counter
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import numpy as np

from ship_asset_builder import CACHE, primitive_file, skin_batches, wire_bind_pose, vertex_buffer


def vertices(n, stride=36):
    v = np.zeros((n, stride), dtype=np.uint8)
    v[:, :12].view('<f4')[:] = np.arange(n * 3).reshape(n, 3)
    v[:, 12:15] = (127, 127, 254)
    v[:, 26] = 255
    return v


def face_signatures(v, ix, names):
    """Compare the triangles after resolving the actual node names."""
    entries = []
    for row in v:
        a, b = int(row[26]), int(row[25])
        bindings = tuple((names[row[k] // 3], weight)
                         for k, weight in zip((22, 21, 20), (a, b, 255 - a - b)) if weight)
        entries.append((row[:20].tobytes(), row[23:].tobytes(), bindings))
    return Counter(tuple(entries[i] for i in face) for face in ix.reshape(-1, 3))


class SkinPalettes(unittest.TestCase):
    def test_eagle_palette_keeps_blended_faces_and_drops_unused_slots(self):
        names = ['node%d' % i for i in range(19)]
        v = vertices(18)
        v[:, 22] = np.arange(18) * 3
        v[:, 21] = 54  # Zero-weight padding in the modern model.
        v[:, 20] = v[:, 22]
        v[-1, [22, 21, 20, 26, 25]] = 51, 48, 0, 128, 100
        ix = np.asarray([j for i in range(2, 18) for j in (0, i - 1, i)], dtype='<u2')
        ix = np.concatenate((ix, ix[-3:]))
        original = v.copy()
        batches = list(skin_batches(v, ix, names))
        self.assertEqual(len(batches), 2)
        rebuilt = Counter()
        for sub, faces, bones in batches:
            self.assertLessEqual(len(bones), 17)
            self.assertLess(faces.max(), len(sub))
            vb = vertex_buffer(sub, True)
            encoded = np.frombuffer(vb, 'u1', offset=68).reshape(len(sub), 37)
            offsets = encoded[:, 24:27]
            self.assertTrue(np.all(offsets % 3 == 0))
            self.assertLess(int(offsets.max()) + 2, len(bones) * 3)
            self.assertLess(int(offsets.max()) + 2, 51)
            rebuilt.update(face_signatures(sub, faces, bones))
        self.assertEqual(rebuilt, face_signatures(v, ix, names))
        np.testing.assert_array_equal(v, original)

    def test_valid_small_draw_is_unchanged_even_with_roundoff(self):
        v = vertices(3)
        v[0, [22, 21, 20, 26, 25]] = 0, 3, 9, 254, 2
        ix = np.array([0, 1, 2])
        names = ['root', 'a', 'b', 'c']
        batch, = skin_batches(v, ix, names)
        self.assertIs(batch[0], v)
        self.assertIs(batch[1], ix)
        self.assertEqual(batch[2], names)

    def test_unused_padding_is_safe_even_for_one_bone(self):
        v = vertices(3)
        v[:, 21] = 54
        (out, _, _), = skin_batches(v, np.arange(3), ['root'])
        self.assertFalse(np.any(out[:, 20:23]))
        self.assertTrue(np.all(v[:, 21] == 54))

    def test_reject_invalid_active_indices_and_corrupt_weights(self):
        for slot, weight in [(1, 0), (3, 0), (0, 9)]:
            v = vertices(3)
            v[0, 22] = slot
            v[0, 25] = weight
            with self.assertRaisesRegex(ValueError, 'Invalid skin influence'):
                list(skin_batches(v, np.arange(3), ['root']))

    def test_wire_bind_pose_reflects_both_position_and_normal(self):
        v = vertices(3, 32)
        v[:, 28:32].view('<f4')[:] = .00075
        v[0, [21, 26, 25]] = 3, 127, 128
        first = np.diag([1., 1., -1., 1.]).astype('<f4')
        second = first.copy()
        second[3, 0] = 2
        out = wire_bind_pose(v, ['a', 'b'], {'a': first, 'b': second})
        xyz = v[:, :12].view('<f4').copy()
        xyz[:, 2] *= -1
        xyz[0, 0] += 2 * 128 / 255
        np.testing.assert_allclose(out[:, :12].view('<f4'), xyz)
        np.testing.assert_array_equal(out[:, 12:15], [[127, 127, 0]] * 3)
        np.testing.assert_array_equal(out[:, 16:20], v[:, 16:20])
        np.testing.assert_array_equal(out[:, 20:24], v[:, 28:32])

    def test_identity_wires_preserve_source_bytes(self):
        v = vertices(10, 32)
        out = wire_bind_pose(v, ['root'], {'root': np.eye(4)})
        np.testing.assert_array_equal(out, np.column_stack([v[:, :20], v[:, 28:]]))


class SolarAircraft(unittest.TestCase):
    def test_squadron_effects_have_unique_attachment_nodes(self):
        import sekiryu_airwing as wing
        for kind in ('fighter', 'bomber'):
            with self.subTest(kind=kind):
                root = ET.Element('root')
                wing.aircraft_nodes(root, kind)
                nodes = list(root.iter('identifier'))
                by_name = {n.findtext('identifier'): n for n in root.iter('node')}
                self.assertEqual(len(nodes), len(by_name))
                body = by_name['hull']
                self.assertIn(body, by_name['Scene Root'])
                self.assertIn(by_name['disk'], by_name['propeller_disk'])
                self.assertIn(by_name['disk_1'], by_name['disk'])
                for name in (*wing.PARTS[1:], 'chassis_on', 'hull_wire',
                             'HP_Bomb', 'HP_Torpedo', 'HP_Engine', 'HP_Fire'):
                    self.assertIn(by_name[name], body)
                mounts = [k for k in by_name if k.startswith('HP_gunFire')]
                if kind == 'bomber':
                    self.assertEqual(mounts, ['HP_gunFireBack'])
                    self.assertEqual(by_name[mounts[0]].findtext('transform/row2'), '0 0 -1')
                else:
                    self.assertEqual(mounts, ['HP_gunFireFront1', 'HP_gunFireFront2'])
                    left, right = [float(by_name[k].findtext('transform/row3').split()[0])
                                   for k in mounts]
                    self.assertLess(left, 0.)
                    self.assertGreater(right, 0.)
                for name in mounts:
                    self.assertIn(by_name[name], body)

    def test_visual_resolves_all_parts_in_its_own_mesh(self):
        import sekiryu_airwing as wing
        sections = {part+'Shape.'+suffix: (part+suffix).encode('ascii')
                    for part in wing.PARTS for suffix in ('vertices', 'indices')}
        source = primitive_file(dict(sections, unused=b'not rendered'))
        atlas = np.zeros((8, 8, 6), dtype='uint8')
        with TemporaryDirectory() as folder, patch.object(wing, 'atlas', return_value=atlas), \
                patch.object(wing, 'dds', return_value=b'texture'):
            stage = Path(folder)
            for kind in ('fighter', 'bomber'):
                wing.model(stage, kind, 'Plane', kind+'/Plane/Plane.primitives', source)
                model = stage / kind / 'Plane_Solar' / 'Plane_Solar.model'
                stem = stage / ET.parse(model).findtext('nodefullVisual')
                visual = ET.parse(stem.with_suffix('.visual'))
                mount = 'HP_gunFireBack' if kind == 'bomber' else 'HP_gunFireFront1'
                self.assertIn(mount, [n.text for n in visual.iter('identifier')])
                local = wing.buffers(stem.with_suffix('.primitives'))
                self.assertEqual(local, sections)
                refs = []
                for geo in visual.iter('geometry'):
                    refs.extend(geo.findtext(tag) for tag in ('vertices', 'primitive'))
                    material = geo.findtext('primitiveGroup/material/mfm')
                    self.assertEqual(stage / material, stem.with_suffix('.mfm'))
                self.assertCountEqual(refs, local.keys())
                self.assertFalse((stage / kind / 'Plane').exists())


@unittest.skipUnless((CACHE / 'resources/content/gameplay').is_dir(), 'needs staged models')
class EagleExport(unittest.TestCase):
    def test_exported_antenna_in_all_three_visible_levels(self):
        from convert_superships import read_sections
        name = 'BSA010_Eagle_1956'
        base = CACHE / 'resources/content/gameplay/uk/ship/aircarrier' / name
        for lod, faces in enumerate((7666, 5906, 1423)):
            stem = name + '_Bow' + ('_lod%d' % lod if lod else '')
            path = (base / 'lods' if lod else base) / (stem + '.visual')
            with self.subTest(model=path.name):
                tree = ET.parse(path)
                sections = read_sections(path.with_suffix('.primitives').read_bytes())
                total = 0
                draws = tree.findall('renderSet')
                self.assertLessEqual(len(draws), 24)
                for rs in draws:
                    key = rs.findtext('geometry/vertices')
                    if not key.startswith('Bow_Antenna') or 'wire' in key:
                        continue
                    self.assertEqual(rs.findtext('treatAsWorldSpaceObject'), 'true')
                    count = len(rs.findall('node'))
                    self.assertTrue(0 < count <= 17)
                    vb = sections[key]
                    self.assertEqual(vb[:64].rstrip(b'\0'), b'xyznuviiiwwtb')
                    n, = struct.unpack_from('<I', vb, 64)
                    offsets = np.frombuffer(vb, 'u1', offset=68).reshape(n, 37)[:, 24:27]
                    self.assertTrue(np.all(offsets % 3 == 0))
                    self.assertLess(int(offsets.max()) + 2, count * 3)
                    ib = sections[rs.findtext('geometry/primitive')]
                    ni, = struct.unpack_from('<I', ib, 64)
                    self.assertEqual(ni % 3, 0)
                    total += ni // 3
                self.assertEqual(total, faces)


if __name__ == '__main__':
    unittest.main()
