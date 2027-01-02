"""作業ファイルの開閉と保存、書き出し、自動保存、更新、続きからの再開"""
from __future__ import annotations

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QDockWidget
from PySide6.QtWidgets import QFileDialog
from PySide6.QtWidgets import QMessageBox
from atelier.ui.i18n import t as tr
from atelier.app.window.image_convert import qimage_to_pil
from atelier.app.window.jobs import Bridge
from atelier.app.window.jobs import Job, PhaseAsk
from atelier.app.window.process_check import crashed_before
from pathlib import Path
import os
import time



# 処理を終えるとき、窓ごとの書き物の裏の糸（io）が並べた書き物を書き終えるまで待ってから終える。閉じずに捨てた窓
# （hide と deleteLater だけ）の糸が、処理の終わりにまだ QImage.save で絵を書いていると、PySide の後始末と重なって
# Segmentation fault で落ちた（tests/test_reveal_human が全部通ったあと。core の落ちた糸は QImageWriter::write）
_IO_LIVE = []   # (糸, 並び) の弱い参照の組
_IO_HOOKED = []  # 終わりの処理に入れたか（1 回だけ入れる）


def _drain_io_threads():
    for tref, qref in list(_IO_LIVE):
        thread, q = tref(), qref()
        if thread is None or q is None or not thread.is_alive():
            continue
        q.put(None)          # 並んだ書き物のあとに終わりの印を入れ、そこまで書かせる
        thread.join(30.0)    # 窓を閉じる前の待ち（wait_io）と同じ上限


def _drain_at_exit(thread, q):
    """io の糸を、処理の終わりに書き終えるまで待つ物に入れる。終わりの処理（atexit）は後に入れた物から先に動くので、
    PySide の後始末（PySide を読み込んだときに入る）より先に動く"""
    import atexit
    import weakref
    if not _IO_HOOKED:
        atexit.register(_drain_io_threads)
        _IO_HOOKED.append(True)
    _IO_LIVE[:] = [(t, r) for t, r in _IO_LIVE if t() is not None]
    _IO_LIVE.append((weakref.ref(thread), weakref.ref(q)))

