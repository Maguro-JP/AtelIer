"""下塗りの直し方 3 つ（塗り分けのやり直し）で崩れが減らないとき、保留で止まらずに別の直し方（崩れの所だけを塗り直す）へ
移り、検品を通って影へ進むこと（Pro の塗りの直しの無限ループの続き、B-290）。

塗り分けは何度やり直しても、手本と違う色の塊を同じ所に置く作り物にする。崩れの所だけを手本の色で塗り直せば、塊は消える。
前は直し方 3 つで進みが止まると下塗りで保留にし、絵が仕上がらなかった。回数では切らず、止めるのは進みが止まったときだけ"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes, underpaint_mend
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop

RED = (221, 35, 41)
HALO = (240, 170, 170)   # 塊の縁ににじんだ間違いの色（手本の白との差は小さい）
BLOB = (12, 28, 26, 44)   # 手本と違う色の塊（崩れの所）。検品は (18, 36) を見る


class ProUnderpaintOtherMethodTest(unittest.TestCase):
    def test_moves_to_local_repaint_and_reaches_shadow(self):
        calls, log, seen = [], [], []

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                bad = image.getpixel((18, 36)) == RED
                seen.append(bad)
                return {"readable": True, "missing": ["apple"] if bad else [], "extra": [], "read": {}}

        def fill(reference, size, *, stop, parts=None, figure=False, **kw):
            calls.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            if len(calls) > 30:
                raise AssertionError("下塗りの直しが終わりません")
            out = reference.convert("RGB").resize(size)
            out.paste(RED, BLOB)
            return out, 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                          checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="othermethod")
        # 塗り分け 3 つ（面に分ける・縁を守る・線でも分ける）を 1 回ずつ。同じ塗り分けは同じ絵しか出さないので、崩れの所だけを塗り直す直し方へ移る（塗り分けはもう呼ばない）
        self.assertEqual(calls, [(False, False), (True, False), (True, True)], log[-10:])
        self.assertTrue(any(underpaint_mend.SAY["狭く"] in m for m in log), log[-20:])
        self.assertFalse(any("下塗り" in m and "保留" in m for m in log), log[-20:])
        steps = [m for m in log if m.startswith("工程 ")]
        self.assertTrue(any("「影／" in m for m in steps), steps[-10:])
        self.assertTrue(seen and seen[-1] is False, seen)   # 最後の検品で崩れが消えている

    def test_wider_repaint_covers_the_rim_that_narrow_leaves(self):
        """狭く塗り直すと、縁ににじんだ間違いの色（手本との差が小さい）が残る。広くと筆を変えるは縁まで覆う。
        狭くで崩れが軽くならないときに、別の直し方へ移る意味があることを見る"""
        ref = Image.new("RGB", (64, 96), (255, 255, 255))
        bad = ref.copy()
        x0, y0, x1, y1 = BLOB
        bad.paste(HALO, (x0 - 1, y0 - 1, x1 + 1, y1 + 1))
        bad.paste(RED, BLOB)
        rim = (x0 - 1, 36)
        self.assertEqual(underpaint_mend.mend(bad, ref, "狭く").getpixel(rim), HALO)
        for method in ("広く", "筆を変える"):
            self.assertEqual(underpaint_mend.mend(bad, ref, method).getpixel(rim), (255, 255, 255), method)

    def test_mend_changes_only_the_flaw(self):
        ref = Image.new("RGB", (64, 96), (250, 250, 250))
        ref.paste((120, 100, 90), (0, 60, 64, 96))
        bad = ref.copy()
        bad.putpixel((40, 10), (245, 245, 245))   # 塗り分けは手本と少し違う（直した下塗りが手本そのものにならない）
        bad.paste(RED, BLOB)
        before = sum(1 for p in bad.getdata() if p == RED)
        for method in underpaint_mend.METHODS:
            out = underpaint_mend.mend(bad, ref, method)
            self.assertIsNotNone(out, method)
            after = sum(1 for p in out.getdata() if p == RED)
            self.assertEqual(after, 0, method)
            # 塊から離れた所（崩れの所の外）は 1 画素も変えない
            for xy in ((2, 2), (60, 90), (40, 10)):
                self.assertEqual(out.getpixel(xy), bad.getpixel(xy), (method, xy))
        self.assertEqual(before, 14 * 16)
        # 絵全体が違うとき（一部の崩れではない）は、ここの直し方を使わない
        self.assertIsNone(underpaint_mend.mend(Image.new("RGB", (64, 96), RED), ref, "狭く"))

    def test_mend_never_paints_one_side_of_an_edge_with_the_other_side(self):
        """物の縁をまたぐ崩れを 1 色で塗っても、紙の白が物の内側に乗らず、物の色が紙に乗らない（どの画素も前より手本から離れない）。
        前は輪郭に沿った崩れを塗り直すと、物の内側に白い線が、外側に物の色の帯が出た"""
        import numpy as np
        ref = Image.new("RGB", (128, 192), "white")
        ref.paste((68, 68, 88), (44, 48, 84, 184))
        bad = ref.copy()
        for box in ((42, 48, 45, 184), (83, 48, 86, 184)):   # 縁をまたぐ 3 画素の崩れ
            bad.paste((200, 30, 30), box)
        r, b = np.asarray(ref, int), np.asarray(bad, int)
        for method in underpaint_mend.METHODS[:4]:
            out = np.asarray(underpaint_mend.mend(bad, ref, method), int)
            self.assertFalse((np.abs(out - r).max(axis=2) > np.abs(b - r).max(axis=2)).any(), method)
            self.assertFalse((out[48:184, 45:83] == 255).all(axis=2).any(), method + ": 物の内側に白が乗った")

    def test_mends_start_from_the_color_without_ink_after_the_exit_guard(self):
        """出口の形・数の見張りが下塗りを捨てたあとの直しも、線を重ねる前の色の絵から始める。前は線を重ねた絵を渡し、
        線の画素が「手本と違う色」に数えられて、線の跡が紙の白で塗られた（線の脇の白い線）"""
        # 土台の絵（Rec の人の形）は線の無い色だけの絵で、一番暗い面でも明るさ 60 を超える。60 より暗い画素は清書の線だけ
        size, bases, log = (128, 192), [], []
        spot, box = (74, 90), (69, 80, 79, 107)   # 体の明るい側の、線から離れた所

        class HandCheck(Clean):
            @staticmethod
            def hands(image, prompt):
                if image.size != size or image.convert("RGB").getpixel(spot) != RED:
                    return Clean.hands(image, prompt)
                return {"readable": True, "bad": ["手 1: 指が 6 本"], "feet": [], "faces": [],
                        "hands": [{"box": list(box), "bad": ["指が 6 本"], "seen": True}]}

        body, mend = scene_strokes.flat_color, underpaint_mend.mend

        def fill(*a, **kw):
            out, n = body(*a, **kw)
            out.paste(RED, box)
            return out, n

        def watched(base, reference, method):
            bases.append(base)
            return mend(base, reference, method)

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(underpaint_mend, "mend", side_effect=watched), patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(Rec(), "1girl, manga, red scarf", 7, size, Path(d) / "k",
                          checks=HandCheck, prefer_quality=True, say=log.append, pause_key="guarded")
        self.assertTrue(any("下塗りを採らず清書に戻します" in m for m in log), log[-20:])
        self.assertTrue(bases, "崩れの所だけの直しへ移っていない")
        for base in bases:
            self.assertEqual(sum(1 for v in base.convert("L").getdata() if v < 60), 0, "直しの土台に清書の線が混ざっている")



if __name__ == "__main__":
    unittest.main()
