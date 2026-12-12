"""ショートカットキーを使う・使わないの切り替え（設定の「操作」の「ショートカットキー」）。

使わない間は、窓の中の QAction の shortcut と QShortcut のキーを外し、外す前のキーを部品ごとに控えておく。
使うに戻すと、控えたキーをそのまま戻す（キーの設定で変えたキーも、変えたあとのキーに戻る）。
緊急停止（Shift+Esc）だけは外さない。AI が暴れたときに止める手段が無くなるため。
文字の入力欄の入力とコピー・貼り付けは、入力欄そのものが受けるキーなので、外さなくても効く。

外したあとに作られた操作（拡張が足すメニューなど）のキーも効かないよう、使わない間だけ、アプリ全体で
ショートカットの合図（QEvent.Shortcut）を止める。止めるのは QAction と QShortcut に届く合図だけで、
入力欄へのキーの入力は止めない。
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

ON = "使う"
OFF = "使わない"
KEPT = "atelier_kept_keys"   # 外す前のキー（文字の並び）を、部品の動的なプロパティに控える


def _kept_out(window) -> set:
    stop = getattr(window, "emergency_stop", None)
    return {stop} if stop is not None else set()


def _windows() -> list:
    app = QApplication.instance()
    if app is None:
        return []
    return [w for w in app.topLevelWidgets() if hasattr(w, "emergency_stop")]


def turn_off(window) -> int:
    """窓の中のキーを外す。外した部品の数を返す"""
    keep = _kept_out(window)
    n = 0
    for act in window.findChildren(QAction):
        if act in keep or act.property(KEPT) is not None:
            continue
        seqs = [s.toString() for s in act.shortcuts() if not s.isEmpty()]
        if seqs:
            act.setProperty(KEPT, seqs)
            act.setShortcuts([])
            n += 1
    for sc in window.findChildren(QShortcut):
        if sc.property(KEPT) is not None:
            continue
        seqs = [s.toString() for s in sc.keys() if not s.isEmpty()]
        if seqs:
            sc.setProperty(KEPT, seqs)
            sc.setKeys([])
            n += 1
    return n


def turn_on(window) -> int:
    """控えたキーを戻す。戻した部品の数を返す"""
    n = 0
    for act in window.findChildren(QAction):
        seqs = act.property(KEPT)
        if seqs is not None:
            act.setShortcuts([QKeySequence(s) for s in seqs])
            act.setProperty(KEPT, None)
            n += 1
    for sc in window.findChildren(QShortcut):
        seqs = sc.property(KEPT)
        if seqs is not None:
            sc.setKeys([QKeySequence(s) for s in seqs])
            sc.setProperty(KEPT, None)
            n += 1
    return n


class _Block(QObject):
    """使わない間に、外したあとで作られた操作のキーを止める（緊急停止は通す）"""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Shortcut and isinstance(obj, (QAction, QShortcut)):
            return not any(obj in _kept_out(w) for w in _windows())
        return False


_block: _Block | None = None


def _set_block(on: bool) -> None:
    global _block
    app = QApplication.instance()
    if app is None:
        return
    if on and _block is None:
        _block = _Block()
        app.installEventFilter(_block)
    elif not on and _block is not None:
        app.removeEventFilter(_block)
        _block = None


def apply(window, value: str) -> None:
    """設定の値（使う・使わない）を窓に当てる"""
    if value == OFF:
        turn_off(window)
        _set_block(True)
    else:
        turn_on(window)
        _set_block(False)


def apply_all(value: str) -> None:
    """開いている全部の窓に当てる（設定はアプリ全体で 1 つ）"""
    for w in _windows():
        apply(w, value)
    _set_block(value == OFF)
