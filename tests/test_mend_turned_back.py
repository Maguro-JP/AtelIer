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
from PIL import Image  # noqa: E402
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


REDRAW = "<模型の描き直し>"
REUSE = "は模型で描き直さず、前の試しで描いた絵を使います"


def run_logged(painter, checks, size=(64, 96)):
    """模型の描き直しの呼び出しを、知らせの並びの中に印として入れて流す（どの試しが模型を呼んだかを見る）"""
    import tempfile
    from unittest import mock
    said = []
    painter.said = said
    with tempfile.TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, "1girl, red scarf", 5, size, Path(d) / "k", say=said.append, checks=checks)
    return got, said


class Logged:
    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        if not pt.line_like(image):
            self.said.append(REDRAW)
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


def next_try_calls_model(said, reject_text):
    """戻された知らせのあとの、同じ項目の次の試しが模型を呼んだかどうかの一覧（呼んだら True）"""
    def phase_of(line):
        return line.split("「")[1].split("」")[0].split("／")[0] if line.startswith("工程 ") and "「" in line else None

    out = []
    phase = None
    for k, s in enumerate(said):
        phase = phase_of(s) or phase
        if reject_text not in s:
            continue
        item = s.split("「")[1].split("」")[0]
        for t in said[k + 1:]:
            if t == REDRAW:
                out.append((phase, item, True))
                break
            if f"「{item}」{REUSE}" in t:
                out.append((phase, item, False))
                break
            if phase_of(t) not in (None, phase):
                break   # 工程が替わった（同じ工程の同じ項目の試しが無かった）
    return out


class TurnedBackSkipsTheSameRedrawTest(unittest.TestCase):
    def test_try_after_speck_guard_does_not_call_the_model(self):
        """斑点の見張りに戻された次の試しは、囲みを広げ・強さを上げ・種を替えた模型の描き直し（1 回 12〜16 分）をせず、
        前の試しで描いた絵の新しい塊だけを戻して確かめる"""
        class P(Logged, Specky):
            pass
        got, said = run_logged(P(), make_checks(body_bad=["体が崩れている"]))
        calls = next_try_calls_model(said, REJECT)
        self.assertTrue(calls, "\n".join(said))
        self.assertEqual([c for c in calls if c[2]], [], calls)
        late = [m for m in mends(got) if m.get("changed") and m["phase"] in ("アタリ", "仕上げ")]
        self.assertTrue(late and all(not m.get("outside") for m in late), [m.get("outside") for m in late])

    def test_gate_speck_rejection_is_answered_with_the_gate_measure(self):
        """門が「斑点が増えた」で戻した直しは、次の試しで門の物差しの新しい塊を戻して確かめる。差で数える見張りの物差し
        （restore_new_marks）は 1 画素の薄い点を数えないので、前はそれを戻しても門に同じ理由で戻され続けた"""
        class Dotty(Logged, Painter):
            """囲みの中に、差の見張り（暗さ 80 未満・2 画素以上の塊）には掛からず、門の物差しには斑点に数えられる 1 画素の点を散らす"""
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if pt.line_like(image) or mask is None:
                    return Painter.redraw(self, prompt, seed, image, mask, on_step=on_step, **kw)
                self.said.append(REDRAW)
                ml = mask.convert("L")
                box = ml.point(lambda v: 255 if v > 127 else 0).getbbox()
                # 直しの本体は囲みの中を少し明るくするだけの、門の物差し（斑点のほか、縁・二重の輪郭・色むら）に掛からない変え方にする
                from PIL import ImageChops
                base = image.convert("RGB")
                out = Image.composite(ImageChops.add(base, base.point(lambda _v: 3)), base, ml.point(lambda v: 255 if v > 127 else 0))
                if not box:
                    return out
                for y in range(box[1] + 3, box[3] - 3, 7):
                    for x in range(box[0] + 3, box[2] - 3, 7):
                        if ml.getpixel((x, y)) > 127:
                            v = sum(out.getpixel((x, y))) // 3
                            out.putpixel((x, y), (max(v - 90, 85),) * 3 if v > 175 else (min(v + 90, 255),) * 3)
                return out
        got, said = run_logged(Dotty(), make_checks(body_bad=["体が崩れている"]), size=(208, 312))
        gate = "前の絵より汚れが増えるので（斑点が増えた"
        rejected = [s for s in said if gate in s and "の直し:" in s]
        self.assertTrue(rejected, "門が斑点で一度も戻していない（試験の作りが合っていない）\n" + "\n".join(said[:80]))
        per = {}
        phase = None
        for s in said:
            if s.startswith("工程 ") and "「" in s:
                phase = s.split("「")[1].split("」")[0].split("／")[0]
            if gate in s and "の直し:" in s:
                key = (phase, s.split("「")[1].split("」")[0])
                per[key] = per.get(key, 0) + 1
        # 同じ工程の同じ項目が、門に斑点で 2 回以上戻されない。次の試しは模型を呼ばない
        self.assertEqual({k: v for k, v in per.items() if v > 1}, {}, per)
        calls = next_try_calls_model(said, gate)
        self.assertTrue(calls and not [c for c in calls if c[2]], calls)
        took = [m for m in mends(got) if m.get("changed") and (m["phase"], m["item"]) in per]
        self.assertTrue(took and all(not m.get("outside") for m in took), [(m["phase"], m.get("outside")) for m in took])


class GateSpeckRestoreTest(unittest.TestCase):
    def test_restores_only_new_gate_specks_inside_the_mask(self):
        """門の物差しの新しい斑点だけを戻し、門が斑点で戻さない絵にする。囲みの外は 1 画素も変えない"""
        import random
        import numpy as np
        from PIL import ImageDraw
        from atelier.ai import phase_dirt as pd
        rnd = random.Random(3)
        base = Image.new("RGB", (512, 512), (230, 200, 180))
        ImageDraw.Draw(base).ellipse((150, 150, 360, 380), fill=(200, 160, 140), outline=(40, 30, 30), width=4)
        after = base.copy()
        mask = Image.new("L", base.size, 0)
        ImageDraw.Draw(mask).rectangle((180, 180, 330, 340), fill=255)
        for _ in range(40):
            x, y = rnd.randint(185, 325), rnd.randint(185, 335)
            ImageDraw.Draw(after).ellipse((x, y, x + 2, y + 2), fill=(15, 15, 15))
        for _ in range(5):   # 囲みの外の点は戻さない
            x, y = rnd.randint(20, 120), rnd.randint(20, 120)
            ImageDraw.Draw(after).ellipse((x, y, x + 2, y + 2), fill=(15, 15, 15))
        self.assertTrue(any(w.startswith("斑点") for w in pd.admit(base, after)[1]))
        back = pd.restore_new_specks(base, after, mask)
        self.assertFalse(any(w.startswith("斑点") for w in pd.admit(base, back)[1]), pd.admit(base, back)[1])
        changed = np.abs(np.asarray(back, int) - np.asarray(after, int)).max(axis=2) > 0
        self.assertEqual(int((changed & ~(np.asarray(mask) > 127)).sum()), 0)


if __name__ == "__main__":
    unittest.main()
