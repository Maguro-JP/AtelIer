"""描いた結果の受け取り、工程の問い、加工（ちび・線画・ドット絵・拡大）"""
from __future__ import annotations

from PySide6.QtCore import QThread
from PySide6.QtCore import Qt
from PySide6.QtCore import QTimer
from atelier.app.window.image_convert import qimage_from_pil
from atelier.app.window.image_convert import qimage_to_pil
from atelier.app.window.image_convert import qimage_to_pil_rgba
from atelier.app.window.jobs import Job
from atelier.app.window.jobs import Task
from pathlib import Path
import time


class AiResultsMixin:
    """描いた結果の受け取り、工程の問い、加工（ちび・線画・ドット絵・拡大）（Window が継承する）"""

    def on_one(self, prompt: str, path: str):
        """1 枚できるたびに呼ばれる。初めの 1 枚はキャンバスに置き、ほかは履歴に並べて選べるようにする。
        絵を置くのを先にする。前は検品の知らせを先に出していて、そこで落ちると絵が置かれず、途中の絵か何も無いままだった"""
        if self._stale():
            return
        # この絵を描いた直後の状態（Job._completion）で分ける。studio の記録は次の枚を描き始めると変わるので、
        # 連続で描く回に前の枚の知らせが遅れて届くと、後の枚の未完成の状態で、検品を通った前の枚を途中の絵にしていた
        job = getattr(self, "_worker", None)
        done = getattr(job, "completions", None)
        self._one_state = done.pop(str(path), None) if isinstance(done, dict) else None
        try:
            self._on_one(prompt, path)
            if self._one_state is not None and hasattr(job, "received"):
                job.received(self._one_state.get("seed"), asked=bool(self._one_state.get("asked")))
        finally:
            self._one_state = None

    def _done_state(self) -> dict:
        """今受け取っている 1 枚の状態。控えが無い（描く仕事でない・前の版の呼び手）ときは描き手の今の記録を読む"""
        state = getattr(self, "_one_state", None)
        if state is not None:
            return state
        studio = getattr(self, "job_studio", None) or self.studio
        return {"way": getattr(studio, "way", None), "phases": getattr(studio, "last_phases", None),
                "passed": getattr(studio, "last_passed", None), "asked": getattr(studio, "last_asked", None),
                "lost": getattr(self.studio, "last_lost", None), "check": getattr(self.studio, "last_check", None)}

    def _on_one(self, prompt: str, path: str):
        state = self._done_state()
        # 途中の絵はここでは外さない。置く所（put_result）が外して結果をそのまま出す（Pro モードで描いている回は、見えている途中の絵から筆で描き込む）
        if self.job_kind == "fix":
            self._on_fixed(path)
            return
        if getattr(self, "_picking", False) and self.job_kind == "draw":
            self._on_proposal(prompt, path)
            return
        # Pro モードで聞いて止まった回の絵は途中の絵。隠したレイヤーにだけ置き、ライブラリーと描いた絵の履歴には入れない
        studio = getattr(self, "job_studio", None) or self.studio
        # Worker metadata is reset before the next batch item starts; the
        # emitted work-preview path still identifies the previous unapproved item.
        routed = Path(path)
        preview = (self.job_kind == "draw" and routed.name == "review-preview.png"
                   and routed.parent.parent.name == ".stages")
        interim = preview or self._phases_asked() or (
            state["way"] == "phases" and self._phases_undone())
        if not interim:
            self.images.append(path)
        first = not self.batch
        self.batch.append(path)
        if first and self.job_kind != "chibi" and not interim:
            self._record_result(path)
        bad = []
        try:
            if self.job_kind == "chibi":
                self.put_result(path, "ちびキャラ")
            elif first and not interim and self.pin_action.isChecked() and self.mode.currentIndex() == 0:
                self.say("表示する絵を固定しているので、新しい絵は履歴に入れました（押すと出ます）")
            elif first and interim:
                # Pro の検品用 PNG は途中の絵。筆で描いたレイヤーがあれば画素は変えない。
                # 編集レイヤーがない回は従来通り工程画像を隠して残す。
                if self.settings.get("result_place") != "別ファイル" and not self.pin_action.isChecked():
                    live = self._pro_live() if preview and getattr(self, "_pro_draw_on_layer", False) else {}
                    if preview and getattr(self, "_pro_tool_used", False):
                        # 道具で工程を描いた回（既定の経路）も同じ。検品の写しを手本に道具で描き直すと（_put_pro_final →
                        # tool_draw_final）、清書で止まった回に写しの色の「塗り」が足され、描いた絵が崩れて終わった。
                        # 名前だけを、まだ描いている工程を描き終えたあとに足す
                        self._tool_settle_left()
                        self._tool_queue().add("名前", lambda: self._tool_note("（検品を通っていない）"))
                    elif live:
                        # The review PNG is a worker snapshot, not a command to
                        # repaint the user's independently editable native layers.
                        for layer in reversed(self.canvas.layers):
                            kind = next((k for k, item in live.items()
                                         if item is layer and k != "紙"), None)
                            if kind is not None and layer.visible:
                                layer.name = kind + "（検品を通っていない）"
                                break
                    else:
                        first_undo = getattr(self, "_pro_undo", None)
                        if self._put_pro_final(path, replace=False, note="（検品を通っていない）"):
                            # Historical preview-only jobs have no live native commit.
                            if preview and first_undo is not None and self._fold_pro_undo():
                                self._pro_undo = first_undo
                self._put_phases(also=(path, "検品を通っていない絵"))
                self._placed = path
                ask=(state["asked"] or {}).get("key")
                if ask:
                    self._pro_keep_paused(ask)
            elif first and self.settings.get("result_place") != "別ファイル" and self._pro_canvas_edited_after_last_stage():
                # The approved PNG still belongs in history/Library. A later
                # editor operation belongs to the user, not to this result.
                self._worker.pro_terminal_deferred_path = path
                self.say("新しい絵は履歴に残しました。工程の後に編集されたキャンバスは置き換えていません")
            elif first:
                # 崩れが残ったまま全部の工程を終えた回の絵も、描いた絵として一番上に置いて筆で見せる。
                # 隠したレイヤーにだけ入れると、本物の模型では崩れがほぼ必ず残るので、描いた絵が画面に出なかった。
                # 検品を通ったとは出さない（名前に書き、残った崩れは会話に出して判断を利用者に渡す）
                self.activity.status("キャンバスに置いています")
                undone = self._phases_undone()
                self.place(path, note="（検品を通っていない）" if undone else "")
                # 編集レイヤーがない回は、未完成の絵を隠しレイヤーにも残す
                self._put_phases(also=(path, "検品を通っていない絵") if undone else None)
        except (OSError, ValueError) as e:
            self.say(f"絵をキャンバスに置けませんでした（{e}）。履歴から押すと出せます")
        if preview:
            self._report_unfinished_pro_export(routed, studio)
        if not interim:
            self.batch_items.append(self.activity.add(path, prompt))
        if first and not interim and not self.pin_action.isChecked():
            self.history.setCurrentRow(0)   # 選んでいた古い絵ではなく、出した新しい絵を選んだ形にする
        for f in bad:
            self.say(f"崩れ: {f}")
        if prompt:
            # 絵の模型に渡した言葉は会話に毎回出さず、書く欄にカーソルを合わせたときだけ出す（頼みとずれた絵が出たときに見られる）
            self.last_model_prompt = prompt
            self.inspect_prompt = prompt   # 「検品する」で頼んだ物を見る言葉。別の絵を開いたら消す
            self._entry_tip()
        if state["lost"] and self.job_kind == "draw":
            self.say("模型に伝わらなかった言葉: " + "、".join(state["lost"]))
        check = state["check"]
        if check is not None and self.job_kind == "draw":
            from atelier.person.hand_check import summary
            try:
                self.say(summary(check))   # 検品の結果は、絵ごとに先に出す（崩れを見落としたまま使わないように）
            except (KeyError, TypeError) as e:
                self.say(f"検品の結果を読めませんでした（{e}）。目で確かめてください")
        self._record()
        if interim:
            return
        try:
            item = self.library.add_work(path)
        except OSError as e:
            # 索引に書けなかった絵は、登録できたように見せない（絵のファイルはそのまま。もう一度登録すれば書き直す）
            self.say(f"ライブラリーに登録できませんでした（{e}）。絵は {path} に残っています")
            item = {}
        from atelier.ai import finishers
        if item:   # 赤ペンの直しだけの絵は作品にしない（空で返る）
            self.library_panel.add(item)
            self.library_keep_layers(path)   # 工程・赤ペン・描いたレイヤーを作業ファイルにまとめて残す
            # 筆が描き終えたら、キャンバスに見えている絵で書き直す。Pro の絵は、そのあと画素を増やす
            meta = finishers.sidecar(path)
            self.library_follow_canvas(path, finer=str(meta.get("stages") or "") if meta.get("way") == "phases" else "")
        self._keep_research()
        # 頼み・種・設定は描いたときに PNG に埋めてある。埋まっていない絵（前の版で描き、隣に .json だけがある物）だけ、
        # 裏の糸で埋める（PNG を書き直すので 1 枚 0.1 秒ほどかかる。別名に書いてから替えるので、読む側は壊れた絵を見ない）
        self.run_io(lambda: finishers.embedded(path) or finishers.embed(path, finishers.sidecar(path)), lambda _v: None, "ライブラリーへ保存")

    def _keep_research(self):
        """描く前に調べた固有名詞の資料を、ライブラリーの資料に入れる（利用者が見られるように）。
        参考の絵を資料の絵にし、説明の文と元のページはメモ（ツールチップ）に書く。資料の一覧は絵を並べる所なので、
        絵の無い資料は入れず、進みの表示に出した保存先（data_home()/research）に残す。
        同じ名前の資料は 2 度入れない。好みの数えに入らないよう、評価は付けない"""
        from atelier.files.library import NONE
        have = {str(d.get("note", "")).split("\n")[0] for d in self.library.docs()}
        for rec in getattr(self.studio, "last_research", None) or []:
            head = f"資料: {rec.get('word', '')}（{rec.get('source', '')}）"
            src = rec.get("image")
            if head in have or not src or not Path(src).is_file():
                continue
            extract = ""
            try:
                import json
                extract = json.loads((Path(src).parent / "info.json").read_text(encoding="utf-8")).get("extract", "")
            except (OSError, ValueError):
                pass
            note = "\n".join(x for x in (head, rec.get("name", ""), rec.get("page", ""), extract[:300]) if x)
            try:
                doc = self.library.add_doc(src, note, tags=["資料", rec.get("name", "")])
            except OSError as e:
                self.say(f"資料をライブラリーに入れられませんでした（{e}）")
                continue
            self.library.rate(doc["id"], NONE)
            self.library_panel.add(doc)
            have.add(head)

    def _report_unfinished_pro_export(self, snapshot, studio):
        import json
        try:
            root = Path(studio.out).resolve()
            stage = snapshot.parent.resolve()
            if stage.parent != (root / ".stages").resolve():
                return
            report = json.loads((stage / "review-preview.export").read_text(encoding="utf-8"))
            name = report.get("name", "")
            if isinstance(name, str) and name and ".." not in Path(name).parts and not Path(name).is_absolute():
                saved = root / name   # 完成の絵と同じ保存先に、未完成の印を付けて置いてある（atelier/files/storage.py）
                if saved.suffix == ".png" and saved.is_file():
                    self.say(f"未完成PNGを保存しました: {saved}")
                    item = self.library.add_work(str(saved))
                    if item:   # 完成の絵と同じ一覧に、未完成の印を付けて並べる
                        self.library_panel.add(item)
                        self.library_follow_canvas(str(saved), str(snapshot), finer=str(stage))
                    return
            if "error" in report:
                self.say("未完成PNGを描いた絵のフォルダーに保存できませんでした。途中記録は残しています。")
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def choose_way(self, value: str):
        """描き方の欄を値で選ぶ（並びの番号に頼らない）"""
        i = self.way_pick.findData(value)
        if i >= 0:
            self.way_pick.setCurrentIndex(i)

    def _pick_way(self, _i=None):
        """描くボタンの横の描き方を設定に残し、今の描き手にすぐ効かせる（模型は読み直さない）"""
        self.settings.set("draw_way", self.way_pick.currentData())
        self._sync_proposals()
        if not self._apply_way():
            self.statusBar().showMessage("描き方は次の依頼から変わります（描いている依頼は受け付けた描き方のまま描きます）", 6000)

    def _apply_way(self) -> bool:
        """設定の描き方を描き手に効かせる。描く仕事がこの描き手で動いている間は変えずに False（終わったとき _end がもう一度呼ぶ）。
        前は描いている間に変えると、同じ依頼の残りの枚が別の描き方で描かれた"""
        from atelier.app.settings import studio_way
        studio = getattr(self, "studio", None)
        if studio is None:
            return True
        job = getattr(self, "_worker", None)
        if getattr(self, "thread", None) is not None and isinstance(job, Job) and job.studio is studio:
            return False
        studio.way = studio_way(self.settings.get("draw_way"), self.settings.get("ai_way"))
        return True

    def ask_phase(self, i: int, name: str, image, row: dict):
        """工程が終わったところで止まり、その工程の絵をキャンバスに見せて、進めるか描き直すかを選んでもらう"""
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        # 工程の絵はキャンバスに重ねない（覗く窓は外した）。見るのはキャンバスのレイヤー
        left = row["after"] if row.get("fixed") else row.get("found", [])
        from atelier.ui.phase_display import number
        j = number(i + 1, name)
        head = f"工程 {j}「{name}」" if j else f"「{name}」"
        now = getattr(getattr(self, "activity", None), "phase", None)
        if now and str(now[2]).split("／")[0] == name:
            # 進みの欄と同じ「工程 i/N」で出す。工程の種類の番号で出すと、欄の「工程 4/45」と窓の「工程 1」が食い違った
            head = f"工程 {now[0]}/{now[1]}「{name}」"
        text = (head + "が終わりました。"
                + f"\n決めた物: {row.get('decides', '')}\n"
                + ("崩れは見つかりませんでした" if not left else "残った崩れ: " + "、".join(left[:4])))
        box = QMessageBox(QMessageBox.Question, "工程ごとに確かめる", text, parent=self)
        box.setObjectName("phase_confirm")
        go = box.addButton("進める", QMessageBox.AcceptRole)
        go.setToolTip("この工程の絵を土台にして、次の工程へ進む")
        redo = box.addButton("この工程を描き直す", QMessageBox.ActionRole)
        redo.setToolTip("同じ言葉で、種を変えてこの工程だけを描き直す")
        words = box.addButton("言葉を足して描き直す", QMessageBox.ActionRole)
        words.setToolTip("足したい言葉を書いて、この工程から描き直す（言葉は訳してから模型に渡す）")
        box.setDefaultButton(go)
        box.exec()
        hit = box.clickedButton()
        if hit is redo:
            return "redo"
        if hit is words:
            add, ok = QInputDialog.getText(self, "言葉を足して描き直す", "足す言葉:")
            return ("words", add) if ok and add.strip() else "go"
        return "go"

    def offer_phase_ways(self, ask: dict):
        """Pro モードが崩れを直せずに止めたとき、直し方の 4 つのボタンを窓に出す。どれも一時停止の続き（pause_keep）から進める。
        窓は閉じずに置く（赤ペンで囲む間もキャンバスを触れるように、ほかの操作を塞がない）"""
        from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
        old = getattr(self, "_phase_ways", None)
        if old is not None:
            old.close()
        box = QDialog(self)
        box.setObjectName("phaseWays")
        box.setWindowTitle("直し方を選ぶ")
        col = QVBoxLayout(box)
        col.addWidget(QLabel(f"「{ask.get('phase', '')}」で崩れが残りました: " + "、".join((ask.get("left") or [])[:4])))
        row = QHBoxLayout()
        tips = {"赤ペンで囲んで直す": "直したい所を赤ペンで囲み、指示の欄の「確定」を押すと、囲んだ中だけを直して続きから進めます",
                "言葉を足して直す": "足す言葉を書くと、訳して模型に渡し、この工程の崩れの所を直して続けます",
                "構図から描き直す": "構図ラフの工程から、種を変えて描き直します",
                "このまま進む": "残った崩れを記録に残して、次の工程へ進みます",
                "前の工程からやり直す": "採用済みの絵を使い「" + str(ask.get("retry_from", "")) + "」からやり直します",
                "作業を保留": "完成品として保存せず、この段階を保持します"}
        for name in ask.get("choices") or list(tips):
            if name == "未完成のまま保存":
                name = "作業を保留"
            b = QPushButton(name, box)
            b.setObjectName("phaseWay")
            b.setToolTip(tips.get(name, ""))
            b.clicked.connect(lambda _c=False, n=name: self.pick_phase_way(ask, n))
            row.addWidget(b)
        col.addLayout(row)
        self._phase_ways = box
        box.show()
        return box

    def pick_phase_way(self, ask: dict, name: str) -> bool:
        """押した直し方を答えにして、止めた工程から続ける。赤ペンは、囲んで「確定」を押すまで待つ"""
        k = ask.get("key")
        box = getattr(self, "_phase_ways", None)
        if name == "赤ペンで囲んで直す":
            self._phase_pen = ask
            if "redpen" in getattr(self, "tool_actions", {}):
                self.tool_actions["redpen"].trigger()
            self.say("直したい所を赤ペンで囲み、指示の欄の「確定」を押すと、囲んだ中だけを直して続きから進めます")
            if box is not None:
                box.hide()
            return True
        if name == "言葉を足して直す":
            from PySide6.QtWidgets import QInputDialog
            add, ok = QInputDialog.getText(self, "言葉を足して直す", "足す言葉:")
            if not ok or not add.strip():
                return False
            answer = ("words", add.strip())
        elif name in ("作業を保留", "未完成のまま保存") and ask.get("terminal_review") and k:
            if box is not None:
                box.close()
                self._phase_ways = None
            self.say("完成品として保存せず、続きから直せる状態で保留しました")
            self.offer_paused()
            return True
        elif name == "前の工程からやり直す":
            from atelier.ai.phases import RETRY_FINAL
            answer = RETRY_FINAL
        elif name == "構図から描き直す":
            from atelier.ai.phases import RESTART
            answer = RESTART
        else:
            from atelier.ai.phases import GO_ON
            answer = GO_ON
        return self._resume_phase(k, answer)

    def _resume_phase(self, k, answer) -> bool:
        box = getattr(self, "_phase_ways", None)
        if box is not None:
            box.close()
            self._phase_ways = None
        self.studio.phase_answer = answer
        ok = self.resume_paused(k)
        if not ok:
            self.studio.phase_answer = None
        return ok

    def phase_pen_done(self) -> bool:
        """赤ペンの「確定」で呼ぶ。止めた工程を待っていれば、囲んだ所を白黒の絵にして、その中だけを直して続ける"""
        ask = getattr(self, "_phase_pen", None)
        areas = self.canvas.redpen.areas() if ask else []
        masks = [m for m, _ring in areas]
        if not ask or not masks:
            return False
        from atelier.files import pause_keep as pausekeep
        from PySide6.QtGui import QPainter
        whole = masks[0].copy()
        q = QPainter(whole)
        q.setCompositionMode(QPainter.CompositionMode_Lighten)
        for m in masks[1:]:
            q.drawImage(0, 0, m)
        q.end()
        path = pausekeep.root() / f"{ask['key']}-pen.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not any(ring for _m, ring in areas):
            whole.setText("target", "1")   # 対象の形を選び終えている（工程の側で選び直さない）
        whole.save(str(path))
        self._phase_pen = None
        from atelier.ai.phases import REDPEN
        return self._resume_phase(ask["key"], (REDPEN, str(path)))

    def _phases_undone(self) -> bool:
        """Pro モードで描き、全工程の検品合格を確認できない回なら True"""
        state = self._done_state()
        return self.job_kind == "draw" and bool(state["phases"]) and state["passed"] is not True

    def _phases_asked(self) -> bool:
        """Pro モードで、崩れが残って直し方を聞いて止まった回なら True（返った絵は途中の絵。再開した回が最後の絵を返す）"""
        state = self._done_state()
        return self.job_kind == "draw" and bool(state["phases"]) and bool(state["asked"])

    def _put_phases(self, also: tuple[str, str] | None = None):
        """直しが要った工程を会話に 1 行で出す。編集レイヤーがない回は工程画像を隠しレイヤーに置く。
        also=(絵, 名前) は編集レイヤーがない回の未完成画像。"""
        rows = self._done_state()["phases"] if self.job_kind == "draw" else None
        if not rows:
            return
        from atelier.ui.phase_display import drawn
        rows = drawn(rows)   # 描かない工程（目的）は番号にもレイヤーにも出さない
        pairs = [(f"工程 {i}: {r['phase']}", r["image"]) for i, r in enumerate(rows, 1) if r.get("image")]
        if self._pro_live() or getattr(self, "_pro_tool_used", False):
            # The canvas already holds editable layers. The phase files are
            # composite snapshots and must not be inserted as extra layers.
            pairs = []
        elif also is not None:
            pairs.append((also[1], also[0]))
        # 工程のレイヤーを足すと並びが変わった知らせが出る。筆はそれを「利用者がレイヤーを変えた」と読んで見せ終えるので、
        # 足す間は置いている間と同じ扱いにする（前は、置いたばかりの描いた絵の筆が、ここで打ち切られていた）
        player = getattr(self, "_phase_player", None)
        placing = player.placing if player is not None else False
        if player is not None:
            player.placing = True
        try:
            if pairs:
                self.canvas.add_phase_layers(pairs)
        finally:
            if player is not None:
                player.placing = placing
        if also is not None and hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        # 確かめ（検品）は裏で行い、工程ごとの結果を会話に流さない。前は工程ごとに「「線画」4 秒: 残った崩れ 〜」を 1 行ずつ出し、
        # Pro で 10 行、Plus でも段の数だけ会話が流れた。残った崩れは描き終わりの 1 行（_finish）にまとめてあり、
        # 工程ごとの結果は作業フォルダーの記録に残る。ここで出すのは、直しが要った工程の短い 1 行だけ
        fixed = list(dict.fromkeys(r["phase"] for r in rows if r.get("fixed")))
        if fixed:
            from atelier.ui.phase_display import FIX_LINE
            from atelier.ai.plus_pipeline import stage_label
            self.say(f"{FIX_LINE}: " + "、".join(stage_label(name) for name in fixed[:5]))

    def _pro_tool_turn(self) -> bool:
        """止めた回が、工程を道具で描く Pro の回だったか。道具にまだ工程が届く前に止めた回でも、模型の工程の絵を
        レイヤーに貼らない（貼ると道具が描いていない絵が出る）。Plus の回は今までどおり"""
        from atelier.app.settings import PLUS
        job = getattr(self, "job", None)
        return (bool(getattr(self, "PRO_TOOL_DRAW", False)) and getattr(job, "phased", False) is True
                and self.settings.get("draw_way") != PLUS)

    def _put_stopped_phases(self):
        """「止める」を押されたら、描けた編集レイヤーを保つ。編集レイヤーがない回は工程画像を隠しレイヤーに置く。
        裏の糸は止められて返りが無いので、phases.draw が工程ごとに書く progress.json から読む。「描けました」「完成」とは出さない。
        返りは (見出し, 説明)。Pro モードの回でなければ None"""
        import json
        if getattr(self, "job_kind", None) != "draw":
            return None
        studio = getattr(self, "job_studio", None) or self.studio
        keep = getattr(studio, "last_phase_keep", None)
        f = Path(keep) / "progress.json" if keep else None
        if f is None or not f.exists():
            return None
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        studio.last_phase_keep = None   # 同じ回を 2 度置かない
        total, need, left = got.get("total", 0), got.get("need", 0), list(got.get("left") or [])
        if got.get("no"):
            # 進みの欄と同じ「工程 i/N「名前」」で出す。累計の数（描いた絵の数）で出すと、欄の番号と食い違った
            head = f"止めました（工程 {got['no']}/{need}「{got.get('step') or got.get('phase', '')}」で止めました）"
        else:   # 番号を書いていない前の版の記録
            head = f"止めました（工程 {total} で止めました）"
        hid = False   # 隠したレイヤーを置いたか。1 枚目の絵が描ける前に止めた回は置く絵が無い
        visible_at_stop = None
        try:
            if got.get("image") and self.canvas.layers:
                # 止めた所までの絵は検品を通っていないので、キャンバスに出さず、工程の絵と同じく隠したレイヤーにだけ置く
                from atelier.ui.phase_display import hidden
                pairs = [(nm, im) for nm, im in zip(got.get("names", []), got.get("images", [])) if not hidden(nm)]
                shown = self._work_layer_shown()
                # 筆で描いてきた Pro のレイヤーがあれば、止めた瞬間の見え方のまま残す。筆は動かさない。
                # 元に戻すの手は新しく積まず、この回の初めの 1 手にまとめる（_put_pro_final の stopped）。隠したレイヤーもその 1 手で外れる。
                # そろえる絵はラフ画・アタリより後の工程の最後の絵（canvas_image）。ラフ画・アタリの絵は線のレイヤーの線そのものなので、
                # 線画などに写さない（stopped は線のレイヤーを書き換えず、塗りのレイヤーがあるときだけ違う所を置く）
                pic = got.get("canvas_image") or got["image"]
                kept_layers = self._pro_live()
                # 道具で描いた回は、模型の工程の絵を隠したレイヤーにも貼らない（道具が描いた所までをそのまま残す）
                kept_layers = kept_layers or getattr(self, "_pro_tool_used", False) or self._pro_tool_turn()
                if self.settings.get("result_place") != "別ファイル" and kept_layers:
                    if self._put_pro_final(pic, replace=False, reveal=False, stopped=True):
                        # The GUI can show partially replayed strokes from
                        # multiple layers. The worker PNG is a different image.
                        visible_at_stop = self.canvas.flatten().copy()
                if not shown and not kept_layers:
                    # 工程の絵をまだキャンバスに置いていない回は、隠したレイヤーを足す前の並びを 1 手として積む。
                    # 積まないと、元に戻すの 1 回で前の絵を開く前まで戻り、隠したレイヤーも黙って消えた
                    self.canvas.snapshot_all()
                if not kept_layers:
                    # 累計が 0 の回は今の工程の番号を出す
                    snapshots = [(f"工程 {k}: {nm}", im) for k, (nm, im) in enumerate(pairs, 1)]
                    snapshots.append((f"止めた所までの絵（工程 {total or got.get('no') or 1}「{got.get('phase', '')}」）", got["image"]))
                    self.canvas.add_phase_layers(snapshots)
                    hid = True
                    self._refresh_layers()
        except (OSError, ValueError) as e:
            self.say(f"止めた所までの絵をレイヤーに置けませんでした（{e}）")
        if visible_at_stop is not None:
            self._keep_stopped_preview(f.parent, visible_at_stop)
        # 要る工程の数と累計は進み具合の欄の 1 行（工程 i/N 名前　累計 m 工程）にだけ出す。同じ数を文にして会話に重ねない
        self.say(head)
        self.say("残った崩れ: " + ("、".join(left[:5]) if left else "この工程はまだ検品していません"))
        return head, (f"残った崩れ {len(left)} 件。" if left else "") + self._work_note(hidden=hid)

    def _work_layer_shown(self) -> bool:
        """Pro モードで描けた工程の絵を置いたレイヤー（工程ごとの Pro のレイヤーか、前の版の作業用のレイヤー）が、今のキャンバスにあるか"""
        if hasattr(self, "_pro_live") and self._pro_live():
            return True
        return getattr(self, "_work_layer", None) is not None and self._work_layer in self.canvas.layers

    def _work_note(self, hidden: bool = True) -> str:
        """止めた・通らなかった回に、キャンバスに何が残っているかを 1 文で言う。
        hidden=False は隠したレイヤーを置かなかった回（1 枚目の絵が描ける前に止めた）。置いていないレイヤーを指さない"""
        live = self._pro_live() if hasattr(self, "_pro_live") else {}
        if live:
            names = [l.name for l in self.canvas.layers if any(l is x for x in live.values())]
            return f"描けた工程までの絵はレイヤー「{'・'.join(names)}」にあります（元に戻すで消せます）"
        if getattr(self, "_work_layer", None) is not None and self._work_layer in self.canvas.layers:
            return f"描けた工程までの絵は一番上のレイヤー「{self._work_layer.name}」にあります（元に戻すで消せます）"
        if not hidden:
            return "キャンバスは元のままです。止めるまでに描けた工程の絵はありません"
        return "キャンバスは元のままです。止めた所までの絵は隠したレイヤーにあります"

    def _keep_stopped_preview(self, keep: Path, visible):
        """表示中の筆運びを作業フォルダにだけ残す。未検品の絵は作品にしない。"""
        from PySide6.QtCore import QIODevice, QSaveFile

        stream = QSaveFile(str(keep / "stopped-preview.png"))
        if not stream.open(QIODevice.WriteOnly) or not visible.save(stream, "PNG") or not stream.commit():
            self.say(f"止めた所までの表示を作業フォルダーに残せませんでした（{stream.errorString()}）")

    def _on_fixed(self, path: str):
        """赤ペン・選択範囲の直しの結果は、一番上の新しいレイヤーにだけ置いて選ぶ。描いた絵の履歴・ライブラリーには載せない
        （レイヤーを消せば何も残らない）。崩れが見つかっても隠さずに見せ、崩れは会話に書いて判断を利用者に渡す"""
        self.batch.append(path)
        lost = getattr(getattr(self, "job_studio", None) or self.studio, "last_fix_lost", None)
        if len(self.batch) == 1 and lost:   # 描く回と同じく、伝わらなかった語を知らせて言い換えられるようにする（案を並べる回も同じ指示なので 1 回だけ）
            self.say("模型に伝わらなかった言葉: " + "、".join(lost))
        if getattr(self, "_picking", False):   # 案を並べて選ぶ回は、選ばれるまでレイヤーに置かない。印も残す
            self._fix_cands.append(path)
            self._pick_paths.append(path)
            box = getattr(self, "_pick_box", None)
            if box is not None:
                box.add(self._fix_view(path))   # 直せた案から順に、選ぶ窓に足す
            return
        self._apply_fix(path)

    def _apply_fix(self, path: str):
        """直しの結果 1 枚を、直した所だけのレイヤーにして置き、印を消す"""
        bad = getattr(getattr(self, "job_studio", None) or self.studio, "last_flaws", [])
        n = getattr(self, "_fix_count", 0) + 1
        self._fix_count = n
        placed = False   # 直しのレイヤーをこのキャンバスに置いた（絵の履歴に 1 つ積んだ）か
        try:
            before = len(self.canvas.layers)
            if self._put_fix(path, f"赤ペンの直し {n}" + ("（崩れあり）" if bad else "")) and len(self.canvas.layers) > before:
                self.canvas.layers[-1].redpen = True   # 消したら何も残さない直しのレイヤーの印
                placed = True
        except (OSError, ValueError) as e:
            self.say(f"直しをレイヤーに置けませんでした（{e}）")
        finally:
            if self.settings.get("result_place") != "別ファイル":   # 別ファイルで開くときは、開く側がこの絵を読む
                Path(path).unlink(missing_ok=True)   # 置いたあとは保存先にも残さない（絵はレイヤーの中にある）
        # 直しが済んだら印は消す（残ると、いつまでも絵の上に赤い線が残った）。消した印は元に戻すで戻せる
        only = getattr(self, "_fix_only", 0)
        pen = self.canvas.redpen
        marks0 = len(pen.marks)
        if only:   # 印 1 つだけを直したときは、その印だけを消してほかの印を戻す
            pen.remove(only)
            self._end_fix_only(removed=only)
        else:
            # 直しに使った印（見えている印）だけを、後ろの番号から 1 つずつ消す。前は印の数だけ undo を呼んでいたが、
            # undo は「最後の操作を戻す」ので、直す前に 1 つずつ消した印を戻して残し、次の直しでその所まで直した。
            # 隠した印は直していないので、隠したまま残す
            for i in reversed(pen.shown()):
                pen.remove(i)
        # 直しのレイヤーを置くことと印を消すことを、印の操作の並びに 1 つの操作として積む。直したあとの Ctrl+Z 1 回で、
        # 直しのレイヤーが外れ、直しに使った印が指示ごと戻る（直す前に描いた・消した・隠した印は、そのあとの Ctrl+Z で戻る）
        pen.end_fix(marks0 - len(pen.marks), placed)
        self._refresh_layers()
        for f in bad:
            self.say(f"崩れ: {f}")
        whole = getattr(getattr(self, "job_studio", None) or self.studio, "last_whole", {}) or {}
        if whole.get("left"):   # 全体の確かめは 1 回だけ測って知らせる（直し直しには繋げない）
            self.say(whole["note"])

    # ---- 案を並べて選ぶ（Select モード）----
    def _proposals(self) -> int:
        """提案数。Select モードのときだけ効く。AI モードとPro モードは 1（今までどおり）"""
        from atelier.app.settings import SELECT
        return max(2, self.proposal_spin.value()) if self.settings.get("draw_way") == SELECT else 1

    def _sync_proposals(self):
        """提案数の欄は Select モードのときだけ出す（ほかの描き方では効かないので、見せない）"""
        from atelier.app.settings import SELECT
        on = self.way_pick.currentData() == SELECT
        self.proposal_spin.setVisible(on)
        self.proposal_label.setVisible(on)
        # 描き方で使わない欄は出さない。Select モードは提案数の案を描くので、描く枚数は使わない
        self.ai_panel.count_spin.setVisible(not on)
        self.count_label.setVisible(not on)
        self.button.setToolTip("案を並べ、採用後の指示はその絵から続けます。別の絵は新規キャンバスから始めます（Enter）" if on else "AI で描く（Enter）")

    def _drop_fix_cands(self):
        """採用されなかった直しの案を保存先から消す（赤ペンの直しは、レイヤーのほかに何も残さない）"""
        for p in getattr(self, "_fix_cands", []):
            Path(p).unlink(missing_ok=True)
        self._fix_cands = []

    def _open_pick(self, total: int, fix: bool, text: str):
        """案を選ぶ窓を、描き始めたときに出す。案は描けた物から _on_proposal・_on_fixed が足す。
        窓はほかの操作を止めない。選んだときの続き（_on_pick）に要る物を、描き始めたときの形で覚えておく"""
        from atelier.panels.proposal_dialog import ProposalDialog
        self._pick_paths, self._pick_prompts = [], {}
        mode = self.mode.currentIndex()
        self._pick_ctx = dict(fix=fix, mode=mode, only=getattr(self, "_fix_only", 0), text=text,
                              size=tuple(self.size_pick.currentData()) if mode == 0 else None,
                              document=self.canvas.document_epoch)
        box = ProposalDialog(total, fix=fix, parent=self, on_preview=self._pick_preview)
        box.setObjectName("proposalBox")
        box.chosen.connect(self._on_pick)
        self._pick_box = box
        box.show()
        return box

    def _pick_preview(self, image):
        """選ぶ窓で押した案を、キャンバスにも大きく出す。筆で見せている途中の絵は止めてから出す（上書きされないように）"""
        player = getattr(self, "_phase_player", None)
        if player is not None and image is not None:
            player.finish()
        self._show_pick_view(image)

    def _show_pick_view(self, image):
        """選んでいる案を、レイヤーの上に表示だけで重ねる（None で外す）。レイヤー・元に戻すの記録・保存する絵には入れない。
        採用するまで元の絵を変えないため、画素は書き込まず、場面の表示用の部品にだけ置く"""
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QGraphicsPixmapItem
        item = getattr(self, "_pick_view", None)
        if image is None:
            if item is not None:
                item.setVisible(False)
            return
        scene = self.canvas.scene()
        if item is None or item.scene() is not scene:
            item = QGraphicsPixmapItem()
            item.setZValue(1e8)   # レイヤー（並びの番号）より上、選択や筆の輪（1e9 前後）より下
            item.setTransformationMode(Qt.SmoothTransformation)
            scene.addItem(item)
            self._pick_view = item
        w, h = self.canvas.size_px()
        item.setPixmap(QPixmap.fromImage(image).scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        item.setVisible(True)

    def _close_pick(self):
        """選ぶ窓を片付ける。キャンバスに重ねて見せていた案も外す"""
        box, self._pick_box = getattr(self, "_pick_box", None), None
        self._picking = False
        self._show_pick_view(None)
        if box is not None:
            box.dismiss()
        return box

    def _discard_document_fix_candidates(self):
        """Discard Select repairs whose source document is being replaced."""
        if getattr(self, "_pick_box", None) is None or not self._pick_ctx["fix"]:
            return
        if self.thread is not None and self.job_kind == "fix":
            self._halt("別の絵を開いたので直しを止めました")
        self._close_pick()
        self._drop_fix_cands()
        if getattr(self, "_fix_only", 0):
            self._end_fix_only()

    def _dismiss_pick(self):
        """選ぶ窓を開いたまま次の作業を始めたとき。どれも採用しなかった扱いで片付ける（描いた案は履歴に残っている）。
        「どれも採用しない」を押したときと同じく、描く仕事が作った白紙がそのままなら前の絵に戻す。
        戻さないと、続けて始めた加工が前の絵ではなく白紙に掛かった（新しく描く回は、戻したあとで白紙にし直す）"""
        if getattr(self, "_pick_box", None) is None:
            return
        self._close_pick()
        self.back_from_blank()
        self._drop_fix_cands()

    def _pick_settle(self):
        """案を描く回が終わった（描き終えた・止めた・落ちた）。まだ描いていない案の空の枠を外し、描けた案だけを選べる形で残す。
        1 枚も無ければ窓を片付ける"""
        box = getattr(self, "_pick_box", None)
        if box is None:
            return
        box.settle()
        if not box.ready():
            self._dismiss_pick()
            return
        row = box.list.currentRow()
        if 0 <= row < box.ready():
            self._pick_preview(box.images[row])   # 描き終わりに外した重ね絵を戻し、選んでいる案をキャンバスに出し続ける

    def _on_proposal(self, prompt: str, path: str):
        """案が 1 枚描けた。キャンバスには置かず、履歴と選ぶ窓に足す。
        案は小さく粗い下見なので、ライブラリーと描いた絵の記録には入れない（入るのは、採用して仕上げた 1 枚）"""
        self.batch.append(path)
        self._pick_paths.append(path)
        self._pick_prompts[path] = prompt
        self.batch_items.append(self.activity.add(path, prompt))
        box = getattr(self, "_pick_box", None)
        if box is not None:
            box.add(path)
        if prompt:
            self.last_model_prompt = prompt
            self.inspect_prompt = prompt
            self._entry_tip()
        if len(self.batch) == 1 and getattr(self.studio, "last_lost", None):   # 同じ頼みの案なので、知らせるのは 1 回だけ
            self.say("模型に伝わらなかった言葉: " + "、".join(self.studio.last_lost))

    def _fix_view(self, path: str):
        """直しの案を、今の絵に重ねた見た目（選ぶ窓に出す絵）にする"""
        from PySide6.QtGui import QImage, QPainter
        view = self.canvas.flatten().copy()
        q = QPainter(view)
        q.drawImage(0, 0, QImage(path).scaled(view.size()))
        q.end()
        return view

    def _select_canvas_base(self):
        """Continue only while the adopted layer belongs to this canvas."""
        anchor_ref = getattr(self, "_select_anchor", None)
        anchor = anchor_ref() if anchor_ref is not None else None
        if anchor is None or not any(layer is anchor for layer in self.canvas.layers):
            self._select_anchor = None
            return None
        return qimage_to_pil(self.canvas.flatten())

    def _on_pick(self, how: str, i):
        """選ぶ窓で、採用する・やり直す・どれも採用しないを選んだ。描いている途中なら、残りの案を描くのを止めてから進める"""
        from atelier.panels.proposal_dialog import ADOPT, CONTINUE, REDO, label
        if getattr(self, "_pick_box", None) is None:
            return
        ctx = self._pick_ctx
        fix, only = ctx["fix"], ctx["only"]
        paths = list(self._pick_paths)
        if self.thread is not None:   # 残りの案は描かない。止めた回から遅れて届く絵は捨てる（_stale）
            self._halt("案を選んだので、残りの案は描きません")
            self.statusBar().showMessage("残りの案を描くのを止めました", 4000)
        self._close_pick()
        if how in (ADOPT, CONTINUE) and i is not None and 0 <= i < len(paths):
            if fix:
                if only and not getattr(self, "_fix_only", 0):
                    self._fix_only, self._fix_hid = only, []   # 描き終えて印を戻したあとでも、直した印だけを消す
                self._fix_cands.remove(paths[i])
                self._apply_fix(paths[i])
                self.say(f"{label(i)}を採用しました。直したい所は赤ペンで囲んで指示を書くと、また案を並べます。満足ならこれで完成です")
            else:
                self._adopt(paths[i], label(i), branch=how == CONTINUE)
        elif how != REDO:
            if not fix:
                self.back_from_blank()   # どの案も採用しなければ、描く仕事が作った白紙を前の絵に戻す（キャンバスは元のまま）
            self.say("どの案も採用しませんでした。" + ("赤ペンの印は残しています" if fix else "描いた案は履歴に残っています"))
        self._drop_fix_cands()
        if getattr(self, "_fix_hid", None):
            self._end_fix_only()
        if how != REDO:
            return

        def again():
            if fix and ctx["document"] != self.canvas.document_epoch:
                return
            self.mode.setCurrentIndex(ctx["mode"])   # ラフから描いた回は終わると「新規」に戻るので、同じ描き方に戻してから描く
            if fix and only and only <= len(self.canvas.redpen.marks):
                self._begin_fix_only(only)
            self._draw_now(ctx["text"])
        QTimer.singleShot(0, again)

    def _adopt(self, path: str, name: str, *, branch: bool = False):
        """採用した案を、頼まれた大きさに仕上げてからキャンバスに置く。仕上げは裏で回し、進みを出す（止められる）。
        もう頼まれた大きさの案（ラフから描いた案など）は、そのまま置く"""
        from PySide6.QtGui import QImageReader
        from atelier.app.window.jobs import fresh_stop
        ctx = self._pick_ctx
        size = ctx["size"]
        prompt = self._pick_prompts.get(path, "")
        have = QImageReader(path).size()
        if size is None or (have.width(), have.height()) == tuple(size) or self.thread is not None:
            self._adopted((path, ""), name, path, ctx, prompt, branch=branch)
            return
        studio = self.studio
        self.say(f"{name}を採用しました。{size[0]}×{size[1]} に仕上げます")
        self.activity.begin(ctx["text"], "仕上げ")
        self.activity.status(f"{name}を仕上げています")
        self.before_heavy(getattr(studio, "painter", None))
        self._adopting = path

        def work(on_step):
            task = self.task
            return studio.finish_proposal(path, prompt, size, on_status=task.status.emit, on_step=on_step)
        fresh_stop(studio)   # 残りの案を止めたときに立てた旗を戻す（Task は描き手の旗までは戻さない）
        self._run_task(work, lambda got: self._adopted(got, name, path, ctx, prompt, branch=branch))

    def _adopted(self, got, name: str, small: str, ctx: dict, prompt: str, *, branch: bool = False):
        """採用した案（仕上げた絵）をキャンバスに置き、描いた絵として履歴・ライブラリー・記録に入れる"""
        path, note = str(got[0]), got[1]
        self._adopting = None
        if ctx["document"] != self.canvas.document_epoch:
            # The result belongs to the document that offered this choice.
            # Retain its finished PNG in history without touching the active art.
            if path != small:
                self.batch_items.append(self.activity.add(path, prompt))
            msg = "別の絵を開いたので、仕上げた案はキャンバスに置かず履歴に残しました"
            self.say(msg)
            self._end(msg)
            return
        self.images.append(path)
        self._record_result(path)
        cur = self.mode.currentIndex()
        placed = False
        old_top = self.canvas.layers[-1] if self.canvas.layers else None
        try:
            if cur != ctx["mode"]:   # 置き方（置き換えるか重ねるか）は、描き始めたときの描き方で決める
                self.mode.blockSignals(True)
                self.mode.setCurrentIndex(ctx["mode"])
            self.place(path)
            placed = True
            top = self.canvas.layers[-1] if self.canvas.layers else None
            if top is not None and top is not old_top:
                from weakref import ref
                self._select_anchor = ref(top)
        except (OSError, ValueError) as e:
            self.say(f"絵をキャンバスに置けませんでした（{e}）。履歴から押すと出せます")
        finally:
            if cur != ctx["mode"]:
                self.mode.setCurrentIndex(cur)
                self.mode.blockSignals(False)
        if path != small:   # 仕上げた絵を履歴に足す（仕上げる前の小さい案は、もう履歴にある）
            self.batch_items.append(self.activity.add(path, prompt))
        for row in range(self.history.count()):
            if self.history.item(row).data(Qt.UserRole) == path:
                self.history.setCurrentRow(row)
                break
        self._record()
        item = self.library.add_work(path)
        if item:
            self.library_panel.add(item)
            self.library_keep_layers(path)
            self.library_follow_canvas(path)
        from atelier.ai import finishers
        self.run_io(lambda: finishers.embedded(path) or finishers.embed(path, finishers.sidecar(path)), lambda _v: None, "ライブラリーへ保存")
        if note:
            self.say(note)
        if branch and placed:
            self.say(f"{name}を採用しました。この案を元に次の案を描きます")
        else:
            self.say(f"{name}を採用しました。直したい所は赤ペンで囲んで指示を書くと、また案を並べます。満足ならこれで完成です")
        if self.activity.started is not None:
            self.activity.end(f"{name}を置きました", None, record=False)
        self.notify(f"{name}を置きました", "info" if note else "ok",
                    note or "キャンバスに出しました（元に戻すで前の絵に戻せます）")
        self._end(f"{name}を置きました")
        if branch and placed:
            from PySide6.QtGui import QImage
            image = QImage(path)
            if image.isNull():
                self.say("採用した案を読み込めず、次の案を描けませんでした")
                return
            base = qimage_to_pil(image)

            def next_round():
                if self.thread is None and self._placed == path and self._proposals() > 1:
                    self.mode.setCurrentIndex(1)
                    self._draw_now(ctx["text"], proposal_base=base)

            QTimer.singleShot(0, self, next_round)

    def show_final(self):
        """描き終えたら、1 枚目の絵をキャンバスに出して履歴で選ぶ。途中の絵（重ねた下描き）は必ず消す。
        途中の絵の知らせが絵の知らせより後に届くと、仕上がった絵の上に途中の絵が残り、出来た絵が見えなかった"""
        if not self.batch or self.job_kind != "draw" or self.pin_action.isChecked() or getattr(self, "_picking", False):
            return
        path = self.batch[0]
        if getattr(getattr(self, "job", None), "pro_terminal_deferred_path", None) == path:
            return
        if self._phases_asked():   # 聞いて止まった回の途中の絵はキャンバスに出さない（隠したレイヤーにだけ置いてある）
            return
        if getattr(getattr(self, "_worker", None), "sheets_kept", False):
            # 最後の枚も作業として残してから、1 枚目をその工程のレイヤーごと出す。最後の枚に利用者が足した物があれば、
            # その枚を出したままにする（1 枚目に替えると、足した物が消えたように見える。B-710）
            added = self._pro_added(self._pro_live())
            self._keep_sheet()
            if added:
                path = self.batch[-1]
            else:
                self.show_history_image(path)
        elif getattr(self, "_placed", None) != path:
            self.place(path)
        for row in range(self.history.count()):
            if self.history.item(row).data(Qt.UserRole) == path:
                self.history.setCurrentRow(row)
                break

    def finish(self):
        if self._stale():
            return
        if getattr(getattr(self, "_worker", None), "record_by_window", False):
            self._worker._drop_resumed()   # 終わりまで描いた。描けなかった枚の記録も、前と同じくここで片付ける
        try:
            self._finish()
        except Exception as e:   # noqa: BLE001  終わりの片付けで落ちても、窓を「描いている途中」のまま残さない
            self._end_after_crash("描き終わりの片付け", e)

    def _end_after_crash(self, where: str, e: BaseException):
        """描き終わり・裏の処理の受け取りが落ちたときの片付け。落ちた所から先の _end が走らないと、
        進みの欄は工程の途中のまま、描くボタンは押せず、裏の糸も残って、閉じるとアプリごと落ちた"""
        from atelier.app import debug_log as debuglog
        self.job_trace = debuglog.exception(where, e)
        why = f"{where}でうまくいきませんでした（{e}）。描けた絵は履歴から押すと出せます"
        self.say(why)
        self.notify(why, "error", "")
        self._end(why)

    def _finish_saved_plus(self):
        """保存の完了と検品の合否は別。崩れと読めなかった検品も分けて伝える。"""
        if self.job_kind != "draw" or not self.batch or self._phases_asked():
            return False
        from atelier.ai.finishers import embedded

        metas = [embedded(path) for path in self.batch]
        if not all(meta.get("drawing_route") == "plus" and meta.get("interim") is False
                   and isinstance(meta.get("plus_review"), dict) for meta in metas):
            return False
        reviews = [meta["plus_review"] for meta in metas]
        if not all(isinstance(row.get(key), list) and all(isinstance(note, str) for note in row[key])
                   for row in reviews for key in ("defects", "unknown")):
            return False
        defects = list(dict.fromkeys(note for row in reviews for note in row["defects"]))
        unknown = list(dict.fromkeys(note for row in reviews for note in row["unknown"]))
        n = len(metas)
        result = "保存しました" if n == 1 else f"{n} 枚保存しました"
        notes = []
        recovered = False
        if defects:
            result += "（崩れあり）"
            notes.append("残った崩れ: " + "、".join(defects[:5]))
            defective = {p for p, row in zip(self.batch, reviews) if row["defects"]}
            saved = defective & {row["path"] for row in self.library.unfinished()}
            recovered = bool(saved)
            if saved:
                notes.append(f"{len(saved)} 枚を未完成の印を付けてライブラリーの作品に並べました")
            if saved != defective:
                notes.append("ライブラリーに登録できなかった絵は、履歴から確認できます")
        else:
            result += "（品質は未確認）"
        if unknown:
            notes.append("確認できなかったこと: " + "、".join(unknown[:5]))
        job = getattr(self, "job", None)
        if getattr(job, "reasons", None) and len(getattr(job, "seeds", ())) > 1:
            notes.append("描けなかった枚: " + "、".join(job.reasons[:3]))
            self._debug_failure(result, "\n".join(job.reasons), getattr(job, "trace", ""))
        detail = "。".join(notes)
        self.activity.end(result, None, record=False)
        self.say(result + ("。" + detail if detail else ""))
        self.notify(result, "error" if defects else "info", detail,
                    on_click=self.library_panel.show_unfinished if recovered else None)
        self._end(result)
        return True

    def _finish(self):
        try:
            self._finish_told()
        finally:
            self.finer_next()   # 2 枚目を描いている間に描き終えた絵の画素を、ここで増やす

    def _finish_told(self):
        self._show_model()   # おまかせで選んだ模型を出す
        self.show_final()
        # 案を並べて選ぶ回は、選ぶ窓がもう出ている。空の枠を外し、選ぶのを待つ（窓は操作を止めないので、ここでは待たない）
        picking = getattr(self, "_pick_box", None) is not None and self.job_kind in ("draw", "fix")
        if picking:
            self._pick_settle()
        if getattr(self, "_fix_hid", None):   # 直しが置かれずに終わったときも、隠した印を戻す
            self._end_fix_only()
        if not picking:   # 案を並べる回は、案のやり直しで同じ白紙から描けるように白紙の控えを残す
            if self.job_kind == "draw" and not self.batch:
                self.back_from_blank()   # 1 枚も描けずに終わった回は、描く仕事が作った白紙を前の絵に戻す
            self._blank_turn = None
        if self.job_kind == "draw" and self.mode.currentIndex() == 1:
            # ラフから描き終えたら「新規」に戻す。キャンバスはもう AI の絵に置き換わっているので、「ラフから」のままだと
            # 次の頼みが前に描いた絵を下描きにして描かれ、新しい頼みが前の絵に引っ張られた。もう一度ラフから描くときは選び直す
            self.mode.setCurrentIndex(0)
            self.say("次の頼みは「新規」で描きます（今の絵を下描きにするときは「ラフから」を選び直します）")
        n = len(self.batch)
        if picking:
            job = getattr(self, "job", None)
            if getattr(job, "reasons", None):
                self.say("描けなかった案: " + "、".join(job.reasons[:3]))
            result = f"{n} 案を描きました"
            self.activity.end(result, None, record=False)
            self.say(result + "。採用する 1 枚を選んでください")
            self.notify(result, "ok", "案を選ぶ窓で、採用する 1 枚を選べます")
            self._end(result)
            return
        if self._finish_saved_plus():
            return
        fixed = self.job_kind in ("fix", "chibi")
        bad = getattr(getattr(self, "job_studio", None) or self.studio, "last_flaws", []) if self.job_kind == "fix" else []
        result = ("直しを重ねました（崩れあり）" if bad else "直しを重ねました") if fixed else \
            f"{n} 枚描きました" if n > 1 else "描けました"
        if bad:   # 崩れがあったときだけ絵の説明に足す（「描けました」は絵を見れば分かる）
            for it in self.batch_items:
                it.setToolTip(f"{result}\n{it.toolTip()}")
        studio = getattr(self, "job_studio", None) or self.studio
        undone = self._phases_undone()
        unverified = undone and getattr(studio, "last_passed", None) is None
        if undone:   # Pro モードで検品を通らなかった回は「描けました」と出さない（出来たかは利用者が決める）
            result = "未完成です（崩れが残っています）"
            bad = list(getattr(studio, "last_left", []) or [])
            if unverified:
                result = "未完成です（検品結果を確認できません）"
            elif not bad:
                bad = ["検品を通っていません"]
        job = getattr(self, "job", None)
        # AI モード・おまかせ・2 段で、検品を通らなかった絵・検品できなかった絵も「描けました」「できました」と出さない
        # （出来たかは利用者が決める）。絵はキャンバスに出したまま、残った崩れを先に書く。枚ごとの結果は jobs.Job.checks
        failed = [] if undone or self.job_kind != "draw" else \
            [left or ["検品を通っていません"] for passed, left in (getattr(job, "checks", None) or ()) if passed is False]
        if failed:
            result = "未完成です（崩れが残っています）" if n <= 1 else f"{n} 枚のうち {len(failed)} 枚は検品を通っていません"
            bad = [b for left in failed for b in left]
        asked = len(getattr(job, "seeds", ()) or ())
        if not fixed and getattr(job, "reasons", None) and asked > 1:
            # 1 枚が描けなくても残りは描いた。何枚描けたか、描けなかった理由を先に知らせる
            result = f"{asked} 枚のうち {job.drawn} 枚描きました"
            self.say(result + "。描けなかった枚: " + "、".join(job.reasons[:3]))
            self._debug_failure(result, "\n".join(job.reasons), getattr(job, "trace", ""))
        self.activity.end(result, None, record=False)
        if undone:
            ask = getattr(studio, "last_asked", None) or {}
            # Automatic local recovery already tried the allowed repairs. A
            # saved legacy policy cannot skip QC, discard the drawing, or
            # require the user to pick a repair. Show only its reason and
            # leave the exact checkpoint available through ordinary Resume.
            held = bool(ask.get("key") and self.offer_paused(key=ask["key"], quiet=True))
            phase = ask.get("phase")
            how = f"。「{phase}」で" + ("作業を保留しました" if held else "止めました") if phase else ""
            self.say((result if unverified else "未完成です。残った崩れ: " + "、".join(bad[:5])) + how)
        elif failed:
            self.say(("未完成です" if n <= 1 else result) + "。残った崩れ: " + "、".join(bad[:5]))
        else:
            self.say(result if fixed else f"{n} 枚描きました。履歴から選べます" if n > 1 else "描きました")
        placed = (f"1 枚目をキャンバスに出しました。ほかの {n - 1} 枚は履歴を押すと出ます" if n > 1
                  else "キャンバスに出しました（元に戻すで前の絵に戻せます）")
        if n == 1 and getattr(job, "pro_terminal_deferred_path", None) == self.batch[0]:
            placed = "履歴に保存しました。編集したキャンバスは変更していません。"
        self.notify(result if fixed or undone or failed else "描けました", "error" if bad or unverified else "ok",
                    (f"崩れ {len(bad)} 件。一番上のレイヤーに置きました。見て決めてください" if bad else
                     "新しいレイヤーに重ねました。見て決めてください") if fixed else
                    (f"崩れ {len(bad)} 件。検品を通っていません。" + placed if failed
                     else "検品結果を確認できません。" + self._work_note() if unverified
                     else placed if n > 1
                     else f"崩れ {len(bad)} 件。検品を通っていません。" + self._work_note() if undone
                     else placed),
                    on_click=lambda: (self.panels["history"][0].show(), self.activity.tabs.setCurrentIndex(0)))
        self._end("未完成" if undone or failed else "できました")
        if getattr(job, "resume", False):   # 続きが終わっても、ほかの続き（まだ描いていない枚など）が残っていれば「再開」を出し直す
            self._offer_after_resume(ask["key"] if undone and held else None)
        elif getattr(job, "held", None) and not undone:   # 最後の枚は描けても、途中の枚が保留で残っている（B-742）
            self.offer_paused(quiet=True)

    def make_chibi(self):
        """今の絵を、ちびキャラ（頭の大きなデフォルメ）に描き直して、新しいレイヤーに重ねる"""
        from PIL import Image
        from atelier.ai import post_effects as postfx
        if self.busy("ちびキャラ"):
            return
        st = self.check_ai()
        if not st["image"]:
            self.notify("AI が使えません", "error", st["reason"])
            return
        self.feature_tour("chibi")
        base = qimage_to_pil(self.canvas.flatten())
        full = Image.new("L", base.size, 255)
        self._start_effect_job("ちびキャラにする", "chibi", Job(self.studio, postfx.CHIBI_NOTE, self.ai_panel.seeds()[:1], base=base,
                                                              strength=0.7, style=postfx.CHIBI_TAGS,
                                                              regions=[(full, postfx.CHIBI_NOTE)], check=False))

    def make_lineart(self):
        """今の絵から線だけを取り出した線画を、新しいレイヤーに重ねる（元の絵は残す）"""
        from atelier.ai import post_effects as postfx
        self.feature_tour("lineart")
        src = qimage_to_pil(self.canvas.flatten())
        mask = self._region_mask()   # 囲んだときは囲みの中だけを線画にする（囲みの外は 1 画素も変えない）
        out = Path(self.settings.get("output_dir")) / time.strftime("%Y-%m-%d")
        path = out / f"{time.strftime('%Y%m%d-%H%M%S')}-lineart.png"

        def work():   # 線を取り出して書くのは裏の糸（832×1216 で 0.4 秒ほど固まった）
            out.mkdir(parents=True, exist_ok=True)
            line = postfx.lineart(src)
            (line if mask is None else self._clip_to_region(line, mask)).save(path)

        def done(err):
            if isinstance(err, BaseException):
                self.notify("線画にできませんでした", "error", str(err))
                return
            self.put_result(str(path), "線画")
            self.activity.add(str(path), "線画")
            self.notify("線画にしました", "ok", "新しいレイヤーに重ねました。元の絵は下に残っています")
        self.statusBar().showMessage("線画にしています…")
        self.in_background(work, done)

    def make_pixel(self, long: int = 128, colors: int = 24):
        """今の絵をドット絵にして、新しいレイヤーに重ねる。小さいドット絵（1 ドット 1 画素）も出力の置き場に残す"""
        from atelier.ai import post_effects as postfx
        self.feature_tour("pixel")
        img = qimage_to_pil(self.canvas.flatten())
        mask = self._region_mask()   # 囲んだときは囲みの中だけをドット絵にする
        out = Path(self.settings.get("output_dir")) / time.strftime("%Y-%m-%d")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        small = out / f"{stamp}-pixel.png"
        big = out / f"{stamp}-pixel-view.png"

        def work():   # 減色と書き出しは裏の糸（832×1216 で 1.7 秒固まった）
            dots = postfx.pixel_art(img, long=long, colors=colors)
            out.mkdir(parents=True, exist_ok=True)
            dots.save(small)
            view = postfx.enlarge(dots, img.size)
            (view if mask is None else self._clip_to_region(view, mask)).save(big)
            return dots.size

        def done(got):
            if isinstance(got, BaseException):
                self.notify("ドット絵にできませんでした", "error", str(got))
                return
            dw, dh = got
            self.put_result(str(big), "ドット絵")
            self.activity.add(str(small), f"ドット絵 {dw}×{dh}・{colors} 色")
            self.notify("ドット絵にしました", "ok", f"{dw}×{dh} ドット・{colors} 色。元の大きさの絵は履歴にあります")
        self.statusBar().showMessage("ドット絵にしています…")
        self.in_background(work, done)

    def _start_effect_job(self, label: str, kind: str, job):
        """加工の仕事（作ってある job）を裏の糸で始める。
        描く仕事を始める AiDrawingMixin._start_job(text) とは別の名前にする。同じ名前だと、窓では並びの先にある
        描く方だけが残り、ここを呼んだ加工は引数が合わずに落ちて、押しても始まらなかった"""
        self.say(label, "あなた")
        self.button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.activity.begin(label, kind)
        self._dismiss_pick()
        self.batch, self.batch_items, self.job_kind = [], [], kind
        self._pro_reset()   # 前の回の Pro のレイヤーに、この回の絵を入れない
        self.before_heavy(getattr(getattr(job, "studio", None), "painter", None))
        self.thread = QThread()
        self.job = self._worker = job
        job.moveToThread(self.thread)
        self.thread.started.connect(job.run)
        job.status.connect(self.on_status)
        job.preview.connect(self.show_preview)
        if hasattr(job, "base_thumb"):
            job.base_thumb.connect(self._stash_base)
        self._record_job(job)
        job.one.connect(self.on_one)
        job.done.connect(self.finish)
        job.failed.connect(self.fail)
        self.gc_guard()
        self.thread.start()

    def upscale_canvas(self):
        """今の絵を、レイヤーを分けたまま 2 倍の大きさにする（元に戻すの履歴は消えるので、先に保存を勧める）"""
        from atelier.ai import upscale
        if self.busy("2 倍に拡大"):
            return
        from atelier.ui import confirm
        cw, ch = self.canvas.size_px()
        if cw * ch * 4 > confirm.BIG_UPSCALE_PX and confirm.ask(
                self, "upscale_big", "大きな絵の拡大", f"拡大すると {cw * 2}×{ch * 2} になります。時間がかかり、メモリも多く使います。",
                [("go", "拡大する")]) != "go":
            return
        if self.canvas.undo_stack:
            picked = confirm.ask(self, "upscale", "絵を 2 倍に拡大",
                                 "レイヤーはそのままで 2 倍にします。拡大すると「元に戻す」の履歴は消えるので、先に保存しておくと戻れます。",
                                 [("save", "保存してから拡大"), ("go", "拡大")])
            if picked == "save":
                if not self.save_project(wait=True):
                    return
            elif picked != "go":
                return
        layers = [(l.name, l.visible, l.opacity, qimage_to_pil_rgba(l.image)) for l in self.canvas.layers]
        current = self.canvas.current
        self.feature_tour("upscale")
        self.activity.begin("絵を 2 倍に拡大", "拡大")
        self.activity.status("描いています" + ("" if upscale.ready() else "（初めに拡大の部品 2.4MB を取ります）"))

        def work(on_step):
            from PIL import Image
            out = []
            for i, (name, visible, opacity, img) in enumerate(layers, 1):
                size = (img.width * 2, img.height * 2)
                if img.getchannel("A").getbbox() is None:   # 何も描いていないレイヤーは、模型に通さず広げるだけ
                    big = Image.new("RGBA", size, (0, 0, 0, 0))
                else:
                    big = upscale.upscale(img, 2, on_step=lambda a, n, i=i: on_step((i - 1) * 100 + a * 100 // n, len(layers) * 100))
                out.append((name, visible, opacity, big))
            return out, current
        self._run_task(work, self._upscaled)

    def _upscaled(self, result):
        from atelier.paint.canvas import Layer
        made, current = result
        from PySide6.QtGui import QImage
        layers = [Layer(name, qimage_from_pil(big).convertToFormat(QImage.Format_ARGB32_Premultiplied), visible, opacity)
                  for name, visible, opacity, big in made]
        self.canvas._reset(layers, current)
        self.dirty = True
        self.activity.end("拡大しました", None, record=False)
        w, h = self.canvas.size_px()
        self.notify("拡大しました", "ok", f"{w}×{h}・レイヤー {len(layers)} 枚のまま")
        self._end("拡大しました")

    def busy(self, what: str) -> bool:
        """裏で描いている間なら、押した物を始めずに理由を出して True。
        描いている糸を新しい糸で上書きすると、動いている QThread が消されてアプリごと落ちた（綺麗にする・広げる・三面図）"""
        if self.thread is None:
            return False
        self.notify(f"{what}は、今の絵を描き終えてから押してください", "info", "描いている間は、ほかの AI の作業を始めません。止めるなら「止める」を押します")
        return True

    def before_heavy(self, keep=None):
        """AI の重い作業を始める前に、落ちても失わないよう作業を自動保存し、使わない絵の模型をメモリから降ろす。
        描いている途中にアプリごと落ちる報告があった。落ちる前に保存しておけば、次の起動で戻すかを聞ける（offer_restore）。
        今の模型と直しの模型（_fix_cache）が両方メモリに残ると、2 つの模型の分だけメモリを使い、足りなくなった"""
        try:
            self.autosave()
        except Exception:   # noqa: BLE001  保存できなくても描くのは止めない
            pass
        for st in (getattr(self, "studio", None), getattr(self, "_fix_cache", None)):
            p = getattr(st, "painter", None)
            if p is None or p is keep or getattr(p, "model", None) == getattr(keep, "model", object()):
                continue
            loaded = getattr(p, "loaded", None)
            if callable(loaded) and loaded():
                p.unload()

    def _run_task(self, fn, then):
        if self.busy("この作業"):   # 呼び手が見落としても、動いている糸を上書きしない
            return False
        try:
            self.autosave()   # 落ちても失わないように（before_heavy と同じ理由）
        except Exception:   # noqa: BLE001
            pass
        self.thread = QThread()
        self.task = self._worker = Task(fn)
        self.stop_button.setEnabled(True)
        self.task.moveToThread(self.thread)
        self.thread.started.connect(self.task.run)
        self.task.status.connect(self.on_status)
        # lambda をそのままつなぐと、終わりの処理が裏の糸で走って画面を触る。Window の関数を通して画面の糸に戻す
        self._task_then = then
        self.task.done.connect(self._task_done)
        self.task.failed.connect(self.fail)
        self.button.setEnabled(False)
        self.gc_guard()
        self.thread.start()

    def _task_done(self, result):
        if self._stale():
            return
        then, self._task_then = getattr(self, "_task_then", None), None
        if then is not None:
            try:
                then(result)
            except Exception as e:   # noqa: BLE001  受け取りで落ちても、裏の糸とボタンを片付ける（finish と同じ）
                self._end_after_crash("結果の受け取り", e)
