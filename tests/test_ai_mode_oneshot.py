"""AI モードは一発で出す物（利用者の決まり、2026-12-03）。

精度優先のような多段の検品・直しの繰り返しは AI モードには要らない。
AI モードの正しい形は「1 回描く → 検品を 1 回する（最低限の確認）→ 保存して終わる」。
崩れが残っても直しの回を回さず、残った崩れを正直に記録して完走する。
この試験は、崩れが消えない検品を相手にしても描く回・検品の回が増えないことを数える。
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from atelier.ai import finishers
from atelier.ai.engine import Studio
from tests.test_draw import FakePainter, FakeWords


class EngineOneShotTest(unittest.TestCase):
    """engine の AI モードの流れ（1 つの模型）: 描く 1 回、検品 1 回、直し 0 回で完走する"""

    def _draw_with_always_bad_check(self):
        painter = FakePainter()
        s = Studio(FakeWords(), painter, Path(tempfile.mkdtemp()))
        s.way = "one"
        checks = {"n": 0}

        def req_check(img, prompt):
            checks["n"] += 1
            return {"readable": True, "missing": ["hand up"], "extra": [], "people": [], "body": [], "read": {}}

        fixes = {"n": 0}

        def fix(self, image, *a, **k):
            # 本物の直しと同じく、新しい絵を返して直しの記録を残す（が、検品の崩れは消えない）
            fixes["n"] += 1
            self.hand_rounds = [{"round": 0, "bad": []}]
            return Image.new("RGB", image.size, (10, 20, 30))

        with mock.patch("atelier.qc.request_check.check", side_effect=req_check), \
                mock.patch("atelier.qc.request_check.summary", return_value=""), \
                mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}), \
                mock.patch("atelier.qc.sanity.summary", return_value=""), \
                mock.patch("atelier.ai.director.slack", return_value={"bad": []}), \
                mock.patch.object(Studio, "_fix_hands", fix, create=True), \
                mock.patch.object(Studio, "_fix_found", lambda self, image, *a, **k: image, create=True):
            # _fix_hands / _fix_found は本体から取り除き済み。create=True は「呼ばれたら記録する」見張りとして残す
            _prompt, path = s.draw("1girl, hand up", 7)
        return painter, checks, fixes, finishers.sidecar(path)

    def test_one_paint_one_check_no_fixes(self):
        painter, checks, fixes, meta = self._draw_with_always_bad_check()
        self.assertEqual(len(painter.calls), 1, "AI モードで 2 回以上描いた")
        self.assertEqual(checks["n"], 1, "AI モードで検品を繰り返した")
        self.assertEqual(fixes["n"], 0, "AI モードで直しが呼ばれた")
        self.assertEqual(len(meta["redraws"]), 1)
        self.assertIn("描かれていない: hand up", meta["redraws"][0]["bad"])
        self.assertFalse(meta["passed"], "崩れが残ったのに合格で保存された")
        self.assertEqual(meta["hand_rounds"], [])


class OmakaseOneShotTest(unittest.TestCase):
    """おまかせ（AI モードの既定の模型選び）も一発: 構図 1 回、検品 1 回、直し・描き直し 0 回"""

    def test_one_paint_one_check_no_fixes(self):
        import json
        import os
        from atelier.ai import omakase
        from atelier.models.catalog import ImageModel

        def model(repo, en=""):
            return ImageModel(repo, repo.upper(), "", "", 1.0, 20, 5.0, en=en, family="sdxl", score=70)

        compose = model("c/compose", "anime illustration, strong prompt adherence")
        hands = model("h/hands", "anime, good hands and anatomy")
        log, checks = [], {"n": 0}

        class P:
            upscale = 1.5

            def __init__(self, repo):
                self.model, self.stop, self.avoid = repo, False, ""

            def paint(self, prompt, seed, size=None, **kw):
                log.append(("paint", self.model))
                return Image.new("RGB", size or (64, 64), (200, 200, 200))

            def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
                log.append(("redraw", self.model))
                return Image.new("RGB", image.size, (10, 10, 10))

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
            checks["n"] += 1
            return {"readable": True, "bad": ["指が 6 本"], "regions": [([10, 10, 20, 20], "hand")]}

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            st = St(Path(d))
            omakase.draw(st, "剣を持った騎士の女の子", 1, lambda m: None, have=[compose, hands],
                         painter_for=lambda m: P(m.repo), check=check, size=(128, 192))
        self.assertEqual(log, [("paint", "c/compose")], "一発のはずが直し・描き直しが走った")
        self.assertEqual(checks["n"], 1, "AI モードで検品を繰り返した")
        _image, meta = st.saved
        self.assertFalse(meta["passed"])
        self.assertIn("指が 6 本", meta["left"])


if __name__ == "__main__":
    unittest.main()
