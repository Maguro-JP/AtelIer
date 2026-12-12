"""ライブラリーに入った絵を開くと、描いたときのレイヤーが全部戻るかを、本物の窓の経路（offscreen、偽の模型）で確かめる。
前はライブラリーに入ると合成した PNG だけになり、描いた直後にしかレイヤー（Pro の工程、赤ペン、利用者が描いた物）を見られなかった。
レイヤーは絵と同じ名前の作業ファイル（a.png なら a.atelier）に残す（atelier/files/project_file.py の beside）。
- Pro で描いた絵をライブラリーに入れ、別の窓で開き直すと、レイヤーの数・名前・表示・順番・不透明度・画素が元のとおり
- 前からある、絵だけの項目も今までどおり開ける
- 赤ペンの直しのレイヤーを消すと、作業ファイルにも残らない
- 書いている途中で落ちても、前の作業ファイルは壊れない
- 保存先を見直しても、絵と作業ファイルの組は 1 つの作品のまま（作業ファイルだけの物は 1 つの作品として並ぶ）
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QImage  # noqa: E402

from atelier.files import project_file as project  # noqa: E402
from atelier.files import work_keep as workkeep  # noqa: E402
from tests import test_phase_library as phase_library  # noqa: E402  モジュールで持つ（名前で持つと、その試験もここで回る）

FMT = QImage.Format_ARGB32_Premultiplied


def rows(canvas):
    return [(l.name, l.visible, round(l.opacity, 3), bool(l.redpen)) for l in canvas.layers]


def pixels(canvas):
    return [l.image.convertToFormat(FMT) for l in canvas.layers]


class LibraryLayersTest(unittest.TestCase):
    # 窓と描き方（Pro、偽の模型、64×96）は tests/test_phase_library.py と同じ物を使う
    setUp = phase_library.PhaseLibraryTest.setUp
    tearDown = phase_library.PhaseLibraryTest.tearDown
    window = phase_library.PhaseLibraryTest.window
    draw = phase_library.PhaseLibraryTest.draw
    close = phase_library.PhaseLibraryTest.close

    def drawn(self):
        """Pro で 1 枚描いてライブラリーに入れた窓と、その作品の行"""
        w, _s = self.window()
        self.draw(w, lambda g: dict(g, complete=True, checked=True, left=[], asked=None))
        w.wait_io()
        item = w.library.listing()[0]
        # 絵を替える前（ライブラリーに入れたとき）に、もう作業ファイルが残っている
        self.assertTrue(project.beside(item["path"]).is_file(), "ライブラリーに入れたときにレイヤーを残していない")
        return w, item

    def test_pro_layers_come_back_from_library(self):
        from atelier.app.main_window import Window
        w, item = self.drawn()
        try:
            path = item["path"]
            # 利用者が描き足したレイヤーと、表示・不透明度を変えたレイヤーも含める
            c = w.canvas
            c.add_layer()
            c.layers[c.current].name = "利用者のレイヤー"
            c.layers[c.current].image.fill(0xFF336699)
            c.layers[0].visible = False
            c.layers[1].opacity = 0.35
            w.work_save(wait=True)
            want_rows, want_px = rows(c), pixels(c)
            print("描いたあとのレイヤー", want_rows)
            self.assertGreaterEqual(len(want_rows), 4, "Pro の工程のレイヤーが立っていない")
            layered = project.beside(path)
            self.assertTrue(layered.is_file(), "レイヤーの作業ファイルが残っていない")
            self.assertTrue(Path(path).is_file(), "一覧の縮小に使う合成の絵が無い")
        finally:
            self.close(w)
        # 絵ごとの作業（ORA）を消し、作業ファイルだけから戻ることを確かめる
        workkeep.remove(path)
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        from atelier.files.library import Library
        w2 = Window(Studio(FakeWords(), Painter(), self.d / "out"))
        w2.library = Library(self.d / "lib")
        try:
            w2.library_panel.refresh()
            self.assertEqual([i["path"] for i in w2.library.listing()], [path])
            w2.open_library_work(path)
            w2.wait_io()
            got_rows, got_px = rows(w2.canvas), pixels(w2.canvas)
            print("ライブラリーから開いたレイヤー", got_rows)
            self.assertEqual(got_rows, want_rows)
            self.assertEqual(len(got_px), len(want_px))
            for i, (a, b) in enumerate(zip(got_px, want_px)):
                self.assertEqual(a, b, f"{i} 枚目（{want_rows[i][0]}）の画素が違う")
            # 開き直した絵も、レイヤーの欄に全部出る
            self.assertEqual(w2.layer_panel.list.count(), len([r for r in want_rows]))
        finally:
            self.close(w2)

    def test_redpen_layer_removed_leaves_nothing(self):
        from atelier.paint.canvas import Layer, blank
        w, item = self.drawn()
        try:
            path = item["path"]
            c = w.canvas
            img = blank(*c.size_px())
            img.fill(0xFFFF0000)
            c.layers.append(Layer("赤ペンの直し", img, redpen=True))
            c.rebuild()
            w.work_save(wait=True)
            names = [r["name"] for r in project.read(project.beside(path))[0]["layers"]]
            self.assertIn("赤ペンの直し", names)
            c.layers.pop()
            c.rebuild()
            w.work_save(wait=True)
            manifest, parts = project.read(project.beside(path))
            self.assertNotIn("赤ペンの直し", [r["name"] for r in manifest["layers"]])
            self.assertFalse(any(r.get("redpen") for r in manifest["layers"]))
        finally:
            self.close(w)

    def test_old_image_only_item_opens(self):
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        from atelier.files.library import Library
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        old = self.d / "old.png"
        img = QImage(40, 60, FMT)
        img.fill(0xFF44AA22)
        img.save(str(old))
        lib = Library(self.d / "lib")
        lib.add_work(str(old), {"prompt": "x"})
        w = Window(Studio(FakeWords(), Painter(), self.d / "out"))
        w.library = Library(self.d / "lib")
        try:
            w.open_library_work(str(old))
            self.assertEqual(w.canvas.size_px(), (40, 60))
            self.assertIn("AI の絵", [l.name for l in w.canvas.layers])
            self.assertEqual(w.canvas.flatten().convertToFormat(FMT).pixel(5, 5), img.pixel(5, 5))
            # 開いただけなら、作業ファイルを作らない
            w.new_blank(32, 32)
            w.wait_io()
            self.assertFalse(project.beside(old).exists())
        finally:
            self.close(w)

    def test_write_failure_keeps_previous_file(self):
        out = self.d / "a.atelier"
        img = QImage(8, 8, FMT)
        img.fill(0xFF0000FF)
        from atelier.paint.canvas import Layer
        state = {"layers": [Layer("一", img)], "info": {"size": [8, 8], "current": 0}}
        project.write(project.snapshot_of(state), out)
        before = out.read_bytes()
        with mock.patch.object(project, "_png", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                project.write(project.snapshot_of(state), out)
        self.assertEqual(out.read_bytes(), before)
        self.assertEqual(project.read(out)[1][0][0], "一")

    def test_scan_pairs_image_and_layers(self):
        from atelier.files.library import Library
        root = self.d / "save"
        root.mkdir()
        img = QImage(8, 8, FMT)
        img.fill(0xFF00FF00)
        img.save(str(root / "a.png"))
        from atelier.paint.canvas import Layer
        state = {"layers": [Layer("一", img)], "info": {"size": [8, 8], "current": 0}}
        project.write(project.snapshot_of(state), root / "a.atelier")
        project.write(project.snapshot_of(state), root / "lone.atelier")
        lib = Library(self.d / "lib2")
        got = lib.sync(root)
        paths = sorted(Path(i["path"]).name for i in lib.listing())
        self.assertEqual(paths, ["a.png", "lone.atelier"], got)
        self.assertFalse(project.preview(root / "lone.atelier").isNull())


if __name__ == "__main__":
    unittest.main()
