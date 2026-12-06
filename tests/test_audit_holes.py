"""監査で見つかった穴（F66）の試験。どれも直す前の作りで落ち、直したあとに通ることを確かめた。

1. 進まなかった直しの数え（no_progress）は工程と項目の組ごと。前の工程で尽きた項目は後の工程で 1 回だけ試し、後の工程で初めて出た崩れは直す。
   絵が変わらない直し（空振り）も進まなかった直しに数えて次の手へ進み、無限には回らない
2. 精度優先で描いている途中に、キャンバスへ出すのはラフ画とアタリの線と線画から先の絵だけ（拡散の途中の絵・目的は出さない）
3. 工程の検品が見つけた崩れを黙って捨てない（その工程で直さない物は「この工程では直さない」として知らせと記録に出す）
4. 読めない検品を「崩れなし」と出さない
5. 「足りない」の「足」で、手・顔の崩れを足の項目に入れない
6. 透け・頼んでいない文字・左右で違う目の色・端の縦の筋を見つける（atelier/qc/picture_flaws.py）
7. マージ前に流す .claude/hooks/test.sh と CI の regression が、torch の要らない試験を全部流す
8. scripts/unmerged_fixes.py が、コミットの題の語に頼らず main に無い変更を全部挙げる
"""
import os
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_phases import HAND, CLEAN_HAND, Painter  # noqa: E402

_THUMB = mock.patch.object(phases, "THUMB_SHAPE", False)


def setUpModule():
    # tests/test_phases.py と同じく、ラフ画の形の描き直し（tests/test_atari_first.py が見る）は切って、アタリから後を見る
    _THUMB.start()


def tearDownModule():
    _THUMB.stop()


POINTS = {"left_eye": (0.45, 0.15), "right_eye": (0.55, 0.15), "nose": (0.5, 0.18), "left_ear": (0.4, 0.15),
          "left_shoulder": (0.4, 0.27), "right_shoulder": (0.6, 0.27)}


def make_checks(body_bad=(), body_readable=True, hands=None, body_reason=None):
    """体の検品は body_bad を返し続け、手は hands（既定は崩れなし）を返す偽の検品"""
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            out = {"readable": body_readable, "bad": list(body_bad), "avoid": []}
            if body_reason:
                out["reason"] = body_reason
            return out

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {k: (x * w, y * h) for k, (x, y) in POINTS.items()}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return dict(hands or CLEAN_HAND)
    return C


def run(painter, checks, prompt="1girl, red scarf", size=(64, 96), **kw):
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, size, Path(d) / "k", say=said.append, checks=checks, **kw)
    return got, said


def mends(got, item=None):
    return [m for r in got["history"] for m in r.get("mends", []) if item is None or m.get("item") == item]


