"""人物以外の題材の検品のうち、色の絵でしか測れない物（物の数・空と地面・模様・調べた項目）を、アタリでは同じ構図の土台の色の絵で測るかを確かめる。

アタリは色を付けない鉛筆の線の絵なので、色の絵で正しく描けた物でも、線の絵では塊が線に割れて数えられず（三つのコップが 0 個）、
紙の白を塗り残しの帯と読み（空と地面）、頼んだ色が無いと読んだ（模様）。誤った検品は正しい構図を捨てて、サムネイルと土台から
描き直させるので不具合として扱い、閾値を動かさずに測る絵を直す（下塗りから先は、この土台の色の絵に描き重ねる）。
線の向きと並び（建物の縦線・窓の並び・車輪の数）は線の絵で読めるので、アタリそのもので測る（アタリの囲みの直しが効いたかを見るため）。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.qc import research_check  # noqa: E402
from atelier.qc import subject_check as sc  # noqa: E402
from tests.test_phases import Painter, _scene_checks  # noqa: E402
from tests.test_subject_check import building  # noqa: E402


def cups(size):
    """正しく描けた三つのコップ（紙の上の、離れた 3 つの塊）"""
    w, h = size
    im = Image.new("RGB", size, (250, 248, 244))
    d = ImageDraw.Draw(im)
    for k, c in enumerate([(200, 60, 50), (60, 110, 190), (70, 160, 80)]):
        x0 = int(w * (0.06 + k * 0.31))
        d.rectangle([x0, int(h * 0.5), x0 + int(w * 0.2), int(h * 0.7)], fill=c, outline=(40, 30, 30), width=max(1, w // 128))
    return im


def landscape(size):
    """空と地面が塗り残しなくつながった風景"""
    w, h = size
    im = Image.new("RGB", size)
    d = ImageDraw.Draw(im)
    for y in range(h // 2):
        d.line([0, y, w, y], fill=(110 + y * 100 // h, 160, 230))
    for y in range(h // 2, h):
        d.line([0, y, w, y], fill=(70, 150 - (y - h // 2) * 100 // h, 60))
    return im


def stripes(size):
    """頼んだ色（赤と白）でそろった縦縞"""
    w, h = size
    im = Image.new("RGB", size, (245, 245, 245))
    d = ImageDraw.Draw(im)
    step = max(8, w // 8)
    for x in range(0, w, step):
        d.rectangle([x, 0, x + step // 2 - 1, h], fill=(210, 40, 40))
    return im


# (場面, 頼み, 項目, 試す大きさ)。三つのコップは、小さい絵では線が塊のまま数えられて読み違えないので、大きい絵で試す
SCENES = [(cups, "three cups", "物の数", (256, 384)), (landscape, "mountain landscape", "空と地面", (64, 96)),
          (stripes, "red and white striped pattern", "模様", (64, 96))]


def of_item(flaws, item):
    return [f for f in flaws if items.item_of(f) == item]


class ColorMeasuresTest(unittest.TestCase):
    def test_color_measures_read_the_color_picture(self):
        """同じ構図の色の絵を渡すと、物の数・空と地面・模様は色の絵で測り、線の絵の読み違いを崩れにしない"""
        for scene, prompt, item, _size in SCENES:
            with self.subTest(item=item):
                color = scene((512, 768))
                line = pt.rough_from(color)
                self.assertFalse(of_item(sc.check(color, prompt, tags={})["flaws"], item))   # 前提: 色の絵では崩れが無い
                self.assertTrue(of_item(sc.check(line, prompt, tags={})["flaws"], item))     # 前提: 線の絵では読み違える
                got = sc.check(line, prompt, tags={}, color=color)
                self.assertFalse(of_item(got["flaws"], item), got)

    def test_researched_count_reads_the_color_picture(self):
        """表に無い題材の、その場で調べた数（調べた項目）も、色の絵の塊で数える"""
        color = cups((512, 768))
        line = pt.rough_from(color)
        with TemporaryDirectory() as d, mock.patch.object(research_check, "_store", lambda: Path(d) / "c.json"):
            def research(subject, ask_web=None, fetch=None):
                return {"checklist": [{"name": "item", "kind": "count", "expect": 3}], "source": "words_model"}
            self.assertTrue(of_item(sc.phase_flaws(line, "three gizmos", research=research)["flaws"], "調べた項目"))
            got = sc.phase_flaws(line, "three gizmos", research=research, color=color)
        self.assertFalse(of_item(got["flaws"], "調べた項目"), got)

    def test_line_measures_read_the_drawing(self):
        """建物の縦線は、色の絵を渡しても線の絵（アタリそのもの）で測る。アタリで囲んで直した線が直ったかを見るため"""
        got = sc.check(building(9), "tall building, windows", tags={}, color=building(0))
        self.assertTrue(of_item(got["flaws"], "建物の縦線"), got)


class LinePainter(Painter):
    """白紙から描くと色の絵（土台）を、ラフ・線の言葉で描き重ねると、その色の絵から抜いた鉛筆の線を返す描き手（模型のアタリと同じ形）"""

    def __init__(self, scene, prompt):
        super().__init__()
        self.scene, self.prompt, self.lines = scene, prompt, 0

    def paint(self, prompt, seed, on_step=None, **kw):
        img = self.scene(kw.get("size") or (64, 96))
        if kw.get("base") is not None and prompt != self.prompt:
            self.lines += 1
            return pt.rough_from(img)
        return img


class AtariMeasuresOnBaseTest(unittest.TestCase):
    def test_correct_composition_is_not_redrawn_at_atari(self):
        """正しく描けた土台から抜いた線のアタリで、物の数・空と地面・模様を崩れと読まず、サムネイルと土台から描き直さない
        （前は三つのコップを 0 個と読み、正しい構図を捨てて種を替えて描き直した）"""
        for scene, prompt, item, size in SCENES:
            with self.subTest(item=item):
                painter = LinePainter(scene, prompt)
                said = []
                with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
                    got = phases.draw(painter, prompt, 5, size, Path(d) / "k", say=said.append, checks=_scene_checks())
                self.assertGreater(painter.lines, 0)   # 前提: アタリを線の絵で描いている
                found = [f for s in got["plan"] if s["phase"] == 2 and s["kind"] in ("check", "recheck")
                         for f in of_item(s.get("found") or [], item)]
                self.assertEqual(found, [])
                self.assertEqual([g for g in got["redo"] if g["at"] == "アタリ"], [], [m for m in said if "描き直します" in m])


if __name__ == "__main__":
    unittest.main()
