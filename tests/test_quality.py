"""絵の質に関わる、模型の外の処理の試験。

- 背景を頼まれなかったときに場面を足す（背景がワンパターンにならない）
- 描かれなかった頼みを、次の回で描く言葉の前に出す
- 手・足・顔の直しで崩れが増えたら、崩れの一番少ない絵に戻す（1 つの模型でも 2 段でも）
- 2 段で描く流れも、検品を通らなければ種を変えて構図から描き直す
- 2 段の直しで、囲みの外の画素を 1 画素も変えない
- 指の向きによらず指を数え、数えられない手・読めない顔を崩れとして扱う
- 実際の絵（library/ の絵）で、読めない手を「読めなかった」の 1 行で隠さず、小さな顔を見逃さない

模型は読まない（描く所は偽物に替える）。実際の絵の検品は、手元に検品の模型があるときだけ通す。
"""
import json
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402,F401   # 工程の試験で後から読むと numpy の二重読み込みで落ちるので、先に読んでおく

from atelier.ai import engine
from atelier.qc import hand_check as handcheck
from atelier.ai import two_stage as twostage  # noqa: E402
import hands  # noqa: E402
from atelier.ai import finishers  # noqa: E402

SDXL = "Laxhar/noobai-XL-Vpred-1.0"   # 範囲の直しができる世代（sdxl）の模型
LIB = ROOT / "library" / "feedback"


class Background(unittest.TestCase):
    def test_no_scene_added_when_not_asked(self):
        self.assertEqual(engine.vary_background("1girl, solo, smile", 7), "1girl, solo, smile")   # 頼みをそのまま渡す

    def test_keeps_asked_background(self):
        for p in ("1girl, white background", "1girl, simple background", "1girl, beach, sunset", "1girl, indoors"):
            out = engine.vary_background(p, 3)
            self.assertTrue(out.startswith(p), out)   # 頼んだ背景は残し、場所は足さない（ほかの項目は足す）
            from atelier.ai.variety import PLACES
            self.assertFalse(any(tag in out for tag, _s in PLACES), out)

    def test_same_for_every_seed(self):
        self.assertEqual({engine.vary_background("1girl", s) for s in range(40)}, {"1girl"})
        self.assertEqual(engine.vary_background("1girl", 5), engine.vary_background("1girl", 5))

    def test_sentence_form(self):
        self.assertEqual(engine.vary_background("A girl smiling.", 1, tags=False), "A girl smiling.")


class Emphasize(unittest.TestCase):
    def test_missing_does_not_move_forward(self):
        # 描かれていない物があっても、頼みの並びは変えない（頭へ動かすと頼みの効き方が変わる）。
        # 呼び出し元（2 段の描き直し、Pro モードの服・髪・持ち物の直し）の経路は tests/test_request_order.py が見る
        p = "1girl, solo, smile, red dress, holding umbrella"
        self.assertEqual(engine.emphasize(p, ["holding umbrella", "red dress"]), p)

    def test_nothing_missing(self):
        self.assertEqual(engine.emphasize("1girl, smile", []), "1girl, smile")
        self.assertEqual(engine.emphasize("1girl, smile", ["hat"]), "1girl, smile")


class FakePainter:
    model = SDXL
    stop = False
    avoid = ""

    def __init__(self):
        self.prompts, self.redraws = [], 0

    def paint(self, prompt, seed, **kw):
        self.prompts.append((prompt, seed))
        return Image.new("RGB", (64, 64), (seed % 255, 0, 0))

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        self.redraws += 1
        return Image.new("RGB", image.size, (0, self.redraws, 0))


def hand_result(n):
    return {"readable": True, "bad": [f"手 1: 崩れ {i}" for i in range(n)],
            "hands": [{"box": [10, 10, 30, 30], "bad": ["x"] * n, "seen": True}] if n else
                     [{"box": [10, 10, 30, 30], "bad": [], "seen": True}], "feet": [], "faces": []}


