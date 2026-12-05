"""同じ見張りに同じ理由で戻された直しは、同じ系統のやり方（囲みを広げる・強さを上げる・種を替える）を繰り返さない（B-175）。

本物の模型の回で、仕上げの手の直しが 3 回とも斑点の見張り（新しい暗い塊が SPECKS_MOST を超えた）で戻され、
囲みを広げ・強さを上げ・種を替えた描き直しを繰り返して 43 分かかった。斑点で戻されたら、次の試しは
囲みの中の新しい塊だけを直す前の画素に戻してから見張りにかける。進みの数え（NO_PROGRESS）と止め方は変えない
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_audit_holes as holes  # noqa: E402
from tests.test_audit_holes import make_checks, mends, run  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter  # noqa: E402

REJECT = "斑点（新しい暗い塊・ブツブツ）が増えたので、採用しません"


def setUpModule():
    holes.setUpModule()


def tearDownModule():
    holes.tearDownModule()


class Specky(Painter):
    """囲みの中を描き直すたびに、色の絵の囲みの中へ新しい小さな暗い点を SPECKS_MOST より多く散らす模型の役"""

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        if pt.line_like(image) or mask is None:
            return out
        box = mask.convert("L").point(lambda v: 255 if v > 127 else 0).getbbox()
        if not box:
            return out
        put = 0
        for y in range(box[1] + 1, box[3] - 1, 3):
            for x in range(box[0] + 1, box[2] - 1, 3):
                if mask.convert("L").getpixel((x, y)) > 127 and sum(out.getpixel((x, y))) > 300:
                    out.putpixel((x, y), (10, 10, 10))
                    put += 1
        return out


def speck_rejections(said):
    """工程と項目ごとの、斑点の見張りに戻された数"""
    out = {}
    phase = None
    for s in said:
        if s.startswith("工程 ") and "「" in s:
            phase = s.split("「")[1].split("」")[0].split("／")[0]
        if REJECT in s:
            key = (phase, s.split("「")[1].split("」")[0])
            out[key] = out.get(key, 0) + 1
    return out


class SameGuardSwitchesWayTest(unittest.TestCase):
    def test_speck_rejection_is_not_repeated_with_the_same_way(self):
        got, said = run(Specky(), make_checks(body_bad=["体が崩れている"]))
        counts = speck_rejections(said)
        self.assertTrue(counts, "斑点の見張りが一度も働いていない（試験の作りが合っていない）\n" + "\n".join(said))
        # 同じ工程の同じ項目が、斑点の見張りに 2 回以上戻されない（2 回目からは新しい塊を戻してから見張りにかける）
        self.assertEqual({k: v for k, v in counts.items() if v > 1}, {}, counts)
        switched = [s for s in said if "前に斑点で戻されたので、新しい塊だけを直す前の絵に戻してから確かめます" in s]
        self.assertTrue(switched, said)
        # 替えたやり方の直しは採られ、囲みの外は 1 画素も変わらない
        late = [m for m in mends(got) if m.get("changed") and m["phase"] in {k[0] for k in counts}]
        self.assertTrue(late, mends(got))
        self.assertTrue(all(not m.get("outside") for m in late), [m.get("outside") for m in late])

    def test_counting_and_stop_are_unchanged_when_every_try_is_turned_back(self):
        """戻した塊を除くと絵が変わらない直しでも、進まなかった直しの数えで止まる（回数の上限は足さない）"""
        class OnlySpecks(Specky):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if pt.line_like(image):
                    return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                base = image.convert("RGB")
                out = base.copy()
                box = mask.convert("L").point(lambda v: 255 if v > 127 else 0).getbbox() if mask is not None else None
                if box:
                    for y in range(box[1] + 1, box[3] - 1, 3):
                        for x in range(box[0] + 1, box[2] - 1, 3):
                            if sum(out.getpixel((x, y))) > 300:
                                out.putpixel((x, y), (10, 10, 10))
                return out
        got, said = run(OnlySpecks(), make_checks(body_bad=["体が崩れている"]))
        stopped = [s for s in said if f"{phases.NO_PROGRESS} 回続けて手を替えても" in s or "直りませんでした" in s]
        self.assertTrue(stopped, said)


MARK = (1, 2, 3)


class BlameTurnsBackWithoutWideningTest(unittest.TestCase):
    def test_mend_after_blame_revert_keeps_the_mask_size(self):
        class Marking(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                box = mask.convert("L").getbbox() if mask is not None else None
                if box:
                    out.putpixel(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), MARK)
                return out

        base = make_checks(body_bad=["体が崩れている"])

        class C(base):
            @staticmethod
            def hands(image, prompt):
                marked = MARK in [c for _n, c in (image.convert("RGB").getcolors(1 << 16) or [])]
                return dict(HAND if marked else CLEAN_HAND)

        painter = Marking()
        got, said = run(painter, C)
        self.assertTrue([s for s in said if "の直しで「手」が壊れたので" in s], said)
        sizes = [m.convert("L").point(lambda v: 255 if v > 127 else 0).histogram()[255] for m in painter.masks if m is not None]
        first = [m for m in mends(got) if m["phase"] == "アタリ" and m.get("changed")]
        self.assertGreaterEqual(len(first), 2, first)
        # 責任の判定で戻されたあとの試しは、囲みを広げない（前は 2 回目から GROW 画素ずつ広げ、隣の手に掛かって同じ理由で戻された）
        self.assertEqual(len(set(sizes[:len(first)])), 1, sizes)


if __name__ == "__main__":
    unittest.main()
