"""線の工程（ラフ・アタリ）の手・足の指は、同じ構図の土台の色の絵で測り、靴を履いているかのタグを渡す"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402


class LineStageHandCheckTest(unittest.TestCase):
    """線の絵（ラフ・アタリ）では手・足の指を読めない（検証 46162261285: ラフで手 2 つとも読めない、線画で手の色の崩れ 4 件）。
    アタリが土台と同じ構図の間は、土台の色の絵で指を測る。靴を履いているかのタグも渡す（渡さないと靴の先を指と数えた）"""

    def test_atari_fingers_are_measured_on_the_color_base_with_tags(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from tests import test_phases as tp
        C = tp.hand_only_checks(bad_times=0)
        calls = []
        base_seen = []

        class P(tp.Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                if not base_seen:
                    base_seen.append(im)
                return im

        def hands(image, prompt, tags=None):
            calls.append((image, tags))
            return dict(tp.CLEAN_HAND)

        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {"loafers": 0.9}}
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(C, "hands", staticmethod(hands)), mock.patch.object(C, "request", staticmethod(request)):
            phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        self.assertTrue(calls)
        self.assertTrue(all(t == {"loafers": 0.9} for _im, t in calls), [t for _im, t in calls])
        # 土台の色の絵が手の模型に渡っている（線の絵を渡していない）。アタリの確かめは、崩れの無い土台の計測を
        # 使い回すので（同じ絵を 2 度読まない。84648b7）、土台の色の絵を読むのは 1 回以上でよい
        base = base_seen[0]
        same = [im for im, _t in calls if np.array_equal(np.asarray(im.convert("RGB")), np.asarray(base.convert("RGB")))]
        self.assertGreaterEqual(len(same), 1, len(calls))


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
        self.assertIn(hands.RULES, ("v3", "v4", "v5", "v6", "v7", "v8"))
        v3, v1 = hands.NORMS_V3, hands.NORMS
        self.assertEqual(v3["thumb"], v1["thumb"])   # 指の分かれていない塊の手を捕まえる項目は変えない
        for k, ok_values in (("palm", (0.61, 3.38)), ("index", (0.77, 1.47)), ("ring", (0.70, 1.74)), ("pinky", (0.87, 1.64))):
            lo, hi = v3[k]
            self.assertTrue(lo <= ok_values[0] and ok_values[1] <= hi, k)
        self.assertGreater(v3["pinky"][0], 0.51)   # 崩れた手の小指 0.51・0.22 はまだ外れる
        self.assertGreater(v3["ring"][0], 0.57)    # 崩れた手の薬指 0.57 はまだ外れる


class UnchangedHandsOnBaseTest(unittest.TestCase):
    """アタリを直した後も、囲みの中を直していない手は土台の色の絵の同じ手で測る（B-172）。前は、アタリを 1 か所でも直すと、
    全部の手をアタリの線の絵で測り直し、線の絵で読めない直していない手まで崩れにしていた"""

    def _imgs(self):
        from PIL import Image, ImageDraw
        first = Image.new("RGB", (100, 100), "white")
        now = first.copy()
        ImageDraw.Draw(now).rectangle((60, 60, 90, 90), fill=(40, 40, 40))   # 右下の手の囲みだけを直した
        return now, first

    def test_unchanged_hand_uses_base_and_mended_hand_stays(self):
        from atelier.qc import hand_check as handcheck
        now_img, first = self._imgs()
        now = {"readable": True, "bad": ["手 1: 指を数えられない（揺れる）", "手 2: 指が多い", "顔: 目"],
               "hands": [{"box": [5, 5, 35, 35], "bad": ["指を数えられない（揺れる）"], "seen": True},
                         {"box": [60, 60, 90, 90], "bad": ["指が多い"], "seen": True}]}
        base = {"readable": True, "bad": ["手 2: 親指が短い"],
                "hands": [{"box": [6, 6, 36, 36], "bad": [], "seen": True},
                          {"box": [60, 60, 90, 90], "bad": ["親指が短い"], "seen": True},
                          {"box": [5, 60, 35, 90], "bad": ["手の形が読めない"], "seen": True}]}
        got = handcheck.keep_unchanged_hands(now, base, now_img, first)
        boxes = [h["box"] for h in got["hands"]]
        self.assertEqual(got["hands"][0]["box"], [6, 6, 36, 36])          # 直していない手は土台の測り（崩れ無し）
        self.assertEqual(got["hands"][1]["bad"], ["指が多い"])               # 直した手はアタリの測りのまま
        self.assertIn([5, 60, 35, 90], boxes)                               # アタリで見つからなかった直していない手も土台で数える
        self.assertEqual(got["bad"], ["手 2: 指が多い", "手 3: 手の形が読めない", "顔: 目"])

    def test_no_base_hand_keeps_line_reading(self):
        """土台に重なる手が無い手は、アタリの測りのまま（読めない手を通さない）"""
        from atelier.qc import hand_check as handcheck
        now_img, first = self._imgs()
        now = {"readable": True, "bad": ["手 1: 手の形が読めない"], "hands": [{"box": [5, 5, 35, 35], "bad": ["手の形が読めない"], "seen": True}]}
        got = handcheck.keep_unchanged_hands(now, {"readable": True, "bad": [], "hands": []}, now_img, first)
        self.assertEqual(got["bad"], ["手 1: 手の形が読めない"])

    def test_atari_mend_keeps_measuring_unchanged_hands_on_the_base(self):
        """Pro モードの流れで、アタリの手を直して採ったあとの確かめが、アタリの測りと土台の色の絵の測りの両方を
        keep_unchanged_hands に渡し、直す前のアタリ（直した後の絵とは違う絵）と比べる"""
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from atelier.qc import hand_check as handcheck
        from tests import test_phases as tp
        C = tp.hand_only_checks(bad_times=0)
        base_seen, calls, merged = [], [], []

        class P(tp.Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                if not base_seen:
                    base_seen.append(im)
                return im

        def hands(image, prompt, tags=None):
            calls.append(image)
            src = "base" if np.array_equal(np.asarray(image.convert("RGB")), np.asarray(base_seen[0].convert("RGB"))) else "line"
            return dict(tp.HAND if len(calls) <= 2 else tp.CLEAN_HAND, src=src)
        real = handcheck.keep_unchanged_hands

        def spy(now, base, now_img, first_img):
            merged.append((now.get("src"), base.get("src"), np.array_equal(np.asarray(now_img), np.asarray(first_img))))
            return real(now, base, now_img, first_img)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(C, "hands", staticmethod(hands)), mock.patch.object(handcheck, "keep_unchanged_hands", spy):
            got = phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        mends = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("changed")]
        self.assertTrue(mends, "アタリの手の直しが採られていない（この試験の前提）")
        self.assertTrue(merged, "アタリを直した後の確かめで、土台の色の絵の測りを使っていない")
        self.assertTrue(all(m == ("line", "base", False) for m in merged), merged)


class InnerHandFrameTest(unittest.TestCase):
    """v8: 崩れと言った枠のうち、ほかの大きい枠に面積の大半が入る物（同じ手の指 1 本・付け根だけを拾った枠）を外す（B-172）。
    固定の見本では、手ではない物と読まれた枠の多くが、本物の手の中の一部を別の枠として拾った物だった"""

    def _out(self, small_bad=True):
        big = {"box": [0, 0, 100, 100], "bad": ["指を数えられない（揺れる）"], "seen": True, "no": 1}
        small = {"box": [20, 20, 50, 50], "bad": ["手の形が読めない（指がくっついたか、ぼやけている）"] if small_bad else [],
                 "seen": True, "no": 2}
        bad = ["手 1: 指を数えられない（揺れる）"] + (["手 2: 手の形が読めない（指がくっついたか、ぼやけている）"] if small_bad else [])
        return {"hands": [big, small], "bad": bad}

    def _drop(self, out, rules="v8"):
        from atelier.qc import hand_check as handcheck
        with mock.patch.object(handcheck._hands(), "RULES", rules):
            return handcheck._drop_inner_hands(out)

    def test_broken_part_frame_inside_a_bigger_frame_is_dropped(self):
        got = self._drop(self._out())
        self.assertEqual([h["box"] for h in got["hands"]], [[0, 0, 100, 100]])
        self.assertEqual(got["bad"], ["手 1: 指を数えられない（揺れる）"])   # 大きい枠の崩れは残る

    def test_old_rules_keep_every_frame(self):
        got = self._drop(self._out(), rules="v7")
        self.assertEqual(len(got["hands"]), 2)
        self.assertEqual(len(got["bad"]), 2)

    def test_separate_frames_are_kept(self):
        out = self._out()
        out["hands"][1]["box"] = [90, 90, 140, 140]   # 面積の 4% しか大きい枠に入らない
        self.assertEqual(len(self._drop(out)["hands"]), 2)

    def test_dropped_frame_does_not_host_another(self):
        """外した枠を、さらに小さい枠の入れ物にしない（外した枠は読まれないので、ほかの手の読みの代わりにならない）"""
        out = {"hands": [{"box": [0, 0, 100, 100], "bad": ["z"], "seen": True, "no": 1},
                         {"box": [30, 30, 110, 110], "bad": ["x"], "seen": True, "no": 2},
                         {"box": [95, 95, 110, 110], "bad": ["y"], "seen": True, "no": 3}],
               "bad": ["手 1: z", "手 2: x", "手 3: y"]}
        got = self._drop(out)
        self.assertEqual([h["no"] for h in got["hands"]], [1, 3])
        self.assertEqual(got["bad"], ["手 1: z", "手 3: y"])
        self.assertEqual(got["inner_bad"], ["手 2: x（手 1 の枠の中）"])   # 外した訳は残す

    def test_clean_bigger_frame_does_not_host(self):
        """崩れ無しの大きい枠には入れない。入れると、その場所の崩れの行が全部消え、隣り合う手の片方の崩れを見逃す。
        読めない枠も指が多い枠も、崩れ無しの枠の中では崩れのまま残る"""
        for why in ("手の形が読めない（指がくっついたか、ぼやけている）", "指が多い（親指の外に 5 本。4 本のはず）"):
            out = {"hands": [{"box": [100, 100, 300, 300], "bad": [], "seen": True, "no": 1},
                             {"box": [150, 120, 230, 200], "bad": [why], "seen": True, "no": 2}],
                   "bad": [f"手 2: {why}"]}
            got = self._drop(out)
            self.assertEqual(len(got["hands"]), 2, why)
            self.assertEqual(got["bad"], [f"手 2: {why}"], why)


if __name__ == "__main__":
    unittest.main()
