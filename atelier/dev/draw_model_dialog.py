"""描画モデルの試作の窓（AtelIer Dev）。

利用者が選択範囲とレイヤーで対象を示し、「次の一筆を提案」で問い合わせる。候補はキャンバスに点線で重ねて見せるだけで、
「採用」を押したときだけ、状態を照らしてから既存の筆の道具で一筆を足す（元に戻すで戻せる）。
作画ログ（#328）は「記録を開始」を押したときだけ、選んだフォルダーに書く。
画面は最初は少なくし、説明はツールチップに置く。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QFileDialog, QGraphicsPathItem, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout)

from atelier.dev import draw_advisor, draw_log, draw_state, stroke_apply
from atelier.dev.draw_proposal import ADVICE, HOLD, STROKE, Proposal

_OVERLAY_Z = 1_000_000


class _Bridge(QObject):
    arrived = Signal(object, str, int)   # 提案か None、原因、何回目の問い合わせか


class DrawModelDialog(QDialog):
    def __init__(self, window, where: Path | None = None):
        super().__init__(window)
        self.main = window
        self.canvas = window.canvas
        self.where = where                 # 描画モデルの置き場（試験で差し替える。普段は共通の置き場の draw）
        self.setWindowTitle("描画モデル（Dev）")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.advisor = None
        self.target: draw_state.Target | None = None
        self.proposal: Proposal | None = None
        self.reference = ""
        self._asked = 0                    # 止めたあとに届いた古い答えを捨てるための番号
        self._worker = None
        self._adopting = False
        self._overlay: QGraphicsPathItem | None = None
        self.log = draw_log.DrawLog(lambda: window.settings.experimental_enabled("dev"))
        self.bridge = _Bridge(self)
        self.bridge.arrived.connect(self._arrived)

        self.mode = QLabel()
        self.mode.setWordWrap(True)
        self.mode.setToolTip("問い合わせる相手。描画モデルが無ければ言語モデルの補助、どちらも無ければ使えません")
        self.where_label = QLabel()
        self.where_label.setToolTip("対象は今の選択範囲と、選んでいるレイヤーです。変えたら窓を押し直すと読み直します")
        self.part = QLineEdit()
        self.part.setPlaceholderText("部位（例: 前髪）")
        self.part.setToolTip("描く部位の名前。モデルに渡します")
        self.ref_button = QPushButton("参照…")
        self.ref_button.setToolTip("参照の絵を選びます（描画モデルに渡します）。選ばなければ参照なしで頼みます")
        self.ref_button.clicked.connect(self.pick_reference)
        self.ask_button = QPushButton("次の一筆を提案")
        self.ask_button.setToolTip("対象と今のキャンバスを渡して、次の一筆か保留を受け取ります。描くのは「採用」を押したときだけです")
        self.ask_button.clicked.connect(self.ask_or_stop)
        self.adopt_button = QPushButton("採用")
        self.adopt_button.setToolTip("状態とレイヤーをもう一度照らしてから、候補の一筆を足します。元に戻すで戻せます")
        self.adopt_button.clicked.connect(self.adopt)
        self.drop_button = QPushButton("候補を消す")
        self.drop_button.setToolTip("重ねて見せている候補を消します。絵は変えません")
        self.drop_button.clicked.connect(self.drop)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setMinimumWidth(380)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.log_button = QPushButton("記録を開始")
        self.log_button.setToolTip("選んだフォルダーに、筆ごとの局所の前後の絵（PNG）と筆の操作（JSON）を書きます。外へは送りません")
        self.log_button.clicked.connect(self.toggle_log)
        self.log_label = QLabel()
        self.log_label.setWordWrap(True)

        top = QHBoxLayout()
        top.addWidget(self.part, 1)
        top.addWidget(self.ref_button)
        buttons = QHBoxLayout()
        for b in (self.ask_button, self.adopt_button, self.drop_button):
            buttons.addWidget(b)
        logs = QHBoxLayout()
        logs.addWidget(self.log_button)
        logs.addWidget(self.log_label, 1)
        lay = QVBoxLayout(self)
        lay.addWidget(self.mode)
        lay.addWidget(self.where_label)
        lay.addLayout(top)
        lay.addLayout(buttons)
        lay.addWidget(self.result)
        lay.addLayout(logs)
        self.canvas.stroke_done.connect(self._stroke_done)
        self.resize(420, 10)
        self.refresh()

    # ---- 表示 ----
    def refresh(self):
        """相手と対象を読み直す。相手を探すだけで、問い合わせはしない"""
        words = getattr(getattr(self.main, "studio", None), "words", None)
        self.advisor, label, why = draw_advisor.detect(words, self.where)
        from atelier.dev import draw_model_find
        self.mode.setText(f"{label}　{why}")
        self.mode.setToolTip(f"{why}\n描画モデルの置き場: {self.where or draw_model_find.root()}")
        target, problem = draw_state.target_of(self.canvas)
        if target is None:
            self.where_label.setText(problem)
        else:
            x, y, w, h = target.region
            self.where_label.setText(f"範囲 {x}, {y}　{w}×{h}　レイヤー「{target.layer_name}」")
        self._buttons()

    def _fit(self):
        """折り返した文が切れないように、幅はそのままで高さだけ合わせる"""
        need = self.layout().totalHeightForWidth(self.width())
        if need > self.height():
            self.resize(self.width(), need)

    def _buttons(self):
        running = self._worker is not None
        self.ask_button.setText("止める" if running else "次の一筆を提案")
        self.ask_button.setEnabled(running or self.advisor is not None)
        self.adopt_button.setEnabled(not running and self.proposal is not None and self.proposal.kind == STROKE)
        self.drop_button.setEnabled(self.proposal is not None)
        self._fit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.ActivationChange and self.isActiveWindow() and self._worker is None:
            self.refresh()

    def pick_reference(self):
        path, _ = QFileDialog.getOpenFileName(self, "参照の絵", "", "画像 (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.reference = path
            self.ref_button.setText(Path(path).name[:16])
            self.ref_button.setToolTip(path)

    # ---- 問い合わせ ----
    def ask_or_stop(self):
        if self._worker is not None:
            self.stop()
        else:
            self.ask()

    def ask(self) -> bool:
        """対象と今の絵を渡して、裏で問い合わせる。始めたら True"""
        if not self.main.settings.experimental_enabled("dev"):
            self.result.setText("AtelIer Dev がオフなので問い合わせません")
            return False
        self.drop()
        self.refresh()
        target, problem = draw_state.target_of(self.canvas)
        if self.advisor is None or target is None:
            self.result.setText(problem or self.mode.text())
            return False
        tools = self.advisor.tools([n for n in self.canvas.brushes if n != "消しゴム"])
        if not tools:
            self.result.setText("描画モデルの道具と AtelIer の筆に、同じ名前の物がありません")
            return False
        req = draw_advisor.Request(target, self.part.text().strip(), tools, self.canvas.size_px(), self.canvas.flatten(),
                                   self.canvas.layers[target.layer].image.copy(), self.reference)
        self.target = target
        self._asked += 1
        asked = self._asked
        self._worker = draw_advisor.Worker(self.advisor, req, lambda p, why: self.bridge.arrived.emit(p, why, asked))
        self.result.setText(f"{self.advisor.label}に問い合わせています…")
        self._buttons()
        self._worker.start()
        return True

    def stop(self):
        if self._worker is not None:
            # 今の問い合わせの相手を止める。self.advisor は、窓を開き直すと別の物に替わっている
            self._worker.advisor.stop()
        self._asked += 1   # このあとに届く答えは捨てる
        self._worker = None
        self.result.setText("止めました。候補はありません")
        self._buttons()

    def _arrived(self, proposal, why: str, asked: int):
        if asked != self._asked:
            return
        self._worker = None
        if proposal is None:
            self.proposal = None
            self.result.setText(f"適用しません。{why}")
        else:
            self.proposal = proposal
            self.result.setText(self._describe(proposal))
            if proposal.kind == STROKE:
                self._show_overlay(proposal)
        self._buttons()

    @staticmethod
    def _describe(p: Proposal) -> str:
        if p.kind == HOLD:
            return f"{p.source}: 保留しました。{p.reason}"
        if p.kind == ADVICE:
            return (f"{p.source}（提案だけ。描けません）: {p.brush}、太さ {p.size}、色 {p.color}\n{p.reason}")
        return f"{p.source}: {p.brush}、太さ {p.size}、色 {p.color}、点 {len(p.points)} 個。よければ「採用」を押します"

    # ---- 候補の重ね ----
    def _show_overlay(self, p: Proposal):
        path = QPainterPath()
        path.moveTo(*p.points[0])
        for pt in p.points[1:]:
            path.lineTo(*pt)
        if len(p.points) == 1:
            path.lineTo(p.points[0][0] + 0.01, p.points[0][1])
        color = QColor(p.color)
        color.setAlpha(140)
        pen = QPen(color, p.size, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        item = QGraphicsPathItem(path)
        item.setPen(pen)
        item.setZValue(_OVERLAY_Z)
        outline = QGraphicsPathItem(path, item)
        dash = QPen(QColor("#ff2fa0"), 0, Qt.DashLine)
        dash.setCosmetic(True)
        outline.setPen(dash)
        self.canvas.scene().addItem(item)
        self._overlay = item

    def drop(self):
        if self._overlay is not None:
            self.canvas.scene().removeItem(self._overlay)
            self._overlay = None
        self.proposal = None
        self._buttons()

    # ---- 採用 ----
    def adopt(self) -> str:
        """候補を照らしてから足す。足せなければ理由を出して何もしない。理由（足したら空）を返す"""
        if not self.main.settings.experimental_enabled("dev"):
            why = "AtelIer Dev がオフなので当てません"
        elif self.proposal is None or self.target is None:
            why = "候補がありません"
        else:
            before = self.canvas.layers[self.target.layer].image.copy() if self.canvas.layers else None
            self._adopting = True
            try:
                why = stroke_apply.apply(self.canvas, self.target, self.proposal)
            finally:
                self._adopting = False
            if not why:
                self._log_adopted(before)
        if why:
            self.result.setText(f"適用しません。{why}")
            return why
        self.result.setText("一筆を足しました。元に戻すで戻せます")
        self.drop()
        self.refresh()
        return ""

    # ---- 作画ログ（#328） ----
    def toggle_log(self):
        if self.log.active:
            self.log.stop()
            self.log_button.setText("記録を開始")
            self.log_label.setText(f"止めました（{self.log.count} 件）")
            return
        folder = QFileDialog.getExistingDirectory(self, "記録を書くフォルダー")
        if folder:
            self.start_log(folder)

    def start_log(self, folder: str) -> str:
        why = self.log.start(folder)
        if why:
            self.log_label.setText(why)
            return why
        self.log_button.setText("記録を止める")
        self.log_label.setText(f"記録中: {self.log.folder}")
        return ""

    def _note(self, why: str):
        if why:
            self.log_label.setText(why)
            if not self.log.active:
                self.log_button.setText("記録を開始")
        elif self.log.active:
            self.log_label.setText(f"記録中: {self.log.count} 件（{self.log.folder}）")

    def _log_adopted(self, before):
        if not self.log.active or before is None:
            return
        layer = self.canvas.layers[self.target.layer]
        op = {"kind": "採用した提案", "source": self.proposal.source, "part": self.part.text().strip(),
              "layer": {"index": self.target.layer, "name": layer.name}, "state_id": self.target.state_id,
              "stroke": self.proposal.stroke()}
        self._note(self.log.record(op, before, layer.image, self.target.region))

    def _stroke_done(self):
        """人の筆も記録する。前の絵は元に戻すの積みの一番上（その筆の前の控え）から取る"""
        if self._adopting or not self.log.active:
            return
        try:
            c = self.canvas
            entry = c.undo_stack[-1] if c.undo_stack else None
            if not entry or entry[0] != "one" or not 0 <= entry[1] < len(c.layers):
                return
            index, before = entry[1], entry[2]
            layer = c.layers[index]
            name = next((n for n, b in c.brushes.items() if b is c.brush), "")
            op = {"kind": "人の筆", "tool": c.tool, "brush": name, "color": c.color.name(), "size": c.size,
                  "layer": {"index": index, "name": layer.name}}
            region = None if c.selection is None else (c.selection.x(), c.selection.y(), c.selection.width(),
                                                       c.selection.height())
            self._note(self.log.record(op, before, layer.image, region))
        except Exception as e:   # noqa: BLE001  記録の失敗で描くのを止めない
            self._note(f"記録を書けませんでした: {e}")

    def shut(self):
        """問い合わせを止め、候補と記録を片付ける。隠れている窓には closeEvent が届かないので、外からも呼べるようにする"""
        if self._worker is not None:
            self.stop()
        self.drop()
        self.log.stop()
        try:
            self.canvas.stroke_done.disconnect(self._stroke_done)
        except (RuntimeError, TypeError):
            pass
        if getattr(self.main, "_dev_dialog", None) is self:
            self.main._dev_dialog = None

    def closeEvent(self, e):
        self.shut()
        super().closeEvent(e)
