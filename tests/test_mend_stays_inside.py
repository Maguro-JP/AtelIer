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


def outside_kept(m) -> bool:
    """直しの記録 1 行が囲みの外を変えていないか。絵に入れた直しは外の差が 0。入れなかった手（空振り・使えない手）は
    何も変えていないので外の差を持たない（None）。外の差を測らずに絵を変えた記録は通さない"""
    if m.get("changed"):
        return m.get("outside") == 0
    return m.get("outside") is None and m.get("image") is None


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

        def fake_balance(img, mask=None):   # 本物と同じ形（アタリの重心の手は主役の形を渡して測り直す）
            r = dict(real_balance(img, mask))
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
        self.assertTrue(all(outside_kept(m) for m in mends(got)), mends(got))   # 囲みの外の差は 0
        # 黙って捨てない。囲めない崩れとして知らせる
        self.assertTrue(any(("直りきりません" in s or "直りませんでした" in s) and flaw_word in s for s in said),
                        [s for s in said if flaw_word in s])

    def test_skeleton_ratio_at_atari_does_not_redraw_whole_figure(self):
        got, painter, said, n = self.run_with(pose_bad=["骨組み: 腕が胴より長い"])
        self.assertGreaterEqual(n["pose"], 1)
        self.assert_no_whole_figure(got, painter, said, "腕が胴より長い")

    def test_balance_at_atari_does_not_redraw_whole_figure(self):
        """重心のずれは、人物の形全体を囲んで描き直さず、足の中心を軸に主役を回す変形（lean）で直す
        （利用者の設計: アタリのずれは書き直さず、絵そのものを動かして直す）。描き直しの囲みは 1 つも使わない"""
        got, painter, said, _n = self.run_with(balance=0.9)
        self.assertTrue(any("重心が足の上に無い" in s for s in said), said)   # 崩れは見つかっている（試験の前提）
        wide = [c for c in painter.covers if c >= 0.5]
        self.assertEqual(wide, [], f"人物の形の半分以上を囲んで描き直した（覆った割合: {painter.covers}）")
        self.assertTrue(all(outside_kept(m) for m in mends(got)), mends(got))   # 囲みの外の差は 0
        bal = mends(got, "重心")
        self.assertTrue(bal, mends(got))
        self.assertEqual({m["tool"] for m in bal}, {"lean"}, bal)   # 回す変形だけで、描き直しの手を使っていない
        self.assertTrue(any(m["changed"] and m["outside"] == 0 for m in bal), bal)
        self.assertFalse([f for f in got["left"] if "重心" in f], got["left"])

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
        self.assertTrue(all(outside_kept(m) for m in mends(got)), mends(got))   # 囲みの外の差は 0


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
        self.assertTrue(all(outside_kept(m) for m in mends(got)), mends(got))   # 囲みの外の差は 0
        self.assertTrue(any("縮めると主役が目立たない" in f for f in got["left"]), got["left"])   # 残った崩れとして知らせる
        self.assertFalse(got["complete"])


