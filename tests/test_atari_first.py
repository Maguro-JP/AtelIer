"""Pro モードの検品をサムネイルからアタリの段階で済ませる（F58）を、偽の描き手と偽の検品で確かめる。

- アタリを描き始める前に、アタリで確かめる物の一覧（頼みの言葉とサムネイルの検品の結果から）が出て、記録に残る
- 土台・サムネイル・アタリは 1 回だけ描く。形・数の崩れはアタリの囲みで直しにいき、直りきらなければサムネイルへ戻らずに
  残った崩れとして未完成で出す（戻る描き直しは本物の模型で 1 枚を 42 分から 208〜284 分に延ばした）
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


def atari_only_missing(painter, bad_calls):
    """土台（サムネイルの元）と線の絵では頼んだ物が描けていて、アタリ（土台でない色の絵）でだけ最初の bad_calls 回、
    頼んだ物が描かれていないと返す検品。サムネイルは通り、アタリで直りが止まる形を作る"""
    seen = {"n": 0}

    class C(base_checks(lambda _im: dict(CLEAN_HAND))):
        @staticmethod
        def request(image, prompt):
            atari = not any(image is b for b in painter.bases) and not pt.line_like(image)
            if atari:
                seen["n"] += 1
            bad = atari and seen["n"] <= bad_calls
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
        一覧には頼みの言葉（人数・頼んだ物）、形の項目（手・足・顔）、サムネイルで見つけた崩れが入る"""
        state = {"n": 0}

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                state["n"] += 1
                # サムネイルの検品（1 回目）だけ、頼んだ物が描かれていないと返す
                return {"readable": True, "missing": ["red scarf"] if state["n"] == 1 else [], "extra": [], "people": [], "body": []}

        got, said, kept = run(Painter(), C)
        at = next(k for k, m in enumerate(said) if m.startswith("アタリで確かめる物: "))
        first_atari_draw = next(k for k, m in enumerate(said) if "アタリにします" in m or "アタリの絵に描き重ねて" in m
                                or "アタリの線に沿って" in m)
        self.assertLess(at, first_atari_draw, said)
        line = said[at]
        for word in ("人数（1girl", "頼んだ物（red scarf", "手（", "足（", "顔（", "体の点"):
            self.assertIn(word, line)
        rows = kept["checklist"]
        self.assertTrue(any(r["item"] == "頼んだ物" and r["what"] == "red scarf" and r["from"] == "頼み" for r in rows), rows)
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
        self.assertIn(("頼んだ物", "holding sword"), got)
        self.assertIn(("頼んだ物", "white shirt"), got)
        self.assertIn(("手", "1 つ（位置 [1, 2, 3, 4]）"), got)
        self.assertIn(("人数", "人数が違う: 3girls"), got)
        self.assertTrue(items.checklist_line(rows).startswith("アタリで確かめる物: 人数（2girls・"))


class AtariUntilFixedTest(unittest.TestCase):
    def test_shape_flaw_is_left_at_atari_without_going_back(self):
        """頼んだ物の崩れがアタリの囲みの直しで直りきらないとき、サムネイルと土台へ戻って描き直さない。
        進まなかった直しが NO_PROGRESS 回続いたら、残った崩れとして知らせて線画へ進む。線画から後では形・数を直さない"""
        painter = BasePainter()
        C, _seen = atari_only_missing(painter, 10)
        got, said, kept = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルへ戻る" in m or "サムネイルを描き直します" in m], said)
        self.assertEqual(len(painter.bases), 1, painter.log)
        self.assertTrue(any("「アタリ」の「頼んだ物」は直りませんでした" in m for m in said), said)
        atari = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "頼んだ物"]
        self.assertTrue(atari)
        self.assertLessEqual(len(atari), phases.NO_PROGRESS, atari)
        later = {r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") in ("頼んだ物", "手")}
        self.assertEqual(later - {"アタリ"}, set())
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))
        self.assertNotIn("redo", kept)   # 戻る描き直しの記録の欄は無くした

    def test_words_do_not_change(self):
        """模型に渡す言葉は、頼みの訳と工程の画材の言葉のまま。白紙から描くのは土台の 1 回だけ"""
        painter = BasePainter()
        C, _seen = atari_only_missing(painter, 10)
        got, said, _ = run(painter, C)
        allowed = {PROMPT, f"{PROMPT}, {phases.ROUGH_WORDS}", f"{PROMPT}, {phases.PEN_WORDS}"}
        told = [m[len(phases.WORDS_NOTE):] for m in said if m.startswith(phases.WORDS_NOTE)]
        fix = phases.fix_words([((0, 0, 1, 1), "hand")])
        from atelier.ai.engine import emphasize
        allowed.add(emphasize(f"{PROMPT}, {phases.ROUGH_WORDS}", ["red scarf"]))   # 描かれていない物を強める言葉（今までの直しと同じ）
        for w in told:
            self.assertTrue(w in allowed or w.startswith(fix), w)
        scratch = [p for p, _s in painter.calls if isinstance(p, str)]
        self.assertTrue(scratch)
        self.assertTrue(all(p in allowed for p in scratch), scratch)
        seeds = [x[1] for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(seeds, [5], seeds)

    def test_stop_stops_while_mending_atari(self):
        """崩れが直らないアタリの直しの途中でも、止めるで止まる"""
        hands, _ = counted_hands(10 ** 6)
        painter = Painter()
        said = []

        def say(m):
            said.append(m)
            if "「アタリ／直す" in m:
                painter.stop = True
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            with self.assertRaises(Stopped):
                phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=say, checks=base_checks(hands))
        self.assertTrue(any("「アタリ／直す" in m for m in said))
        self.assertFalse(any("「線画" in m for m in said))   # 止めたあとは先の工程へ進まない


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


