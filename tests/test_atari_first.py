"""Pro モードの検品をサムネイルからアタリの段階で済ませる（F58）を、偽の描き手と偽の検品で確かめる。

- アタリを描き始める前に、アタリで確かめる物の一覧（頼みの言葉とサムネイルの検品の結果から）が出て、記録に残る
- 形・数の崩れは、アタリで直りきるまでサムネイルと土台から描き直し、線画へ持ち越さない
- 線画から後で形・数の崩れが新しく出たら、その工程の出力を採らずに前の絵で進む
- 止めるで止まる。模型に渡す言葉は変わらない（替えるのは種だけ）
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
from tests.test_phases import CLEAN_HAND, HAND, Painter, silhouette_ink_off  # noqa: E402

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
    def test_shape_flaw_is_redrawn_at_atari_not_carried(self):
        """手の崩れが囲みの直しで直りきらないとき、持ち越さずにサムネイルと土台から描き直し、直りきってから線画へ進む。
        前は「残った崩れとして次の工程へ進みます」で線画へ持ち越し、仕上げでまた同じ崩れを直そうとして空振りした"""
        painter = BasePainter()
        C, _seen = atari_only_missing(painter, 10)
        with silhouette_ink_off():   # Painter の清書は線でなく塗りつぶしの影なので、下塗りで色の上に乗せない（tests/test_phases.py の silhouette_ink_off）
            got, said, kept = run(painter, C)
        back = [g for g in got["redo"] if g["at"] == "アタリ"]
        self.assertTrue(back, said)
        self.assertTrue(any("線画へ持ち越さずに、サムネイルと土台から描き直します（アタリからサムネイルへ戻るのは 1 回目" in m for m in said))
        self.assertFalse(any("「アタリ」の「頼んだ物」は直りませんでした" in m for m in said), said)
        self.assertFalse(any("描かれていない" in f for f in got["left"]), got["left"])
        self.assertTrue(got["complete"], got["left"])
        # 頼んだ物の直しはアタリだけ。線画から後の工程では形・数を直さない
        later = {r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") in ("頼んだ物", "手")}
        self.assertEqual(later - {"アタリ"}, set())
        # 線画に入ったのは、アタリの頼んだ物の確かめが通ったあと
        last = [s for s in got["plan"] if s["phase"] == 2 and s.get("item") == "頼んだ物" and s["kind"] in ("check", "recheck")
                and s["status"] == "done"][-1]
        self.assertEqual(last.get("found"), [])
        self.assertEqual(kept["redo"], got["redo"])

    def test_words_do_not_change_when_redrawing(self):
        """描き直しで替えるのは種だけ。模型に渡す言葉は、頼みの訳と工程の画材の言葉のまま"""
        painter = BasePainter()
        C, _seen = atari_only_missing(painter, 10)
        got, said, _ = run(painter, C)
        self.assertTrue(got["redo"])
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
        self.assertEqual(len(seeds), len(set(seeds)), seeds)   # 描き直すたびに種が違う

    def test_stop_stops_while_redrawing(self):
        """描き直しの途中でも、止めるで止まる"""
        hands, _ = counted_hands(10 ** 6)
        painter = Painter()
        said = []

        def say(m):
            said.append(m)
            if "サムネイル" in m and "描き直します" in m:
                painter.stop = True
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            with self.assertRaises(Stopped):
                phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=say, checks=base_checks(hands))
        self.assertTrue(any("サムネイル" in m and "描き直します" in m for m in said))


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
    def test_atari_does_not_go_back_to_thumbnail_forever(self):
        """種を替えて描き直しても直らないアタリの崩れで、アタリとサムネイルの間を回り続けない。
        ATARI_BACK_PATIENCE 回続けて崩れが減らなければ、戻るのをやめて残った崩れとして線画へ進む（前は戻り続けて線画へ進めなかった）"""
        painter = UniquePainter()
        C, _seen = atari_only_missing(painter, 10 ** 6)   # アタリでは何度描いても頼んだ物が欠ける

        class Said(list):
            """戻り続けたら試験を落とす（直しを外したときに、終わらない試験にしない）"""
            def append(self, m):
                super().append(m)
                if "アタリからサムネイルへ戻る" in m and sum("アタリからサムネイルへ戻る" in x for x in self) > 3 * phases.ATARI_BACK_PATIENCE + 3:
                    raise AssertionError("アタリとサムネイルの間を回り続けています")
        got, said, _kept = run(painter, C, said=Said())
        backs = [m for m in said if "アタリからサムネイルへ戻る" in m]
        self.assertLessEqual(len(backs), phases.ATARI_BACK_PATIENCE, backs)
        self.assertTrue(any("描き直しても崩れが減らなくなったので" in m for m in said), said[-20:])
        self.assertFalse(got["complete"])   # 直らなかった崩れは残った崩れとして出す（完成にしない）
        self.assertTrue(any("red scarf" in f for f in got["left"]), got["left"])
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 線画へ進んでいる


class AtariBackManyItemsTest(unittest.TestCase):
    def test_many_broken_items_do_not_each_go_back(self):
        """アタリで人数・頼んだ物・骨組みの 3 項目が何度描き直しても崩れたままでも、戻るのは全部で ATARI_BACK_PATIENCE 回まで。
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

        class Said(list):
            def append(self, m):
                super().append(m)
                if sum("アタリからサムネイルへ戻る" in x for x in self) > 3 * phases.ATARI_BACK_PATIENCE + 3:
                    raise AssertionError("アタリとサムネイルの間を回り続けています")
        got, said, _kept = run(painter, C, said=Said())
        backs = [m for m in said if "アタリからサムネイルへ戻る" in m]
        self.assertLessEqual(len(backs), phases.ATARI_BACK_PATIENCE, backs)
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 線画へ進んでいる