def run_two_stage_fix(img, check, inpaint_image, prompt="1girl"):
    """2 段の手の直し（two_stage.fix_hands）を偽の inpaint で回す。
    inpaint_image(image) が描き直しの絵を返す。戻り値は (返った絵, inpaint へ渡った kwargs の列, 直しの記録)"""
    try:
        import torch  # noqa: F401
    except ImportError:
        raise unittest.SkipTest("torch が無い")
    calls = []

    class FakeInpaint:
        def __init__(self, **kw):
            pass

        def __call__(self, image, mask_image, width, height, **kw):
            calls.append(kw)
            return types.SimpleNamespace(images=[inpaint_image(image)])

    diffusers = types.ModuleType("diffusers")
    diffusers.StableDiffusionXLInpaintPipeline = FakeInpaint
    pipe = types.SimpleNamespace(components={})
    with TemporaryDirectory() as t, mock.patch.dict(sys.modules, {"diffusers": diffusers}), \
            mock.patch.object(handcheck, "check", side_effect=check):
        out = twostage.fix_hands(pipe, img, prompt, "", 1, 4, 5.0, Path(t), "v")
        rounds = json.loads((Path(t) / "fix-rounds-v.json").read_text(encoding="utf-8"))
    return out, calls, rounds


def phases_checks(hands):
    """体・構図・頼んだ物は合格させ、手の検品だけ hands(image) で決める検品（tests/test_phases.py の形）"""
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                    "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                    "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return hands(image)
    return C


def run_phases(hands, painter=None, prompt="1girl, red scarf"):
    """工程（phases.draw）を偽の検品と偽の描き手で通し、(結果, 描き手, 知らせの列) を返す"""
    from atelier.ai import phase_tools as pt
    from atelier.ai import phases
    from tests.test_phases import Painter
    painter = painter or Painter()
    said = []
    with TemporaryDirectory() as t, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, (64, 96), Path(t) / "k", say=said.append, checks=phases_checks(hands))
    return got, painter, said


class FixKeepsBest(unittest.TestCase):
    """直しで崩れが増えたら、崩れの一番少ない絵に戻す。前は engine の _fix_hands で確かめていたが、
    その直しは本体から取り除いたので、同じ「一番良い絵を返す」作りの 2 段の直し（two_stage.fix_hands）で確かめる"""

    def test_worse_fix_is_undone(self):
        # 描いた絵は崩れ 2 件。直すと 5 件に増え、その次からは 3 件のまま。崩れ 2 件の元の絵を返す
        counts = {}

        def check(image, asked=""):
            key = image.getpixel((20, 20))   # 枠の中心。描き直しで色が変わる所
            if key not in counts:
                counts[key] = 2 if not counts else (5 if len(counts) == 1 else 3)
            return hand_result(counts[key])
        n = {"i": 0}

        def inpaint(image):
            n["i"] += 1
            return Image.new("RGB", image.size, (0, n["i"], 0))
        first = Image.new("RGB", (64, 64), (9, 9, 9))
        out, calls, rounds = run_two_stage_fix(first, check, inpaint)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(first)))   # 崩れの一番少ない元の絵を返す
        self.assertEqual(rounds[0]["bad"], hand_result(2)["bad"])
        self.assertGreaterEqual(len(calls), 2)   # 悪くなっても 1 回で諦めず、強さを替えて試す

    def test_better_fix_is_used(self):
        def check(image, asked=""):
            return hand_result(0 if image.getpixel((20, 20))[1] >= 1 else 2)
        out, calls, rounds = run_two_stage_fix(Image.new("RGB", (64, 64)), check,
                                               lambda image: Image.new("RGB", image.size, (0, 1, 0)))
        self.assertGreaterEqual(out.getpixel((20, 20))[1], 1)   # 直した絵が返る
        self.assertEqual(rounds[-1]["bad"], [])


