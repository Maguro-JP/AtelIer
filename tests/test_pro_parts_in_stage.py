"""Pro で見つけた手・足・顔の崩れ（6 本指の手など）を、塗る前の元の絵と線の絵で、囲みだけ描き直して直す（B-456、B-830）。

土台からある 6 本指の手は、前は清書から仕上げまで「確かめるだけ」で通った。確かめること:
- 元の絵と線の絵の手の崩れは、塗り始める前に模型の囲みの描き直しで直す
- 塗り始めてからは手を描き直さず、直しきれなかった崩れは残った崩れとして出す
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import trace_lines  # noqa: E402
from atelier.ai.phases import FIXES, PART_TRIES  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND  # noqa: E402


class ProPartsInStageTest(unittest.TestCase):
    def test_six_finger_hand_of_the_source_is_not_redrawn_after_the_colors_start(self):
        state = {"fixed": False, "calls": 0}   # アタリの直し（FIXES の全部の強さ）では直らず、後の工程まで残った手

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                state["calls"] += 1
                box = mask.getbbox() if mask is not None else None
                if state["calls"] > len(FIXES) and box and box[0] <= 30 and box[2] >= 10 and box[1] <= 30 and box[3] >= 10:
                    state["fixed"] = True   # 手の囲み（HAND の box）を描き直した
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                color = not pt.line_like(image)
                return dict(HAND) if color and not state["fixed"] else dict(CLEAN_HAND)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            painter = Painter()
            got = pro_stop.draw(painter, "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="parts-in-stage", say=said.append)
        # 形の直しは塗る前の元の絵で終える。塗り始めてから模型で描き直すと、別の形の手になる（B-830）。崩れは隠さずに残った崩れへ出す
        self.assertFalse(state["fixed"], [s for s in said if "手" in s and not s.startswith("工程 ")])
        self.assertLessEqual(state["calls"], len(FIXES))
        self.assertEqual(1, len([f for f in got.get("left") or [] if "指が 6 本" in str(f)]), got.get("left"))

    def test_six_finger_hand_in_the_line_art_is_redrawn_in_the_line_stage(self):
        """線画・清書の線の絵の手も数える（B-456 の残り）。前は線の工程の項目に手が無く、線の絵の 6 本指は確かめるだけで通った"""
        state = {"fixed": False, "line_redraws": 0}

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                box = mask.getbbox() if mask is not None else None
                if box and box[0] <= 30 and box[2] >= 10 and box[1] <= 30 and box[3] >= 10 and pt.line_like(image):
                    state["fixed"] = True   # 線の絵の手の囲み（HAND の box）を描き直した
                    state["line_redraws"] += 1
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(HAND) if pt.line_like(image) and not state["fixed"] else dict(CLEAN_HAND)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="parts-in-line", say=said.append)
        self.assertTrue(state["fixed"], [s for s in said if "手" in s and not s.startswith("工程 ")])
        self.assertTrue(any(s.startswith(("「線画／確かめ直す 手」", "「清書／確かめ直す 手」")) and "崩れは見つかりませんでした" in s
                            for s in said), [s for s in said if ("線画" in s or "清書" in s) and "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def blind_line_hand(self, base_bad, stubborn=0, bad=("指が 6 本",), mended=(), change=0.6, lighter=False, join_breaks=False):
        """線の手は読めず、土台の手は読める検品で最後まで描く。stubborn は、手が直るまでに空振りする色の絵の描き直しの数。
        bad は土台の手の指摘、mended は描き直した手に残る指摘。change は元の手と見比べた判定の答え（None なら、本物の検品に聞く）。
        lighter は、描き直すたびに指摘が 1 つずつ減り、アタリの描き直しが毎回採られる筋。
        join_breaks は、色の絵の直しを外の線へ描き足すと（模型をもう 1 回呼ぶ）、検品が崩れと読む絵になる筋。
        返すのは（線の絵の手の描き直し, 色の絵の手の描き直し, 結果, 知らせ）"""
        from atelier.ai import edge_joins
        state = {"fixed": not base_bad, "line": 0, "color": 0, "traced": [], "strengths": [], "joining": False}
        mark = (255, 0, 255)   # 外の線へ描き足した絵の印
        blind = {"readable": True, "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"], "feet": [], "faces": [],
                 "hands": [{"box": [10, 10, 40, 50], "bad": ["手の形が読めない（指がくっついたか、ぼやけている）"], "seen": True,
                            "unreadable": True}]}

        def color_hand(notes):
            return {**CLEAN_HAND, "bad": [f"手 1: {n}" for n in notes], "hands": [{"box": [12, 12, 38, 46], "bad": list(notes), "seen": True}]}
        sound, broken = color_hand(mended), color_hand(bad)

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                line = pt.line_like(image)
                state["line" if line else "color"] += 1
                state["strengths"].append(kw.get("strength"))
                if not line and state["color"] > stubborn:
                    state["fixed"] = True
                out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                if state["joining"]:
                    out = out.copy()
                    out.putpixel((0, 0), mark)
                return out

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                if join_breaks and not pt.line_like(image) and image.convert("RGB").getpixel((0, 0)) == mark:
                    return dict(broken)
                return dict(blind if pt.line_like(image) else sound if state["fixed"]
                            else color_hand([*bad, *["爪が無い"] * (stubborn - state["color"])]) if lighter else broken)

            @staticmethod
            def hand_change(before, after, boxes):
                if change is None:
                    return phases.Checks.hand_change(before, after, boxes)
                return {"readable": True, "gains": [change] * len(boxes)}

        real_paths, real_settle = trace_lines.paths, edge_joins.settle

        def paths(*args, **kw):
            state["traced"].append(state["fixed"])   # 線をなぞった時に、元の絵の手が直っていたか
            return real_paths(*args, **kw)

        def settle(before, mask, draw, **kw):
            if not join_breaks or pt.line_like(before):
                return real_settle(before, mask, draw, **kw)
            first = edge_joins.raw(draw(before, mask, 0))
            state["joining"] = True
            try:
                joined = draw(first, mask, 1)   # 外の線への描き足し
            finally:
                state["joining"] = False
            return {"image": joined, "left": 0, "seam": mask.convert("L"), "spots": []}

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(trace_lines, "paths", side_effect=paths), patch.object(edge_joins, "settle", side_effect=settle):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key=f"blind-line-{base_bad}-{join_breaks}-{stubborn}", say=said.append)
            files = sorted(f for f in Path(d).rglob("*.png") if "線画" in f.name and "layer" not in f.name and "確かめ" not in f.name)
            state["lines"] = [np.asarray(Image.open(f).convert("RGB")) for f in files]
        return state, got, said

    def test_line_hand_the_checker_cannot_read_is_kept_when_its_source_is_sound(self):
        """正しくなぞった線の手を、検品が線の絵を読めないだけで描き直さない（描けていた 5 本指の手を、描き直しが崩した）"""
        state, got, said = self.blind_line_hand(base_bad=False)
        self.assertEqual(0, state["line"] + state["color"], [s for s in said if "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "手" in str(f)], got.get("left"))

    def test_a_hand_that_became_a_glove_is_not_taken(self):
        """指の形が良くなった描き直しでも、肌の手が頼んでいない手袋に変わっていれば採らない"""
        with patch("atelier.ai.hand_color.skin_lost", return_value=True):
            _state, _got, said = self.blind_line_hand(base_bad=True, change=2.0)
        self.assertTrue([t for t in said if "肌の色が消えた" in t], said)
        self.assertFalse([t for t in said if "元の絵を" in t and "直しました" in t], said)

    def test_a_glove_is_told_from_skin(self):
        """手の関節の点の色で、肌の手・影の中の肌の手・手袋を見分ける。手袋の頼みがあれば止めない"""
        from atelier.ai import hand_color
        hand = [np.stack([np.linspace(20, 60, 21), np.linspace(30, 70, 21)], 1)]
        skin = Image.new("RGB", (100, 100), (240, 195, 181))
        for color, words, lost in (((225, 205, 211), "1girl, waving", True), ((214, 170, 160), "1girl, waving", False),
                                   ((225, 205, 211), "1girl, white gloves", False)):
            got = hand_color.skin_lost(skin, Image.new("RGB", (100, 100), color), hand, hand, (0, 0, 100, 100), words)
            self.assertEqual(lost, got, (color, words))
        self.assertFalse(hand_color.skin_lost(skin, skin, [], hand, (0, 0, 100, 100)))

    def test_a_missing_hand_comparison_is_told_once(self):
        """手の見比べが拡張に無い・模型が無いときは、指の点の測りだけで採ることを 1 回知らせる（黙って前の採り方に戻らない）"""
        from atelier.person import hand_judge
        for name, broken in (("部品", patch.dict(sys.modules, {"atelier.person.hand_judge": None})),
                             ("模型", patch.object(hand_judge, "compare", lambda *_a, **_k: None))):
            with self.subTest(name), broken:
                state, _got, said = self.blind_line_hand(base_bad=True, stubborn=1, change=None)
                self.assertTrue(state["fixed"])
                told = [s for s in said if "元の手と見比べられない" in s]
                self.assertEqual(1, len(told), said)
                self.assertIn(name, told[0])

    def look_alike(self, wrist):
        """線の絵でだけ手と読まれる物（マフラーの房。元の絵のその場所に手は無い）がある絵を最後まで描く。返すのは、線画と清書の検品が手の崩れと
        報告した知らせ（報告した崩れが描き直しに回る）"""
        blind = {"readable": True, "bad": ["手 1: 手の形が読めない（指がくっついたか、ぼやけている）"], "feet": [], "faces": [],
                 "hands": [{"box": [44, 60, 58, 76], "bad": ["手の形が読めない（指がくっついたか、ぼやけている）"], "seen": True, "unreadable": True}]}

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(blind) if pt.line_like(image) else dict(CLEAN_HAND)

            @staticmethod
            def points(image):
                return {"readable": True, "points": {"left_wrist": wrist, "right_wrist": (12, 40)}}

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(Rec(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                          prefer_quality=True, pause_key=f"look-alike-{wrist[0]}", say=said.append)
        self.assertTrue([m for m in said if m.startswith("「線画／確かめる 手」")], "線画の手の検品まで進まなかった")
        return [m for m in said if m.startswith(("「線画／確かめる 手」", "「清書／確かめる 手」")) and "崩れ 手" in m]

    def test_a_scarf_fringe_read_as_a_hand_is_not_redrawn(self):
        """手首から離れ、元の絵のその場所に手が無い「読めない手」は、手ではない。描き直すと、正しく描けていた房が指の形に変わった（B-516）"""
        self.assertEqual([], self.look_alike((20, 20)))

    def test_an_unreadable_hand_at_the_wrist_is_still_mended(self):
        """手首の先にある読めない手は、元の絵で手が見つからなくても崩れとして直す"""
        self.assertTrue(self.look_alike((50, 58)), "手首の先の読めない手を見逃した")

    def test_broken_hand_in_the_source_is_settled_before_any_line_is_drawn(self):
        """アタリの工程が、線画をなぞる前に元の絵の手を直しきる。前は知らせるだけで、崩れた手を線にしてから直した"""
        state, got, said = self.blind_line_hand(base_bad=True)
        self.assertEqual((0, 1), (state["line"], state["color"]), [s for s in said if "手" in s])
        self.assertTrue(state["traced"] and all(state["traced"]), "直す前の手をなぞって線を引いた")
        self.assertEqual(1, len(state["lines"]), "線画を引き直した")
        self.assertFalse([f for f in got.get("left") or [] if "手" in str(f) or "指" in str(f)], got.get("left"))

    # 本物の模型が同じ手を描き直した絵への、検品の指摘（強さ 0.6 と 0.75。B-507）
    MISSING = ("指が足りない（親指の外に 3 本。4 本のはず）", "thumb 1.14（0.8〜1.12）", "pinky 0.89（0.55〜0.85）")
    FIVE = ("thumb 1.16（0.8〜1.12）", "指を数えられない（切った線ごとに数が揺れる（4 本と同じ線が 3 本））")
    MANGLED = ("指を数えられない（切った線ごとに数が揺れる（7 本と同じ線が 1 本））",)

    def test_a_hand_mended_to_five_fingers_is_taken(self):
        """指の足りない手が 5 本に直ったら採る。前は指の本数を重さに足して、直った手を「軽くならなかった」と捨てた"""
        _state, _got, said = self.blind_line_hand(base_bad=True, bad=self.MISSING, mended=self.FIVE)
        self.assertIn("アタリ: 元の絵を 1 か所直しました", said, [s for s in said if s.startswith("アタリ: ")])

    def test_a_hand_mangled_by_the_mend_is_not_taken(self):
        """指の塊になった手は、指摘の数が減っても採らない"""
        _state, _got, said = self.blind_line_hand(base_bad=True, bad=self.MISSING, mended=self.MANGLED)
        self.assertFalse([s for s in said if s.startswith("アタリ: 元の絵を") and "か所直しました" in s])

    def test_hand_that_looks_better_than_the_source_is_taken_even_if_its_points_read_worse(self):
        """指の点は、自然な手に直った描き直しを元の崩れた手より重く読むことがある。見比べた判定がはっきり良ければ採る"""
        _state, _got, said = self.blind_line_hand(base_bad=True, bad=("palm 1.4（0.85〜1.35）",), mended=("指が 6 本", "palm 1.5（0.85〜1.35）"), change=1.5)
        self.assertTrue([s for s in said if s.startswith("アタリ: 元の絵を") and "か所直しました" in s])

    def test_hand_that_looks_worse_than_the_source_is_not_taken_even_if_its_points_read_better(self):
        _state, _got, said = self.blind_line_hand(base_bad=True, change=-1.5)
        self.assertFalse([s for s in said if s.startswith("アタリ: 元の絵を") and "か所直しました" in s])

    def test_hand_that_is_not_better_than_the_source_is_not_taken_though_its_points_read_clean(self):
        """指の点が崩れなしと読んでも、元の手より良いと言えない手は採らない。本物の回で、読める手が溶けた指に替わった（B-903）"""
        _state, _got, said = self.blind_line_hand(base_bad=True, change=-0.04)
        self.assertFalse([s for s in said if s.startswith("アタリ: 元の絵を") and "か所直しました" in s])
        self.assertTrue([s for s in said if "良くなったと言えない" in s], [s for s in said if "手" in s])

    def test_a_hand_broken_by_the_join_is_taken_as_it_was_before_the_join(self):
        """外の線へ描き足してつないだ手を検品が崩れと読んだら、描き足す前の手でも同じ基準で確かめて採る（B-889）。
        本物の回では、描き足した手が「軽くならなかった」で落ち、残りの強さの段も全部落ちて、手は崩れたままだった"""
        state, _got, said = self.blind_line_hand(base_bad=True, join_breaks=True)
        told = [s for s in said if "手" in s and not s.startswith("工程 ")]
        self.assertTrue(any("崩れが軽くならなかったので採りません（崩れの重さ" in s for s in said), told)
        self.assertIn("裏で描き直した手を、外の線へ描き足す前の形でも確かめます", said, told)
        self.assertIn("アタリ: 元の絵を 1 か所直しました", said, told)
        self.assertEqual((0, 2), (state["line"], state["color"]), "描き直しと描き足しの 2 回のほかに、模型を呼んだ")

    def test_a_hand_that_is_broken_before_the_join_too_is_not_taken(self):
        """描き足す前の手も崩れていれば、採らない（描き足す前の形を、確かめずに通さない）"""
        _state, _got, said = self.blind_line_hand(base_bad=True, join_breaks=True, stubborn=99)
        self.assertIn("裏で描き直した手を、外の線へ描き足す前の形でも確かめます", said)
        self.assertFalse([s for s in said if s.startswith("アタリ: 元の絵を") and "か所直しました" in s])

    def test_the_unpasted_picture_survives_a_pause(self):
        """模型の絵に付いている、元の絵に重ねる前の絵（unpasted）は、止めて続けた回の控えでも残る（B-891）。
        属性は copy と保存（pickle）で落ち、続きの回だけ、直した所を外の線とつなぐ段が、重ねたあとの絵を見てつなぎを確かめずに通した"""
        import pickle
        base, bare = Image.new("RGB", (8, 8), "white"), Image.new("RGB", (8, 8), (10, 20, 30))
        calls = []

        class Painter:
            steps = 4

            def redraw(self, prompt, seed, image, mask, **kw):
                calls.append(seed)
                out = Image.new("RGB", image.size, (200, 100, 50))
                out.unpasted = bare
                return out

        first = phases._Replayed(Painter())
        self.assertIs(bare, first.redraw("hand", 7, base, None, strength=0.45).unpasted)
        again = phases._Replayed(Painter(), ready=pickle.loads(pickle.dumps(first.made)))
        same = again.redraw("hand", 7, base, None, strength=0.45)
        self.assertEqual([7], calls, "控えがあるのに、模型に描かせた")
        self.assertEqual(bare.tobytes(), same.unpasted.tobytes(), "続きの回で、重ねる前の絵が落ちた")
        self.assertNotIn(phases.UNPASTED, same.info)
        twice = pickle.loads(pickle.dumps(again.made))[0][1]
        self.assertEqual(bare.tobytes(), twice.info[phases.UNPASTED].tobytes(), "もう一度止めた回の控えから落ちた")

    # 本物の模型が同じ下ろした手を描き直した絵への、検品の指摘（B-517）。元の手、指の塊になった手（強さ 0.45）、指の分かれた手（強さ 0.5）
    CURLED = ("指を数えられない（指が 0 本にしか見えない（重なって隠れている））", "thumb 1.21（0.8〜1.12）", "palm 1.4（0.85〜1.35）",
              "thumbの手の色 0.75（0.85〜1.01）", "middleの手の色 0.38（0.85〜1.01）")
    LUMP = ("手の形が読めない（指がくっついたか、ぼやけている）",)
    OPENED = ("indexの手の色 0.42（0.85〜1.01）",)

    def test_a_hand_turned_into_an_unreadable_lump_is_not_taken(self):
        """形の読めない塊になった手は、指摘が 1 件だけでも、読めた手より軽いと数えない"""
        _state, _got, said = self.blind_line_hand(base_bad=True, bad=self.CURLED, mended=self.LUMP)
        self.assertFalse([s for s in said if s.startswith("アタリ: 元の絵を") and "か所直しました" in s])

    def test_a_lump_mended_to_a_readable_hand_is_taken(self):
        """読めない塊が読める手に直ったら、細かい指摘が残っていても採る"""
        for bad, mended in ((self.LUMP, self.CURLED), (self.CURLED, self.OPENED)):
            _state, _got, said = self.blind_line_hand(base_bad=True, bad=bad, mended=mended)
            self.assertIn("アタリ: 元の絵を 1 か所直しました", said, [s for s in said if s.startswith("アタリ: ")])

    def test_broken_hand_in_the_source_is_mended_there_during_the_line_stage(self):
        """土台の手の崩れは、線画の工程の中で土台の側を直して線を引き直す（線だけを直すと、塗りの元に崩れが残る）"""
        # アタリの描き直しは毎回少しずつ軽くなって採られ、絵が変わるので、線画の工程でもう一度試せる
        state, got, said = self.blind_line_hand(base_bad=True, stubborn=len(FIXES), lighter=True)
        self.assertEqual((0, len(FIXES) + 1), (state["line"], state["color"]), [s for s in said if "手" in s])
        first, mended = state["lines"]
        outside = np.abs(first.astype(int) - mended.astype(int)).max(axis=2)
        outside[5:55, 0:50] = 0   # 手の囲み（枠 12,12,38,46 の長い辺の 1.2 倍の円）
        self.assertEqual(0, int(outside.max()), "手の囲みの外の線が変わった")
        self.assertTrue(any(s.startswith("「線画／確かめ直す 手」") and "崩れは見つかりませんでした" in s for s in said),
                        [s for s in said if "線画" in s and "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "手" in str(f) or "指" in str(f)], got.get("left"))

    def test_a_hand_that_cannot_be_mended_is_not_redrawn_in_every_stage(self):
        """元の絵で直しきれなかった手は、色の工程ごとに数え直して描き直さない（下塗りから細部まで 3 回ずつ描き直し、筆が止まったまま進まなかった）。
        直らなかった手は、残った崩れとして最後に出す"""
        state, got, said = self.blind_line_hand(base_bad=True, stubborn=999)
        self.assertLessEqual(state["line"] + state["color"], PART_TRIES, [s for s in said if "描き直し" in s])
        self.assertTrue([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def test_a_strength_that_failed_in_the_atari_is_not_tried_again_in_the_line_stage(self):
        """アタリで全部の強さを試して採らなかった手は、線画の工程で同じ強さから描き直さない（1 回 27 分を 4 回、もう一度繰り返した）。
        黙って捨てず、残った崩れに出す"""
        state, got, said = self.blind_line_hand(base_bad=True, stubborn=999)
        lines = [k for k, s in enumerate(said) if s.startswith("線画の元の絵の手を")]
        self.assertEqual([], [said[k] for k in lines])
        self.assertEqual(list(FIXES), state["strengths"][:len(FIXES)])
        self.assertTrue([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def two_hands(self, mended_by, size=(64, 96), masks=None):
        """両手が崩れた元の絵で、アタリまで描く。mended_by は、手ごとの、直るまでの描き直しの回数（None は直らない）。返すのは（描き直しの数, 知らせ）"""
        state = {"calls": 0}
        k = size[0] // 64
        boxes = tuple(tuple(v * k for v in b) for b in ((4, 30, 18, 46), (46, 30, 60, 46)))

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                state["calls"] += 1
                if masks is not None:
                    masks.append(mask.getbbox())
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                hands = [{"box": list(b), "seen": True, "bad": [] if n is not None and state["calls"] >= n else ["指が 6 本"]}
                         for b, n in zip(boxes, mended_by)]
                return {**CLEAN_HAND, "readable": True, "hands": hands, "bad": [f"手: {x}" for h in hands for x in h["bad"]]}

        painter, said = Painter(), []

        def say(message):
            said.append(message)
            if message.startswith("構図ラフ（種"):
                painter.stop = True   # 見たいのは、アタリの線を引き始めるまで

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(painter, "1girl, red scarf", 7, size, Path(d) / "s", checks=Checks, prefer_quality=True, say=say)
        self.assertTrue([s for s in said if s.startswith("構図ラフ（種")], "アタリの線まで進まなかった")
        return state["calls"], said

    def test_hands_are_mended_together_and_the_stage_goes_on(self):
        """崩れた手が何本あっても 1 回にまとめて描き直し、直らない手があってもアタリの線へ進む（1 本ずつ 4 回試すと、アタリから進まなかった）"""
        self.assertEqual(self.two_hands((1, 1))[0], 1)
        self.assertEqual(self.two_hands((1, 3))[0], 3)
        calls, said = self.two_hands((None, None))
        self.assertEqual(calls, len(FIXES))
        self.assertTrue([s for s in said if "2 か所残りました" in s], [s for s in said if s.startswith("アタリ")])

    def test_the_model_is_given_the_hand_region_itself(self):
        """模型に渡す囲みは、検品が決めた手の囲みのまま。つなぎしろを取って広げると、同じ種でも別の手が描かれ、指に欠片が残った"""
        size, masks = (256, 384), []
        self.two_hands((1, 1), size, masks)
        want = phases._mask(size, [((16, 120, 72, 184), "hand"), ((184, 120, 240, 184), "hand")]).getbbox()
        self.assertEqual(want, masks[0])


if __name__ == "__main__":
    unittest.main()
