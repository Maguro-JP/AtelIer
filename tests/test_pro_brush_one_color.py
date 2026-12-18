"""Pro の色の工程の筆（replay_job.ReplayJob と human_paint.plan）が、色を選んで 1 色ずつ塗ることを止める試験（#432、#434、#453）。

- 1 本のストロークが置いた画素の色は 1 つだけ。前は筆の丸の中の画素に画素ごとの手本の色を写し、#432 の絵（300×320 の白地に、
  近い色の勾配の四角）で 1 本のストロークから手本の何百もの色が出た。塗り（不透明）と影（明度の効果だけの膜）の両方で見る
- Pro の筆の経路は Plus の手本をなぞる仕組み（plus_reveal.ColorReplay、brush_reveal）を使わない。2026-12-13 に Pro の色の工程を
  ColorReplay に替え、Pro と Plus が同じ描き方に見えた
- 影の膜は明度の効果だけ（黒か白の膜。#449）
"""
import ast
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

W, H = 300, 320


def _gradient():
    """#432 の再現の絵: 白地に、近い色の勾配を通した四角"""
    a = np.full((H, W, 3), 255, np.uint8)
    xs = np.linspace(0, 1, 200)[None, :, None]
    ys = np.linspace(0, 1, 220)[:, None, None]
    a[50:270, 50:250] = np.clip(np.array([180, 70, 60]) + xs * np.array([40, 30, 20]) + ys * np.array([-20, 25, 35]), 0, 255)
    return Image.fromarray(a)


def _run(job):
    """job を最後まで塗り、ストロークごとに置いた色の集まりを返す"""
    per = {}
    orig = job._put

    def put(idx, _o=orig):
        _o(idx)
        idx = np.asarray(idx)
        if len(idx):
            vals = job._layer.reshape(-1, 4)[idx]
            per.setdefault(job.strokes, set()).update(map(tuple, np.unique(vals, axis=0).tolist()))
    job._put = put
    job.begin()
    end = time.time() + 300
    while not job._planned and time.time() < end:
        time.sleep(0.02)
    while not job.done:
        job.advance(2000)
    return per


class ProBrushOneColorTest(unittest.TestCase):
    def test_fill_stroke_has_one_color(self):
        from atelier.paint.replay_job import ReplayJob
        pic = _gradient()
        white = Image.new("RGB", pic.size, "white")
        job = ReplayJob(white, pic, np.zeros((H, W, 4), np.uint8), opaque=True)
        per = _run(job)
        self.assertGreater(len(per), 0, "筆が何も置かなかった（試せていない）")
        many = {s: len(c) for s, c in per.items() if len(c) > 1}
        self.assertEqual({}, many, "1 本のストロークに 2 色以上を置いた（筆の丸の中に手本の画素を写している）")
        # 勾配は色を分けて塗る（1 色で塗りつぶして手本から離れない）
        layer = job.layer_rgba()
        d = np.abs(layer[..., :3].astype(int) - np.asarray(pic, int)).max(axis=2)[50:270, 50:250]
        self.assertGreater(len({c for cs in per.values() for c in cs}), 3, "勾配を 1〜3 色で塗った")
        self.assertLess(float(d.mean()), 6.0, "塗った色が手本から離れている")

    def test_shadow_stroke_has_one_color_and_only_lightness(self):
        from atelier.paint.replay_job import ReplayJob
        base = np.asarray(_gradient(), np.float32)
        m = np.zeros((H, W), np.float32)
        m[:, W // 2:] = 1.0
        shade = Image.fromarray(np.clip(base * (1 - 0.35 * m[..., None]), 0, 255).astype(np.uint8))
        below = Image.fromarray(base.astype(np.uint8))
        job = ReplayJob(below, shade, np.zeros((H, W, 4), np.uint8), below=below, light=True)
        per = _run(job)
        self.assertGreater(len(per), 0, "影の筆が何も置かなかった（試せていない）")
        many = {s: len(c) for s, c in per.items() if len(c) > 1}
        self.assertEqual({}, many, "影の 1 本のストロークに 2 色以上を置いた")
        rgb = {c[:3] for cs in per.values() for c in cs}
        self.assertTrue(rgb <= {(0, 0, 0), (255, 255, 255)}, f"影の膜に明度でない色を置いた: {sorted(rgb)[:5]}")

    def test_pro_brush_does_not_use_plus_reveal(self):
        """Pro の筆の経路のコードは Plus の手本をなぞる仕組みを読み込まず、動かしても呼ばない"""
        for rel in ("atelier/paint/replay_job.py", "atelier/paint/human_paint.py"):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    names.add(node.module or "")
                    names.update(a.name for a in node.names)
                elif isinstance(node, ast.Import):
                    names.update(a.name for a in node.names)
                elif isinstance(node, ast.Name) and node.id == "ColorReplay":
                    names.add("ColorReplay")
            bad = {n for n in names if "plus_reveal" in n or "brush_reveal" in n or n == "ColorReplay"}
            self.assertEqual(set(), bad, f"{rel} が Plus の仕組みを使っている")
        from atelier.paint import plus_reveal
        from atelier.paint.replay_job import ReplayJob
        pic = _gradient()
        with mock.patch.object(plus_reveal, "ColorReplay", side_effect=AssertionError("Pro の筆が ColorReplay を呼んだ")):
            job = ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((H, W, 4), np.uint8), opaque=True)
            _run(job)
        self.assertTrue(job.done)


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    unittest.main()
