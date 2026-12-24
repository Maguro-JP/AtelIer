"""Pro の色の工程の筆（replay_job.ReplayJob と human_paint.plan）が、色を選んで 1 色ずつ塗ることを止める試験（#432、#434、#453）。

- 1 本のストロークが置いた画素の色は 1 つだけ。前は筆の丸の中の画素に画素ごとの手本の色を写し、#432 の絵（300×320 の白地に、
  近い色の勾配の四角）で 1 本のストロークから手本の何百もの色が出た。塗り（不透明）と影（明度の効果だけの膜）の両方で見る
- Pro の筆の経路は Plus の手本をなぞる仕組み（plus_reveal.ColorReplay、brush_reveal）を使わない。2026-12-13 に Pro の色の工程を
  ColorReplay に替え、Pro と Plus が同じ描き方に見えた
- 影の膜は明度の効果だけ（黒か白の膜。#449）
- 画面の 1 回のコマ（advance(n) の 1 回）に、2 つの色を出さない。色を替えるのは、前の色のストロークを描き終えて筆を上げた後のコマ（#466）。
  前は画面のコマが遅れて advance(2) になると、前の色の最後の画素と次の色の最初の画素が同じコマに現れた
- 赤と青の隣り合う面（線のマスクの有る無しの両方）でも、1 本のストローク・1 回の advance・筆の 1 区切りが置く色は 1 つで、
  1 つの色の面は 1 回の続きで塗り終える（#432 の 12/18 の追試の絵。v0.1.363 では、線のマスクなしで 3 回、ありで 11 回、
  1 つの区切りが赤と青を同時に置いた）
- 仕上げ（手本にそのまま合わせる半透明の膜）は、下の見え方に重ねた結果が、どの画素も手本と FINISH_TOL の内に収まる（#465）。
  前は色を選ぶ近さを膜の値（色×不透明度と不透明度）で測り、下の色が違う画素どうしを 1 色にまとめて、重ねた結果が手本から外れた
  （本物の窓の 160×240 の試験で 36 画素、下の勾配の上の仕上げで 6 画素）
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


def _advance_colors(job, n=2):
    """job を advance(n) で最後まで塗り、1 回の advance ごとに置いた色の集まりと、その回の初めに筆が上がっていたかを返す"""
    per_call = []
    now = set()
    orig = job._put

    def put(idx, _o=orig):
        _o(idx)
        idx = np.asarray(idx)
        if len(idx):
            now.update(map(tuple, np.unique(job._layer.reshape(-1, 4)[idx], axis=0).tolist()))
    job._put = put
    job.begin()
    end = time.time() + 300
    while not job._planned and time.time() < end:
        time.sleep(0.02)
    while not job.done:
        now.clear()
        job.advance(n)
        per_call.append(set(now))
    return per_call


class ProBrushColorChangeFrameTest(unittest.TestCase):
    """#466: 色の切り替えを、画面の 1 回のコマにまとめない"""

    def test_one_color_per_screen_frame_when_frames_lag(self):
        from atelier.paint.replay_job import ReplayJob
        pic = _gradient()
        for n in (2, 3, 8):
            job = ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((H, W, 4), np.uint8), opaque=True)
            calls = _advance_colors(job, n)
            colors = {c for cs in calls for c in cs}
            self.assertGreater(len(colors), 3, "色を替える所が無い（試せていない）")
            mixed = [i for i, cs in enumerate(calls) if len(cs) > 1]
            self.assertEqual([], mixed[:5], f"advance({n}) の 1 回に 2 色以上が出た（{len(mixed)} 回）")

    def test_new_color_starts_after_the_lift_frame(self):
        """前の色を最後に置いたコマと、次の色を初めに置くコマの間に、筆を上げたコマがある（筆を下ろしただけで何も置かないコマが
        間に入ってもよい）"""
        from atelier.paint.replay_job import ReplayJob
        pic = _gradient()
        job = ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((H, W, 4), np.uint8), opaque=True)
        ups = []
        orig = job.advance

        def advance(n, _o=orig):
            ups.append(job._up)
            return _o(n)
        job.advance = advance
        calls = _advance_colors(job, 2)
        last, changes, lifted = None, 0, False
        for i, cs in enumerate(calls):
            lifted = lifted or ups[i]
            if not cs:
                continue
            (c,) = tuple(cs)[:1] if len(cs) == 1 else (None,)
            if last is not None and c != last:
                changes += 1
                self.assertTrue(lifted, f"{i} 回目のコマで、筆を上げずに次の色を始めた")
            last, lifted = c, False
        self.assertGreater(changes, 2, "色を替える所が無い（試せていない）")


