"""ライブラリーの絵は見る窓で見る（キャンバスに触らない）・「キャンバスに置く」で置く・一覧は期間とフォルダで絞る。

前はダブルクリックでキャンバスに出していたので、描いている途中に確かめるだけで描いている絵が入れ替わった。
作品が何百枚もあると、全部の小さな絵を読む間、起動が待たされた。
"""
import os
import time
import unittest
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt

from atelier.app.window.image_convert import qimage_to_pil
from atelier.panels.library_panel import HIDDEN_KEY, PERIOD_KEY, LibraryPanel, folder_key
from tests.test_proposals import Flow, wait_bg


class LibraryViewer(Flow):
    def setUp(self):
        super().setUp()
        store = self.w.settings.store
        for key in (PERIOD_KEY, HIDDEN_KEY):   # 本物の設定を汚さない
            old = store.value(key)
            self.addCleanup(store.remove if old is None else store.setValue, *((key,) if old is None else (key, old)))
            store.remove(key)
        self.panel = self.w.library_panel
        self.panel.set_period("week")
        self.out = Path(self.w.settings.get("output_dir"))

    def work(self, folder: str, name: str, color, days_old: float = 0) -> str:
        d = self.out / folder
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        Image.new("RGB", (40, 30), color).save(p)
        if days_old:
            t = time.time() - days_old * 86400
            os.utime(p, (t, t))
        it = self.w.library.add_work(str(p), {"prompt": "test"})
        if days_old:
            it["added"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - days_old * 86400))
        self.w.library.save()
        return str(p)

    def item_of(self, path):
        works = self.panel.works
        return next((works.item(i) for i in range(works.count()) if works.item(i).data(Qt.UserRole + 1) == path), None)

    def shown(self) -> set[str]:
        works = self.panel.works
        return {works.item(i).data(Qt.UserRole + 1) for i in range(works.count())}

    def snapshot(self):
        c = self.w.canvas
        return (qimage_to_pil(c.flatten()).tobytes(), c.size_px(), [(l.name, l.visible) for l in c.layers], c.current,
                [qimage_to_pil(l.image).tobytes() for l in c.layers], len(c.undo_stack), len(c.redo_stack),
                getattr(self.w, "work_key", None), getattr(self.w, "source_path", None), self.w.dirty)

    def test_viewer_leaves_canvas_layers_and_history_untouched(self):
        c = self.w.canvas
        c.new_canvas(64, 48)
        c.add_layer()   # 描いている途中の、元に戻すの記録の付いたレイヤー
        c.layers[c.current].image.fill(Qt.red)
        a = self.work("2026-12-20", "a.png", (10, 200, 30))
        b = self.work("2026-12-20", "b.png", (200, 10, 30))
        self.panel.refresh()
        before = self.snapshot()
        index = self.w.library.index.read_bytes() if self.w.library.index.exists() else b""
        self.panel.works.itemDoubleClicked.emit(self.item_of(a))
        wait_bg(self.qapp, self.w)
        v = self.w.library_viewer
        self.assertTrue(v.isVisible())
        self.assertTrue(v.isWindow())
        self.assertEqual(v.current(), a)
        self.assertEqual(v.image.pixelColor(5, 5).getRgb()[:3], (10, 200, 30))
        v.zoom_in()
        v.zoom_out()
        v.actual()
        self.assertEqual(v.zoom_label.text(), "100%")
        v.next()
        self.assertEqual(v.current(), b)
        v.prev()
        self.assertEqual(v.current(), a)
        v.fit_window()
        v.close()
        self.qapp.processEvents()
        self.assertEqual(self.snapshot(), before, "見る窓で見ただけで、キャンバス・レイヤー・履歴が変わった")
        self.assertEqual(self.w.library.index.read_bytes() if self.w.library.index.exists() else b"", index)
        # 右クリックの「見る」も同じ窓で、キャンバスに触らない
        m = self.panel._menu(self.panel.works, self.panel.works.visualItemRect(self.item_of(b)).center(), run=False)
        names = [act.text() for act in m.actions()]
        self.assertIn("見る", names)
        self.assertIn("キャンバスに置く", names)
        next(act for act in m.actions() if act.text() == "見る").trigger()
        self.assertEqual(v.current(), b)
        self.assertEqual(self.snapshot(), before)

    def test_place_on_canvas_from_viewer_and_menu(self):
        c = self.w.canvas
        c.new_canvas(64, 48)
        a = self.work("2026-12-20", "a.png", (10, 200, 30))
        b = self.work("2026-12-20", "b.png", (20, 40, 220))
        self.panel.refresh()
        undos = len(c.undo_stack)
        v = self.panel.view_item(self.item_of(a))
        self.assertTrue(v.place_button.isEnabled())
        self.assertTrue(v.place_button.toolTip())
        self.assertNotIn("元に戻す", v.place_button.text())   # 説明はボタンの中に書かない
        v.place_current()
        wait_bg(self.qapp, self.w)
        self.assertEqual(c.size_px(), (40, 30))
        self.assertEqual(qimage_to_pil(c.flatten()).convert("RGB").getpixel((5, 5)), (10, 200, 30))
        self.assertEqual(self.w.source_path, a)
        self.assertGreater(len(c.undo_stack), undos, "置いた前の絵へ元に戻すで戻れない")
        m = self.panel._menu(self.panel.works, self.panel.works.visualItemRect(self.item_of(b)).center(), run=False)
        next(act for act in m.actions() if act.text() == "キャンバスに置く").trigger()
        wait_bg(self.qapp, self.w)
        self.assertEqual(qimage_to_pil(c.flatten()).convert("RGB").getpixel((5, 5)), (20, 40, 220))

    def test_week_filter_and_hidden_folders(self):
        new = self.work("2026-12-20", "new.png", (1, 2, 3))
        old = self.work("2026-11-01", "old.png", (4, 5, 6), days_old=20)
        other = self.work("参考", "other.png", (7, 8, 9))
        self.panel.refresh()
        self.assertEqual(self.shown(), {new, other}, "1 週間より前の作品が既定で出ている")
        self.assertIn("2 / 3", self.panel.shown_label.text())
        self.panel.set_period("all")
        self.assertEqual(self.shown(), {new, old, other})
        self.assertEqual(self.w.settings.store.value(PERIOD_KEY), "all")
        again = LibraryPanel(self.w)   # 選んだ期間を覚えている
        self.assertEqual(again.period_key(), "all")
        again.deleteLater()
        self.panel.set_period("month")
        self.assertEqual(self.shown(), {new, old, other})
        items = [dict(i) for i in self.w.library.items]
        self.panel.set_folder_hidden(folder_key(other), True)
        self.assertEqual(self.shown(), {new, old})
        self.assertTrue(Path(other).is_file(), "隠しただけでファイルが消えた")
        self.assertEqual([dict(i) for i in self.w.library.items], items, "隠しただけで索引が変わった")
        self.panel.refresh()   # 覚えていて、並べ直しても隠れたまま
        self.assertEqual(self.shown(), {new, old})
        self.panel._fill_folder_menu()
        words = {a.text(): a.isChecked() for a in self.panel.folder_menu.actions() if a.isCheckable()}
        self.assertEqual(words, {"参考": False, "2026-12-20": True, "2026-11-01": True})
        self.panel.show_all_folders()
        self.assertEqual(self.shown(), {new, old, other})

    def test_thumbnails_load_only_when_visible(self):
        for i in range(60):
            self.work("2026-12-20", f"n{i:02d}.png", (i, 100, 100))
        self.panel._icons.clear()
        self.panel.icon_reads = 0
        self.panel.refresh()
        self.panel.tabs.setCurrentWidget(self.panel.works)
        self.panel.load_visible_icons()
        self.assertEqual(self.panel.works.count(), 60)
        self.assertLess(self.panel.icon_reads, 60, "見えていない小さな絵まで読んだ")
        first = self.panel.icon_reads
        sb = self.panel.works.verticalScrollBar()
        sb.setValue(sb.maximum())
        self.panel.load_visible_icons()
        self.assertGreater(self.panel.icon_reads, first, "流して見えた小さな絵を読まない")


if __name__ == "__main__":
    unittest.main()
