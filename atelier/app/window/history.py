"""履歴の欄、作業の記録、タイムラプス、3D"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtCore import QTimer
from atelier.ui.i18n import t as tr
from atelier.app.window.image_convert import qimage_to_pil
from atelier.app.window.widgets import exec_once
from pathlib import Path


class HistoryMixin:
    """履歴の欄、作業の記録、タイムラプス、3D（Window が継承する）"""

    def _history_menu(self, pos, run: bool = True):
        from PySide6.QtWidgets import QMenu
        it = self.history.itemAt(pos)
        path = it.data(Qt.UserRole) if it else None
        if not path:   # 絵の無い所でも、使えるメニューを出す
            m = self.area_menu("history")
            if not run:
                return m
            exec_once(m, self.history.mapToGlobal(pos))
            return None
        m = QMenu(self)
        m.addAction("この絵を出す", lambda: self.show_history_image(path))
        m.addAction("この絵を出して固定する", lambda: (self.show_history_image(path), self.pin_action.setChecked(True)))
        if self.pin_action.isChecked():
            m.addAction("固定を外す（最新の絵を出す）", lambda: self.pin_action.setChecked(False))
        m.addAction("今の絵に重ねる", lambda: self.layer_from_file(path, "AI の絵"))
        m.addAction("編集する（囲んで直す）", lambda: self.edit_image(path))
        m.addSeparator()
        m.addAction("この設定で描き直す", lambda: self.redo_from(path))
        m.addAction("頼みの言葉を書く欄に入れる", lambda: self._prompt_from(path))
        from atelier.ai.finishers import embedded
        from atelier.files.library import plus_defects
        if plus_defects(embedded(path)):
            m.addAction("保存した場所を開く", lambda: self.open_folder(path))
            m.addAction("消す（ごみ箱へ）…", lambda: self.delete_images([path]))
            if not run:
                return m
            exec_once(m, self.history.mapToGlobal(pos))
            return None
        m.addAction("頼みの言葉を描くワードに登録する", lambda: self._prompt_from(path, pin=True))
        from atelier.ai import own_style as ownstyle
        m.addAction("★ お気に入りを外す" if ownstyle.is_favorite(path) else "★ お気に入りにする",
                    lambda: (ownstyle.toggle(path), self.library_panel.relabel([path])))
        m.addAction("学習用に集める", self.collect_favorites)
        # 判定（良い・悪い・直した）は学びの記録に付ける（atelier/words/learning.py）。検品より弱く数え、「良い」はタグを強めない
        from atelier.words import learning as wordlearn
        judge = QMenu("判定", m)   # 親をはっきり持たせる（文字だけで足すと、返したメニューから引いたときに消えていた）
        m.addMenu(judge)
        judge.setToolTipsVisible(True)
        now = wordlearn.verdict_of(path)
        for key, label in list(wordlearn.VERDICTS.items()) + [("", "判定を消す")]:
            act = judge.addAction(("● " if key and key == now else "") + label, lambda k=key: self.judge(path, k))
            act.setToolTip("この絵の判定を学びの記録に付けます。次から描くときの通りやすさに弱く数えます")
        m.addSeparator()
        m.addAction("絵をコピー", lambda: self.copy_image(path))
        m.addAction("保存した場所を開く", lambda: self.open_folder(path))
        m.addAction("3D に進む…", lambda: self.open_3d(path)).setToolTip("この絵から骨付きの 3D キャラ（VRM・glTF）や板の模型を作る")
        m.addAction("動画用に書き出す…", lambda: self.export_movie_keyframes(path)).setToolTip("工程の絵をキーフレーム一式に書き出し、MovieMaker で描く過程の動画にする")
        m.addAction("GIFで書き出す…", lambda: self.export_gif_animation(path)).setToolTip("描く過程をアニメーション GIF に書き出す（工程の絵を筆の運びでつないだ再構成）")
        from atelier.ui import share
        sns = m.addMenu("SNS に送る")
        for name in share.SERVICES:
            act = sns.addAction(f"{name} に送る", lambda n=name: share.post(self, n, path, self._prompt_text(path)))
            act.setEnabled(share.enabled(self.settings, name))
        if not any(share.enabled(self.settings, n) for n in share.SERVICES):
            sns.setToolTip("設定の「SNS 連携」で選ぶと使えます")
            sns.setEnabled(False)
        m.addSeparator()
        m.addAction("消す（ごみ箱へ）…", lambda: self.delete_images([path]))
        self.common_menu(m.addMenu("そのほか"))
        if not run:
            return m
        exec_once(m, self.history.mapToGlobal(pos))

    ENTRY_TIP = "描いてほしい絵を日本語か英語で書き、Enter か「描く」で描きます（Shift+Enter で改行）"

    def _words_changed(self):
        """単語のお気に入り・読めなかった語の直しのあと。目安と段を作り直す"""
        self.word_row.reload()
        self.ai_panel.update_preview()
        self._entry_tip()

    def open_word_dict(self):
        """設定 → 単語辞書…（描くワードの段の「辞書…」と同じ窓）"""
        return self.word_row.open_dialog()

    def _entry_tip(self):
        """書く欄のツールチップ。使い方に、模型に渡る言葉の目安と、前に絵の模型に渡した言葉を足す"""
        if hasattr(self, "lost_row"):   # 読めなかった語は、カーソルを合わせなくても見える段に出す（黙って落とさない）
            from atelier.ai.engine import has_japanese
            from atelier.words.japanese_terms import leftover
            text = self.entry.text().strip()
            self.lost_row.update_words(leftover(text) if text and has_japanese(text) else [])
        lines = [self.ENTRY_TIP]
        guess = self.ai_panel.preview.text().strip()
        if guess:
            lines += ["", guess]
        from atelier.files import sent
        real = sent.tooltip_lines()
        if real:   # 長さの切り詰めと打ち消しを含めた、模型が本当に受け取った文
            lines += [""] + real
        last = getattr(self, "last_model_prompt", "")
        # 記録は工程ごとの共有の帳面なので、前の仕事の行だけが残り、今の絵の言葉が無いことがある（記録しない描き手、別の窓）。
        # そのときも今の絵に渡した言葉を必ず出す
        if last and not any(last in e["prompt"] for e in sent.last(3)):
            lines += ["", "前に絵の模型に渡した言葉: " + last]
        # 長い英語の言葉で横に広がり画面からはみ出さないよう、折り返す形（リッチテキスト）で出す
        import html
        self.entry.setToolTip("<qt>" + "<br>".join(html.escape(t) for t in lines) + "</qt>")
        chat_in = getattr(getattr(self, "chat", None), "input", None)
        if chat_in is not None:   # チャットの欄にも、模型に本当に渡した言葉を出す
            chat_lines = ["AI に話しかける欄です。描く・直す・加工する・設定を変える、を頼めます"] + ([""] + real if real else [])
            chat_in.setToolTip("<qt>" + "<br>".join(html.escape(t) for t in chat_lines) + "</qt>")

    def show_history_image(self, path: str):
        """履歴で選んだ絵をキャンバスに出す。出した絵は「固定」すると、新しく描いても入れ替わらない。
        前の絵の作業（レイヤー・赤ペンの印・表示）を残してから移り、この絵の作業が残っていれば元のとおりに戻す"""
        if not Path(path).is_file():
            self.notify("絵を出せません", "error", f"{path}（消したか、動かした絵です）")
            return
        self.work_save()
        try:
            restored = self.work_open(path)
        except ValueError as e:
            # 作業を読めない絵は出さない。絵だけを出すと、次に絵を替えるときの保存が作業のファイルを消すか透明なレイヤーで上書きする
            self.notify("絵を出せません", "error", f"{e}。この絵の作業（レイヤー・赤ペンの印）のファイルは書き換えずに残しています")
            return
        if restored:
            self._record()
            return
        try:
            self.canvas.replace_with_image(path, "AI の絵")
        except ValueError as e:
            self.notify("絵を出せません", "error", f"{e}（消したか、動かした絵です）")
            return
        self.canvas.redpen.clear()   # 赤ペンの印は前の絵の物（その絵の作業に残してある）
        self.canvas.redpen.undone.clear()
        self.work_opened(path)
        self.project_path = None   # 出した履歴の絵は作業ファイルではない（work_open と同じ。残すと保存で作業ファイルを上書きした）
        self.source_path = None    # 前に開いた画像を、この履歴の絵で上書きしない。
        self._record()

    # ---- 絵ごとの作業を残す・戻す（atelier/files/work_keep.py） ----
    @property
    def work_key(self):
        """今の絵の作業を残す置き場の鍵。キャンバスが持ち、絵が丸ごと替わる 1 手と一緒に元に戻す・やり直す（Canvas.work_key）"""
        return getattr(self.canvas, "work_key", None)

    @work_key.setter
    def work_key(self, key):
        self.canvas.work_key = key

    def work_save(self, wait: bool = False):
        """今の絵の作業を残す。絵を替える前と閉じる前に呼ぶ。隠した赤ペンの直しのレイヤーも、元に戻した直しのやり直すの記録も、
        そのまま残す（隠すのは利用者が見比べるための操作で、消すのは利用者がレイヤーの欄で消したときだけ。
        前はここで黙って捨て、移って戻ると直しが無くなっていた）。
        書くのは裏の糸（wait なら書き終えるまで待つ）。アプリを開いている間は元に戻すの記録も覚える"""
        from atelier.files import work_keep as workkeep
        key = getattr(self, "work_key", None)
        if not key or not self.canvas.layers:
            return
        trashed = self.__dict__.get("_work_trashed", {})
        gone = key in trashed and not Path(key).is_file()   # 出したままごみ箱へ移した絵（work_forget）
        if key in trashed and not gone:
            trashed.pop(key)   # ごみ箱から戻した絵は、いつものとおり残す
        self._refresh_layers()
        state = workkeep.capture(self.canvas)
        mem = self.__dict__.setdefault("_work_mem", {})
        mem.pop(key, None)
        mem[key] = (state, workkeep.undo_of(self.canvas))
        self.canvas.work_kept()   # 残した作業がこの絵の一番新しい作業。ほかの絵の記録に積んである前の状態へ戻っても、これを古い絵で上書きしない
        while len(mem) > workkeep.KEEP_UNDO:
            mem.pop(next(iter(mem)))   # 古い絵から忘れる（レイヤーと印はファイルから戻る。元に戻すの記録だけが無くなる）
        base = self.__dict__.setdefault("_work_base", {})
        for k in [k for k in base if k not in mem]:
            base.pop(k)   # 開いたときの絵は、覚えている作業の分だけ持つ（忘れた絵はファイルから戻り、比べる相手が無いので残す側に倒れる）
        if gone:
            # 絵の無い場所には作業のファイルを置かない（ごみ箱を空にしても消えない）。移したあとに描いた線は覚えている作業にだけ残し、
            # ごみ箱から戻したときに戻した絵の隣へ書く（work_restored）。それまではファイルに無いので、移したときから変わっていれば知らせる
            before = trashed[key]   # 移す前に書いた作業。書けなかった（移す前に絵が無かった）ときは開いたときの絵と比べる
            if not (workkeep.same(state, before) if before is not None else workkeep.plain(state, base.get(key))):
                trashed[key] = state   # 同じ線で 2 度知らせない
                self.notify("ごみ箱へ移した絵に描いた線は、まだ残していません", "warn",
                            "「ファイル」→「ごみ箱…」からこの絵を戻すと残します。戻す前にアプリを閉じたり、ほかの絵を続けて出したりすると消えます")
            return
        self._work_keep(key, state, wait)

    def _work_keep(self, key: str, state: dict, wait: bool = False):
        """state を key の絵の作業のファイルに裏の糸で書く。開いただけの絵（開いたときに置いた絵から画素が変わっていない）には
        置かず、前に書いた物を消す。見分けはファイルを読まない（work_keep.plain）ので、画面の糸で済ませる"""
        from atelier.files import project_file as project
        from atelier.files import work_keep as workkeep
        layered = self._library_layers_file(key)
        if workkeep.plain(state, self.__dict__.get("_work_base", {}).get(key)):
            def gone(v):
                if isinstance(v, BaseException):   # 前に書いた作業のファイルが残り、次に開くとその作業が戻る（作業を失ったのではない）
                    self.notify("前の作業のファイルを消せませんでした", "error", str(v))

            def drop():
                workkeep.remove(key)
                if layered is not None:
                    # 絵 1 枚に戻した（赤ペンの直しのレイヤーを消したなど）。ライブラリーにも前のレイヤーを残さない
                    layered.unlink(missing_ok=True)
            self.run_io(drop, gone, "作業の保存")
        else:
            def done(v):
                if isinstance(v, BaseException):
                    self.notify("作業を残せませんでした", "error", str(v))
            snap = project.snapshot_of(state) if layered is not None else None

            def keep():
                workkeep.write(state, key)
                if snap is not None:
                    project.write(snap, layered)   # 別名に書いてから置き換える（書いている途中で落ちても前の作業ファイルは壊れない）
            self.run_io(keep, done, "作業の保存")
        if wait:
            self.wait_io()

    def _library_layers_file(self, key: str):
        """key がライブラリーの作品なら、そのレイヤーを残す作業ファイルの場所（atelier/files/project_file.py の beside）。
        作品でなければ None（手元の絵の隣に勝手に作業ファイルを作らない）"""
        from atelier.files import project_file as project
        lib = getattr(self, "library", None)
        if lib is None or not key or not lib.has_work(key):
            return None
        return project.beside(key)

    def _library_layers_read(self, key: str):
        """ライブラリーの作品のレイヤーの作業ファイルを、絵ごとの作業の形で読む。無ければ None。
        あるのに読めなければ ValueError（work_keep.read と同じ。絵だけを出すと、次の保存が読めなかった作業ファイルを上書きする）"""
        import zipfile
        from atelier.files import project_file as project
        layered = self._library_layers_file(key)
        if layered is None or not layered.is_file():
            return None
        try:
            return project.work_state(project.read(layered))
        except (OSError, KeyError, zipfile.BadZipFile) as e:
            raise ValueError("レイヤーの作業ファイルが壊れています") from e

    def library_keep_layers(self, path: str):
        """ライブラリーに入れた絵が今キャンバスに出ている絵なら、そのレイヤーを今すぐ作業ファイルに残す。
        絵を替えるまで待つと、そのまま落ちたときや、ライブラリーから先に開いたときに、合成した絵しか残っていなかった"""
        from atelier.files import work_keep as workkeep
        key = getattr(self, "work_key", None)
        if not key or not self.canvas.layers or str(key) != str(path):
            return
        self._work_keep(str(key), workkeep.capture(self.canvas))

    def library_follow_canvas(self, target: str, placed: str | None = None, finer: str = ""):
        """ライブラリーに入れた絵（target）を、描き終えた時点でキャンバスに見えている絵（見えているレイヤーの合成）にそろえる。
        Pro は模型の絵を手本にして道具で工程のレイヤーに描くので、模型の絵そのもの（target）はキャンバスと画素が違い、
        ライブラリーにはキャンバスと違う絵が並んだ。筆が描き終えるのは結果が届いたあとなので、ここでは待つ印だけを置き、
        描き終えたとき（sync_library_picture）に書く。placed はキャンバスに置いた絵の鍵（既定は target）。
        finer は Pro で描いた回の途中の置き場。渡すと、書いたあとに画素を増やす（finer_result.py）"""
        self._library_follow = (str(target), str(placed or target), False)
        self._library_finer = finer
        self.sync_library_picture()

    def sync_library_picture(self):
        """待っているライブラリーの絵を、筆が全部描き終えていればキャンバスの合成で書き直す。描いている間は少し後に見直す。
        その結果がもうキャンバスに出ていなければ（次の絵を描いた・別の絵を開いた）書かずにやめる"""
        follow = getattr(self, "_library_follow", None)
        if not follow:
            return
        target, placed, drew = follow
        if getattr(self, "closing_checked", False) or not self.isVisible() \
                or str(getattr(self, "_placed", "")) != placed:
            # 閉じている窓では書かない（閉じる途中に道具を止めた知らせから、裏の糸で作業のファイルを書き始めないように）
            self._library_follow = None
            return
        queue = getattr(self, "_pro_tool_queue", None)
        player = getattr(self, "_phase_player", None)
        if queue is not None and queue.active():
            self._library_follow = follow = (target, placed, True)   # 道具が工程のレイヤーに描き足している
        if (queue is not None and queue.active()) or (player is not None and player.active()) \
                or getattr(self.canvas, "buffer", None) is not None:
            # 描き終わりは道具の順番待ち（on_idle）からも呼ばれる。筆の見せ方（Plus）には終わりの口が無いので時間で見直す
            if not getattr(self, "_library_follow_timer", False):
                self._library_follow_timer = True

                def again():
                    self._library_follow_timer = False
                    self.sync_library_picture()
                QTimer.singleShot(250, self, again)
            return
        self._library_follow = None
        finer, self._library_finer = getattr(self, "_library_finer", ""), ""
        if finer:
            self.finer_later(target, finer)
        write = self._canvas_picture_writer(target)
        if write is None:
            return

        def done(changed):
            if isinstance(changed, BaseException):
                self.say(f"ライブラリーの絵をキャンバスの絵にそろえられませんでした（{changed}）")
                return
            if changed:
                panel = getattr(self, "library_panel", None)
                if panel is not None and hasattr(panel, "reicon"):
                    panel.reicon(target)
            if drew:   # 結果が届いたあとに道具が描き足したレイヤーを、作業ファイルにも描き終えた形で残し直す
                self.library_keep_layers(placed)
        # 読む・比べる・PNG に書くのは裏の糸。画面の糸で書くと、描き終えるたびに絵の大きさに応じて
        # 0.5〜3.5 秒、画面と次の筆が止まった（#426）
        self.run_io(write, done, "ライブラリーの絵")

    def _canvas_picture_writer(self, target: str, picture=None):
        """キャンバスの見えている合成（picture を渡せばその絵）を target の PNG に書く仕事を返す（頼み・種の欄は残す）。同じ画素なら書かない。
        合成を写すのは画面の糸（ここ）、ファイルを読む・書くのは返した仕事（裏の糸）。仕事は書いたかどうかを返す。
        書き替える前の模型の絵は、絵ごとの記録の置き場（finishers.record_dir）に 1 度だけ控える"""
        import json
        import numpy as np
        import shutil
        from PIL import Image, PngImagePlugin
        from atelier.ai import finishers
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        path = Path(target)
        if path.suffix.lower() != ".png" or not self.canvas.layers:
            return None
        flat = picture if picture is not None else self.canvas.flatten()   # 新しい QImage。画面の糸はもう触らないので、裏の糸で PIL に写してよい

        def write() -> bool:
            if not path.is_file():
                return False
            shown = qimage_to_pil_rgba(flat)
            if shown.getextrema()[3][0] == 255:
                shown = shown.convert("RGB")
            with Image.open(path) as f:
                f.load()
                have = f.convert(shown.mode) if f.size == shown.size else None
            if have is not None and np.array_equal(np.asarray(have), np.asarray(shown)):
                return False
            meta = finishers.sidecar(path)
            keep = finishers.record_dir(path) / "model.png"
            if not keep.exists():
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, keep)
            info = PngImagePlugin.PngInfo()
            if meta:
                info.add_itxt(finishers.KEY, json.dumps(meta, ensure_ascii=False))
            part = path.with_name(path.name + ".part")   # 書きかけを読まれないよう、別名に書いてから替える
            shown.save(part, format="PNG", pnginfo=info)
            part.replace(path)
            return True
        return write

    def open_library_work(self, path: str):
        """ライブラリーの作品を開く。レイヤー（Pro と Plus の工程、赤ペン、利用者が描いたレイヤー）が残っていれば、
        名前・表示・順番・不透明度ごと戻す。残っていない前の項目は、今までどおり絵 1 枚を開く"""
        from atelier.files import project_file as project
        path = str(path)
        if path.lower().endswith(project.READABLE) or not Path(path).is_file():
            self.open_path(path)   # 絵の無い作業ファイルの項目と、無いファイルの知らせは今までの開き方に任せる
            return
        self.work_save()
        try:
            restored = self.work_open(path)
        except ValueError as e:
            self.notify("開けませんでした", "error", f"{e}。この絵の作業（レイヤー・赤ペンの印）のファイルは書き換えずに残しています")
            return
        if not restored:
            from atelier.paint.canvas import preload
            if not preload(path):
                self.notify("開けませんでした", "error", f"絵を読めません。ファイルが壊れているか、大きすぎる絵です（{path}）")
                return
            self.canvas.replace_with_image(path, "AI の絵")
            self.canvas.redpen.clear()   # 赤ペンの印は前の絵の物（その絵の作業に残してある）
            self.canvas.redpen.undone.clear()
            self.work_opened(path)
            self._refresh_layers()
        self.inspect_prompt = ""   # 前の絵の言葉で、開いた絵を検品しない
        self._fix_from = path
        self.project_path = None
        self.source_path = path
        self.dirty = False

    def work_opened(self, key: str):
        """key の絵を開いてキャンバスに置いた（残っていた作業から戻したのではない）。work_key にし、置いた絵を覚える。
        開いただけかは、この絵と画素で比べて見分ける（work_keep.plain）。覚えるのは画素を共有する写しなので、
        描いて画素が変わるまでメモリーを食わない（元に戻すの記録と同じ持ち方）"""
        from PySide6.QtGui import QImage
        key = str(key)
        self.work_key = key
        c = self.canvas
        base = self.__dict__.setdefault("_work_base", {})
        if 0 <= c.current < len(c.layers):
            base[key] = QImage(c.layers[c.current].image)
        else:
            base.pop(key, None)

    def work_save_before_trash(self) -> dict | None:
        """出している絵をごみ箱へ移す直前に、その絵の作業を絵の隣へ書き終える（付属のファイルとして絵と一緒に移り、戻すと作業も戻る）。
        書いた作業を返す（移したあとに描き足したかを、work_save がこれと比べて見分ける）。
        キャンバスには触らない（移すのが落ちて絵が残ったときに、利用者のレイヤーや元に戻すの記録をそのまま残すため）"""
        from atelier.files import work_keep as workkeep
        key = getattr(self, "work_key", None)
        if key and self.canvas.layers and Path(key).is_file():
            state = workkeep.capture(self.canvas)
            self._work_keep(key, state, wait=True)
            return state
        return None

    def work_forget(self, gone: set[str], shown: dict | None = None):
        """ごみ箱へ移した絵の作業を、覚えている物から外す。出したまま移した絵には、このあと作業のファイルを書かない。
        書くと絵の無い場所に作業のファイルだけが残り、ごみ箱を空にしても消えない。出している絵の作業は、
        delete_images が移す前に書き（shown）、付属のファイルとして絵と一緒にごみ箱へ移す（戻すと作業も戻る）"""
        mem = self.__dict__.get("_work_mem", {})
        trashed = self.__dict__.setdefault("_work_trashed", {})
        for p in gone:
            mem.pop(p, None)
            trashed[p] = shown if p == getattr(self, "work_key", None) else None

    def work_restored(self, key: str):
        """ごみ箱から key の絵を戻した。出したまま移してから描き足し、覚えている作業があれば、戻した絵の隣へ書く
        （絵と一緒に戻った作業のファイルは移す前の物なので、書かないと描き足した線がアプリを閉じたときに消える）。
        出したままなら、いつものとおり絵を替えるときに書く"""
        key = str(key)
        trashed = self.__dict__.get("_work_trashed", {})
        if key not in trashed:
            return
        trashed.pop(key)
        kept = self.__dict__.get("_work_mem", {}).get(key)
        if kept is not None and key != getattr(self, "work_key", None):
            self._work_keep(key, kept[0])

    def work_open(self, key: str) -> bool:
        """key の絵の作業が残っていれば、キャンバスに戻して True。無ければキャンバスに触らず False。
        残っているのに読めなければ、キャンバスに触らず ValueError（呼ぶ側は絵を出すのを止める。False と同じに扱って絵だけを出すと、
        次の保存が読めなかった作業のファイルを消すか上書きする）。
        今の絵が絵ごとの作業に残っていない物（work_key が無い。新しいキャンバス、手元の絵、作業ファイル）なら、
        work_save はそれをどこにも書かない。そこで今の絵を 1 手として積み、「元に戻す」で戻せるようにする（画像を開く show_image と同じ）。
        前は作業を戻すときに元に戻すの記録ごと捨てたので、保存していない絵が確かめも無く消え、全部元に戻しても戻らなかった。
        戻す絵の覚えている元に戻すの記録はその上に重ねる。記録は ("one", 番号, 絵, 描き足しの覚え) を直前の並びに当てるので、
        今の絵の記録と今の絵の丸ごとの 1 手を下に、戻す絵の記録を上に置けば、どの手も自分の絵の並びに当たる"""
        from atelier.files import work_keep as workkeep
        mem = self.__dict__.setdefault("_work_mem", {}).get(str(key))
        state, undo = mem if mem else (None, None)
        if state is None:
            self.wait_io()   # 書いている途中の作業を読まない
            state = workkeep.read(str(key))
            if state is None:
                state = self._library_layers_read(str(key))
            if state is None:
                return False
        c = self.canvas
        if not getattr(self, "work_key", None) and c.layers:
            # 鍵（None）も一緒に積む。元に戻すでこの絵へ戻れば鍵も外れ、開いた絵の作業にこの絵を書かない。
            # 絵が丸ごと替わるので赤ペンの印と保存先も積む（作業ファイルを開くときと同じ whole）。積まないと、大きさの違う絵へ戻ると
            # rebuild が印を消してやり直しても戻らず、同じ大きさなら開いた絵の印が描いていた絵に残った
            c.snapshot_all(whole=True)
            u, un, r, rn = undo if undo is not None else ((), (), (), ())
            undo = (list(c.undo_stack) + list(u), list(c.undo_names) + list(un), list(r), list(rn))
        workkeep.apply(c, state, undo)
        self.work_key = str(key)
        # 戻した絵は作業ファイルではない。保存先を残すと、保存で開いていた作業ファイルをこの絵で確かめも無く上書きした
        # （作業ファイルを開いていたときの保存先は、上の丸ごとの 1 手に積んであり、元に戻すで戻る）
        self.project_path = None
        self.source_path = None    # 復元した作業を、以前の別画像へ上書きしない。
        self._refresh_layers()
        return True


    def layer_from_file(self, path: str, name: str) -> bool:
        """絵をレイヤーとして重ねる。読めない絵（消した・動かした）は知らせて止める"""
        try:
            self.canvas.add_image_layer(path, name)
        except ValueError as e:
            self.notify("絵を重ねられません", "error", f"{e}（消したか、動かした絵です）")
            return False
        return True

    def _set_pinned(self, on: bool):
        """固定を外したら、いちばん新しい絵を出す（固定の間に描いた絵が出ないままにしない）"""
        self.statusBar().showMessage("表示する絵を固定しました。新しい絵は履歴に入ります" if on else "固定を外しました。最新の絵を出します", 4000)
        if not on and self.images:
            self.show_history_image(self.images[-1])
            self.history.setCurrentRow(0)

    def _record(self):
        if self.recorder.enabled:   # 先に Qt で縮めてから渡す（元の大きさで PIL に移すと 30 ミリ秒ほどかかった）
            from atelier.paint.timelapse import MAX_SIDE
            img = self.canvas.flatten()
            if max(img.width(), img.height()) > MAX_SIDE:
                img = img.scaled(MAX_SIDE, MAX_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.recorder.add(qimage_to_pil(img))

    def open_userstats(self):
        from atelier.panels import user_stats as userstats
        self._stats_dialog = userstats.open_dialog(self)
        return self._stats_dialog

    def _record_job(self, job):
        """AI が描き始めた。工程に分けて描く仕事が工程の絵（phase）を出すなら、それも順に残す"""
        self.recorder.begin_job()
        self._tl_before = None
        if self.recorder.enabled and self.recorder.frames:
            self._tl_before = self.recorder.frames[-1]
        phase = getattr(job, "phase", None)
        if phase is not None and hasattr(phase, "connect"):
            phase.connect(lambda img: self.recorder.add(img) if hasattr(img, "convert") else None)

    def _record_result(self, path: str):
        """AI の絵が仕上がった。途中の絵が届かなかった（1 回で描いた）ときは、仕上がった絵から線画→塗り→仕上げを逆算して残す"""
        if not self.recorder.enabled:
            return
        try:
            from PIL import Image
            with Image.open(path) as im:
                how = self.recorder.end_job(im.convert("RGB"), getattr(self, "_tl_before", None))
            if how == "reconstruct":   # 実際の途中ではない物を、描いた過程の記録として黙って残さない
                self.statusBar().showMessage("途中の絵が届かなかったので、タイムラプスは仕上がりの絵から作った過程です", 6000)
        except OSError:
            pass

    def export_timelapse(self, video: bool = False):
        """ファイルのメニューから、タイムラプスを GIF か動画に書き出す"""
        if not self.recorder.frames:
            self.notify("タイムラプスの記録がまだありません", "warn", "線を引くか AI で描くと記録されます（「表示」→「タイムラプス」→「タイムラプスを記録する」）")
            return
        from PySide6.QtWidgets import QFileDialog
        base = Path(self.settings.get("output_dir"))
        if video:
            dst, _ = QFileDialog.getSaveFileName(self, tr("タイムラプスを動画に書き出す"), str(base / "timelapse.mp4"), "MP4 (*.mp4)")
            if dst:
                n, out = self.recorder.export_video(dst)
                self.notify(f"タイムラプスを {out.name} に書き出しました（{n} 枚）", "ok", str(out))
        else:
            dst, _ = QFileDialog.getSaveFileName(self, tr("タイムラプスを GIF に書き出す"), str(base / "timelapse.gif"), "GIF (*.gif)")
            if dst:
                n = self.recorder.export(dst)
                self.notify(f"タイムラプスを GIF に書き出しました（{n} 枚）", "ok", dst)

    def _set_timelapse(self, on: bool):
        self.recorder.enabled = on
        self.settings.set("timelapse", "記録する" if on else "記録しない")

    def open_timelapse(self):
        from atelier.paint.timelapse import TimelapseDialog
        TimelapseDialog(self.recorder, self, Path(self.settings.get("output_dir"))).show()

    def open_player(self):
        from atelier.paint.timelapse import open_player
        open_player(self, Path(self.settings.get("output_dir")))

    def open_3d(self, path: str):
        if self.need_extension("solid"):
            return
        from atelier.solid.to_3d import To3DDialog
        To3DDialog(path, self).show()

    def export_movie_keyframes(self, path: str):
        """工程の絵を MovieMaker 用のキーフレーム一式に書き出す（atelier/ai/to_movie.py）。
        書き出し先を聞き、できなければ理由を出す。動画そのものは MovieMaker で作る"""
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from atelier.ai.to_movie import export_keyframes
        folder = QFileDialog.getExistingDirectory(self, tr("キーフレーム一式の書き出し先"), str(Path(path).parent))
        if not folder:
            return
        try:
            out = export_keyframes(path, Path(folder) / f"{Path(path).stem}-movie")
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "動画用に書き出せません", str(e))
            return
        QMessageBox.information(self, "動画用に書き出しました",
                                f"キーフレーム一式を書き出しました:\n{out}\n\nMovieMaker でこのフォルダーを指定すると、描く過程の動画が作れます")

    def export_gif_animation(self, path: str):
        """描く過程をアニメーション GIF に書き出す（atelier/ai/to_movie.py の export_gif）。
        工程の絵を筆の運びでつないだ再構成が既定。工程の絵が 1 枚しか無い絵は
        工程の絵をそのままつなぐ簡易版になり、その旨を結果に出す"""
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from atelier.ai.to_movie import export_gif
        dst, _ = QFileDialog.getSaveFileName(self, tr("描く過程を GIF に書き出す"),
                                             str(Path(path).parent / f"{Path(path).stem}-process.gif"), "GIF (*.gif)")
        if not dst:
            return
        try:
            out, source = export_gif(path, dst)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "GIFで書き出せません", str(e))
            return
        if source == "strokes":
            note = "工程の絵を筆の運びでつないだ、描く過程の GIF です"
        else:
            note = "この絵は工程の絵が 1 枚しか残っていないため、工程の絵をそのままつないだ簡易版です"
        QMessageBox.information(self, "GIFで書き出しました", f"GIF を書き出しました:\n{out}\n\n{note}")

    def chara3d_from_canvas(self):
        """キャラデザのメニューの入口。今の絵を 1 枚に重ねて保存し、3D に進む画面を開く。絵が無ければ選ばせる"""
        import tempfile
        c = self.canvas
        if c.layers:
            out = Path(tempfile.mkdtemp(prefix="chara3d-")) / "chara.png"
            c.flatten().save(str(out))
            self.open_3d(str(out))
            return
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, tr("3D にする絵（三面図か 1 枚絵）"), "", tr("画像 (*.png *.jpg *.jpeg *.webp)"))
        if path:
            self.open_3d(path)
