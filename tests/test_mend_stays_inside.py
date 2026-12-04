"""精度優先（Pro モード）の直しは、崩れた所の囲みの中だけを少しずつ直す。囲みの外は 1 画素も変えず、広く消さない
（消すと物が変わる）。囲めない崩れは、崩れた所の枠で囲むか、絵を前のまま残して残った崩れとして知らせる
（どの工程でも絵の全体を描き直さない）。

ここでは、囲みの決まりを破る直しが入らないことを、偽の模型と偽の検品で phases.draw を通して見る。
- 崩れの文に体・線・色の語が入っているだけで、人物の形全体を囲んで消して描き直す
- 自動で作った囲みの直しのあとで、囲みの縁の外に残った欠片を消す後始末
- 「縮めると主役が目立たない」を、主役全体を暗くして直す
車の「左右対称でない」を鏡写しで置き換えないことは、tests/test_phases.py の LandscapeObjectFlowTest が見る"""
import os
import sys
import unittest
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_phases import Painter, hand_only_checks  # noqa: E402

_THUMB = mock.patch.object(phases, "THUMB_SHAPE", False)


def setUpModule():
    # tests/test_phases.py と同じく、サムネイルの形の確かめを切る。偽の検品は「何回目で崩れを返すか」の回数で組んであり、
    # サムネイルで形を確かめると、その回をサムネイルで使い切ってアタリから後の直しを確かめられない
    _THUMB.start()


def tearDownModule():
    _THUMB.stop()


def mends(got, item=None):
    return [m for r in got["history"] for m in r.get("mends", []) if item is None or m.get("item") == item]


class WholeFigureMaskTest(unittest.TestCase):
    """崩れた所の枠が無い崩れ（骨組みの比、重心、外の輪郭の途切れなど）を、人物の形全体の囲みで消して描き直さない。
    囲めない崩れとして知らせ、決まった道（アタリの形の項目はサムネイルと土台から、ほかは残った崩れ）へ送る"""

    class Rec(Painter):
        def __init__(self):
            super().__init__()
            self.covers = []   # 直しの囲みが人物の形の何割を覆ったか

        def redraw(self, words, seed, image, mask, on_step=None, **kw):
            import numpy as np
            m = np.asarray(mask.convert("L")) > 0
            seg = pt.parts(image)
            person = (seg > 0) if seg is not None else np.asarray(pt.silhouette(image), bool)
            self.covers.append(round(float((m & person).sum()) / max(1, int(person.sum())), 3))
            return super().redraw(words, seed, image, mask, on_step=on_step, **kw)

    def run_with(self, pose_bad=(), balance=None, line_gap=None):
        painter = self.Rec()
        C = hand_only_checks(bad_times=0)
        n = {"pose": 0, "bal": 0, "lines": 0}

        def pose(image):
            n["pose"] += 1
            return {"readable": True, "bad": list(pose_bad) if n["pose"] <= 1 else [], "map": image}

        C.pose = staticmethod(pose)
        real_balance = pt.balance

        def fake_balance(img):
            r = dict(real_balance(img))
            n["bal"] += 1
            if balance is not None and n["bal"] <= 1:
                r.update({"readable": True, "balance": balance})
            return r

        def fake_lines(_im):
            n["lines"] += 1
            gap = line_gap if (line_gap is not None and n["lines"] <= 1) else 0.0
            return {"readable": True, "gap": gap}

        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", fake_lines), \
                mock.patch.object(pt, "balance", fake_balance):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C)
        return got, painter, said, n

    def assert_no_whole_figure(self, got, painter, said, flaw_word):
        self.assertTrue(any(flaw_word in s for s in said), said)   # 崩れは見つかっている（試験の前提）
        wide = [c for c in painter.covers if c >= 0.5]
        self.assertEqual(wide, [], f"人物の形の半分以上を囲んで描き直した（覆った割合: {painter.covers}）")
        self.assertTrue(all(m["outside"] == 0 for m in mends(got)), mends(got))   # 囲みの外の差は 0
        # 黙って捨てない。囲めない崩れとして知らせる
        self.assertTrue(any(("直りきりません" in s or "直りませんでした" in s) and flaw_word in s for s in said),
                        [s for s in said if flaw_word in s])

    def test_skeleton_ratio_at_atari_does_not_redraw_whole_figure(self):
        got, painter, said, n = self.run_with(pose_bad=["骨組み: 腕が胴より長い"])
        self.assertGreaterEqual(n["pose"], 1)
        self.assert_no_whole_figure(got, painter, said, "腕が胴より長い")

    def test_balance_at_atari_does_not_redraw_whole_figure(self):
        got, painter, said, _n = self.run_with(balance=0.9)
        self.assert_no_whole_figure(got, painter, said, "重心が足の上に無い")

    def test_outline_gap_at_line_art_does_not_redraw_whole_figure(self):
        got, painter, said, n = self.run_with(line_gap=0.9)
        self.assertGreaterEqual(n["lines"], 1)
        self.assert_no_whole_figure(got, painter, said, "外の輪郭が途切れている")