class FixUnreadableCheck(unittest.TestCase):
    """手の検品が読めない（部品が無い）とき、読めなかったことを「崩れなし」にしない。
    前は _fix_hands が「崩れ 0 件の回」を記録しないことを確かめていた（読めなかった回が記録に残ると、
    直った物として検品し直され、最初に見つけた崩れが消えて通ったことになっていた）。
    _fix_hands は取り除き、担い手の工程（phases）では、読めない検品は「検品できませんでした」という
    崩れとして残り、完成にはならないことを確かめる"""

    def test_unreadable_hand_check_is_not_a_pass(self):
        unreadable = {"readable": False, "bad": [], "hands": [], "feet": [], "faces": [],
                      "reason": "検品の部品がありません"}
        got, _painter, _said = run_phases(lambda image: dict(unreadable))
        self.assertFalse(got["complete"])
        self.assertTrue(any("検品できませんでした" in f for f in got["left"]), got["left"])


class AskedComesFirst(unittest.TestCase):
    def test_draws_once_with_request_as_is(self):
        painter = FakePainter()
        with TemporaryDirectory() as t:
            studio = engine.Studio(painter=painter, out=Path(t))
            studio.way = "one"
            asked = iter([{"readable": True, "missing": ["holding umbrella"], "extra": []},
                          {"readable": True, "missing": [], "extra": []}])

            # 前は _fix_hands を偽物に替えて「直しが呼ばれても描くのは 1 回」を確かめていた。
            # _fix_hands は本体から取り除き、AI モードの描く流れは直しを呼ばない作りになったので、
            # 替える物は無い（呼ばれれば AttributeError で落ちる）。確かめるのは描く回数と言葉だけ
            with mock.patch("atelier.qc.request_check.check", side_effect=lambda *a, **k: next(asked)), \
                    mock.patch.object(studio, "_inspect"):
                studio.draw("1girl, solo, smile, holding umbrella", 4)
        self.assertEqual(len(painter.prompts), 1)   # 描くのは 1 回。検品で描き直しを繋げない
        self.assertEqual(painter.prompts[0][0], "1girl, solo, smile, holding umbrella")   # 頼みをそのまま渡す


class TwoStageRedraws(unittest.TestCase):
    def test_two_stage_draws_once(self):
        calls = []

        def run(sentence, tags, seed, comp, render, size, keep, variant, say=None, stopped=None, negative=""):
            calls.append((sentence, tags, seed))
            keep.mkdir(parents=True, exist_ok=True)
            p = keep / f"3-{variant['name']}-s{seed}.png"
            Image.new("RGB", (32, 32)).save(p)
            passed = len(calls) == 2
            (keep / f"result-{variant['name']}.json").write_text(json.dumps(
                {"passed": passed, "checked": True, "bad": [] if passed else ["手 1: 指が多い"],
                 "missing": [] if passed else ["red dress"]}), encoding="utf-8")
            return p
        comp = types.SimpleNamespace(name="c", repo="c/c")
        render = types.SimpleNamespace(name="r", repo="r/r")
        with TemporaryDirectory() as t:
            studio = engine.Studio(painter=FakePainter(), out=Path(t))
            with mock.patch.object(twostage, "run_stages", side_effect=run), mock.patch.object(studio, "_inspect"):
                tags, saved = studio._draw_two("1girl, smile, red dress", 10, (comp, render), "", None, lambda m: None, None)
            meta = finishers.sidecar(saved)
        self.assertEqual(len(calls), 2)   # 検品を通るまで描き直し、通ったら止める（回数では切らない）
        self.assertEqual(calls[0][1], "1girl, smile, red dress")   # 頼みのまま
        self.assertEqual(len(meta["redraws"]), 2)
        self.assertTrue(meta["passed"])

    def test_stops_when_not_checked(self):
        def run(sentence, tags, seed, comp, render, size, keep, variant, say=None, stopped=None, negative=""):
            keep.mkdir(parents=True, exist_ok=True)
            p = keep / f"3-{variant['name']}-s{seed}.png"
            Image.new("RGB", (32, 32)).save(p)
            return p   # 検品の結果を残さない（検品の部品が無い）
        ns = types.SimpleNamespace(name="x", repo="x/x")
        with TemporaryDirectory() as t:
            studio = engine.Studio(painter=FakePainter(), out=Path(t))
            with mock.patch.object(twostage, "run_stages", side_effect=run) as m, mock.patch.object(studio, "_inspect"):
                studio._draw_two("1girl", 1, (ns, ns), "", None, lambda m: None, None)
        self.assertEqual(m.call_count, 1)


