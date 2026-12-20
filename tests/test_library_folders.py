from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from atelier.app.window.image_convert import qimage_to_pil
from atelier.panels.library_folders import _SETTING, LibraryFolders
from tests.test_proposals import Flow, wait_bg


class FolderLibrary(Flow):
    def setUp(self):
        super().setUp()
        self.store = self.w.settings.store
        old = self.store.value(_SETTING)
        self.addCleanup(self.store.remove if old is None else self.store.setValue,
                        *(_SETTING,) if old is None else (_SETTING, old))
        self.store.remove(_SETTING)
        self.gallery = self.w.library_panel.folder_images

    def test_arbitrary_external_image_folder_without_migration(self):
        old = self.d / "利用者の画像" / "2026-11-16"
        old.mkdir(parents=True)
        image = old / "日本語の旧作品.PNG"
        Image.new("RGB", (64, 40), (33, 88, 161)).save(image)
        companion = old / (image.name + ".layers.ora")
        companion.write_bytes(b"original legacy companion")
        legacy = image.with_suffix(".json")
        legacy.write_text('{"seed": 48}', encoding="utf-8")
        hidden = old / ".stages"
        hidden.mkdir()
        Image.new("RGB", (10, 10), "red").save(hidden / "draft.png")
        before = {p: p.read_bytes() for p in (image, companion, legacy)}
        library_items = list(self.w.library.items)
        self.w.library_panel.tabs.setCurrentWidget(self.gallery)
        # フォルダの足し外しは欄ではなく設定の「保存」で行う（欄の見出しの歯車から開く）
        from atelier.app.settings import SettingsDialog
        dlg = SettingsDialog(self.w.settings, self.w, "保存")
        with patch("atelier.app.settings.QFileDialog.getExistingDirectory", return_value=str(old.parent)):
            dlg.add_linked()
        dlg.save()
        self.gallery.rebuild(str(old.parent))
        self.gallery.scan()
        wait_bg(self.qapp, self.w)
        self.assertEqual(self.gallery.model.stringList(), [str(Path(old.name) / image.name)])
        idx = self.gallery.proxy.index(0, 0)
        self.gallery.images.setCurrentIndex(idx)
        QTest.qWait(140)
        wait_bg(self.qapp, self.w)
        preview = self.gallery.preview.pixmap()
        self.assertFalse(preview.isNull())
        self.assertEqual(preview.toImage().pixelColor(0, 0).getRgb()[:3], (33, 88, 161))
        self.gallery.place_image(idx)   # 右クリックの「キャンバスに置く」（ダブルクリックと「見る」は見る窓）
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").getpixel((32,20)), (33,88,161))
        self.assertEqual(self.w.library.items, library_items)
        second = LibraryFolders(self.w)
        self.assertIn(str(old.parent), second.linked())
        dlg = SettingsDialog(self.w.settings, self.w, "保存")
        dlg.linked.setCurrentRow(0)
        dlg.drop_linked()
        dlg.save()
        wait_bg(self.qapp, self.w)
        self.assertNotIn(str(old.parent), second.linked())
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_output_updates_without_import_and_does_not_include_metadata(self):
        root = Path(self.w.settings.get("output_dir"))
        root.mkdir(parents=True, exist_ok=True)
        one = root / "first.png"
        two = root / "second.png"
        Image.new("RGB", (16, 16), "brown").save(one)
        (root / "store.sqlite3").write_bytes(b"abc")
        other = root / "subdirectory"
        other.mkdir()
        Image.new("RGB", (16, 16), "green").save(other / "third.png")
        self.gallery.activate()
        wait_bg(self.qapp, self.w)
        self.assertEqual(self.gallery.model.stringList(), [one.name, str(Path("subdirectory") / "third.png")])
        Image.new("RGB", (16, 16), "blue").save(two)
        self.gallery.scan()
        wait_bg(self.qapp, self.w)
        self.assertEqual(self.gallery.model.stringList(), [one.name, two.name, str(Path("subdirectory") / "third.png")])
        self.assertEqual(self.gallery.status.text(), "3 枚")

    def test_identifies_decodable_images_without_relying_on_extensions(self):
        root = self.d / "any folder"
        root.mkdir()
        hidden = root / ".private pictures"
        hidden.mkdir()
        Image.new("RGB", (30, 20), (20, 77, 149)).save(hidden / ".no_extension", "PNG")
        Image.new("RGB", (40, 25), (244, 96, 13)).save(root / "odd.extension", "PNG")
        (root / "not.png").write_text('{"image": false}')
        Image.new("RGB", (10, 10), "blue").save(root / "picture.ppm", "PPM")
        originals = {p: p.read_bytes() for p in (root / "odd.extension", hidden / ".no_extension")}
        self.gallery.link_folder(root)
        wait_bg(self.qapp, self.w)
        self.assertEqual(self.gallery.model.stringList(),
                         [str(Path(".private pictures") / ".no_extension"), "odd.extension", "picture.ppm"])
        # 見る窓も拡張子に頼らず中身で読む（キャンバスには触らない）。キャンバスに置くも同じく読める
        v = self.gallery.open_image(self.gallery.proxy.index(0, 0))
        self.assertEqual(v.image.pixelColor(15, 10).getRgb()[:3], (20, 77, 149))
        self.gallery.place_image(self.gallery.proxy.index(0, 0))
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").getpixel((15, 10)), (20, 77, 149))
        v.next()
        self.assertEqual(v.image.pixelColor(20, 12).getRgb()[:3], (244, 96, 13))
        self.gallery.place_image(self.gallery.proxy.index(1, 0))
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").getpixel((20, 12)), (244, 96, 13))
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
