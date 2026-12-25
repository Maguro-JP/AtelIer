"""ライブラリーの中身を確かめる（Library.check）の試験。何百件でも一気に見る。

絵は読まず、あるかないかだけ見る。CharacterDesigner の置き場を指す道で、
AtelIer の置き場に絵がある物は「直せる物」として数える（起動時の直しで直るはずの物）。
"""
from __future__ import annotations

import json
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.files.library import LIKE, Library, format_check  # noqa: E402


def _row(path, kind="work", rating=0, added="2026-11-20 10:00"):
    return {"id": "x", "kind": kind, "path": str(path), "added": added,
            "text": "", "prompt": "", "style": "", "model": "", "seed": None,
            "rating": rating, "tags": [], "note": "", "seen": True}


class AddWorkRetryTest(unittest.TestCase):
    """#441: 索引に書けなかった登録は成功に見せず、書けるようになってから同じ絵を登録し直すと索引に残る"""

    def test_failed_index_write_is_not_kept_and_retry_saves(self):
        from PIL import Image
        with TemporaryDirectory() as folder:
            png = Path(folder) / "work.png"
            Image.new("RGB", (4, 4), "red").save(png)
            data = png.read_bytes()
            lib = Library(Path(folder) / "library")
            with mock.patch.object(Path, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    lib.add_work(str(png), {"text": "a"})
            self.assertEqual(lib.items, [])
            row = lib.add_work(str(png), {"text": "a"})
            self.assertEqual([i["id"] for i in Library(lib.root).items], [row["id"]])
            self.assertEqual(png.read_bytes(), data)   # 絵のファイルには触らない


class SyncRetryTest(unittest.TestCase):
    """#489: 保存先との同期で索引に書けなかった行は覚えに残さず、書けるようになってから同期し直すと索引に残る"""

    def test_failed_sync_write_is_not_kept_and_resync_saves(self):
        from PIL import Image
        with TemporaryDirectory() as folder:
            works = Path(folder) / "works"
            works.mkdir()
            png = works / "work.png"
            Image.new("RGB", (4, 4), "red").save(png)
            data = png.read_bytes()
            lib = Library(Path(folder) / "library")
            with mock.patch.object(Path, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    lib.sync(works)
            self.assertEqual(lib.items, [])
            self.assertEqual(lib.sync(works), {"added": 1, "dropped": 0})
            self.assertEqual([i["path"] for i in Library(lib.root).items], [str(png)])
            self.assertEqual(lib.sync(works), {"added": 0, "dropped": 0})   # 重ねて足さない
            self.assertEqual(len(Library(lib.root).items), 1)
            self.assertEqual(png.read_bytes(), data)   # 絵のファイルには触らない


class UnreachableOldStorageTest(unittest.TestCase):
    """#573: 前の保存先（外付け）を外している間の同期で、そこの作品の行（評価・タグ・メモ・作品 ID）を消さない。
    つなぎ直したら、二重に足さずに同じ行に戻る。同じ場所にあってファイルだけ消えた絵は、前と同じく索引から外す"""

    def test_rows_on_a_detached_folder_stay_and_come_back(self):
        from PIL import Image
        with TemporaryDirectory() as folder:
            old, new = Path(folder) / "external" / "works", Path(folder) / "local"
            old.mkdir(parents=True)
            new.mkdir()
            kept, deleted = old / "kept.png", old / "deleted.png"
            for p in (kept, deleted):
                Image.new("RGB", (4, 4), "red").save(p)
            lib = Library(Path(folder) / "library")
            self.assertEqual(lib.sync(old), {"added": 2, "dropped": 0})
            for row in lib.items:
                row.update(rating=LIKE, tags=["好き"], note="メモ")
            lib.save()
            ids = sorted(i["id"] for i in lib.items)
            deleted.unlink()   # 同じ場所でファイルだけ消した絵は外す
            self.assertEqual(lib.sync(new), {"added": 0, "dropped": 1})
            parked = Path(folder) / "parked"
            (Path(folder) / "external").rename(parked)   # 外付けを外した（前の保存先のフォルダーごと見えない）
            self.assertEqual(lib.sync(new), {"added": 0, "dropped": 0})
            row, = Library(lib.root).items
            self.assertEqual((row["path"], row["rating"], row["tags"], row["note"]), (str(kept), LIKE, ["好き"], "メモ"))
            parked.rename(Path(folder) / "external")   # つなぎ直した
            self.assertEqual(lib.sync(old), {"added": 0, "dropped": 0})
            row, = Library(lib.root).items
            self.assertIn(row["id"], ids)
            self.assertEqual((row["rating"], row["tags"], row["note"]), (LIKE, ["好き"], "メモ"))


class StaleScanTest(unittest.TestCase):
    """#637: 裏の走査が「無い」とみてから索引に映すまでの間に、絵が戻った・付け替えられた・行の道が変わった作品の
    評価・タグ・メモ・作品 ID を消さない。本当に消えた絵は、前と同じく索引から外す"""

    def setUp(self):
        from PIL import Image
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.works = self.d / "works"
        self.works.mkdir()
        self.lib = Library(self.d / "library")
        self.rows = {}
        for name in ("back", "linked", "moved", "deleted"):
            path = self.works / f"{name}.png"
            Image.new("RGB", (4, 4), "red").save(path)
            row = self.lib.add_work(str(path), {"text": name})
            row.update(rating=LIKE, tags=["好き"], note="メモ")
            self.rows[name] = row["id"]
        self.lib.save()

    def test_rows_that_came_back_before_apply_are_kept(self):
        parked = self.d / "parked"
        parked.mkdir()
        for name in self.rows:
            (self.works / f"{name}.png").rename(parked / f"{name}.png")
        found = self.lib.scan(self.works)
        self.assertEqual(set(found["gone"]), set(self.rows.values()))
        (parked / "back.png").rename(self.works / "back.png")                       # 元の場所に戻った
        self.assertTrue(self.lib.relocate(self.rows["linked"], str(parked / "linked.png")))   # 別の場所に付け替えた
        self.lib.get(self.rows["moved"])["path"] = str(parked / "not-yet.png")      # 走査のあとで行の道が変わった
        self.assertTrue(self.lib.apply(found))
        got = {i["id"]: i for i in Library(self.lib.root).items}
        self.assertEqual(set(got), {self.rows[n] for n in ("back", "linked", "moved")})
        for row in got.values():
            self.assertEqual((row["rating"], row["tags"], row["note"]), (LIKE, ["好き"], "メモ"))

    def test_nothing_changes_when_every_picture_came_back(self):
        path = self.works / "back.png"
        path.rename(self.d / "back.png")
        found = self.lib.scan(self.works)
        (self.d / "back.png").rename(path)
        self.assertFalse(self.lib.apply(found))
        self.assertEqual(len(self.lib.items), 4)


class UnreadIndexTest(unittest.TestCase):
    """索引を読めないまま開いても、前の評価を空の一覧で上書きしない。一時的に読めない回と、中身が壊れている回を分ける"""

    def setUp(self):
        from PIL import Image
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.works = self.d / "works"
        self.works.mkdir()
        for n in range(4):
            Image.new("RGB", (8, 8), (n * 40, 0, 0)).save(self.works / f"{n}.png")
        lib = Library(self.d / "library")
        lib.sync(self.works)
        for row in lib.listing():
            lib.rate(row["id"], LIKE)
        lib.set_tags(self.row(lib, 0)["id"], ["red hair"], note="前のメモ")
        self.before, self.index = lib.index.read_bytes(), lib.index
        self.ids = {i["id"] for i in lib.items}
        self.locked = False
        real = Path.read_text

        def read_text(p, *a, **kw):
            if self.locked and p == self.index:
                raise PermissionError("使用中です")
            return real(p, *a, **kw)
        self.enterContext(mock.patch.object(Path, "read_text", read_text))

    def row(self, lib, n):
        return next(i for i in lib.items if Path(i["path"]).name == f"{n}.png")

    def change(self, lib):
        """読めない回に、評価を付け替え、言葉を付け、絵を 1 枚足す"""
        from PIL import Image
        lib.sync(self.works)
        self.assertEqual(len(lib.listing()), 4)   # 絵は、読めない間も並ぶ
        lib.rate(self.row(lib, 1)["id"], -1)
        lib.set_tags(self.row(lib, 0)["id"], ["blue"])
        Image.new("RGB", (8, 8), "white").save(self.works / "4.png")
        lib.add_work(str(self.works / "4.png"), meta={"text": "新しい絵"})
        lib.rate(self.row(lib, 4)["id"], LIKE)
        self.assertEqual(self.index.read_bytes(), self.before)   # 前の一覧に上書きしない

    def check_joined(self, lib):
        self.assertEqual([self.row(lib, n)["rating"] for n in range(5)], [1, -1, 1, 1, 1])
        self.assertEqual(set(self.row(lib, 0)["tags"]), {"red hair", "blue"})
        self.assertEqual(self.row(lib, 0)["note"], "前のメモ")
        self.assertEqual(self.row(lib, 4)["text"], "新しい絵")
        self.assertEqual(len(lib.items), 5)
        self.assertLessEqual(self.ids, {i["id"] for i in lib.items})   # 作品 ID は前のまま

    def test_changes_made_while_unreadable_are_joined_to_the_old_ratings(self):
        self.locked = True
        lib = Library(self.d / "library")
        self.change(lib)
        shown = self.row(lib, 2)["id"]
        self.locked = False
        lib.rate(shown, LIKE)   # 次の保存で、前の一覧に合わせる。画面が覚えている id でも、同じ作品に届く
        self.check_joined(lib)
        self.assertEqual(lib.get(shown)["path"], str(self.works / "2.png"))
        again = Library(self.d / "library")
        self.check_joined(again)
        self.assertEqual([p.name for p in lib.root.iterdir() if "unsaved" in p.name], [])

    def test_changes_survive_closing_while_unreadable(self):
        self.locked = True
        self.change(Library(self.d / "library"))
        self.assertEqual(self.row(Library(self.d / "library"), 1)["rating"], -1)   # まだ読めないまま開き直した
        self.locked = False
        self.check_joined(Library(self.d / "library"))
        self.check_joined(Library(self.d / "library"))

    def test_a_move_while_unreadable_keeps_both_ratings(self):
        from atelier.files import storage
        self.locked = True
        lib = Library(self.d / "library")
        lib.sync(self.works)
        lib.rate(self.row(lib, 1)["id"], -1)
        new = self.d / "new"
        storage.move([self.works], [], new, on_copied=lib.note_move)
        lib.follow_moves()
        lib.sync(new)
        self.assertEqual(self.row(lib, 1)["rating"], -1)
        self.locked = False
        lib.save()
        for got in (lib, Library(self.d / "library")):
            self.assertEqual([self.row(got, n)["rating"] for n in range(4)], [1, -1, 1, 1])
            self.assertEqual({Path(i["path"]).parent for i in got.items}, {new})

    def test_a_broken_index_is_set_aside_and_the_last_good_one_comes_back(self):
        Library(self.d / "library")   # 正しく開けた回。このときの一覧を控える
        for broken in (b"", b'[{"id": "x", "pa', b"\xff\xfe\x00", b'{"rows": 1}'):
            with self.subTest(broken):
                self.index.write_bytes(broken)
                lib = Library(self.d / "library")
                self.assertIn("壊れ", lib.trouble)
                lib.sync(self.works)
                self.assertEqual([i["rating"] for i in lib.listing()], [LIKE] * 4)
                aside = sorted(lib.root.glob("index.broken-*.json"))
                self.assertIn(broken, [p.read_bytes() for p in aside])
                self.assertEqual(Library(self.d / "library").trouble, "")   # 知らせは 1 回だけ

    def test_the_last_good_copy_follows_a_move(self):
        from atelier.files import storage
        lib, new = Library(self.d / "library"), self.d / "new"
        storage.move([self.works], [], new, on_copied=lib.note_move)
        lib.follow_moves()
        self.index.write_bytes(b"")
        lib = Library(self.d / "library")
        lib.sync(new)
        self.assertEqual([i["rating"] for i in lib.listing()], [LIKE] * 4)

    def test_a_broken_index_without_a_copy_is_set_aside(self):
        root = self.d / "other"
        root.mkdir()
        (root / "index.json").write_bytes(b"{")
        lib = Library(root)
        lib.sync(self.works)
        lib.rate(lib.items[0]["id"], LIKE)
        self.assertEqual([p.read_bytes() for p in root.glob("index.broken-*.json")], [b"{"])
        self.assertEqual(sorted(i["rating"] for i in Library(root).items), [0, 0, 0, 1])

    def blocked(self, name, *files):
        """files にだけ、Path の name（replace や unlink）ができない形"""
        real = getattr(Path, name)

        def fail(p, *args, **kw):
            if p in files or (args and args[0] in files):
                raise PermissionError("使用中です")
            return real(p, *args, **kw)
        return mock.patch.object(Path, name, fail)

    def test_a_broken_index_that_cannot_be_replaced_is_set_aside_once(self):
        self.index.write_bytes(b"{")
        with self.blocked("replace", self.index):
            lib = Library(self.d / "library")
            lib.sync(self.works)
            for n in range(5):
                self.assertFalse(lib.reread())
                lib.rate(self.row(lib, 1)["id"], -1)
        self.assertTrue(lib.reread())
        self.assertEqual([p.read_bytes() for p in lib.root.glob("index.broken-*.json")], [b"{"])
        self.assertEqual(self.row(Library(self.d / "library"), 1)["rating"], -1)

    def test_changes_already_joined_do_not_replace_later_ones(self):
        """合わせ終えた index.unsaved.json を消せずに残っても、そのあとに付けた評価を古い評価で上書きしない"""
        self.locked = True
        self.change(Library(self.d / "library"))
        self.locked = False
        unsaved = self.d / "library" / "index.unsaved.json"
        with self.blocked("unlink", unsaved), self.blocked("write_text", unsaved):
            lib = Library(self.d / "library")
            self.check_joined(lib)
            lib.rate(self.row(lib, 1)["id"], LIKE)
            self.assertTrue(unsaved.exists())
            self.assertEqual(self.row(Library(self.d / "library"), 1)["rating"], LIKE)
            self.locked = True   # 残ったまま、また一覧を読めない回があっても
            lib = Library(self.d / "library")
            lib.sync(self.works)
            self.locked = False
            self.assertTrue(lib.reread())
            self.assertEqual(self.row(lib, 1)["rating"], LIKE)
        self.assertEqual(self.row(Library(self.d / "library"), 1)["rating"], LIKE)
        self.assertFalse(unsaved.exists())

    def test_an_unreadable_old_copy_does_not_stop_the_recovery(self):
        Library(self.d / "library")   # 正しく開けた回。このときの一覧を控える
        old = self.d / "library" / "index.broken-20260101-000000.json"
        old.write_bytes(b"[")
        self.index.write_bytes(b"{")
        with self.blocked("read_bytes", old):
            lib = Library(self.d / "library")
        self.assertFalse(lib.unread)
        self.assertEqual([i["rating"] for i in lib.items], [LIKE] * 4)

    def test_a_change_after_another_window_joined_is_not_lost(self):
        """読めない間の変更を別の窓が合わせたあと、元の窓がまだ読めないまま付けた評価も、次に開いたときに合わせる"""
        self.locked = True
        first = Library(self.d / "library")
        first.sync(self.works)
        first.rate(self.row(first, 1)["id"], -1)
        self.locked = False
        self.assertEqual(self.row(Library(self.d / "library"), 1)["rating"], -1)
        self.locked = True
        first.rate(self.row(first, 2)["id"], -1)
        self.locked = False
        self.assertEqual([self.row(Library(self.d / "library"), n)["rating"] for n in range(4)], [1, -1, -1, 1])

    def test_taking_over_does_not_replace_an_unreadable_index(self):
        from atelier.app import migrate
        src = self.d / "cd"
        (src / "library").mkdir(parents=True)
        (src / "library" / "index.json").write_text(json.dumps(
            [{"id": "c1", "kind": "work", "path": str(self.works / "3.png")},
             {"id": "c2", "kind": "work", "path": str(self.d / "c.png")}]), encoding="utf-8")
        self.locked = True
        with self.assertRaises(OSError):
            migrate.merge_library(src, self.d)
        self.assertEqual(self.index.read_bytes(), self.before)

    def test_the_window_tells_once_and_shows_the_old_ratings_when_readable(self):
        from PySide6.QtCore import Qt
        from tests.test_editing import app
        from tests.test_draw import FakeWords, wait_bg
        from tests.test_phases import Painter
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window import storage_move
        qapp = app()
        self.locked = True
        w = Window(Studio(FakeWords(), Painter(), self.d / "out"))
        w.closing_checked = True
        self.addCleanup(w.close)
        w.settings.set = lambda *a: None
        w.library = Library(self.d / "library")
        notes = []
        w.notify = lambda title, *a, **k: notes.append(title)
        self.enterContext(mock.patch.object(type(w.settings), "get", lambda s, k, *a, _g=type(w.settings).get:
                                            str(self.works) if k == "output_dir" else _g(s, k, *a)))
        self.enterContext(mock.patch.object(storage_move, "REREAD_MS", 20, create=True))
        for _ in range(3):
            w.sync_library()
            wait_bg(qapp, w)
        self.assertEqual(w.library_panel.works.count(), 4)
        self.assertEqual(notes, ["ライブラリーの一覧を今は読めません"])
        end = time.monotonic() + 0.3
        while time.monotonic() < end:   # 何回か読み直しても、まだ読めない
            qapp.processEvents()
            time.sleep(0.01)
        self.assertEqual(len(notes), 1)
        self.locked = False
        end = time.monotonic() + 20
        while len(notes) < 2 and time.monotonic() < end:
            qapp.processEvents()
            time.sleep(0.01)
        self.assertEqual(notes[1:], ["ライブラリーの一覧を読めました"])
        self.assertEqual([i["rating"] for i in w.library.listing()], [LIKE] * 4)
        shown = {w.library_panel.works.item(i).data(Qt.UserRole) for i in range(4)}
        self.assertEqual(shown, self.ids)


class CheckLibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.home = self.d / "home"
        self.cd = self.d / "cd"
        self.lib = self.home / "library"
        self.lib.mkdir(parents=True)
        (self.lib / "works").mkdir()
        (self.lib / "docs").mkdir()
        self.env = mock.patch.dict(os.environ, {"CD_HOME": str(self.cd)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _write(self, rows):
        (self.lib / "index.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return Library(self.lib)

    def test_counts_groups_and_fixable(self):
        exists = self.lib / "works" / "exists.png"
        exists.write_bytes(b"fake")
        # CharacterDesigner の置き場の道で、AtelIer の置き場に絵がある物（直せる）
        fixed = self.lib / "works" / "old1.png"
        fixed.write_bytes(b"fake")
        rows = [
            _row(exists, rating=1),
            _row(self.cd / "library" / "works" / "old1.png"),
            _row(self.cd / "library" / "works" / "old3.png"),
            _row(self.d / "pics" / "CharacterDesigner" / "old2.png", rating=-1),
            _row(self.lib / "works" / "gone.png"),
            _row(self.lib / "docs" / "ref.png", kind="doc"),
            {"id": "x", "kind": "work", "path": "", "seen": True},   # 道の無い行
            "not-a-dict",                                             # 辞書でない行
        ]
        lib = self._write(rows)
        rep = lib.check()
        self.assertEqual(rep["rows"], 8)
        self.assertEqual(rep["dropped"], 2)
        self.assertEqual(rep["works"], 5)
        self.assertEqual(rep["docs"], 1)
        self.assertEqual(rep["exist"], 1)
        self.assertEqual(rep["missing"], 5)
        self.assertEqual(rep["groups"].get("CharacterDesigner の置き場"), 2)
        self.assertEqual(rep["groups"].get("CharacterDesigner の保存先など"), 1)
        self.assertEqual(rep["groups"].get("AtelIer の置き場"), 2)
        self.assertEqual(rep["fixable"], 1)
        by_path = {m["path"]: m for m in rep["missing_items"]}
        self.assertTrue(by_path[str(self.cd / "library" / "works" / "old1.png")]["fixable"])
        self.assertFalse(by_path[str(self.cd / "library" / "works" / "old3.png")]["fixable"])
        self.assertEqual(len(rep["missing_items"]), 5)
        text = format_check(rep)
        self.assertIn("絵のファイルがある: 1 件", text)
        self.assertIn("絵のファイルが無い: 5 件", text)
        self.assertIn("old1.png", text)
        self.assertIn("old2.png", text)

    def test_not_a_list(self):
        (self.lib / "index.json").write_text('{"foo": 1}', encoding="utf-8")
        rep = Library(self.lib).check()
        self.assertTrue(rep["shape_error"])
        self.assertEqual(rep["rows"], 0)
        self.assertEqual(rep["exist"], 0)
        self.assertEqual(rep["missing"], 0)

    def test_missing_index(self):
        rep = Library(self.lib).check()
        self.assertFalse(rep["index_exists"])
        self.assertEqual(rep["rows"], 0)
        self.assertEqual(rep["exist"], 0)
        self.assertEqual(rep["missing"], 0)


class CheckLibraryPanelTest(unittest.TestCase):
    """「ライブラリーを確かめる」ボタンが、確かめの結果を窓に渡すこと（本物の窓、offscreen）。窓は出さない。
    ファイルの無い行は一覧を並べたときに外れるので、確かめの結果にも残らない"""

    def setUp(self):
        from tests.test_editing import app
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        self.home.start()
        self.env = mock.patch.dict(os.environ, {"CD_HOME": str(self.d / "cd")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.home.stop()
        self.tmp.cleanup()

    def test_button_opens_check_dialog_with_report(self):
        from PySide6.QtWidgets import QPushButton
        from tests.test_draw import FakeWords
        from tests.test_phases import Painter
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        lib_dir = self.d / "lib"
        (lib_dir / "works").mkdir(parents=True)
        exists = lib_dir / "works" / "exists.png"
        exists.write_bytes(b"fake")
        rows = [_row(exists, rating=1),
                _row(lib_dir / "works" / "gone.png")]
        (lib_dir / "index.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        s = Studio(FakeWords(), Painter(), self.d / "out")
        s.way = "phases"
        w = Window(s)
        w.library = Library(lib_dir)
        w.library_panel.refresh()
        buttons = [b for b in w.library_panel.findChildren(QPushButton)
                   if b.text() == "ライブラリーを確かめる"]
        self.assertEqual(len(buttons), 1)
        with mock.patch("atelier.panels.library_panel.LibraryCheckDialog") as dlg:
            buttons[0].click()
            self.assertEqual(dlg.call_count, 1)
            rep = dlg.call_args[0][1]
            # 保存先のファイルを正とするので、ファイルの無い行は並べ直したときに一覧から外れている
            self.assertEqual(rep["exist"], 1)
            self.assertEqual(rep["missing"], 0)
            self.assertEqual(rep["rows"], 1)
        w.hide()
        w.deleteLater()


if __name__ == "__main__":
    unittest.main()
