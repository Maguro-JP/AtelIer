"""Pro モードの検品をラフ画からアタリの段階で済ませる（F58）を、偽の描き手と偽の検品で確かめる。

- アタリを描き始める前に、アタリで確かめる物の一覧（頼みの言葉とラフ画の検品の結果から）が出て、記録に残る
- 形・数の崩れは、アタリで土台の囲みの中を直して直しきる。種を替えてラフ画と土台から描き直さない（白紙から描くのは 1 回だけ）
- 手を全部試しても直らない形・数の崩れは、計画を工程 1 へ積み直さず、止めて聞かずに、残った崩れとして線画から先へ進む（設計 T）
- 線画から後で形・数の崩れが新しく出たら、その工程の出力を採らずに前の絵で進む
- 止めるで止まる。模型に渡す言葉は変わらない
"""
import json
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

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai.engine import Stopped  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter  # noqa: E402

PROMPT = "1girl, red scarf"
MARK = (1, 2, 3)   # 下塗りの出力に付ける印（左上の 1 画素）。印のある絵だけ手が崩れて見える偽の検品に使う


def base_checks(hands):
    """体・構図・頼んだ物は合格させ、手だけを hands(image) で決める検品"""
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


def counted_hands(bad_calls):
    """最初の bad_calls 回だけ手の崩れを返す（何回目かで必ず通る。試験を終わらせる）"""
    seen = {"n": 0}

    def hands(_image):
        seen["n"] += 1
        return dict(HAND) if seen["n"] <= bad_calls else dict(CLEAN_HAND)
    return hands, seen


class BasePainter(Painter):
    """ゼロから描いた絵（土台）を覚えておく描き手。偽の検品が、土台とそれ以外（アタリ）で答えを分けるのに使う"""

    def __init__(self):
        super().__init__()
        self.bases = []

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if kw.get("base") is None:
            self.bases.append(im)
        return im


WEAR_AT = (40, 60)   # 偽の検品が「マフラーが描けたか」を見る所（人物の体の中。服・髪・持ち物の所の直しで変わる）


def missing_until_drawn(painter, never=False):
    """色の絵（土台）で、体の中の 1 画素が初めの土台のままなら頼んだ物が描かれていないと返す検品。
    服・髪・持ち物の所を直すとその画素が変わり、描けたことになる（同じ絵には同じ答えを返す）。never なら直しても描かれない。
    線の絵（ラフ・線画）では色を読めないので、描けているとする"""
    seen = {"n": 0}

    class C(base_checks(lambda _im: dict(CLEAN_HAND))):
        @staticmethod
        def request(image, prompt):
            first = painter.bases[0] if painter.bases else None
            bad = False
            if first is not None and image.size == first.size and not pt.line_like(image):
                seen["n"] += 1
                bad = never or image.convert("RGB").getpixel(WEAR_AT) == first.convert("RGB").getpixel(WEAR_AT)
            return {"readable": True, "missing": ["red scarf"] if bad else [], "extra": [], "people": [], "body": []}
    return C, seen


def run(painter, C, said=None, **kw):
    said = [] if said is None else said
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=said.append, checks=C, **kw)
        kept = json.loads((Path(d) / "k" / "phases.json").read_text(encoding="utf-8"))
    return got, said, kept


