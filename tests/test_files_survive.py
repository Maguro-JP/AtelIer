"""保存した絵と記録が、途中の失敗・壊れたファイル・置き場の変更で消えないことの試験（帳簿 B-886）。"""
import json
import os
import shutil
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402


class FilesSurviveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.root / "home")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    # ---- 作業ファイル ----
    def test_a_project_file_of_another_shape_is_told_in_words(self):
        from atelier.files import project_file
        bad = self.root / "a.atelier"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("manifest.json", json.dumps({"app": project_file.APP, "version": 99}))
        with self.assertRaisesRegex(ValueError, "開けません"):
            project_file.read(bad)
        bad.write_bytes(b"not a zip")
        with self.assertRaisesRegex(ValueError, "開けません"):
            project_file.read(bad)

    # ---- 絵の保存 ----
    def test_a_picture_gets_its_name_only_when_it_is_whole(self):
        from atelier.files import storage
        seen = []
        real = storage._name_new

        def watch(part, target):
            with Image.open(part) as img:
                seen.append((target.exists(), img.size))
            real(part, target)
        out = self.root / "out"
        with mock.patch.object(storage, "_name_new", watch):
            first = storage.save_png(Image.new("RGB", (8, 6)), out, "a")
            second = storage.save_png(Image.new("RGB", (9, 6)), out, "a")
        self.assertEqual(seen, [(False, (8, 6)), (False, (9, 6))])
        self.assertEqual([p.name for p in (first, second)], ["a.png", "a-2.png"])
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["a-2.png", "a.png"])   # 書きかけの名前は残らない

    def test_a_picture_made_meanwhile_is_not_overwritten(self):
        from atelier.files import storage
        out = self.root / "out"
        real = storage._name_new

        def someone_else(part, target):
            if target.name == "a.png":
                target.write_bytes(b"other")
            real(part, target)
        with mock.patch.object(storage, "_name_new", someone_else):
            got = storage.save_png(Image.new("RGB", (8, 6)), out, "a")
        self.assertEqual((out / "a.png").read_bytes(), b"other")
        self.assertEqual(got.name, "a-2.png")

    # ---- 絵ごとの作業 ----
    def _work(self, color, note):
        from PySide6.QtGui import QImage
        from types import SimpleNamespace
        img = QImage(8, 8, QImage.Format_ARGB32_Premultiplied)
        img.fill(color)
        layer = SimpleNamespace(name="線", image=img, visible=True, opacity=1.0, mask=None)
        return {"layers": [layer], "merged": img, "info": {"size": [8, 8], "layers": [{"name": "線"}], "notes": [note]}}

    def test_layers_and_marks_of_different_saves_are_not_mixed(self):
        from atelier.files import work_keep
        key = str(self.root / "a.png")
        work_keep.write(self._work(0xFF101010, "前"), key)
        near = work_keep.places(key)[0][1]
        real = Path.write_text

        def refuse(p, *a, **k):
            if p.name == near.name + ".part":
                raise OSError("書けない")
            return real(p, *a, **k)
        with mock.patch.object(Path, "write_text", refuse):
            work_keep.write(self._work(0xFFF0F0F0, "後"), key)
        got = work_keep.read(key)
        self.assertEqual(got["info"]["notes"], ["後"])
        self.assertEqual(got["layers"][0].image.pixelColor(1, 1).red(), 0xF0)

    # ---- ごみ箱 ----
    def _trash(self):
        from atelier.files.trash import Trash
        out = self.root / "out"
        out.mkdir()
        (out / "a.png").write_bytes(b"a")
        (out / "b.png").write_bytes(b"b")
        trash = Trash(self.root / "trash")
        rows = [{"path": str(out / n)} for n in ("a.png", "b.png")]
        return trash, out, trash.put([r["path"] for r in rows], rows)

    def test_a_box_without_its_list_is_shown_and_comes_back(self):
        from atelier.files import storage
        trash, _out, key = self._trash()
        (trash.root / key / "manifest.json").unlink()
        self.assertEqual([m["key"] for m in trash.entries()], [key])
        with mock.patch.object(storage, "default_dir", lambda: self.root / "pictures"):
            got = trash.restore(key)
        self.assertEqual(sorted(Path(p).read_bytes() for p in got["images"]), [b"a", b"b"])
        self.assertEqual(trash.entries(), [])

    def test_a_picture_lost_from_the_box_is_not_told_as_restored(self):
        trash, out, key = self._trash()
        next((trash.root / key).glob("*-b.png")).unlink()
        got = trash.restore(key)
        self.assertEqual((got["images"], got["missing"]), ([str(out / "a.png")], [str(out / "b.png")]))
        self.assertEqual([it["path"] for it in got["library"]], [str(out / "a.png")])
        left = trash.entries()   # 手がかりは箱に残る
        self.assertEqual((left[0]["images"], left[0]["library"]), ([str(out / "b.png")], [{"path": str(out / "b.png")}]))

    # ---- ライブラリー ----
    def test_a_renamed_folder_keeps_the_rating(self):
        from atelier.files import storage
        from atelier.files.library import Library
        out = self.root / "out"
        for n, seed in (("a", 7), ("b", 8)):
            storage.save_png(Image.new("RGB", (8, 6)), out / "昔", n, {"text": "猫", "seed": seed})
        lib = Library(self.root / "lib")
        lib.sync(out)
        for it in lib.items:
            it["rating"], it["note"] = "good", Path(it["path"]).stem
        lib.save()
        (out / "昔").rename(out / "猫の絵")
        lib.sync(out)
        self.assertEqual({(it["note"], it["rating"], Path(it["path"]).parent.name) for it in lib.items},
                         {("a", "good", "猫の絵"), ("b", "good", "猫の絵")})
        self.assertEqual(len(lib.items), 2)

    def test_another_picture_of_the_same_name_does_not_take_the_rating(self):
        from atelier.files import storage
        from atelier.files.library import Library
        out = self.root / "out"
        old = storage.save_png(Image.new("RGB", (8, 6)), out / "1", "a", {"text": "猫", "seed": 7})
        lib = Library(self.root / "lib")
        lib.sync(out)
        lib.items[0]["note"] = "前の絵"
        lib.save()
        shutil.rmtree(old.parent)
        storage.save_png(Image.new("RGB", (8, 6)), out / "2", "a", {"text": "犬", "seed": 9})
        lib.sync(out)
        new = [it for it in lib.items if Path(it["path"]).parent.name == "2"]
        self.assertEqual([it["note"] for it in new], [""])

    # ---- 記録と設定 ----
    def test_a_broken_brush_material_leaves_a_reason(self):
        from atelier.app import crash_log
        from atelier.paint import materials
        (self.root / f"a{materials.MATERIAL_SUFFIX}").write_bytes(b"broken")
        log = self.root / "crash.log"
        with mock.patch.object(crash_log, "path", lambda: log):
            self.assertEqual(materials.list_materials(self.root), [])
        self.assertIn("素材を読めませんでした", log.read_text(encoding="utf-8"))

    def test_a_long_crash_log_keeps_only_its_end(self):
        from atelier.app import crash_log
        p = self.root / "crash.log"
        with mock.patch.object(crash_log, "path", lambda: p):
            p.write_text("".join(f"\n==== 起動 {i} ====\n" for i in range(3000)), encoding="utf-8")
            self.assertFalse(crash_log.trim(most=10 ** 7))
            with open(p, "a", encoding="utf-8") as kept:   # faulthandler と同じく、開いたまま足す
                self.assertTrue(crash_log.trim(most=20_000, keep=5_000))
                kept.write("続き")
            text = p.read_text(encoding="utf-8")
        self.assertLessEqual(len(text.encode()), 5_100)
        self.assertTrue(text.startswith("\n==== 起動"))
        self.assertTrue(text.endswith("==== 起動 2999 ====\n続き"))

    def test_old_logs_go_even_without_the_debug_mode(self):
        from atelier.app import debug_log
        with mock.patch.object(debug_log, "folder", lambda: self.root):
            old = self.root / "atelier-20200101.log"
            old.write_text("x")
            os.utime(old, (0, 0))
            debug_log.configure(False)
        self.assertFalse(old.exists())

    def test_a_download_that_breaks_leaves_nothing(self):
        from atelier.app import updater

        class Broken:
            headers = {"Content-Length": "100"}
            sent = False

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, _n):
                if self.sent:
                    raise TimeoutError("切れた")
                self.sent = True
                return b"x" * 10
        with mock.patch.object(updater, "HOME", self.root), mock.patch.object(updater.urllib.request, "urlopen", lambda *a, **k: Broken()):
            with self.assertRaises(TimeoutError):
                updater.download("https://example.invalid/Setup.exe")
        self.assertEqual(list((self.root / "updates").iterdir()), [])

    def test_a_paused_job_that_vanishes_does_not_break_the_list(self):
        from atelier.files import pause_keep
        (self.root / "a.json").write_text("{}")
        real = Path.stat

        def gone(p, **k):
            if p.name == "a.json":
                raise FileNotFoundError(p)
            return real(p, **k)
        with mock.patch.object(pause_keep, "root", lambda: self.root), mock.patch.object(Path, "stat", gone), \
                mock.patch.object(pause_keep, "info", lambda k: None):
            self.assertEqual(pause_keep.listing(), [])


