"""Issue #488: 風景・静物の Pro で、描き込みラフが前の工程の絵で埋まらないこと。

描き込みラフ（#453）は、構図ラフで描かなかった細部と明暗を鉛筆で描く工程。描き込む線が無い回に、
前の工程の内部の絵（アタリの下描き）を「描き込みラフ」の手本として窓へ渡すと、窓はその絵を鉛筆で
なぞり直し、描いていない線がレイヤーに出る。記録（strokes 0）と表示がずれる。
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from atelier.ai import rough_strokes  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402
from tests.test_scene_still_forms import PROMPT as STILL, reference as still_life  # noqa: E402

LANDSCAPE = "landscape, hills and winding path"


def landscape():
    ref = Image.new("RGB", (192, 256), "#9bbcdb")
    brush = ImageDraw.Draw(ref)
    brush.polygon([(0, 149), (38, 115), (69, 106), (133, 123), (192, 91), (192, 256), (0, 256)], "#5a7755")
    brush.polygon([(0, 214), (70, 160), (192, 199), (192, 256), (0, 256)], "#83994e")
    brush.polygon([(82, 181), (118, 201), (69, 256), (28, 256), (97, 202)], "#e7cbb1")
    return ref


class SceneRoughDetailTest(unittest.TestCase):
    def draw(self, prompt, ref):
        shown = []

        class Painter:
            def paint(self, *_args, **_options):
                return ref.copy()

        def observe(image):
            tag = image.info.get(phases.PHASE_TAG)
            if tag:
                shown.append((tag, image.convert("RGB").tobytes()))

        with TemporaryDirectory() as folder, patch.object(pause_keep, "ROOT", Path(folder) / "paused"):
            result = phases.draw(Painter(), prompt, 7, ref.size, Path(folder) / "out",
                                 checks=Clean, only_draw=True, prefer_quality=True, on_preview=observe)
        return result, shown

    def check(self, prompt, ref, *, expect_lines):
        result, shown = self.draw(prompt, ref)
        self.assertTrue(phases._explicit_scene(prompt))
        row = next(r for r in result["phases"] if r["phase"] == "描き込みラフ")
        strokes = ((row.get("numbers") or {}).get("rough_detail") or {}).get("strokes", 0)
        detail = [(tag, px) for tag, px in shown if tag["phase"] == "描き込みラフ"]
        before = {px for tag, px in shown if tag["phase"] != "描き込みラフ"}
        if expect_lines:
            # 構図ラフで描かなかった細部と明暗を、描き込みラフの専用の鉛筆の線で描く。工程の絵も保存する
            self.assertGreater(strokes, 0)
            self.assertTrue(row.get("image"))
            self.assertTrue(detail, "描き込みラフの線を窓へ渡していません")
            self.assertEqual(len(detail[-1][0].get("strokes") or ()), strokes)
        else:
            # 線を描けない回は、描き込みラフのレイヤーを窓に立てない（前の工程の絵で代用しない）。記録も描いていない
            self.assertEqual(strokes, 0)
            self.assertEqual([tag for tag, _ in detail], [], "描き込みラフが 0 本なのに、前の工程の絵を描き込みラフとして窓へ渡しました")
            step = [x for x in result["plan"] if x.get("phase") == phases.NAMES.index("描き込みラフ") and x.get("kind") == "draw"]
            self.assertTrue(step)
            self.assertTrue(all(x.get("status") == "unchanged" for x in step), [x.get("status") for x in step])
            self.assertFalse(row.get("image"))
        for tag, px in detail:
            # 渡すのは描き込んだ線そのもので、ストロークの並びを持ち、前の工程の絵と同じ画素ではない
            self.assertTrue(tag.get("strokes"), "描き込みラフの絵に、描いた線のストロークがありません")
            self.assertNotIn(px, before)

    def test_landscape_draws_dedicated_detail_lines(self):
        self.check(LANDSCAPE, landscape(), expect_lines=True)

    def test_still_life_draws_dedicated_detail_lines(self):
        self.check(STILL, still_life(), expect_lines=True)

    def test_no_detail_lines_does_not_redraw_the_previous_phase(self):
        """対照: 鉛筆のスケッチが取れない回は、描き込みラフを前の工程の絵で埋めない"""
        with patch.object(rough_strokes, "pencil_plan", side_effect=RuntimeError("no sketch")):
            self.check(LANDSCAPE, landscape(), expect_lines=False)


if __name__ == "__main__":
    unittest.main()