class NoProgressPerPhaseTest(unittest.TestCase):
    """1. 数えは工程と項目の組ごと。前の工程で手を替え尽くした崩れは、後の工程では 1 回（SPENT_TRIES）だけ試す。
    項目ごとに持ち越すと後の工程の直しを 1 度も試さずに諦め、工程ごとに数え直すだけだと、アタリで 3 回進まずに諦めた崩れを
    後の工程でもう一度 3 回ずつ直した（本物の模型では 1 回 11〜13 分。docs/knowledge/tech/pro-time-restore.md）。
    後の工程で初めて出た崩れは、その工程で NO_PROGRESS 回まで直す（前の工程で数えていないので、試す前に諦めない）"""

    def test_item_given_up_earlier_is_tried_once_later(self):
        got, said = run(Painter(), make_checks(body_bad=["体が崩れている"]))
        other = mends(got, items.OTHER)
        self.assertEqual(len([m for m in other if m["phase"] == "アタリ"]), phases.NO_PROGRESS, other)
        later = Counter(s_["phase"] for s_ in got["plan"] if s_.get("kind") == "recheck" and s_.get("status") == "done"
                        and s_.get("item") == items.OTHER and s_["phase"] > phases.NAMES.index("アタリ"))
        self.assertTrue(later, "後の工程で 1 度も試していない")
        self.assertFalse({k: v for k, v in later.items() if v > phases.SPENT_TRIES}, later)   # 尽きた崩れを後の工程で繰り返さない
        self.assertTrue([s for s in said if "「アタリ」の「ほかの崩れ」は直りませんでした" in s])
        line_start = next(k for k, s in enumerate(said) if s.startswith("工程 ") and "「線画" in s)
        tried = next(k for k, s in enumerate(said) if k > line_start and "「線画／直す ほかの崩れ」" in s)
        gave_up = next(k for k, s in enumerate(said) if k > line_start and "「線画」の「ほかの崩れ」は直りませんでした" in s)
        self.assertLess(tried, gave_up)   # 試す前に諦めない
        self.assertIn("1 回だけ", said[gave_up])
        self.assertTrue(got["left"])   # 黙って通さず、残った崩れとして出す
        self.assertFalse(got["complete"])

    def test_flaw_first_found_in_a_later_phase_is_mended_there(self):
        now = [""]
        said = []

        def say(m):
            said.append(m)
            if m.startswith("工程 ") and "「" in m:
                now[0] = m.split("「", 1)[1].split("」", 1)[0]

        class Late(make_checks()):
            @staticmethod
            def body(image, prompt, tags=None):
                late = now[0].startswith("線画") and not any("「線画」の「ほかの崩れ」" in x or "線画／直す" in x for x in said)
                return {"readable": True, "bad": ["体が崩れている"] if late else [], "avoid": []}
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=say, checks=Late)
        other = mends(got, items.OTHER)
        self.assertTrue(other, [x for x in said if "ほかの崩れ" in x])
        self.assertEqual({m["phase"] for m in other}, {"線画"})
        self.assertFalse([x for x in said if "は直りませんでした" in x and "ほかの崩れ" in x])

    def test_unchanged_mend_is_not_counted_as_tried_and_ends(self):
        class Idle(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                return image.convert("RGB")   # 何度直しても絵が変わらない
        got, said = run(Idle(), make_checks(body_bad=["体が崩れている"]))
        atari = [m for m in mends(got, items.OTHER) if m["phase"] == "アタリ"]
        # 空振りは進まなかった直しに数え（0.1.67 と同じ）、強さと種を替えた次の手で直し直す。NO_PROGRESS 回で手が尽きる。
        # 空振りを別枠（6 回）で数えると、本物の模型では絵の変わらない 1 回 11〜13 分の直しが 6 回続いた
        self.assertEqual(len(atari), phases.NO_PROGRESS, [m["strength"] for m in atari])
        self.assertTrue(all(not m["changed"] for m in atari))
        self.assertEqual(len({m["mend"] for m in atari}), phases.NO_PROGRESS)   # 毎回、次の段の手（同じ手を繰り返さない）
        gave_up = [s for s in said if "「アタリ」の「ほかの崩れ」は直りませんでした" in s]
        self.assertTrue(gave_up)
        self.assertIn(f"{phases.NO_PROGRESS} 回続けて手を替えても", gave_up[0])   # 進まなかった直しとして知らせる
        self.assertEqual(len(got["phases"]), len(phases.PHASES))      # 工程は最後まで進む


class NoRoughOnCanvasTest(unittest.TestCase):
    """2. 描いている途中にキャンバスへ出るのは、描けたラフ画とアタリの線（鉛筆の線のレイヤー）と、線画から先の工程の絵だけ。
    目的の工程の絵と、ラフ画・アタリの模型の拡散の途中の絵（印の無い絵）は出さない（利用者の決まり、2026-12-05 に
    「ラフ画とアタリは出さない」から置き換えた）"""

    def test_rough_and_atari_lines_but_no_midway(self):
        shown = []

        def show(im):
            shown.append(dict(im.info.get(phases.PHASE_TAG) or {"phase": now[0], "untagged": True}))
        now = [""]

        def say(m):
            if m.startswith("工程 ") and "「" in m:
                now[0] = m.split("「", 1)[1].split("」", 1)[0]
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d), say=say, checks=make_checks(), on_preview=show)
        self.assertTrue(shown)
        early = [s for s in shown if str(s.get("phase", "")).startswith(("ラフ画", "アタリ", "目的"))]
        self.assertTrue([s for s in early if s.get("phase") == "ラフ画" and not s.get("untagged")], early)
        self.assertTrue([s for s in early if s.get("phase") == "アタリ" and not s.get("untagged")], early)
        self.assertEqual([s for s in early if s.get("untagged") or s.get("phase") == "目的"], [])   # 拡散の途中の絵・目的は出さない
        self.assertEqual({s["layer"] for s in early}, {"ラフ画", "アタリ"})
        self.assertEqual(phases.SHOW_FROM, "ラフ画")

    def test_window_puts_atari_on_its_layer_and_drops_purpose(self):
        from PIL import Image
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from tests.test_editing import app
        qapp = app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), Painter(), d))
        self.addCleanup(lambda: (setattr(w, "dirty", False), w.close()))
        before = [l.name for l in w.canvas.layers]
        w.thread = object()
        im = Image.new("RGB", (64, 64), (10, 10, 10))
        im.info[phases.PHASE_TAG] = {"phase": "目的", "no": 1, "need": 30, "total": 1}
        w.show_preview(im)
        qapp.processEvents()
        self.assertEqual([l.name for l in w.canvas.layers], before)   # 目的の絵でレイヤーを足さない
        im = Image.new("RGB", (64, 64), "white")
        for x in range(10, 54):
            im.putpixel((x, 32), (20, 20, 20))
        im.info[phases.PHASE_TAG] = {"phase": "アタリ", "no": 3, "need": 30, "total": 2, "layer": "アタリ"}
        w.show_preview(im)
        qapp.processEvents()
        if getattr(w, "_phase_player", None) is not None:
            w._phase_player.finish()
        w.thread = None
        self.assertEqual([l.name for l in w.canvas.layers], before + ["アタリ"])   # アタリの線は新規レイヤー「アタリ」に描く


