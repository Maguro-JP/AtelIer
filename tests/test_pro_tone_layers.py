"""Pro の影・明暗・ハイライトが、清書と塗りのあとの別々の工程と別々のレイヤーになること。

人は色を置いた（塗り）あとに、影を置き、明暗（中間の調子）を整え、ハイライトを入れる。前は影とハイライトを
塗りや仕上げの中で一緒に描き、レイヤーの欄では 1 枚の「塗り」にしか見えなかった。
ここでは library/samples の本物の絵を土台にして Pro を最後まで流し（模型は呼ばない）、工程の絵を本物の窓の入口
（show_preview → 筆 → place）に渡して、描き終わりのレイヤーの欄を確かめる。
- 工程の順が 清書 → 塗り → 影 → 明暗 → ハイライト → 仕上げ で、影・明暗・ハイライトが別々のレイヤーにあり、どれも中身がある
- 線画の影（影の線・斜線）は線画の工程の筆の運びに入り、線画のレイヤーに描かれる
- 清書から後のレイヤーと、見えている仕上がりの絵に、ラフ画とアタリの線（中心線を含む）が残らない。ラフ画とアタリは隠れている
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import stroke_shapes  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402
from tests import test_pro_layers as window_layers  # noqa: E402   (クラスを直に取り込むと、その試験まで流れる)
from tests.test_pro_line_layers import SAMPLE  # noqa: E402

TONES = ("影", "明暗", "ハイライト")


def run_pro():
    """Pro を最後まで流し、窓へ渡る工程の絵を順に返す（模型の代わりに見本の絵を返す）"""
    ref = Image.open(SAMPLE).convert("RGB")
    ref = ref.resize((256, round(ref.height * 256 / ref.width)))

    class Painter:
        model = "fake"

        def paint(self, *_a, **_k):
            return ref.copy()

    shown = []
    with TemporaryDirectory() as folder:
        result = phases.draw(Painter(), "a girl standing, full body", 7, ref.size, Path(folder), checks=Clean,
                             only_draw=True, prefer_quality=True, original_request="a girl standing, full body",
                             on_preview=lambda img: shown.append(img.copy()))
        got = result.get("image") if isinstance(result, dict) else None
        final = (got if isinstance(got, Image.Image) else shown[-1]).convert("RGB")
    return ref, shown, final


def near_contour(reference):
    """元の絵の縁から 2% 以内の所（そこは本物の形の線と重なるので、目安の線の判定から除く）"""
    from scipy.ndimage import distance_transform_edt
    from skimage.feature import canny
    ref = np.asarray(reference.convert("RGB"), np.float32) / 255.0
    edges = np.logical_or.reduce([canny(ref[..., c], sigma=1.5) for c in range(3)])
    return distance_transform_edt(~edges) <= 0.02 * min(reference.size)


def guide_mask(strokes, size, far_from):
    """ラフ画・アタリの目安の線（中心線・動きの線など）のうち、元の絵の縁から離れた所の画素"""
    from PIL import ImageDraw
    m = Image.new("L", size, 0)
    g = ImageDraw.Draw(m)
    for s in strokes:
        if stroke_shapes.is_guide(s.get("what", "")):
            pts = [(float(p[0]), float(p[1])) for p in s.get("points") or []]
            if len(pts) > 1:
                g.line(pts, fill=255, width=3)
    return (np.asarray(m) > 0) & far_from


class ProToneLayers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref, cls.shown, cls.final = run_pro()
        cls.tags = [dict(img.info.get(phases.PHASE_TAG) or {}) for img in cls.shown]

    def test_phase_order_puts_tones_after_paint(self):
        layers = []
        for t in self.tags:
            if t.get("layer") not in layers:
                layers.append(t.get("layer"))
        self.assertEqual([k for k in layers if k in ("清書", "塗り", *TONES)], ["清書", "塗り", *TONES], layers)
        names = [t.get("phase") for t in self.tags]
        for name in TONES:
            self.assertIn(name, names)
            tag = next(t for t in self.tags if t.get("phase") == name)
            self.assertEqual((tag.get("layer"), tag.get("tool")), (name, "brush"), tag)
            self.assertNotEqual(tag.get("need"), None)
        # 「工程 i/N 名前」の名前の一覧にも 3 つが出る
        listed = [p[0] for p in phases.PHASES]
        self.assertEqual(listed[listed.index("下塗り"):listed.index("下塗り") + 4], ["下塗り", *TONES], listed)

    def test_each_tone_phase_changes_only_its_own_pixels(self):
        """影は暗くする所だけ、ハイライトは明るくする所だけ。3 つの工程は同じ画素を重ねて塗らない"""
        by = {t.get("phase"): img for t, img in zip(self.tags, self.shown)}
        prev = np.asarray(by["下塗り"].convert("RGB"), np.int16)
        touched = np.zeros(prev.shape[:2], bool)
        luma = np.array([299, 587, 114]) / 1000
        for name in TONES:
            cur = np.asarray(by[name].convert("RGB"), np.int16)
            changed = np.abs(cur - prev).max(axis=2) > 3
            self.assertGreater(int(changed.sum()), 50, name)
            self.assertFalse((changed & touched).any(), f"{name} が前の工程の画素を塗り直した")
            d = (cur @ luma - prev @ luma)[changed]
            if name == "影":
                self.assertLess(float(np.median(d)), 0, name)
            if name == "ハイライト":
                self.assertGreater(float(np.median(d)), 0, name)
            touched |= changed
            prev = cur

    def test_ink_shadow_is_drawn_in_the_line_art_phase(self):
        tag = next(t for t in self.tags if t.get("layer") == "線画")
        whats = [s.get("what", "") for s in tag.get("strokes") or []]
        self.assertTrue(any("影" in w for w in whats), whats)


class ProToneLayersInWindow(unittest.TestCase):
    """本物の窓に工程の絵を順に渡し、描き終わりのレイヤーの欄を見る"""
    setUp = window_layers.ProLayersWindowTest.setUp
    _close = window_layers.ProLayersWindowTest._close
    flat = window_layers.ProLayersWindowTest.flat
    layer = window_layers.ProLayersWindowTest.layer

    @classmethod
    def setUpClass(cls):
        cls.ref, cls.shown, cls.final = run_pro()

    def send(self, img):
        w = self.w
        w.thread = object()
        w.show_preview(img.copy())
        player = w._player()
        t = time.time()
        while time.time() - t < 30 and player.active():
            self.qapp.processEvents()
            time.sleep(0.002)
        w._phase_player.finish()
        self.qapp.processEvents()

    def rgba(self, name):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        return np.asarray(qimage_to_pil_rgba(self.layer(name).image))

    def test_finished_work_has_separate_tone_layers_without_construction_lines(self):
        w = self.w
        for img in self.shown:
            self.send(img)
        path = Path(self.d) / "final.png"
        self.final.save(path)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w._phase_player.finish()
        self.qapp.processEvents()
        names = [l.name for l in w.canvas.layers]
        # 1. 影・明暗・ハイライトは別々のレイヤーで、塗りの上に工程の順に並び、どれも中身がある
        for name in ("塗り", *TONES):
            self.assertEqual(names.count(name), 1, names)
        order = [names.index(k) for k in ("清書", "塗り", *TONES)]
        self.assertEqual(order, sorted(order), names)
        for name in TONES:
            a = self.rgba(name)
            self.assertGreater(int((a[..., 3] > 0).sum()), 50, f"{name} のレイヤーが空")
            self.assertLess(float((a[..., 3] > 0).mean()), 0.9, f"{name} のレイヤーが絵全体の写し")
        # 2. ラフ画とアタリは残っているが隠れている
        vis = {l.name: l.visible for l in w.canvas.layers}
        self.assertEqual((vis.get("ラフ画"), vis.get("アタリ")), (False, False), vis)
        # 3. ラフ画・アタリの目安の線（中心線など）の画素が、清書から後のレイヤーにも見えている絵にも無い
        near = near_contour(self.ref)
        strokes = []
        for img in self.shown:
            tag = img.info.get(phases.PHASE_TAG) or {}
            if tag.get("layer") in ("ラフ画", "アタリ"):
                strokes += list(tag.get("strokes") or [])
        guides = guide_mask(strokes, self.ref.size, ~near)
        self.assertGreater(int(guides.sum()), 0, "目安の線が無い（試験の前提が崩れた）")
        rough = self.rgba("ラフ画")[..., 3] > 0
        atari = self.rgba("アタリ")[..., 3] > 0
        construction = (rough | atari) & ~near
        for name in ("清書", "塗り", *TONES):
            a = self.rgba(name)
            ink = a[..., 3] > 0
            if name == "清書":
                ink &= a[..., :3].max(axis=2) < 200
            self.assertEqual(int((ink & guides).sum()), 0, f"{name} に目安の線が写った")
        shown = np.asarray(self.flat().convert("RGB").resize(self.ref.size), np.int16)
        base = np.asarray(self.final.convert("RGB").resize(self.ref.size), np.int16)
        diff = np.abs(shown - base).max(axis=2) > 24
        self.assertEqual(int((diff & construction).sum()), 0, "見えている絵にラフ画・アタリの線が残った")
