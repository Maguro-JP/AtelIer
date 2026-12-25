"""描いた絵の保存先を 1 か所で持つことの試験（atelier/files/storage.py と、窓の引っ越し atelier/app/window/storage_move.py）。

確かめること:
- 既定の保存先が OS の既定のピクチャ（QStandardPaths.PicturesLocation）から決まる
- 索引に無いファイルも作品の一覧に出る。ファイルの無い行は一覧から外れる
- 未完成の絵は完成の絵と同じ場所に、未完成の印を付けて同じ一覧に出る
- 保存先を変えて「移す」を選ぶと全部移り、1 枚も失われない。写しかけのファイルが残らない
- 「移さない」を選んだあとでも、メニューの「前の保存先の絵を移す」で移せる
- 移している途中で一覧が並べ直されても、途中で止まっても閉じても、評価・言葉が残る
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


def _logs(lib: Library) -> list[Path]:
    """置き場に残っている引っ越しの控え"""
    return sorted(lib.root.glob("moves*.jsonl"))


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

    def _start_half_move(self, fail: BaseException | None = None):
        """全部の絵に「好き」を付けて引っ越しを始め、3 枚を移し終えた所で待たせる。続ける合図（Event）を返す"""
        import threading
        import time
        for row in self.w.library.listing():
            self.w.library.rate(row["id"], 1)
        half, go = threading.Event(), threading.Event()
        self.addCleanup(go.set)
        real, done = storage.move_one, []

        def slow(*args, **kw):
            if len(done) == 3:
                half.set()
                go.wait(60)
                if fail is not None:
                    raise fail
            out = real(*args, **kw)
            done.append(out)
            return out
        self.enterContext(mock.patch.object(storage, "move_one", side_effect=slow))
        self.w.settings.set("output_dir", str(self.new))
        self.w.move_storage([self.old], [], self.new)
        end = time.monotonic() + 60
        while not half.is_set() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(len(done), 3)
        return go

    def _tag_while_moving(self):
        """移し終えた絵に言葉を付ける（一覧が並べ直される）。付けた作品の id を返す"""
        import time
        row = next(i for i in self.w.library.listing() if not Path(i["path"]).is_file())
        self.w.library_panel.tag(row["id"], "blue")
        end = time.monotonic() + 30
        while row["id"] in self.w.library_panel._tag_wait and time.monotonic() < end:
            self.qapp.processEvents()
            time.sleep(0.01)
        return row["id"]

    def _assert_records(self, lib, tagged=None):
        rows = lib.listing()
        self.assertEqual([i["rating"] for i in rows], [1] * 6)
        self.assertEqual(len({storage._key(i["path"]) for i in rows}), 6)
        self.assertTrue(all(Path(i["path"]).is_file() for i in rows))
        if tagged:
            self.assertEqual(lib.get(tagged)["tags"], ["blue"])

    def test_refresh_while_moving_keeps_ratings_and_tags(self):
        from tests.test_draw import wait_bg
        go = self._start_half_move()
        tagged = self._tag_while_moving()
        go.set()
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        self._assert_records(self.w.library, tagged)
        self._assert_records(Library(self.w.library.root), tagged)
        self.assertEqual(self.w.library_panel.works.count(), 6)   # 途中で並べ直した一覧にも、移した絵が全部戻る
        self.assertEqual(_logs(self.w.library), [])

    def test_a_move_that_breaks_halfway_keeps_ratings_and_tags(self):
        from tests.test_draw import wait_bg
        go = self._start_half_move(MemoryError("途中で止まった"))
        tagged = self._tag_while_moving()
        go.set()
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        self._assert_records(self.w.library, tagged)
        self.assertEqual(storage.previous_dirs(self.w.settings.store), [self.old])
        self.assertEqual(self.w.library_panel.works.count(), 6)

    def test_closing_while_moving_keeps_ratings(self):
        """引っ越しの終わりを待ち切れずに閉じ、裏の糸が動いている間に開き直しても、評価は絵に付いて行く"""
        import threading
        go = self._start_half_move()
        root, queue = self.w.library.root, self.w._io_queue
        with mock.patch.object(type(self.w), "wait_io"):   # 待つ期限（30 秒）が過ぎた形
            self.w.close()
        again = Library(root)
        again.sync(self.new)
        self._assert_records(again)
        go.set()
        waiting = threading.Thread(target=queue.join, daemon=True)
        waiting.start()
        waiting.join(60)
        self.assertFalse(waiting.is_alive())
        again.sync(self.new)   # 開き直したあとに移し終えた残りの分
        self._assert_records(again)
        self._assert_records(Library(root))

    def _move_with_one_locked(self):
        """全部に「好き」を付けて移す。2026-12-10/0.png だけは、ほかのアプリが開いていて元を消せない。(元, 残った写し) を返す"""
        from tests.test_draw import wait_bg
        for row in self.w.library.listing():
            self.w.library.rate(row["id"], 1)
        src, copy = (d / "2026-12-10" / "0.png" for d in (self.old, self.new))
        real = Path.unlink

        def unlink(p, *a, **kw):
            if p == src:
                raise PermissionError(f"使用中です: {p}")
            return real(p, *a, **kw)
        self.w.settings.set("output_dir", str(self.new))
        with mock.patch.object(Path, "unlink", unlink):
            self.w.move_storage([self.old], [], self.new)
            wait_bg(self.qapp, self.w)
            wait_bg(self.qapp, self.w)
        self.assertTrue(src.is_file() and copy.is_file())
        return src, copy

    def test_a_picture_that_could_not_be_removed_keeps_its_rating(self):
        from tests.test_draw import wait_bg
        src, copy = self._move_with_one_locked()
        copy.unlink()
        away = self.old.with_name("unplugged")
        self.old.rename(away)
        self.w.library_panel.refresh()
        self.w.library_panel.refresh()
        away.rename(self.old)
        self.w.move_storage([self.old], [], self.new)
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        self.assertFalse(src.exists())
        self._assert_records(self.w.library)

    def test_the_rating_of_a_later_picture_does_not_go_to_the_copy(self):
        src, copy = self._move_with_one_locked()
        lib = self.w.library
        _png(src, color="navy")   # 同じ名前の別の絵
        lib.sync(self.old)
        row = next(i for i in lib.listing() if storage.same(i["path"], src))
        lib.rate(row["id"], -1)
        src.unlink()
        self.w.library_panel.refresh()
        self.assertEqual([i["path"] for i in lib.listing() if i["rating"] == -1], [])

    def _move_twice_and_close(self, last: Path):
        """old → new → last と続けて頼み、終わりの知らせが画面に届く前に閉じて、開き直したライブラリーを返す"""
        for row in self.w.library.listing():
            self.w.library.rate(row["id"], 1)
        root = self.w.library.root
        self.w.move_storage([self.old], [], self.new)
        self.w.move_storage([self.new], [], last)
        self.w._io_queue.join()
        self.w.close()
        return Library(root)

    def test_moving_there_and_back_leaves_no_trace(self):
        lib = self._move_twice_and_close(self.old)
        self._assert_records(lib)
        self.assertEqual(_logs(lib), [])
        (self.old / "2026-12-10" / "0.png").unlink()
        lib.sync(self.old)
        self.assertEqual(len(lib.listing()), 5)

    def test_two_moves_in_a_row_are_followed_to_the_end(self):
        last = self.d / "last"
        lib = self._move_twice_and_close(last)
        lib.sync(last)
        self._assert_records(lib)

    def test_an_unreadable_index_is_not_overwritten_by_an_unfinished_move(self):
        lib = self.w.library
        for row in lib.listing():
            lib.rate(row["id"], 1)
        storage.move([self.old], [], self.new, on_copied=lib.note_move)   # 索引を直す前に閉じた形
        before, real = lib.index.read_bytes(), Path.read_text

        def locked(p, *a, **kw):
            if p == lib.index:
                raise PermissionError("使用中です")
            return real(p, *a, **kw)
        with mock.patch.object(Path, "read_text", locked):
            self.assertEqual(Library(lib.root).listing(), [])
        self.assertEqual(lib.index.read_bytes(), before)
        again = Library(lib.root)
        again.sync(self.new)
        self._assert_records(again)

    def test_ratings_follow_after_the_index_was_rebuilt_from_a_broken_one(self):
        from tests.test_draw import wait_bg
        lib = self.w.library
        lib.index.write_text("{壊れた", encoding="utf-8")
        self.w.library = lib = Library(lib.root)
        self.assertEqual(lib.listing(), [])
        lib.sync(self.old)
        for row in lib.listing():
            lib.rate(row["id"], 1)
        self.w.settings.set("output_dir", str(self.new))
        self.w.move_storage([self.old], [], self.new)
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        self._assert_records(lib)

    def test_moves_noted_at_the_same_clock_tick_keep_their_order(self):
        """時計の刻みが粗いと、続けて書いた控えの時刻が同じになる。写しと元のどちらが先の名前でも、書いた順にたどる"""
        import time
        for old, new in (("a", "z"), ("z", "a")):
            with self.subTest(old=old, new=new):
                src, copy = _png(self.d / old / "1.png"), _png(self.d / new / "1.png")
                lib = Library(self.d / f"lib-{old}")
                lib.add_work(str(src))
                with mock.patch.object(time, "time_ns", return_value=1):
                    lib.note_move(src, copy)
                    lib.note_move(copy, src)   # 元を消せなかった
                lib.follow_moves()
                self.assertEqual(lib.listing()[0]["path"], str(src))

    def test_an_index_that_cannot_be_saved_after_a_move_does_not_break_the_window(self):
        from tests.test_draw import wait_bg
        lib = self.w.library
        for row in lib.listing():
            lib.rate(row["id"], 1)
        self.w.settings.set("output_dir", str(self.new))
        with mock.patch.object(Library, "save", side_effect=OSError("空きがありません")):
            self.w.move_storage([self.old], [], self.new)
            wait_bg(self.qapp, self.w)
            wait_bg(self.qapp, self.w)
            self.w.library_panel.refresh()
            self.w.library_panel.refresh()
            self.assertEqual(self.w.library_panel.works.count(), 6)
            self.assertEqual(self.notes.count("ライブラリーの一覧を保存できませんでした"), 1)
        self._assert_records(lib)
        self._assert_records(Library(lib.root))   # 保存できないまま閉じても、控えから付いて行く
        self.assertEqual(_logs(lib), [])

    def test_a_note_written_while_another_window_clears_the_log_is_kept(self):
        """閉じた窓の裏の糸（別の処理のこともある）が控えを書いている間に、開き直した側が控えを片付けても、書いた分を失わない"""
        import subprocess
        import threading
        lib = self.w.library
        src, dst = self.old / "2026-12-10" / "1.png", self.new / "1.png"
        code = ("import sys; from atelier.files.library import Library; "
                "Library(sys.argv[1]).note_move(sys.argv[2], sys.argv[3])")
        other, writers = Library(lib.root), []

        def by_thread():
            writers.append(threading.Thread(target=other.note_move, args=(src, dst)))
            writers[-1].start()
            writers[-1].join(1)

        def by_process():
            writers.append(subprocess.Popen([sys.executable, "-c", code, str(lib.root), str(src), str(dst)], cwd=ROOT))
            try:
                writers[-1].wait(4)
            except subprocess.TimeoutExpired:
                pass
        for name, write in (("同じ処理", by_thread), ("別の処理", by_process)):
            with self.subTest(name):
                lib.note_move(self.old / "x.png", self.new / "x.png")
                lib.end_moves()
                logs = _logs(lib)
                real, writers[:] = Path.unlink, []

                def unlink(p, *a, **kw):
                    if p in logs and not writers:
                        write()   # 読み終えてから消すまでの間
                    return real(p, *a, **kw)
                with mock.patch.object(Path, "unlink", unlink):
                    lib.follow_moves()
                self.assertTrue(writers)
                (writers[0].join if name == "同じ処理" else writers[0].wait)(30)
                self.assertIn("1.png", "".join(p.read_text(encoding="utf-8") for p in _logs(lib)))
                for p in _logs(lib):
                    p.unlink()

    def test_a_blocked_lock_place_does_not_slow_the_move(self):
        """控えのために何かを待たない。前の作りの鍵の置き場がフォルダーで塞がれていても、移動も画面も止まらない"""
        import time
        from tests.test_draw import wait_bg
        lib = self.w.library
        for row in lib.listing():
            lib.rate(row["id"], 1)
        (lib.root / "moves.lock").mkdir()
        self.w.settings.set("output_dir", str(self.new))
        start = time.monotonic()
        self.w.move_storage([self.old], [], self.new)
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        self.assertLess(time.monotonic() - start, 5)   # 鍵を待つ作りでは 70 秒かかった
        self._assert_records(lib)
        self._assert_records(Library(lib.root))

    def _blocked_logs(self, name):
        """控えのファイルに、name（open、unlink など）だけができない形"""
        real = getattr(Path, name)

        def blocked(p, *a, **kw):
            if p.name.startswith("moves"):
                raise PermissionError(f"使用中です: {p}")
            return real(p, *a, **kw)
        return mock.patch.object(Path, name, blocked)

    def test_a_log_that_cannot_be_removed_is_not_followed_twice(self):
        """消せずに残った控えで、あとから同じ名前で入った別の絵の評価を、前に移した絵へ付けない（開き直しても）"""
        with self._blocked_logs("unlink"), self._blocked_logs("write_bytes"):
            src, copy = self._move_with_one_locked()
            self.assertTrue(_logs(self.w.library))
            later = [src, self.old / "2026-12-10" / "1.png"]   # 元を消せなかった絵と、移し終えた絵の、前の道
            for p in later:
                _png(p, color="navy")
            lib = Library(self.w.library.root)
            lib.sync(self.old)
            for p in later:
                lib.rate(next(i for i in lib.items if storage.same(i["path"], p))["id"], -1)
            for p in later:
                p.unlink()
            for lib in (lib, Library(lib.root)):
                lib.sync(self.new)
                self.assertEqual([i["path"] for i in lib.items if i["rating"] == -1], [])
                self.assertEqual(sorted(i["rating"] for i in lib.items), [0, 1, 1, 1, 1, 1])

    def _strip_placed(self, lib):
        """前の版が書いた一覧（行に番号が無い）にする"""
        import json
        rows = json.loads(lib.index.read_text(encoding="utf-8"))
        for row in rows:
            row.pop("placed", None)
        lib.index.write_text(json.dumps(rows), encoding="utf-8")

    def test_a_picture_added_by_an_older_version_does_not_follow_a_leftover_log(self):
        """途中で落ちた控えが残ったまま、前の版で同じ名前の別の絵を足して評価しても、その評価は元の道の絵に付いたまま"""
        lib = Library(self.w.library.root)
        storage.move([self.old], [], self.new, on_copied=lib.note_move)   # 終わりの印の無い控え
        src = self.old / "2026-12-10" / "1.png"
        lib = Library(lib.root)
        lib.sync(self.new)
        self.assertTrue(_logs(lib))
        _png(src, color="navy")
        lib.sync(self.old)
        lib.rate(next(i for i in lib.items if storage.same(i["path"], src))["id"], -1)
        self._strip_placed(lib)
        for _ in range(2):
            lib = Library(lib.root)
            self.assertEqual([i["path"] for i in lib.items if i["rating"] == -1], [str(src)])
        src.unlink()
        lib.sync(self.old)
        self.assertEqual([i["path"] for i in lib.items if i["rating"] == -1], [])

    def test_a_list_of_an_older_version_follows_its_first_move(self):
        """前の版の一覧（行に番号が無い）でも、移したあとと、写し終えて元を消す前のどちらで開き直しても、評価は付いて行く"""
        lib = self.w.library
        for row in lib.listing():
            lib.rate(row["id"], 1)
        self._strip_placed(lib)
        writer, seen = Library(lib.root), []

        def note(src, dst):
            writer.note_move(src, dst)
            if not seen:   # 元がまだある間に、別の窓が開いて一覧を保存する
                seen.append(Library(lib.root))
                seen[0].save()
        storage.move([self.old], [], self.new, on_copied=note)
        again = Library(lib.root)
        again.sync(self.new)
        self._assert_records(again)

    def test_a_copy_listed_before_its_note_becomes_one_row(self):
        """写しができてから控えを書くまでの間に、別の窓が写しを新しい絵として並べても、同じ絵の行を 2 つ残さない"""
        lib = self.w.library
        for row in lib.listing():
            lib.rate(row["id"], 1)
        writer, other = Library(lib.root), Library(lib.root)

        seen = {}

        def note(src, dst):
            other.sync(self.new)
            seen.update({i["id"]: i["path"] for i in other.items if storage.same(i["path"], dst)})
            writer.note_move(src, dst)
        storage.move([self.old], [], self.new, on_copied=note)
        other.sync(self.new)
        self._assert_records(other)
        self._assert_records(Library(lib.root))
        shown, path = next(iter(seen.items()))
        other.rate(shown, -1)   # 画面がまだ覚えている、捨てた行の ID で付けた評価
        self.assertEqual([i["rating"] for i in Library(lib.root).items if storage.same(i["path"], path)], [-1])

    def _move_onto_an_old_row(self, forget):
        """新しい保存先の 0.png に、好き以外の記録の付いた行を作って forget でファイルを消し、「いまいち」の 0.png をそこへ移す。
        どちらの行の記録も、付けたままかを見る"""
        import shutil
        from tests.test_draw import wait_bg
        lib = self.w.library
        b = _png(self.new / "2026-12-10" / "0.png", color="navy")
        old_id = lib.add_work(str(b))["id"]
        lib.rate(old_id, -2)
        lib.set_tags(old_id, ["other"], note="別の絵のメモ")
        lib.set_verdict(old_id, "unfinished", "手が変")
        forget(shutil, b)
        mine = next(i["id"] for i in lib.items if storage.same(i["path"], self.old / "2026-12-10" / "0.png"))
        lib.rate(mine, -1)
        self.w.settings.set("output_dir", str(self.new))
        self.w.move_storage([self.old], [], self.new)
        wait_bg(self.qapp, self.w)
        wait_bg(self.qapp, self.w)
        for lib in (lib, Library(lib.root)):
            row, other = lib.get(mine), lib.get(old_id)
            self.assertTrue(storage.same(row["path"], b))
            self.assertEqual((row["rating"], row["tags"], row["note"], row["verdict"]), (-1, [], "", None))
            self.assertEqual((other["rating"], other["tags"], other["note"], other["verdict"]),
                             (-2, ["other"], "別の絵のメモ", "unfinished"))

    def test_a_row_of_an_unseen_folder_does_not_change_the_moved_picture(self):
        """フォルダーごと見えなくなって索引に残った行の道へ、別の評価の絵を移しても、移した絵の評価は変わらない"""
        self._move_onto_an_old_row(lambda shutil, b: shutil.rmtree(b.parent))

    def test_a_row_of_another_removed_picture_does_not_change_the_moved_one(self):
        """アプリの外で消した別の絵の行が残っている道へ移しても、その評価・タグ・メモ・判定は移した絵に付かない"""
        self._move_onto_an_old_row(lambda shutil, b: b.unlink())

    def test_a_log_that_cannot_be_written_keeps_the_ratings(self):
        from tests.test_draw import wait_bg
        with self._blocked_logs("open"):
            go = self._start_half_move()
            tagged = self._tag_while_moving()
            go.set()
            wait_bg(self.qapp, self.w)
            wait_bg(self.qapp, self.w)
        self._assert_records(self.w.library, tagged)
        self._assert_records(Library(self.w.library.root), tagged)


if __name__ == "__main__":
    unittest.main()