class ChecklistTest(unittest.TestCase):
    def test_checklist_is_made_before_atari_is_drawn(self):
        """アタリを描き始める前に「アタリで確かめる物: …」が 1 行で出て、phases.json に残る。
        一覧には頼みの言葉（人数・頼んだ物）、大きな形の項目（体の点など）、ラフ画で見つけた崩れが入る。
        手・足・顔はアタリでは確かめない（線画・ディテール・仕上げで確かめて直す）ので、一覧に入れない"""
        state = {"n": 0}

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                state["n"] += 1
                # ラフ画の検品（1 回目）だけ、頼んだ物が描かれていないと返す
                return {"readable": True, "missing": ["red scarf"] if state["n"] == 1 else [], "extra": [], "people": [], "body": []}

        got, said, kept = run(Painter(), C)
        at = next(k for k, m in enumerate(said) if m.startswith("アタリで確かめる物: "))
        first_atari_draw = next(k for k, m in enumerate(said) if "アタリのガイドは" in m or "アタリはラフから始めます" in m)
        self.assertLess(at, first_atari_draw, said)
        line = said[at]
        for word in ("人数（1girl", "描かれていない物（red scarf", "体の点"):
            self.assertIn(word, line)
        for word in ("手（", "足（", "顔（"):
            self.assertNotIn(word, line)
        rows = kept["checklist"]
        self.assertTrue(any(r["item"] == "描かれていない物" and r["what"] == "red scarf" and r["from"] == "頼み" for r in rows), rows)
        self.assertEqual(got["checklist"], rows)
        # 一覧の項目は、アタリの確かめに全部並んでいる
        atari_items = {s["item"] for s in got["plan"] if s["phase"] == 2 and s["kind"] == "check"}
        for r in rows:
            if r["item"] in items.SHAPE_ITEMS and r["item"] != "画面の重さ":
                self.assertIn(r["item"], atari_items)

    def test_checklist_function_lists_people_and_requested_things(self):
        rows = items.checklist("2girls, holding sword, white shirt", "person", ["人数が違う: 3girls"],
                               {"hands": [{"box": [1, 2, 3, 4]}], "feet": [], "faces": [{"box": [5, 6, 7, 8]}]}, {"nose": (1, 1)})
        got = {(r["item"], r["what"]) for r in rows}
        self.assertIn(("人数", "2girls"), got)
        self.assertIn(("描かれていない物", "holding sword"), got)
        self.assertIn(("描かれていない物", "white shirt"), got)
        self.assertFalse([r for r in rows if r["item"] in ("手", "足", "顔")], rows)   # 手・足・顔はアタリで確かめない
        self.assertIn(("人数", "人数が違う: 3girls"), got)
        self.assertTrue(items.checklist_line(rows).startswith("アタリで確かめる物: 人数（2girls・"))


class AtariUntilFixedTest(unittest.TestCase):
    def test_missing_thing_is_fixed_on_the_base_at_atari(self):
        """描かれていない物は、アタリで土台の服・髪・持ち物の所の囲みの中を直して描き足し、"edits" に残る。
        白紙から描くのはラフ画の 1 回だけ（前はラフ画と土台から種を替えて描き直していた）。線画から後では直さない"""
        painter = BasePainter()
        C, _seen = missing_until_drawn(painter)
        got, said, kept = run(painter, C)
        scratch = [x[1] for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(scratch, [5], painter.log)
        edits = [e for e in got["edits"] if e["item"] == "描かれていない物"]
        self.assertEqual(len(edits), 1, got["edits"])
        self.assertEqual(edits[0]["phase"], "アタリ")
        self.assertTrue(edits[0]["box"] and edits[0]["pixels"] > 0, edits)
        self.assertEqual(kept["edits"], got["edits"])
        self.assertFalse(any("描かれていない" in f for f in got["left"]), got["left"])
        self.assertTrue(got["complete"], got["left"])
        later = {r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") in items.REQUEST_ITEMS + ("手",)}
        self.assertEqual(later - {"アタリ"}, set())
        self.assertFalse([s_ for s_ in got["plan"] if s_["phase"] == 1 and s_["kind"] == "draw" and s_.get("status") != "done"])

    def test_words_do_not_change_when_fixing(self):
        """模型に渡す言葉は、頼みの訳のまま（工程の画材の言葉も足さない）。囲みの直しにも頼みの言葉をそのまま渡す"""
        painter = BasePainter()
        C, _seen = missing_until_drawn(painter)
        got, said, _ = run(painter, C)
        self.assertTrue(got["edits"])
        allowed = {PROMPT}
        told = [m[len(phases.WORDS_NOTE):] for m in said if m.startswith(phases.WORDS_NOTE)]
        self.assertTrue(told)
        for w in told:   # 手・足・顔の囲みの直しも、決まった直しの言葉に置き換えず、頼みの訳のまま（画材の言葉も足さない）
            self.assertIn(w, allowed)
        scratch = [p for p, _s in painter.calls if isinstance(p, str)]
        self.assertTrue(scratch)
        self.assertTrue(all(p in allowed for p in scratch), scratch)

    def test_stop_stops_while_fixing(self):
        """アタリで直している途中でも、止めるで止まる。止めたあとは描かない"""
        painter = BasePainter()
        C, _seen = missing_until_drawn(painter, never=True)
        said = []

        def say(m):
            said.append(m)
            if "を直しています（手" in m:
                painter.stop = True
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            with self.assertRaises(Stopped):
                phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=say, checks=C)
        self.assertTrue(any("を直しています（手" in m for m in said))
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1)