class SettingsSurviveTest(unittest.TestCase):
    class Store(dict):
        def value(self, key, default=None):
            return self.get(key, default)

        def setValue(self, key, value):
            self[key] = value

        def contains(self, key):
            return key in self

    def test_a_broken_number_falls_back_to_the_default(self):
        from atelier.app import settings
        s = settings.Settings.__new__(settings.Settings)
        s.store = self.Store()
        numbers = [f for f in settings.FIELDS + settings.MODEL_FIELDS if f[3].startswith(("int", "float")) or f[3] == "bool"]
        self.assertTrue(numbers)
        for f in numbers:
            s.store[f[0]] = "こわれた値"
            self.assertEqual(s.get(f[0]), (float if f[3].startswith("float") else int)(f[4]))

    def test_own_colors_stay_after_closing(self):
        from PySide6.QtWidgets import QApplication
        from atelier.paint.canvas import Canvas
        from atelier.panels.color_panel import ColorPanel
        self.app = QApplication.instance() or QApplication([])
        store, canvas = self.Store(), Canvas()
        first = ColorPanel(canvas)
        first.keep_in(store)
        first.add_to_palette("#123456")
        first.remember()
        again = ColorPanel(canvas)
        again.keep_in(store)
        self.assertEqual((again.mine, again.recent), (["#123456"], first.recent))
        self.assertEqual(again.mine_grid.count(), 1)

    def test_a_day_without_the_net_is_not_counted_as_checked(self):
        from types import SimpleNamespace
        from atelier.app.window import files
        kind = next(c for c in vars(files).values() if isinstance(c, type) and "_update_found" in vars(c))
        w = SimpleNamespace(layout_store=self.Store(), notify=lambda *a, **k: None)
        kind._update_found(w, {"error": "届かない"}, False)
        self.assertNotIn("update_checked", w.layout_store)
        kind._update_found(w, None, False)
        self.assertIn("update_checked", w.layout_store)


if __name__ == "__main__":
    unittest.main()
