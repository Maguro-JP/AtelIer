"""ライブラリーの作品の詳細の窓。AI の検品の判定と利用者の判定を並べ、完成・未完成を手で付け替える。

AI の判定は崩れを見逃しも見誤りもするので、完成かどうかは利用者が決める（利用者の判定を優先する）。
窓は閉じずに何度でも付け替えられ、押すたびに表示を読み直す。理由の欄は任意で、空でも付けられる。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from atelier.files.library import FINISHED, UNFINISHED, VERDICT_WORD


class WorkDetailDialog(QDialog):
    def __init__(self, panel, item_id: str):
        super().__init__(panel)
        self.panel = panel
        self.item_id = item_id
        self.setWindowTitle("絵の詳細")
        lay = QVBoxLayout(self)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.picture)
        self.name = QLabel()
        self.name.setWordWrap(True)
        lay.addWidget(self.name)
        self.ai_line = QLabel()
        self.ai_line.setWordWrap(True)
        self.ai_line.setToolTip("描いたときに AI の検品が付けた判定です。あなたが付け替えても、この行は変わりません")
        lay.addWidget(self.ai_line)
        self.user_line = QLabel()
        self.user_line.setWordWrap(True)
        self.user_line.setToolTip("あなたが付けた判定です。AI の判定より優先します")
        lay.addWidget(self.user_line)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("理由（書かなくても付けられます）")
        self.reason.setToolTip("判定の理由。検品の学びの材料として残します。空のままでも付けられます")
        lay.addWidget(self.reason)
        row = QHBoxLayout()
        self.finish_button = QPushButton("完成にする")
        self.finish_button.setToolTip(panel.VERDICT_TIPS[FINISHED])
        self.finish_button.clicked.connect(lambda: self._set(FINISHED))
        self.unfinish_button = QPushButton("未完成にする")
        self.unfinish_button.setToolTip(panel.VERDICT_TIPS[UNFINISHED])
        self.unfinish_button.clicked.connect(lambda: self._set(UNFINISHED))
        self.ai_button = QPushButton("AI の判定に戻す")
        self.ai_button.setToolTip(panel.VERDICT_TIPS[None])
        self.ai_button.clicked.connect(lambda: self._set(None))
        self.undo_button = QPushButton("元に戻す")
        self.undo_button.setToolTip("直前に付け替えた判定を、前の判定に戻します")
        self.undo_button.clicked.connect(self._undo)
        for b in (self.finish_button, self.unfinish_button, self.ai_button, self.undo_button):
            row.addWidget(b)
        lay.addLayout(row)
        close = QPushButton("閉じる")
        close.clicked.connect(self.accept)
        end = QHBoxLayout()
        end.addStretch(1)
        end.addWidget(close)
        lay.addLayout(end)
        self.reload()

    def entry(self) -> dict | None:
        return self.panel.w.library.get(self.item_id)

    def reload(self):
        it = self.entry()
        if it is None:
            self.close()
            return
        pm = QPixmap(it["path"])
        if not pm.isNull():
            self.picture.setPixmap(pm.scaled(240, 320, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.name.setText(f"{Path(it['path']).name}　{it.get('added', '')}")
        ai = VERDICT_WORD[UNFINISHED if it.get("ai_unfinished") else FINISHED]
        note = it.get("note") or ""
        self.ai_line.setText(f"AI の判定: {ai}" + (f"（{note}）" if note and it.get("ai_unfinished") else ""))
        verdict = it.get("verdict")
        if verdict in VERDICT_WORD:
            why = f"。理由: {it['verdict_reason']}" if it.get("verdict_reason") else ""
            self.user_line.setText(f"あなたの判定: {VERDICT_WORD[verdict]}（{it.get('verdict_at', '')}に付けました{why}）")
        else:
            self.user_line.setText("あなたの判定: まだ付けていません（AI の判定を使っています）")
        self.finish_button.setEnabled(verdict != FINISHED)
        self.unfinish_button.setEnabled(verdict != UNFINISHED)
        self.ai_button.setEnabled(verdict is not None)
        self.undo_button.setEnabled(self.panel.w.library.can_undo_verdict(self.item_id))

    def _set(self, verdict):
        self.panel.set_verdict(self.item_id, verdict, self.reason.text())
        self.reason.clear()
        self.reload()

    def _undo(self):
        self.panel.undo_verdict()
        self.reload()