class LeftoverCleanupTest(unittest.TestCase):
    """自動で作った囲み（読めなかった部位の枠など）の直しでも、囲みの縁の外に残った線の欠片を消しにいかない。
    欠片が囲みの外にあるなら、そこは囲みの外で、1 画素も変えない（正しい線の端まで消える）"""

    def test_auto_mask_mend_keeps_outside_even_with_leftovers(self):
        import numpy as np
        from PIL import Image
        seen = {"body": 0}

        class C(hand_only_checks(bad_times=0)):
            @staticmethod
            def body(image, prompt, tags=None):
                seen["body"] += 1
                return {"readable": seen["body"] > 2, "bad": [], "avoid": []}   # アタリで体が読めない（読めなかった体の枠で囲む）

        def person(im):
            h, w = im.height, im.width
            m = np.zeros((h, w), bool)
            m[h * 20 // 96:h * 80 // 96, w * 20 // 64:w * 40 // 64] = True
            return m

        # 囲み（体の枠）の外の左上の角に、消した物の欠片が残っていた、と後始末の検品に言わせる
        outside = Image.new("L", (64, 96))
        outside.paste(255, (0, 0, 8, 8))
        erase = pt.erase_fill
        erased_outside = []

        def erase_fill(image, mask):
            if mask is outside:
                erased_outside.append(True)
                altered = image.copy()
                altered.paste((220, 236, 245), outside.getbbox())
                return altered
            return erase(image, mask)

        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "parts", lambda _im: None), mock.patch.object(pt, "subject_mask", person), \
                mock.patch.object(pt, "edge_leftovers", return_value=outside), \
                mock.patch.object(pt, "erase_fill", side_effect=erase_fill):
            got = phases.draw(painter, "1girl, red hair", 5, (64, 96), Path(d) / "k", checks=C)
        drawn = [m for m in mends(got) if m.get("changed")]
        self.assertTrue(drawn, got["history"])   # 囲みの描き直しは走った（試験の前提）
        self.assertTrue(getattr(painter, "masks", []))
        self.assertEqual(erased_outside, [], "囲みの外の欠片を消した")
        self.assertTrue(all(m["outside"] == 0 for m in mends(got)), mends(got))   # 囲みの外の差は 0


class ProminenceMendTest(unittest.TestCase):
    """仕上げの「縮めると主役が目立たない」は、崩れた所の枠が無い崩れ。主役（紙でない所）全体を暗くしたり、
    「目立たない」の「目」で顔を囲んで描き直したりしない。絵を前のまま残し、残った崩れとして知らせる"""

    def test_shrink_flaw_does_not_darken_whole_subject(self):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "shrink_view", lambda _im: {"readable": True, "contrast": 0.0}), \
                mock.patch.object(pt, "prominence_fix", wraps=pt.prominence_fix) as prominence:
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append,
                              checks=hand_only_checks(bad_times=0))
        self.assertTrue(any("縮めると主役が目立たない" in s for s in said), said)   # 崩れは見つかっている（試験の前提）
        prominence.assert_not_called()
        self.assertEqual(mends(got, "縮めて見る"), [])
        self.assertTrue(all(m["outside"] == 0 for m in mends(got)), mends(got))   # 囲みの外の差は 0
        self.assertTrue(any("縮めると主役が目立たない" in f for f in got["left"]), got["left"])   # 残った崩れとして知らせる
        self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
