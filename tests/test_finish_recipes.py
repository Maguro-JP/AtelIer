import unittest
from PIL import Image, ImageDraw
from atelier.ai.finish_recipes import select, render_pass

class FinishRecipeTest(unittest.TestCase):
    def names(self, words, line_only=False):
        style, passes=select(words, line_only=line_only)
        return style,[p.key for p in passes]
    def test_watercolor_protects_paper_before_detail(self):
        style, p=self.names("transparent watercolor landscape with soft wash")
        self.assertEqual(style,"watercolor")
        self.assertLess(p.index("reserve"),p.index("glaze"))
        self.assertLess(p.index("edges"),p.index("dry"))
        self.assertNotIn("hard",p)
        self.assertNotIn("light",p)
    def test_gouache_is_distinct_from_transparent_watercolor(self):
        style,p=self.names("不透明水彩で描く")
        self.assertEqual(style,"gouache")
        self.assertIn("hard",p)
        self.assertNotIn("reserve",p)
    def test_direct_oil_does_not_require_glazing(self):
        self.assertNotIn("glaze",self.names("alla prima oil painting")[1])
        self.assertIn("glaze",self.names("oil portrait with glazing")[1])
    def test_cel_style_respects_opt_outs(self):
        style,p=self.names("cel shading, matte finish, no shadows, no line tint")
        self.assertEqual(style,"cel")
        for excluded in ("light","shadows","tint"):
            self.assertNotIn(excluded,p)
        self.assertIn("hard",p)
    def test_ink_modes_do_not_add_color_operations(self):
        self.assertEqual(self.names("lineart only",True)[0],"ink")
        self.assertNotIn("glaze",self.names("鉛筆画",True)[1])
    def test_no_evidence_does_not_fabricate_paint(self):
        img=Image.new("RGB",(96,128),"white")
        _,steps=select("watercolor")
        after, strokes, reason=render_pass(steps[1],img,img,reserve=True)
        self.assertIs(after,img); self.assertEqual(strokes,[]); self.assertTrue(reason)
    def test_proven_reference_difference_executes_local_brush_strokes(self):
        base=Image.new("RGB",(112,128),"white")
        src=base.copy()
        ImageDraw.Draw(base).ellipse((30,28,82,98),fill=(175,118,90))
        ImageDraw.Draw(src).ellipse((30,28,82,98),fill=(140,98,85))
        _,steps=select("gouache")
        after, strokes, reason=render_pass(steps[0],base,src)
        self.assertTrue(strokes); self.assertIsNone(reason)
        self.assertNotEqual(after.tobytes(),base.tobytes())
        self.assertEqual(after.getpixel((4,4)),(255,255,255))

    def test_finish_uses_canvas_pigment_not_reference_hue(self):
        base = Image.new("RGB", (112, 128), "white")
        ImageDraw.Draw(base).ellipse((20, 22, 92, 104), fill=(180, 135, 90))
        reference_a = Image.new("RGB", base.size, "white")
        reference_b = reference_a.copy()
        # Different hues, approximately equal value, identical subject.
        ImageDraw.Draw(reference_a).ellipse((20, 22, 92, 104), fill=(125, 104, 143))
        ImageDraw.Draw(reference_b).ellipse((20, 22, 92, 104), fill=(101, 116, 144))
        _, steps = select("gouache")
        result_a, lines_a, _ = render_pass(steps[0], base, reference_a)
        result_b, lines_b, _ = render_pass(steps[0], base, reference_b)
        self.assertTrue(lines_a and lines_b)
        self.assertEqual(result_a.tobytes(), result_b.tobytes())
        self.assertNotEqual(result_a.tobytes(), base.tobytes())
        r, g, b = result_a.getpixel((56, 60))
        self.assertGreaterEqual(r, g)
        self.assertGreaterEqual(g, b)

    def test_app_enqueues_and_executes_different_pro_style_finishing_steps(self):
        from tests.test_phase_tools import run
        styles = {
            "transparent watercolor": ["reserve", "glaze", "edges", "dry"],
            "alla prima oil painting": ["shadows", "edges", "dry", "light"],
            "cel shading, matte finish": ["shadows", "hard", "tint"],
        }
        for medium, expected in styles.items():
            with self.subTest(medium=medium):
                result, _, _, _ = run("red apple, " + medium, prefer_quality=True, only_draw=True)
                planned = [s for s in result["plan"] if s["kind"] == "finish"]
                self.assertEqual([s["operation"] for s in planned], expected)
                self.assertTrue(all(s["status"] in ("done", "unchanged") for s in planned))
                final_steps = [r["numbers"]["仕上げ手法"] for r in result["phases"]
                               if "仕上げ手法" in r["numbers"]]
                self.assertEqual(len(final_steps), 1)
                self.assertEqual([s["operation"] for s in final_steps[0]["passes"]], expected)
        ordinary, _, _, _ = run("red apple", prefer_quality=True, only_draw=True)
        self.assertFalse([s for s in ordinary["plan"] if s["kind"] == "finish"])

    def test_subject_modifies_same_medium_finish(self):
        _,fog=self.names("gouache, misty mountains")
        _,opaque=self.names("gouache grassland study")
        self.assertIn("air", fog); self.assertNotIn("dry", fog)
        self.assertIn("dry", opaque)
        _,chrome=self.names("oil painting, polished metal")
        self.assertIn("specular",chrome)
        _,matte=self.names("oil painting, polished metal, matte finish")
        self.assertNotIn("specular",matte)

    def test_material_can_include_color_adjectives(self):
        _,glass=self.names("gouache still life, glossy cobalt blue ceramic teapot")
        self.assertIn("specular",glass)
        self.assertNotIn("light",glass)
        _,negated=self.names("gouache still life, no glossy cobalt blue ceramic")
        self.assertNotIn("specular",negated)


    def test_charcoal_colour_does_not_choose_a_different_medium(self):
        for prompt in ("anime illustration, charcoal jacket and cream shirt",
                       "anime illustration, graphite gray jacket",
                       "anime illustration, bust portrait of a man in charcoal coat"):
            self.assertEqual(self.names(prompt)[0],"cel")
        for prompt in ("charcoal, portrait of a man","charcoal drawing of a man",
                       "a man in a navy jacket drawn in charcoal","graphite portrait"):
            self.assertEqual(self.names(prompt)[0],"graphite")
