"""おまかせ（atelier/ai/omakase.py）: 描いて検品まで済んだ絵は、あとの直しや構図の描き直しの模型が落ちても捨てない。

前は、直しの模型（redraw）や 2 回目からの構図の模型が例外を投げると、検品まで済んだ絵を捨てて omakase.draw ごと抜け、
絵は保存もキャンバスへの置き換えもされなかった。1 つの模型の流れ（engine.Studio._draw）は直しの例外を受けて
直す前の絵を渡しているので、おまかせも同じく、それまでで一番良い絵を「途中」として残った崩れを添えて保存する。
利用者が止めたとき（Stopped）と、まだ 1 枚も描けていないときは、これまでどおり例外で抜ける。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atelier.ai import omakase
from atelier.ai.engine import MemoryPaused, Stopped
from atelier.ai.memory_budget import OverBudget
from tests.test_omakase import BAD_HAND, COMPOSE, HANDS, FakePainter, FakeStudio


class FailingFixPainter(FakePainter):
    """構図（paint、絵全体の描き直し）は描けるが、囲みの直し（redraw）で error を投げる"""

    def __init__(self, repo, log, error):
        super().__init__(repo, log)
        self.error = error

    def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
        if mask.getextrema() != (255, 255):
            self.log.append(("redraw-failed", self.model))
            raise self.error
        return super().redraw(prompt, seed, image, mask, strength, **kw)


class FailingRedrawPainter(FakePainter):
    """最初の構図だけ描け、2 回目からの構図（paint）で error を投げる"""

    def __init__(self, repo, log, error, paints):
        super().__init__(repo, log)
        self.error, self.paints = error, paints

    def paint(self, prompt, seed, size=None, **kw):
        self.paints.append(self.model)
        if len(self.paints) > 1:
            raise self.error
        return super().paint(prompt, seed, size=size, **kw)


class KeepsCheckedImageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def draw(self, painter_for):
        st = FakeStudio(Path(self.tmp.name))
        said = []
        always_bad = lambda image, prompt: dict(BAD_HAND)   # 直しても崩れが残る
        omakase.draw(st, "剣を持った騎士の女の子", 1, said.append, have=[COMPOSE, HANDS],
                     painter_for=painter_for, check=always_bad, size=(128, 192))
        return st, said

    def test_fix_model_failure_keeps_first_image(self):
        errors = [RuntimeError("直しの模型が読めない"), OSError("模型のファイルが欠けている"),
                  OverBudget("控えめに動かす設定を超える"), MemoryPaused("メモリが空かない")]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                log = []
                st, said = self.draw(lambda m: FailingFixPainter(m.repo, log, error))
                self.assertIn(("redraw-failed", "h/hands"), [e[:2] for e in log])   # 直しの模型は本当に落ちた
                self.assertIsNotNone(st.saved, "直しの模型が落ちても、描いて検品した絵は保存する")
                image, meta = st.saved
                self.assertEqual(meta["seed"], 1)                       # 最初に描いた絵（種 1）が残る
                self.assertFalse(meta["passed"])                        # 崩れが残ったので通っていない
                self.assertEqual(meta["left"], BAD_HAND["bad"])          # 残った崩れを添える
                self.assertTrue(any("直す前の絵を使います" in s for s in said))
                self.assertTrue(any("途中" in s for s in said))

    def test_redraw_failure_after_checked_image_keeps_it(self):
        for error in [RuntimeError("構図の模型が読めない"), OverBudget("控えめに動かす設定を超える"),
                      MemoryPaused("メモリが空かない")]:
            with self.subTest(error=type(error).__name__):
                log, paints = [], []
                st, said = self.draw(lambda m: FailingRedrawPainter(m.repo, log, error, paints))
                self.assertGreaterEqual(len(paints), 2)                  # 2 回目の構図で本当に落ちた
                self.assertIsNotNone(st.saved, "構図の描き直しが落ちても、前に描いて検品した絵は保存する")
                _, meta = st.saved
                self.assertEqual(meta["seed"], 1)
                self.assertFalse(meta["passed"])
                self.assertEqual(meta["left"], BAD_HAND["bad"])

    def test_first_composition_failure_still_raises(self):
        # まだ 1 枚も描けていないときは、渡す絵が無い。呼ぶ側（draw_anyway）の描き直しに任せるため例外で抜ける
        class Broken(FakePainter):
            def paint(self, prompt, seed, size=None, **kw):
                raise RuntimeError("構図の模型が読めない")

        with self.assertRaises(RuntimeError):
            self.draw(lambda m: Broken(m.repo, []))

    def test_stop_during_fix_is_not_swallowed(self):
        # 利用者が止めたのに「直しで落ちました」として続け、保存しない
        log = []
        with self.assertRaises(Stopped):
            self.draw(lambda m: FailingFixPainter(m.repo, log, Stopped()))

    def test_refusal_in_fix_prompt_is_not_swallowed(self):
        # 構図の模型（文で頼む世代）の言葉は通り、直しの模型（タグの世代）の言葉で子どもの守りの判定が止めたときは、
        # 直しの失敗として前の絵を保存せず、今までどおり止める（判定そのものは偽物に替え、止める所の 1 か所は変えない）
        from tests.test_omakase import DIT
        st = FakeStudio(Path(self.tmp.name))
        log = []
        with mock.patch("atelier.ai.engine.refused", lambda p: p.startswith("tags: ")):
            with self.assertRaises(ValueError):
                omakase.draw(st, "看板の文字", 1, lambda s: None, have=[DIT, HANDS],
                             painter_for=lambda m: FakePainter(m.repo, log), check=lambda i, p: dict(BAD_HAND),
                             size=(128, 192))
        self.assertIn(("paint", "d/dit"), [e[:2] for e in log])   # 構図は描けてから、直しの言葉で止まった
        self.assertIsNone(st.saved)


if __name__ == "__main__":
    unittest.main()
