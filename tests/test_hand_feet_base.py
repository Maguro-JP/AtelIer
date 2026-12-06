"""手・足の指の検品の読み違いを減らす: 靴を履いているかのタグを渡す、手の色、手ではない物の見分け、手の比の範囲。
線の工程（アタリ・線画）の指は、土台ではなくその工程の絵そのもので測る（tests/test_atari_hands_on_atari.py）"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402


class LineStageHandCheckTest(unittest.TestCase):
    """線の工程（アタリ・線画）の手・足の指は、その工程の絵そのもので測り、靴を履いているかのタグは土台の色の絵で読んだ物を渡す。
    線の絵からは靴を読めず、タグを渡さないと靴の先を足の指と数えた（検証 46162261285）。
    偽の頼んだ物の検品は、白紙から描いた色の絵（土台）でだけ靴を読み、線の工程の絵では読まない"""

    def run_draw(self, refine):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from tests import test_phases as tp
        C = tp.hand_only_checks(bad_times=0)
        fresh, hands_seen, stage = [], [], []

        def arr(im):
            return np.asarray(im.convert("RGB")).copy()

        def is_fresh(a):
            return any(f.shape == a.shape and np.array_equal(f, a) for f in fresh)

        class P(tp.Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                if kw.get("base") is None:
                    fresh.append(arr(im))   # 白紙から描いた色の絵（土台とその描き直し）
                return im

        if refine:
            class P(P):   # noqa: F811  描き重ねのできる描き手。アタリの下描きを何枚か描いて、候補のふるい（measure_base）で選ぶ
                def refine(self, prompt, seed, image, strength=0.5, on_step=None, **kw):
                    from PIL import ImageChops
                    return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 3 + seed % 5))

        def hands(image, prompt, tags=None):
            hands_seen.append((arr(image), tags))
            return dict(tp.CLEAN_HAND)

        def request(image, prompt):
            read = {"loafers": 0.9} if is_fresh(arr(image)) else {}
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": read}

        balance = pt.balance

        def stage_balance(image):
            # 重心は、サムネイルの土台（色の絵）のほかは、アタリの確かめ（線画も同じ一式で測る）だけが測る。
            # 白紙から描いた絵でない物が、アタリ・線画の確かめが測った線の工程の絵
            a = arr(image)
            if not is_fresh(a):
                stage.append(a)
            return balance(image)

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(C, "hands", staticmethod(hands)), mock.patch.object(C, "request", staticmethod(request)), \
                mock.patch.object(pt, "balance", stage_balance):
            phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        return hands_seen, stage, is_fresh

    def check(self, refine):
        hands_seen, stage, is_fresh = self.run_draw(refine)
        shoes = {"loafers": 0.9}
        base = [t for a, t in hands_seen if is_fresh(a)]
        self.assertTrue(base, "土台の手を測っていない")
        self.assertTrue(all(t == shoes for t in base), base)
        self.assertTrue(stage, "アタリ・線画の確かめが絵を測っていない")
        for a in stage:
            got = [t for b, t in hands_seen if b.shape == a.shape and np.array_equal(b, a)]
            self.assertTrue(got, "線の工程の絵そのものの手を測っていない（土台の計測で代わりにした）")
            self.assertIn(shoes, got, "線の工程の絵の手に、土台の色の絵で読んだ靴のタグが渡っていない")
            if not refine:   # 描き重ねのある回は、候補のふるいが同じ絵を候補のタグでも測る（確かめとは別の物差し）
                self.assertTrue(all(t == shoes for t in got), got)

    def test_line_stage_fingers_are_measured_on_the_stage_image_with_base_shoe_tags(self):
        self.check(refine=False)

    def test_draft_picking_does_not_replace_the_base_shoe_tags(self):
        """アタリの下描きの候補のふるいは線の絵を測る。そのタグ（靴を読めない）で土台のタグを置き換えない"""
        self.check(refine=True)


class HandColorTest(unittest.TestCase):
    """手の色は、明るさの違い（影・光）を許して色合いで比べる。違う色（袖・背景・握った物）は手の色にしない"""

    def setUp(self):
        from atelier.files.paths import use_tools_gen
        use_tools_gen()
        import hands
        self.h = hands

    def test_shaded_skin_is_skin(self):
        palm = (240, 200, 180)
        shade = (150, 125, 112)   # 同じ肌の色合いで、明るさが 6 割の影
        self.assertFalse(self.h.on_skin(shade, palm, "rgb"))   # 前の比べ方は影を手の色でないと読んだ
        self.assertTrue(self.h.on_skin(shade, palm, "shade"))

    def test_other_colors_are_not_skin(self):
        palm = (240, 200, 180)
        for px in ((40, 40, 70), (200, 30, 30), (120, 160, 220), (30, 30, 30), (255, 255, 255)):
            self.assertFalse(self.h.on_skin(px, palm, "shade"), px)


class FaceIsNotAHandTest(unittest.TestCase):
    """顔そのものを手と読んだ枠だけを外し、顔の前に出した手は残す"""

    KP = {"left_eye": (18, 18), "right_eye": (26, 18), "nose": (22, 24)}

    def test_face_read_as_a_hand_is_dropped(self):
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [10, 10, 34, 34], "unreadable": True, "seen": True}, {"box": [100, 100, 130, 130], "seen": True}],
               "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）", "手 2: 指が多い（親指の外に 5 本。4 本のはず）"]}
        got = handcheck._drop_face_hands(out, kp=self.KP)
        self.assertEqual([h["box"] for h in got["hands"]], [[100, 100, 130, 130]])
        self.assertEqual(got["bad"], ["手 2: 指が多い（親指の外に 5 本。4 本のはず）"])

    def test_hand_in_front_of_the_face_is_kept(self):
        """ピース・頬に手: 顔の前に出した手は、手の形として読めるので、崩れごと残す"""
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [10, 10, 34, 34], "seen": True, "bad": ["指が多い（親指の外に 5 本。4 本のはず）"]}],
               "bad": ["手 1: 指が多い（親指の外に 5 本。4 本のはず）"]}
        got = handcheck._drop_face_hands(out, kp=self.KP)
        self.assertEqual(len(got["hands"]), 1)
        self.assertEqual(got["bad"], ["手 1: 指が多い（親指の外に 5 本。4 本のはず）"])

class BrokenHandOnTheFaceTest(unittest.TestCase):
    def test_unreadable_hand_reached_by_the_wrist_is_kept(self):
        """顔の前に出した手が崩れて読めなくても、手首が枠に届いていれば、崩れた手として残す"""
        from atelier.qc import hand_check as handcheck
        kp = {"left_eye": (18, 18), "right_eye": (26, 18), "nose": (22, 24), "left_wrist": (22, 36)}   # 手首は枠の下の端のすぐ外
        out = {"hands": [{"box": [10, 10, 34, 34], "unreadable": True, "seen": True}],
               "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"]}
        got = handcheck._drop_face_hands(out, kp=kp)
        self.assertEqual(len(got["hands"]), 1)
        self.assertEqual(got["bad"], ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"])


class BodyModelsRepairTest(unittest.TestCase):
    """体の検品が使う人の枠と部位分けの模型は、起動のときに足りなければ入れ直す（無いと体の検品がいつも読めず、
    Pro モードが「検品できませんでした」で落ちた。run 46198115578）"""

    def test_missing_body_models_are_repaired_at_startup(self):
        from atelier.qc import parts
        with mock.patch.object(parts, "ready", lambda p: p.key not in ("person", "parts")):
            keys = {p.key for p in parts.repair_missing()}
        self.assertEqual(keys, {"person", "parts"})

    def test_other_big_models_are_not_fetched_at_startup(self):
        from atelier.qc import parts
        with mock.patch.object(parts, "ready", lambda p: False):
            keys = {p.key for p in parts.repair_missing()}
        self.assertNotIn("tagger", keys)   # 初めの設定で取る大きな模型は、起動では取らない
        self.assertTrue({"person", "parts"} <= keys)

    def test_startup_uses_the_repair_list(self):
        from pathlib import Path
        src = (Path(__file__).resolve().parents[1] / "atelier" / "models" / "first_setup.py").read_text(encoding="utf-8")
        self.assertIn("qcparts.repair_missing()", src)


class FaceAboveHandsTest(unittest.TestCase):
    def test_face_with_both_wrists_below_the_chin_is_dropped(self):
        """顎のすぐ下に両手がある絵で、手首が顔の枠の端から枠の 0.2 離れていれば、顔の枠は顔として外す（run 46222858876 の種 4）"""
        from atelier.qc import hand_check as handcheck
        kp = {"left_eye": (338, 346), "right_eye": (312, 343), "nose": (325, 357), "left_wrist": (421, 427), "right_wrist": (266, 422)}
        out = {"hands": [{"box": [277, 275, 400, 398], "unreadable": True, "seen": True}],
               "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"]}
        got = handcheck._drop_face_hands(out, kp=kp)
        self.assertEqual(got["hands"], [])
        self.assertEqual(got["bad"], [])


class NotAHandTest(unittest.TestCase):
    """読めない手の枠のうち、部位分けで腕がほとんど入っていない物（髪・顔・服）は手ではない物として外し、
    腕の先の崩れた手は残す"""

    def _seg(self):
        seg = np.zeros((100, 100), np.uint8)
        seg[0:40, 0:40] = 2      # 髪
        seg[60:100, 60:100] = 14  # 腕（手を含む）
        return seg

    def test_hair_read_as_unreadable_hand_is_dropped(self):
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [0, 0, 40, 40], "unreadable": True, "seen": True}],
               "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"]}
        got = handcheck._drop_non_hands(out, seg=self._seg(), kp={})
        self.assertEqual(got["hands"], [])
        self.assertEqual(got["bad"], [])

    def test_broken_hand_on_the_arm_is_kept(self):
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [60, 60, 100, 100], "unreadable": True, "seen": True}],
               "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"]}
        got = handcheck._drop_non_hands(out, seg=self._seg())
        self.assertEqual(len(got["hands"]), 1)
        self.assertEqual(got["bad"], ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"])

    def test_readable_hand_is_never_dropped(self):
        """手の形が読めた枠は、腕が写っていなくても外さない"""
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [0, 0, 40, 40], "seen": True, "bad": ["指が多い（親指の外に 5 本。4 本のはず）"]}],
               "bad": ["手 1: 指が多い（親指の外に 5 本。4 本のはず）"]}
        got = handcheck._drop_non_hands(out, seg=self._seg())
        self.assertEqual(len(got["hands"]), 1)

    def test_blob_hand_reached_by_the_wrist_is_kept(self):
        """腕と読まれない崩れた手（指の分かれていない塊）でも、手首が枠に届いていれば残す（run 46242239098 の x14）"""
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [0, 0, 40, 40], "unreadable": True, "seen": True}],
               "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"]}
        got = handcheck._drop_non_hands(out, seg=self._seg(), kp={"left_wrist": (20, 38)})
        self.assertEqual(len(got["hands"]), 1)

    def test_no_segmentation_drops_nothing(self):
        from atelier.qc import hand_check as handcheck
        out = {"hands": [{"box": [0, 0, 40, 40], "unreadable": True, "seen": True}], "bad": ["手 1: 手の形が読めない"]}
        got = handcheck._drop_non_hands(out, im=None)
        self.assertEqual(len(got["hands"]), 1)


class RatioRangeTest(unittest.TestCase):
    """手の比の範囲（v3）: 崩れていない手の値が入る幅に広げ、親指の比は変えない"""

    def test_v3_ranges(self):
        from atelier.files.paths import use_tools_gen
        use_tools_gen()
        import hands
        self.assertIn(hands.RULES, ("v3", "v4"))
        v3, v1 = hands.NORMS_V3, hands.NORMS
        self.assertEqual(v3["thumb"], v1["thumb"])   # 指の分かれていない塊の手を捕まえる項目は変えない
        for k, ok_values in (("palm", (0.61, 3.38)), ("index", (0.77, 1.47)), ("ring", (0.70, 1.74)), ("pinky", (0.87, 1.64))):
            lo, hi = v3[k]
            self.assertTrue(lo <= ok_values[0] and ok_values[1] <= hi, k)
        self.assertGreater(v3["pinky"][0], 0.51)   # 崩れた手の小指 0.51・0.22 はまだ外れる
        self.assertGreater(v3["ring"][0], 0.57)    # 崩れた手の薬指 0.57 はまだ外れる


if __name__ == "__main__":
    unittest.main()
