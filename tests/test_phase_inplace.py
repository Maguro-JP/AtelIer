"""精度優先の直しは「その場で直し、丸ごと描き直さない」（atelier/ai/phases.py の apply_hand と手の表）を、偽の描き手と偽の検品で確かめる。

確かめる物:
- 白紙から描くのはラフ画の 1 回だけ。直しの関数の中に、白紙からの描き（base の無い paint）と絵全体の描き重ね（refine）が無い
- 1 回の直しは「進んだ・進まなかった・空振り」の 1 つにだけ数え、ほかの項目を悪くした直しは採らずに 1 回だけ数える
- 直しの数は「(初めの距離 ÷ 細かさ + 1) × 手の数」を超えずに必ず終わる（回数の上限を置かない）
- 直らない形の崩れはアタリで止まり、利用者が「進める」を選べば進む。手・足・顔はアタリで直さず、直らない手でもアタリで止まらない
- 囲みの中だけを描けない模型では、模型で描く直しも、絵全体を描き重ねて囲みを貼る直しもしない
- 思考の模型が答えた強さで、強さの段を上書きしない
- 検品の途中で止めても、検品 1 つ分のうちに止まる
- アタリで直した手は、下塗りの描き重ねに渡す土台に入っている
"""
import ast
import os
import random
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import thinker  # noqa: E402
from atelier.ai.engine import Stopped  # noqa: E402
from tests import test_finish_base as fb  # noqa: E402
from tests import test_phases as tp  # noqa: E402

PROMPT = "1girl, red scarf"


def run(painter, C, prompt=PROMPT, **kw):
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=C, say=said.append, **kw)
    return got, said


def run_heard(painter, C, prompt=PROMPT, **kw):
    """run と同じ。描き手の phase に今の工程（「線画／直す 手」など）を入れながら描く（工程ごとに模型の呼び方を見るため）"""
    said = []

    def say(m):
        if re.match(r"工程 \d+/\d+「", m):
            painter.phase = m.split("「", 1)[1].split("」", 1)[0]
        said.append(m)
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=C, say=say, **kw)
    return got, said


def mends(got, item=None):
    return [m for r in got["history"] for m in r.get("mends", []) if item is None or m.get("item") == item]


class SourceShapeTest(unittest.TestCase):
    """作りの形: 描くのは 1 回、直しは囲みの中だけ（AST で数える）"""

    def setUp(self):
        self.tree = ast.parse((ROOT / "atelier" / "ai" / "phases.py").read_text(encoding="utf-8"))
        self.funcs = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef):
                self.funcs.setdefault(node.name, node)

    def calls(self, node, attr):
        out = []
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == attr \
                    and isinstance(sub.func.value, ast.Name) and sub.func.value.id == "painter":
                out.append(sub)
        return out

    def test_scratch_paint_only_in_thumbs(self):
        """base の無い painter.paint（白紙からの描き）は d_thumbs の 1 か所だけ"""
        where = []
        for name, fn in self.funcs.items():
            for c in self.calls(fn, "paint"):
                if not any(k.arg == "base" for k in c.keywords):
                    where.append(name)
        draw = self.funcs["draw"]
        inner = {n.name for n in ast.walk(draw) if isinstance(n, ast.FunctionDef) and n is not draw}
        scratch = [w for w in where if w in inner]
        self.assertEqual(scratch, ["d_thumbs"], where)

    def test_no_refine_in_mending(self):
        """直しの関数の中に painter.refine（絵全体の描き重ね）が無い（前は構図の直しでアタリ全体を描き重ねていた）"""
        for name in ("atari_hand_step", "redraw_base", "seam_redraw", "fill_holes", "judge", "queue_fix", "mends_for",
                     "late_mends", "atari_mends", "commit_base", "set_state"):
            self.assertIn(name, self.funcs)
            self.assertEqual(self.calls(self.funcs[name], "refine"), [], name)
        removed = ("sound_base", "redraw_from_thumbs", "paint_base", "base_parts", "count_extras", "next_hand")
        for name in removed:
            self.assertNotIn(name, self.funcs)
        # ディテールの描き重ね（detail_pass）は描く工程の 1 回で、直しではない（ディテールを描き足す工程に戻した直しを残す）。
        # 呼ぶのはディテールの描く工程（d_detail）だけで、直しの関数からは呼ばない
        users = sorted(name for name, fn in self.funcs.items() if name != "detail_pass"
                       and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "detail_pass"
                               for n in ast.walk(fn)))
        self.assertIn("d_detail", users)
        self.assertEqual([u for u in users if u not in ("d_detail", "draw")], [], users)


