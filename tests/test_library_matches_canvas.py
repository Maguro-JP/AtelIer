"""描き終えたときにライブラリーへ入れた絵が、キャンバスに見えている絵（見えているレイヤーの合成）と画素まで同じかを確かめる。

Pro は模型の描き終わりの絵を手本にして、道具で工程のレイヤーに描く。ライブラリーには模型の絵のファイルをそのまま
入れていたので、描き終えたキャンバスとライブラリーの絵が 1,663 画素（128×192 の試験の絵）違っていた。
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from tests import test_pro_draw_with_tools as tools  # noqa: E402
from tests.test_pro_draw_with_tools import DT, WINDOW_SEQ, _painted  # noqa: E402


def differ(a: np.ndarray, b: np.ndarray) -> int:
    """違う画素の数（大きさが違えば全部）"""
    if a.shape != b.shape:
        return max(a.shape[0] * a.shape[1], b.shape[0] * b.shape[1])
    return int((np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2) > 0).sum())


class LibraryMatchesCanvasTest(unittest.TestCase):
    # 本物の窓で Pro の 1 回を流す土台は、道具で描く試験と同じ物を使う（その試験自体はここで流さない）
    _close = tools.ProWindowDrawsWithToolsTest._close
    begin_run = tools.ProWindowDrawsWithToolsTest.begin_run
    send = tools.ProWindowDrawsWithToolsTest.send

    def setUp(self):
        home = self.enterContext(TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, {"ATELIER_HOME": home}))
        tools.ProWindowDrawsWithToolsTest.setUp(self)

    def shown(self):
        from atelier.app.window.image_convert import qimage_to_pil
        return np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"))

    def library_picture(self, path: Path):
        rows = [r for r in self.w.library.items if r["kind"] == "work" and Path(r["path"]) == path]
        self.assertEqual(1, len(rows), [r["path"] for r in self.w.library.items])
        with Image.open(rows[0]["path"]) as f:
            return np.asarray(f.convert("RGB")), dict(f.info)

    def test_pro_library_picture_is_the_finished_canvas(self):
        from atelier.ai import finishers
        w = self.w
        self.begin_run()
        for k, (phase, img, layer, tool) in enumerate(WINDOW_SEQ, 1):
            self.send(phase, img, k, layer, tool)
        path = self.d / "final.png"
        model = _painted()
        finishers_meta = {"text": "still life", "seed": 7}
        model.save(path)
        finishers.embed(path, finishers_meta)
        w.batch, w.batch_items = [], []
        w.on_one("still life", str(path))   # 描き終わりの結果が届く（ライブラリーに入れるのはここ）
        w.thread = None
        queue = w._pro_tool_queue
        self.assertTrue(queue.active(), "道具で描く工程が残っていない（試験の前提が崩れた）")
        while queue.active():
            queue.step(DT)
        self.qapp.processEvents()
        w.wait_io()   # ライブラリーの絵は裏の糸で書く（画面の糸で書くと描き終えるたびに止まった）
        self.qapp.processEvents()
        shown = self.shown()
        saved, info = self.library_picture(path)
        self.assertGreater(differ(shown, np.asarray(model)), 0, "道具の絵と模型の絵が同じで、試験にならない")
        self.assertEqual(0, differ(shown, saved), "ライブラリーの絵がキャンバスの絵と違う")
        self.assertEqual(finishers_meta, finishers.embedded(path), "頼み・種の欄が消えた")
        kept = finishers.record_dir(path) / "model.png"
        with Image.open(kept) as f:   # 模型の元の絵は記録の置き場に控えてある
            self.assertEqual(0, differ(np.asarray(f.convert("RGB")), np.asarray(model)))

    def test_library_is_not_rewritten_when_the_canvas_shows_another_picture(self):
        """描き終える前に次の絵を置いた（別の絵を開いた）ら、前の結果のファイルは書き替えない"""
        w = self.w
        self.begin_run()
        for k, (phase, img, layer, tool) in enumerate(WINDOW_SEQ[:2], 1):
            self.send(phase, img, k, layer, tool)
        path = self.d / "final.png"
        _painted().save(path)
        before = path.read_bytes()
        w.batch, w.batch_items = [], []
        w.on_one("still life", str(path))
        w._placed = str(self.d / "other.png")
        w.thread = None
        queue = w._pro_tool_queue
        while queue.active():
            queue.step(DT)
        self.qapp.processEvents()
        w.wait_io()   # ライブラリーの絵は裏の糸で書く（画面の糸で書くと描き終えるたびに止まった）
        self.qapp.processEvents()
        self.assertEqual(before, path.read_bytes())


if __name__ == "__main__":
    unittest.main()
