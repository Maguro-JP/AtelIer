"""人物以外の題材の検品（atelier/qc/subject_check.py）と、その場で調べて検品する形（atelier/qc/research_check.py）の試験。
絵は合成の図形で作り、崩れた絵と崩れていない絵の両方で、崩れだけを見つけるかを見る。"""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from atelier.qc import research_check as rc
from atelier.qc import subject_check as sc


def building(lean=0.0, irregular=False, size=256):
    """縦の線の倒れは、模型の絵と同じく建物ごと傾ける（窓の縁も一緒に倒れる）"""
    im = Image.new("RGB", (size, size), (200, 220, 240))
    d = ImageDraw.Draw(im)
    for x in (40, 216):
        d.line([(x, 20), (x, size - 10)], fill=(20, 20, 20), width=4)
    xs = [56, 76, 112, 132, 190] if irregular else [56, 86, 116, 146, 176]
    for x in xs:
        for y in (60, 120, 180):
            d.rectangle([x, y, x + 14, y + 24], fill=(30, 30, 60))
    return im.rotate(lean, resample=Image.BICUBIC, fillcolor=(200, 220, 240)) if lean else im


def landscape(gap=False, upside=False, size=200):
    im = Image.new("RGB", (size, size), (90, 140, 60))
    d = ImageDraw.Draw(im)
    sky = (110, 160, 235)
    if upside:
        d.rectangle([0, size // 2, size, size], fill=sky)
    else:
        d.rectangle([0, 0, size, size // 2], fill=sky)
    if gap:
        d.rectangle([0, size // 2 - 10, size, size // 2 + 10], fill=(255, 255, 255))
    return im


def pattern(broken=False, size=256):
    im = Image.new("RGB", (size, size), (240, 240, 240))
    d = ImageDraw.Draw(im)
    widths = [12, 28, 4, 20, 9, 26, 14, 6]   # 崩れた模様: 幅が繰り返さない
    for i, x in enumerate(range(0, size, 32)):
        w = widths[i % len(widths)] if broken else 12
        d.rectangle([x, 0, x + w, size], fill=(40, 40, 120))
    return im


class KindTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(sc.kind("1girl, solo"), "person")
        self.assertEqual(sc.kind("old castle on a hill, windows"), "building")
        self.assertEqual(sc.kind("mountain lake at dawn"), "landscape")
        self.assertEqual(sc.kind("red bicycle, side view"), "vehicle")
        self.assertEqual(sc.kind('logo, text "ATELIER"'), "text")
        self.assertEqual(sc.kind("seamless floral pattern"), "pattern")
        self.assertEqual(sc.kind("scenery, no humans, empty field"), "background")
        self.assertEqual(sc.kind("three apples on a table"), "object")
        self.assertEqual(sc.kind("cozy bedroom"), "interior")
        self.assertEqual(sc.kind("a brown dog running"), "animal")
        self.assertEqual(sc.kind("hasselblad 500c/m"), "unknown")

    def test_coverage_has_every_subject(self):
        self.assertEqual(set(sc.COVERAGE), set(sc.SUBJECTS))
        for seen, unseen in sc.COVERAGE.values():
            self.assertTrue(seen and unseen)

    def test_asked_count_and_text(self):
        self.assertEqual(sc.asked_count("three apples"), 3)
        self.assertEqual(sc.asked_count("3 cups, table"), 3)
        self.assertIsNone(sc.asked_count("1girl, apple"))
        self.assertEqual(sc.asked_count("林檎が三つ"), 3)
        self.assertEqual(sc.asked_text('logo, text "CAFE"'), "CAFE")
        self.assertEqual(sc.asked_text("看板に「本日休業」"), "本日休業")


class MeasureTest(unittest.TestCase):
    def test_vertical_lean(self):
        ok = sc.vertical_lean(building(0))
        bad = sc.vertical_lean(building(9))
        self.assertTrue(ok["readable"] and bad["readable"])
        self.assertLessEqual(ok["lean"], sc.VERTICAL_LEAN_MOST)
        self.assertGreater(bad["lean"], sc.VERTICAL_LEAN_MOST)

    def test_window_grid(self):
        ok = sc.window_grid(building(irregular=False))
        bad = sc.window_grid(building(irregular=True))
        self.assertTrue(ok["readable"] and bad["readable"])
        self.assertLess(ok["cv"], sc.WINDOW_CV_MOST)
        self.assertGreater(bad["cv"], sc.WINDOW_CV_MOST)

    def test_window_grid_ignores_other_buildings(self):
        """別の建物の窓（大きさが違う、離れている）は同じ並びに入れない。前は整った街の絵を崩れと読んだ"""
        im = Image.new("RGB", (400, 200), (200, 220, 240))
        d = ImageDraw.Draw(im)
        for x in (20, 50, 80, 110):
            d.rectangle([x, 60, x + 14, 84], fill=(30, 30, 60))
        for x in (230, 270, 310, 350):   # 別の建物: 大きい窓、離れている
            d.rectangle([x, 55, x + 22, 90], fill=(30, 30, 60))
        r = sc.window_grid(im)
        self.assertTrue(r["readable"])
        self.assertLess(r["cv"], sc.WINDOW_CV_MOST)

    def test_sky_ground(self):
        self.assertLessEqual(sc.sky_ground(landscape())["gap"], sc.GAP_ROWS_SHARE)
        self.assertGreater(sc.sky_ground(landscape(gap=True))["gap"], sc.GAP_ROWS_SHARE)
        self.assertFalse(sc.sky_ground(landscape())["upside_down"])
        self.assertTrue(sc.sky_ground(landscape(upside=True))["upside_down"])

    def test_scattered_pattern_is_not_measured(self):
        """ばらまきの模様（花柄）は周期を測らない。測ると正しい絵を読めないとして描き直させた"""
        im = Image.new("RGB", (64, 64), (130, 80, 40))
        r = sc.check(im, "seamless floral pattern")
        self.assertEqual((r["flaws"], r["unreadable"]), ([], []))
        self.assertTrue(sc.check(im, "seamless checkered pattern")["unreadable"])

    def test_pattern(self):
        ok = sc.pattern_repeat(pattern())
        bad = sc.pattern_repeat(pattern(broken=True))
        self.assertTrue(ok["readable"])
        self.assertLessEqual(ok["diff"], sc.PATTERN_DIFF_MOST)
        self.assertTrue(not bad["readable"] or bad["diff"] > ok["diff"])

    def test_check_routes(self):
        r = sc.check(building(9), "tall building, windows, street")
        self.assertTrue(any("縦の線" in f for f in r["flaws"]), r)
        r = sc.check(landscape(gap=True), "mountain landscape")
        self.assertTrue(any("空と地面" in f for f in r["flaws"]), r)
        r = sc.check(landscape(), "mountain landscape")
        self.assertEqual(r["flaws"], [])
        r = sc.check(Image.new("RGB", (64, 64), "white"), 'logo, text "CAFE"', ocr=lambda im: {"readable": True, "text": "Cafe."})
        self.assertEqual(r["flaws"], [])
        r = sc.check(Image.new("RGB", (64, 64), "white"), 'logo, text "CAFE"', ocr=lambda im: {"readable": True, "text": "CAFF"})
        self.assertTrue(any("文字" in f for f in r["flaws"]))   # 1 字の綴りの違いも崩れ
        r = sc.check(Image.new("RGB", (64, 64), "white"), 'logo, text "CAFE"', ocr=lambda im: {"readable": True, "text": "xq"})
        self.assertTrue(any("文字" in f for f in r["flaws"]))
        r = sc.check(Image.new("RGB", (64, 64), "white"), 'logo, text "CAFE"', ocr=lambda im: {"readable": False, "reason": "無い"})
        self.assertFalse(r["readable"])   # 読めないのを崩れが無いとしない
        r = sc.check(landscape(), "scenery, no humans, field", tags={"1girl": 0.9})
        self.assertTrue(any("人数" in f for f in r["flaws"]))
        r = sc.check(landscape(), "a horse in a field", tags={"extra legs": 0.6})
        self.assertTrue(any("足の数" in f for f in r["flaws"]))

    def test_object_count(self):
        im = Image.new("RGB", (200, 120), "white")
        d = ImageDraw.Draw(im)
        for x in (20, 90):
            d.ellipse([x, 40, x + 40, 80], fill=(200, 30, 30))
        r = sc.check(im, "three apples, white background")
        self.assertIn("blobs", r["numbers"])
        self.assertTrue(any("物の数" in f for f in r["flaws"]), r)

    def test_person_is_left_to_person_checks(self):
        self.assertEqual(sc.phase_flaws(building(9), "1girl, solo, city")["flaws"], [])


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = Path(self.dir) / "subject_checks.json"

    def test_research_then_remember(self):
        calls = []

        def research(subject, ask_web=None, fetch=None):
            calls.append(subject)
            return {"subject": subject, "source": "words_model", "note": "",
                    "checklist": [{"name": "wheel", "kind": "count", "expect": 2},
                                  {"name": "lens", "kind": "shape", "expect": "round"},
                                  {"name": "bad", "kind": "color", "expect": "red"}]}
        got = rc.checklist_for("penny-farthing", research=research, path=self.path)
        self.assertEqual(got["source"], "words_model")
        self.assertEqual([i["name"] for i in got["checklist"]], ["wheel", "lens"])   # 形に合わない項目は覚えない
        again = rc.checklist_for("Penny-Farthing ", research=research, path=self.path)
        self.assertEqual(again["source"], "remembered")
        self.assertEqual(calls, ["penny-farthing"])   # 2 回目は調べない
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(stored["penny-farthing"]), {"checklist", "source"})   # 絵も言葉も覚えない

    def test_web_needs_permission(self):
        asked = []

        def research(subject, ask_web=None, fetch=None):
            if ask_web and ask_web(subject):
                return {"source": "web", "checklist": [{"name": "窓", "kind": "count", "expect": 3}]}
            return {"source": "none", "checklist": [], "note": "知らない"}
        no = rc.checklist_for("x", research=research, ask_web=lambda s: asked.append(s) or False, path=self.path)
        self.assertEqual(no["checklist"], [])
        self.assertEqual(asked, ["x"])
        yes = rc.checklist_for("x", research=research, ask_web=lambda s: True, fetch=lambda s: "", path=self.path)
        self.assertEqual(yes["source"], "web")

    def test_evaluate_and_unknown_flow(self):
        im = Image.new("RGB", (200, 120), "white")
        d = ImageDraw.Draw(im)
        for x in (20, 90, 150):
            d.rectangle([x, 40, x + 25, 80], fill=(20, 20, 20))
        res = rc.evaluate(im, [{"name": "body", "kind": "count", "expect": 2},
                               {"name": "parts", "kind": "order", "expect": ["a", "b"]}])
        self.assertTrue(any("body" in f for f in res["flaws"]))
        self.assertTrue(any("parts" in u for u in res["unreadable"]))   # 測れない項目は残す
        out = rc.check(im, "hasselblad 500c/m", research=lambda s, **k: {"checklist": [], "note": "知らない"}, path=self.path)
        self.assertTrue(out["used"] and out["missing_parts"])   # 項目が作れないのは部品の側。利用者に出す
        self.assertFalse(rc.check(im, "mountain lake")["used"])

    def test_no_thinker_is_unreadable(self):
        out = rc.checklist_for("zzz", research=None, path=self.path) if rc._thinker_research() is None else {"checklist": []}
        self.assertEqual(out["checklist"], [])


class PartsTest(unittest.TestCase):
    def test_regions_and_steps(self):
        from atelier.ai import subject_parts as sp
        r = sp.regions(landscape())
        self.assertIsNotNone(r["sky"])
        self.assertIn("空と地面", sp.steps("landscape", "仕上げ"))
        self.assertEqual(sp.steps("person", "仕上げ"), [])
        from atelier.ai import phase_items as pi
        names = {n for n, _w in pi.KEYWORDS}
        for kind in sp.STEPS.values():
            for items in kind.values():
                self.assertTrue(set(items) <= names, items)


def animal(legs=4, size=256):
    """横から見た 4 本足の動物の形。空と地面の 2 色の背景に置く"""
    im = Image.new("RGB", (size, size), (220, 200, 140))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 150, size, size], fill=(120, 110, 70))
    d.rectangle([60, 80, 200, 130], fill=(120, 60, 30))
    xs = [70, 100, 160, 185][:legs] if legs <= 4 else [70, 95, 120, 150, 185]
    for x in xs:
        d.rectangle([x, 130, x + 10, 190], fill=(120, 60, 30))
    return im


class AddedChecksTest(unittest.TestCase):
    def test_legs_by_pixels(self):
        self.assertEqual(sc.count_legs(animal(4))["legs"], 4)
        tail = animal(4)
        ImageDraw.Draw(tail).rectangle([200, 100, 208, 175], fill=(120, 60, 30))   # 尾の先は地面に届かない
        self.assertEqual(sc.count_legs(tail)["legs"], 4)
        self.assertEqual(sc.count_legs(animal(3))["legs"], 3)
        r = sc.check(animal(3), "a brown horse standing in a field, full body")
        self.assertTrue(any("足の数が違う" in f for f in r["flaws"]), r)
        self.assertEqual(sc.check(animal(4), "a brown horse standing in a field, full body")["flaws"], [])
        self.assertIsNone(sc.legs_expected("a white cat sitting"))   # 座る絵は足が隠れて当たり前

    def test_pattern_colors(self):
        good = Image.new("RGB", (64, 64), (245, 245, 245))
        d = ImageDraw.Draw(good)
        for i in range(0, 64, 16):
            for j in range(0, 64, 16):
                if (i + j) // 16 % 2:
                    d.rectangle([i, j, i + 15, j + 15], fill=(210, 40, 40))
        self.assertEqual(sc.check(good, "seamless checkered pattern, red and white")["flaws"], [])
        bad = Image.new("RGB", (64, 64), (60, 200, 190))
        r = sc.check(bad, "seamless checkered pattern, red and white")
        self.assertTrue(any("頼んでいない色" in f for f in r["flaws"]))
        self.assertTrue(any("頼んだ色が無い" in f for f in r["flaws"]))


class KeepPersonTest(unittest.TestCase):
    """人物の検品と精度優先の今までの流れを変えない。人物の頼みでは題材の検品は何も足さない"""

    def test_person_adds_nothing(self):
        for p in ("1girl, solo, standing, full body, waving, red scarf", "1boy, solo, sitting, city street, windows",
                  "1girl, horse, standing, full body", '1girl, holding sign, text "OPEN"'):
            self.assertEqual(sc.phase_flaws(animal(3), p, {"readable": True, "read": {"extra legs": 0.9}}),
                             {"flaws": [], "regions": [], "numbers": {}, "unreadable": [], "missing_parts": []}, p)

    def test_phases_call_only_for_non_person(self):
        import inspect
        from atelier.ai import phases
        src = inspect.getsource(phases.draw)
        self.assertEqual(src.count("subject_check.phase_flaws"), 2)
        self.assertIn('if st["kind"] != "person":', src)

    def test_research_matches_thinker(self):
        from atelier.ai import thinker
        self.assertEqual(tuple(rc.KINDS), tuple(thinker.CHECK_KINDS))

        class Model:
            def ask(self, system, text, **kw):
                return '[{"name": "wheel", "kind": "count", "expect": 2}]'
        res = thinker.research("penny-farthing", model=Model())
        path = Path(tempfile.mkdtemp()) / "c.json"
        got = rc.checklist_for("penny-farthing", research=lambda s, **k: res, path=path)
        self.assertEqual(got["checklist"][0]["expect"], 2)


class UnreadableTest(unittest.TestCase):
    """読めない絵は崩れ（unreadable）、部品が無いのは絵の崩れでない（missing_parts）"""

    def test_picture_unreadable_is_flaw_side(self):
        r = sc.check(Image.new("RGB", (128, 128), (200, 220, 240)), "tall building, street")
        self.assertTrue(r["unreadable"] and not r["missing_parts"], r)
        self.assertFalse(any("がありません" in u for u in r["unreadable"]))   # 工程が部品不足と取り違えない

    def test_missing_part_is_separate(self):
        r = sc.check(Image.new("RGB", (64, 64), "white"), 'logo, text "CAFE"',
                     ocr=lambda im: {"readable": False, "missing_part": True, "reason": "文字を読む部品がありません"})
        self.assertEqual(r["unreadable"], [])
        self.assertTrue(r["missing_parts"] and all("がありません" in m for m in r["missing_parts"]))
        self.assertFalse(r["readable"])
        r = sc.check(landscape(), "a horse in a field")   # タグが無い
        self.assertTrue(any("部品がありません" in m for m in r["missing_parts"]))

    def test_front_wall_is_not_unreadable(self):
        self.assertFalse(sc.vanish_spread(building(0)).get("applicable", True))

    def test_phases_marks_unreadable(self):
        import inspect
        from atelier.ai import phases
        src = inspect.getsource(phases.draw)
        self.assertIn('"readable": not _subject_unreadable(sc)', src)
        self.assertIn("readable and not sc_unread", src)


class WheelTest(unittest.TestCase):
    def test_wheel_circles(self):
        for n in (1, 2, 3):
            im = Image.new("RGB", (300, 200), "white")
            d = ImageDraw.Draw(im)
            for i in range(n):
                d.ellipse([20 + i * 95, 90, 100 + i * 95, 170], outline=(20, 20, 20), width=4)
            self.assertEqual(sc.wheel_circles(im)["count"], n)
        one = Image.new("RGB", (300, 200), "white")
        ImageDraw.Draw(one).ellipse([20, 90, 100, 170], outline=(20, 20, 20), width=4)
        self.assertTrue(any("車輪の数" in f for f in sc.check(one, "a red bicycle, side view")["flaws"]))


class OcrPartTest(unittest.TestCase):
    """文字の読みの部品は、検品の部品の目録にあり、無ければ起動で入れ直す（前に描く部品を入れた人も使えるように）"""

    def test_ocr_is_a_qc_part(self):
        from atelier.qc import parts
        ocr = [p for p in parts.PARTS if p.key == "ocr"]
        self.assertEqual(ocr[0].pip, "rapidocr_onnxruntime")
        import importlib.util
        want = importlib.util.find_spec("rapidocr_onnxruntime") is None
        self.assertEqual(any(p.key == "ocr" for p in parts.pip_missing()), want)

    def test_fetch_only_pip(self):
        from unittest import mock
        from atelier.qc import parts
        got = []
        with mock.patch.object(parts, "missing", return_value=list(parts.PARTS)):
            parts.fetch(fetcher=got.append, only={"ocr"})
        self.assertEqual([p.key for p in got], ["ocr"])   # 起動の入れ直しは模型（大きな物）を取らない

    def test_startup_repairs(self):
        src = (Path(__file__).resolve().parents[1] / "atelier" / "app" / "window" / "models.py").read_text(encoding="utf-8")
        self.assertIn("repair_pip_parts(self)", src)


class RoundCountTest(unittest.TestCase):
    def test_touching_apples_are_counted_as_circles(self):
        im = Image.new("RGB", (300, 200), (150, 90, 50))
        d = ImageDraw.Draw(im)
        for x in (30, 105, 180):   # 触れ合う 3 つの丸。塊で数えると 1 つになる
            d.ellipse([x, 60, x + 80, 140], fill=(200, 30, 30), outline=(90, 10, 10), width=3)
        r = sc.check(im, "three apples on a wooden table")
        self.assertEqual(r["numbers"].get("blobs"), 3, r)
        self.assertEqual(r["flaws"], [])


class NoticeTest(unittest.TestCase):
    """気づくだけの崩れ。工程の崩れにはせず、利用者に場所と 1 行で出す"""

    def test_notices(self):
        im = Image.new("RGB", (300, 200), "white")
        d = ImageDraw.Draw(im)
        for i in range(3):
            d.ellipse([20 + i * 95, 90, 100 + i * 95, 170], outline=(20, 20, 20), width=4)
        n = sc.notices(im, "a red bicycle, side view")
        self.assertEqual(len(n), 3)
        self.assertTrue(all(x["box"] and "かもしれない" in x["text"] for x in n))
        self.assertEqual(sc.check(im, "a red bicycle, side view")["flaws"], [])   # 多い車輪は崩れにしない（気づくだけ）
        t = sc.notices(im, "a fox in a forest", {"multiple tails": 0.3, "holding": 0.0})
        self.assertTrue(any("尾" in x["text"] for x in t))
        self.assertEqual(sc.notices(im, "a nine-tailed fox, multiple tails", {"multiple tails": 0.9}), [])   # 頼んだ物は数えない
        self.assertEqual(sc.notices(im, "1girl, solo", {"extra arms": 0.9}), [])   # 人物の流れは変えない
        h = sc.notices(im, "a robot holding a cup", {"holding": 0.05})
        self.assertTrue(any("持ち物" in x["text"] for x in h))

    def test_shown_separately(self):
        src = (Path(__file__).resolve().parents[1] / "atelier" / "app" / "window" / "ai_results.py").read_text(encoding="utf-8")
        self.assertIn('"直せていない崩れ: "', src)
        self.assertIn('"気づいただけ: "', src)
        ph = (Path(__file__).resolve().parents[1] / "atelier" / "ai" / "phases.py").read_text(encoding="utf-8")
        self.assertIn('"notices": notice', ph)


class TouchingTest(unittest.TestCase):
    def test_touching_cups_are_notice_not_flaw(self):
        """触れ合う 2 つのカップは塊では 1 つ。崩れにせず気づくだけにする（正しい絵を描き直させない）"""
        im = Image.new("RGB", (300, 200), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([40, 50, 150, 160], fill=(60, 60, 60))
        d.rectangle([150, 50, 260, 160], fill=(70, 70, 70))
        self.assertEqual(sc.check(im, "two coffee cups, white background")["flaws"], [])
        self.assertTrue(any("足りないかもしれない" in n["text"] for n in sc.notices(im, "two coffee cups, white background")))


if __name__ == "__main__":
    unittest.main()
