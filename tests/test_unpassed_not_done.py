"""検品を通らなかった絵・検品できなかった絵に、窓が「描けました」「できました」と出さないこと（AI モード・おまかせ・2 段）。

出来たかを決めるのは利用者で、AI は通らなかった絵を出来たと言わず、見つけた崩れを先に書いて判断を渡す
（CLAUDE.md の「ユーザーの決めたこと」）。窓は Pro モードの回（工程の記録のある回）だけを未完成と出し、
AI モード・おまかせ・2 段で検品を通らなかった絵には緑の「描けました」と「できました」を出していた。
担当編集者も、通らなかった絵に「通った絵を保存して渡す」と知らせていた。
描く模型と検品の部品だけを偽物に替え、窓の「描く」から知らせまでは本物の経路を通す"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts  # noqa: E402

MISSING = {"readable": True, "missing": ["red scarf"], "extra": [], "read": {"1girl": 0.9}}
ALL_THERE = {"readable": True, "missing": [], "extra": [], "read": {"1girl": 0.9, "red scarf": 0.9}}
BODY_OK = {"readable": True, "bad": [], "avoid": []}
# 手・足・顔の検品も AI モードの合否に入る（読めなかった検品は通さない）。手は読めて崩れ 0 にし、頼んだ物の検品で合否を分ける
HANDS_OK = {"readable": True, "bad": [], "hands": [{"box": [0, 0, 4, 4], "bad": [], "seen": True}], "feet": [], "faces": []}


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class WindowDraw:
    """窓の「描く」を押して、描き終えるまで回す。窓の知らせ（notify）、終わりの表示（_end）、
    進み具合の欄に書いた行（say）、裏の糸からの進み（activity.status）を覚える。どれも画面の糸で呼ばれる"""

    def open(self, studio, ai_way="おまかせ", count=1):
        from atelier.ai import engine
        from atelier.app.main_window import Window
        from atelier.app.settings import AI_MODE
        engine.STOP.clear()   # 前の試験が止めた旗を残していると、描く前に止まる
        assume_parts(self)
        app()
        w = Window(studio)
        self.addCleanup(lambda: (setattr(w, "closing_checked", True), setattr(w, "dirty", False), w.close()))
        w.settings.set("output_dir", str(studio.out))
        w.settings.set("ai_way", ai_way)
        w.choose_way(AI_MODE)
        w._pick_way()
        w.ai_panel.set_count(count)
        self.notes, self.ended, self.said, self.steps = [], [], [], []
        notify, end, say, status = w.notify, w._end, w.say, w.activity.status
        w.notify = lambda title, kind="info", body="", **k: (self.notes.append((title, kind, body)), notify(title, kind, body, **k))[1]
        w._end = lambda msg: (self.ended.append(msg), end(msg))[1]
        w.say = lambda text, *a, **k: (self.said.append(str(text)), say(text, *a, **k))[1]
        w.activity.status = lambda msg, *a, **k: (self.steps.append(str(msg)), status(msg, *a, **k))[1]
        return w

    def press(self, w, text="1girl, red scarf"):
        a = app()
        w.entry.setText(text)
        w.send()
        for _ in range(4000):
            a.processEvents()
            if self.ended and not w.thread and not w.activity.background:
                break
            w.thread and w.thread.wait(10)
            time.sleep(0.005)
        self.assertTrue(self.ended, "描き終わらなかった")
        return w

    def assert_not_called_done(self, *left, passed_pictures=0):
        self.assertNotIn("描けました", [t for t, _k, _b in self.notes], self.notes)
        self.assertNotIn("できました", self.ended)
        self.assertIn("未完成", self.ended)
        last = self.notes[-1]
        self.assertEqual(last[1], "error", self.notes)   # 緑（ok）ではなく、崩れのある知らせで出す
        self.assertIn("検品を通っていません", last[2], self.notes)
        said = "\n".join(self.said)
        self.assertIn("残った崩れ", said)
        for item in left:   # 残った崩れを先に書く（判断を利用者に渡す）
            self.assertIn(item, said)
        # 担当編集者が「通った絵を保存して渡す」と言うのは、検品を通った絵の回だけ
        self.assertEqual(len([s for s in self.steps if "通った絵を保存して渡す" in s]), passed_pictures, self.steps)


class AiModeTest(WindowDraw, unittest.TestCase):
    """AI モード（1 つの模型で一発）。頼んだ物の検品と体の検品と手・足・顔の検品だけを偽物にする"""

    def draw(self, results, count=1):
        from atelier.qc import hand_check, request_check, sanity
        it = iter(results)
        self.enterContext(mock.patch.object(request_check, "check", lambda img, prompt, **k: dict(next(it))))
        self.enterContext(mock.patch.object(sanity, "check", lambda img, prompt, tags=None, **k: dict(BODY_OK)))
        self.enterContext(mock.patch.object(hand_check, "check", lambda img, asked="", **k: dict(HANDS_OK)))
        d = Path(self.enterContext(TemporaryDirectory()))
        w = self.open(Studio(FakeWords(), FakePainter(), d), count=count)
        self.press(w)
        self.assertTrue(any(s.startswith("担当編集者: 検品") for s in self.steps), "AI モードの道を通っていない")
        return w

    def test_unpassed_is_not_called_done(self):
        self.draw([MISSING])
        self.assert_not_called_done("描かれていない: red scarf")

    def test_passed_is_called_drawn(self):
        """検品を通った絵は、今までどおり「描けました」「できました」と出す（通った絵まで未完成と言わない）"""
        self.draw([ALL_THERE])
        self.assertIn(("描けました", "ok"), [(t, k) for t, k, _b in self.notes])
        self.assertIn("できました", self.ended)
        self.assertNotIn("未完成", self.ended)
        self.assertTrue([s for s in self.steps if "通った絵を保存して渡す" in s], self.steps)

    def test_unchecked_is_not_called_done(self):
        """検品できなかった絵は、崩れが無いのではなく見ていないだけ。通ったことにしない"""
        self.draw([{"readable": False, "missing": [], "extra": [], "reason": "検品の部品がありません"}])
        self.assert_not_called_done()

    def test_batch_with_one_unpassed(self):
        """2 枚のうち 1 枚目だけが通らなかった回も「描けました」と出さない（2 枚目を描くと studio の記録は上書きされる）"""
        w = self.draw([MISSING, ALL_THERE], count=2)
        self.assertEqual(len(w.batch), 2)
        self.assert_not_called_done("描かれていない: red scarf", passed_pictures=1)


class OmakaseTest(WindowDraw, unittest.TestCase):
    """おまかせ（omakase.draw）。手元の模型の一覧と検品だけを偽物にする（描くのは今の描き手）"""

    def test_unpassed_is_not_called_done(self):
        from atelier.ai import choose, omakase
        bad = {"readable": True, "bad": ["手 1: 指が 6 本"], "regions": [], "detail": [], "notes": []}
        self.enterContext(mock.patch.object(choose, "installed_images", lambda: []))
        self.enterContext(mock.patch.object(omakase, "_default_check", lambda image, prompt, **kw: dict(bad)))
        self.enterContext(mock.patch.object(Studio, "_two_stage_models", lambda self, *a, **k: None))
        d = Path(self.enterContext(TemporaryDirectory()))
        w = self.open(Studio(FakeWords(), FakePainter(), d))
        w.studio.image_auto = True   # 絵の模型を「おまかせ」にした回（窓の設定から Studio を作り直さずに立てる）
        self.press(w)
        self.assertTrue(any(s.startswith("おまかせの段取り") for s in self.steps), "おまかせの道を通っていない")
        self.assert_not_called_done("手 1: 指が 6 本")


class TwoStageTest(WindowDraw, unittest.TestCase):
    """構図と仕上げを分けて描く（2 段）。段の模型と検品の部品だけを偽物にし、仕上げの検品（two_stage.finish）は本物を通す"""

    def test_unpassed_is_not_called_done(self):
        from atelier.ai import two_stage as ts
        from atelier.qc import hand_check, request_check, sanity
        p = self.enterContext
        p(mock.patch.object(ts, "structure", lambda image, keep: {}))
        p(mock.patch.object(ts, "load_render", lambda model: object()))
        p(mock.patch.object(ts, "render", lambda *a, **k: Image.new("RGB", (64, 64), "white")))
        p(mock.patch.object(ts, "fix_hands", lambda pipe, out, *a, **k: out))
        p(mock.patch.object(ts, "refine", lambda pipe, out, *a, **k: out))
        p(mock.patch.object(hand_check, "check", lambda image, asked="", **k: {"readable": True, "bad": ["手 1: 指が 6 本"], "hands": []}))
        p(mock.patch.object(request_check, "check", lambda image, tags, **k: dict(ALL_THERE)))
        p(mock.patch.object(sanity, "check", lambda image, text, tags=None, **k: dict(BODY_OK)))

        def run_stages(sentence, tags, seed, comp, render, size, keep, variant, say=print, stopped=lambda: False, negative=""):
            # 本物は段ごとに別の処理で two_stage を動かす。ここでは同じ処理で、仕上げの finish を本物のまま呼ぶ
            keep.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 64), "white").save(keep / "1-composition.png")
            ts.finish(tags, seed, render, size, keep / "1-composition.png", keep, [variant], negative)
            return keep / f"3-{variant['name']}-s{seed}.png"
        p(mock.patch.object(ts, "run_stages", run_stages))
        comp = SimpleNamespace(name="comp", repo="comp/repo")
        render = SimpleNamespace(name="render", repo="render/repo")
        p(mock.patch.object(Studio, "_two_stage_models", lambda self, *a, **k: (comp, render)))
        d = Path(self.enterContext(TemporaryDirectory()))
        w = self.open(Studio(FakeWords(), FakePainter(), d), ai_way="構図と仕上げを分けて描く")
        self.assertEqual(w.studio.way, "two")
        self.press(w)
        self.assertTrue(any(s.startswith("2 段で描きます") for s in self.steps), "2 段の道を通っていない")
        self.assert_not_called_done("手 1: 指が 6 本")


if __name__ == "__main__":
    unittest.main()