class ColorThinMendTest(unittest.TestCase):
    """下塗りの「色が付いていない」は、崩れた所の枠が無い崩れ。主役（紙でない所）全体の彩度を上げる操作は囲みの無い
    絵全体の直しで、肌・髪・服の色まで変える。人物の広い所を消して描き直すことも、広く消すことになる（物が変わる）。
    どちらもせず、絵を前のまま残して残った崩れとして知らせる"""

    class Rec(Painter):
        def __init__(self):
            super().__init__()
            self.covers = []   # 直しの囲みが人物の形の何割を覆ったか

        def redraw(self, words, seed, image, mask, on_step=None, **kw):
            import numpy as np
            m = np.asarray(mask.convert("L")) > 0
            person = np.asarray(pt.subject_mask(image), bool)
            self.covers.append(round(float((m & person).sum()) / max(1, int(person.sum())), 3))
            return super().redraw(words, seed, image, mask, on_step=on_step, **kw)

    def test_uncolored_flaw_does_not_saturate_whole_subject(self):
        said = []
        painter = self.Rec()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "colored_share", lambda _im, _base=None: 0.05), \
                mock.patch.object(pt, "saturate_subject", wraps=pt.saturate_subject) as saturate:
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append,
                              checks=hand_only_checks(bad_times=0))
        self.assertTrue(any("色が付いていない" in s for s in said), said)   # 崩れは見つかっている（試験の前提）
        saturate.assert_not_called()
        self.assertTrue(all(outside_kept(m) for m in mends(got)), mends(got))   # 囲みの外の差は 0
        wide = [c for c in painter.covers if c >= 0.5]
        self.assertEqual(wide, [], f"人物の形の半分以上を囲んで描き直した（覆った割合: {painter.covers}）")
        self.assertTrue(any("色が付いていない" in f for f in got["left"]), got["left"])   # 残った崩れとして知らせる
        self.assertFalse(got["complete"])


class ResumeOldOpsTest(unittest.TestCase):
    """前の版で一時停止した途中保存の予定に、囲みを作らずに絵全体を変える直し（鏡写し・主役を際立たせる・色を濃くする）の
    段が残っていても、再開したときにその操作を走らせない。囲めない崩れとして知らせ、囲みの外は 1 画素も変えない"""

    def test_resumed_plan_does_not_run_whole_picture_ops(self):
        from atelier.files import pause_keep as pausekeep
        from atelier.ai.phase_plan import Plan, step
        from tests.test_pause import FailingPainter
        from tests.test_phases import checks
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            d = Path(d)
            old_root, pausekeep.ROOT = pausekeep.ROOT, d / "paused"
            self.addCleanup(setattr, pausekeep, "ROOT", old_root)
            C, _ = checks(False)
            painter = FailingPainter(3, MemoryError("メモリが足りません"))
            k = pausekeep.key("phases", "t", 5)
            with self.assertRaises(pausekeep.Paused):
                phases.draw(painter, "1girl", 5, (64, 96), d / "k", checks=C, pause_key=k, pause_job={"text": "t"})
            kept = pausekeep.state(k)
            plan = Plan.load(phases.NAMES, phases.HIDDEN, kept["plan"])
            i = plan.current()["phase"]
            old = [step("mend", i, "色の薄さ", flaws=["色が付いていない（主役のうち色の付いた所 0.05）"], k=0, how={"op": "saturate"}),
                   step("mend", i, "縮めて見る", flaws=["縮めると主役が目立たない"], k=0, how={"op": "prominence"}),
                   step("mend", i, "左右対称", flaws=["左右対称でない"], k=0, how={"op": "mirror"})]
            plan.steps[plan.pos + 1:plan.pos + 1] = old
            kept["plan"] = plan.state()
            pausekeep.save(k, "phases", "t", {"text": "t"}, kept)
            said = []
            with mock.patch.object(pt, "saturate_subject", wraps=pt.saturate_subject) as sat, \
                    mock.patch.object(pt, "prominence_fix", wraps=pt.prominence_fix) as pro, \
                    mock.patch.object(pt, "mirror_fix", wraps=pt.mirror_fix) as mir:
                got = phases.draw(painter, "1girl", 5, (64, 96), d / "k2", say=said.append, checks=C, pause_key=k, resume=True)
        sat.assert_not_called()
        pro.assert_not_called()
        mir.assert_not_called()
        self.assertEqual([m for m in mends(got) if m["item"] in ("色の薄さ", "縮めて見る", "左右対称")], [])
        self.assertTrue(all(outside_kept(m) for m in mends(got)), mends(got))   # 囲みの外の差は 0
        for item in ("色の薄さ", "縮めて見る", "左右対称"):   # 黙って捨てない。囲めない崩れとして知らせる
            self.assertTrue(any(f"「{item}」は直りませんでした（囲めない崩れです）" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