class ThumbnailFirstTest(unittest.TestCase):
    def test_resume_keeps_thumbnail_retry_seeds_and_progress(self):
        from atelier.files import pause_keep

        class PausePainter(UniquePainter):
            paused = False

            def paint(self, prompt, seed, on_step=None, **kw):
                if kw.get("base") is None and len(self.bases) == 2 and not self.paused:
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

        self.assertEqual([r["seed"] for r in continued["redo"]], [r["seed"] for r in uninterrupted["redo"]])
        self.assertEqual(len(resumed.bases), len(baseline.bases))

    def test_wrong_thumbnail_is_redrawn_before_atari(self):
        """明らかに間違ったサムネイル（人数が違う、腕が 3 本）は、種を替えて描き直し、崩れの無いサムネイルになってからアタリへ進む（F64）"""
        painter = BasePainter()

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                k = nth(image)
                wrong = k is not None and k < 2   # 初めの 2 枚の土台は 2 人描いている
                return {"readable": True, "missing": [], "extra": [], "people": ["multiple girls 0.9"] if wrong else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                k = nth(image)
                return {"readable": True, "bad": ["腕が 3 本"] if k is not None and k < 3 else [], "avoid": []}

        with silhouette_ink_off():   # Painter の清書は線でなく塗りつぶしの影なので、下塗りで色の上に乗せない（tests/test_phases.py の silhouette_ink_off）
            got, said, kept = run(painter, C)
        redo = [m for m in said if "サムネイルを描き直します" in m]
        # 人数と体の形は土台では見ず、サムネイルで見て描き直す（人数で 2 回、腕で 1 回。0.1.78〜0.1.93 は土台で見ていた）
        self.assertEqual(len(redo), 3, redo)
        self.assertTrue(any("人数が違う" in m for m in redo) and any("腕が 3 本" in m for m in redo), redo)
        self.assertIn("4 枚目", redo[-1])
        self.assertLess(max(said.index(m) for m in redo), next(k for k, m in enumerate(said) if m.startswith("アタリで確かめる物")))
        self.assertEqual({g["at"] for g in got["redo"]}, {"サムネイル"})
        self.assertTrue(got["complete"], got["left"])
        self.assertFalse(any(s.get("status") == "listed" for s in got["plan"]))   # 崩れたサムネイルを一覧に回して先へ進んでいない

    def test_thumbnail_that_never_gets_better_moves_on_to_atari(self):
        """何枚描いても同じ崩れのサムネイルで、描き直し続けない。THUMB_PATIENCE 回続けて崩れが減らなければ、
        描き直しをやめてアタリで直す（前はサムネイルから先へ進めなかった）"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}   # どの絵でも崩れている

        got, said, kept = run(painter, C)
        redo = [m for m in said if "サムネイルを描き直します" in m]
        self.assertLessEqual(len(redo), phases.THUMB_PATIENCE, redo)
        self.assertTrue(any("崩れが減らなくなったので、描き直しをやめて先へ進みます" in m for m in said), said[-20:])

    def test_thumbnail_watch_counts_each_thumbnail_once(self):
        """サムネイルの描き直しの見張りは、1 枚のサムネイルを 1 回として数える。項目ごとに数えると、同じサムネイルを
        何度も「進まなかった」と数え、別の項目の崩れの数を比べて、減っているのに早く諦めていた"""
        painter = BasePainter()

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": ["首が長すぎる（2.0）"], "map": image}

        got, said, kept = run(painter, C)
        drawn = 0
        told = []
        for m in said:
            if m.startswith("サムネイルを直接描きました"):
                drawn += 1
            if "回見ても崩れが減らなくなった" in m:
                told.append((m.split("サムネイルを ")[1].split(" 回")[0], drawn))
        self.assertTrue(told, said[-20:])
        for seen, n in told:
            self.assertEqual(int(seen), n, told)

    def test_thumbnail_trickling_improvement_does_not_redraw_forever(self):
        """崩れの数が 2 枚に 1 件ずつ減り続けるサムネイルで、描き直しが際限なく続かない。
        見張りは「新しい最小が出た」だけで進んだと数え直していたので、重さ 30 のサムネイルでは
        60 回描き直してもアタリへ進まなかった（実測。実機では 1 回が全ステップ描画＋検品一式で、
        サムネイルを描く所で止まって見える）。確かな下がりが無い回は進まなかった回に数え、
        描き直しをやめてアタリへ進む"""
        painter = UniquePainter()

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                k = nth(image)
                n = 0 if k is None else max(0, 30 - k // 2)   # 2 枚に 1 件ずつ減る
                return {"readable": True, "bad": [f"崩れ{i}" for i in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        redo = [m for m in said if "サムネイルを描き直します" in m]
        self.assertLessEqual(len(redo), 5, redo)
        self.assertLessEqual(len(painter.bases), 8, len(painter.bases))
        self.assertTrue(any(m.startswith("アタリで確かめる物") for m in said), said[-20:])

    def test_thumbnail_moves_on_with_the_best_one(self):
        """描き直しをやめて先へ進むとき、進むのは最後に描いた 1 枚ではなく、描き直した中で
        一番崩れの少ない 1 枚（土台選びの sound_base と同じ）。最後の 1 枚で進むと、
        描き直すたびに悪くなった分までアタリへ持ち越していた"""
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
        self.assertTrue(any("一番崩れの少ないサムネイル" in m for m in said), said[-20:])
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        self.assertIn("ほかの崩れ（崩れ0）", checklist)
        self.assertNotIn("崩れ1", checklist)

    def test_thumbnail_moves_on_with_the_best_composition_when_flaws_tie(self):
        """崩れの重さが同じ候補が並んだら、進むのは最初に描いた 1 枚ではなく、画面の重さ
        （構図）が一番良い 1 枚。重さは今まで合否の境（WEIGHT_MOST を超えたら崩れ）として
        しか使われず、同じ重さの候補の順位付けには使われていなかった。アタリの候補選び
        （重さが同じなら構図の合っている方を採る）と同じ物差しを、サムネイルにも入れる"""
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
        redo = [m for m in said if "サムネイルを描き直します" in m]
        self.assertEqual(len(redo), phases.THUMB_PATIENCE, redo)   # 候補は 3 枚（最初の 1 枚＋描き直し 2 回）
        self.assertTrue(any("一番崩れの少ないサムネイル" in m for m in said), said[-20:])
        atari = next(m for m in said if "をそのままアタリにします" in m)
        self.assertIn("種 8924", atari)   # 進んだのは 2 枚目（種 5 + 7919（描き直し）+ 1000（2 枚目の通し番号）。重さ 0.004 で構図が一番良い候補）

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