class DistanceTest(unittest.TestCase):
    def test_heads_getting_closer_is_progress(self):
        """等身が 1.8 から 1.95 になる直しを「進んだ」と数える（前の重さは文の中の数で比べ、悪くなったと数えた）"""
        d0 = items.distance("等身", ["等身が外れている（1.8）"], {"heads": 1.8})
        d1 = items.distance("等身", ["等身が外れている（1.95）"], {"heads": 1.95})
        self.assertLessEqual(d1, d0 - items.fine("等身"))
        self.assertGreater(phases._severity(["等身が外れている（1.95）"]), phases._severity(["等身が外れている（1.8）"]))

    def test_extra_body_counts_as_people(self):
        """「体が多い」は人数の項目に入る（前は「ほかの崩れ」に入り、人数の直しにも数えにも入らなかった）"""
        self.assertEqual(items.item_of("体が多い（人 2 人、頼んだのは 1 人）"), "人数")

    def test_weight_has_a_distance(self):
        """画面の重さは、片寄りの量で比べる（前は文に数が無く、いつも 1 だった）"""
        far = items.distance("画面の重さ", ["画面の重さが片寄っている"], {"weight_x": 0.45})
        near = items.distance("画面の重さ", ["画面の重さが片寄っている"], {"weight_x": 0.38})
        self.assertLess(near, far)


class OthersWorseTest(unittest.TestCase):
    def test_mend_that_breaks_another_item_is_not_taken_and_counted_once(self):
        """手を直すたびに体の崩れが出る直しは採らず、1 回の直しを 1 回だけ数える。
        前は「ほかの項目が壊れた」と「崩れが増えた」の 2 か所で数え、手の表の半分で諦めていた。
        手は線画で直す（土台の囲みの中を描き直して線を抜き直す）ので、線画の体の検品（線の絵で測る）が、
        手の所の線が変わるたびに体の崩れを返す形にする。同じ囲み（広げる量）の手が同じ結果を 2 回返したら、その手は尽きたとみる。
        囲みを広げる手は別の直し方なので、表の数（LATE_HANDS）までは試す"""
        import numpy as np
        painter = fb.SeedPainter()
        C = fb.hand_checks(painter)
        first_line = {}

        def body(image, prompt, tags=None):
            if not pt.line_like(image):
                return {"readable": True, "bad": [], "avoid": []}
            a = np.asarray(image.convert("L").crop((8, 8, 33, 33)), dtype=int)
            ref = first_line.setdefault("line", a)
            return {"readable": True, "bad": ["腕が 3 本"] if np.abs(a - ref).max() > 0 else [], "avoid": []}
        C.body = staticmethod(body)
        got, said = run(painter, C)
        hand = mends(got, "手")
        self.assertTrue(hand)
        self.assertEqual({m["phase"] for m in hand}, {"線画"}, hand)
        self.assertLessEqual(len(hand), phases.LATE_HANDS, hand)   # 1 回の直しは 1 回だけ数え、表の数で必ず終わる
        reach = [m.get("grown") for m in hand]
        self.assertTrue(all(reach.count(r) <= 2 for r in reach), reach)   # 同じ囲みの手は、同じ結果が 2 回で尽きる
        self.assertTrue(all(m.get("result") == "進まなかった" for m in hand), hand)
        self.assertEqual(len([m for m in said if "が悪くなったので、直す前の絵に戻します" in m]), len(hand), said)
        self.assertEqual(got["edits"], [])   # 悪くした直しは土台に入れていない
        self.assertIsNone(got["asked"])


class AlwaysEndsTest(unittest.TestCase):
    def test_random_tools_end_within_the_bound(self):
        """偽の道具が「変わった・変わらない・門で落ちた・戻した」を種を決めた乱数で返しても、直しの数は
        (初めの距離 ÷ 細かさ + 1) × 手の数 を超えずに終わる"""
        for seed in range(6):
            rnd = random.Random(seed)
            painter = fb.SeedPainter()
            state = {"bad": 3}   # 手の崩れの数（距離）

            class C(tp.hand_only_checks(bad_times=0)):
                @staticmethod
                def hands(image, prompt):
                    if pt.line_like(image) or painter.first is None or image.size != painter.first.size:
                        return dict(tp.CLEAN_HAND)
                    n = state["bad"]
                    return {"readable": True, "bad": [f"手 {k + 1}: 指が 6 本" for k in range(n)],
                            "hands": [{"box": [10, 10, 30, 30], "bad": ["指が 6 本"], "seen": True}] * n, "feet": [], "faces": []}
            real = painter.redraw

            def redraw(prompt, seed_, image, mask, **kw):
                out = real(prompt, seed_, image, mask, **kw)
                r = rnd.random()
                if r < 0.3:
                    return image.copy()            # 変わらない（空振り）
                if r < 0.6 and state["bad"] > 0:
                    state["bad"] -= 1              # 進んだ
                return out                          # 変わったが進まなかった（戻される）
            painter.redraw = redraw
            got, _said = run(painter, C)
            bound = (3 / items.fine("手") + 1) * len(items.HANDS["手"]) * 3   # 枠ごとに 1 つずつ直すので、枠の数の分も見込む
            self.assertLessEqual(len(mends(got, "手")), bound, seed)


