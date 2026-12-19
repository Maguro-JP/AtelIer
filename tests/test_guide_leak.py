"""構図ラフとアタリ（毎回真ん中に引く中心線を含む）は線画までの工程の物。清書から後の工程の絵・レイヤーと、
仕上がりの合成（窓で見えている絵）に、構図ラフとアタリの画素を 1 つも残さない。

構図ラフとアタリにだけ、ほかの工程が描かない色（マゼンタ）の中心線を入れて流し、清書から後の絵に
その色の画素が 1 つも無いことを数える。構図ラフとアタリ自身にはその色があることも数え、印が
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

    def run_draw(self, prompt, prefer_quality=False):
        """偽の模型で 1 枚描き、保存した絵の目印の数と、窓へ渡した絵（レイヤーごと）の目印の数を返す。
        Pro（prefer_quality）は構図ラフとアタリを鉛筆と色鉛筆のストロークで描くので、そのストロークに目印の色の中心線を足す"""
        from atelier.ai import atari_strokes, rough_strokes, stroke_shapes
        from tests.test_phases import Painter, checks

        class RoughPainter(Painter):
            # ラフの言葉（ラフ画・アタリの描き重ね）で描いた絵にだけ、中心線を引く
            def paint(self, prompt_, seed, on_step=None, **kw):
                im = super().paint(prompt_, seed, on_step=on_step, **kw)
                return center_line(im) if phases.ROUGH_WORDS in prompt_ else im

        def with_center(real, what, tool):
            # ラフ画は rough_strokes.outline_plan(base)、アタリは atari_strokes.strokes(base, frame, ...) で作る
            def wrapped(base, *a, **k):
                lines, info = real(base, *a, **k)
                w, h = base.size
                # 縦の中心線と、肩の高さの横の線（体の上の縁に重ねる。下敷きの補強が土台の縁と重なる所を拾うので）
                axis = stroke_shapes.stroke(tool, MARK, 2.0, [(w / 2, 1), (w / 2, h - 2)], what, w, h, flat=1.0)
                across = stroke_shapes.stroke(tool, MARK, 2.0, [(w * 0.3, h * 0.25), (w * 0.7, h * 0.25)], "肩の線", w, h, flat=1.0)
                return list(lines) + [axis, across], info
            return wrapped

        C, _seen = checks(False)
        sent = []
        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(rough_strokes, "outline_plan", with_center(rough_strokes.outline_plan, "中心の軸", "pencil")), \
                mock.patch.object(atari_strokes, "strokes", with_center(atari_strokes.strokes, "中心線", "color_pencil")):
            keep = Path(d) / "k"
            got = phases.draw(RoughPainter(), prompt, 5, (64, 96), keep, checks=C, prefer_quality=prefer_quality,
                              on_preview=lambda im: sent.append(((im.info.get(phases.PHASE_TAG) or {}).get("layer"), marked(im))))
            counts = {}
            for p in sorted(keep.glob("*.png")):
                with Image.open(p) as f:
                    counts[p.name] = marked(f)
            final = got["image"]
            final = Image.open(final) if isinstance(final, (str, Path)) else final
            counts["最後の絵"] = marked(final)
        return got, counts, sent

    def check(self, counts, sent, prefer_quality=False):
        names = phases.NAMES
        late = names[names.index("清書"):]
        # 印が届いていること: ラフ画かアタリの絵に中心線がある
        guide = {k: v for k, v in counts.items() if k.endswith("-ラフ.png") or "-構図ラフ" in k or "-アタリ" in k}
        guide_sent = [n for lay, n in sent if lay in ("構図ラフ", "アタリ")]
        self.assertGreater(sum(guide.values()) + sum(guide_sent), 0, (counts, sent))
        if prefer_quality:   # Pro はラフ画にも印が届く（ラフ画の差し込みが空振りしたまま通る試験にしない）
            self.assertGreater(sum(n for lay, n in sent if lay == "構図ラフ"), 0, sent)
        checked = []
        for name, n in counts.items():
            stem = name[:-4] if name.endswith(".png") else name
            # 工程の絵（NNN-II-名前）、確かめの絵（II-名前-確かめ）、レイヤー（layer-II-名前）、最後の絵。
            # 線画はレイヤーと確かめの絵を見る（工程の絵の保存用の合成は、線画までの物として薄いラフを敷く）
            parts = stem.split("-")
            phase = next((p for p in parts if p in names), None)
            # Pro のアタリの確かめの絵は、線画がなぞる下描き（下敷き）そのもの。目安の線を入れない
            draft = prefer_quality and phase == "アタリ" and "確かめ" in name
            if name == "最後の絵" or phase in late or draft or (phase == "線画" and (name.startswith("layer-") or "確かめ" in name)):
                checked.append(name)
                self.assertEqual(n, 0, f"{name} に構図ラフ・アタリの画素が {n} 個残っています")
        self.assertIn("最後の絵", checked)
        self.assertTrue(any("線画" in k for k in checked), checked)
        self.assertTrue(any("清書" in k for k in checked), checked)
        # 窓の線画・清書・塗りのレイヤーへ渡した絵
        later = [(lay, n) for lay, n in sent if lay in ("線画", "清書", "塗り")]
        self.assertTrue(any(lay == "線画" for lay, _n in later), sent)
        for lay, n in later:
            self.assertEqual(n, 0, f"窓の「{lay}」のレイヤーへ渡した絵に構図ラフ・アタリの画素が {n} 個あります")
        return checked

    def test_no_guide_pixels_from_line_phase_on(self):
        _got, counts, sent = self.run_draw("1girl, red scarf")
        checked = self.check(counts, sent)
        self.assertTrue(any("下塗り" in k for k in checked), checked)

    def test_pro_no_guide_pixels_from_line_phase_on(self):
        _got, counts, sent = self.run_draw("1girl, red scarf", prefer_quality=True)
        checked = self.check(counts, sent, prefer_quality=True)
        self.assertTrue(any("アタリ-確かめ" in k for k in checked), checked)

    def test_construction_lines_are_guides(self):
        """アタリと構図ラフのストロークのうち、線画の下敷きへ渡すのは形の線（頭・顔・手・足・服など）だけ。
        中心線・軸・関節の印・肩と腰の線・頭身の区切り・目の高さ・地面は目安の線で、構図ラフとアタリのレイヤーの中にだけ置く"""
        from atelier.ai import stroke_shapes
        for what in ("中心線", "中心の軸", "中心の印", "肩の線", "腰の線", "右腕の軸", "左膝の印", "頭身の区切り", "目の高さ", "地面", "動きの線"):
            self.assertTrue(stroke_shapes.is_guide(what), what)
        for what in ("頭の形", "顔の形", "右手", "左足", "髪", "上着", "スカート"):
            self.assertFalse(stroke_shapes.is_guide(what), what)


class WindowCompositeTest(unittest.TestCase):
    """窓のレイヤー: 線画が終わって清書・塗り・最後の絵が置かれたら、構図ラフとアタリは隠れて（消さずに残り）、
    見えている合成に構図ラフとアタリの画素が 1 つも無い"""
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
        for k, (phase, img) in enumerate([("構図ラフ", center_line(self.lines(150))), ("アタリ", center_line(self.lines(90))),
                                          ("線画", self.lines(20))], 1):
            self.send(phase, img, k)
        self.assertGreater(marked(self.flat()), 0)   # 線画の間はラフ画とアタリが薄く見えている（線画までの物）

    def hidden_but_kept(self):
        layers = {l.name: l for l in self.w.canvas.layers}
        for name in ("構図ラフ", "アタリ"):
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