class NothingDroppedTest(unittest.TestCase):
    """3. 工程の covers に無い項目の崩れ、ラフ画からアタリへ渡した崩れ、線画が測った手の崩れを黙って捨てない"""

    def setUp(self):
        self.got, self.said = run(Painter(), make_checks(hands=HAND))

    def summary(self, name):
        return [s for s in self.said if s.startswith(f"「{name}」の検品:")]

    def test_line_phase_reports_hand_flaw_it_does_not_fix(self):
        lines = self.summary("線画")
        self.assertTrue(lines)
        self.assertNotIn("崩れは見つかりませんでした", lines[-1])
        self.assertIn("この工程では直さない", lines[-1])
        row = next(r for r in self.got["history"] if r["phase"] == "線画")
        self.assertTrue(any("手 1" in x for x in row["deferred"]), row["deferred"])

    def test_thumbnail_handover_is_reported(self):
        # ラフ画で形を確かめる作り（THUMB_SHAPE）で、種を替えても同じ土台しか描かない模型（この偽の画家）は、
        # ラフ画を描き直せず、崩れをアタリで確かめる物の一覧へ渡す。前は渡したあと崩れを空にして「見つかりませんでした」と出した
        with mock.patch.object(phases, "THUMB_SHAPE", True):
            _got, said = run(Painter(), make_checks(hands=HAND))
        thumbs = [s for s in said if s.startswith("「ラフ画」の検品:")]
        self.assertTrue(thumbs)
        self.assertNotIn("崩れは見つかりませんでした", thumbs[-1])
        self.assertIn("アタリで確かめて直す", thumbs[-1])

    def test_finish_flaw_is_left_unresolved(self):
        # 仕上げで見つけた手の崩れは、後で直す工程が無いので、残った崩れとして最後に出す（完成にしない）
        self.assertTrue(any(x.startswith("仕上げ: 手 1") for x in self.got["left"]), self.got["left"])
        self.assertFalse(self.got["complete"])


class UnreadableIsNotCleanTest(unittest.TestCase):
    """4. 読めない検品を「崩れなし」と出さない"""

    def test_line_phase_body_unreadable_is_reported(self):
        got, said = run(Painter(), make_checks(body_readable=False, body_reason="体の検品の部品がありません"))
        lines = [s for s in said if s.startswith("「線画」の検品:")]
        self.assertTrue(lines)
        self.assertIn("読めなかった検品", lines[-1])
        row = next(r for r in got["history"] if r["phase"] == "線画")
        self.assertTrue(row["unread"])

    def test_bleed_unreadable_is_not_clean(self):
        with mock.patch.object(pt, "bleed", lambda _im: {"readable": False, "boxes": [], "count": 0, "share": 0.0}):
            got, said = run(Painter(), make_checks())
        checks = [s for s in said if s.startswith("「下塗り／確かめる 色のにじみ」")]
        self.assertTrue(checks)
        self.assertNotIn("崩れは見つかりませんでした", checks[-1])
        self.assertTrue(any("色のにじみ" in x and "検品できませんでした" in x for x in got["left"]), got["left"])

    def test_water_unreadable_is_not_clean(self):
        got, said = run(Painter(), make_checks(), prompt="1girl, lake")
        checks = [s for s in said if s.startswith("「ハイライト／確かめる 水の光」")]
        self.assertTrue(checks)
        self.assertNotIn("崩れは見つかりませんでした", checks[-1])
        self.assertFalse(got["complete"])


