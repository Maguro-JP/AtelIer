"""赤ペン先生。絵の上に赤ペンで直してほしい所を囲み、番号ごとに直し方を書くと、AI がその所だけを描き直す。

赤ペンの印は絵とは別に持ち、保存する絵にも AI に渡す絵にも入れない（印ごと描き直されないように）。
1 本の線が 1 か所で、描いた順に番号が付く。囲んだ線は中まで直す所にする（丸で囲めば中身ごと直す）。
印の取り方は 5 つ: 手で描く（free）、丸（ellipse）、四角（rect）、全体（all）、AI の自動選択（auto）。手で描く印は線の並びで持ち、
ほかの印は形（QPainterPath）で持つ。形の印は形の中だけを直す所にし、線の周りを太らせない（囲みの外を変えないため）。
指示は「1: 手を直して」「2 帽子を青に」のように番号で書き分ける。番号の無い文は、すべての所に効く。
"""
from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem

RED = QColor("#ff2d2d")
WIDTH = 4          # 画面に出す線の太さ（拡大しても変えない）
MASK_WIDTH = 28    # 直す所にするときの線の太さ（線の周りも少し直す）
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


class RedPen(QGraphicsItem):
    """赤ペンの印（線の並び）。キャンバスのいちばん上に重ねて見せる"""

    def __init__(self):
        super().__init__()
        self.marks: list[list[QPointF]] = []
        self.texts: list[str] = []   # 印ごとに絵の上へ直接書いた指示（空ならチャットの文を使う）
        self.shapes: list[QPainterPath | None] = []   # 印ごとの形（手で描いた印は None）
        self.preview: QPainterPath | None = None   # 丸・四角を引いている間の形
        self.hidden: list[bool] = []   # 印ごとに隠したか（レイヤーの欄の「赤ペン n」の印で切り替える）
        self.focus = 0   # 指示を見せる印の番号（カーソルを合わせた・欄で選んだ印だけ。札を出しっぱなしにすると絵が隠れる）
        self.drawing: list[QPointF] | None = None
        self.size = (0, 0)
        # 元に戻した操作（やり直すで戻す）。どれも最後の値に、その時の絵のやり直すの一番上の番号（_at(1)）を持つ
        self.undone: list[tuple] = []
        # 印の操作の並び。("add", …) は足した印、("rm", 番号, 点, 指示, 形, 続き, …) は 1 つずつ消した印、
        # ("many", [(番号, 点, 指示, 形, 隠す), …], 続き, …) はまとめて消した印（AI の直しに使った印）、
        # ("clear", 印, 指示, 形, 隠す, 続き, …) は全部消した印、("text", 番号, 前の指示, …) は書き直した指示。
        # どれも最後の値に、その時の絵の元に戻すの一番上の番号（_at(0)）を持つ。
        # 続き（True）は、すぐ下の絵の操作（直しのレイヤーを置いた操作）と合わせて 1 つの操作であること（joined）。
        # 元に戻すは最後の操作を戻す。前は最後の印を外すだけで、消した印は戻らず、残っていた別の印まで消えた
        self.ops: list[tuple] = []
        # 絵の元に戻す・やり直すの一番上の番号（無ければ None）を返す。キャンバスが渡す。
        # 印の操作と絵の操作を 1 つの並びにし、新しい方から戻すため、操作ごとにその時の一番上の番号を覚える。
        # 絵の記録そのもの（レイヤーの絵を持つ）を覚えると、元に戻すのメモリの上限で捨てた記録まで握り続けた
        self.where = None
        self.cut = None   # 新しい印の操作で、絵のやり直すの先を切る（キャンバスが渡す。1 つの並びなので、印の後に前の絵の操作をやり直さない）
        self.on_change = None   # 印が増えた・消えたときに呼ぶ（レイヤーの欄に「赤ペン」を出し入れする）
        self.setZValue(1e9 - 2)
        self.setAcceptHoverEvents(True)

    def hoverMoveEvent(self, e):
        n = self.number_at(e.pos(), max(0.05, self.scene().views()[0].transform().m11()) if self.scene() and self.scene().views() else 1.0)
        if n != self.focus:
            self.focus = n
            self.update()

    def hoverLeaveEvent(self, e):
        if self.focus:
            self.focus = 0
            self.update()

    def set_focus(self, n: int):
        self.focus = n
        self.update()

    def set_hidden(self, n: int, hidden: bool):
        """番号 n（1 から）の印を隠す・出す。隠した印は AI にも渡さない"""
        if 1 <= n <= len(self.hidden):
            self.hidden[n - 1] = hidden
            self.update()

    def set_text(self, n: int, note: str, keep_undone: bool = False, record: bool = True):
        """番号 n（1 から）の印の指示を書き直す。元に戻すで前の指示に戻る。
        record=False は、足したばかりの印に最初の指示を書くとき（印を足す操作に含め、元に戻す 1 回で印と指示を消す）"""
        if 1 <= n <= len(self.texts):
            old = self.texts[n - 1]
            self.texts[n - 1] = note.strip()
            if self.texts[n - 1] != old and record:
                if not keep_undone:
                    self._new_op()
                self.ops.append(("text", n, old, self._at(0)))
            self.update()

    def shown(self) -> list[int]:
        """隠していない印の番号（1 から）"""
        return [n for n in range(1, len(self.marks) + 1) if not (n - 1 < len(self.hidden) and self.hidden[n - 1])]

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, *self.size)

    def set_size(self, w: int, h: int):
        self.prepareGeometryChange()
        self.size = (w, h)
        self.clear()

    # ---- 描く ----
    def begin(self, pos: QPointF):
        self.drawing = [QPointF(pos)]
        self.marks.append(self.drawing)
        self.texts.append("")
        self.shapes.append(None)
        self.hidden.append(False)
        self.update()

    def add_shape(self, path: QPainterPath) -> int:
        """形の印を 1 つ足す（丸・四角・全体・自動選択）。番号の丸は形の左上に置く。足した印の番号を返す（空の形は 0）"""
        w, h = self.size
        whole = QPainterPath()
        whole.addRect(QRectF(0, 0, w, h))
        path = QPainterPath(path).intersected(whole) if w and h else QPainterPath(path)
        r = path.boundingRect()
        if r.width() < 2 or r.height() < 2:
            return 0
        self.preview = None
        self.marks.append([QPointF(r.left() + 14, r.top() + 14)])
        self.texts.append("")
        self.shapes.append(path)
        self.hidden.append(False)
        self._new_op()
        self.ops.append(("add", self._at(0)))
        self.update()
        self._changed()
        return len(self.marks)

    def set_preview(self, path: QPainterPath | None):
        self.preview = path
        self.update()

    def add(self, pos: QPointF):
        if self.drawing is not None and (pos - self.drawing[-1]).manhattanLength() >= 2:
            self.drawing.append(QPointF(pos))
            self.update()

    def end(self):
        self.drawing = None
        self._new_op()
        self.ops.append(("add", self._at(0)))
        self.update()
        self._changed()

    def drop(self):
        """描きかけの印を、印にせずに捨てる（押しただけの点。ダブルクリックの 1 回目など）。
        操作として覚えず、元に戻す・やり直すの控えにも触らない。前は印として足してから元に戻して外していたので、
        外した点がやり直すの控えに残り、やり直すで印にしなかった点が印として出た（ペンタブの離す処理でも同じ）"""
        if self.drawing is not None and self.marks and self.marks[-1] is self.drawing:
            self._fill_shapes()
            self.marks.pop()
            self.texts.pop()
            self.shapes.pop()
            if self.hidden:   # begin が 1 つ足している
                self.hidden.pop()
            self.drawing = None
            self.update()
            self._changed()   # 描いている間にレイヤーの欄を出し直していても、捨てた点の行を残さない
        self.drawing = None

    def _new_op(self):
        """新しい印の操作の前に呼ぶ。元に戻した印の控えと、絵のやり直すの先を切る（印と絵の操作は 1 つの並び）"""
        self.undone.clear()
        if self.cut is not None:
            self.cut()

    def _changed(self):
        if self.on_change is not None:
            self.on_change()

    def _at(self, k: int):
        """絵の元に戻す（k=0）・やり直す（k=1）の今の一番上の番号"""
        return self.where()[k] if self.where is not None else None

    def ahead(self) -> bool:
        """最後の印の操作が、絵の元に戻すの一番上より新しいか（元に戻すで先に戻すのは印か）"""
        top = self._at(0)
        return bool(self.ops) and (top is None or self.ops[-1][-1] == top)

    def redo_ahead(self) -> bool:
        """最後に元に戻した印の操作が、絵のやり直すの一番上より新しいか（やり直すで先に戻すのは印か）"""
        top = self._at(1)
        return bool(self.undone) and (top is None or self.undone[-1][-1] == top)

    def joined(self) -> bool:
        """最後の印の操作が、すぐ下の絵の操作と合わせて 1 つの操作か（直しのレイヤーを置いて印を消した操作。
        元に戻す 1 回で、印を戻して直しのレイヤーも外す）"""
        return bool(self.ops) and self.ops[-1][0] in ("rm", "many", "clear") and self.ops[-1][-2] is True

    def redo_joined(self) -> bool:
        """最後に元に戻した印の操作が、絵の操作と合わせて 1 つの操作か（やり直す 1 回で、直しのレイヤーを戻して印も消す）"""
        return bool(self.undone) and self.undone[-1][0] in ("remove", "remove_many", "clear") and self.undone[-1][-2] is True

    def undo(self) -> bool:
        """最後の操作を戻す。1 つずつ消した・全部消した直後なら消した印を戻し、指示を書き直した直後なら前の指示に戻し、
        そうでなければ最後の印を外す（やり直すで戻せる）"""
        last = self.ops.pop() if self.ops else ("add", None)
        if last[0] == "text":
            _k, n, old, _a = last
            if 1 <= n <= len(self.texts):
                self.undone.append(("text", n, self.texts[n - 1], self._at(1)))
                self.texts[n - 1] = old
            self.update()
            self._changed()
            return True
        if last[0] == "clear":
            _k, marks, texts, shapes, hidden, join, _a = last
            self._fill_shapes()
            while len(self.hidden) < len(self.marks):
                self.hidden.append(False)
            self.marks[:0], self.texts[:0], self.shapes[:0], self.hidden[:0] = marks, texts, shapes, hidden
            self.undone.append(("clear", join, self._at(1)))
            self.update()
            self._changed()
            return True
        if last[0] == "many":   # 直しに使った印をまとめて戻す（番号の小さい方から元の所へ入れ直す）
            _k, gone, join, _a = last
            self._fill_shapes()
            while len(self.hidden) < len(self.marks):
                self.hidden.append(False)
            for n, pts, note, shape, hid in gone:
                n = min(n, len(self.marks) + 1)
                self.marks.insert(n - 1, pts)
                self.texts.insert(n - 1, note)
                self.shapes.insert(n - 1, shape)
                self.hidden.insert(n - 1, hid)
            self.undone.append(("remove_many", [g[0] for g in gone], join, self._at(1)))
            self.update()
            self._changed()
            return True
        if last[0] == "rm":
            _k, n, pts, note, shape, join, _a = last
            n = min(n, len(self.marks) + 1)
            self._fill_shapes()
            self.marks.insert(n - 1, pts)
            self.texts.insert(n - 1, note)
            self.shapes.insert(n - 1, shape)
            while len(self.hidden) < len(self.marks) - 1:
                self.hidden.append(False)
            self.hidden.insert(n - 1, False)
            self.undone.append(("remove", n, join, self._at(1)))
            self.update()
            self._changed()
            return True
        if not self.marks:
            return False
        self._fill_shapes()
        self.undone.append(("add", self.marks.pop(), self.texts.pop(), self.shapes.pop(), self._at(1)))
        self.hidden.pop()
        self.update()
        self._changed()
        return True

    def redo(self) -> bool:
        if not self.undone:
            return False
        kind = self.undone[-1][0]
        if kind == "remove":   # 戻した「1 つ消す」をもう一度消す
            _k, n, join, _a = self.undone.pop()
            self.remove(n, keep_undone=True, join=join)
            return True
        if kind == "remove_many":   # 戻した直しの印の片付けをもう一度する
            _k, nums, join, _a = self.undone.pop()
            self.remove_many(nums, keep_undone=True, join=join)
            return True
        if kind == "clear":    # 戻した「全部消す」をもう一度消す
            _k, join, _a = self.undone.pop()
            self.remove_all(keep_undone=True, join=join)
            return True
        if kind == "text":     # 戻した指示の書き直しをもう一度書く
            _k, n, note, _a = self.undone.pop()
            self.set_text(n, note, keep_undone=True)
            self._changed()
            return True
        _k, pts, note, shape, _a = self.undone.pop()
        self._fill_shapes()
        self.ops.append(("add", self._at(0)))
        self.marks.append(pts)
        self.texts.append(note)
        self.shapes.append(shape)
        self.hidden.append(False)
        self.update()
        self._changed()
        return True

    def remove(self, n: int, keep_undone: bool = False, join: bool = False):
        """番号 n（1 から）の印だけを消す。元に戻すで戻せる。
        新しい操作なので、元に戻した印の控えを切る（keep_undone はやり直すで消し直すとき）。
        切らないと、1 つ消したあとのやり直すで、前に元に戻した印が戻った。
        join は、直前の絵の操作（直しのレイヤーを置いた操作）と合わせて 1 つの操作にするとき"""
        if 1 <= n <= len(self.marks):
            if not keep_undone:
                self._new_op()
            self._fill_shapes()
            self.ops.append(("rm", n, self.marks.pop(n - 1), self.texts.pop(n - 1), self.shapes.pop(n - 1), join, self._at(0)))
            if n - 1 < len(self.hidden):   # 隠す印の並びが短いときに消すと、ここで落ちていた
                self.hidden.pop(n - 1)
            self.focus = 0
            self.update()
            self._changed()

    def remove_many(self, numbers, keep_undone: bool = False, join: bool = False):
        """番号（1 から）の印をまとめて消し、1 つの操作として覚える（AI の直しに使った印の片付け）。
        元に戻す 1 回で消した印が指示ごと元の所へ戻り、やり直すでまた消える。隠した印など、渡さなかった印には触らない。
        1 つずつ remove すると元に戻すが印 1 つずつになり、直しのレイヤーと合わせて 1 回で戻せなかった。
        join は、直前の絵の操作（直しのレイヤーを置いた操作）と合わせて 1 つの操作にするとき"""
        nums = sorted({n for n in numbers if 1 <= n <= len(self.marks)})
        if not nums:
            return
        if not keep_undone:
            self._new_op()
        self._fill_shapes()
        while len(self.hidden) < len(self.marks):
            self.hidden.append(False)
        gone = [(n, self.marks[n - 1], self.texts[n - 1], self.shapes[n - 1], self.hidden[n - 1]) for n in nums]
        for n in reversed(nums):   # 後ろから消して、まだ消していない印の番号をずらさない
            self.marks.pop(n - 1)
            self.texts.pop(n - 1)
            self.shapes.pop(n - 1)
            self.hidden.pop(n - 1)
        self.ops.append(("many", gone, join, self._at(0)))
        self.focus = 0
        self.update()
        self._changed()

    def remove_all(self, keep_undone: bool = False, join: bool = False):
        """印を全部消す（利用者の「赤ペンの印を全部消す」）。1 つの操作として覚え、元に戻すで印と指示が全部戻り、
        やり直すでまた消える。前は clear で消していたので元に戻すの記録が無く、元に戻すが代わりに絵の操作を戻していた。
        join は、直前の絵の操作（直しのレイヤーを置いた操作）と合わせて 1 つの操作にするとき"""
        if not self.marks:
            return
        self._fill_shapes()
        while len(self.hidden) < len(self.marks):
            self.hidden.append(False)
        if not keep_undone:
            self._new_op()
        self.ops.append(("clear", list(self.marks), list(self.texts), list(self.shapes), list(self.hidden), join, self._at(0)))
        self.marks.clear()
        self.texts.clear()
        self.shapes.clear()
        self.preview = None
        self.hidden.clear()
        self.focus = 0
        self.drawing = None
        self.update()
        self._changed()

    def clear(self):
        """絵を替えたときに印を捨てる。元に戻すの記録も残さない（前の絵の印を新しい絵の上で戻さないため）。
        利用者が押す「全部消す」は remove_all"""
        self.ops.clear()
        self.marks.clear()
        self.texts.clear()
        self.shapes.clear()
        self.preview = None
        self.hidden.clear()
        self.focus = 0
        self.drawing = None
        self.update()
        self._changed()

    def _fill_shapes(self):
        """shapes を marks と同じ長さにする（前の版の作業や、外から marks に足した印は手で描いた印として扱う）"""
        while len(self.shapes) < len(self.marks):
            self.shapes.append(None)

    def shape_of(self, n: int) -> QPainterPath | None:
        """番号 n（1 から）の印の形。手で描いた印は None。
        名前を shape にすると QGraphicsItem.shape()（当たり判定）を上書きし、カーソルを動かすと落ちた"""
        return self.shapes[n - 1] if 1 <= n <= len(self.shapes) else None

    # ---- 見せる ----
    def paint(self, p: QPainter, option, widget=None):
        if self.preview is not None:
            pen = QPen(RED, WIDTH, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(self.preview)
        if not self.marks:
            return
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(RED, WIDTH, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        pen.setCosmetic(True)
        scale = max(0.05, p.worldTransform().m11())
        f = QFont()
        f.setBold(True)
        f.setPixelSize(max(8, int(18 / scale)))
        p.setFont(f)
        for n, pts in enumerate(self.marks, 1):
            if n - 1 < len(self.hidden) and self.hidden[n - 1]:
                continue
            p.setPen(pen)
            sh = self.shape_of(n)
            p.setBrush(QColor(255, 45, 45, 50) if sh is not None else Qt.NoBrush)
            p.drawPath(sh if sh is not None else _path(pts))
            r = 13 / scale
            c = pts[0] + QPointF(-r, -r)
            p.setPen(Qt.NoPen)
            p.setBrush(RED)
            p.drawEllipse(c, r, r)
            p.setPen(QColor("white"))
            p.drawText(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(n))
            note = self.texts[n - 1] if n - 1 < len(self.texts) else ""
            if note and n == self.focus:   # 指示の札は、カーソルを合わせた・欄で選んだ印だけに出す（ほかは番号だけ）
                fm = p.fontMetrics()
                box = QRectF(c.x() + r * 1.3, c.y() - r, fm.horizontalAdvance(note) + 12 / scale, 2 * r)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 45, 45, 225))
                p.drawRoundedRect(box, 6 / scale, 6 / scale)
                p.setPen(QColor("white"))
                p.drawText(box, Qt.AlignCenter, note)

    def number_at(self, pos: QPointF, scale: float = 1.0) -> int:
        """pos にある番号の丸（1 から）。無ければ 0。丸をダブルクリックすると指示を書き直せる"""
        r = 13 / max(0.05, scale)
        for n, pts in enumerate(self.marks, 1):
            if n - 1 < len(self.hidden) and self.hidden[n - 1]:
                continue
            c = pts[0] + QPointF(-r, -r)
            if (pos - c).manhattanLength() <= r * 1.6:
                return n
        return 0

    # ---- AI に渡す ----
    def masks(self) -> list[QImage]:
        """印ごとの直す所（白が直す所、絵と同じ大きさ）。囲んだ線は中まで白にする。
        隠した印は空の白黒（直す所なし）にして、texts と番号の並びを崩さない"""
        out = []
        w, h = self.size
        for i, pts in enumerate(self.marks):
            m = QImage(w, h, QImage.Format_Grayscale8)
            m.fill(0)
            q = QPainter(m)
            q.setRenderHint(QPainter.Antialiasing)
            if i < len(self.hidden) and self.hidden[i]:
                q.end()
                out.append(m)
                continue
            sh = self.shape_of(i + 1)
            if sh is not None:   # 形の印は形の中だけ（線で太らせない）
                q.fillPath(sh, QColor("white"))
                q.end()
                out.append(m)
                continue
            path = _path(pts)
            if _closed(pts):
                q.fillPath(path, QColor("white"))
            q.setPen(QPen(QColor("white"), MASK_WIDTH, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            q.drawPath(path)
            q.end()
            out.append(m)
        return out


def _path(pts: list[QPointF]) -> QPainterPath:
    path = QPainterPath(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    if len(pts) == 1:
        path.addEllipse(pts[0], 1, 1)
    return path


def _closed(pts: list[QPointF]) -> bool:
    """線の始めと終わりが近ければ、囲んだとみなす（囲みの大きさの 3 割まで離れていてよい）"""
    if len(pts) < 8:
        return False
    xs, ys = [p.x() for p in pts], [p.y() for p in pts]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    return (pts[0] - pts[-1]).manhattanLength() <= max(30.0, span * 0.3)


def merge(texts: list[str], text: str) -> list[str]:
    """絵の上に書いた指示を先に使い、書いていない印はチャットの文（番号ごとの指示か、全体の指示）を使う"""
    chat = notes(text, len(texts)) if text else [""] * len(texts)
    return [t.strip() or c for t, c in zip(texts, chat)]


def notes(text: str, count: int) -> list[str]:
    """チャットの文から、印の番号ごとの指示を取り出す。番号の無い文は、すべての印に付ける"""
    per: dict[int, list[str]] = {}
    common: list[str] = []
    for part in re.split(r"[\n、。]|(?=[①-⑳])|(?=(?<!\d)\d+\s*[:：.)）番\s])", text):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^([①-⑳]|\d+)\s*(?:番(?:目)?(?:は|を)?|[:：.)）])?\s*(.*)$", part)
        if m and (m.group(1) in CIRCLED or m.group(1).isdigit()) and m.group(2):
            n = CIRCLED.index(m.group(1)) + 1 if m.group(1) in CIRCLED else int(m.group(1))
            if 1 <= n <= count:
                per.setdefault(n, []).append(m.group(2).strip())
                continue
        common.append(part)
    return ["、".join(per.get(n, []) + common) for n in range(1, count + 1)]
