"""ラフ画とアタリ（毎回真ん中に引く中心線を含む）は線画までの工程の物。清書から後の工程の絵・レイヤーと、
仕上がりの合成（窓で見えている絵）に、ラフ画とアタリの画素を 1 つも残さない。

ラフ画とアタリにだけ、ほかの工程が描かない色（マゼンタ）の中心線を入れて流し、清書から後の絵に
その色の画素が 1 つも無いことを数える。ラフ画とアタリ自身にはその色があることも数え、印が
届いていないのに通る試験にしない。

前は、清書の工程の絵が薄くしたラフを下に敷いた合成で（d_clean の display）、下塗りがアタリのレイヤーの
画素を色の絵へ合成でき（d_base）、清書から後のゴミの出どころの基準がラフのままで、ラフとアタリから
写った線が「初めからあった印」として消されずに残った。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402

MARK = (255, 0, 255)   # ラフ画とアタリの中心線だけが持つ色


def marked(im: Image.Image) -> int:
    """マゼンタ寄りの画素の数。薄く敷かれた（白と混ざった）中心線も数える"""
    a = np.asarray(im.convert("RGB"), dtype=np.int16)
    return int(((a[..., 0] - a[..., 1] >= 40) & (a[..., 2] - a[..., 1] >= 40)).sum())


def center_line(im: Image.Image) -> Image.Image:
    im = im.convert("RGB").copy()
    ImageDraw.Draw(im).line([im.width // 2, 0, im.width // 2, im.height - 1], fill=MARK, width=1)
    return im


class PhaseImagesTest(unittest.TestCase):
    """phases.draw を偽の模型で流し、保存した工程の絵・レイヤーと最後の絵を数える"""

    def run_draw(self, prompt):
        from tests.test_phases import Painter, checks

        class RoughPainter(Painter):
            # ラフの言葉（ラフ画・アタリの描き重ね）で描いた絵にだけ、中心線を引く
            def paint(self, prompt_, seed, on_step=None, **kw):
                im = super().paint(prompt_, seed, on_step=on_step, **kw)
                return center_line(im) if phases.ROUGH_WORDS in prompt_ else im

        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            keep = Path(d) / "k"
            got = phases.draw(RoughPainter(), prompt, 5, (64, 96), keep, checks=C)
            counts = {}
            for p in sorted(keep.glob("*.png")):
                with Image.open(p) as f:
                    counts[p.name] = marked(f)
            final = got["image"]
            final = Image.open(final) if isinstance(final, (str, Path)) else final
            counts["最後の絵"] = marked(final)
        return got, counts

    def test_no_guide_pixels_after_line_phase(self):
        _got, counts = self.run_draw("1girl, red scarf")
        names = phases.NAMES
        late = names[names.index("清書"):]
        # 印が届いていること: ラフのレイヤーかアタリの工程の絵に中心線がある
        guide = {k: v for k, v in counts.items()
                 if k.endswith("-ラフ.png") or "-アタリ" in k}
        self.assertGreater(sum(guide.values()), 0, counts)
        checked = []
        for name, n in counts.items():
            stem = name[:-4] if name.endswith(".png") else name
            # 工程の絵（NNN-II-名前）、確かめの絵（II-名前-確かめ）、レイヤー（layer-II-名前）、最後の絵
            parts = stem.split("-")
            phase = next((p for p in parts if p in names), None)
            if name == "最後の絵" or phase in late:
                checked.append(name)
                self.assertEqual(n, 0, f"{name} にラフ画・アタリの画素が {n} 個残っています")
        self.assertIn("最後の絵", checked)
        self.assertTrue(any("清書" in k for k in checked), checked)
        self.assertTrue(any("下塗り" in k for k in checked), checked)


class WindowCompositeTest(unittest.TestCase):
    """窓のレイヤー: 線画が終わって清書・塗り・最後の絵が置かれたら、ラフ画とアタリは隠れて（消さずに残り）、
    見えている合成にラフ画とアタリの画素が 1 つも無い"""
    W, H = 128, 192

    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.PRO_TOOL_DRAW = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        pl = getattr(self.w, "_phase_player", None)
        if pl is not None:
            pl.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def lines(self, gray):
        im = Image.new("RGB", (self.W, self.H), "white")
        g = ImageDraw.Draw(im)
        g.ellipse([20, 15, 108, 100], outline=(gray,) * 3, width=3)
        g.rectangle([35, 100, 93, 180], outline=(gray,) * 3, width=3)
        return im

    def colored(self):
        im = Image.new("RGB", (self.W, self.H), "white")
        g = ImageDraw.Draw(im)
        g.ellipse([20, 15, 108, 100], fill=(240, 200, 170), outline=(20, 20, 20), width=2)
        g.rectangle([35, 100, 93, 180], fill=(60, 90, 200), outline=(20, 20, 20), width=2)
        return im

    def send(self, phase, img, k):
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "no": k, "need": 6, "total": k, "layer": phases.layer_of(phase)}
        player = self.w._player()
        self.w.thread = object()
        self.w.show_preview(img)
        t = time.time()
        while time.time() - t < 20 and player.active():
            self.qapp.processEvents()
            time.sleep(0.005)
        self.w._phase_player.finish()
        self.qapp.processEvents()

    def flat(self):
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten())

    def guides(self):
        for k, (phase, img) in enumerate([("ラフ画", center_line(self.lines(150))), ("アタリ", center_line(self.lines(90))),
                                          ("線画", self.lines(20))], 1):
            self.send(phase, img, k)
        self.assertGreater(marked(self.flat()), 0)   # 線画の間はラフ画とアタリが薄く見えている（線画までの物）

    def hidden_but_kept(self):
        layers = {l.name: l for l in self.w.canvas.layers}
        for name in ("ラフ画", "アタリ"):
            self.assertIn(name, layers)                  # 消さずに残す
            self.assertFalse(layers[name].visible, name)  # 合成には入らない

    def test_colour_run(self):
        self.guides()
        self.send("清書", self.lines(0), 4)
        self.assertEqual(marked(self.flat()), 0)
        self.send("下塗り", self.colored(), 5)
        self.assertEqual(marked(self.flat()), 0)
        self.hidden_but_kept()

    def test_line_only_run(self):
        self.guides()
        self.w.thread = None
        self.w.job_kind = "draw"
        final = self.d / "final.png"
        self.lines(0).save(final)
        self.assertTrue(self.w._put_pro_final(str(final), replace=True, reveal=False))
        self.assertEqual(marked(self.flat()), 0)
        self.hidden_but_kept()


if __name__ == "__main__":
    unittest.main()
