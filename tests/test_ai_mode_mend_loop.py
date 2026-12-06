"""AI モードの描く流れが、崩れが消えるまで「直す → もう一度検品する」を回すかの試験。

AI モードも模型とのやり取りを 1 回で終えない。描いた絵を検品し、崩れた所を直し、もう一度検品する、を
崩れが消えるまで回す。回数では切らず、崩れが減らない回が続いたら進みの見張り（atelier/ai/stall.py）で止め、
残った崩れを「途中」として見せる。全体を最初から描き直さず、検品した絵をその場で直す。

- engine（1 つの模型の流れ）: 崩れが 1 件ずつ減る間は何回でも直し、消えたら合格で保存する。
  いつまでも同じ崩れが残る絵は、STALL 回続けて減らなかったところで止まる
- おまかせ（omakase）: 落ちた部位を囲みの中だけ直し、減る間は回数で切らない。直しが手を替え尽くしたら
  構図を次に合う模型で描き直し、それでも減らなければ見張りで止まる

模型と検品は偽物に替える（模型は読まない）。
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from atelier.ai import finishers
from atelier.ai.engine import Studio
from tests.test_draw import FakePainter, FakeWords


class EngineMendLoopTest(unittest.TestCase):
    """engine の AI モードの流れ（1 つの模型）。速い流れ（短い頼み）ではなく、直しの回が続く流れで見る"""

    def _draw(self, flaws_after):
        """flaws_after(直した回数) が、その時の絵に残る「描かれていない物」の数を返す。
        直しは毎回新しい絵を返す（直しが効いて絵が変わった回）"""
        painter = FakePainter()
        s = Studio(FakeWords(), painter, Path(tempfile.mkdtemp()))
        s.way = "one"
        checks, fixes, said = {"n": 0}, {"n": 0}, []

        def req_check(img, prompt):
            checks["n"] += 1
            missing = [f"item {i}" for i in range(flaws_after(fixes["n"]))]
            return {"readable": True, "missing": missing, "extra": [], "people": [], "body": [], "read": {}}

        def fix(self, image, *a, **k):
            fixes["n"] += 1
            self.hand_rounds = [{"round": 0, "bad": []}]
            return Image.new("RGB", image.size, (fixes["n"] % 250, 20, 30))

        # 手・足・顔の検品も合否に入る（読めなかった検品は通さない）。ここで見るのは直しの回なので、手は読めて崩れ 0 にする
        clean_hands = {"readable": True, "bad": [], "hands": [{"box": [0, 0, 4, 4], "bad": [], "seen": True}], "feet": [], "faces": []}
        with mock.patch("atelier.qc.request_check.check", side_effect=req_check), \
                mock.patch("atelier.qc.request_check.summary", return_value=""), \
                mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}), \
                mock.patch("atelier.qc.sanity.summary", return_value=""), \
                mock.patch("atelier.qc.hand_check.check", return_value=clean_hands), \
                mock.patch("atelier.ai.director.slack", return_value={"bad": []}), \
                mock.patch("atelier.models.favorites.precise", return_value=True), \
                mock.patch.object(Studio, "_fix_hands", fix), \
                mock.patch.object(Studio, "_fix_found", lambda self, image, *a, **k: image):
            _prompt, path = s.draw("1girl, hand up", 7, said.append)
        return painter, checks["n"], fixes["n"], finishers.sidecar(path), said

    def test_mends_until_clean_without_a_round_limit(self):
        # 崩れ 6 件が直すたびに 1 件ずつ減る。回数で切らずに 6 回直し、崩れが消えたら合格で保存する
        painter, checks, fixes, meta, _said = self._draw(lambda n: max(0, 6 - n))
        self.assertEqual(len(painter.calls), 1, "全体を最初から描き直した")
        self.assertEqual(fixes, 6, "崩れが減っている間に直しを止めた")
        self.assertEqual(checks, 7, "直したあとの検品が足りない、または同じ絵を 2 度測った")   # 描いた絵と、直すたびに 1 回
        self.assertTrue(meta["passed"])
        self.assertEqual(meta["redraws"][-1]["bad"], [])

    def test_endless_flaw_stops_when_progress_stalls(self):
        # いつまでも同じ崩れが 1 件残る。回数ではなく、STALL 回続けて減らなかったところで止まる
        painter, checks, fixes, meta, said = self._draw(lambda n: 1)
        self.assertEqual(len(painter.calls), 1, "全体を最初から描き直した")
        self.assertEqual(fixes, Studio.STALL + 1, "見張りの前に止めた、または見張りで止まらなかった")
        self.assertEqual(checks, fixes + 1)
        self.assertFalse(meta["passed"], "崩れが残ったのに合格で保存された")
        self.assertIn("描かれていない: item 0", meta["redraws"][-1]["bad"])
        self.assertTrue(any("回続けて直しても崩れが減らなかった" in m for m in said), said)
        self.assertTrue(any("途中" in m for m in said), said)


class OmakaseMendLoopTest(unittest.TestCase):
    """おまかせ（AI モードの模型選び）。数を渡さない本物の形（Studio に REDRAW_TRIES・FIX_ROUNDS が無い）で見る"""

    def _draw(self, flaws_after):
        from atelier.ai import omakase
        from atelier.models.catalog import ImageModel

        def model(repo, en=""):
            return ImageModel(repo, repo.upper(), "", "", 1.0, 20, 5.0, en=en, family="sdxl", score=70)

        compose = model("c/compose", "anime illustration, strong prompt adherence")
        hands = model("h/hands", "anime, good hands and anatomy")
        log, state = [], {"redraws": 0}

        class P:
            upscale = 1.5

            def __init__(self, repo):
                self.model, self.stop, self.avoid = repo, False, ""

            def paint(self, prompt, seed, size=None, **kw):
                log.append(("paint", self.model))
                return Image.new("RGB", size or (64, 64), (200, 200, 200))

            def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
                state["redraws"] += 1
                log.append(("redraw", self.model))
                return Image.new("RGB", image.size, (10, state["redraws"] % 250, 10))

        class Words:
            def to_prompt(self, text, tags=True):
                return text

        class St:
            def __init__(self, out):
                self.words, self.painter, self.out, self.saved = Words(), P("x/now"), out, None

            def _save(self, image, seed, meta):
                self.saved = (image, meta)
                p = self.out / f"{seed}.png"
                image.save(p)
                p.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8")
                return p

            def _inspect(self, path, say):
                pass

        def check(image, prompt):
            n = flaws_after(state["redraws"])
            return {"readable": True, "bad": [f"指の崩れ {i}" for i in range(n)],
                    "regions": [([10, 10, 20, 20], "hand")] if n else []}

        said = []
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            st = St(Path(d))
            omakase.draw(st, "剣を持った騎士の女の子", 1, said.append, have=[compose, hands],
                         painter_for=lambda m: P(m.repo), check=check, size=(128, 192))
        return log, st.saved[1], said

    def test_mends_inside_the_box_until_clean_without_a_round_limit(self):
        # 崩れ 8 件が直すたびに 1 件ずつ減る。回数で切らずに 8 回直し、構図は描き直さない
        log, meta, _said = self._draw(lambda n: max(0, 8 - n))
        self.assertEqual([m for k, m in log if k == "paint"], ["c/compose"], "直せる絵の構図を描き直した")
        self.assertEqual(len([1 for k, _m in log if k == "redraw"]), 8, "崩れが減っている間に直しを止めた")
        self.assertTrue(meta["passed"])
        self.assertEqual(meta["left"], [])

    def test_recomposes_with_the_next_model_and_stops_when_progress_stalls(self):
        # いつまでも同じ崩れが残る。直しが手を替え尽くしたら構図を次の模型で描き直し、
        # 描き直しても減らなければ見張りで止まって、残った崩れを途中として見せる（回り続けない）
        log, meta, said = self._draw(lambda n: 1)
        paints = [m for k, m in log if k == "paint"]
        self.assertGreater(len(paints), 1, "直せなかったのに構図を描き直さなかった")
        self.assertEqual(set(paints), {"c/compose", "h/hands"}, "構図を次に合う模型で描き直していない")
        self.assertTrue([1 for k, _m in log if k == "redraw"], "落ちた部位を直していない")
        self.assertFalse(meta["passed"])
        self.assertIn("指の崩れ 0", meta["left"])
        self.assertTrue(any("描き直しを止めます" in m for m in said), said)


if __name__ == "__main__":
    unittest.main()
