"""描いた絵の保存先を 1 か所で持つことの試験（atelier/files/storage.py と、窓の引っ越し atelier/app/window/storage_move.py）。

確かめること:
- 既定の保存先が OS の既定のピクチャ（QStandardPaths.PicturesLocation）から決まる
- 索引に無いファイルも作品の一覧に出る。ファイルの無い行は一覧から外れる
- 未完成の絵は完成の絵と同じ場所に、未完成の印を付けて同じ一覧に出る
- 保存先を変えて「移す」を選ぶと全部移り、1 枚も失われない。写しかけのファイルが残らない
- 「移さない」を選んだあとでも、メニューの「前の保存先の絵を移す」で移せる
- 1 回保存して増えるファイルは 1 つだけ
どれも一時ディレクトリの中で行う。
"""
from __future__ import annotations

import hashlib
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.files import storage  # noqa: E402
from atelier.files.library import Library  # noqa: E402


def _png(path: Path, color="ivory", meta: dict | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if meta is None:
        Image.new("RGB", (24, 32), color).save(path)
        return path
    return storage.save_png(Image.new("RGB", (24, 32), color), path.parent, path.stem, meta)


def _files(root: Path) -> dict[str, str]:
    """root の下の全部のファイル（相対の道 → 中身の sha256）"""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


class DefaultPlaceTest(unittest.TestCase):
    def test_default_comes_from_pictures_location(self):
        from PySide6.QtCore import QStandardPaths
        from atelier.files import paths
        asked = []

        def where(kind):
            asked.append(kind)
            return "/mnt/e/OneDrive/画像" if kind == QStandardPaths.PicturesLocation else ""
        with mock.patch.object(QStandardPaths, "writableLocation", side_effect=where):
            self.assertEqual(storage.default_dir(), Path("/mnt/e/OneDrive/画像") / "AtelIer")
            self.assertEqual(paths.default_output_dir(), Path("/mnt/e/OneDrive/画像") / "AtelIer")
        self.assertEqual(asked[0], QStandardPaths.PicturesLocation)

    def test_no_fixed_drive_or_user_folder_in_the_code(self):
        for name in ("atelier/files/storage.py", "atelier/files/paths.py", "atelier/app/settings.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("C:\\\\Users", text, name)
            self.assertNotIn("SHGetKnownFolderPath", text, name)


class SaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.out = Path(self.tmp.name) / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_save_adds_exactly_one_file(self):
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        studio = Studio(FakeWords(), Painter(), self.out)
        self.out.mkdir(parents=True)
        before = _files(self.out)
        path = studio._save(Image.new("RGB", (24, 32), "red"), 7, {"text": "りんご"})
        after = _files(self.out)
        self.assertEqual(set(after) - set(before), {path.relative_to(self.out).as_posix()})
        self.assertEqual(len(after), len(before) + 1)
        # 同じ種・同じ秒でも前の絵を上書きせず、また 1 つだけ増える
        second = studio._save(Image.new("RGB", (24, 32), "blue"), 7, {"text": "りんご"})
        self.assertNotEqual(second, path)
        self.assertEqual(len(_files(self.out)), len(before) + 2)

    def test_unfinished_is_saved_in_the_same_place_with_a_mark(self):
        from atelier.ai.engine import Studio
        from atelier.ai.finishers import embedded
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        studio = Studio(FakeWords(), Painter(), self.out)
        done = studio._save(Image.new("RGB", (24, 32), "red"), 1, {"text": "完成"})
        snap = Path(self.tmp.name) / "snap.png"
        Image.new("RGB", (24, 32), "gray").save(snap)
        before = _files(self.out)
        draft = studio._save_unfinished_pro_png(snap, 2, {"text": "途中"})
        self.assertEqual(len(_files(self.out)), len(before) + 1)
        self.assertEqual(draft.parent, done.parent)   # 完成の絵と同じ日付のフォルダー
        self.assertFalse((self.out / "未完成").exists())
        self.assertTrue(embedded(draft)[storage.UNFINISHED])
        self.assertTrue(storage.is_unfinished(draft))
        self.assertFalse(storage.is_unfinished(done))
        # Plus で崩れの残った絵も、同じ保存の口で未完成の印が付く
        plus = studio._save(Image.new("RGB", (24, 32), "red"), 3, {"drawing_route": "plus", "passed": False,
                                                                  "plus_review": {"defects": ["指が 6 本"]}})
        self.assertEqual(plus.parent, done.parent)
        self.assertTrue(storage.is_unfinished(plus))


class ListingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.out = self.d / "out"
        self.lib = Library(self.d / "home" / "library")

    def tearDown(self):
        self.tmp.cleanup()

    def test_files_not_in_the_index_are_listed(self):
        a = _png(self.out / "2026-12-01" / "a.png", meta={"text": "猫"})
        b = _png(self.out / "手で置いた絵.png")            # 頼みの埋まっていない絵
        c = _png(self.out / "古い" / "c.jpg")
        _png(self.out / ".stages" / "x" / "work.png")        # アプリの作業の置き場は出さない
        (self.out / "a.png.atelier-part").write_bytes(b"half")
        got = self.lib.sync(self.out)
        self.assertEqual(got["added"], 3)
        listed = {Path(i["path"]) for i in self.lib.listing()}
        self.assertEqual(listed, {a, b, c})
        self.assertEqual(next(i for i in self.lib.listing() if Path(i["path"]) == a)["text"], "猫")
        # 索引を読み直しても残り、2 回目は増えない
        again = Library(self.lib.root)
        self.assertEqual({Path(i["path"]) for i in again.listing()}, {a, b, c})
        self.assertEqual(again.sync(self.out), {"added": 0, "dropped": 0})

    def test_index_rows_without_files_are_dropped_and_files_win(self):
        keep = _png(self.out / "keep.png")
        self.lib.add_work(str(keep), meta={"text": "ある"})
        self.lib.rate(self.lib.items[0]["id"], 1)
        gone = self.out / "gone.png"
        self.lib.items.append({"id": "gone1", "kind": "work", "path": str(gone), "added": "2026-01-01 00:00",
                               "rating": 0, "tags": [], "unfinished": False})
        self.lib.save()
        got = self.lib.sync(self.out)
        self.assertEqual(got["dropped"], 1)
        self.assertEqual([Path(i["path"]) for i in self.lib.listing()], [keep])
        self.assertEqual(self.lib.listing()[0]["rating"], 1)   # 評価は索引の記録として残る

    def test_unfinished_shows_in_the_same_list_with_a_mark(self):
        done = _png(self.out / "2026-12-02" / "done.png", meta={"text": "完成"})
        draft = _png(self.out / "2026-12-02" / "draft.png", meta={"text": "途中", storage.UNFINISHED: True})
        old = _png(self.out / "未完成" / "20261201-1-未完成-x.png")   # 前の版の未完成のフォルダー
        self.lib.sync(self.out)
        rows = {Path(i["path"]): i for i in self.lib.listing()}
        self.assertEqual(set(rows), {done, draft, old})
        self.assertFalse(rows[done]["unfinished"])
        self.assertTrue(rows[draft]["unfinished"])
        self.assertTrue(rows[old]["unfinished"])
        self.assertEqual({Path(i["path"]) for i in self.lib.unfinished()}, {draft, old})
        self.assertEqual({Path(i["path"]) for i in self.lib.works()}, {done})   # 好み・学習には完成だけ

    def test_panel_lists_unfinished_in_the_works_tab(self):
        from PySide6.QtCore import Qt
        from tests.test_editing import app
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        app()
        done = _png(self.out / "d" / "done.png", meta={"text": "完成"})
        draft = _png(self.out / "d" / "draft.png", meta={storage.UNFINISHED: True})
        w = Window(Studio(FakeWords(), Painter(), self.out))
        w.closing_checked = True
        try:
            w.library = self.lib
            self.lib.sync(self.out)
            panel = w.library_panel
            panel.refresh()
            tabs = [panel.tabs.tabText(i) for i in range(panel.tabs.count())]
            self.assertNotIn("未完成", tabs)   # 別の一覧に分けない
            shown = {panel.works.item(i).data(Qt.UserRole + 1): panel.works.item(i).text()
                     for i in range(panel.works.count())}
            self.assertEqual(set(shown), {str(done), str(draft)})
            self.assertTrue(shown[str(draft)].startswith("未完成"))
            self.assertFalse(shown[str(done)].startswith("未完成"))
            self.assertNotIn("ファイルが無い", shown.values())
        finally:
            w.close()


class MoveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.old = self.d / "old"
        self.new = self.d / "new" / "AtelIer"
        self.lib = Library(self.d / "home" / "library")

    def tearDown(self):
        self.tmp.cleanup()

    def _fill(self, n=12):
        for i in range(n):
            _png(self.old / f"2026-12-{1 + i % 3:02d}" / f"{i}.png", color=(i * 20, 0, 0), meta={"seed": i})
        _png(self.old / "未完成" / "draft.png", meta={storage.UNFINISHED: True})
        (self.old / "2026-12-01" / "0.json").write_text("{}", encoding="utf-8")   # 前の版の隣の頼み
        (self.old / "timelapse.mp4").write_bytes(os.urandom(2048))
        self.lib.sync(self.old)
        return _files(self.old)

    def test_move_all_loses_nothing(self):
        before = self._fill()
        result = storage.move([self.old], [], self.new)
        self.assertEqual(result["failed"], [])
        after = _files(self.new)
        self.assertEqual(sorted(before.values()), sorted(after.values()))   # 中身が全部そろっている
        # 並びもそのまま（前の版の未完成のフォルダーの絵だけは、保存先の直下に出る）
        self.assertEqual({k.replace("未完成/", "") for k in before}, set(after))
        self.assertEqual(_files(self.old), {})                              # 元には何も残らない
        self.assertFalse([p for p in self.new.rglob("*") if p.name.endswith((storage.PART, ".part"))])
        self.lib.repath(result["moved"])
        self.lib.sync(self.new)
        self.assertTrue(all(storage.under(i["path"], self.new) for i in self.lib.listing()))
        self.assertEqual(len(self.lib.listing()), 13)

    def test_a_failed_copy_keeps_the_original(self):
        before = self._fill(3)
        real = storage._digest
        calls = {"n": 0}

        def broken(path):
            calls["n"] += 1
            if str(path).endswith(storage.PART) and calls["n"] < 4:
                return "different"
            return real(path)
        with mock.patch.object(storage, "_digest", side_effect=broken):
            result = storage.move([self.old], [], self.new)
        self.assertEqual(len(result["failed"]), 1)
        kept = _files(self.old)
        self.assertEqual(len(kept), 1)
        self.assertEqual(sorted(before.values()), sorted(list(kept.values()) + list(_files(self.new).values())))
        self.assertFalse([p for p in self.d.rglob("*") if p.name.endswith(storage.PART)])
        again = storage.move([self.old], [], self.new)   # もう一度で残りも移る
        self.assertEqual(again["failed"], [])
        self.assertEqual(sorted(before.values()), sorted(_files(self.new).values()))

    def test_scattered_places_and_index_rows_are_collected(self):
        from PySide6.QtCore import QSettings
        store = QSettings(str(self.d / "s.ini"), QSettings.IniFormat)
        self._fill(2)
        loose = _png(self.d / "desktop" / "loose.png")
        self.lib.add_work(str(loose))
        storage.remember(store, self.old)
        legacy = self.d / "legacy"
        _png(legacy / "l.png")
        dirs, files = storage.scattered(store, self.new, self.lib, legacy=[legacy])
        self.assertEqual(set(dirs), {self.old, legacy})
        self.assertEqual(files, [loose])
        result = storage.move(dirs, files, self.new)
        self.assertEqual(result["failed"], [])
        self.assertFalse(loose.exists())
        self.assertTrue((self.new / "loose.png").is_file())
        self.assertEqual(storage.scattered(store, self.new, self.lib.__class__(self.lib.root), legacy=[legacy])[0], [])


class WindowMoveTest(unittest.TestCase):
    """設定で保存先を変えたときの確認と、メニューの「前の保存先の絵を移す」（本物の窓、offscreen）"""

    def setUp(self):
        from PySide6.QtCore import QSettings
        from tests.test_editing import app
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.settings import Settings
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.old = self.d / "old"
        self.new = self.d / "new"
        self.w = Window(Studio(FakeWords(), Painter(), self.old))
        self.w.closing_checked = True
        self.w.settings = Settings(QSettings(str(self.d / "settings.ini"), QSettings.IniFormat))
        self.w.layout_store = QSettings(str(self.d / "layout.ini"), QSettings.IniFormat)
        self.w.settings.set("output_dir", str(self.old))
        self.w.library = Library(self.d / "home" / "library")
        # 前の版の既定の保存先は、この機械の本物のピクチャを指す。試験では一時ディレクトリの外を見ない
        self.legacy = mock.patch.object(storage, "legacy_dirs", return_value=[])
        self.legacy.start()
        self.notes = []
        self.w.notify = lambda title, *a, **k: self.notes.append(title)
        for i in range(5):
            _png(self.old / "2026-12-10" / f"{i}.png", color=(0, i * 40, 0), meta={"seed": i})
        _png(self.old / "2026-12-10" / "draft.png", meta={storage.UNFINISHED: True})
        self.w.library.sync(self.old)
        self.before = _files(self.old)

    def tearDown(self):
        self.legacy.stop()
        self.w.close()
        self.tmp.cleanup()

    def _change(self, answer: bool):
        from tests.test_draw import wait_bg
        self.w.settings.set("output_dir", str(self.new))
        with mock.patch.object(type(self.w), "ask_move_storage", return_value=answer) as asked:
            self.w.storage_changed(str(self.old), str(self.new))
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        return asked

    def test_changing_the_folder_asks_and_moves_everything(self):
        asked = self._change(True)
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(sorted(_files(self.new).values()), sorted(self.before.values()))
        self.assertEqual(_files(self.old), {})
        paths = [Path(i["path"]) for i in self.w.library.listing()]
        self.assertEqual(len(paths), 6)
        self.assertTrue(all(storage.under(p, self.new) and p.is_file() for p in paths))
        self.assertEqual(storage.previous_dirs(self.w.settings.store), [])

    def test_not_moving_can_be_moved_later_from_the_menu(self):
        from tests.test_draw import wait_bg
        self._change(False)
        self.assertEqual(_files(self.old), self.before)   # 移さないと言ったら触らない
        self.assertEqual(storage.previous_dirs(self.w.settings.store), [self.old])
        menu = next(a for a in self.w.menuBar().actions() if a.text() in ("ファイル", "File")).menu()
        act = next(a for a in menu.actions() if a.text() in ("前の保存先の絵を移す…", "Move Pictures from Previous Folder…"))
        with mock.patch("atelier.ui.confirm.ask", return_value="yes"):
            act.trigger()
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        self.assertEqual(sorted(_files(self.new).values()), sorted(self.before.values()))
        self.assertEqual(_files(self.old), {})
        self.assertEqual(storage.previous_dirs(self.w.settings.store), [])
        self.assertEqual(len(self.w.library.listing()), 6)
        self.assertTrue(all(storage.under(i["path"], self.new) for i in self.w.library.listing()))


if __name__ == "__main__":
    unittest.main()