class AtariNoBackTest(unittest.TestCase):
    def test_atari_does_not_go_back_to_thumbnail(self):
        """何度直しても直らないアタリの崩れでも、アタリからサムネイルへ戻らない。残った崩れとして線画へ進む"""
        painter = UniquePainter()
        C, _seen = atari_only_missing(painter, 10 ** 6)   # アタリでは何度描いても頼んだ物が欠ける
        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "アタリからサムネイルへ戻る" in m], said)
        self.assertEqual(len(painter.bases), 1, painter.log)
        self.assertFalse(got["complete"])   # 直らなかった崩れは残った崩れとして出す（完成にしない）
        self.assertTrue(any("red scarf" in f for f in got["left"]), got["left"])
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 線画へ進んでいる

    def test_many_broken_items_do_not_go_back(self):
        """アタリで人数・頼んだ物・骨組みの 3 項目が崩れたままでも、どの項目もサムネイルへ戻らない。
        前は項目ごとに戻る回数を持ち、項目の数だけサムネイルとアタリを行き来した"""
        painter = UniquePainter()

        def atari(image):
            return not any(image is b for b in painter.bases) and not pt.line_like(image)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                bad = atari(image)
                return {"readable": True, "missing": ["red scarf"] if bad else [], "extra": [],
                        "people": ["multiple girls 0.9"] if bad else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"] if atari(image) else [], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "アタリからサムネイルへ戻る" in m], said)
        self.assertEqual(len(painter.bases), 1, painter.log)
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 線画へ進んでいる


class ThumbnailFirstTest(unittest.TestCase):
    def test_resume_after_pause_in_thumbnail_draws_one_base(self):
        """サムネイル（土台）を描く途中で一時停止しても、再開したら土台を 1 枚だけ描き、止めずに描いた回と同じ工程を通る"""
        from atelier.files import pause_keep

        class PausePainter(UniquePainter):
            paused = False

            def paint(self, prompt, seed, on_step=None, **kw):
                if kw.get("base") is None and not self.bases and not self.paused:
                    self.paused = True
                    raise TimeoutError("thumbnail")
                return super().paint(prompt, seed, on_step=on_step, **kw)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}

        def draw(painter, directory, **kwargs):
            return phases.draw(painter, PROMPT, 5, (64, 96), directory, checks=C, **kwargs)

        baseline = UniquePainter()
        resumed = PausePainter()
        with TemporaryDirectory() as d, mock.patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}):
            uninterrupted = draw(baseline, Path(d) / "uninterrupted")
            with self.assertRaises(pause_keep.Paused):
                draw(resumed, Path(d) / "resumed", pause_key="thumb")
            continued = draw(resumed, Path(d) / "resumed", pause_key="thumb", resume=True)

        self.assertEqual(len(resumed.bases), 1)
        self.assertEqual(len(baseline.bases), 1)
        self.assertEqual([r["phase"] for r in continued["phases"]], [r["phase"] for r in uninterrupted["phases"]])
        self.assertEqual(continued["left"], uninterrupted["left"])

    def test_wrong_thumbnail_is_listed_for_atari(self):
        """明らかに間違ったサムネイル（人数が違う、腕が 3 本）も描き直さない。崩れをアタリで確かめる物の一覧に入れて、アタリで直しにいく"""
        painter = BasePainter()

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                wrong = nth(image) is not None
                return {"readable": True, "missing": [], "extra": [], "people": ["multiple girls 0.9"] if wrong else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"] if nth(image) is not None else [], "avoid": []}

        got, said, kept = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m], said)
        self.assertEqual(len(painter.bases), 1, painter.log)
        self.assertTrue(any(s.get("status") == "listed" for s in got["plan"]))   # 崩れたサムネイルを一覧に回して先へ進む
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        self.assertIn("人数が違う", checklist)
        self.assertIn("腕が 3 本", checklist)

    def test_thumbnail_that_never_gets_better_moves_on_to_atari(self):
        """どの絵でも同じ崩れが出る頼みでも、サムネイルを描き直さずにアタリへ進む（前は描き直しで止まって見えた）"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}   # どの絵でも崩れている

        got, said, kept = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m], said)
        self.assertTrue(any(m.startswith("アタリで確かめる物") for m in said), said[-20:])
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))

    def test_thumbnail_with_two_broken_items_is_drawn_once(self):
        """体と骨組みの 2 項目が崩れたサムネイルでも、サムネイルを描くのは 1 回だけ（項目ごとに描き直さない）"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": ["首が長すぎる（2.0）"], "map": image}

        got, said, kept = run(painter, C)
        self.assertEqual(len([m for m in said if m.startswith("サムネイルを直接描きました")]), 1, said)
        self.assertEqual(len(painter.bases), 1, painter.log)

    def test_thumbnail_with_many_flaws_is_not_redrawn(self):
        """崩れの多いサムネイル（30 件）でも描き直さない。前は崩れが少しずつ減る相手で 60 回描き直してもアタリへ進まなかった"""
        painter = UniquePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                n = 30 if any(image is b for b in painter.bases) else 0
                return {"readable": True, "bad": [f"崩れ{i}" for i in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m], said)
        self.assertEqual(len(painter.bases), 1, len(painter.bases))
        self.assertTrue(any(m.startswith("アタリで確かめる物") for m in said), said[-20:])

    def test_thumbnail_flaws_are_handed_to_atari(self):
        """描いた 1 枚のサムネイルの崩れが、そのままアタリで確かめる物に入る（黙って捨てない）"""
        painter = UniquePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                n = 3 if any(image is b for b in painter.bases) else 0
                return {"readable": True, "bad": [f"崩れ{i}" for i in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        for i in range(3):
            self.assertIn(f"崩れ{i}", checklist)

    def test_atari_starts_from_the_one_thumbnail(self):
        """サムネイルの候補を描き並べない。最初に描いた 1 枚（種 5）をそのままアタリにする"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}

        got, said, _kept = run(painter, C)
        atari = next(m for m in said if "をそのままアタリにします" in m)
        self.assertIn("種 5）", atari)

    def test_unreadable_hands_on_base_do_not_block_thumbnail(self):
        """土台の絵で手・足・顔の検品が読めなかったサムネイルは、その場で残った崩れにせず、
        読めなかった項目の名前を numbers に残してアタリへ進む。0.1.105 で残った崩れにする形にしたら、
        土台で読めない項目があるたびに流れが止まってアタリまで進まなくなったため、利用者の指示で戻した。
        アタリでは線の絵で読めるので、持ち越した項目はそこで測り直される"""
        painter = BasePainter()

        def hands(image):
            return {"readable": False} if any(image is b for b in painter.bases) else dict(CLEAN_HAND)

        got, said, _kept = run(painter, base_checks(hands))
        thumb = next(r for r in got["history"] if r["phase"] == "サムネイル")
        self.assertFalse([f for f in thumb["after"] if "検品できませんでした" in f], thumb["after"])   # サムネイルでは残った崩れにしない
        self.assertIn("手・足・顔", thumb["numbers"].get("unread", []), thumb["numbers"])   # 読めなかった記録は残る
        self.assertTrue(any(r["phase"] == "アタリ" for r in got["history"]), [r["phase"] for r in got["history"]])   # アタリまで進む
        self.assertFalse(any("手・足・顔" in f for f in got["left"]), got["left"])   # アタリで読めたので、最後には残らない

    def test_inventory_is_counted_at_thumbnail_and_judged_at_atari(self):
        """全量棚卸しで見つけた頼んでいない物は、サムネイルでは数えるだけで描き直さず、
        崩れとして数えるのはアタリからにする（0.1.97 でサムネイルにも効かせた分を利用者の指示で戻した）"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                        "inventory": ["chair"]}

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m], said)   # サムネイルは描き直さない
        thumb = next(r for r in got["history"] if r["phase"] == "サムネイル")
        self.assertEqual(thumb["numbers"].get("inventory"), 1, thumb["numbers"])   # 数は記録に残る
        self.assertTrue(any(r["phase"] == "アタリ" for r in got["history"]), [r["phase"] for r in got["history"]])   # アタリまで進む
        atari = next(r for r in got["phases"] if r["phase"] == "アタリ")
        self.assertTrue(any("chair" in f for f in atari["found"]), atari["found"])   # アタリでは崩れとして扱われる

    def test_unreadable_by_missing_parts_is_told_not_redrawn(self):
        """検品の部品が無くて読めないサムネイルは、描き直しても読めないので描き直さず、知らせてアタリで必ず測る"""
        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                raise RuntimeError("タグの模型がありません")
        painter = BasePainter()
        got, said, _ = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m])
        self.assertTrue(any("部品が無くて読めていません" in m for m in said), [m for m in said if "サムネイル" in m])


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

    @staticmethod
    def _unasked_on_mark(word, judged, hands=lambda _im: dict(CLEAN_HAND)):
        """印のある絵（下塗りの出力）だけ「頼んでいない: word」が読める検品。judged は思考の模型が判断できたか"""
        class C(base_checks(hands)):
            @staticmethod
            def request(image, prompt):
                marked = image.convert("RGB").getpixel((0, 0)) == MARK
                return {"readable": True, "missing": [], "extra": [word] if marked else [], "people": [], "body": [],
                        "judged": judged}
        return C

    @staticmethod
    def _marking_painter():
        class P(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                out = image.convert("RGB").copy()
                if strength == phases.BASE_OVER:   # 下塗りの描き重ね
                    out.putpixel((0, 0), MARK)
                return out
        return P()

    @staticmethod
    def _unasked_on_line(word, judged, field="extra"):
        """線の絵（線画・清書の出力）だけ「頼んでいない: word」が読める検品。偽の流れのアタリは色の絵なので、線画で新しく出る"""
        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                line = pt.line_like(image)
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                        field: [word] if line else [], "judged": judged, "inv_judged": judged}
        return C

    def test_unjudged_unasked_word_does_not_throw_away_the_line_art(self):
        """頼みの一部かを判断できなかった「頼んでいない」の語（線の絵でタグの読みが揺れただけの、顔や服の属性）が
        線画で新しく読めても、線画の出力は捨てない。崩れとしては数えたまま先へ進み、知らせと記録に残す（B-148）。
        本物の回の closed mouth・long sleeves は棚卸し（inventory）から来たので、棚卸しの形でも確かめる"""
        for field in ("extra", "inventory"):
            with self.subTest(field=field):
                got, said, kept = run(self._marking_painter(), self._unasked_on_line("closed mouth", False, field))
                self.assertFalse([m for m in said if "「線画」で形・数の崩れが新しく出たので" in m], said)
                self.assertFalse([g for g in kept["gate"] if g["where"] == "「線画」の出口（形・数）"], kept["gate"])
                row = next(r for r in got["phases"] if r["phase"] == "線画")
                self.assertNotIn("shape_back", row)
                self.assertIn("頼んでいない: closed mouth", row.get("shape_kept", []), row)   # 記録に残る
                self.assertTrue(any("closed mouth" in f for f in got["left"]), got["left"])   # 残った崩れとして数える
                self.assertFalse(got["complete"])

    def test_unjudged_new_thing_on_a_colour_output_still_throws_away(self):
        """色の絵の出口（下塗り）では、判断できなかった頼んでいない物が新しく出ても、今までどおりその工程の出力を採らない
        （2026-12-01）。言葉の模型が無い回・判断の模型が落ちた回に、下塗りに新しく描かれた猫を採ると、猫の入った絵を
        仕上げまで引き継ぎ、残った崩れのまま終わった（0.1.135 の確かめ）。採らなければ土台で進み、猫は残らない"""
        for word, field in (("cat", "inventory"), ("closed mouth", "extra")):
            with self.subTest(word=word):
                class C(base_checks(lambda _im: dict(CLEAN_HAND))):
                    @staticmethod
                    def request(image, prompt, word=word, field=field):
                        marked = image.convert("RGB").getpixel((0, 0)) == MARK
                        return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                                field: [word] if marked else [], "judged": False, "inv_judged": False}
                got, said, kept = run(self._marking_painter(), C)
                self.assertTrue(any("「下塗り」で形・数の崩れが新しく出たので" in m for m in said), said)
                row = next(r for r in got["phases"] if r["phase"] == "下塗り")
                self.assertEqual(row.get("shape_back"), [f"頼んでいない: {word}"], row)
                self.assertNotIn("shape_kept", row)
                self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)
                self.assertFalse(any(word in f for f in got["left"]), got["left"])   # 採らなかったので最後の絵に残らない

    def test_judged_unasked_thing_still_throws_away_the_phase(self):
        """思考の模型が頼みの一部ではないと判断できた物が新しく出たら、今までどおりその工程の出力を採らない"""
        got, said, kept = run(self._marking_painter(), self._unasked_on_mark("chair", judged=True))
        self.assertTrue(any("「下塗り」で形・数の崩れが新しく出たので" in m for m in said), said)
        self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)

    def test_unjudged_word_with_new_hand_flaw_still_throws_away(self):
        """判断できなかった語と一緒に手が崩れたら、手の崩れ（形・数そのもの）で出力を採らない"""
        def hands(image):
            return dict(HAND) if image.convert("RGB").getpixel((0, 0)) == MARK else dict(CLEAN_HAND)
        got, said, kept = run(self._marking_painter(), self._unasked_on_mark("closed mouth", judged=False, hands=hands))
        self.assertTrue(any("「下塗り」で形・数の崩れが新しく出たので" in m for m in said), said)
        self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)

    @staticmethod
    def _flip(word, judged_of, hands=lambda _im: dict(CLEAN_HAND)):
        """どの絵にも「頼んでいない: word」が読めるが、判断できたか（judged）は絵の種類（line・marked・color）で揺れる検品"""
        def kind(image):
            if pt.line_like(image):
                return "line"
            return "marked" if image.convert("RGB").getpixel((0, 0)) == MARK else "color"

        class C(base_checks(hands)):
            @staticmethod
            def request(image, prompt):
                j = judged_of.get(kind(image))
                if j is None:
                    return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}
                return {"readable": True, "missing": [], "extra": [word], "people": [], "body": [],
                        "judged": j, "inv_judged": j}
        return C

    def test_flip_to_unjudged_does_not_hide_a_new_hand_flaw(self):
        """入り口（土台）で判断できた語が出口（下塗り）で判断できなかった回でも、出口に新しく出た手の崩れで出力を採らない。
        絵ごとの旗で決めると、入り口の語の重さが新しい手の崩れを相殺して通した"""
        def hands(image):
            return dict(HAND) if image.convert("RGB").getpixel((0, 0)) == MARK else dict(CLEAN_HAND)
        got, said, kept = run(self._marking_painter(),
                              self._flip("jacket", {"color": True, "marked": False}, hands=hands))
        row = next(r for r in got["phases"] if r["phase"] == "下塗り")
        self.assertEqual(row.get("shape_back"), ["手 1: 指が 6 本"], row)
        self.assertNotEqual(got["image"].convert("RGB").getpixel((0, 0)), MARK)

    def test_flip_to_judged_does_not_throw_away_an_unchanged_phase(self):
        """入り口で判断できなかった語が出口で判断できた回に、何も新しく出ていない工程の出力を捨てない
        （線画: アタリの色の絵と線画の線の絵、下塗り: 土台と下塗りの出力）"""
        for judged_of, phase in (({"color": False, "line": True}, "線画"), ({"color": False, "marked": True}, "下塗り")):
            with self.subTest(phase=phase):
                got, said, kept = run(self._marking_painter(), self._flip("jacket", judged_of))
                row = next(r for r in got["phases"] if r["phase"] == phase)
                self.assertNotIn("shape_back", row)
                self.assertFalse([g for g in kept["gate"] if g["where"] == f"「{phase}」の出口（形・数）"], kept["gate"])

    def test_finish_does_not_mend_shape_items(self):
        """仕上げの確かめる項目に、形・数の項目（手・足・顔・骨組みの比）は入らない"""
        for it in ("手", "足", "顔", "骨組みの比"):
            self.assertNotIn(it, items.PHASE_ITEMS[9])
            self.assertIn(it, items.SHAPE_ITEMS)


if __name__ == "__main__":
    unittest.main()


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
