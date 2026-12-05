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

    def test_paint_once_and_no_redraw_or_refine(self):
        """1 つの模型で描く道: paint が 1 回、redraw・refine は 0 回"""
        painter = FakePainter()
        painter.redraw = mock.Mock(side_effect=AssertionError("AI モードで redraw を呼んだ"))
        painter.refine = mock.Mock(side_effect=AssertionError("AI モードで refine を呼んだ"))
        paint = mock.Mock(wraps=painter.paint)
        painter.paint = paint
        s = Studio(FakeWords(), painter, Path(tempfile.mkdtemp()))
        s.way = "one"
        with mock.patch("atelier.qc.request_check.check",
                        return_value={"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {}}), \
                mock.patch("atelier.qc.request_check.summary", return_value=""), \
                mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}), \
                mock.patch("atelier.qc.sanity.summary", return_value=""), \
                mock.patch("atelier.ai.director.slack", return_value={"bad": []}):
            s.draw("1girl, hand up", 7)
        self.assertEqual(paint.call_count, 1)
        painter.redraw.assert_not_called()
        painter.refine.assert_not_called()

    def test_precise_single_note_says_one_draw(self):
        """細かい頼み・プリセットで模型を 1 つ選んだ回の知らせが、事実（1 回で描く）と合う。「工程を分けて描きます」と言わない"""
        from atelier.ai import omakase
        s = Studio(FakeWords(), FakePainter(), Path(tempfile.mkdtemp()))
        s.way = "auto"
        said = []
        with mock.patch.object(s, "image_mode", return_value="single"), \
                mock.patch("atelier.models.favorites.precise", return_value=True), \
                mock.patch.object(omakase, "draw", return_value=("p", Path("x.png"))) as od:
            s._draw("1girl", 7, on_status=said.append)
        od.assert_called_once()
        self.assertFalse(any("工程を分けて" in m for m in said), said)
        self.assertTrue(any("1 回で描きます" in m for m in said), said)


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

            def _inspect(self, path, say, image=None):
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


class OmakaseOnePaintTest(unittest.TestCase):
    """おまかせ・お気に入りの道（omakase.draw）も、描くのは 1 回だけ。小さく描いて広げて描き直す 2 回描きと、
    自動の 2 段（構図の模型と仕上げの模型で 2 回描く）は、AI モードでは通さない"""

    def setUp(self):
        import os
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_small_family_paints_once_at_full_size_without_redraw(self):
        """小さく描く世代（sd15）の模型でも、仕上がりの大きさで paint を 1 回だけ呼び、redraw を呼ばない"""
        from atelier.ai import omakase
        from tests.test_omakase import OK, FakePainter, FakeStudio, checker, model
        log = []
        st = FakeStudio(Path(self.tmp.name))
        sd15 = model("c/compose", "anime illustration, strong prompt adherence", family="sd15")
        omakase.draw(st, "騎士の女の子", 1, lambda m: None, have=[sd15], painter_for=lambda m: FakePainter(m.repo, log),
                     check=checker([OK]), size=(832, 1216))
        self.assertEqual(log, [("paint", "c/compose", (832, 1216))], "AI モードで 2 回描いた（小さく描いて広げて描き直した）")
        self.assertEqual(st.saved[0].size, (832, 1216))

    def test_auto_does_not_switch_to_two_stage(self):
        """おまかせでは、2 段の部品があっても自動で 2 段にしない（構図と仕上げの 2 回描きをしない）"""
        from atelier.ai import omakase
        from tests.test_omakase import COMPOSE, DIT, OK, FakePainter, FakeStudio, checker
        log, asked = [], []
        st = FakeStudio(Path(self.tmp.name))
        st._two_stage_models = lambda base, ref, say: (asked.append(1), (DIT, COMPOSE))[1]
        with mock.patch.object(omakase, "_compose_two", return_value=(Image.new("RGB", (64, 64)), "tags")) as two:
            omakase.draw(st, "騎士", 1, lambda m: None, have=[COMPOSE], painter_for=lambda m: FakePainter(m.repo, log),
                         check=checker([OK]), size=(128, 192))
        two.assert_not_called()
        self.assertEqual(asked, [], "おまかせで 2 段の模型を探した")
        self.assertEqual([e[0] for e in log], ["paint"])

    def test_favorites_with_both_roles_still_use_two_stage(self):
        """お気に入りで構図と仕上げの両方を決めた（two_fixed）ときは、利用者が選んだ 2 段なので今までどおり 2 段で描く"""
        from atelier.ai import omakase
        from atelier.models import favorites as favmodels
        from tests.test_omakase import COMPOSE, DIT, OK, FakePainter, FakeStudio, checker
        log = []
        st = FakeStudio(Path(self.tmp.name))
        st._two_parts_ready = lambda say: True
        st._two_stage_models = mock.Mock(side_effect=AssertionError("お気に入りの 2 段で、自動の 2 段を探した"))
        with mock.patch.object(favmodels, "two_stage", return_value=(DIT, COMPOSE)), \
                mock.patch.object(omakase, "_compose_two", return_value=(Image.new("RGB", (64, 64)), "tags")) as two:
            omakase.draw(st, "騎士", 1, lambda m: None, have=[COMPOSE, DIT], painter_for=lambda m: FakePainter(m.repo, log),
                         check=checker([OK]), size=(128, 192), mode=favmodels.FAV)
        two.assert_called_once()
        self.assertNotIn("paint", [e[0] for e in log])

    def test_favorites_without_compose_role_do_not_switch_to_two_stage(self):
        """お気に入りで構図の模型を決めていないときも、自動で 2 段にしない（利用者がはっきり選んだ 2 段ではない）"""
        from atelier.ai import omakase
        from atelier.models import favorites as favmodels
        from tests.test_omakase import COMPOSE, DIT, OK, FakePainter, FakeStudio, checker
        log = []
        st = FakeStudio(Path(self.tmp.name))
        st._two_stage_models = mock.Mock(return_value=(DIT, COMPOSE))
        with mock.patch.object(favmodels, "two_stage", return_value=None), \
                mock.patch.object(favmodels, "load", return_value={}), \
                mock.patch.object(omakase, "_compose_two", return_value=(Image.new("RGB", (64, 64)), "tags")) as two:
            omakase.draw(st, "騎士", 1, lambda m: None, have=[COMPOSE], painter_for=lambda m: FakePainter(m.repo, log),
                         check=checker([OK]), size=(128, 192), mode=favmodels.FAV)
        two.assert_not_called()
        st._two_stage_models.assert_not_called()
        self.assertEqual([e[0] for e in log], ["paint"])


class OmakaseHandCheckOnceTest(unittest.TestCase):
    """手と指の検品は 1 枚に 1 回。おまかせの検品（_default_check）で測った結果を、描き終えたあとの検品（_inspect）が使う"""

    def test_hand_check_runs_once_and_record_is_kept(self):
        import os
        from atelier.ai import omakase
        from tests.test_draw import FakePainter as DrawPainter
        from tests.test_omakase import COMPOSE
        hands = {"n": 0}
        res = {"readable": True, "bad": [], "hands": []}

        def hand_check(image, asked=""):
            hands["n"] += 1
            return dict(res)
        painter = DrawPainter()
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}), \
                mock.patch("atelier.qc.hand_check.check", side_effect=hand_check), \
                mock.patch("atelier.qc.request_check.check",
                           return_value={"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {}}), \
                mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}), \
                mock.patch("atelier.qc.original_qc.check",
                           return_value={"readable": True, "measured": True, "bad": [], "regions": [], "notes": []}):
            s = Studio(FakeWords(), painter, Path(d))
            _prompt, path = omakase.draw(s, "騎士の女の子", 1, lambda m: None, have=[COMPOSE],
                                         painter_for=lambda m: painter, size=(64, 96))
            self.assertEqual(hands["n"], 1, "同じ絵の手と指を 2 度測った")
            self.assertEqual(len(painter.calls), 1)
            self.assertEqual(s.last_check, res)
            from atelier.ai import finishers
            self.assertEqual(finishers.read_record(path, "check.json"), res, "check.json の記録が残っていない")


def _window_bases():
    """窓の試験の土台（画面の無い本物の窓と、門のある偽の描き手）。読むのに PySide6 が要るので、使う所で読む"""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("ATELIER_CHECK", "off")
    from tests import test_layout_while_drawing as LW
    from tests import test_reveal_pro_only as RP
    return LW, RP


LW, RP = _window_bases()


class PreviewsPainter(LW.GatePainter):
    """描き始めたら途中の絵を 3 枚出し、試験が門を開けるまで待つ"""
    COLORS = ((90, 90, 160), (60, 140, 60), (160, 60, 60))

    def paint(self, prompt, seed, on_step=None, **kw):
        self.calls.append((prompt, seed))
        size = kw.get("size") or (64, 96)
        for c in self.COLORS:
            if kw.get("on_preview"):
                kw["on_preview"](Image.new("RGB", size, c))
        self._hold()
        return Image.new("RGB", size, LW.DONE)


class WindowOneShotTest(RP.Base):
    """窓: AI モードで描いている間は、途中の絵をキャンバスにもポップアップにも出さない。描き終えたら絵を 1 回で置く"""
    painter_class = PreviewsPainter

    def setUp(self):
        super().setUp()
        from atelier.app.window.jobs import Job
        gap = mock.patch.object(Job, "PREVIEW_GAP", 0.0)   # 途中の絵を間引かずに全部窓へ渡す（3 枚とも届いたかを数える）
        gap.start()
        self.addCleanup(gap.stop)

    def test_no_preview_while_drawing_and_one_result(self):
        w = self.w
        frames = len(w.recorder.frames)
        with RP.Watch(w) as seen:
            self.start()
            self.wait(lambda: len(w.recorder.frames) >= frames + len(PreviewsPainter.COLORS), "途中の絵が窓に届かない")
            self.pump(60)
            self.assertFalse(RP.overlay_on(w), "AI モードで描いている間に、途中の絵をキャンバスに重ねた")
            thumb = w.progress_popup.thumb
            pm = thumb.pixmap()
            self.assertTrue(thumb.isHidden() or pm is None or pm.isNull(), "AI モードの途中の絵を進みのポップアップに出した")
            self.assertEqual(seen.shows, [], "AI モードの途中の絵に筆の見せ方を通した")
            self.painter.gate.set()
            LW.wait_idle(self.qapp, w, 120)
            LW.wait_bg(self.qapp, w)
            self.assert_plain(seen, "AI モードで描いた絵")
            self.assertEqual([name for name, _o, _p in seen.put], ["AI の絵 1"], "絵を 1 回で置いていない")
        self.assertEqual(self.failed, [])
        self.assertEqual(len(self.painter.calls), 1, "AI モードで 2 回以上描いた")
        self.assertEqual(len(w.images), 1)
        self.assert_canvas_is(Image.open(w.images[0]), "AI モードで描いた絵")
        self.assert_idle()


if __name__ == "__main__":
    unittest.main()