class AtariExitTest(unittest.TestCase):
    def test_stops_at_atari_and_goes_on_when_told(self):
        """直らない手は、アタリでは直さず止まらない（手・足・顔は線画から後で直す）。線画・ディテール・仕上げで手が尽きたら
        残った崩れとして次の工程へ進み、利用者に聞かずに色の工程まで進んで、未完成として出す"""
        painter = fb.SeedPainter()
        asked = []
        got, _said = run(painter, fb.hand_checks(painter, never=True), ask=lambda *a: (asked.append(a), phases.GO_ON)[1])
        self.assertEqual(asked, [])
        self.assertIsNone(got["asked"])
        self.assertTrue([r for r in got["history"] if r["phase"] == "下塗り"])
        self.assertFalse(got["complete"])
        self.assertTrue(any("指が 6 本" in f for f in got["left"]), got["left"])


class OffSubjectBoxTest(unittest.TestCase):
    def test_hand_box_off_the_subject_does_not_stop_at_atari(self):
        """検品の手の枠が主役の絵に全く重なっていない（背景の何も無い所を手と読んだ）ときは、誤検出とみて描かず、
        その崩れのためにアタリで止めない。黙って消さず、残った崩れとして最後に出す（完成にしない）"""
        class C(tp.hand_only_checks(bad_times=0)):
            @staticmethod
            def hands(image, prompt):
                return {"readable": True, "bad": ["手 1: 指が 6 本"], "feet": [], "faces": [],
                        "hands": [{"box": [0, 80, 8, 94], "bad": ["指が 6 本"], "seen": True}]}   # 左下の背景（人物の外）
        painter = fb.SeedPainter()
        got, said = run(painter, C)
        self.assertIsNone(got["asked"])
        self.assertFalse(painter.redraws)   # 背景に手を描かない
        self.assertTrue(any("誤検出" in m for m in said))
        self.assertTrue(any("指が 6 本" in f for f in got["left"]), got["left"])
        self.assertFalse(got["complete"])


class DraftFragmentTest(unittest.TestCase):
    def test_draft_fragment_is_erased_from_the_line_only(self):
        """下描き（直し終えたラフへの 1 回の描き重ね）が出した小さい欠片は、アタリの線だけから、その欠片の所だけを消す。
        土台（色の絵）は変えず、模型で描き直さない。前は欠片の手（erase_fragments）が無く、直す手が無いまま残っていた"""
        from PIL import Image, ImageDraw

        class P(tp.Painter):
            drafts = []   # 下描きの描き重ねに渡った言葉

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                out = image.convert("RGB").copy()
                # 下描きは、下描きの強さでの最初の描き重ね（線画のペンなぞりより前）。模型に渡すのは頼みの言葉だけなので、
                # 言葉に画材の語（rough など）は入らない。言葉ではなく順番で下描きを見分ける
                if strength in (phases.REFINE,) + phases.DRAFT_STRENGTHS and not self.drafts:
                    self.drafts.append(prompt)
                    ImageDraw.Draw(out).rectangle([70, 200, 83, 201], fill=(0, 0, 0))   # 体の近くの小さい欠片（下描きだけに出る）
                return out
        painter = P()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, PROMPT, 5, (256, 384), Path(d) / "k", checks=tp.hand_only_checks(bad_times=0), say=said.append)
            fixed = [m for m in mends(got, "下描きの欠片") if m.get("changed") and m.get("image")]
            self.assertTrue(fixed, mends(got))
            last = Image.open(fixed[-1]["image"]).convert("L")   # 欠片を消したあとのアタリの線
            last.load()
        edits = [e for e in got["edits"] if e["item"] == "下描きの欠片"]
        self.assertEqual([e["tool"] for e in edits], ["erase_fragments"], got["edits"])
        x0, y0, x1, y1 = edits[0]["box"]
        self.assertLessEqual((x1 - x0) * (y1 - y0), 16 * 4)   # 欠片の所だけ（広く消さない）
        self.assertFalse([x for x in painter.log if x[0] == "redraw"], painter.log)   # 模型で描き直さない
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1)
        self.assertGreater(min(last.getpixel((x, 200)) for x in range(70, 84)), 128)   # アタリの線から欠片が消えている
        self.assertEqual(painter.drafts, [PROMPT])   # 下描きに渡したのは頼みの言葉だけ
        self.assertTrue(got["complete"], got["left"])


