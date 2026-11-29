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

    def test_words_as_list(self):
        """言葉を配列で返す答えも、照らし合わせてから使う（Qwen3.5 4B の答えの形）"""
        m = Reply('{"area": "background", "how": "erase_redraw", "words": ["school building", "sunset"], "strength": 0.7}')
        r = thinker.complement("school, blue sky, scenery", "下塗り", "背景", flaws=["描かれていない: school"], model=m)
        self.assertEqual(r["source"], "thinker")
        self.assertIn("school building", r["words"])
        self.assertNotIn("sunset", r["words"])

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
        with TemporaryDirectory() as d:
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
        """精度優先で直しが入っても、頼みの言葉（request_words）は渡した頼みのままで、補完は別の欄に残る"""
        import json
        from tempfile import TemporaryDirectory
        from tests import test_phases as tp
        prompt = "1girl, solo, classroom, sunset"
        with TemporaryDirectory() as d:
            try:
                tp.phases.draw(tp.FakePainter(), prompt, 1, (64, 96), Path(d), checks=tp.hand_only_checks(),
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


if __name__ == "__main__":
    unittest.main()


class ResearchTest(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        self._d = TemporaryDirectory()
        self.kp = Path(self._d.name) / "knowledge.json"   # 利用者の置き場に書かない

    def tearDown(self):
        self._d.cleanup()

    def test_checklist_shape_checked(self):
        m = Reply('[{"name": "keys", "kind": "count", "expect": 88}, {"name": "body", "kind": "shape", "expect": "rectangle"},'
                  ' {"name": "bad", "kind": "mood", "expect": "warm"}, {"name": "x", "kind": "count", "expect": "many"},'
                  ' {"name": "strings", "kind": "order", "expect": ["low", "high"]}]')
        r = thinker.research("upright piano", model=m, path=self.kp)
        self.assertEqual([i["name"] for i in r["checklist"]], ["keys", "body", "strings"])
        self.assertEqual(r["source"], "words_model")

    def test_web_only_with_permission(self):
        called = []
        r = thinker.research("rare camera", model=Reply("[]"), ask_web=lambda s: False, fetch=lambda s: called.append(s), path=self.kp)
        self.assertEqual((r["checklist"], called), ([], []))
        r = thinker.research("rare camera", model=Reply('[{"name": "lens", "kind": "count", "expect": 1}]'),
                             ask_web=lambda s: True, fetch=lambda s: "text", path=self.kp)
        self.assertEqual(r["source"], "words_model")

    def test_no_model(self):
        self.assertEqual(thinker.research("torii", model=None, path=self.kp)["checklist"], [])


class ChunkTest(unittest.TestCase):
    def test_chunk_split_then_checked(self):
        """文の塊はタグに割ってから照らす。頼みに無い語（blue sky、buildings、boy）は捨て、頼みを変えない"""
        keep, drop = thinker.check_words("beach sand waves blue sky white clouds distant town buildings",
                                         "beach, town, sea, scenery, no humans")
        self.assertEqual(keep, ["beach", "sand", "waves", "town"])
        self.assertTrue(any("sky" in d for d in drop))
        keep, drop = thinker.check_words("dog running with 1 boy and child", "dog, 1boy, child, running")
        self.assertNotIn("boy", keep)

    def test_chunk_never_changes_request(self):
        """どんな塊が返っても、頼みにある時間・空・天気を変える語と、頼みに無い人物は通らない"""
        m = Reply('{"area": "background", "how": "erase_redraw", '
                  '"words": "sunset orange sky with 2girls and night sky over the school building", "strength": 0.6}')
        for p in ("school, blue sky, scenery, no humans", "train station, platform, day, scenery"):
            r = thinker.complement(p, "下塗り", "背景", flaws=["背景が違う"], model=m)
            got = thinker._tags(r["words"])
            for bad in ("sunset", "orange sky", "night", "night sky", "2girls"):
                self.assertNotIn(bad, got, p)
            sent = thinker.merge(p, r["words"])
            self.assertTrue(sent.startswith(p))   # 頼みの言葉は先頭にそのまま

    def test_system_asks_short_tags(self):
        self.assertIn("short comma separated tags", thinker.SYSTEM)


class VisionTest(unittest.TestCase):
    def test_unknown_not_used(self):
        """判断できない所は unknown のまま返し、推測で埋めて使わない"""
        a = thinker.parse_vision('{"seen": [], "verdict": "unknown", "certainty": 0.9, "against": "none"}')
        self.assertEqual(a["verdict"], "unknown")
        self.assertFalse(thinker.usable(a))

    def test_judgement_without_facts_is_unknown(self):
        a = thinker.parse_vision('{"seen": [], "verdict": "wrong", "certainty": 0.95, "against": "request"}')
        self.assertEqual(a["verdict"], "unknown")
        self.assertFalse(thinker.usable(a))

    def test_self_certainty_not_trusted(self):
        """模型が自分で言う確かさは使わない。2 回聞いてそろった判断（agreed）だけを使う"""
        a = thinker.parse_vision('{"seen": ["six fingers"], "verdict": "wrong", "certainty": 0.99, "against": "left_right"}')
        self.assertFalse(thinker.usable(a))
        self.assertTrue(thinker.usable(dict(a, agreed=True)))
        self.assertFalse(thinker.DECIDES_REDRAW)

    def test_second_ask_not_mirrored(self):
        """2 回目は左右反転しない（文字・ロゴ・時計・矢印は反転すると別の物になる）。少しずらし、拡大を変えた切り出しで聞く"""
        from PIL import Image, ImageDraw

        class Keep:
            def __init__(self):
                self.seen = []

            def ready(self):
                return True

            def ask(self, images, text, **k):
                self.seen.append(images[0])
                return '{"seen": ["arrow"], "verdict": "ok", "certainty": 0.5}'
        im = Image.new("RGB", (200, 200), "white")
        ImageDraw.Draw(im).polygon([(20, 50), (80, 50), (80, 30), (120, 60), (80, 90), (80, 70), (20, 70)], fill="black")   # 右向きの矢印
        v = Keep()
        thinker.inspect(v, im, (10, 20, 130, 100), "arrow sign", "矢印")
        a, b = v.seen
        import numpy as np
        from PIL import ImageOps
        want = thinker.views(im, thinker.again_box((10, 20, 130, 100), im.size), margin=thinker.MARGIN * 1.6)[0][0]
        self.assertEqual(np.asarray(b).tobytes(), np.asarray(want).tobytes())   # 2 回目はずらして拡大を変えた切り出しそのもの
        self.assertNotEqual(np.asarray(b).tobytes(), np.asarray(ImageOps.mirror(want)).tobytes())   # 反転していない
        self.assertNotEqual(a.size + (np.asarray(a).tobytes(),), b.size + (np.asarray(b).tobytes(),))   # 同じ切り出しの繰り返しではない
        self.assertNotIn("mirror(", open(thinker.__file__, encoding="utf-8").read().split("def inspect")[1])

    def test_two_answers_must_agree(self):
        from PIL import Image

        class Flip:
            def __init__(self, replies):
                self.replies = list(replies)

            def ready(self):
                return True

            def ask(self, images, text, **k):
                return self.replies.pop(0)
        im = Image.new("RGB", (100, 100), "white")
        w = '{"seen": ["six fingers"], "verdict": "wrong", "certainty": 0.9}'
        o = '{"seen": ["five fingers"], "verdict": "ok", "certainty": 0.9}'
        r = thinker.inspect(Flip([w, o]), im, (10, 10, 40, 40), "1girl", "手")
        self.assertEqual((r["answer"]["verdict"], r["use"]), ("unknown", False))
        r = thinker.inspect(Flip([w, w]), im, (10, 10, 40, 40), "1girl", "手")
        self.assertEqual((r["answer"]["verdict"], r["use"]), ("wrong", True))

    def test_bad_shape(self):
        for t in ("no", '{"verdict": "maybe", "seen": ["x"], "certainty": 0.9}', '{"seen": ["x"]}',
                  '{"verdict": "ok", "seen": 3}'):
            self.assertIsNone(thinker.parse_vision(t), t)

    def test_zoom_enlarges_crop(self):
        from PIL import Image
        im = Image.new("RGB", (1000, 800), "white")
        z = thinker.zoom(im, (10, 10, 50, 30))
        self.assertEqual(max(z.size), thinker.ZOOM)
        self.assertEqual(thinker.mirror_box((10, 0, 50, 5), 1000), (950, 0, 990, 5))

    def test_inspect_passes_context_and_never_fills_unknown(self):
        from PIL import Image

        class V:
            def __init__(self, reply):
                self.reply, self.got = reply, None

            def ready(self):
                return True

            def ask(self, images, text, **k):
                self.got = (len(images), text)
                return self.reply
        im = Image.new("RGB", (200, 200), "white")
        v = V('{"seen": [], "verdict": "unknown", "certainty": 0.5, "against": "none"}')
        r = thinker.inspect(v, im, (10, 10, 60, 60), "1girl, waving", "手", previous=im)
        self.assertEqual(v.got[0], 3)   # 拡大した囲み、左右の対の側、前の工程の同じ所
        self.assertIn(thinker.NO_THINK, thinker.VISION_SYSTEM + "\n" + thinker.NO_THINK)
        self.assertIn("1girl, waving", v.got[1])
        self.assertFalse(r["use"])
        self.assertEqual(thinker.inspect(None, im, (0, 0, 5, 5), "x", "手")["use"], False)


class GrowTest(unittest.TestCase):
    """判らなければ調べて参考と見比べ、分かった事を覚え、イレギュラーは崩れにせず、追い付いた題材から任せる"""
    def setUp(self):
        from tempfile import TemporaryDirectory
        self._d = TemporaryDirectory()
        self.dir = Path(self._d.name)
        self.kp = self.dir / "knowledge.json"

    def tearDown(self):
        self._d.cleanup()

    def _vision(self, replies):
        class V:
            def __init__(self):
                self.replies, self.calls = list(replies), []

            def ready(self):
                return True

            def ask(self, images, text, **k):
                self.calls.append((len(images), text))
                return self.replies.pop(0)
        return V()

    def test_unknown_then_research_and_compare(self):
        from PIL import Image
        lib = self.dir / "library" / "bicycle"
        lib.mkdir(parents=True)
        Image.new("RGB", (32, 32), "white").save(lib / "bicycle-side.png")
        u = '{"seen": [], "verdict": "unknown", "certainty": 0.1}'
        w = '{"seen": ["three wheels"], "verdict": "wrong", "certainty": 0.9, "against": "request"}'
        v = self._vision([u, u, w, w])
        m = Reply('[{"name": "wheels", "kind": "count", "expect": 2}]')
        im = Image.new("RGB", (100, 100), "white")
        got = thinker.consult(v, im, (10, 10, 60, 60), "bicycle", "bicycle", "bicycle", model=m,
                              library=self.dir / "library", path=self.kp)
        self.assertEqual(got["steps"], ["読む", "調べる", "見比べる", "覚える"])
        self.assertEqual(got["answer"]["verdict"], "wrong")
        self.assertIn("wheels count 2", v.calls[-1][1])          # 調べた項目を添えて読み直す
        self.assertGreater(v.calls[-1][0], v.calls[0][0])        # 参考の絵を並べて読み直す
        k = thinker.remembered("bicycle", self.kp)
        self.assertEqual(k["checklist"][0]["expect"], 2)
        self.assertTrue(k["references"])
        # 次からは覚えた項目を使い、調べ直さない
        r = thinker.research("bicycle", model=Reply("[]"), path=self.kp)
        self.assertEqual(r["source"], "knowledge")

    def test_never_remembers_style(self):
        data = {"cat": {"checklist": [], "words": "sunset", "style": "watercolor", "matches": {"n": 1, "same": 1}}}
        thinker.save_knowledge(data, self.kp)
        self.assertEqual(set(thinker.remembered("cat", self.kp)), {"checklist", "matches"})

    def test_irregular_not_a_flaw(self):
        from PIL import Image
        w = '{"seen": ["six fingers"], "verdict": "wrong", "certainty": 0.9, "against": "none"}'
        im = Image.new("RGB", (100, 100), "white")
        got = thinker.consult(self._vision([w, w]), im, (10, 10, 60, 60), "monster, unusual hand", "手", "hand",
                              model=None, path=self.kp)
        self.assertEqual((got["answer"]["verdict"], got["irregular"]), ("ok", True))
        got = thinker.consult(self._vision([w, w]), im, (10, 10, 60, 60), "1girl, waving", "手", "hand", model=None, path=self.kp)
        self.assertEqual(got["answer"]["verdict"], "wrong")
        w2 = '{"seen": ["no hat"], "verdict": "wrong", "certainty": 0.9, "against": "request"}'
        got = thinker.consult(self._vision([w2, w2]), im, (10, 10, 60, 60), "unusual hat", "帽子", "hat", model=None, path=self.kp)
        self.assertEqual(got["answer"]["verdict"], "wrong")   # 頼みとの食い違いは、変わった形の頼みでも崩れ

    def test_hand_over_only_when_caught_up(self):
        for _ in range(thinker.HAND_OVER_LEAST - 1):
            thinker.record_match("hand", "wrong", True, self.kp)
        self.assertFalse(thinker.trusted("hand", self.kp))
        for _ in range(2):
            thinker.record_match("hand", "unknown", True, self.kp)   # 判らないは外れとして数える（29/31 で届かない）
        self.assertFalse(thinker.trusted("hand", self.kp))
        for _ in range(40):
            thinker.record_match("hand", "ok", False, self.kp)
        self.assertTrue(thinker.trusted("hand", self.kp))
        self.assertFalse(thinker.trusted("car", self.kp))
