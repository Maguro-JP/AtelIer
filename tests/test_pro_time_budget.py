"""Pro モード（工程に分けて描く）の時間の配分の試験（atelier/ai/phases.py）。

本物の回（Actions の precise-real）では、線画に入るまでに 66 分かかり、線画からディテールまでの「描く」は合わせて 3 分だった。
アタリで手を直し続け、採用されない直し（門で落ちた、絵が変わらなかった）を同じ形で 6 回繰り返していた。
ここでは、模型を呼んだ工程・種類（描く／描き重ね／囲みの描き直し）・歩数・画素を数える描き手（atelier/bench/phase_bench.py の
CallCounter）で 1 枚を最後まで流し、仕事の量（歩数×画素）がどこに使われたかを数字で確かめる。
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

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.bench.phase_bench import CallCounter  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter  # noqa: E402

BEFORE_LINE = ("目的", "ラフ画", "アタリ")   # 線画より前の工程
EARLY_SHARE_GOAL = 0.3   # 線画より前の仕事の量の割合の目安（取りまとめの推測の値。記録に出し、試験では止めない）
BEFORE_SHARE = 0.349     # 直す前の版を同じ偽の描き手で流したときの割合（ラフ画を割らない歩数で描き、アタリで手を 6 回直した）


def figure_parts(image):
    """偽の部位分け（本物は SegFormer）。tests.test_phases.figure の人物の形に合わせ、頭の上半分を髪、下半分を顔、体を上着にする。
    本物の回では部位分けの模型があるので、ディテールは読めた部位（髪・顔・服など）ごとに描き込む。同じ条件で数えるために使う"""
    import numpy as np
    w, h = image.size
    seg = np.zeros((h, w), np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    seg[int(h * 0.25):int(h * 0.95), int(w * 0.35):int(w * 0.65)] = 4   # 上着
    cx, cy, rx, ry = w * 0.5, h * 0.15, w * 0.12, h * 0.10
    head = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1.0
    seg[head & (yy < cy)] = 2    # 髪
    seg[head & (yy >= cy)] = 11  # 顔
    return seg


class TimedPainter(Painter):
    """描き重ね（refine）も持つ偽の描き手（本物の模型と同じく、線画・ディテールが描き重ねられる）"""

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        from PIL import ImageChops
        self.log.append(("refine", seed, strength))
        return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 3))


class SamePainter(TimedPainter):
    """囲みの描き直しで、いつも絵を変えずに返す描き手（記録の「仕上げ／直す 手」の 6 回とも差 0.0 と同じ返し方）"""

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.log.append(("redraw", seed, kw.get("strength")))
        return image.copy()


def make_checks(bad_hands: bool):
    """模型を使う検品の偽物。bad_hands が真なら、手の検品は毎回同じ崩れた手を返す（直しても直らない手）"""
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15),
                                                 "nose": (w * 0.5, h * 0.18), "left_ear": (w * 0.4, h * 0.15),
                                                 "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image, "chains": []}

        @staticmethod
        def hands(image, prompt):
            return dict(HAND) if bad_hands else dict(CLEAN_HAND)
    return C


class ProTimeBudgetTest(unittest.TestCase):
    def setUp(self):
        self._d = TemporaryDirectory()
        self.d = Path(self._d.name)
        # 偽の絵は線の輪郭の検品を通らないので、ほかの工程の試験と同じく輪郭は通す
        p = mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self._d.cleanup()

    def run_one(self, painter, bad_hands=False, parts=figure_parts):
        counter = CallCounter(painter)
        p = mock.patch.object(pt, "parts", parts)
        p.start()
        self.addCleanup(p.stop)
        said = []

        def say(m):
            said.append(m)
            counter.note(m)
        got = phases.draw(counter, "1girl", 5, (64, 96), self.d / "k", say=say, checks=make_checks(bad_hands))
        counter.close()
        return got, counter, said

    @staticmethod
    def calls(counter, phase=None, kind=None):
        return [c for c in counter.calls if (phase is None or c["phase"] == phase) and (kind is None or c["kind"] == kind)]

    @staticmethod
    def early_share(counter):
        work = {c_["phase"]: 0 for c_ in counter.calls}
        for c_ in counter.calls:
            work[c_["phase"]] += (c_["steps"] or 0) * (c_["pixels"] or 0)
        return sum(v for k, v in work.items() if k in BEFORE_LINE) / sum(work.values()), work

    def test_clean_run_spends_most_work_after_line_art(self):
        """崩れの無い回: 線画より前の仕事の量（歩数×画素）の割合は、直す前（0.349）より下がる。ラフ画とアタリは 1 回ずつ描く。
        線画から後の歩数は割らない（描き手の歩数のまま）。ディテールは模型で描き込む。
        目安の 3 割（取りまとめの推測）との差は記録に出すだけにする（偽の人物は部位が髪と上着だけで、顔を守るとディテールの囲みが小さい）"""
        painter = TimedPainter()
        got, counter, _said = self.run_one(painter)
        share, work = self.early_share(counter)
        print(f"\n線画より前の仕事の量の割合（部位分けあり）: {share:.3f}（目安 {EARLY_SHARE_GOAL}、直す前 {BEFORE_SHARE}。工程ごと: {work}）")
        self.assertLess(share, BEFORE_SHARE, work)
        self.assertEqual(len(self.calls(counter, "ラフ画")), 1, counter.calls)   # ラフ画は 1 回だけ描く
        self.assertEqual(len([c_ for c_ in self.calls(counter, "アタリ") if c_["kind"] != "囲みの描き直し"]), 1, counter.calls)
        late = [c_ for c_ in counter.calls if c_["phase"] not in BEFORE_LINE]
        self.assertTrue(late)
        self.assertTrue(all(c_["steps"] == painter.steps for c_ in late), late)   # 線画から後は歩数を割らない
        self.assertTrue(self.calls(counter, "ディテール"), counter.calls)   # ディテールは模型で描き込む
        self.assertTrue(got["complete"], got["left"])

    def test_share_without_parts_model(self):
        """部位分けの模型が無く、手・足の枠も無い回も最後まで描く。ディテールは描き込む部位が無いので模型を呼ばず、
        「足す物はありません」で通さずに訳を知らせる（割合は記録に出すだけ）"""
        got, counter, said = self.run_one(TimedPainter(), parts=lambda _im: None)
        share, work = self.early_share(counter)
        print(f"\n線画より前の仕事の量の割合（部位分けなし）: {share:.3f}（工程ごと: {work}）")
        self.assertEqual(self.calls(counter, "ディテール"), [], counter.calls)
        self.assertTrue([m for m in said if m.startswith("「ディテール」: ") and "描き込む部位" in m], said)
        self.assertLess(share, BEFORE_SHARE)
        self.assertTrue(got["complete"], got["left"])

    def test_hands_are_not_mended_in_atari(self):
        """手の崩れを返し続ける検品: アタリでは手・足・顔の直しを 1 回も呼ばず、線画から後（線画・ディテール・仕上げ）で直す。
        直らない手は残った崩れにして最後まで進み、完成とは出さない"""
        painter = TimedPainter()
        got, counter, said = self.run_one(painter, bad_hands=True)
        self.assertEqual(self.calls(counter, "アタリ", "囲みの描き直し"), [], counter.calls)
        self.assertFalse([m for m in said if m.startswith("工程 ") and "「アタリ／直す 手" in m], said)
        for name in ("線画", "ディテール", "仕上げ"):
            self.assertTrue([m for m in said if m.startswith("工程 ") and f"「{name}／直す 手" in m], name)
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertFalse(got["complete"])
        self.assertTrue(any("手" in f for f in got["left"]), got["left"])

    def test_unadopted_mends_are_not_repeated(self):
        """採用されない直し（絵が変わらない）を返し続ける描き手: 同じ囲みに同じ結果の直しを繰り返さず、次の工程へ進む。
        記録の「仕上げ／直す 手」は 6 回とも差 0.0 で採用されなかった。完成とは出さない"""
        painter = SamePainter()
        got, counter, said = self.run_one(painter, bad_hands=True)
        for name in ("線画", "ディテール", "仕上げ"):
            mends = [m for m in said if m.startswith("工程 ") and f"「{name}／直す 手" in m]
            self.assertTrue(mends, name)
            self.assertLessEqual(len(mends), 2, (name, mends))   # 同じ結果が 2 回続いたら、その手は尽きたとみる
        # 2 回で止まったのは同じ結果を覚える仕組み（same_result）によるもので、ほかの訳で直しが起きなかったのではない
        self.assertTrue([m for m in said if "「手」の同じ直しが、前と同じ結果（絵が変わらなかった）になりました" in m], said)
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertFalse(got["complete"])
        self.assertTrue(any("手" in f for f in got["left"]), got["left"])

    def test_pale_color_has_no_mend_and_is_left(self):
        """色の薄さを返し続ける回（記録の「下塗り／直す 色の薄さ」は同じ直しを 6 回、数字は 0.228 のまま）:
        色の薄さには直す手が無い（mends_for が空を返す。囲みの無い絵全体の直しや広い描き直しはしない決まり）ので、
        直しを 1 回も掛けず、残った崩れとして知らせて最後まで進む。同じ直しを繰り返さない仕組み（same_result）は
        test_unadopted_mends_are_not_repeated が見る（色の薄さでは直しが起きないので、ここでは確かめられない）"""
        painter = TimedPainter()
        with mock.patch.object(pt, "colored_share", lambda *_a, **_k: 0.228):
            got, counter, said = self.run_one(painter)
        self.assertTrue([m for m in said if "「下塗り／確かめる 色の薄さ" in m], said)   # 色の薄さの崩れが出た回である
        mends = [m for m in said if m.startswith("工程 ") and "「下塗り／直す 色の薄さ" in m]
        self.assertEqual(mends, [])
        self.assertTrue([m for m in said if "「色の薄さ」は直りませんでした（この崩れを直す手がありません）" in m], said)
        self.assertTrue(any(f.startswith("下塗り: ") and "色が付いていない" in f for f in got["left"]), got["left"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertFalse(got["complete"])

if __name__ == "__main__":
    unittest.main()