class NoInpaintModelTest(unittest.TestCase):
    def test_model_without_inpaint_does_not_paste_a_whole_refine(self):
        """囲みの中だけを描けない模型（描き重ねはできる）では、模型の囲みの直しも、絵全体を描き重ねて囲みを貼る直しもしない。
        模型を使わない直しだけを使い、直せない崩れには「この模型では囲みの中だけを直せません」を 1 度だけ添える"""
        class P(fb.SeedPainter):
            abilities = (True, False)
            phase = ""

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", self.phase, strength))
                return image.copy()
        painter = P()
        got, said = run_heard(painter, fb.hand_checks(painter))
        self.assertFalse(painter.redraws)
        # 描き重ねは描く工程（下描き・線画・下塗りなど「／描く」の工程）だけ。直す工程での描き重ねは無い
        self.assertFalse([x for x in painter.log if x[0] == "refine" and "／描く" not in x[1]], painter.log)
        self.assertEqual(len([m for m in said if "この模型では囲みの中だけを直せません" in m]), 1, said)
        self.assertFalse(got["complete"])   # 囲みの中を直せない手は残った崩れ


class StrengthTableTest(unittest.TestCase):
    def test_thinker_strength_does_not_override_the_table(self):
        """思考の模型が答えた強さで、強さの段を上書きしない（一気に強く描くと崩れる）"""
        painter = fb.SeedPainter()
        painter.phase = ""
        strengths = []
        real = painter.redraw

        def redraw(prompt, seed, image, mask, **kw):
            if "／直す" in painter.phase:   # 直す工程の強さだけを見る（ディテールの描き込みは SHINE の弱さで描く）
                strengths.append(kw.get("strength"))
            return real(prompt, seed, image, mask, **kw)
        painter.redraw = redraw
        loud = {"area": "", "how": "redraw", "words": "detailed hand", "strength": 0.95, "source": "thinker", "dropped": [], "note": ""}
        with mock.patch.object(thinker, "complement", lambda *a, **k: dict(loud)):
            run_heard(painter, fb.hand_checks(painter, never=True))
        self.assertTrue(strengths)
        self.assertTrue(all(x in phases.FIXES for x in strengths), strengths)


class StopDuringChecksTest(unittest.TestCase):
    def test_stop_while_checking_stops_within_one_check(self):
        """検品の途中で止めても、次の検品を呼ぶ前に止まる（前は確かめる工程が終わるまで検品の模型を回し続けた）"""
        painter = fb.SeedPainter()
        C = fb.hand_checks(painter)
        calls = []
        real_pose = C.pose

        def pose(image):
            calls.append("pose")
            painter.stop = True
            return real_pose(image)

        def body(image, prompt, tags=None):
            calls.append("body")
            return {"readable": True, "bad": [], "avoid": []}
        C.pose = staticmethod(pose)
        C.body = staticmethod(body)
        with self.assertRaises(Stopped):
            run(painter, C)
        self.assertEqual(calls.count("pose"), 1)
        self.assertEqual(calls[-1], "pose")   # 止めたあと、ほかの検品を 1 つも呼んでいない


class FixReachesColorTest(unittest.TestCase):
    def test_fixed_hand_is_in_the_base_for_coloring(self):
        """アタリで直した手は、下塗りの描き重ねに渡す土台に入っている（線と色の形がそろう。前は色が直していない一発の絵から作られた）"""
        class P(fb.SeedPainter):
            def __init__(self):
                super().__init__()
                self.refined = []

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.refined.append((strength, image))
                return image.copy()
        painter = P()
        got, _said = run(painter, fb.hand_checks(painter))
        self.assertTrue([e for e in got["edits"] if e["item"] == "手"], got["edits"])
        under = [im for s_, im in painter.refined if s_ == phases.BASE_OVER]
        self.assertEqual(len(under), 1, [s_ for s_, _ in painter.refined])
        first = painter.first.convert("RGB").getpixel(fb.HAND_AT)
        self.assertNotEqual(under[0].convert("RGB").getpixel(fb.HAND_AT), first)


if __name__ == "__main__":
    unittest.main()
