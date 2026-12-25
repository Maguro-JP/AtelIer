"""保存先とライブラリーを合わせ、保存先を変えたときに絵を新しい保存先へ移す（Window が継承する）。

保存先は 1 か所（設定の output_dir）。前の保存先や古い置き場に絵が散らばると、利用者はどこに何があるか探すことになる。
そこで、設定で保存先を変えたら「今ある絵を全部新しい保存先に移しますか」と聞き、移さなかったときは前の保存先を覚えて、
あとで「ファイル」の「前の保存先の絵を移す…」から移せるようにする。移す処理は atelier/files/storage.py の 1 か所。
"""
from __future__ import annotations

from pathlib import Path

MOVE_TITLE = "保存先を変えました"
MOVE_TEXT = "今ある絵を全部新しい保存先に移しますか"
REREAD_MS = 5000   # 読めなかったライブラリーの一覧を、読み直す間隔


class StorageMoveMixin:
    """保存先の絵の引っ越しと、保存先とライブラリーの突き合わせ"""

    # ---- 保存先とライブラリーを合わせる ----
    def sync_library(self, then=None):
        """保存先のファイルを正として、ライブラリーの索引を直す（索引に無い絵を足し、ファイルの無い行を外す）。
        ファイルを見るのは裏の糸で、索引を書き換えるのは画面の糸で行う"""
        if getattr(self, "_io_closed", False):
            return
        root = Path(self.settings.get("output_dir"))
        lib = self.library
        self._watch_index()

        def done(found):
            if isinstance(found, BaseException):
                return
            if lib is self.library and lib.apply(found):
                panel = getattr(self, "library_panel", None)
                if panel is not None:
                    panel.refresh()
            if then:
                then(found)
        self.run_io(lambda: lib.scan(root), done, "ライブラリーを保存先と合わせる")

    def _watch_index(self):
        """ライブラリーの一覧が壊れていた・今は読めないことを 1 回だけ知らせ、読めるようになるまで読み直す"""
        lib = self.library
        why, lib.trouble = lib.trouble, ""
        if not lib.unread:
            if why:
                self.notify("ライブラリーの一覧が壊れていました", "error", why)
            return
        if getattr(self, "_index_waiting", None) is lib:
            return
        self._index_waiting = lib
        self.notify("ライブラリーの一覧を今は読めません", "error",
                    f"{why}\n前の評価と言葉は消えていません。読めるようになったら、今の変更と合わせて出します")
        from PySide6.QtCore import QTimer

        def again():
            if getattr(self, "_io_closed", False) or lib is not self.library:
                return
            if not lib.reread():
                QTimer.singleShot(REREAD_MS, self, again)
                return
            self._index_waiting = None
            if lib.trouble:   # 読めたが、壊れていた
                self._watch_index()
            else:
                self.notify("ライブラリーの一覧を読めました", "ok", "前の評価と言葉を、今の変更と合わせました")
            self.library_panel.refresh()
        QTimer.singleShot(REREAD_MS, self, again)

    # ---- 保存先を変えたとき ----
    def ask_move_storage(self, old: str, new: str) -> bool:
        """前の保存先の絵を移すかを聞く。「移す」なら True"""
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(QMessageBox.Question, MOVE_TITLE, MOVE_TEXT, parent=self)
        box.setObjectName("confirm_move_storage")
        box.setInformativeText(f"前の保存先: {old}\n新しい保存先: {new}\n"
                               "移さなかった絵は、あとで「ファイル」→「前の保存先の絵を移す…」で移せます。")
        move = box.addButton("移す", QMessageBox.AcceptRole)
        box.addButton("移さない", QMessageBox.RejectRole)
        box.setDefaultButton(move)
        self._confirm_box = box   # 試験から押せるように
        box.exec()
        self._confirm_box = None
        return box.clickedButton() is move

    def storage_changed(self, old: str, new: str):
        """設定で保存先が変わったときに呼ぶ。前の保存先に絵があれば、移すかを聞く"""
        from atelier.files import storage
        if not old or not new or storage.same(old, new):
            return
        if not storage.has_media(old):
            self.sync_library()
            return
        if self.ask_move_storage(old, new):
            self.move_storage([Path(old)], [], Path(new))
        else:
            storage.remember(self.settings.store, old)
            self.sync_library()

    # ---- 前の保存先の絵を移す（メニュー） ----
    def move_previous_storage(self):
        """移さなかった前の保存先と、保存先の外に散らばった絵を、今の保存先へ移す"""
        from atelier.files import storage
        current = Path(self.settings.get("output_dir"))
        dirs, loose = storage.scattered(self.settings.store, current, self.library)
        if not dirs and not loose:
            storage.forget(self.settings.store, storage.previous_dirs(self.settings.store))
            self.notify("前の保存先に移す絵はありません", "info", f"保存先: {current}")
            return
        from atelier.ui import confirm
        where = "\n".join(str(d) for d in dirs) + (f"\nほかに散らばった絵 {len(loose)} 枚" if loose else "")
        if confirm.ask(self, "move_storage", "前の保存先の絵を移す",
                       f"次の場所の絵を全部、今の保存先（{current}）へ移します。\n{where}",
                       [("yes", "移す")]) != "yes":
            return
        self.move_storage(dirs, loose, current)

    def move_storage(self, dirs, loose, dst: Path, then=None):
        """絵を新しい保存先へ移す（裏の糸）。移し終えたら、ライブラリーと履歴の道を直して知らせる。
        失敗した絵は元の場所に残し、前の保存先として覚えておく（あとでもう一度移せる）"""
        from atelier.files import storage
        store = self.settings.store
        lib = self.library
        copied: dict[str, str] = {}   # 途中で止まったときに、どこまで移したかを言うため

        def note(src, to):
            lib.note_move(src, to)
            copied[str(src)] = str(to)

        def work():
            try:
                return storage.move([Path(d) for d in dirs], [Path(p) for p in loose], Path(dst), on_copied=note)
            finally:
                lib.end_moves()

        def settle(moved):
            """移し終えた絵に、ライブラリーの行と履歴を付いて行かせ、一覧を並べ直す（途中で並べ直した一覧には、移した絵が出ていない）"""
            lib.follow_moves()
            self._repath_history(moved)
            panel = getattr(self, "library_panel", None)
            if panel is not None and lib is self.library:
                panel.refresh()
            if lib.moves_unsaved:
                self.notify("ライブラリーの一覧を保存できませんでした", "error",
                            f"{lib.moves_unsaved}。絵は移し終えています。評価と言葉は、保存できるようになったときに付いて行きます\n"
                            f"一覧の置き場: {lib.root}")

        def done(result):
            if isinstance(result, BaseException):
                for d in dirs:
                    storage.remember(store, d)
                moved = {src: to for src, to in copied.items() if not Path(src).exists()}
                settle(moved)
                n = sum(1 for p in moved if Path(p).suffix.lower() in storage.MEDIA)
                self.notify(f"{n} 枚を移した所で止まりました" if n else "絵を移せませんでした", "error",
                            f"{result}。残りの絵は元の場所にそのままあります" if n else f"{result}。元の場所の絵はそのままです")
                return
            moved, failed = result["moved"], result["failed"]
            settle(moved)
            left = [d for d in dirs if Path(d).is_dir() and storage.has_media(d)]
            storage.forget(store, [d for d in dirs if d not in left])
            for d in left:
                storage.remember(store, d)
            n = sum(1 for p in moved if Path(p).suffix.lower() in storage.MEDIA)
            if failed:
                self.notify(f"{n} 枚を移しました。{len(failed)} 件は移せませんでした", "error",
                            "移せなかった絵は元の場所に残っています。「ファイル」→「前の保存先の絵を移す…」でもう一度移せます。\n"
                            + "\n".join(f"{p}（{why}）" for p, why in failed[:5]))
            else:
                self.notify(f"{n} 枚を新しい保存先に移しました", "ok", str(dst))
            self.sync_library(then=lambda _f: then(result) if then else None)
        self.run_io(work, done, "絵を新しい保存先に移す")

    def _repath_history(self, moved: dict):
        """右の履歴が前の保存先の道を指していたら、移した先に直す"""
        if not moved:
            return
        from PySide6.QtCore import Qt
        from atelier.files import storage
        to = {storage._key(k): v for k, v in moved.items()}
        self.images = [to.get(storage._key(p), p) for p in getattr(self, "images", [])]
        history = getattr(self, "history", None)
        if history is None:
            return
        for row in range(history.count()):
            item = history.item(row)
            new = to.get(storage._key(item.data(Qt.UserRole) or ""))
            if new:
                item.setData(Qt.UserRole, new)