class ItemOfTest(unittest.TestCase):
    """5. 「足りない」の「足」で振り分けない。頭の部位で決める"""

    def test_items(self):
        cases = {"手 2: 指が足りない（親指の外に 3 本。4 本のはず）": "手", "顔 1: 目が足りない": "顔", "顔: 目が足りない": "顔",
                 "手: 指が足りない": "手", "目が足りない": "顔", "指が足りない（親指の外に 3 本）": "手",
                 "足 1: 指が 6 本": "足", "重心が足の上に無い（0.7）": "重心と等身", "足 2: 指を数えられない": "足",
                 "透けている所がある（脚の輪郭が背景に溶けている。縦 120 画素）": "透け", "左右の目の色が違う（差 50）": "目の色",
                 "画面の端に縦の筋がある（2 か所、筋の割合 0.5）": "端の筋", "署名のような崩れた文字がある（1 行）": "文字"}
        for text, want in cases.items():
            self.assertEqual(items.item_of(text), want, text)


def sign(im, x, y, size, text="SVSE2026", fill=(60, 50, 45)):
    """署名のような文字の行を描く（1 字ずつ、太めの線で。本物の絵の崩れた文字は太く、字が離れていた）"""
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(im)
    f = ImageFont.load_default(size=size)
    for k, ch in enumerate(text):
        d.text((x + k * int(size * 0.95), y), ch, fill=fill, font=f, stroke_width=1, stroke_fill=fill)
    return im


def _scene(size=(512, 768), seed=0):
    """壁と床の背景に、人物の形（脚つき）を置いた絵と、その部位分け"""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", size, (196, 170, 140))
    d = ImageDraw.Draw(im)
    d.rectangle([0, int(h * 0.9), w, h], fill=(150, 120, 95))
    parts = np.zeros((h, w), np.uint8)
    pm = Image.fromarray(parts)
    pd = ImageDraw.Draw(pm)
    body = [w * 0.38, h * 0.2, w * 0.62, h * 0.55]
    d.rectangle(body, fill=(30, 35, 60), outline=(10, 10, 10), width=2)
    pd.rectangle(body, fill=4)
    legs = []
    for x0 in (w * 0.41, w * 0.52):
        leg = [x0, h * 0.55, x0 + w * 0.07, h * 0.88]
        legs.append(leg)
        d.rectangle(leg, fill=(240, 205, 190), outline=(60, 40, 40), width=2)
        pd.rectangle(leg, fill=12 if x0 < w / 2 else 13)
    return im, np.asarray(pm), legs


