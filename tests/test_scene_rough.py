import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phases
from atelier.bench.phase_bench import DrawChecks
from tests import pro_stop

PROMPT = "scenery, no humans, a red ball on green grass, blue sky, white clouds, sunny day, masterpiece, best quality"


class SceneRoughTest(unittest.TestCase):
    def test_scene_does_not_override_an_explicit_actor(self):
        self.assertEqual(phases.subject_kind(PROMPT), "object")
        self.assertEqual(phases.subject_kind("scenery, character"), "person")
        self.assertEqual(phases.subject_kind("scenery, dragon"), "face")

    def test_seed_41_builds_rough_atari_and_line_in_order(self):
        size = (240, 360)
        base = Image.new("RGB", size, "#408ace")
        draw = ImageDraw.Draw(base)
        draw.ellipse((12, 35, 132, 90), fill="#f8f6ed")
        draw.polygon([(0, 264), (125, 208), (239, 170), (239, 359), (0, 359)], fill="#549d36")
        draw.ellipse((90, 275, 133, 318), fill="#d22326")
        inputs = []
        events = []

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                inputs.append((prompt, seed, kwargs.get("base")))
                return base.copy()

            def refine(self, prompt, seed, image, **kwargs):
                inputs.append((prompt, seed, image.copy()))
                events.append("refine")
                return image.copy()

        # An ambiguous image was sent to the pose model in #93. A reported
        # pose must not override the user's explicit absence of people.
        points = {"left_eye": (122, 151), "right_eye": (114, 151),
                  "left_shoulder": (128, 171), "right_shoulder": (106, 171),
                  "left_hip": (126, 211), "right_hip": (109, 211)}
        shown_base = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                DrawChecks, "points", return_value={"readable": True, "points": points}) as pose:
            def preview(image):
                events.append(image.info[phases.PHASE_TAG]["phase"])

            got = phases.draw(Painter(), PROMPT, 41, size, Path(tmp), checks=DrawChecks,
                              only_draw=True, on_base=shown_base.append, on_preview=preview)
            self.assertLess(events.index("アタリ"), events.index("refine"))
            self.assertEqual(events.count("アタリ"), 1)
            first_model_edit = next(prompt for prompt, _, image in inputs if image is not None)
            rows = {row["phase"]: row for row in got["phases"]}
            self.assertIn(first_model_edit, rows["線画"]["words"])
            rough, atari = rows["構図ラフ"], rows["アタリ"]
            for row in (rough, atari):
                page = np.asarray(Image.open(row["image"]).convert("RGB"))
                self.assertGreater((page.min(axis=2) < 205).mean(), 0.009)
            self.assertEqual(rough["numbers"]["rough"]["frame"], "scene")
            self.assertEqual(atari["numbers"]["atari"]["strokes"]["frame"], "scene")
            self.assertTrue(atari["changed"])
            self.assertTrue(rows["線画"]["image"])
            pen_input = next(img for prompt, _, img in inputs if img is not None and prompt in rows["線画"]["words"])
            self.assertGreater((np.asarray(pen_input).min(axis=2) < 205).mean(), 0.009)
            # The ball center is a construction mark, never a pen contour.
            self.assertLess(Image.open(atari["image"]).convert("L").crop((108, 293, 115, 301)).getextrema()[0], 235)
            self.assertGreater(pen_input.convert("L").crop((108, 293, 115, 301)).getextrema()[0], 245)
            pose.assert_not_called()
        self.assertEqual([entry[:2] for entry in inputs if entry[2] is None], [(PROMPT, 41)])
        self.assertEqual(shown_base[0].tobytes(), base.tobytes())

    def test_pro_scene_publishes_the_pen_and_cleanup_strokes_without_model_inking(self):
        size = (240, 260)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.polygon([(0, 180), (239, 105), (239, 259), (0, 259)], fill="#5e9e47")
        draw.ellipse((129, 212, 159, 242), fill="#bf362c")
        draw.rectangle((16, 202, 92, 214), fill="#28532e")
        seen, refined = {}, []

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

            def refine(self, prompt, seed, image, **kwargs):
                refined.append(prompt)
                return base.copy()

        def preview(image):
            tag = image.info[phases.PHASE_TAG]
            seen.setdefault(tag["phase"], tag)

        from atelier.paint import stroke_render

        render = stroke_render.render
        compare = phases.diff

        def mark_pen(strokes, *args, **kwargs):
            image = render(strokes, *args, **kwargs)
            if strokes and strokes[0]["tool"] == "pen":
                image.info["sparse_pen"] = True
            return image

        def measure_difference(before, after, *args, **kwargs):
            measured = compare(before, after, *args, **kwargs)
            if after is not None and after.info.get("sparse_pen"):
                measured["mean"] = 0.0
            return measured

        with tempfile.TemporaryDirectory() as tmp, patch.object(stroke_render, "render", side_effect=mark_pen), \
             patch.object(phases, "diff", side_effect=measure_difference):
            result = phases.draw(Painter(), PROMPT, 41, size, Path(tmp), checks=DrawChecks,
                        only_draw=True, prefer_quality=True, on_preview=preview)
            pen = next(row for row in result["phases"] if row["phase"] == "線画")
            self.assertTrue(pen["changed"])
            self.assertTrue(Path(pen["image"]).is_file())
            self.assertTrue((Path(tmp) / "layer-04-線画.png").is_file())
        self.assertFalse(any("monochrome" in prompt for prompt in refined))
        # 清書は外の輪郭を G ペン、細部と髪の流れを細いペン（pen）で描き分ける（decisions.md 2026-12-13、scene_strokes.FINE_TIERS）
        for phase, tools, main in (("線画", {"pen"}, "pen"), ("清書", {"gpen", "pen"}, "gpen")):
            self.assertTrue(seen[phase]["draw_on_layer"])
            self.assertTrue(seen[phase]["strokes"])
            used = {stroke["tool"] for stroke in seen[phase]["strokes"]}
            self.assertLessEqual(used, tools)
            self.assertIn(main, used)
            self.assertTrue(any(stroke["what"] == "形の補足" for stroke in seen[phase]["strokes"]))

    def test_room_line_art_draws_every_object_in_the_picture(self):
        """部屋の線画に、引き出し・本・額・同じ木の明るい面と暗い面の角まで、元の絵にある物の輪郭が引かれること（B-543）。
        大きな色の塊の境目だけをなぞると、物の輪郭のほとんどが線画に無かった。元の絵に縁の無い所には引かない"""
        from scipy.ndimage import distance_transform_edt

        size = (360, 360)
        base = Image.new("RGB", size, "#d8c4a4")
        draw = ImageDraw.Draw(base)
        edges = Image.new("L", size, 0)
        mark = ImageDraw.Draw(edges)
        boxes = [((0, 270, 359, 359), "#8d7458"),                             # 床
                 ((30, 180, 150, 300), "#a07a50"), ((150, 180, 190, 300), "#7f6140"),   # 棚の正面と、同じ木の暗い側面
                 ((40, 192, 140, 220), "#ab855a"), ((40, 230, 140, 258), "#ab855a"),    # 引き出し
                 ((52, 150, 64, 180), "#5a7f9c"), ((64, 144, 74, 180), "#a8483c"),      # 棚の上の本
                 ((40, 40, 90, 100), "#5b5148"), ((48, 48, 82, 92), "#c9d6d2"),         # 額
                 ((220, 60, 330, 160), "#efe9dc"), ((228, 68, 272, 152), "#4a5f86"), ((280, 68, 322, 152), "#4a5f86")]   # 窓
        for box, color in boxes:
            draw.rectangle(box, fill=color)
            mark.rectangle(box, outline=255)
        mark.rectangle((30, 270, 190, 270), fill=0)   # 棚に隠れた床の境

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

            def refine(self, prompt, seed, image, **kwargs):
                return base.copy()

        with tempfile.TemporaryDirectory() as tmp:
            result = phases.draw(Painter(), "no humans, room, indoors, 影なし", 41, size, Path(tmp), checks=DrawChecks,
                                 only_draw=True, prefer_quality=True)
            pen = next(row for row in result["phases"] if row["phase"] == "線画")
            ink = np.asarray(Image.open(pen["image"]).convert("L").resize(size)) < 160
        border = np.zeros(size, bool)
        border[3:-3, 3:-3] = True   # 絵の端は輪郭ではない
        true = (np.asarray(edges) > 0) & border
        self.assertGreater((distance_transform_edt(~ink)[true] <= 2).mean(), 0.9)
        self.assertLess((distance_transform_edt(~true)[ink & border] > 4).mean(), 0.05)

    def test_room_line_art_closes_a_dim_corner(self):
        """寝台の台の下の角のように、縁が角の近くで弱くなる所でも線画と清書の輪郭がつながること（B-550）。
        色の境のしきい値は絵全体で 1 つなので、弱い所で輪郭が途切れた"""
        from scipy.ndimage import distance_transform_edt

        size = (512, 512)
        yy, xx = np.mgrid[0:512, 0:512].astype(np.float32)
        picture = np.full((512, 512, 3), (150, 126, 116), np.float32)      # 床
        # 台: 左の辺（x=120）と下の辺（y=400）が出会う角へ近づくほど、床との色の差が小さくなる
        fade = np.clip(np.hypot(xx - 120, yy - 400) / 110, 0.13, 1.0)[..., None]
        base = (xx >= 120) & (xx < 420) & (yy >= 90) & (yy < 400)
        picture[base] += (np.array((-60, -58, -50), np.float32) * fade)[base]
        cloth = (xx >= 150) & (xx < 390) & (yy >= 110) & (yy < 340)
        picture[cloth] = (176, 138, 120)
        base_image = Image.fromarray(picture.clip(0, 255).astype(np.uint8))

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base_image.copy()

            def refine(self, prompt, seed, image, **kwargs):
                return base_image.copy()

        with tempfile.TemporaryDirectory() as tmp:
            result = phases.draw(Painter(), "no humans, room, indoors, 影なし", 41, size, Path(tmp), checks=DrawChecks,
                                 only_draw=True, prefer_quality=True)
            for phase in ("線画", "清書"):
                row = next(row for row in result["phases"] if row["phase"] == phase)
                ink = np.asarray(Image.open(row["image"]).convert("L").resize(size)) < 160
                near = distance_transform_edt(~ink) <= 4
                with self.subTest(phase=phase):
                    self.assertGreater(np.r_[near[300:397, 120], near[400, 123:240]].mean(), 0.97)   # 角の両側の辺

    def test_real_scenes_keep_object_lines_and_do_not_join_different_objects(self):
        """本物の部屋と広間の絵で、淡い物の線（戸棚の板の下の辺、壁の絵の地平線）が線画と清書に残り、切れた線の端が
        別の物の縁へ乗り移らないこと（B-550）。日だまりを外す処理は明るい板と空まで光と読んで辺を消し、縁の強さだけを
        たどるつなぎは、窓の先を奥のアーチへ、シャンデリアの腕を遠近の線へ、壁飾りを板の継ぎ目へつないだ"""
        from scipy.ndimage import distance_transform_edt

        root = Path(__file__).resolve().parent
        rooms = root / "fixtures" / "room-lines"
        hall = root.parent / "library/feedback/kakou/2026-10-31/perspective/perspective-hall-s0.jpg"
        # 絵、残る物の線、別の物の間に引かない道（元の絵の画素）
        scenes = (
            (rooms / "library.jpg", {"戸棚の板の下の辺": ((594, 184), (640, 196))}, {}),
            (rooms / "bedroom.jpg", {"壁の絵の地平線": ((480, 261), (503, 257), (526, 251))},
             {"壁飾りから板の継ぎ目": ((502, 162), (495, 158), (494, 146), (493, 120))}),
            (hall, {}, {"窓の先から奥のアーチ": ((371, 21), (366, 25), (364, 31), (366, 36)),
                        "シャンデリアの腕から遠近の線": ((460, 148), (466, 151), (473, 151))}),
        )
        for path, kept, apart in scenes:
            picture = Image.open(path).convert("RGB")

            class Painter:
                def paint(self, prompt, seed, picture=picture, **kwargs):
                    return picture.copy()

                def refine(self, prompt, seed, image, picture=picture, **kwargs):
                    return picture.copy()

            with tempfile.TemporaryDirectory() as tmp:
                result = phases.draw(Painter(), "no humans, room, indoors", 7, picture.size, Path(tmp), checks=DrawChecks,
                                     only_draw=True, prefer_quality=True)
                for phase in ("線画", "清書"):
                    row = next(row for row in result["phases"] if row["phase"] == phase)
                    ink = np.asarray(Image.open(row["image"]).convert("L").resize(picture.size)) < 170
                    away = distance_transform_edt(~ink)

                    def drawn(points, within, away=away):
                        at = np.concatenate([np.linspace(a, b, 40) for a, b in zip(points, points[1:])]).round().astype(int)
                        return float((away[at[:, 1], at[:, 0]] <= within).mean())

                    for name, points in kept.items():
                        with self.subTest(phase=phase, kept=name):
                            self.assertGreater(drawn(points, 2), 0.9)
                    for name, points in apart.items():
                        with self.subTest(phase=phase, apart=name):
                            self.assertLess(drawn(points, 1), 0.6)   # つながっていれば 1.0。間を横切る斜線（調子）の分だけ許す

    def test_scene_cleanup_uses_the_edited_pen_layer(self):
        from atelier.ai import figure_ink

        size = (192, 224)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.polygon([(0, 155), (191, 95), (191, 223), (0, 223)], fill="#5e9e47")
        draw.ellipse((90, 176, 119, 205), fill="#bf362c")

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

        edits = []

        def adjust(_i, name, image, _row):
            if name == "線画":
                ImageDraw.Draw(image).line((90, 12, 90, 43), fill="black", width=3)
                edits.append(image.tobytes())

        with tempfile.TemporaryDirectory() as tmp, patch.object(
                figure_ink, "paths", wraps=figure_ink.paths) as measured:
            result = pro_stop.draw(Painter(), PROMPT, 41, size, Path(tmp), checks=DrawChecks,
                                 confirm=adjust, prefer_quality=True)
            clean = next(row for row in result["phases"] if row["phase"] == "清書")
            with Image.open(clean["image"]) as image:
                self.assertLess(image.convert("L").crop((87, 19, 94, 36)).getextrema()[0], 180)
        self.assertTrue(edits)
        self.assertTrue(any(a.args[1].tobytes() == edits[0] for a in measured.call_args_list))

    def test_full_size_landscape_keeps_a_narrow_color_boundary(self):
        from atelier.ai import scene_strokes

        ground = (78, 120, 83)
        trail = (145, 170, 112)
        reference = Image.new("RGB", (768, 1152), ground)
        ImageDraw.Draw(reference).line((100, 100, 660, 100), fill=trail)
        painting, _ = scene_strokes.flat_color(reference, reference.size, stop=lambda: None)

        self.assertGreaterEqual(painting.getpixel((300, 100))[0] - ground[0], 0.9 * (trail[0] - ground[0]))
        self.assertEqual(painting.getpixel((300, 103)), ground)

    def test_final_portrait_retry_does_not_average_one_pixel_ink_boundaries(self):
        from PIL import Image
        from atelier.ai import scene_strokes
        from skimage import segmentation
        import numpy as np

        size = (432, 1152)
        reference = Image.new("RGB", size, (202, 155, 125))
        ImageDraw.Draw(reference).line((12, 100, 419, 100), fill=(91, 56, 45))
        ink = Image.new("L", size, 255)
        ImageDraw.Draw(ink).line((12, 100, 419, 100), fill=0)

        def segments(rgb, **_):
            self.assertEqual(rgb.shape[:2], (size[1], size[0]))
            return (rgb[..., 0] < 150).astype(np.int32)

        with patch.object(segmentation, "felzenszwalb", side_effect=segments), patch.object(
                scene_strokes, "_chromatic_regions", return_value=[]):
            paint, _ = scene_strokes.flat_color(reference, size, stop=lambda: None,
                                                figure=True, protect_edges=True, ink_guide=ink)
        self.assertEqual(paint.getpixel((200, 100)), (91, 56, 45))
        self.assertEqual(paint.getpixel((200, 101)), (202, 155, 125))

    def test_focal_outline_keeps_two_pigments_inside_it(self):
        import numpy as np
        from skimage import segmentation
        from atelier.ai import scene_strokes

        reference = Image.new("RGB", (96, 96), "#37618a")
        draw = ImageDraw.Draw(reference)
        draw.rectangle((24, 30, 47, 65), fill=(220, 65, 64))
        draw.rectangle((48, 30, 71, 65), fill=(123, 35, 34))
        labels = np.zeros((96, 96), dtype=int)
        labels[:, 48:] = 1
        mask = np.zeros_like(labels, dtype=bool)
        mask[30:66, 24:72] = True
        with patch.object(segmentation, "felzenszwalb", return_value=labels), patch.object(
                scene_strokes, "_chromatic_regions", return_value=[(50, int(mask.sum()), mask, (24, 30, 71, 65))]):
            for options in ({}, {"figure": True, "protect_edges": True}):
                with self.subTest(options=options):
                    paint, _ = scene_strokes.flat_color(reference, reference.size, stop=lambda: None, **options)
                    self.assertEqual(paint.getpixel((36, 48)), (220, 65, 64))
                    self.assertEqual(paint.getpixel((60, 48)), (123, 35, 34))
                    self.assertEqual(paint.getpixel((10, 48)), (55, 97, 138))

    def test_highlight_stays_on_a_bright_ring_off_its_dark_center(self):
        from atelier.ai import scene_strokes
        from atelier.paint import stroke_render

        painting = Image.new("RGB", (96, 96), "#333333")
        reference = painting.copy()
        draw = ImageDraw.Draw(reference)
        draw.ellipse((39, 39, 57, 57), outline="white", width=3)
        strokes = scene_strokes.highlights(reference, painting, [(7, 7, 88, 88)])
        self.assertEqual(len(strokes), 1)
        for x, y, _ in strokes[0]["points"]:
            self.assertEqual(reference.getpixel((round(x), round(y))), (255, 255, 255))
        result = stroke_render.render(strokes, painting.size, paper=painting)
        self.assertEqual(result.getpixel((48, 48)), (51, 51, 51))
        self.assertNotEqual(result.tobytes(), painting.tobytes())

    def test_pro_scene_applies_base_colors_without_regenerating_the_image(self):
        size = (240, 260)
        sky, ground, ball = "#3690cd", "#5e9e47", "#bf362c"
        reference = Image.new("RGB", size, sky)
        draw = ImageDraw.Draw(reference)
        draw.polygon([(0, 180), (239, 105), (239, 259), (0, 259)], fill=ground)
        draw.ellipse((129, 212, 159, 242), fill=ball)
        draw.ellipse((143, 217, 146, 220), fill="white")
        operations = []
        phase = ""
        displayed = {}

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                operations.append(("paint", phase))
                return reference.copy()

            def refine(self, prompt, seed, image, **kwargs):
                operations.append(("refine", phase))
                return image.copy()

        def status(message):
            nonlocal phase
            if message.startswith("工程 "):
                phase = message

        def preview(image):
            tag = image.info[phases.PHASE_TAG]
            displayed[tag["phase"]] = (image.copy(), tag)

        with tempfile.TemporaryDirectory() as tmp:
            result = phases.draw(Painter(), PROMPT, 41, size, Path(tmp), checks=DrawChecks,
                                 only_draw=True, prefer_quality=True, say=status, on_preview=preview)
            base_phase = next(row for row in result["phases"] if row["phase"] == "下塗り")
            self.assertGreaterEqual(base_phase["numbers"]["color_regions"], 3)
            with Image.open(Path(tmp) / "layer-05-下塗り.png") as painted:
                from PIL import ImageColor
                self.assertEqual(painted.getpixel((40, 40)), ImageColor.getrgb(sky))
                self.assertEqual(painted.getpixel((224, 236)), ImageColor.getrgb(ground))
                self.assertEqual(painted.getpixel((144, 218)), ImageColor.getrgb(ball))
        self.assertFalse(any(any(name in step for name in ("下塗り", "ハイライト", "「細部")) for _, step in operations), operations)   # 細部は工程の名前で見る（構図ラフの説明に「細部は描き込まない」がある）
        self.assertIn("ハイライト", list(displayed), result["gate"])
        highlight, tag = displayed["ハイライト"]
        under = displayed["下塗り"][0]
        self.assertGreater(highlight.convert("L").getpixel((144, 218)),
                           under.convert("L").getpixel((144, 218)) + 20)
        self.assertEqual({stroke["tool"] for stroke in tag["strokes"]}, {"brush"})
        self.assertLess(list(displayed).index("下塗り"), list(displayed).index("ハイライト"))

    def test_pro_auto_repairs_use_fill_and_keep_unresolved_composition_visible(self):
        from atelier.ai import phase_tools as pt, scene_strokes

        size = (192, 224)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.rectangle((0, 108, 191, 223), fill="#5e9e47")
        draw.ellipse((90, 176, 119, 205), fill="#bf362c")
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).rectangle((75, 143, 103, 162), fill=255)
        incomplete = base.copy()
        incomplete.paste("white", mask=mask)
        model_calls = []

        class Checks(DrawChecks):
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": ["red ball"]}

        class Painter:
            abilities = False, True

            def paint(self, prompt, seed, **kwargs):
                model_calls.append("paint")
                return base.copy()

            def refine(self, prompt, seed, image, **kwargs):
                model_calls.append("refine")
                return image.copy()

            def redraw(self, prompt, seed, image, mask, **kwargs):
                model_calls.append("redraw")
                return image.copy()

        def coverage(image, reference=None):
            return (mask, 0.2) if image.getpixel((89, 151)) == (255, 255, 255) else (None, 0.0)

        with tempfile.TemporaryDirectory() as tmp, patch.object(
                scene_strokes, "flat_color", return_value=(incomplete, 3)), patch.object(
                pt, "coverage_mask", side_effect=coverage):
            result = pro_stop.draw(Painter(), PROMPT, 5, size, Path(tmp), checks=Checks,
                                 prefer_quality=True, thinker_model=None)
        self.assertEqual(model_calls, ["paint"])
        self.assertTrue(any("描かれていない: red ball" in item for item in result["left"]))
        repairs = [m for row in result["phases"] for m in row["mends"] if m["item"] == "塗り残し"]
        self.assertTrue(any(m["mend"] == "塗り残しを埋める" and m["changed"] for m in repairs), repairs)
        self.assertFalse(result["complete"])

    def test_landscape_finish_does_not_darken_the_whole_image(self):
        from atelier.ai import phase_tools as pt
        from atelier.bench.phase_bench import CleanChecks

        size = (192, 224)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.rectangle((0, 108, 191, 223), fill="#5e9e47")
        draw.ellipse((90, 176, 119, 205), fill="#bf362c")

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

        with tempfile.TemporaryDirectory() as tmp, patch.object(
                pt, "shrink_view", return_value={"readable": True, "contrast": 3.1}), patch.object(
                pt, "prominence_fix", wraps=pt.prominence_fix) as darken:
            result = pro_stop.draw(Painter(), PROMPT, 5, size, Path(tmp), checks=CleanChecks,
                                 prefer_quality=True, thinker_model=None)
        darken.assert_not_called()
        self.assertTrue(any("縮めると主役が目立たない" in item for item in result["left"]))
        self.assertFalse(result["complete"])

    def test_finish_keeps_unresolved_perspective_without_model_redraw(self):
        from atelier.ai import phase_tools as pt

        size = (192, 224)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.polygon([(0, 175), (191, 95), (191, 223), (0, 223)], fill="#5e9e47")
        draw.ellipse((90, 176, 119, 205), fill="#bf362c")
        stage = ""
        model_repairs = []

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

            def refine(self, prompt, seed, image, **kwargs):
                model_repairs.append(stage)
                return image.copy()

            def redraw(self, prompt, seed, image, mask, **kwargs):
                model_repairs.append(stage)
                return image.copy()

        def status(message):
            nonlocal stage
            if message.startswith("工程 "):
                stage = message

        bad_perspective = {"readable": True, "angle": 2.0, "box": (25, 45, 80, 88)}
        with tempfile.TemporaryDirectory() as tmp, patch.object(pt, "vanishing", return_value=bad_perspective):
            result = pro_stop.draw(Painter(), PROMPT, 5, size, Path(tmp), checks=DrawChecks,
                                 thinker_model=None, prefer_quality=True, say=status)
        finish = next(row for row in result["phases"] if row["phase"] == "仕上げ")
        repairs = [row for row in finish["mends"] if row["item"] == "遠近の収束"]
        self.assertEqual([row["mend"] for row in repairs], ["遠近の線を戻す"])
        self.assertFalse(repairs[0]["changed"])
        self.assertFalse(any("仕上げ" in step for step in model_repairs))
        self.assertTrue(any("遠近の収束" in str(item) for item in result["left"]))
        self.assertFalse(result["complete"])

    def test_detail_keeps_the_clean_prefix_when_later_marks_add_specks(self):
        from atelier.ai import phase_tools as pt, scene_strokes

        size = (192, 224)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.polygon([(0, 177), (191, 95), (191, 223), (0, 223)], fill="#5e9e47")
        draw.ellipse((90, 176, 119, 205), fill="#bf362c")
        marks = [
            {"tool": "brush", "color": (239, 210, 70), "width": 9.0, "what": "細部",
             "points": [(40, y, 1.0), (60, y, 1.0)]} for y in (45, 80)
        ]

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

        def specks(_before, after):
            return phases.SPECKS_MOST + 1 if after.getpixel((50, 80))[0] > 140 else 0

        with tempfile.TemporaryDirectory() as tmp, patch.object(scene_strokes, "detail_strokes", return_value=marks), \
             patch.object(pt, "new_specks", side_effect=specks):
            got = pro_stop.draw(Painter(), PROMPT, 5, size, Path(tmp), checks=DrawChecks,
                              thinker_model=None, prefer_quality=True)
            detail = next(row for row in got["phases"] if row["phase"] == "細部")
            self.assertEqual(detail["numbers"]["detail_strokes"], 1)
            with Image.open(detail["image"]) as image:
                self.assertGreater(image.getpixel((50, 45))[0], 140)
                self.assertLess(image.getpixel((50, 80))[0], 140)

    def test_finish_restores_only_the_box_when_the_previous_painted_state_passes(self):
        from atelier.ai import phase_tools as pt, scene_strokes

        size = (192, 224)
        base = Image.new("RGB", size, "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.polygon([(0, 175), (191, 95), (191, 223), (0, 223)], fill="#5e9e47")
        draw.ellipse((90, 176, 119, 205), fill="#bf362c")
        stroke = {"tool": "brush", "color": (255, 230, 90), "width": 12.0, "what": "細部",
                  "points": [(40, 55, 1.0), (60, 55, 1.0)]}

        class Painter:
            def paint(self, prompt, seed, **kwargs):
                return base.copy()

        def measure(image):
            red = image.convert("RGB").getpixel((50, 55))[0]
            angle = 2.0 if red > 140 else 35.0
            return {"readable": True, "angle": angle, "box": (32, 46, 68, 64)}

        with tempfile.TemporaryDirectory() as tmp, patch.object(pt, "vanishing", side_effect=measure), \
             patch.object(pt, "shrink_view", return_value={"readable": True, "contrast": 20.0}), \
             patch.object(scene_strokes, "highlights", return_value=[stroke]):
            # 崩れる筆は、仕上げの直前に描く工程（ハイライト）で入れる。#453 で細部は影の前へ移り、細部の筆は影が手本の色で
            # 塗り直すので、仕上げの入り口に残らない
            result = pro_stop.draw(Painter(), PROMPT, 5, size, Path(tmp), checks=DrawChecks,
                                 thinker_model=None, prefer_quality=True)
            finish = next(row for row in result["phases"] if row["phase"] == "仕上げ")
            repairs = [row for row in finish["mends"] if row["item"] == "遠近の収束" and row["changed"]]
            self.assertEqual(len(repairs), 1, finish["mends"])
            self.assertEqual(repairs[0]["outside"], 0.0)
            with Image.open(repairs[0]["image"]) as restored:
                self.assertGreaterEqual(measure(restored)["angle"], pt.VANISH_ANGLE_LEAST)

    def test_scene_detail_draws_a_coherent_mark_without_copying_specks(self):
        from atelier.ai import scene_strokes
        from atelier.paint import stroke_render

        for mark in ((20, 144, 110), (98, 168, 78)):
            with self.subTest(mark=mark):
                painting = Image.new("RGB", (160, 160), (70, 140, 50))
                reference = painting.copy()
                draw = ImageDraw.Draw(reference)
                draw.line((74, 74, 89, 84), fill=mark, width=3)
                for xy in ((112, 41), (126, 62), (111, 110)):
                    draw.point(xy, fill=mark)
                strokes = scene_strokes.detail_strokes(reference, painting)
                self.assertEqual(len(strokes), 1)
                self.assertEqual(strokes[0]["tool"], "brush")
                result = stroke_render.render(strokes, painting.size, paper=painting)
                self.assertNotEqual(result.crop((72, 72, 92, 87)).tobytes(), painting.crop((72, 72, 92, 87)).tobytes())
                self.assertEqual(result.crop((100, 32, 140, 120)).tobytes(), painting.crop((100, 32, 140, 120)).tobytes())

    def test_compact_subject_keeps_its_outline_across_light_and_dark_faces(self):
        from atelier.ai import scene_strokes

        for box, light, dark, shape in (
            ((36, 173, 66, 205), "#ff5350", "#631719", "ellipse"),
            ((154, 202, 181, 231), "#ae54e5", "#491769", "rectangle"),
            ((82, 223, 115, 251), "#ffb42b", "#6c4611", "ellipse"),
        ):
            with self.subTest(box=box, shape=shape):
                base = Image.new("RGB", (240, 280), "#3b92cf")
                ground = ImageDraw.Draw(base)
                ground.rectangle((0, 129, 239, 279), fill="#5e9e47")
                ground.ellipse((20, 31, 85, 56), fill="#ecebf2")
                mask = Image.new("L", base.size)
                getattr(ImageDraw.Draw(mask), shape)(box, fill=255)
                pigment = Image.new("RGB", base.size, dark)
                ImageDraw.Draw(pigment).rectangle((box[0], box[1], (box[0] + box[2]) // 2, box[3]), fill=light)
                base.paste(pigment, mask=mask)

                paths, masses, ground_count = scene_strokes.composition(base)
                def matches_box(bounds):
                    return max(abs(actual - expected) for actual, expected in zip(bounds, box)) <= 3

                def subject_outline(path):
                    xs, ys = zip(*(point[:2] for point in path))
                    return path[0][:2] == path[-1][:2] and matches_box((min(xs), min(ys), max(xs), max(ys)))

                self.assertTrue(any(matches_box(mass) for mass in masses), masses)
                self.assertTrue(any(subject_outline(path) for path in paths))
                guides, horizon = scene_strokes.guides(base, paths, masses, ground_count)
                self.assertTrue(any(subject_outline(stroke["points"]) for stroke in guides))
                self.assertTrue(horizon["readable"])
                self.assertAlmostEqual(horizon["row"], 129, delta=4)


    def test_pen_finishes_each_contour_and_starts_at_its_top(self):
        from atelier.ai import scene_strokes

        paper = Image.new("RGB", (180, 150), "white")
        paths = [
            [(52, 130), (44, 91), (66, 53), (54, 17)],
            [(158, 39), (113, 35), (76, 38)],
            [(123, 118), (109, 103), (123, 87), (139, 103), (123, 118)],
        ]
        for tool in ("pen", "gpen"):
            with self.subTest(tool=tool):
                strokes = scene_strokes.ink(paper, paths, tool, major_count=2)
                self.assertEqual(len(strokes), len(paths))
                vertical, horizontal, loop = [stroke["points"] for stroke in strokes]
                self.assertAlmostEqual(vertical[0][1], 17)
                self.assertAlmostEqual(vertical[-1][1], 130)
                self.assertAlmostEqual(horizontal[0][0], 76)
                self.assertAlmostEqual(horizontal[-1][0], 158)
                self.assertEqual(loop[0][:2], loop[-1][:2])
                self.assertAlmostEqual(loop[0][1], min(p[1] for p in loop))

                from PySide6.QtGui import QImage
                from atelier.paint.stroke_render import Replay

                canvas = QImage(*paper.size, QImage.Format_ARGB32_Premultiplied)
                canvas.fill(0)
                replay = Replay(strokes, paper.size, canvas, 1.0, transparent=True)
                movements = []
                current = []
                while True:
                    try:
                        _, tip = replay.frame()
                    except StopIteration:
                        break
                    if tip is not None:
                        current.append(tip)
                    elif current:
                        movements.append(current)
                        current = []
                self.assertEqual(len(movements), len(strokes))
                self.assertLess(movements[0][0][1], 30)
                self.assertGreater(movements[0][-1][1], 120)
                self.assertLess(movements[1][0][1], 45)


    def test_foreground_shape_interrupts_a_background_edge(self):
        from atelier.ai import scene_strokes

        base = Image.new("RGB", (240, 260), "#3690cd")
        draw = ImageDraw.Draw(base)
        draw.rectangle((0, 130, 239, 259), fill="#5e9e47")
        draw.ellipse((102, 112, 138, 148), fill="#bf362c")
        paths, _, ground_count = scene_strokes.composition(base, detail=True)
        self.assertGreaterEqual(ground_count, 2)
        for path in paths[:ground_count]:
            lo, hi = min(x for x, _ in path), max(x for x, _ in path)
            self.assertTrue(hi < 107 or lo > 133)

    def test_large_sloping_plane_precedes_small_edges_and_sets_a_measured_guide(self):
        from atelier.ai import scene_strokes

        for left, right in ((180, 105), (112, 184)):
            with self.subTest(left=left, right=right):
                base = Image.new("RGB", (240, 260), "#3690cd")
                draw = ImageDraw.Draw(base)
                draw.ellipse((22, 27, 177, 74), fill="#eeedf2")
                draw.polygon([(0, left), (239, right), (239, 259), (0, 259)], fill="#5e9e47")
                for x in range(3, 236, 14):
                    draw.rectangle((x, 190, x + 6, 202), fill="#375e28")
                draw.ellipse((129, 212, 159, 242), fill="#bf362c")
                paths, masses, ground_count = scene_strokes.composition(base)
                self.assertGreater(ground_count, 0)
                a, b = sorted((paths[0][0], paths[0][-1]))
                self.assertAlmostEqual(a[1], left, delta=4)
                self.assertAlmostEqual(b[1], right, delta=4)
                guides, perspective = scene_strokes.guides(base, paths, masses, ground_count)
                self.assertFalse(perspective["readable"])
                self.assertAlmostEqual(perspective["slope"]["tilt"],
                                       np.degrees(np.arctan2(right - left, 239)), delta=2)
                self.assertTrue(any(stroke["what"] == "斜面の向き" for stroke in guides))
                # The slope is already visible on the rough layer. Atari
                # checks local alignment and must not redraw it end to end.
                contours = [stroke for stroke in guides if stroke["what"] == "面の境のアタリ"]
                self.assertTrue(contours)
                self.assertLess(max(max(x for x, _, _ in s["points"]) - min(x for x, _, _ in s["points"])
                                    for s in contours), 0.35 * base.width)


class PenReferenceTest(unittest.TestCase):
    def test_scene_pen_keeps_reference_detail_without_inking_freehand_guides(self):
        from atelier.ai import phase_tools, scene_strokes

        raw = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(raw).ellipse((24, 24, 70, 68), fill="#486080")
        draft = Image.new("RGB", raw.size, "white")
        ImageDraw.Draw(draft).line((6, 10, 90, 10), fill="black", width=2)
        reference = phase_tools.rough_from(raw).convert("L")
        actual = scene_strokes.pen_reference(raw, draft).convert("L")
        self.assertEqual(actual.crop((5, 8, 91, 13)).tobytes(), reference.crop((5, 8, 91, 13)).tobytes())
        self.assertLess(actual.crop((20, 20, 74, 72)).getextrema()[0], 210)
        aligned = Image.new("RGB", raw.size, "black")
        weighted = scene_strokes.pen_reference(raw, aligned).convert("L")
        self.assertNotEqual(weighted.tobytes(), actual.tobytes())
        self.assertEqual(weighted.getpixel((10, 10)), actual.getpixel((10, 10)))


class DetailRepairTest(unittest.TestCase):
    def test_detail_candidate_is_cleaned_before_counting_remaining_marks(self):
        from atelier.ai import phase_tools

        size = (128, 96)
        base = Image.new("RGB", size, "#509add")
        ImageDraw.Draw(base).polygon([(0, 84), (127, 38), (127, 95), (0, 95)], fill="#3c893c")
        state = {"detail": False, "candidate": False}
        actions = []
        restore, count = phase_tools.restore_new_marks, phase_tools.new_specks

        class Painter:
            def paint(self, *args, **kwargs):
                return base.copy()

            def refine(self, prompt, seed, image, **kwargs):
                if state["detail"]:
                    state["candidate"] = True
                    image = image.copy()
                    for x in range(12, 104, 8):
                        ImageDraw.Draw(image).rectangle((x, 16, x + 1, 17), fill="black")
                return image

        def status(message):
            if message.startswith("工程 "):
                state["detail"] = "細部／描く" in message
                state["candidate"] = False

        def restore_record(before, after):
            if state["candidate"]:
                actions.append("restore")
            return restore(before, after)

        def count_record(before, after):
            if state["candidate"]:
                actions.append("count")
            return count(before, after)

        with tempfile.TemporaryDirectory() as directory, patch.object(
                phase_tools, "restore_new_marks", side_effect=restore_record), patch.object(
                phase_tools, "new_specks", side_effect=count_record), patch.object(
                phase_tools, "guard", side_effect=lambda image, _reference, *_: (image, {"raw_flaws": [], "kept_ref": False})):
            phases.draw(Painter(), PROMPT, 41, size, Path(directory), checks=DrawChecks, only_draw=True, say=status)
        self.assertEqual(actions[:2], ["restore", "count"])


class BaseColorTransitionTest(unittest.TestCase):
    def test_color_is_compared_with_color_at_the_layer_exit(self):
        from atelier.ai import phase_dirt, phase_tools

        size = (128, 96)
        foundation = Image.new("RGB", size, "#509add")
        ImageDraw.Draw(foundation).polygon([(0, 84), (127, 38), (127, 95), (0, 95)], fill="#3c893c")

        class Painter:
            def paint(self, *args, **kwargs):
                return foundation.copy()

            def refine(self, prompt, seed, image, **kwargs):
                return image.copy()

        def admit(before, after, **kwargs):
            if phase_tools.tone(before)["sat"] < 1 and phase_tools.tone(after)["sat"] > 10:
                return before, ["線の紙と比べて色むらが増えた"], {}
            return after, [], {}

        with tempfile.TemporaryDirectory() as directory, patch.object(phase_dirt, "admit", side_effect=admit):
            got = phases.draw(Painter(), PROMPT, 41, size, Path(directory), checks=DrawChecks, only_draw=True)
            row = next(row for row in got["phases"] if row["phase"] == "下塗り")
            self.assertTrue(row.get("changed"), row)
            with Image.open(row["image"]) as image:
                self.assertGreater(phase_tools.tone(image)["sat"], 10)


class ProQualityTest(unittest.TestCase):
    def test_studio_uses_high_pro_steps_and_restores_the_selected_steps(self):
        from atelier.ai.engine import PRO_QUALITY_STEPS, Studio
        from atelier.bench.phase_bench import Words

        class Painter:
            model = "cagliostrolab/animagine-xl-4.0"
            steps = 24

        painter = Painter()
        with tempfile.TemporaryDirectory() as directory:
            studio = Studio(Words(), painter, Path(directory))

            def draw(p, *args, **kwargs):
                self.assertEqual(p.steps, PRO_QUALITY_STEPS)
                self.assertTrue(kwargs["prefer_quality"])
                raise RuntimeError("test interruption")

            with patch.object(phases, "draw", side_effect=draw), self.assertRaisesRegex(RuntimeError, "test interruption"):
                studio._draw_phases(PROMPT, 41, "", (640, 960), lambda _m: None, None, None)
        self.assertEqual(painter.steps, 24)
