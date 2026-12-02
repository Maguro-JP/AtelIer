"""同梱の 3Dデザインの核（atelier/bundled/designer3d/mesh_core.py）が、書き出す長さの単位を守ること。

glTF 2.0 は長さを 1 = 1 メートルとして読む（Khronos の glTF 2.0 の仕様「The units for all linear distances are meters.」）。
画面の mm の数をそのまま GLB に書くと、幅 100 mm の形が glTF を読む道具では幅 100 m で開いたので、核が GLB に書くときに
メートルへ直せるようにする。OBJ には単位の決まりが無いので、見出しの注に単位を書く。
"""
from __future__ import annotations

import json
import os
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from atelier.bundled.designer3d import extension as ext  # noqa: E402

core = ext.load_core()
SQUARE = [(0, 0), (100, 0), (100, 100), (0, 100)]


def read_positions(data: bytes) -> tuple[dict, list[tuple[float, float, float]]]:
    json_len = struct.unpack_from("<I", data, 12)[0]
    document = json.loads(data[20:20 + json_len])
    binary = data[28 + json_len:]
    view = document["bufferViews"][0]
    count = document["accessors"][0]["count"]
    flat = struct.unpack_from(f"<{count * 3}f", binary, view["byteOffset"])
    return document, [tuple(flat[i:i + 3]) for i in range(0, len(flat), 3)]


class GlbUnitTest(unittest.TestCase):
    def test_default_keeps_the_input_numbers(self):
        """引数を渡さない呼び方（ほかの道具が使う形）は、前と同じ数を書く"""
        document, positions = read_positions(core.export_glb(SQUARE, 20))
        self.assertEqual(document["accessors"][0]["max"], [100.0, 0.0, 20.0])
        vertices, _faces = core.extruded_mesh(SQUARE, 20)
        self.assertEqual(positions, [tuple(float(v) for v in p) for p in vertices])

    def test_millimeters_are_written_as_meters(self):
        data = core.export_glb(SQUARE, 20, meters_per_unit=0.001)
        self.assertEqual(struct.unpack_from("<III", data, 0), (0x46546C67, 2, len(data)))
        document, positions = read_positions(data)
        vertices, _faces = core.extruded_mesh(SQUARE, 20)
        self.assertEqual(len(positions), len(vertices))
        for got, want in zip(positions, vertices):
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w * 0.001, places=6)
        accessor = document["accessors"][0]
        self.assertEqual([round(v, 6) for v in accessor["max"]], [0.1, 0.0, 0.02])
        self.assertEqual([round(v, 6) for v in accessor["min"]], [0.0, -0.1, 0.0])

    def test_a_scale_that_is_not_a_positive_number_is_refused(self):
        for bad in (0, -1, float("nan"), float("inf")):
            with self.subTest(bad=bad), self.assertRaises(core.GeometryError):
                core.export_glb(SQUARE, 20, meters_per_unit=bad)


class ObjUnitTest(unittest.TestCase):
    def test_the_unit_is_written_in_the_header(self):
        self.assertEqual(core.export_obj(SQUARE, 20).splitlines()[1], "# units: input units")
        self.assertEqual(core.export_obj(SQUARE, 20, units="millimeters").splitlines()[1], "# units: millimeters")


if __name__ == "__main__":
    unittest.main()
