"""直した後の絵でも部位分けが読め、読めなかった検品を直しの責任にしない（帳簿 B-179）。

本物の模型で描いた回で、影の工程の絵の部位分けが 1 度 None になると、その None が縮めた指紋の同じ絵（影を置かなかった絵、
直しを戻した絵）にずっと返った。仕上げでは直す前の絵だけが「部位分けが無く」で透けを測れず、直した後の絵では測れたので、
瞳の色をそろえるだけの直しでも「透けが壊れた」と数えて戻し、直しが 13 回戻された。
模型は使わない（部位分けの読み手は偽物に差し替える）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import part_labels  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402


def picture(size=(48, 72)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (200, 220, 240))
    ImageDraw.Draw(im).rectangle([16, 10, 32, 66], fill=(180, 60, 60))
    return im


class FakeEdit:
    """部位分けの読み手の偽物。呼ばれた回数を数え、絵と同じ大きさの番号の絵（脚の番号 12）を返す"""

    def __init__(self, fail_first=0):
        self.calls = 0
        self.fail_first = fail_first

    def parts(self, path):
        from PIL import Image
        self.calls += 1
        if self.calls <= self.fail_first:
            raise RuntimeError("1 度だけ落ちる")
        with Image.open(path) as im:
            return Image.new("L", im.size, 12)


class PartsAfterFailureTest(unittest.TestCase):
    def setUp(self):
        part_labels._SEG.clear()
        self.addCleanup(part_labels._SEG.clear)

    def test_not_ready_then_ready_reads_the_same_picture(self):
        # 模型がまだ置き場に無い間に測った絵も、模型がそろったら測り直す（None を覚えて返し続けない）
        edit = FakeEdit()
        im = picture()
        with mock.patch.object(part_labels, "ready", side_effect=[False, True, True]), \
                mock.patch("atelier.ai.finishers._gen", return_value=edit):
            self.assertIsNone(pt.parts(im))
            again = pt.parts(im)
            near = im.copy()
            near.putpixel((0, 0), (201, 220, 240))   # 縮めた指紋が同じになる、ほとんど同じ絵（直しを戻した絵）
            near_seg = pt.parts(near)
        self.assertIsNotNone(again)
        self.assertEqual(again.shape, (im.height, im.width))
        self.assertIsNotNone(near_seg)

    def test_one_failure_is_not_remembered(self):
        # 1 度だけ落ちた読み手は、次の呼び出しで読み直す
        edit = FakeEdit(fail_first=1)
        im = picture()
        with mock.patch.object(part_labels, "ready", return_value=True), \
                mock.patch("atelier.ai.finishers._gen", return_value=edit):
            self.assertIsNone(pt.parts(im))
            self.assertIsNotNone(pt.parts(im))
            self.assertIsNotNone(pt.parts(im))
        self.assertEqual(edit.calls, 2)   # 読めた物は覚えて、同じ絵を 2 度測らない

    def test_see_through_measurable_after_failure(self):
        # 部位分けが 1 度読めなかった絵でも、読み手が動くようになれば、透けの検品は「部位分けが無く」を返さない
        from atelier.qc import picture_flaws as pf
        edit = FakeEdit(fail_first=1)
        im = picture()
        with mock.patch.object(part_labels, "ready", return_value=True), \
                mock.patch("atelier.ai.finishers._gen", return_value=edit):
            first = pf.see_through(im, pt.parts(im))
            second = pf.see_through(im, pt.parts(im))
        self.assertEqual(first.get("reason"), "部位分けが無く、脚の所が分かりません")
        self.assertNotEqual(second.get("reason"), "部位分けが無く、脚の所が分かりません")

    def test_reuse_parts_does_not_copy_a_failure(self):
        # 組み合わせの次の工程へ部位分けを使い回すとき、読めなかった印は写さない
        from atelier.ai import finishers
        a, b = picture(), picture()
        b.paste((10, 10, 10), (0, 0, 48, 20))
        part_labels._SEG[part_labels._key(a)] = None
        finishers._reuse_parts(a, b)
        self.assertNotIn(part_labels._key(b), part_labels._SEG)


class ReadyLooksWhereModelIsTest(unittest.TestCase):
    """部位分けがそろったかの見方（face_features.ready）は、読み手が模型を読む置き場と同じ所を見る。
    LLM_HOME を決めた回（precise-real）は、検品の部品の置き場（paths.HUB）にだけ模型があり、huggingface_hub の既定の
    置き場だけを見る ready が False を返し、部位分けが取りに行った行も落ちた行も出さずに None になった"""

    def test_model_only_in_shared_hub_is_ready(self):
        from tempfile import TemporaryDirectory
        from atelier.ai.finishers import _gen
        edit = _gen("edit")
        with TemporaryDirectory() as d:
            hub, other = Path(d) / "hub", Path(d) / "other"
            snap = hub / ("models--" + edit.SEG_MODEL.replace("/", "--")) / "snapshots" / "abc"
            snap.mkdir(parents=True)
            (snap / "config.json").write_text("{}")
            env = {k: v for k, v in os.environ.items() if k not in ("HF_HUB_CACHE", "HF_HOME")}
            env["HF_HOME"] = str(other)
            with mock.patch.dict(os.environ, env, clear=True), mock.patch("atelier.files.paths.HUB", hub), \
                    mock.patch.object(edit.cdhome, "HOME", other / "cd"), mock.patch.object(part_labels, "_READY", False), \
                    mock.patch("huggingface_hub.try_to_load_from_cache", return_value=None):
                self.assertEqual(edit.seg_cache_dir(), str(hub))
                self.assertTrue(part_labels.ready())


class BlameUnreadTest(unittest.TestCase):
    """責任の判定（phases._broken_by_mend）は、直す前に読めなかった項目を、この直しが壊したと数えない"""

    SEE = ["透けている所がある（脚の輪郭が背景に溶けている。縦 120 画素）"]

    def test_unread_before_is_not_blamed(self):
        before = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"]},
                  "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        after = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"], "透け": self.SEE}, "unread": {}}
        self.assertEqual(phases._broken_by_mend("目の色", before, after), [])

    def test_read_before_and_worse_after_is_still_blamed(self):
        # 前に読めていて崩れが無かった項目に崩れが出たら、今まで通り直しの責任にする（責任の判定を弱めない）
        before = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"]}, "unread": {}}
        after = {"by_item": {"目の色": [], "透け": self.SEE}, "unread": {}}
        self.assertEqual(phases._broken_by_mend("目の色", before, after), ["透け"])

    def test_unread_both_is_not_blamed(self):
        before = {"by_item": {"手": ["手 1: 指が 6 本"]}, "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        after = {"by_item": {"手": ["手 1: 指が 6 本"]}, "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        self.assertEqual(phases._broken_by_mend("手", before, after), [])

    def test_partly_read_before_is_still_blamed(self):
        # 片目の瞳が見つからず unread に訳があっても、もう片目の崩れが読めていた項目は、悪くなれば今まで通り直しの責任にする
        before = {"by_item": {"目の光": ["目の光が無い（120）"]}, "unread": {"目の光": "瞳を見つけられない目があります（1 つ）"}}
        after = {"by_item": {"目の光": ["目の光が無い（120）", "目の光が無い（110）"]}}
        self.assertEqual(phases._broken_by_mend("水の光", before, after), ["目の光"])

    def test_found_after_unread_is_handed_back(self):
        # 責任にしない項目（前に読めず、後で崩れが出た物）は、呼び出し側が消さずに確かめるよう名前を返す
        before = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"]},
                  "unread": {"透け": "部位分けが無く、脚の所が分かりません"}}
        after = {"by_item": {"目の色": ["左右の目の色が違う（差 67.1）"], "透け": self.SEE}, "unread": {}}
        self.assertEqual(phases._found_after_unread("目の色", before, after), ["透け"])
        partly = {"by_item": {"目の光": ["目の光が無い（120）"]}, "unread": {"目の光": "瞳を見つけられない目があります（1 つ）"}}
        self.assertEqual(phases._found_after_unread("水の光", partly, {"by_item": {"目の光": ["a", "b"]}}), [])

    def test_the_mended_item_itself_is_not_listed(self):
        before = {"by_item": {"手": ["手 1: 指が 6 本"]}, "unread": {}}
        after = {"by_item": {"手": ["手 1: 指が 6 本", "手 2: 指が 7 本"]}, "unread": {}}
        self.assertEqual(phases._broken_by_mend("手", before, after), [])


class LateFoundFlawKeptTest(unittest.TestCase):
    """直す前に読めず直した後に測れた崩れ（透け）を、責任にしない代わりに消しもしない（工程を足して確かめ、残れば残った崩れ）。
    偽の描き手で 1 枚を最後まで描く。端の筋の直しの前は部位分けが無く、後は読めて透けが出る"""

    def test_see_through_found_after_mend_stays_as_left_flaw(self):
        import numpy as np
        from tempfile import TemporaryDirectory
        from PIL import ImageDraw
        from atelier.qc import picture_flaws as pf
        from tests import test_phases as tp

        state = {"after": 0}

        def streaks(img, base=None):
            if state["after"] == 0:
                return {"readable": True, "boxes": [(0, 10, 4, 40)], "share": 0.05}
            return {"readable": True, "boxes": [], "share": 0.0}

        def parts(img):
            return None if state["after"] == 0 else np.zeros((img.size[1], img.size[0]), np.uint8)

        def see(img, p):
            if p is None:
                return {"readable": False, "reason": "部位分けが無く、脚の所が分かりません"}
            return {"readable": True, "bad": True, "run": 30, "box": (0, 10, 4, 40)}

        def smooth(img, boxes):
            state["after"] += 1
            out = img.copy()
            ImageDraw.Draw(out).rectangle([0, 10, 3, 40], fill=(120, 120, 200))
            return out, 1

        class Checks:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {
                    "left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15), "nose": (w * .5, h * .18),
                    "left_ear": (w * .4, h * .15), "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return {"readable": True, "bad": [], "hands": []}

        said = []
        with mock.patch.object(pf, "edge_streaks", streaks), mock.patch.object(pt, "parts", parts), \
                mock.patch.object(pf, "see_through", see), mock.patch.object(pt, "smooth_streaks", smooth), \
                TemporaryDirectory() as d:
            got = phases.draw(tp.Painter(), "1girl, red scarf", 7, (64, 96), Path(d) / "k", say=said.append, checks=Checks)
        self.assertEqual(state["after"], 1)   # 端の筋の直しが 1 回だけ掛かった（透けを訳に戻されていない）
        self.assertFalse([x for x in said if "の直しで「透け」が壊れたので" in x])
        self.assertFalse(got["complete"])
        self.assertTrue(any("透けている所がある" in f for f in got["left"]), got["left"])


if __name__ == "__main__":
    unittest.main()