class ProBrushAdjacentFacesTest(unittest.TestCase):
    """#432 の追試: 赤と青の隣り合う面を、線のマスクの有る無しで塗る"""

    def _faces(self):
        a = np.full((H, W, 3), 255, np.uint8)
        a[40:280, 40:150] = (200, 40, 40)
        a[40:280, 150:260] = (40, 60, 200)
        under = np.zeros((H, W), bool)
        under[40:280, 148:152] = True   # 赤と青の境の線（上のレイヤーの清書に隠れる所）
        under[38:42, 40:260] = True
        return a, under

    @staticmethod
    def _watch(job, orig, per, now, mixed_puts, order):
        """job._put を包み、置いた画素の色を、区切り・ストローク・コマ・塗った順ごとに集める"""
        def put(idx, *rest):
            orig(idx, *rest)
            idx = np.asarray(idx)
            if len(idx):
                vals = set(map(tuple, np.unique(job._layer.reshape(-1, 4)[idx], axis=0).tolist()))
                mixed_puts[0] += len(vals) > 1
                per.setdefault(job.strokes, set()).update(vals)
                now.update(vals)
                for v in sorted(vals):
                    if not order or order[-1] != v:
                        order.append(v)
        return put

    def test_adjacent_red_blue_one_color_each(self):
        from atelier.paint.replay_job import ReplayJob
        a, line = self._faces()
        for name, under in (("線のマスクなし", None), ("線のマスクあり", line)):
            job = ReplayJob(Image.new("RGB", (W, H), "white"), Image.fromarray(a), np.zeros((H, W, 4), np.uint8),
                            opaque=True, under=under)
            per, now, mixed_puts, order = {}, set(), [0], []
            orig = job._put
            job._put = self._watch(job, orig, per, now, mixed_puts, order)
            job.begin()
            end = time.time() + 300
            while not job._planned and time.time() < end:
                time.sleep(0.02)
            mixed_frames = 0
            while not job.done:
                now.clear()
                job.advance(2)
                mixed_frames += len(now) > 1
            with self.subTest(name):
                self.assertGreater(len(per), 0, "筆が何も置かなかった（試せていない）")
                self.assertEqual(0, mixed_puts[0], "筆の 1 区切りが 2 色以上を同時に置いた")
                self.assertEqual({}, {s: len(c) for s, c in per.items() if len(c) > 1}, "1 本のストロークに 2 色以上を置いた")
                self.assertEqual(0, mixed_frames, "画面の 1 回のコマに 2 色以上が出た")
                self.assertEqual(len(set(order)), len(order), f"同じ色の面に戻って塗り直した: {order}")
                L = job.layer_rgba().astype(np.float32)
                al = L[..., 3:4] / 255.0
                comp = 255.0 * (1 - al) + L[..., :3] * al
                d = np.abs(comp - a).max(axis=2)[40:280, 40:260]
                self.assertEqual(0, int((d > 8).sum()), "赤と青の面が手本の色から外れた画素（塗り残しを含む）")


class ProFinishCompositeTest(unittest.TestCase):
    """#465: 仕上げの膜を下の見え方に重ねた結果が、どの画素も手本と FINISH_TOL の内に収まる（1 ストロークに 1 色のまま）"""

    def test_finish_film_composites_to_the_goal(self):
        from atelier.paint.refine_ops import FINISH_TOL
        from atelier.paint.replay_job import ReplayJob
        below = _gradient()
        b = np.asarray(below, np.float32)
        rng = np.random.default_rng(3)
        yy, xx = np.mgrid[0:H, 0:W]
        goal = b.copy()
        m = (xx > 60) & (xx < 240) & (yy > 60) & (yy < 260)
        goal[m] = goal[m] * 0.8 + np.array([20, 10, 5]) + rng.normal(0, 2, (int(m.sum()), 3))
        goal = Image.fromarray(np.clip(goal, 0, 255).astype(np.uint8))
        job = ReplayJob(below, goal, np.zeros((H, W, 4), np.uint8), below=below, allow_white=True, exact=True)
        per = _run(job)
        many = {s: len(c) for s, c in per.items() if len(c) > 1}
        self.assertEqual({}, many, "仕上げの 1 本のストロークに 2 色以上を置いた")
        L = job.layer_rgba().astype(np.float32)
        a = L[..., 3:4] / 255.0
        comp = b * (1 - a) + L[..., :3] * a
        bad = np.abs(comp - np.asarray(goal, np.float32)).max(axis=2) > FINISH_TOL
        self.assertEqual(0, int(bad.sum()), "仕上げを重ねた見え方が手本から外れた画素")

    def test_finish_ends_the_color_picking_rounds_with_per_value_colors(self):
        """B-425: 模型の絵の粒（ばらばらの値）のある仕上げで、色を選ぶ回（_film_faces）は PASSES_MAX 回までにし、残りは値ごとの色で
        合わせ切る。前は残りが 1 画素でも減る間は色を選ぶ回を続け、1 回に数画素しか減らず、768×512 の仕上げが終わらなかった"""
        from atelier.paint import human_paint as hp
        from atelier.paint.refine_ops import FINISH_TOL
        from atelier.paint.replay_job import ReplayJob
        below = _gradient()
        b = np.asarray(below, np.float32)
        rng = np.random.default_rng(5)
        goal = b.copy()
        box = (slice(100, 180), slice(100, 180))   # 80×80 の粒のある所（試験を短くするため。広さによらず同じ形で回が続いた）
        goal[box] = b[box] * 0.85 + 18 + rng.normal(0, 6, b[box].shape)
        goal = Image.fromarray(np.clip(goal, 0, 255).astype(np.uint8))
        calls = []
        real = hp._film_faces

        def spy(goal_px, base, pending, *args, **kw):
            calls.append(len(pending))
            return real(goal_px, base, pending, *args, **kw)
        job = ReplayJob(below, goal, np.zeros((H, W, 4), np.uint8), below=below, allow_white=True, exact=True)
        with mock.patch.object(hp, "_film_faces", spy):
            _run(job)
        self.assertGreater(len(calls), 0, "色を選ぶ回を通っていない（試せていない）")
        self.assertLessEqual(len(calls), hp.PASSES_MAX, f"色を選ぶ回が {len(calls)} 回続いた（残り {calls[-6:]}）")
        L = job.layer_rgba().astype(np.float32)
        a = L[..., 3:4] / 255.0
        comp = b * (1 - a) + L[..., :3] * a
        bad = np.abs(comp - np.asarray(goal, np.float32)).max(axis=2) > FINISH_TOL
        self.assertEqual(0, int(bad.sum()), "仕上げを重ねた見え方が手本から外れた画素")


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    unittest.main()