class FilesMixin:
    """作業ファイルの開閉と保存、書き出し、自動保存、更新、続きからの再開（Window が継承する）"""

    def outpaint_canvas(self, left: int, top: int, right: int, bottom: int, background: bool = False):
        """絵の外へ広げる。広げた絵でキャンバスを置き換える（元に戻すで戻せる）。使えないときは理由を出して止めない"""
        from atelier.ai import finishers
        base = qimage_to_pil(self.canvas.flatten()).convert("RGB")
        known = (getattr(self, "edit_meta", None) or {}).get("prompt", "")
        last, words = self.last_text, self.studio.words

        def to_prompt():   # 言葉の模型に聞くので、裏の糸で呼ぶ（画面の糸で読むと数秒〜数十秒固まる）
            # 括弧が無いと「(known or 訳) if last else ""」と読まれ、開いて直す絵（頼みが無く、言葉だけ残る）で言葉を捨てた
            return known or (words.to_prompt(last) if last else "")
        painter, seed = getattr(self.studio, "painter", None), self.ai_panel.seed.value()
        if background:   # 描くのは模型なので裏の糸で回す（画面の糸で回すと描き終えるまで固まる）
            if self.busy("絵の外へ広げる"):
                return None
            if painter is None:
                self.notify("広げられませんでした", "info", "絵の模型がまだ読めていません。AI の欄で模型を選んでください")
                return None
            self.activity.begin("絵の外へ広げる", "広げる")
            path = self._finished_path("outpaint")
            meta = dict(getattr(self, "edit_meta", None) or {}, text=last, mode="広げる", grow=[left, top, right, bottom])

            def work(_step):
                prompt = to_prompt()
                self._avoid_in_english(self.task.status.emit)   # 広げる描き直しも禁止ワードを読む（言葉の模型を使うので裏の糸で）
                out = finishers.outpaint(base, left, top, right, bottom, painter=painter, prompt=prompt, seed=seed)
                return self._save_out(out, path, dict(meta, prompt=prompt)), prompt
            self._run_task(work, lambda got: (self._place_outpaint(got[0], got[1], left, top, right, bottom, path),
                                              self._end("絵の外へ広げました")))
            return None
        prompt = to_prompt()
        self._avoid_in_english(self.say)
        try:
            out = finishers.outpaint(base, left, top, right, bottom, painter=painter, prompt=prompt, seed=seed)
        except finishers.Unavailable as e:
            self.notify("広げられませんでした", "info", str(e))
            return None
        except Exception as e:  # 道具の中の失敗も、止めずに理由を出す
            from atelier.ai.engine import explain
            self.notify("広げられませんでした", "error", explain(e))
            return None
        return self._place_outpaint(out, prompt, left, top, right, bottom)

    def _place_outpaint(self, out, prompt, left, top, right, bottom, path: Path | None = None):
        if path is None:
            path = self._finished_path("outpaint")
            self._save_out(out, path, dict(getattr(self, "edit_meta", None) or {}, text=self.last_text, prompt=prompt,
                                           mode="広げる", grow=[left, top, right, bottom]))
        self.put_result(str(path), "広げた絵", replace=True)
        self.notify("絵の外へ広げました", "ok", "元の絵の画素はそのままです。広げた所を見て、使うか元に戻すかを決めてください")
        return path

    def merge_and_overwrite(self):
        """見えているレイヤーを結合し、開いた元の画像に上書きで保存する。上書きの前に元の画像の控えを取る"""
        import shutil
        import time
        from atelier.files.paths import HOME
        src = getattr(self, "source_path", None)
        if not src or not Path(src).is_file():
            self.notify("上書きする元の画像がありません", "info", "画像を開いてから使います。作業ファイルは「保存」で保存します")
            return
        from atelier.ui import confirm
        if confirm.ask(self, "overwrite", "元の画像に上書き", f"見えているレイヤーを結合して、\n{src}\nに上書きします。\n"
                       "元の画像の控えをアプリのデータの backup に残します。", [("yes", "上書きする")]) != "yes":
            return
        backup = HOME / "backup" / f"{Path(src).stem}-{time.strftime('%Y%m%d-%H%M%S')}{Path(src).suffix}"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, backup)
        self.canvas.merge_visible(Path(src).stem)
        if not self.canvas.flatten().save(src):
            self.notify("上書きできませんでした", "error", f"控えは {backup} にあります")
            return
        self.dirty = False
        self.statusBar().showMessage(f"上書きしました。元の画像の控え: {backup}", 8000)

    def open_path(self, path: str, restore: bool = False):
        from atelier.files import project_file as project
        if not Path(path).is_file():   # 消した・動かした絵。黙って白いキャンバスにしない
            self.notify("開けませんでした", "error", f"ファイルが見つかりません（{path}）")
            return
        is_project = path.lower().endswith(project.READABLE)   # 前の形（CharacterDesigner の作業ファイル）も開ける
        from atelier.paint.canvas import preload
        if not is_project and not preload(path):
            # 壊れた絵・大きすぎる絵（Qt の読み込みの上限）は、今の絵と作業の状態に触る前に止める。
            # 前は 0×0 のキャンバスで置き換え、元に戻すの履歴も作業の置き場も外したので、前の絵に戻れなかった
            self.notify("開けませんでした", "error", f"絵を読めません。ファイルが壊れているか、大きすぎる絵です（{path}）")
            return
        self.work_save()
        # 開くたびに番号を進める。読込の遅い作業ファイルは、終わったときに番号が替わっていれば置かない
        # （後から開いた画像・新規キャンバスを、古い読込の結果と保存先で置き換えていた。#505）
        turn = self._open_turn = getattr(self, "_open_turn", 0) + 1

        def switch():
            # 開けたときだけ、編集と保存の対象をこの絵に替える。作業ファイルは読み終えてから替える
            # （前は読む前に外したので、読めなかったとき画面に残った前の絵が絵ごとの作業の置き場から外れ、描き足した線が残らなかった）
            self.inspect_prompt = ""   # 開いた絵は描いた言葉が分からない。前の絵の言葉で頼んだ物を検品しない
            self.work_key = None   # 作業ファイル・手元の絵は、そのファイルに保存する（絵ごとの作業の置き場は使わない）
            self._fix_from = None if is_project else path   # 記録の無い絵は、直すときに絵からタグを読む
        if is_project:
            # 読んで PNG を戻すのは裏の糸。置くのは画面の糸（レイヤーが多いと 0.1 秒を超えた）
            def done(got):
                if getattr(self, "_open_turn", 0) != turn:
                    return   # 読込の間に別の絵を開いた・新規にした。後の操作を残す
                if isinstance(got, BaseException):
                    self.notify("開けませんでした", "error", str(got))
                    return
                switch()
                project.apply(self.canvas, got)
                # この作業ファイルを開いた後は、以前の画像を上書きする対象にしない。
                # apply が積んだ元に戻すの記録には、以前の画像と保存先が残る。
                self.source_path = None
                # 自動保存から戻したときは、自動保存の場所に上書き保存しない
                own = path.lower().endswith(project.SUFFIX)   # 前の形のファイルには上書きしない（保存のときに置き場を聞く）
                self.project_path, self.dirty = (None, True) if restore else (path if own else None, False)
            self.run_io(lambda: project.read(path), done, "読み込み")
            return
        else:
            switch()
            self.canvas.show_image(path)
            self.project_path = None
            self.source_path = str(path)
        self.dirty = False

    def _files_now(self) -> tuple:
        """保存先（作業ファイルと開いた画像の道）。絵が丸ごと替わる 1 手に積む（Canvas.file_state）"""
        return getattr(self, "project_path", None), getattr(self, "source_path", None)

    def _files_back(self, files: tuple):
        """元に戻す・やり直すで替わった絵の保存先に戻す。開いた作業ファイルを保存先に残すと、
        前の絵に戻してから保存したとき、開いた作業ファイルを前の絵で確かめも無く上書きした"""
        self.project_path, self.source_path = files

    def new_blank(self, w: int = 1200, h: int = 1600):
        """白い新しいキャンバスにする。前は積み重ねごと消していたので、描いた絵が元に戻すで戻らなかった
        （説明には「戻せます」と書いてあった）。前の絵を 1 手として積み、作業ファイルの道も外す
        （外さないと、続けて保存したとき前の作業ファイルを白い絵で上書きした）"""
        from PySide6.QtGui import QColor
        from atelier.paint.canvas import Layer, blank
        self.work_save()   # 前の絵の作業（描いた線・レイヤー・赤ペンの印）を残してから替える（open_path と同じ）
        self._open_turn = getattr(self, "_open_turn", 0) + 1   # 読込中の作業ファイルを、終わっても置かない（#505）
        c = self.canvas
        if not c.layers:
            self.work_key = None
            c.new_canvas(w, h)
        else:
            # 消す前の印と保存先も積み、元に戻すで前の絵へ戻ったらその印と保存先に戻す（show_image と同じ）。
            # 鍵を外す前に積む。外してから積むと 1 手の鍵が None になり、前の絵へ戻っても鍵が戻らず、戻った絵に描いた線が絵ごとの作業に残らなかった
            c.snapshot_all(whole=True)
            self.work_key = None   # 白いキャンバスは絵ごとの作業の置き場を使わない。使うと前の絵の作業のファイルに白いキャンバスを書き、出し直すとそれが出た
            c._clear_marks()   # replace_with_image と同じく、前の絵の赤ペンの枠を残さない
            c.layers = [Layer("背景", blank(w, h, QColor("white"))), Layer("レイヤー 1", blank(w, h))]
            c.current = 1
            c.sym_center = None
            c.set_selection(None)
            c.rebuild()
            c.fit()
        self.project_path, self.source_path = None, None
        self.statusBar().showMessage("新しいキャンバスにしました（元に戻すで前の絵に戻せます）", 4000)

    def blank_for_new_drawing(self, size: tuple | None = None):
        """「新規」で描く仕事を始めるとき、キャンバスを描く大きさ（size。無ければ大きさの欄の値）の白紙にする
        （new_blank と同じ 1 手で、元に戻すで前の絵・印・保存先に戻る）。
        前は前の絵を残したまま描き始め、途中の絵（重ね絵・Pro モードの筆）が前の絵の上に重なって、上書きしているように見えた。
        結果を別ファイルで開く設定と、表示する絵を固定しているときは、新しい絵がキャンバスに来ないので白紙にしない"""
        self._reveal_end()   # 前の回の筆と重ね絵を外す（残すと、筆の出発点が前の絵になる）
        if self.settings.get("result_place") == "別ファイル" or self.pin_action.isChecked():
            self._blank_turn = None
            return
        if self._blank_untouched():
            return   # この前の回が作った白紙のまま（案のやり直しなど）。白紙の 1 手を積み増さない
        had = bool(self.canvas.layers)
        w, h = size or self.size_pick.currentData()
        self.new_blank(w, h)
        c = self.canvas
        self._blank_turn = (c.undo_stack[-1], self._layer_keys()) if had and c.undo_stack else None

    def _layer_keys(self) -> list:
        return [(id(layer), layer.image.cacheKey()) for layer in self.canvas.layers]

    def _blank_untouched(self) -> bool:
        """描く仕事が作った白紙が、そのまま（利用者が描いていない・何も置いていない）か"""
        turn = getattr(self, "_blank_turn", None)
        c = self.canvas
        return turn is not None and bool(c.undo_stack) and c.undo_stack[-1] is turn[0] and not c.redo_stack \
            and self._layer_keys() == turn[1]

    def back_from_blank(self) -> bool:
        """描く仕事が絵を 1 枚も置かずに終わった（落ちた・止めた）。白紙がそのままなら、白紙にした 1 手を戻して前の絵・印・保存先に戻す
        （描けなかったのに前の絵が消えたように見せない）。利用者が白紙に描いていれば戻さない（前の絵は元に戻すで戻れる）。
        案を選ぶ窓に描けた案が残っていれば戻さない（まだ採用できる）。戻したら True"""
        box = getattr(self, "_pick_box", None)
        if box is not None and box.ready():
            return False
        back = self._blank_untouched()
        self._blank_turn = None
        if not back:
            return False
        c = self.canvas
        entry = c.undo_stack.pop()
        c.undo_names.pop()
        c._apply(entry, [])   # やり直すには積まない（描けなかった白紙へ進む手は要らない）
        c.fit()
        c.history_changed.emit()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        return True

    def save_project(self, ask: bool = False, wait: bool = False) -> bool:
        """作業ファイル（レイヤー・赤ペンの印ごと）に保存する。初めてか ask なら置き場を聞く。
        書くのは裏の糸（PNG に縮めるのに 1 枚 0.1〜0.3 秒かかり、その間描けなかった）。wait なら書き終えるまで待つ
        （閉じる前・拡大の前など、保存できたかで次を決めるとき）。書き始めたか書けたら True"""
        from atelier.files import project_file as project
        path = getattr(self, "project_path", None)
        if ask or not path:
            if self.tour_first("project", lambda: self.save_project(ask)):
                return False
            path, _ = QFileDialog.getSaveFileName(self, tr("作業ファイルを保存"), "drawing" + project.SUFFIX,
                                                  f"作業ファイル (*{project.SUFFIX})")
            if not path:
                return False
            if not path.endswith(project.SUFFIX):
                path += project.SUFFIX
        snap = project.snapshot(self.canvas)
        if wait:
            # 裏の列に並べて、書き終えるまで待つ。列を通さずに書くと、先に押した保存がまだ列に残っていて、
            # あとからその古い中身で上書きしていた（後から押した保存が負けた）
            import threading
            got, ended = {}, threading.Event()

            def work():
                try:
                    project.write(snap, path)
                except BaseException as e:   # noqa: BLE001  画面の糸で知らせる
                    got["err"] = e
                finally:
                    ended.set()
            self.run_io(work, lambda _v: None, "保存")
            ended.wait()
            if "err" in got:
                e = got["err"]
                self.notify("保存できませんでした", "error", f"{e}\n保存先に書き込めるか、ディスクに空きがあるかを確かめてください")
                return False
            self.project_path, self.dirty = path, False
            self.statusBar().showMessage("保存しました", 3000)   # 「保存しています…」を残すと、終わったのか分からなかった
            self.notify("保存しました", "ok", Path(path).name)
            return True
        self.project_path, self.dirty = path, False
        self.statusBar().showMessage("保存しています…")

        def done(err):
            if isinstance(err, BaseException):
                self.dirty = True
                self.notify("保存できませんでした", "error", f"{err}\n保存先に書き込めるか、ディスクに空きがあるかを確かめてください")
                return
            self.statusBar().showMessage("保存しました", 3000)   # 「保存しています…」を残すと、終わったのか分からなかった
            self.notify("保存しました", "ok", Path(path).name)
        self.run_io(lambda: project.write(snap, path), done, "保存")
        return True

    def run_io(self, work, done, name: str = "保存・読み込み"):
        """保存・読み込みなどの書き物を裏の糸で回す。同じ置き場に重ねて書かないよう、1 本の列に並べて順に書く"""
        if getattr(self, "_io_closed", False):
            # 閉じたあとに呼ばれた書き物（閉じる途中の作業の保持など）は、糸を作り直さずにその場で書く（糸が窓ごとに残らないように）
            try:
                work()
            except Exception:   # noqa: BLE001  閉じたあとは知らせる先が無い
                pass
            return
        import queue
        import threading
        if getattr(self, "_io_queue", None) is None:
            self._io_queue = queue.Queue()

            import weakref
            ref = weakref.ref(self)

            # 裏の糸は窓を弱くだけ持つ。強く持つと、閉じた窓が消えずに残り（窓を開くたびに 1 本ずつ増えた）、
            # 消えた窓へ答えを返そうとしてアプリごと落ちた。閉じたら None を入れて糸を終える
            def loop(q):
                while True:
                    item = q.get()
                    if item is None:
                        q.task_done()
                        return
                    fn, key = item
                    try:
                        v = fn()
                    except BaseException as e:   # noqa: BLE001  裏で落ちても画面の糸に必ず返す
                        v = e
                    fn = item = None   # 次を待つ間、終わった仕事を持ち続けない
                    w = ref()
                    if w is not None and not getattr(w, "_io_closed", False):
                        try:
                            w._bg_emit(key, v)
                        except RuntimeError:   # 窓の C++ の側がもう消えている
                            pass
                    w = None
                    q.task_done()
            thread = threading.Thread(target=loop, args=(self._io_queue,), name="io", daemon=True)
            _drain_at_exit(thread, self._io_queue)
            thread.start()
        self._io_queue.put((work, self._bg_register(done, name)))

    def _bg_done(self, got):
        """裏の糸の答えを画面の糸で受ける。done が落ちても数は戻す（数が残ると、試験と閉じる前の待ちが終わらない）"""
        key, v = got
        done = self._waiting.pop(key, None)
        self.bg_pending -= 1
        self.activity.bg_end(key)
        if done is not None:
            done(v)

    def wait_io(self, sec: float = 30.0):
        """裏で書いている物を書き終えるまで待つ（閉じる前に、途中のファイルを残さない）"""
        q = getattr(self, "_io_queue", None)
        end = time.time() + sec
        while q is not None and q.unfinished_tasks and time.time() < end:
            time.sleep(0.01)

    def export_psd(self):
        from atelier.files import project_file as project
        dst, _ = QFileDialog.getSaveFileName(self, tr("PSD で書き出す"), "drawing.psd", "PSD (*.psd)")
        if not dst:
            return
        snap, n = project.psd_snapshot(self.canvas), len(self.canvas.layers)
        self.statusBar().showMessage("PSD を書き出しています…")
        self.run_io(lambda: project.write_psd(snap, dst),
                    lambda err: self.notify("書き出せませんでした", "error", f"{err}\n書き出す先に書き込めるかを確かめてください") if isinstance(err, BaseException)
                    else self.notify("書き出しました", "ok", f"{Path(dst).name}（レイヤー {n} 枚）"))

    def autosave(self):
        """変わっていれば、決まった置き場に作業ファイルを書く。落ちたときに次の起動で戻せるように"""
        from atelier.files import project_file as project
        if not getattr(self, "dirty", False) or not self.canvas.layers:
            return
        if getattr(self, "_autosaving", False):
            return   # 前の自動保存がまだ書き終わっていない
        path = project.autosave_path()
        snap = project.snapshot(self.canvas)   # 写すのは画面の糸、書くのは裏の糸（前は 2 分ごとに 1 秒近く固まった）
        self._autosaving = True

        def work():
            path.parent.mkdir(parents=True, exist_ok=True)
            project.write(snap, path)

        def done(err):
            self._autosaving = False
            if not isinstance(err, BaseException):   # 自動保存が書けなくても、描く邪魔はしない
                self.autosaved = True
        self.run_io(work, done)

    def check_update(self, manual: bool = False):
        """新しい版があるかを裏で確かめる。自分で頼んだとき以外は 1 日に 1 回だけ"""
        import datetime
        import threading
        from atelier.app import updater
        today = datetime.date.today().isoformat()
        if not manual and self.layout_store.value("update_checked", "") == today:
            return
        self.update_bridge = Bridge()
        self.update_bridge.got.connect(lambda info: self._update_found(info, manual))

        def run():
            try:
                info = updater.check(quiet=False)
            except Exception as e:   # noqa: BLE001  確かめられなかったことを画面の糸に返す
                info = {"error": str(e) or type(e).__name__}
            self.update_bridge.got.emit(info)
        threading.Thread(target=run, daemon=True).start()

    def _update_found(self, info, manual: bool):
        from atelier.app import updater
        if info and info.get("error"):
            if manual:   # 自分で押したときだけ知らせる（起動時の確かめは黙る）
                self.notify("更新を確かめられませんでした", "error", "ネットに届きませんでした: " + info["error"][:120])
            return
        import datetime
        self.layout_store.setValue("update_checked", datetime.date.today().isoformat())   # 確かめられた日だけ。届かなかった日は次の起動で確かめ直す
        if not info:
            if manual:
                self.notify("今の版が最新です", "ok", f"版 {updater.current()}")
            return
        self.update_info = info
        self.notify(f"新しい版 {info['version']} があります", "info", "押すと取って、入れるかを聞きます",
                    on_click=self.get_update)

    def get_update(self):
        """新しい Setup.exe を取り、入れるかを聞く。入れるときはアプリを閉じてから Setup.exe を開く"""
        from atelier.app import updater
        info = getattr(self, "update_info", None)
        if not info or not info.get("setup"):
            self.notify("取れる Setup.exe がありません", "info", info.get("page", "") if info else "")
            return
        if self.thread:
            return
        self.activity.begin(f"版 {info['version']} を取る", "更新")
        self._run_task(lambda on_step: str(updater.download(info["setup"], lambda got, total: on_step(got >> 20, total >> 20))),
                       self._update_ready)

    def _update_ready(self, path: str):
        import os
        import subprocess
        import sys as _sys
        self.activity.end("取りました", None, record=False)
        self._end("取りました")
        box = QMessageBox(QMessageBox.Question, "更新を入れる",
                          "新しい版を取りました。アプリを閉じて入れますか。描いている絵は先に保存します。", parent=self)
        go = box.addButton("閉じて入れる", QMessageBox.AcceptRole)
        box.addButton("あとで", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not go:
            self.notify("あとで入れられます", "info", path)
            return
        if getattr(self, "dirty", False) and not self.save_project(wait=True):
            return
        if _sys.platform == "win32":
            os.startfile(path)   # noqa: S606  利用者が「閉じて入れる」を選んだときだけ開く
        else:
            subprocess.Popen([path])
        self.dirty = False
        self.close()

    def offer_paused(self, *, key: str | None = None, quiet: bool = False, open_panel: bool = True) -> bool:
        """一時停止して残した件（atelier/files/pause_keep.py）があれば、進みの欄に「再開」を出す。起動したときの「続きから」もここ。
        open_panel を外すと、利用者が閉じた欄を開かない（「止める」のあと。止めるたびに開いて邪魔をした）"""
        from atelier.files import pause_keep as pausekeep
        if key is not None:
            record = pausekeep.info(key)
            if (not record or record.get("kind") != "phases" or not record.get("has_state")
                    or not (pausekeep.root() / f"{key}.pickle").is_file()):
                return False
            got = [record] + [r for r in pausekeep.listing() if r["key"] != key]
        else:
            # 描いている途中で止めた件を先に出す。利用者が未完成にした絵（image）は後ろに回し、止めた描画の再開を隠さない
            got = sorted(pausekeep.listing(), key=lambda r: r.get("kind") == "image")
        if not got:
            self.activity.offer_resume(None)
            return False
        if not quiet:
            self.activity.picked_key = None   # 「続きから始められます」と知らせる絵と、「再開」で始まる絵をそろえる
        more = f"（ほかに {len(got) - 1} 件。左の一覧から選べます）" if len(got) > 1 else ""
        self.activity.offer_resume(f"続きから: {got[0]['label']}{more}　{got[0]['at']}", lambda: self._resume_picked(got[0]["key"]),
                                   [(f"{r['label']}　{r['at']}", lambda k=r["key"]: self._resume_picked(k), r["key"]) for r in got])
        dock = self.findChild(QDockWidget, "progress")
        if open_panel and dock is not None and dock.isHidden():
            dock.show()   # 利用者が閉じていた欄でも、残した件があることに気づけるように出す
        if not quiet:
            self.notify("続きから始められます", "info", got[0]["label"] + "。進み具合の欄の「再開」で続けます")
        return True

    def _resume_picked(self, k: str):
        """「再開」で選んだ件を始める。始められなかったら、その件は残して後ろに回し、「再開」を出し直す
        （押したボタンは隠れるので、出し直さないとほかの件にも届かない）"""
        from atelier.files import pause_keep as pausekeep
        waiting = self.thread is not None   # 描いている間に押した。その件が進めないのではないので、順は変えない
        if not waiting:
            self.activity.picked_key = None   # 描いている間に断ったときだけ、選んだ絵を覚えておく
        if not self.resume_paused(k):
            if not waiting:
                pausekeep.put_last(k)
            self.offer_paused(quiet=True)

    def _offer_after_resume(self, held: str | None = None, quiet: bool = True):
        """再開した回が終わったあとの「再開」。検品で保留になった件 held と、続きを残し直せずに終わった件は後ろに回し、
        まだ描いていない枚などのほかの件を先に出す。描き進んでからまた止まった件は、先頭のまま続けられる"""
        from atelier.files import pause_keep as pausekeep
        k, at = getattr(self, "_resumed", None) or (None, None)
        self._resumed = None
        if held:
            pausekeep.put_last(held)
        elif k and at is not None and pausekeep.saved_at(k) == at:
            pausekeep.put_last(k)
        self.offer_paused(quiet=quiet)

    def _offer_after_halt(self, job):
        """止めた回のあとの「再開」。始めたときに隠したボタンを、残っている記録があれば出し直す。止めた回で保留になった枚があるときも出す。
        ここでは描き始めない。順も変えない: 記録は新しい順に並び、残りの枚の記録は保留の記録のあとに書き直してある（Job.received）ので、
        まだ描いていない枚、今の保留、前からある別の件、の順になる"""
        self._resumed = None
        if getattr(job, "held", None) or self.activity.resume_tool.isHidden():
            self.offer_paused(quiet=True, open_panel=False)

    def resume_paused(self, k: str) -> bool:
        """残した件を続きから始める。工程に分けて描く回は、同じ頼み・種・模型で呼び直すと phases.py が残した工程から続ける"""
        from atelier.files import pause_keep as pausekeep
        rec = pausekeep.info(k)
        if rec is None or self.busy("再開"):
            return False
        job, kind = rec.get("job") or {}, rec.get("kind")
        if kind == "image":
            # 利用者が未完成にした絵。開いて続きから描けるようにする。完成にするまで一覧に残す
            path = str(job.get("path") or "")
            if not Path(path).is_file():
                self.notify("開けませんでした", "error", f"未完成にした絵が見つかりません（{path}）")
                return False
            self.open_library_work(path)
            self.say(f"続きから描けます: {rec['label']}。描き終えたら、ライブラリーの右クリックで「完成にする」を選びます")
            self.offer_paused(quiet=True)
            return True
        if kind == "batch":
            # 記録はここで消さない。始められなかったときに、残りの続きまで無くなる。始めた回の終わりが消すか書き直す
            return self.batch_draw(jobs=job["jobs"], start=int(job.get("start", 0)), prior=job, pause_key=k)
        if kind == "fetch":
            from atelier.files.fetch_file import fetch_resumable
            self.activity.begin(rec["label"], "取得")
            self._run_task(lambda _s: fetch_resumable(job["url"], Path(job["dest"]), int(job.get("total") or 0),
                                                      note=self.task.status.emit),
                           lambda _p: (self.notify("取り終えました", "ok", Path(job["dest"]).name), self._end("取り終えました")))
            return True
        if kind == "draw":
            self._apply_way()
            if getattr(self.studio, "way", None) == "plus":
                # Plus は途中からの再開を受け付けない（engine の _draw）。始めてから断られると記録だけが消えたので、
                # 始める前に知らせて、記録は残す
                self.notify("Plus では再開できません", "warn",
                            f"{rec['label']}。記録は残しています。描き方を Pro か AI にすると、続きから描けます")
                return False
        live_resume = kind == "phases" and self._pro_paused_live(k)
        keep_current = self.settings.get("result_place") == "別ファイル" or self.pin_action.isChecked()
        checkpoint = None
        if kind == "phases" and not live_resume:
            saved = pausekeep.state(k)
            if not isinstance(saved,dict) or not isinstance(saved.get("st"),dict) or "plan" not in saved:
                self.say("再開用の工程が読めないため、今の絵をそのまま残しました")
                return False
            checkpoint = self._pro_resume_checkpoint(saved, getattr(self.studio,"phase_answer",None))
            if checkpoint is None and saved.get("asked"):
                self.say("修正前の画像を確認できないため、今の絵をそのまま残しました")
                return False
        given = {}
        if kind == "draw" and job.get("given"):
            given = pausekeep.state(k)
            if not isinstance(given, dict) or not all(given.get(name) is not None for name in job["given"]):
                self.notify("再開できません", "warn", f"{rec['label']}。元にするラフか参考画像の控えが読めません。記録は残しています")
                return False
            given = {**given, "strength": job.get("strength", 0.6), "ref_scale": job.get("ref_scale", 0.6)}
        if live_resume:
            self._pro_undone_back(k)
        self.say(f"続きから始めます: {rec['label']}")
        self.activity.begin(job.get("text", ""), "再開")
        self.activity.quiet = kind == "phases"   # 再開した Pro の回も、確かめは進み具合の欄に出さない
        self.button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self._dismiss_pick()   # 案を選ぶ窓が開いたままなら片付ける（続きの絵を案として受け取らない）
        size = tuple(job["size"]) if job.get("size") else self.size_pick.currentData()
        if live_resume or checkpoint is not None or (kind=="phases" and keep_current):
            self._reveal_end()
            self._blank_turn = None
        else:
            self.blank_for_new_drawing(size)
        self.batch, self.batch_items = [], []
        self.job_kind = "draw"
        self.job_studio = self.studio
        if live_resume:
            self._pro_paused_more(k)
        self._pro_reset()
        if live_resume:
            self._pro_resume(k)
        elif checkpoint is not None and not keep_current:
            self._pro_restore_snapshot(checkpoint, self._pro_color_stages(saved, checkpoint))
        self.thread = QThread()
        self.job = Job(self.studio, job.get("text", ""), job.get("seeds") or [0], style=job.get("style", ""),
                       meta=job.get("meta") or {}, size=size, **given,
                       resume=True, phase_resume=k if kind == "phases" else None)
        if kind == "draw":
            self.job.resume_key = k   # 1 回で描く回の記録は、描き終えてから消す（受け付けられずに落ちたら残る）
        self.job.record_by_window = True
        self._resumed = (k, pausekeep.saved_at(k))
        self.job.phase_document_epoch = self.canvas.document_epoch
        if kind == "phases" and self.settings.get("phase_confirm"):
            self.job.phase_confirm = PhaseAsk(self, self.job)
        self._worker = self.job
        self.job.moveToThread(self.thread)
        self.thread.started.connect(self.job.run)
        self.job.status.connect(self.on_status)
        self.job.connect_preview(self)
        self.job.base_thumb.connect(self._stash_base)
        self._record_job(self.job)
        self.job.one.connect(self.on_one)
        self.job.done.connect(self.finish)
        self.job.failed.connect(self.fail)
        self.gc_guard()
        self.thread.start()
        return True

    def offer_restore(self):
        """前に閉じずに終わっていて、自動保存が残っていれば、戻すかを聞く（自動保存は消さない）"""
        from atelier.files import project_file as project
        crashed = crashed_before(self.layout_store)
        self.layout_store.setValue("running", os.getpid())
        path = project.autosave_path()
        if not crashed or not path.exists():
            return False
        box = QMessageBox(QMessageBox.Question, "前の絵を戻す",
                          "前回は正しく閉じられませんでした。自動保存した絵を開きますか。", parent=self)
        yes = box.addButton("開く", QMessageBox.AcceptRole)
        box.addButton("開かない", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is yes:
            self.open_path(str(path), restore=True)
            return True
        return False

    def save_as(self) -> bool:
        """保存できたら True"""
        if not self.canvas.layers:
            return False
        if self.tour_first("save", self.save_as):
            return False
        dst, _ = QFileDialog.getSaveFileName(self, tr("名前を付けて保存"), "drawing.png", "PNG (*.png)")
        if not dst:
            return False
        ok = self.canvas.flatten().save(dst)
        self.notify("保存しました" if ok else "保存できませんでした", "ok" if ok else "error", Path(dst).name)
        return bool(ok)
