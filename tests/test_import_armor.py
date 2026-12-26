"""Armor source isolation, translation and real fitted loadouts (Python 2.7)."""
import hashlib
import os
import shutil
import tempfile
import unittest
import zlib

from test_arena_armor import mesh_bytes
import arena_armor
import arena_collision
import import_armor
import port_arena
import port_ships


class ArmorSource(unittest.TestCase):
    def setUp(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        os.mkdir(os.path.join(root, 'res_packages'))
        path = os.path.join(root, 'res_packages', 'vehicles.pkg')
        raw = mesh_bytes()
        block = b'prefix' + raw + b'suffix'
        packed = zlib.compress(block)[2:-4]
        with open(path, 'wb') as stream:
            stream.write(b'header' + packed)
        self.source = dict(package=path, offset=6, size=len(packed), start=6, length=len(raw),
                           expanded=len(block), sha256=hashlib.sha256(raw).hexdigest(),
                           bounds=[-1., -1., -1., 1., 1., 1.], materials=[61, 62])
        self.key = '2' * 64
        self.armor = dict(mesh=self.key, source=self.source, plates={'61': 25, '62': 32})
        self.old = dict(mesh='1' * 64, plates={'65597': 10}, species='Cruiser')
        self.addCleanup(import_armor._packages.pop, self.source['sha256'], None)
        self.addCleanup(arena_armor._meshes.pop, self.key, None)
        self.addCleanup(import_armor._warned.discard, self.key)

    def test_translated_plates_and_shared_geometry(self):
        spec = import_armor.fit(self.armor, self.old)
        hull = arena_armor.HullArmor(spec)
        self.assertEqual(arena_collision._radius(spec), hull.radius)
        hits = hull.trace((3., 0., 0.), (-3., 0., 0.), (0., 0., 0.), 0.)
        self.assertEqual([(h['material'], h['plate']) for h in hits], [(62, 32), (61, 25)])
        other = arena_armor.HullArmor(dict(spec, plates={'61': 40}))
        self.assertIs(other.mesh, hull.mesh)
        self.assertEqual(other.unassigned, {62})
        self.assertEqual(hull.plates[61], 25)
        self.assertEqual(self.old['plates'], {'65597': 10})

    def test_missing_package_falls_back_as_one_unit(self):
        os.remove(self.source['package'])
        self.assertIs(import_armor.fit(self.armor, self.old), self.old)

    def test_stale_index_never_applies_plates(self):
        self.source['sha256'] = '0' * 64
        self.assertIs(import_armor.fit(self.armor, self.old), self.old)

    def test_material_count_must_match_sections(self):
        self.assertRaises(ValueError, arena_armor.ArmorMesh, mesh_bytes(), [61])

    def test_arp_never_gets_a_profile(self):
        self.assertFalse(set(port_ships.ARP_CREWS).intersection(port_arena.IMPORTED_STATS))
        for sid in port_ships.ARP_CREWS:
            state = dict(ships=[(sid, port_ships._unfitted(True))], crews=(0, [], ({},)))
            self.assertNotIn('source', port_arena.native_ship(state, sid)['armor'])


if __name__ == '__main__':
    unittest.main()