class TwoStageFixOutside(unittest.TestCase):
    def test_outside_mask_unchanged_and_best_kept(self):
        """2 段の直し（twostage.fix_hands）で、囲みの外の画素は 1 画素も変わらない。直しで崩れが増えれば元の絵を返す"""
        try:
            import torch  # noqa: F401
        except ImportError:
            self.skipTest("torch が無い")
        src = Image.fromarray(np.random.RandomState(0).randint(0, 255, (128, 96, 3), dtype=np.uint8))
        seen = []

        class FakeInpaint:
            def __init__(self, **kw):
                pass

            def __call__(self, image, mask_image, width, height, **kw):
                # 形（きめ）を残したまま少しだけ明るくする描き直し。真っ白な塗りつぶしは、
                # 直しの採用の門（engine.flaws）が形を壊す直しとして弾くようになったので使わない
                brighter = Image.fromarray(np.clip(np.asarray(image).astype(int) + 3, 0, 255).astype(np.uint8))
                return types.SimpleNamespace(images=[brighter])
        diffusers = types.ModuleType("diffusers")
        diffusers.StableDiffusionXLInpaintPipeline = FakeInpaint
        pipe = types.SimpleNamespace(components={})
        box = [30, 40, 60, 70]

        def check(image, asked=""):
            seen.append(image)   # 直しても崩れは 1 件のまま減らない
            return {"readable": True, "bad": ["手 1: x"], "hands": [{"box": box, "bad": ["x"], "seen": True}],
                    "feet": [], "faces": []}
        with TemporaryDirectory() as t, mock.patch.dict(sys.modules, {"diffusers": diffusers}), \
                mock.patch.object(handcheck, "check", side_effect=check), mock.patch.object(twostage, "STALL", 2):
            out = twostage.fix_hands(pipe, src, "1girl", "", 1, 4, 5.0, Path(t), "v")
            fixed = seen[1]
        self.assertIs(out, src)   # 崩れが減らなかったので元の絵
        a, b = np.asarray(src), np.asarray(fixed)
        # 囲み（枠に沿った楕円。engine.region_mask）の外は、元の絵とバイト単位で同じ
        from atelier.ai.engine import region_mask
        outside = np.asarray(region_mask(src.size, [(box, "hand")])) == 0
        self.assertTrue((a[outside] == b[outside]).all(), int((a[outside] != b[outside]).any(axis=1).sum()))
        self.assertFalse((a == b).all())   # 囲みの中は直した


SKIN, BG, LINE = (230, 180, 150), (255, 255, 255), (60, 40, 40)


