# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Geometry, archive and finishing checks. No engine, video driver or maps required."""

import csv
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path[:0] = [str(TOOLS), str(TOOLS / 'xray')]
import remaster


def box(tag, payload):
    return struct.pack('>I4s', len(payload) + 8, tag) + payload


class Remaster(unittest.TestCase):
    def test_only_subtitle_enabled_bit_changes(self):
        def track(kind, flag):
            return box(b'trak', box(b'tkhd', bytes([0, 0, 0, flag])) + box(b'mdia', box(b'hdlr', bytes(8) + kind)))

        def movie(x):
            return box(b'moov', track(b'vide', 7) + track(b'sbtl', x)) + box(b'mdat', b'unchanged')

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'film.mp4'
            path.write_bytes(movie(7))
            remaster.optional_captions(path)
            remaster.optional_captions(path)
            self.assertEqual(path.read_bytes(), movie(6))

    def test_bad_atom_length(self):
        with self.assertRaises(ValueError):
            list(remaster.boxes(io.BytesIO(box(b'test', b'data')), 0, 9))

    def test_duplicate_frame_time(self):
        meta = {'streams': [dict(codec_type='video', avg_frame_rate='24/1', time_base='1/24000')], 'chapters': []}
        with patch.object(remaster, 'probe', side_effect=[meta, dict(packets=[dict(pts=0), dict(pts=0)])]):
            with self.assertRaises(ValueError):
                remaster.inspect('fake.mp4')


try:
    import numpy as np
    import xray_sightline as ray
    import xray_screen as screen
except ModuleNotFoundError as e:
    if e.name not in ('numpy', 'PIL'):
        raise
    ray = None


@unittest.skipIf(ray is None, 'Needs NumPy and Pillow')
class Sightlines(unittest.TestCase):
    def test_first_hit_both_directions_and_endpoints(self):
        face = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
        tri = np.stack([face + [0, 0, 2], face, face * 0])
        a, b = [0.25, 0.25, -1], [0.25, 0.25, 3]
        np.testing.assert_allclose(ray.trace(tri, a, b), [0.25, 0.25, 0])
        np.testing.assert_allclose(ray.trace(tri, b, a), [0.25, 0.25, 2])
        self.assertIsNone(ray.trace(tri, [0, 0, 0], [0, 0, 2]))
        self.assertIsNone(ray.trace(tri, [1, 1, -1], [1, 1, 3]))
        self.assertIsNone(ray.trace(tri, [0, 0, 1], [1, 1, 1]))

    def test_scene_and_uneven_camera_keys(self):
        keys = [dict(t=t, eye=[t, 2, 3], look=[5, 4, 0], fov=45) for t in (0, 0.25, 3)]
        r = {
            'name': 'test',
            'from': [0, 0, 1],
            'color': [1, 1, 1],
            'on': 0,
            'fire': 0,
            'dim': 4,
            'dim_to': 1,
            'travel': 1,
            'ghost': 0,
        }
        cfg = dict(
            size=[640, 360], seconds=3, fps=24, clip_z=50, sky_z=60, target=[1, 1, 1], camera=keys, rays=[r, r]
        )
        ray.validate(cfg)
        np.testing.assert_allclose(ray.spline(keys, 0.25)[0], [0.25, -2, 3])
        self.assertTrue(all(0 <= ray.spline(keys, t)[0][0] <= 3 for t in np.linspace(0, 3, 101)))
        for bad in [
            dict(rays=[r]),
            dict(size=[63, 64]),
            dict(camera=[keys[0]] * 2 + keys),
            dict(target=[0, 0, 1]),
            dict(rays=[r, dict(r, travel=0)]),
            dict(fps=float('nan')),
        ]:
            with self.assertRaises(ValueError):
                ray.validate({**cfg, **bad})

    def test_solid_filter(self):
        model = dict(
            nodes=[(0, i, 3, 0) for i in range(5)],
            verts=[0, 1, 2],
            vec=[[0, 0, 1]],
            pts=np.eye(3),
            surfs=[(0, flag, 0, 0) for flag in [0, 1, 8, 128, 0x04000000]],
        )
        with patch.object(ray.level, 'read_model', return_value=model):

            class Package:
                exports = [dict(size=1)]

                def class_of(self, e):
                    return 'Model'

            self.assertEqual(len(list(ray.surfaces(Package()))), 2)

    def test_archive_duplicates_and_non_map(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'test.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('folder/a.UNR', b'one')
                archive.writestr('=second.unr', b'one')
                archive.writestr('broken.unr', b'two')
                archive.writestr('skip.txt', b'one')
            plan = ([np.eye(3)], [[0, 0, 0]], [])
            out = Path(root) / 'new'
            with patch.object(screen, 'inventory', side_effect=[plan, ValueError('bad map')]):
                self.assertEqual(screen.screen([path], out, True), 1)
            with (out / 'index.csv').open(encoding='utf-8-sig', newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([x['tile'] for x in rows], ['1', '1', ''])
            self.assertEqual(rows[1]['member'], "'=second.unr")
            self.assertEqual(rows[1]['status'], 'duplicate')
            self.assertTrue(rows[2]['status'].startswith('error'))
            self.assertTrue((out / 'plans-001.png').exists())
