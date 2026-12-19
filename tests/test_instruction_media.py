"""頼みの言葉の読み違い（線画だけ・画材）と、指定した画材・赤ペンの直しが窓と中の絵の両方に届くことを確かめる。

- #404: 「白黒の猫」「black and white cat」は描く物の 1 つを言うだけで、絵全体の線画の指定ではない。着彩の工程へ進む
- #405: 描く物として出てくるペン・水彩のセットは、描く画材の指定ではない（工程の既定の画材を変えない）
- #422: 木炭・パステルの指定は、窓の筆だけでなく、検品する絵と工程の PNG に描く線も同じ画材で描く。アタリは色鉛筆のまま
- #423: Pro のアタリを赤ペンで直したら、成功と言う前に窓のアタリのレイヤー（色鉛筆の線）を囲みの中だけ引き直す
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

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_plan, phases, redpen_local  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402
from tests.test_phase_tools import Clean, Rec, run  # noqa: E402


class SubjectMonochromeTest(unittest.TestCase):
    def test_monochrome_subject_keeps_coloring(self):
        for prompt in ("白黒の猫を青い背景に描いて、赤い首輪に色を塗って",
                       "black and white cat on a blue background, red collar, red fill",
                       "白黒の猫"):
            with self.subTest(prompt=prompt):
                self.assertFalse(phases.wants_line_art(prompt))
                self.assertFalse(phases.wants_line_art(prompt, request=prompt))

    def test_whole_picture_monochrome_stays_line_art(self):
        for prompt in ("線画だけ", "白黒の絵", "モノクロで猫を描いて", "1girl, monochrome",
                       "black and white illustration of a cat", "白黒の猫、線画のみ"):
            with self.subTest(prompt=prompt):
                self.assertTrue(phases.wants_line_art(prompt))

    def test_monochrome_subject_plans_color_phases(self):
        got, _p, _s, _said = run("白黒の猫を青い背景に描いて、赤い首輪に色を塗って", prefer_quality=True, only_draw=True)
        names = [step["name"] for step in got["plan"]]
        self.assertIn("下塗り／描く", names)
        self.assertNotIn("線の仕上げ／描く", names)


class PropMediumTest(unittest.TestCase):
    def test_drawn_props_are_not_media(self):
        for prompt in ("a girl holding a pen", "a watercolor paint set on a table", "a girl with a pen",
                       "ペンを持つ少女", "水彩セットが机の上にある", "ペンギン"):
            with self.subTest(prompt=prompt):
                self.assertIsNone(phases.request_medium(prompt))
                self.assertIsNone(phases.request_tool_medium(prompt))

    def test_requested_media_still_win(self):
        for prompt, want in (("a pencil drawing of a girl", "pencil"), ("drawn with a pencil, a cat", "pencil"),
                             ("a cat, in watercolor", "watercolor"), ("watercolor landscape", "watercolor"),
                             ("pen and ink drawing of a cat", "pen"), ("鉛筆で描いた猫", "pencil"), ("水彩画の猫", "watercolor")):
            with self.subTest(prompt=prompt):
                self.assertEqual(phases.request_medium(prompt), want)

    def test_prop_and_medium_together(self):
        # 描く物のペンと、描き方の鉛筆の両方がある頼みは、描き方の鉛筆だけを指定に読む
        self.assertEqual(phases.request_medium("a girl holding a red pen, pencil sketch"), "pencil")
        self.assertEqual(phases.request_medium("ペンを持つ少女を鉛筆で描いて"), "pencil")


class AddedMediumDrawnInsideTest(unittest.TestCase):
    def test_line_phases_render_and_save_in_requested_medium(self):
        rendered = []
        orig = stroke_render.render

        def rec(strokes, size, *a, **k):
            out = orig(strokes, size, *a, **k)
            if out is not None:
                rendered.append(({s.get("tool") for s in strokes}, out.convert("RGB").tobytes()))
            return out

        shown, saved = [], {}
        with TemporaryDirectory() as d, mock.patch.object(stroke_render, "render", rec):
            got = phases.draw(Rec(), "木炭で猫を描いて", 7, (64, 96), Path(d) / "k", checks=Clean, prefer_quality=True, only_draw=True,
                              on_preview=lambda im: shown.append(im) if phases.PHASE_TAG in im.info else None)
            for r in got["phases"]:
                if r.get("image"):
                    with Image.open(r["image"]) as im:
                        saved[r["phase"]] = im.convert("RGB").tobytes()
        lines = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] in ("構図ラフ", "アタリ", "線画", "清書")]
        self.assertEqual({im.info[phases.PHASE_TAG]["layer"] for im in lines}, {"構図ラフ", "アタリ", "線画", "清書"})
        for im in lines:
            tag = im.info[phases.PHASE_TAG]
            # アタリは利用者の決めた画材の表どおり色鉛筆のまま（窓の筆も、ストロークも、中で描く絵も）
            want = "color_pencil" if tag["layer"] == "アタリ" else "charcoal"
            self.assertEqual(tag["tool"], want, tag["layer"])
            self.assertEqual({line["tool"] for line in tag["strokes"]}, {want}, tag["layer"])
            tools = [t for t, data in rendered if data == im.convert("RGB").tobytes()]
            self.assertTrue(tools, tag["layer"])   # 窓に渡した絵は、中で描いた絵そのもの
            self.assertEqual(tools[0], {want}, tag["layer"])
        for phase in ("構図ラフ", "線画", "清書"):
            with self.subTest(phase=phase):
                tools = [t for t, data in rendered if data == saved[phase]]
                self.assertEqual(tools[:1], [{"charcoal"}])   # 工程の PNG（検品した絵）も木炭の線


class AtariRedPenLayerTest(unittest.TestCase):
    def test_red_pen_on_atari_redraws_colored_pencil_inside_mask(self):
        orig_initial = phase_plan.Plan.initial.__func__

        def initial(cls, names, draws, *a, **k):
            # 戻る工程記録の無い差し戻しで、アタリに聞く工程が入った回（#423 の分岐）
            p = orig_initial(cls, names, draws, *a, **k)
            at = next(n for n, s in enumerate(p.steps) if s["phase"] == 2 and s["kind"] == "draw") + 1
            p.steps.insert(at, phase_plan.step("ask", 2, "アタリ", flaws=["崩れ"], why="戻るための工程記録がありません"))
            return p

        def repair(cur, marked, **k):
            out = cur.copy()
            ImageDraw.Draw(out).rectangle((10, 10, 30, 30), fill="black")
            return out, "ゴミ"

        events = []
        with TemporaryDirectory() as d:
            pen = Path(d) / "pen.png"
            mask = Image.new("L", (64, 96))
            ImageDraw.Draw(mask).rectangle((0, 0, 63, 40), fill=255)
            mask.save(pen)

            def on_preview(im):
                if phases.PHASE_TAG in im.info:
                    events.append(("show", im))

            with mock.patch.object(phase_plan.Plan, "initial", classmethod(initial)), \
                    mock.patch.object(redpen_local, "repair", repair):
                phases.draw(Rec(), "1girl, red scarf", 7, (64, 96), Path(d) / "k", say=lambda m: events.append(("say", m)),
                            checks=Clean, on_preview=on_preview, prefer_quality=True, only_draw=True,
                            ask=lambda i, name, flaws, choices: (phases.REDPEN, str(pen)))
        done = next(n for n, e in enumerate(events) if e[0] == "say" and "赤ペンで囲った中の「ゴミ」だけを直しました" in e[1])
        atari = [(n, e[1]) for n, e in enumerate(events) if e[0] == "show" and e[1].info[phases.PHASE_TAG]["layer"] == "アタリ"]
        self.assertEqual(len(atari), 2, "赤ペンの直しのあとにアタリのレイヤーを引き直していない")
        self.assertLess(atari[1][0], done)   # 成功と言う前にレイヤーへ移す
        before = atari[0][1].info[phases.PHASE_TAG]["strokes"]
        after = atari[1][1].info[phases.PHASE_TAG]["strokes"]
        inside = np.asarray(mask) > 0

        def touches(line):
            return any(inside[int(y), int(x)] for x, y, *_p in line["points"] if 0 <= int(x) < 64 and 0 <= int(y) < 96)

        self.assertEqual([s for s in after if not touches(s)], [s for s in before if not touches(s)])   # 囲みの外の線は前のまま
        self.assertNotEqual(after, before)


if __name__ == "__main__":
    unittest.main()