def down_hand(xs, width=34):
    """下を向いた 4 本の指の作り絵と関節 21 点（腕を下に垂らした手）。上向きの作り絵を上下に返した物"""
    im = Image.new("RGB", (448, 448), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((90, 28, 360, 148), fill=SKIN)
    for x in xs:
        d.rectangle((x - width // 2, 138, x + width // 2, 328), fill=SKIN, outline=LINE, width=2)
    lm = np.zeros((21, 2))
    lm[0] = (225, 28)
    lm[1:5] = [(80, 68), (70, 108), (60, 148), (55, 188)]
    for k, x in zip((5, 9, 13, 17), xs if len(xs) == 4 else [150, 200, 250, 300]):
        lm[k:k + 4] = [(x, 148), (x, 208), (x, 268), (x, 318)]
    return im, lm


class CountAnyDirection(unittest.TestCase):
    def test_counts_hand_pointing_down(self):
        im, lm = down_hand([150, 200, 250, 300])
        r = hands.count_fingers(np.asarray(im, float), lm, np.array(SKIN, float))
        self.assertEqual(r["count"], 4, r)


def measured(im, lm):
    with mock.patch.object(hands, "landmarks", return_value=(im, lm, 0.95)):
        return hands.measure(im)[1]


class UnreadableIsBad(unittest.TestCase):
    def test_three_close_fingers_is_bad(self):
        # 親指の外に 3 本しか描かれていない手（4 本指の手）。指どうしが近く、前は「重なって隠れている」として通した
        im, lm = down_hand([170, 210, 250])
        lm[5:9] = [(170, 148), (170, 208), (170, 268), (170, 318)]
        lm[9:13] = [(195, 148), (195, 208), (195, 268), (195, 318)]
        lm[13:17] = [(225, 148), (225, 208), (225, 268), (225, 318)]
        lm[17:21] = [(250, 148), (250, 208), (250, 268), (250, 318)]
        bad = measured(im, lm)
        self.assertTrue(any(b.startswith(("指を数え", "指が足りない")) for b in bad), bad)

    def test_four_clear_fingers_have_no_count_flaw(self):
        im, lm = down_hand([150, 200, 250, 300])
        bad = measured(im, lm)
        self.assertFalse([b for b in bad if b.startswith("指")], bad)


class SmallFace(unittest.TestCase):
    def test_small_unreadable_face_is_bad_with_box(self):
        import facecheck
        kp = {"nose": (100, 60), "left_eye": (104, 56), "right_eye": (96, 56)}
        im = Image.new("RGB", (200, 300), (240, 240, 240))
        with mock.patch.object(facecheck, "_read_tags", return_value={"1girl": 0.9}):
            r = facecheck.check_face(im, keypoints=kp)
        self.assertTrue(r["bad"], r)
        self.assertIsNotNone(r["box"])

    def test_small_readable_face_is_judged(self):
        import facecheck
        kp = {"nose": (100, 60), "left_eye": (104, 56), "right_eye": (96, 56)}
        im = Image.new("RGB", (200, 300), (240, 240, 240))
        with mock.patch.object(facecheck, "_read_tags", return_value={"blue eyes": 0.8}):
            r = facecheck.check_face(im, keypoints=kp)
        self.assertTrue(r["readable"], r)
        self.assertEqual(r["bad"], [])

    def test_small_bad_face_goes_to_fix_regions(self):
        face = {"box": [90, 40, 110, 70], "readable": False, "bad": ["顔: 小さくて目を読めない（読めない顔は崩れとして直す）"]}
        with mock.patch.object(handcheck, "_face", return_value=face):
            res = handcheck._add_face({"readable": False, "bad": [], "hands": []}, Image.new("RGB", (8, 8)), "")
        self.assertEqual(handcheck.bad_regions(res), [([90, 40, 110, 70], "face")])


def checker_ready() -> bool:
    try:
        h = handcheck._hands()
        h._litert()
        return handcheck.ensure_models(fetch=False)
    except Exception:
        return False


@unittest.skipUnless(checker_ready(), "手の検品の模型か部品が手元に無い")
class RealImages(unittest.TestCase):
    """library/ の実際の絵で、崩れを見つけるかを数で確かめる"""

    def setUp(self):   # ほかの試験が止めた検品（ATELIER_CHECK=off）を、この試験の間だけ動かす
        p = mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"})
        p.start()
        self.addCleanup(p.stop)

    def test_unreadable_hands_are_not_hidden(self):
        # 傘の絵の 6 枚目は、見つけた手 3 つとも形が読めない。前は「手を読めませんでした」の 1 行で崩れを隠した
        res = handcheck.check(LIB / "hands/2026-10-20/umbrella/umbrella-6-s46.jpg", fetch=False)
        hand_bad = [b for b in res["bad"] if b.startswith("手 ")]
        self.assertGreaterEqual(len(hand_bad), 2, res["bad"])
        line = handcheck.summary(res)
        self.assertIn("崩れ", line)
        self.assertNotIn("読めませんでした", line)
        self.assertEqual(len([r for r in handcheck.bad_regions(res) if r[1] == "hand"]), len(hand_bad))

    def test_rejected_hand_is_caught(self):
        # 利用者が「指が崩れた手が頭の上に浮く」で戻した絵（r87）。検品が手の崩れを見つけ、直す所に挙げる
        res = handcheck.check(LIB / "body/2026-10-26/r87/r87-armsup-s87100.jpg", fetch=False)
        self.assertTrue([b for b in res["bad"] if b.startswith("手 ")], res["bad"])
        self.assertTrue([r for r in handcheck.bad_regions(res) if r[1] == "hand"])


class FixWordsForRegions(unittest.TestCase):
    """工程の直し: 囲みの中に渡すのは、その囲みの直す内容の言葉だけ。
    依頼の文をそのまま渡すと、小さな囲みの中で場面全体を描こうとして崩れる。
    前は engine の _fix_hands で確かめていたが、その直しは取り除いたので、担い手の工程（phases）で確かめる"""

    def test_redraw_gets_fix_words_not_the_request(self):
        seen = {"n": 0}

        def hands(image):
            seen["n"] += 1
            return hand_result(2 if seen["n"] <= 4 else 0)   # 最初のうちだけ手の崩れを返す
        got, _painter, _said = run_phases(hands, prompt="1girl, red scarf, school uniform")
        words = [w for r in got["history"] for m in r.get("mends", []) if m.get("item") == "手"
                 for w in m.get("words", [])]
        self.assertTrue(words)   # 手の直しは実際に走った
        for w in words:
            self.assertIn("correct hand", w)       # 囲みの直す内容の言葉だけ
            self.assertNotIn("red scarf", w)       # 依頼の文は渡さない

    def test_face_redraw_gets_the_request(self):
        """顔の囲みには頼みの言葉を渡す。「正しい顔」とだけ渡すと、模型は髪も目の色も知らずに別の顔を描いた（B-506）"""
        seen = {"n": 0}

        def hands(image):
            seen["n"] += 1
            bad = ["目の形が崩れている"] if seen["n"] <= 4 else []
            w, h = image.size
            return {"readable": True, "bad": [f"顔 1: {x}" for x in bad], "hands": [], "feet": [],
                    "faces": [{"box": [w // 4, h // 8, w * 3 // 4, h // 2], "bad": bad, "seen": True}]}
        got, _painter, _said = run_phases(hands, prompt="1girl, red scarf, blue eyes")
        words = [w for r in got["history"] for m in r.get("mends", []) if m.get("item") == "顔"
                 for w in m.get("words", [])]
        self.assertTrue(words)   # 顔の直しは実際に走った
        for w in words:
            self.assertIn("blue eyes", w)
            self.assertNotIn("correct face", w)


class PhantomRegionFixTest(unittest.TestCase):
    """工程の直しも、主役の絵に全く重ならない検品の枠は直さない。
    背景の何も無い所を囲んで描き直すと、直しがそこに手を描いてしまう。
    前は engine の _fix_hands で確かめていたが、その直しは取り除いたので、担い手の工程（phases）で確かめる"""

    def test_region_outside_subject_is_not_redrawn(self):
        def hands(image):
            return {"readable": True, "bad": ["手 1: 指が 6 本"],
                    "hands": [{"box": [0, 0, 8, 8], "bad": ["指が 6 本"], "seen": True}],
                    "feet": [], "faces": []}

        got, painter, said = run_phases(hands)
        # 隅 (0,0)-(8,8) は白い紙で、主役の絵に重ならない。その枠を囲んだ直しは一度も走らない
        for mask in getattr(painter, "masks", []):
            self.assertEqual(int(np.asarray(mask)[0:8, 0:8].max()), 0)
        self.assertTrue(any("誤検出として直しません" in s for s in said), said)
        self.assertFalse(got["complete"])   # 直さなかった崩れは、合格にせず残った崩れとして返す
