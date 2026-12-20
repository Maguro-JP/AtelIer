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


if __name__ == "__main__":
    unittest.main()
