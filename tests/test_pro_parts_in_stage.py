"""Pro の色の工程で見つけた手・足・顔の崩れ（6 本指の手など）を、その工程の中で囲みだけ描き直して直す（B-456）。

前はパーツをアタリと仕上げでしか直さず、Pro のアタリには模型の描き直しが無く、仕上げの直しは囲みを土台の画素へ戻すだけだった。
土台からある 6 本指の手は、清書から仕上げまで「確かめるだけ」で通り、最後に残った崩れになった（hires-bench の上げた手。
本物の検品は下塗りの手本で「指が多い（親指の外に 5 本。4 本のはず）」を返していた）。

偽の検品は、色の絵の手に 6 本指を返し、手の囲みが描き直されたら通す。確かめること:
- 下塗りの確かめで手の崩れを見つけ、その工程の中で模型の囲みの描き直しを呼ぶ
- 描き直したあと、同じ工程の確かめ直しで崩れが消え、残った崩れに手が無い
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import scene_strokes  # noqa: E402
from atelier.ai import trace_lines  # noqa: E402
from atelier.ai.phases import FIXES, PART_TRIES  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND  # noqa: E402


class ProPartsInStageTest(unittest.TestCase):
    def test_six_finger_hand_of_another_shape_is_redrawn_in_the_underpaint(self):
        """元の絵から持ち越した崩れのうち、下塗りで形が元の絵と違ってしまった手だけは、その工程の中で描き直す"""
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

        flat_color = scene_strokes.flat_color

        def other_shape(*args, **kw):
            """下塗りが、手の囲みの中に元の絵に無い暗い形（余った指）を塗る"""
            painted, rows = flat_color(*args, **kw)
            painted = painted.copy()
            ImageDraw.Draw(painted).rectangle((16, 12, 21, 28), fill=(40, 30, 60))
            return painted, rows

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), patch.object(scene_strokes, "flat_color", other_shape):
            painter = Painter()
            got = pro_stop.draw(painter, "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="parts-in-stage", say=said.append)
        self.assertTrue(state["fixed"], [s for s in said if "手" in s and not s.startswith("工程 ")])
        self.assertTrue(any(s.startswith("「下塗り／確かめ直す 手」") and "崩れは見つかりませんでした" in s for s in said),
                        [s for s in said if "下塗り" in s and "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def test_a_finger_lost_in_the_underpaint_is_painted_again(self):
        """下塗りで指が 1 本消えた手を、読みの揺れとして採らない。囲みに濃い袖が入ると、背景と近い色の指が消えても「元の絵と同じ形」と
        読み、指の欠けた手が塗りと細部のレイヤーに残った（B-780）。絵は本物の模型の手"""
        base = Image.open(Path(__file__).parent / "fixtures" / "raised-hand.png").convert("RGB")
        lost, box, flat_color, layers = [], [10, 9, 193, 205], scene_strokes.flat_color, {}

        def finger_gone(image):
            red, green, blue = image.convert("RGB").getpixel((88, 60))   # 人差し指の真ん中
            return green > 200 and blue > 172

        def lose_a_finger(*args, **kw):
            painted, rows = flat_color(*args, **kw)
            if not lost:
                painted = painted.copy()
                ImageDraw.Draw(painted).polygon([(79, 35), (97, 35), (97, 70), (93, 78), (77, 84)], fill=base.getpixel((65, 40)))
            lost.append(finger_gone(painted))
            return painted, rows

        class Painter(Rec):
            def paint(self, *args, **kw):
                super().paint(*args, **kw)
                return base.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                return image.convert("RGB")

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                bad = ["指が 4 本"] if not pt.line_like(image) and finger_gone(image) else []
                return {**CLEAN_HAND, "bad": [f"手 1: {b}" for b in bad], "hands": [{"box": box, "bad": bad, "seen": True}]}

        def seen(image):
            layers[(image.info.get(phases.PHASE_TAG) or {}).get("layer")] = finger_gone(image)

        self.assertFalse(finger_gone(base))
        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(scene_strokes, "flat_color", lose_a_finger):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, base.size, Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="lost-finger", say=said.append, on_preview=seen)
        self.assertEqual([True, False], lost, [s for s in said if "下塗り" in s])
        self.assertEqual([], [name for name, gone in layers.items() if gone and name in ("塗り", "細部", "影", "明暗", "ハイライト", "仕上げ")])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def flat_paint_hand(self, inherited):
        """元の絵の通りの形に塗れた手を、色の検品が崩れと読む絵を最後まで描く（B-780）。inherited は、同じ崩れが元の絵の手にもあるか。
        返すのは（色の絵の描き直しの数, アタリの後の描き直しの数, 結果, 知らせ）"""
        state = {"base": None, "calls": 0, "painted": 0}

        class Painter(Rec):
            def paint(self, *args, **kw):
                state["base"] = super().paint(*args, **kw)
                return state["base"]

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                state["calls"] += 1
                if said and any(s.startswith("「下塗り／") for s in said):
                    state["painted"] += 1
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                painted = any(s.startswith("下塗りを") for s in said) and not pt.line_like(image)
                source = state["base"] is not None and image.size == state["base"].size and image.tobytes() == state["base"].tobytes()
                return dict(HAND) if painted and (inherited or not source) else dict(CLEAN_HAND)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key=f"flat-hand-{inherited}", say=said.append)
        return state, got, said

    def test_hand_painted_in_the_shape_of_the_source_is_not_redrawn(self):
        """平らな塗りの手は、形が元の絵と同じでも検品の読みが揺れる。前は下塗りの上で 3 回ずつ描き直し、下塗りごと捨てて塗り直した
        （本物の模型の 3 枚で 14 回、262 歩が全部捨てられた）。見つけた崩れは、残った崩れとして数えたまま"""
        for inherited in (False, True):
            with self.subTest(inherited=inherited):
                state, _got, said = self.flat_paint_hand(inherited)
                hand = [s for s in said if "手" in s and not s.startswith("工程 ")]
                self.assertTrue([s for s in said if s.startswith("「下塗り／確かめる 手」") and "指" in s], hand)
                self.assertEqual(0, state["painted"], hand)
                self.assertFalse([s for s in said if "下塗りを採らず" in s], hand)
                self.assertEqual(1, len([s for s in said if s.startswith("下塗りを一つの面ずつ")]), hand)
                self.assertTrue([s for s in said if s.startswith("「下塗り」の検品: 残った崩れ") and "指" in s], hand)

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

    def blind_line_hand(self, base_bad, stubborn=0, bad=("指が 6 本",), mended=(), change=0.0, lighter=False):
        """線の手は読めず、土台の手は読める検品で最後まで描く。stubborn は、手が直るまでに空振りする色の絵の描き直しの数。
        bad は土台の手の指摘、mended は描き直した手に残る指摘。change は元の手と見比べた判定の答え（None なら、本物の検品に聞く）。
        lighter は、描き直すたびに指摘が 1 つずつ減り、アタリの描き直しが毎回採られる筋。
        返すのは（線の絵の手の描き直し, 色の絵の手の描き直し, 結果, 知らせ）"""
        state = {"fixed": not base_bad, "line": 0, "color": 0, "traced": [], "strengths": []}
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
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(blind if pt.line_like(image) else sound if state["fixed"]
                            else color_hand([*bad, *["爪が無い"] * (stubborn - state["color"])]) if lighter else broken)

            @staticmethod
            def hand_change(before, after, boxes):
                if change is None:
                    return phases.Checks.hand_change(before, after, boxes)
                return {"readable": True, "gains": [change] * len(boxes)}

        real_paths = trace_lines.paths

        def paths(*args, **kw):
            state["traced"].append(state["fixed"])   # 線をなぞった時に、元の絵の手が直っていたか
            return real_paths(*args, **kw)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(trace_lines, "paths", side_effect=paths):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key=f"blind-line-{base_bad}", say=said.append)
            files = sorted(f for f in Path(d).rglob("*.png") if "線画" in f.name and "layer" not in f.name and "確かめ" not in f.name)
            state["lines"] = [np.asarray(Image.open(f).convert("RGB")) for f in files]
        return state, got, said

    def test_line_hand_the_checker_cannot_read_is_kept_when_its_source_is_sound(self):
        """正しくなぞった線の手を、検品が線の絵を読めないだけで描き直さない（描けていた 5 本指の手を、描き直しが崩した）"""
        state, got, said = self.blind_line_hand(base_bad=False)
        self.assertEqual(0, state["line"] + state["color"], [s for s in said if "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "手" in str(f)], got.get("left"))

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

    def two_hands(self, mended_by):
        """両手が崩れた元の絵で、アタリまで描く。mended_by は、手ごとの、直るまでの描き直しの回数（None は直らない）。返すのは（描き直しの数, 知らせ）"""
        state = {"calls": 0}
        boxes = ((4, 30, 18, 46), (46, 30, 60, 46))

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                state["calls"] += 1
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
            pro_stop.draw(painter, "1girl, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks, prefer_quality=True, say=say)
        self.assertTrue([s for s in said if s.startswith("構図ラフ（種")], "アタリの線まで進まなかった")
        return state["calls"], said

    def test_hands_are_mended_together_and_the_stage_goes_on(self):
        """崩れた手が何本あっても 1 回にまとめて描き直し、直らない手があってもアタリの線へ進む（1 本ずつ 4 回試すと、アタリから進まなかった）"""
        self.assertEqual(self.two_hands((1, 1))[0], 1)
        self.assertEqual(self.two_hands((1, 3))[0], 3)
        calls, said = self.two_hands((None, None))
        self.assertEqual(calls, len(FIXES))
        self.assertTrue([s for s in said if "2 か所残りました" in s], [s for s in said if s.startswith("アタリ")])


if __name__ == "__main__":
    unittest.main()
