"""AtelIer は風景・無機物・動物・空想・文字・記号のすべてを扱い、工程は人物を前提にしない（docs/knowledge/decisions.md 2026-12-15）。

工程の説明と計画に人物の部位（手・足・顔・目）が出るのは人物・生き物の頼みのときだけで、人物の写らない頼みでは
人物の部品（人の体の点、骨組みの見当、人の骨組みのアタリ、髪と目の引き方）を呼ばないことを、Pro モードの本物の経路
（phases.draw、偽の模型と検品をしない検品）で確かめる。人物の頼みは今までどおり人物の部品を呼ぶ（人物の絵の質を落とさない）。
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

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases, phase_items  # noqa: E402
from atelier.bench.phase_bench import NoChecks  # noqa: E402

FIGURE_WORDS = ("手", "足", "顔", "目", "等身", "骨", "人数", "体の", "体・")
PERSON_ITEMS = {"手", "足", "顔", "目の光", "重心と等身", "骨組みの比", "人数"}


def landscape(size=(128, 128)):
    im = Image.new("RGB", size, (120, 170, 235))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 80, size[0], size[1]], fill=(70, 140, 60))
    d.polygon([(10, 80), (50, 30), (90, 80)], fill=(110, 110, 130), outline=(60, 60, 70))
    return im


def lettering(size=(128, 128)):
    im = Image.new("RGB", size, (250, 248, 240))
    d = ImageDraw.Draw(im)
    for x in (20, 60, 100):   # 太い縦線と横線の記号（文字の線の代わり）
        d.rectangle([x - 4, 30, x + 4, 100], fill=(150, 40, 30))
    d.rectangle([16, 60, 104, 68], fill=(150, 40, 30))
    return im


def cat(size=(128, 128)):
    im = Image.new("RGB", size, (210, 230, 210))
    d = ImageDraw.Draw(im)
    d.ellipse([30, 60, 100, 100], fill=(200, 130, 60), outline=(60, 30, 10))
    d.ellipse([75, 35, 110, 70], fill=(210, 140, 70), outline=(60, 30, 10))
    for x in (40, 55, 80, 92):
        d.rectangle([x, 95, x + 6, 118], fill=(200, 130, 60), outline=(60, 30, 10))
    return im


def person(size=(128, 160)):
    return Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB").resize(size)


class Painter:
    """決めた絵を返す偽の模型（直しは絵をそのまま返す）"""
    model = "fake"
    abilities = (True, True)
    steps = 20

    def __init__(self, image):
        self.image = image

    def ready(self):
        return True

    def paint(self, prompt, seed, on_step=None, **kw):
        size = kw.get("size")
        return self.image.resize(size) if size and tuple(size) != self.image.size else self.image.copy()

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        return image.copy()


def run(image, prompt, only_draw=False):
    """Pro モードで 1 枚描き、人物の部品を呼んだ回数と、アタリに渡した人物の印を数える"""
    from atelier.ai import atari_strokes, eye_strokes, figure_guess, hair_strokes, trace_lines
    calls = {"eyes": 0, "hair": 0, "guess": 0, "face_lines": 0}
    person_flags = []

    def counted(key, real):
        def f(*a, **k):
            calls[key] += 1
            return real(*a, **k)
        return f

    real_atari = atari_strokes.strokes

    def atari(*a, **k):
        person_flags.append(k.get("person"))
        return real_atari(*a, **k)
    patches = [mock.patch.object(eye_strokes, "find", counted("eyes", eye_strokes.find)),
               mock.patch.object(hair_strokes, "mask", counted("hair", hair_strokes.mask)),
               mock.patch.object(figure_guess, "points", counted("guess", figure_guess.points)),
               mock.patch.object(trace_lines, "face_lines", counted("face_lines", trace_lines.face_lines)),
               mock.patch.object(atari_strokes, "strokes", atari)]
    for p in patches:
        p.start()
    try:
        with TemporaryDirectory() as d:
            got = phases.draw(Painter(image), prompt, 7, image.size, Path(d) / "k", checks=NoChecks,
                              only_draw=only_draw, prefer_quality=True)
    finally:
        for p in patches:
            p.stop()
    return got, calls, person_flags


class PhaseTextsTest(unittest.TestCase):
    def test_phase_names_are_the_general_ones(self):
        from atelier.ai import pro_design
        self.assertEqual(pro_design.NAMES, ("構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "下塗り", "細部", "影", "明暗", "ハイライト", "仕上げ"))

    def test_object_texts_have_no_figure_words(self):
        """風景・物・文字の頼みの工程の説明（決めること・見る物・判定の数字）に、人物や生き物の部位の言葉が出ない"""
        for name, *texts in phases.phase_texts("object"):
            for t in texts:
                # 「影 1 段目」の目、「描き足す」の足、「全体」の体は部位の言葉ではない（足の見分けは phase_items.NOT_FOOT と同じ）
                plain = phase_items.NOT_FOOT.sub("", t.replace("段目", "").replace("全体", ""))
                self.assertFalse([w for w in FIGURE_WORDS if w in plain], (name, t))

    def test_person_texts_keep_figure_checks(self):
        """人物の頼みの説明には、前と同じく手・足・顔の確かめが入る（人物の絵の確かめを減らさない）"""
        got = {name: texts for name, *texts in phases.phase_texts("person")}
        self.assertIn("手・足・顔の数と位置", got["構図ラフ"][1])
        self.assertIn("目の傾き（eye_tilt）", got["アタリ"][2])
        self.assertIn("両目の一番明るい画素（eye_max）", got["ハイライト"][2])
        self.assertIn("顔の反転の差（asym）", got["仕上げ"][2])

    def test_animal_texts_have_no_human_hands(self):
        """動物（顔・目・足のある生き物）の説明には目と足は入るが、人の手と等身は入らない"""
        for name, *texts in phases.phase_texts("face"):
            for t in texts:
                self.assertNotIn("手", t, name)
                self.assertNotIn("等身", t, name)

    def test_text_and_pattern_requests_are_not_people(self):
        self.assertEqual(phases.subject_kind('logo, text "CAFE", simple background'), "object")
        self.assertEqual(phases.subject_kind("seamless floral pattern"), "object")
        self.assertEqual(phases.subject_kind("1girl, holding sign"), "person")   # 人物の言葉が先
        self.assertEqual(phases.subject_kind("a brown cat sitting, full body"), "face")


class ProPathTest(unittest.TestCase):
    def test_non_person_plans_and_draws_without_figure_parts(self):
        """風景・文字の頼みは、計画に人物の部位の確かめを並べず、人物の部品を呼ばずに全部の工程を描く"""
        for image, prompt in ((landscape(), "mountain landscape, lake, blue sky, scenery"),
                              (lettering(), 'logo, text "CAFE", simple background')):
            got, calls, flags = run(image, prompt)
            items = {s.get("item") for s in got["plan"] if s.get("item")}
            self.assertFalse(items & PERSON_ITEMS, (prompt, items & PERSON_ITEMS))
            self.assertEqual(calls, {"eyes": 0, "hair": 0, "guess": 0, "face_lines": 0}, prompt)
            self.assertNotIn(True, flags, prompt)
            drawn = {r["phase"] for r in got["phases"] if r.get("image")}
            self.assertTrue({"構図ラフ", "アタリ", "線画", "清書"} <= drawn, (prompt, drawn))

    def test_animal_keeps_eyes_and_feet_but_not_human_parts(self):
        got, calls, flags = run(cat(), "a brown cat sitting, full body")
        items = {s.get("item") for s in got["plan"] if s.get("item")}
        self.assertTrue({"足", "顔", "目の光"} <= items, items)
        self.assertFalse(items & set(phase_items.FIGURE_ITEMS["face"]), items)
        self.assertEqual(calls, {"eyes": 0, "hair": 0, "guess": 0, "face_lines": 0})
        self.assertNotIn(True, flags)

    def test_person_still_uses_figure_parts(self):
        """人物の頼みは前と同じく、計画に手・足・顔を並べ、髪と目の引き方と人の骨組みのアタリを使う"""
        got, calls, flags = run(person(), "1girl, solo, swordswoman, front view")
        items = {s.get("item") for s in got["plan"] if s.get("item")}
        self.assertTrue(PERSON_ITEMS <= items, PERSON_ITEMS - items)
        self.assertGreater(calls["hair"], 0)
        self.assertGreater(calls["eyes"], 0)
        self.assertGreater(calls["face_lines"], 0)
        self.assertIn(True, flags)


if __name__ == "__main__":
    unittest.main()