class UniquePainter(BasePainter):
    """白紙から描くたびに違う絵を返す描き手（本物の模型と同じく、種を替えれば土台も変わる）。
    BasePainter は色の数が限られていて、何回か描くと前と同じ土台に戻り「種を替えても同じ土台」で止まってしまう"""

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if kw.get("base") is None:
            n = len(self.bases)
            w, h = im.size
            im.putpixel((0, h - 1), (255, 255 - n % 4, 255 - (n // 4) % 4))
            im.putpixel((1, h - 1), (255, 255 - (n // 16) % 4, 255 - (n // 64) % 4))
        return im


class AtariBackStallTest(unittest.TestCase):
    def test_atari_does_not_go_back_to_thumbnail(self):
        """手を全部試しても描き足せない物で、計画を工程 1（ラフ画）へ積み直さない。白紙から描くのは 1 回だけで、
        止めて聞かずに、残った崩れとして線画から先へ進む（設計 T。前はアタリで止めて聞き、線画から後を 1 度も描かなかった。
        その前はラフ画と土台を種を替えて描き直し、アタリとラフ画の間を行き来した）"""
        painter = UniquePainter()
        C, _seen = missing_until_drawn(painter, never=True)
        from atelier.ai import thinker
        # 思考の模型が置き場（首の周り）を答える。答えがあれば、表の手（強さと囲みの段）を全部試す
        with mock.patch.object(thinker, "ask_place", lambda prompt, thing, model="auto": (0.3, 0.2, 0.7, 0.4)):
            got, said, _kept = run(painter, C)
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        self.assertEqual(len([s_ for s_ in got["plan"] if s_["phase"] == 1 and s_["kind"] == "draw"]), 1)
        self.assertIsNone(got["asked"])   # アタリで止めて聞かない
        self.assertFalse(got["complete"])   # 直らなかった崩れは残った崩れとして出す（完成にしない）
        self.assertTrue(any("red scarf" in f for f in got["left"]), got["left"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")   # 線画から仕上げまで描く
        self.assertTrue(any("残った崩れとして次の工程へ進みます" in m and "アタリ" in m for m in said), said)
        tried = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "描かれていない物"]
        self.assertEqual(len(tried), len(items.HANDS["描かれていない物"]), tried)   # 手の表の数だけ試して止まる


class AtariBackManyItemsTest(unittest.TestCase):
    def test_many_broken_items_ask_once(self):
        """アタリで人数・頼んだ物・骨組みの 3 項目が直らなくても、工程 1 へ積み直さず、止めて聞かずに、3 つとも残った崩れとして先へ進む"""
        painter = UniquePainter()

        def color(image):
            return not pt.line_like(image)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                bad = color(image)
                return {"readable": True, "missing": ["red scarf"] if bad else [], "extra": [],
                        "people": ["multiple girls 0.9"] if bad else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"] if color(image) else [], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        self.assertEqual(len([s_ for s_ in got["plan"] if s_["phase"] == 1 and s_["kind"] == "draw"]), 1)
        asks = [s_ for s_ in got["plan"] if s_["kind"] == "ask"]
        self.assertEqual(asks, [])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        left = got["left"]
        for word in ("人数", "描かれていない", "腕が 3 本"):
            self.assertTrue(any(word in f for f in left), left)


class ThumbnailFirstTest(unittest.TestCase):
    def test_resume_keeps_fix_seeds_and_progress(self):
        """アタリの囲みの直しの途中で一時停止しても、再開は残した土台と計画から続け、白紙から描き直さない。
        直しの種と直した記録は、止めずに描いたときと同じになる（種替えの描き直しで進み具合を作り直さない）"""
        from atelier.files import pause_keep

        class PausePainter(BasePainter):
            paused = False

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if not self.paused:
                    self.paused = True
                    raise TimeoutError("fix")
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        baseline = BasePainter()
        resumed = PausePainter()
        C0, _ = missing_until_drawn(baseline)
        C1, _ = missing_until_drawn(resumed)
        with TemporaryDirectory() as d, mock.patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}):
            uninterrupted = phases.draw(baseline, PROMPT, 5, (64, 96), Path(d) / "uninterrupted", checks=C0)
            with self.assertRaises(pause_keep.Paused):
                phases.draw(resumed, PROMPT, 5, (64, 96), Path(d) / "resumed", checks=C1, pause_key="fix")
            continued = phases.draw(resumed, PROMPT, 5, (64, 96), Path(d) / "resumed", checks=C1, pause_key="fix", resume=True)

        def scratch(p):
            return [x[1] for x in p.log if x[0] == "paint" and not x[3]]

        def fixes(p):
            return [x[1] for x in p.log if x[0] == "redraw"]
        self.assertTrue(resumed.paused)
        self.assertEqual(scratch(resumed), scratch(baseline))   # 白紙から描くのは 1 回だけ（再開で描き直さない）
        self.assertEqual(len(scratch(baseline)), 1, baseline.log)
        self.assertTrue(fixes(baseline))
        self.assertEqual(fixes(resumed), fixes(baseline))   # 直しの種は止めずに描いたときと同じ
        self.assertEqual([(e["item"], e["phase"]) for e in continued["edits"]],
                         [(e["item"], e["phase"]) for e in uninterrupted["edits"]])
        self.assertEqual(continued["complete"], uninterrupted["complete"])

    def test_wrong_thumbnail_is_measured_not_redrawn(self):
        """明らかに間違ったラフ画（人数が違う、腕が 3 本）も、種を替えて描き直さない（くじの引き直しにしない）。
        崩れはアタリで確かめる物の一覧に入れ、アタリで土台を直す。直す手が無ければ、残った崩れとして先へ進む"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                wrong = not pt.line_like(image)
                return {"readable": True, "missing": [], "extra": [], "people": ["multiple girls 0.9"] if wrong else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"] if not pt.line_like(image) else [], "avoid": []}

        got, said, kept = run(painter, C)
        self.assertFalse([m for m in said if "ラフ画を描き直します" in m])
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        listed = [s_ for s_ in got["plan"] if s_["phase"] == 1 and s_.get("status") == "listed"]
        self.assertEqual({s_["item"] for s_ in listed}, {"人数", "骨組みの比"}, listed)
        line = next(m for m in said if m.startswith("アタリで確かめる物"))
        self.assertIn("人数が違う", line)
        self.assertIn("腕が 3 本", line)
        self.assertIsNone(got["asked"])   # 囲めない人数・骨組みでも、アタリで止めて聞かない
        self.assertTrue(any("人数" in f for f in got["left"]), got["left"])   # 残った崩れとして最後に出す

    def test_thumbnail_flaws_move_on_to_atari(self):
        """何度測っても同じ崩れのラフ画でも、ラフ画の段に留まらずアタリへ進む（直すのはアタリ）"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}   # どの絵でも崩れている

        got, said, kept = run(painter, C)
        self.assertTrue(any(m.startswith("アタリで確かめる物") for m in said))
        self.assertTrue(any(r["phase"] == "アタリ" for r in got["history"]))
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)

    def test_thumbnail_is_measured_once_per_check(self):
        """ラフ画の確かめは、土台を項目ごとに測り直さない（体・骨組みの模型は 1 枚の土台を 1 回だけ読む）"""
        painter = BasePainter()
        seen = {"body": [], "pose": []}

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                seen["body"].append(image)
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}

            @staticmethod
            def pose(image):
                seen["pose"].append(image)
                return {"readable": True, "bad": ["首が長すぎる（2.0）"], "map": image}

        got, said, kept = run(painter, C)
        base = painter.bases[0]
        self.assertEqual(sum(1 for im in seen["body"] if im is base), 1)
        self.assertEqual(sum(1 for im in seen["pose"] if im is base), 1)

    def test_thumbnail_trickling_flaws_are_not_redrawn(self):
        """崩れの多いラフ画（重さ 30）でも、種を替えて描き直さない。前は崩れの数が 2 枚に 1 件ずつ減るのを
        見張って描き直しを続け、ラフ画を描く所で止まって見えた。今はラフ画は測るだけで、
        崩れは全部アタリで確かめる物の一覧に入れ、白紙から描くのは 1 回だけ"""
        painter = UniquePainter()

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                k = nth(image)
                n = 0 if k is None else max(0, 30 - k // 2)
                return {"readable": True, "bad": [f"崩れ{i}" for i in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "ラフ画を描き直します" in m], said)
        self.assertEqual(len(painter.bases), 1, len(painter.bases))
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        self.assertIn("崩れ0", checklist)
        self.assertTrue(any(r["phase"] == "アタリ" for r in got["history"]))

    def test_thumbnail_flaws_are_listed_as_drawn(self):
        """ラフ画の崩れは、描いた 1 枚の崩れをそのままアタリで確かめる物の一覧に入れる。
        前は描き直した中から一番崩れの少ない 1 枚を選んでいたが、選ぶための描き直し（くじの引き直し）はしない"""
        painter = UniquePainter()
        counts = [3, 1, 2, 2, 2, 2, 2, 2]

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                k = nth(image)
                n = 0 if k is None else counts[min(k, len(counts) - 1)]
                return {"readable": True, "bad": [f"崩れ{i}" for i in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertFalse(any("一番崩れの少ないラフ画" in m for m in said), said[-20:])
        self.assertEqual(len(painter.bases), 1)
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        for k in range(3):   # 描いた 1 枚の崩れ 3 件が全部一覧に入る（選び直して減らさない）
            self.assertIn(f"崩れ{k}", checklist)

    def test_thumbnail_with_tied_flaws_is_not_redrawn_for_composition(self):
        """崩れの重さが同じでも、画面の重さ（構図）の良い候補を探して描き直さない。
        描いた 1 枚の構図のままアタリへ進み、崩れはアタリで確かめる物の一覧に入れる"""
        from PIL import ImageDraw

        class BandPainter(UniquePainter):
            """土台の候補ごとに、楕円に重なる暗い帯の位置を変える描き手。帯は候補の構図
            （ラフの画面の重さ）だけを変え、他の検品（離れた物・地平線・重心）には触らない（実測）"""
            bands = [56, 40, 24]   # 帯の中心 x（右寄り・中央・左寄り）。ラフの重さは [0.127, 0.004, 0.116]（実測）

            def __init__(self):
                super().__init__()
                self.n_base = 0

            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                if kw.get("base") is None:
                    cx = self.bands[self.n_base] if self.n_base < len(self.bands) else 40
                    self.n_base += 1
                    ImageDraw.Draw(im).rectangle((cx - 5, 15, cx + 5, 85), fill=(20, 20, 20))
                return im

        painter = BandPainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}   # どの候補でも同じ崩れ（重さは並ぶ）

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "ラフ画を描き直します" in m], said)
        self.assertFalse(any("一番崩れの少ないラフ画" in m for m in said), said[-20:])
        self.assertEqual(painter.n_base, 1)   # 白紙から描いたのは 1 枚だけ（構図の候補を描き足さない）
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        self.assertIn("腕が 3 本", checklist)

    def test_unreadable_hands_on_base_do_not_block_thumbnail(self):
        """土台の絵で手・足・顔の検品が読めなくても、ラフ画は止まらずアタリへ進む。0.1.105 で残った崩れにする形にしたら、
        土台で読めない項目があるたびに流れが止まってアタリまで進まなくなったため、利用者の指示で戻した。
        今はラフ画とアタリで手・足・顔を測らない（線画から後で測って直す）ので、読めなかった記録もラフ画には残らない"""
        painter = BasePainter()

        def hands(image):
            return {"readable": False} if any(image is b for b in painter.bases) else dict(CLEAN_HAND)

        got, said, _kept = run(painter, base_checks(hands))
        thumb = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertFalse([f for f in thumb["after"] if "検品できませんでした" in f], thumb["after"])   # ラフ画では残った崩れにしない
        self.assertNotIn("手・足・顔", thumb["numbers"].get("unread", []), thumb["numbers"])   # ラフ画では手・足・顔を測らない
        self.assertTrue(any(r["phase"] == "アタリ" for r in got["history"]), [r["phase"] for r in got["history"]])   # アタリまで進む
        self.assertFalse(any("手・足・顔" in f for f in got["left"]), got["left"])   # 線画から後で読めたので、最後には残らない

    def test_inventory_is_counted_at_thumbnail_and_judged_at_atari(self):
        """全量棚卸しで見つけた頼んでいない物は、ラフ画では数えるだけで描き直さず、
        崩れとして数えるのはアタリからにする（0.1.97 でラフ画にも効かせた分を利用者の指示で戻した）"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                        "inventory": ["chair"]}

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "ラフ画を描き直します" in m], said)   # ラフ画は描き直さない
        thumb = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertEqual(thumb["numbers"].get("inventory"), 1, thumb["numbers"])   # 数は記録に残る
        self.assertTrue(any(r["phase"] == "アタリ" for r in got["history"]), [r["phase"] for r in got["history"]])   # アタリまで進む
        atari = next(r for r in got["phases"] if r["phase"] == "アタリ")
        self.assertTrue(any("chair" in f for f in atari["found"]), atari["found"])   # アタリでは崩れとして扱われる

    def test_unreadable_by_missing_parts_is_told_not_redrawn(self):
        """検品の部品が無くて読めないラフ画は、描き直しても読めないので描き直さず、知らせてアタリで必ず測る"""
        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                raise RuntimeError("タグの模型がありません")
        painter = BasePainter()
        got, said, _ = run(painter, C)
        self.assertFalse([m for m in said if "ラフ画を描き直します" in m])
        self.assertTrue(any("部品が無くて読めていません" in m for m in said), [m for m in said if "ラフ画" in m])


class LaterPhaseShapeTest(unittest.TestCase):
    def test_new_shape_flaw_after_lines_is_not_taken(self):
        """線画から後の工程で形・数の崩れが新しく出たら（その工程が崩した）、その工程の出力を採らず前の絵で進む。
        直しにも回さない（後の工程で形を直そうとして絵を崩さない）"""
        class P(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                out = image.convert("RGB").copy()
                if strength == phases.BASE_OVER:   # 下塗りの描き重ね。手を崩した印を付ける
                    out.putpixel((0, 0), MARK)
                return out

        def hands(image):
            return dict(HAND) if image.convert("RGB").getpixel((0, 0)) == MARK else dict(CLEAN_HAND)

        painter = P()
        got, said, kept = run(painter, base_checks(hands))
        self.assertTrue(any("「下塗り」で形・数の崩れが新しく出たので" in m for m in said), said)
        self.assertTrue(any(g["where"] == "「下塗り」の出口（形・数）" for g in kept["gate"]), kept["gate"])
        self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)   # 崩した出力は採っていない
        self.assertFalse([m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "手"])

    def test_finish_does_not_mend_shape_items(self):
        """仕上げの確かめる項目に、形・数の項目（手・足・顔・骨組みの比）は入らない"""
        for it in ("手", "足", "顔", "骨組みの比"):
            self.assertNotIn(it, items.PHASE_ITEMS[9])
            self.assertIn(it, items.SHAPE_ITEMS)


class SameImageCheckTest(unittest.TestCase):
    def test_same_image_is_not_measured_twice_by_the_same_check(self):
        """同じ絵を、姿勢・体・手・体の点の模型で 2 度読まない（前は 1 枚の描画で、姿勢 9 回のうち 4 回が同じ絵の読み直しだった）"""
        log = {"pose": [], "body": [], "points": [], "hands": []}
        B = base_checks(lambda _im: dict(CLEAN_HAND))

        def wrap(name):
            f = getattr(B, name)

            def g(image, *a, **k):
                log[name].append(image)
                return f(image, *a, **k)
            return staticmethod(g)

        class C(B):
            pose, body, points, hands = wrap("pose"), wrap("body"), wrap("points"), wrap("hands")

        got, said, _kept = run(BasePainter(), C)
        self.assertTrue(all(log.values()), {k: len(v) for k, v in log.items()})
        for name, seen in log.items():
            again = [i for i, im in enumerate(seen) if any(im is x for x in seen[:i])]
            self.assertEqual(again, [], f"{name} が同じ絵を読み直しています")

    def test_failed_check_is_not_remembered(self):
        """例外で読めなかった検品は覚えない。測るたびに読めなかった理由を残す（理由で、描き直しても読めない検品かを決めている）"""
        calls = {"n": 0}

        class C:
            @staticmethod
            def pose(image):
                calls["n"] += 1
                raise RuntimeError("壊れている")

        safe = phases._Safe(C)
        from PIL import Image
        im = Image.new("RGB", (8, 8))
        self.assertFalse(safe.pose(im)["readable"])
        self.assertFalse(safe.pose(im)["readable"])
        self.assertEqual(calls["n"], 2)
        self.assertEqual(len(safe.failures), 2)

    def test_remembered_result_is_a_copy(self):
        """使い回す結果を呼んだ側が書き換えても、次に読む結果は変わらない"""
        class C:
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": []}

        safe = phases._Safe(C)
        from PIL import Image
        im = Image.new("RGB", (8, 8))
        safe.body(im, "p")["readable"] = False
        self.assertTrue(safe.body(im, "p")["readable"])

    def test_unreadable_result_is_not_remembered(self):
        """読めなかった（readable が偽の）結果は覚えない。同じ絵をもう一度測ると、検品をもう一度呼ぶ"""
        calls = {"n": 0}

        class C:
            @staticmethod
            def points(image):
                calls["n"] += 1
                return {"readable": calls["n"] > 1, "points": {}}

        safe = phases._Safe(C)
        from PIL import Image
        im = Image.new("RGB", (8, 8))
        self.assertFalse(safe.points(im)["readable"])
        self.assertTrue(safe.points(im)["readable"])
        self.assertTrue(safe.points(im)["readable"])
        self.assertEqual(calls["n"], 2)   # 読めた結果は使い回す


if __name__ == "__main__":
    unittest.main()
