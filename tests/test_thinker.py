"""考える役（atelier/ai/thinker.py）の試験。AI の補完の指示は頼みと照らして食い違う語を捨て、
形に合わない答えは捨てて決まった手順に回り、利用者の頼みの言葉には何も足さないことを確かめる"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import thinker  # noqa: E402

SCENES = [
    "classroom, sunset, school, scenery, no humans",
    "1girl, solo, classroom, sunset, school uniform",
    "train station, platform, scenery, no humans",
    "shrine, torii, stone path, 1boy, solo",
    "beach, town, sea, scenery, no humans",
    "forest, path, 1girl, solo, walking",
    "shopping street, rain, scenery, no humans",
]
PEOPLE = ["1girl, solo, waving, full body", "1boy, solo, sitting, reading book",
          "dog, 1boy, child, running", "1girl, solo, profile, close-up"]


class Reply:
    def __init__(self, text):
        self.text = text

    def ask(self, system, text, max_tokens=64, one_line=True):
        return self.text


class ThinkerTest(unittest.TestCase):
    def test_new_person_and_place_dropped(self):
        keep, drop = thinker.check_words("2girls, castle, sky, soft clouds", "1girl, solo, sky")
        self.assertEqual(keep, ["sky"])
        self.assertEqual(len(drop), 3)   # 2girls（人物）、castle（場所）、soft clouds（頼みに無い好み）

    def test_scene_words_allowed(self):
        keep, _ = thinker.check_words("school building, windows", "1girl, school, sunset")
        self.assertEqual(keep, ["school building", "windows"])

    def test_negative_dropped(self):
        keep, drop = thinker.check_words("hat, sky", "1girl, sky", negative=["hat"])
        self.assertEqual(keep, ["sky"])

    def test_rules_background_uses_place(self):
        for p in SCENES:
            r = thinker.rules(p, "下塗り", "背景", flaws=["背景が違う"])
            self.assertEqual(r["area"], "background")
            self.assertTrue(r["words"], p)
            keep, drop = thinker.check_words(r["words"], p)
            self.assertFalse(drop, p)

    def test_rules_people_parts(self):
        for p in PEOPLE:
            r = thinker.rules(p, "線画", "手", regions=[([0, 0, 4, 4], "hand")])
            self.assertIn("five fingers", r["words"])
            self.assertEqual(r["source"], "rules")

    def test_thinker_answer_checked(self):
        m = Reply('{"area": "background", "how": "erase_redraw", "words": "sky, soft clouds, 1boy", "strength": 0.5}')
        r = thinker.complement("1girl, solo, sky", "下塗り", "背景", flaws=["背景が違う"], model=m)
        self.assertEqual(r["source"], "thinker")
        self.assertNotIn("1boy", r["words"])
        self.assertNotIn("soft clouds", r["words"])   # 頼みに無い好みは捨てる
        self.assertTrue(any("1boy" in d for d in r["dropped"]))

    def test_bad_shape_falls_back(self):
        for text in ("no json", '{"area": "moon", "how": "erase_redraw", "words": ""}',
                     '{"area": "background", "how": "erase_redraw", "words": "sky", "strength": 3}'):
            r = thinker.complement("1girl, sky", "下塗り", "背景", flaws=["背景が違う"], model=Reply(text))
            self.assertEqual((r["source"], r["words"]), ("none", ""), text)   # 形の合わない答えは補完 0 件

    def test_no_flaw_no_complement(self):
        """間違いの無い所には、思考の模型が何を答えても補完は 0 件"""
        m = Reply('{"area": "whole", "how": "erase_redraw", "words": "sky", "strength": 0.5}')
        for p in SCENES + PEOPLE:
            r = thinker.complement(p, "仕上げ", "背景", model=m)
            self.assertEqual((r["words"], r["source"]), ("", "none"))

    def test_keep_asked_time_and_weather(self):
        """青空・昼の頼みに、夕焼けや夜の語を足さない"""
        m = Reply('{"area": "background", "how": "erase_redraw", "words": "sunset, orange sky, night, school building", "strength": 0.5}')
        for p in ("school, blue sky, scenery", "train station, platform, day, scenery"):
            r = thinker.complement(p, "下塗り", "背景", flaws=["背景が違う"], model=m)
            for bad in ("sunset", "orange sky", "night"):
                self.assertNotIn(bad, thinker._tags(r["words"]), p)

    def test_words_follow_request_not_converge(self):
        """頼みが違えば補完も違い、同じ頼みなら何回呼んでも同じ（前の答えを覚えて寄せない）"""
        got = {p: thinker.rules(p, "下塗り", "背景", flaws=["背景が違う"])["words"] for p in SCENES}
        self.assertEqual(len(set(got.values())), len(SCENES) - 1)   # 教室の 2 つは場所が同じなので、背景の補完も同じ
        for p in SCENES:
            self.assertEqual(thinker.rules(p, "下塗り", "背景", flaws=["背景が違う"])["words"], got[p])

    def test_line_words_only_for_line_styles(self):
        """線は下絵。線を強める語は、漫画・線画など線を強調する画風の頼みにだけ足す"""
        keep, drop = thinker.check_words("lineart, bold outline, clean lines", "1girl, solo, sky")
        self.assertEqual(keep, [])
        r = thinker.rules("1girl, solo", "線画", "線の強弱", flaws=["線が細い"])
        self.assertNotIn("clean lines", r["words"])
        r = thinker.rules("1girl, solo, manga, monochrome", "線画", "線の強弱", flaws=["線が細い"])
        self.assertIn("clean lines", r["words"])

    def test_no_model(self):
        """思考の模型が無い・落ちたときは補完 0 件（今までと同じ言葉で描く）"""
        r = thinker.complement("forest, path", "下塗り", "背景", flaws=["背景が違う"], model=None)
        self.assertEqual((r["source"], r["words"]), ("none", ""))

        class Broken:
            def ask(self, *a, **k):
                raise RuntimeError("落ちた")
        r = thinker.complement("forest, path", "下塗り", "背景", flaws=["背景が違う"], model=Broken())
        self.assertEqual((r["source"], r["words"]), ("none", ""))
        r = thinker.complement("1girl, sky", "下塗り", "背景", flaws=["背景が違う"],
                               model=Reply('{"area": "background", "how": "erase_redraw", "words": "2girls, castle"}'))
        self.assertEqual((r["source"], r["words"]), ("none", ""))

    def test_merge_keeps_user_words_first(self):
        user = "1girl, solo, sky"
        out = thinker.merge(user, "sky, soft clouds")
        self.assertTrue(out.startswith(user))
        self.assertEqual(out, "1girl, solo, sky, soft clouds")
        self.assertEqual(thinker.merge(user, ""), user)


class PhasesRecordTest(unittest.TestCase):
    def _sent(self, model):
        from tempfile import TemporaryDirectory
        from tests import test_phases as tp
        import json
        class Rec(tp.Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.calls.append(("redraw", prompt, seed, kw.get("strength")))
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        painter = Rec()
        from unittest import mock
        # ラフ画で形を確かめて描き直す作り（THUMB_SHAPE、F64）では、この偽の検品の手の崩れをラフ画で使い切り、
        # 囲みの直し（redraw）まで届かない。tests/test_phases.py と同じく切って、直しに渡る言葉を見る
        with TemporaryDirectory() as d, mock.patch.object(tp.phases, "THUMB_SHAPE", False):
            tp.phases.draw(painter, "1girl, solo, classroom, sunset", 1, (64, 96), Path(d), checks=tp.hand_only_checks(),
                           thinker_model=model)
            rec = json.loads((Path(d) / "phases.json").read_text(encoding="utf-8"))
        return [c for c in painter.calls], rec

    def test_failed_thinker_draws_same_words(self):
        """思考の模型が無い・落ちた・形の合わない答えのときは、描く模型に渡る言葉が今までと 1 語も変わらない"""
        class Broken:
            def ask(self, *a, **k):
                raise RuntimeError("落ちた")
        base, rec0 = self._sent(None)
        self.assertTrue(any(c[0] == "redraw" for c in base))
        for m in (Broken(), Reply("no json"), Reply('{"area": "regions", "how": "erase_redraw", "words": "2girls"}')):
            got, rec = self._sent(m)
            self.assertEqual(got, base)
            self.assertEqual(rec["complements"], [])
            self.assertEqual(rec["request_words"], "1girl, solo, classroom, sunset")
        self.assertEqual(rec0["complements"], [])

    def test_request_words_unchanged_and_complement_separate(self):
        """Pro モードで直しが入っても、頼みの言葉（request_words）は渡した頼みのままで、補完は別の欄に残る"""
        import json
        from tempfile import TemporaryDirectory
        from unittest import mock
        from tests import test_phases as tp
        prompt = "1girl, solo, classroom, sunset"
        with TemporaryDirectory() as d:
            try:
                # 土台は構図の読める絵にする。真っ白な絵（FakePainter）はラフ画で読み取れる
                # 構図が無く、ラフ画の工程が理由を示して止まる（ごまかさず止まるのが今の作り）
                # THUMB_SHAPE を切るのは同クラスの _sent と同じ（ラフ画で手の崩れを使い切ると囲みの直しに届かない）
                with mock.patch.object(tp.phases, "THUMB_SHAPE", False):
                    tp.phases.draw(tp.Painter(), prompt, 1, (64, 96), Path(d), checks=tp.hand_only_checks(),
                                   thinker_model=None)
            except Exception as e:   # 偽の部品の形が変わったときは、この試験を飛ばさず落とす
                raise AssertionError(e)
            rec = json.loads((Path(d) / "phases.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["request_words"], prompt)
        for m in rec["complements"]:
            self.assertIn(m["source"], ("rules", "thinker"))
        for r in rec["history"]:
            for m in r.get("mends") or []:
                for w in m.get("words") or []:
                    self.assertNotIn("five fingers, correct hand, soft clouds", str(w))


class DefaultModelTest(unittest.TestCase):
    """思考の模型の既定の選び。利用者が選んだ言葉の模型（「使わない」を含む）と、
    既に読んである模型を守る。目録の先頭を常に出すと、選んだ模型と違う模型で検品の判断をし、
    「使わない」を選んでも模型を読み、読んである模型を捨てて読み直しで待たせた"""

    def _stage(self, tmp):
        from unittest import mock
        import atelier.ai.engine as engine
        catalog_first = Path(tmp) / "catalog-first.gguf"
        catalog_first.write_bytes(b"gguf")
        other = Path(tmp) / "other.gguf"
        other.write_bytes(b"gguf")

        class FakeWords:
            def __init__(self, path=None):
                self.path = catalog_first if path is None else Path(path)

            def ready(self):
                return self.path.is_file()

        return mock, engine, FakeWords, catalog_first, other

    def test_loaded_model_reused(self):
        """既に読んである模型があるときは、その模型を使う（読み直しで待たせない）"""
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            mock, engine, FakeWords, _first, loaded = self._stage(tmp)
            with mock.patch.object(engine, "Words", FakeWords), \
                    mock.patch.object(engine, "_LOADED", {str(loaded): object()}), \
                    mock.patch.object(thinker, "_chosen_words", lambda: (False, "auto"), create=True):
                got = thinker._default_model()
            self.assertIsNotNone(got)
            self.assertEqual(got.path, loaded)

    def test_user_chose_no_words(self):
        """「使わない」を選んだ利用者には、思考の模型も出さない"""
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            mock, engine, FakeWords, _first, _other = self._stage(tmp)
            with mock.patch.object(engine, "Words", FakeWords), \
                    mock.patch.object(engine, "_LOADED", {}), \
                    mock.patch.object(thinker, "_chosen_words", lambda: (True, ""), create=True):
                self.assertIsNone(thinker._default_model())

    def test_user_chosen_model_used(self):
        """利用者が選んだ模型が、目録の先頭より先に使われる"""
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            mock, engine, FakeWords, _first, chosen = self._stage(tmp)
            with mock.patch.object(engine, "Words", FakeWords), \
                    mock.patch.object(engine, "_LOADED", {}), \
                    mock.patch.object(thinker, "_chosen_words", lambda: (True, str(chosen)), create=True):
                got = thinker._default_model()
            self.assertIsNotNone(got)
            self.assertEqual(got.path, chosen)

    def test_not_chosen_falls_back_to_catalog(self):
        """選んでいない・読んでもいないときは、今までどおり目録の先頭"""
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            mock, engine, FakeWords, first, _other = self._stage(tmp)
            with mock.patch.object(engine, "Words", FakeWords), \
                    mock.patch.object(engine, "_LOADED", {}), \
                    mock.patch.object(thinker, "_chosen_words", lambda: (False, "auto"), create=True):
                got = thinker._default_model()
            self.assertIsNotNone(got)
            self.assertEqual(got.path, first)


if __name__ == "__main__":
    unittest.main()


class ResearchTest(unittest.TestCase):
    def test_checklist_shape_checked(self):
        m = Reply('[{"name": "keys", "kind": "count", "expect": 88}, {"name": "body", "kind": "shape", "expect": "rectangle"},'
                  ' {"name": "bad", "kind": "mood", "expect": "warm"}, {"name": "x", "kind": "count", "expect": "many"},'
                  ' {"name": "strings", "kind": "order", "expect": ["low", "high"]}]')
        r = thinker.research("upright piano", model=m)
        self.assertEqual([i["name"] for i in r["checklist"]], ["keys", "body", "strings"])
        self.assertEqual(r["source"], "words_model")

    def test_web_only_with_permission(self):
        called = []
        r = thinker.research("rare camera", model=Reply("[]"), ask_web=lambda s: False, fetch=lambda s: called.append(s))
        self.assertEqual((r["checklist"], called), ([], []))
        r = thinker.research("rare camera", model=Reply('[{"name": "lens", "kind": "count", "expect": 1}]'),
                             ask_web=lambda s: True, fetch=lambda s: "text")
        self.assertEqual(r["source"], "words_model")

    def test_no_model(self):
        self.assertEqual(thinker.research("torii", model=None)["checklist"], [])