class PictureFlawsTest(unittest.TestCase):
    """6. 絵の面の崩れの物差し（本物の絵の数字は docs/knowledge/picture-flaws.md）"""

    def test_see_through_found_and_not_on_outlined_legs(self):
        from PIL import ImageDraw
        from atelier.qc import picture_flaws as pf
        im, parts, legs = _scene()
        ok = pf.see_through(im, parts)
        self.assertTrue(ok["readable"])
        self.assertFalse(ok["bad"], ok)
        # 脚の下半分を、輪郭なしで背景の色に寄せる（脚が透けて背景が見える）
        d = ImageDraw.Draw(im)
        for x0, y0, x1, y1 in legs:
            d.rectangle([x0 - 2, (y0 + y1) / 2, x1 + 2, y1], fill=(205, 178, 150))
        got = pf.see_through(im, parts)
        self.assertTrue(got["bad"], got)
        self.assertFalse(pf.see_through(im, None)["readable"])   # 部位分けが無ければ読めない（崩れなしにしない）

    def test_stray_text_found_and_not_on_clean_picture(self):
        from atelier.qc import picture_flaws as pf
        im, _p, _l = _scene()
        self.assertEqual(pf.stray_text(im)["boxes"], [])
        sign(im, 300, 700, 14, "GTAFSORVSE2026")
        got = pf.stray_text(im)
        self.assertTrue(got["boxes"], got)
        x0, y0, x1, y1 = got["boxes"][0]
        self.assertTrue(295 <= x0 and y0 >= 695 and y1 <= 725, got)
        self.assertTrue(pf.wants_text("a sign with text"))
        self.assertFalse(pf.wants_text("1girl, red scarf"))

    def test_edge_streaks(self):
        import numpy as np
        from PIL import Image
        from atelier.qc import picture_flaws as pf
        im, _p, _l = _scene()
        self.assertEqual(pf.edge_streaks(im)["boxes"], [])
        a = np.asarray(im).copy()
        rng = np.random.default_rng(1)
        cols = rng.integers(150, 230, size=(1, 50, 1))
        a[300:700, :50] = np.repeat(cols, 400, axis=0).repeat(3, axis=2)   # 縦に引き伸ばした筋
        got = pf.edge_streaks(Image.fromarray(a))
        self.assertTrue(got["boxes"], got)
        self.assertTrue(all(b[0] == 0 for b in got["boxes"]))
        # 端にくっきりした柱が 1 本立つだけなら筋にしない
        b = np.asarray(im).copy()
        b[:, 20:30] = (90, 70, 50)
        self.assertEqual(pf.edge_streaks(Image.fromarray(b))["boxes"], [])

    def test_eye_colors(self):
        from PIL import Image, ImageDraw
        from atelier.qc import picture_flaws as pf

        def face(c1, c2):
            im = Image.new("RGB", (200, 160), (240, 215, 200))
            d = ImageDraw.Draw(im)
            for (x, y), c in (((70, 80), c1), ((130, 80), c2)):
                d.ellipse([x - 10, y - 12, x + 10, y + 12], fill=c)
                d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(20, 15, 15))
            return im
        pts = {"left_eye": (70, 80), "right_eye": (130, 80)}
        same = pf.eye_colors(face((150, 70, 30), (150, 70, 30)), pts)
        self.assertTrue(same["readable"] and not same["bad"], same)
        odd = pf.eye_colors(face((150, 70, 30), (40, 70, 150)), pts)
        self.assertTrue(odd["readable"] and odd["bad"], odd)
        off = pf.eye_colors(face((150, 70, 30), (150, 70, 30)), {"left_eye": (70, 80), "right_eye": (130, 140)})
        # 点が肌に乗った絵を、目の色の違いと読み違えない（絵の中の瞳を見つけ直せれば、その色で比べて読める）
        self.assertFalse(off.get("bad"), off)

    def test_finish_flags_and_fills_stray_text(self):
        class TextPainter(Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                return sign(im, int(im.width * 0.68), 20, 13, fill=(60, 60, 60))   # 右上の紙の所に、頼んでいない文字
        got, said = run(TextPainter(), make_checks(), size=(256, 384))
        text_mends = mends(got, "文字")
        self.assertTrue(text_mends, [s for s in said if "文字" in s][:5])
        self.assertTrue(all(m["mend"] == "文字を背景で埋める" for m in text_mends))   # 模型で描き直さない
        from atelier.qc import picture_flaws as pf
        self.assertEqual(pf.stray_text(got["image"])["boxes"], [])


class TestNetTest(unittest.TestCase):
    """7. マージ前の試験（.claude/hooks/test.sh）と CI の regression が、空ではなく torch の要らない試験の全部を流す"""

    def test_hook_runs_tests(self):
        text = (ROOT / ".claude" / "hooks" / "test.sh").read_text(encoding="utf-8")
        self.assertIn("scripts/run_tests.py", text)
        body = [line for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
        self.assertGreater(len(body), 8, body)   # 前は cd と exit 0 だけの空の試験だった
        self.assertIn("exit 2", text)

    def test_ci_runs_all(self):
        import yaml
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / "atelier-e2e.yml").read_text(encoding="utf-8"))
        runs = " ".join(s.get("run", "") for s in wf["jobs"]["regression"]["steps"])
        self.assertIn("scripts/run_tests.py", runs)

    def test_runner_picks_related_tests(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import run_tests
        got = run_tests.related(["atelier/qc/picture_flaws.py", "tests/test_stall.py"])
        self.assertIn("test_audit_holes", got)
        self.assertIn("test_stall", got)


class UnmergedListTest(unittest.TestCase):
    """8. コミットの題の語に頼らず、main に無い変更を全部挙げる"""

    def test_lists_commit_without_fix_words(self):
        with TemporaryDirectory() as d:
            def git(*a):
                subprocess.run(["git", *a], cwd=d, check=True, capture_output=True,
                               env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid"))
            git("init", "-q", "-b", "main")
            Path(d, "a.py").write_text("x = 1\n", encoding="utf-8")
            git("add", "a.py")
            git("commit", "-q", "-m", "始め")
            git("checkout", "-q", "-b", "claude/WORK")
            Path(d, "a.py").write_text("x = 1\nadmitted = gate_the_output(before, after)\n", encoding="utf-8")
            git("commit", "-q", "-am", "Pro モードの出力を 1 つの門に通す")   # 「直す」などの語が無い題
            out = subprocess.run([sys.executable, str(ROOT / "scripts" / "unmerged_fixes.py"), "claude/WORK", "--base", "main"],
                                 cwd=d, capture_output=True, text=True).stdout
        self.assertIn("門に通す", out)


if __name__ == "__main__":
    unittest.main()
