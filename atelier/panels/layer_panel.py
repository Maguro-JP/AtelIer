"""レイヤーの欄。表示・ロック・名前・選ぶ・並べ替え・消す。

前は名前と表示の印だけの一覧で、どのレイヤーに描いているかが選択の色でしか分からず、
AI の絵のレイヤーに線を描いてしまったり、名前を変えられなかったりした。
上にあるレイヤーを上に並べる（作画ソフトと同じ順）。選んでいるレイヤーは太字とオレンジの地・左端の帯で示す。
「トーン」のレイヤー（Pro の頼みの網点）を選んだときだけ、模様と配置量を別々に変える欄を不透明度の下に出す。
ほかのレイヤーでは出さない（使わない欄で枠を取らない）。変えるとその場で絵が描き直り、元に戻すで戻る。
行の右端の「ピックアップ」のチェックボックスを入れると、そのレイヤーを画面の一番上に重ねて見せ、外すと元の見え方に戻る
（右クリックにも同じチェックの項目）。並びは動かさず画面の重ね順だけを変える（canvas.set_front）。
左のチェックボックス（表示）と取り違えないよう、右のチェックボックスには「ピックアップ」と小さく書き添える。

強調は 2 種類あり、同じ行にも別の行にも付く。前は選んだ行の色だけで、AI が工程ごとに別のレイヤーへ描いている間、
どの行に描いているのかが欄から分からなかった。
- 選んでいるレイヤー（canvas.current）: 行の地をオレンジに薄く塗り、左端にオレンジの太い帯を付ける
- いま描いているレイヤー（canvas.drawing_index。人の手の線、AI の Pro の道具、Plus の筆）: ピックアップの手前に赤い丸の鉛筆の印を出し、
  描いている間は行の縁を赤く明滅させる
色は明るい画面でも暗い画面でも読めるオレンジと赤（白い字の印）にし、ピックアップのチェックボックスとは場所を分ける。
AI が工程でレイヤーを替えたら印も移り、欄が長ければその行が見える所まで流す。
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QSlider, QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget)

from atelier.panels import layer_group_rows as group_rows
from atelier.panels import layer_mask_rows as mask_rows
from atelier.ui.i18n import t as tr

THUMB = 40
ROLE_INDEX = Qt.UserRole
ROLE_FRONT = Qt.UserRole + 1   # ピックアップしているレイヤーの行
ROLE_CURRENT = Qt.UserRole + 2   # 選んでいるレイヤーの行
ROLE_DRAWING = Qt.UserRole + 3   # いま描いているレイヤーの行
SELECT_COLOR = QColor("#ff8c1a")   # 選んでいる行（オレンジ）
DRAW_COLOR = QColor("#e02020")     # 描いている行（赤）。印の字は白
BAND = 6       # 選んでいる行の左端の帯の幅
PENCIL = 18    # 描いている印の丸の大きさ
PICKUP = "ピックアップ"
PICKUP_TIP = ("ピックアップ: 入れると、このレイヤーを画面の一番上に重ねて見せます（隠したレイヤーも見えます）。"
              "外すと元の見え方に戻ります。レイヤーの順番・保存・書き出しは変わらず、描く先も選んでいるレイヤーのままです。"
              "ピックアップできるのは 1 枚だけです")
BOX = 14   # チェックボックスの大きさ


def _small(font: QFont) -> QFont:
    f = QFont(font)
    f.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
    return f


def pencil_rect(row: QRect, font: QFont | None = None) -> QRect:
    """描いている印（鉛筆の丸）の四角。ピックアップのすぐ左に置き、チェックボックスと重ねない"""
    r = front_rect(row, font)
    return QRect(r.left() - PENCIL - 4, row.center().y() - PENCIL // 2, PENCIL, PENCIL)


def front_rect(row: QRect, font: QFont | None = None) -> QRect:
    """行の四角の中の、右端の「ピックアップ」のチェックボックスと添え書きの四角（押せる所）"""
    from PySide6.QtGui import QFontMetrics
    text_w = QFontMetrics(_small(font or QFont())).horizontalAdvance(tr(PICKUP))
    w = BOX + 4 + text_w + 4
    return QRect(row.right() - w - 4, row.center().y() - 10, w, 20)


class FrontDelegate(QStyledItemDelegate):
    """レイヤーの行の右端に「ピックアップ」のチェックボックスを描く（赤ペンの行には出さない）"""

    def displayText(self, value, locale):
        return tr(super().displayText(value, locale))   # 「レイヤー 1」「背景」は、名前は変えずに見せる文字だけを画面の言語にする

    def paint(self, p, option, index):
        i = index.data(ROLE_INDEX)
        if i is None or i < 0:
            super().paint(p, option, index)
            return
        from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton, QStyleOptionViewItem
        option = group_rows.paint_member(p, option, index)   # グループの中の行は字下げする
        r = front_rect(option.rect, option.font)
        current, drawing = bool(index.data(ROLE_CURRENT)), bool(index.data(ROLE_DRAWING))
        # 行の地は、選んだ印を Qt の選択の色ではなく自前のオレンジで塗る（テーマの選択の色は暗い画面で赤ペンの行や印と見分けにくい）
        style = option.widget.style() if option.widget is not None else QApplication.style()
        full = QStyleOptionViewItem(option)
        self.initStyleOption(full, index)
        full.state &= ~(QStyle.State_Selected | QStyle.State_HasFocus)
        style.drawPrimitive(QStyle.PE_PanelItemViewItem, full, p, option.widget)
        row = option.rect
        if current:
            p.save()
            fill = QColor(SELECT_COLOR)
            fill.setAlpha(70)
            p.fillRect(row, fill)
            p.fillRect(QRect(row.left(), row.top(), BAND, row.height()), SELECT_COLOR)
            p.restore()
        # 名前は印の手前で切る（長い名前が鉛筆の印とチェックボックスに重ならないように）。帯の分だけ右へずらす
        right = (pencil_rect(row, option.font).left() if drawing else r.left()) - 4
        narrow = QStyleOptionViewItem(option)
        narrow.rect = QRect(row.left() + (BAND + 2 if current else 0), row.top(),
                            right - row.left() - (BAND + 2 if current else 0), row.height())
        narrow.state &= ~(QStyle.State_HasFocus | QStyle.State_Selected)   # 字はテーマの普通の色（地はオレンジを薄く塗っただけ）
        super().paint(p, narrow, index)
        if drawing:
            self._paint_drawing(p, option)
        box = QStyleOptionButton()
        box.rect = QRect(r.x() + 2, r.center().y() - BOX // 2, BOX, BOX)
        box.state = QStyle.State_Enabled | (QStyle.State_On if index.data(ROLE_FRONT) else QStyle.State_Off)
        box.palette = option.palette
        style.drawPrimitive(QStyle.PE_IndicatorCheckBox, box, p, option.widget)
        p.save()
        p.setFont(_small(option.font))
        p.setPen(option.palette.color(QPalette.Text))
        p.drawText(QRect(box.rect.right() + 4, r.y(), r.right() - box.rect.right() - 4, r.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, tr(PICKUP))
        p.restore()


    def _paint_drawing(self, p, option):
        """描いている行: 縁を赤く光らせ（明滅は欄の glow で 0〜1）、ピックアップの左に赤い丸の鉛筆の印を出す"""
        glow = float(option.widget.property("glow") or 0.0) if option.widget is not None else 0.0
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        from PySide6.QtGui import QPen
        edge = QColor(DRAW_COLOR)
        edge.setAlpha(int(140 + 115 * glow))
        p.setPen(QPen(edge, 3))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(option.rect.adjusted(2, 2, -2, -2), 4, 4)
        dot = pencil_rect(option.rect, option.font)
        p.setPen(QPen(QColor("white"), 1.5))
        p.setBrush(DRAW_COLOR)
        p.drawEllipse(dot)
        f = QFont(option.font)
        f.setBold(True)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(dot, Qt.AlignCenter, "✎")
        p.restore()


class FrontClicks(QObject):
    """一覧の上で、行の右端の「ピックアップ」を押したら切り替え、その上ではピックアップの説明をツールチップに出す"""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def _layer_at(self, pos) -> int | None:
        lst = self.panel.list
        item = lst.itemAt(pos)
        if item is None:
            return None
        i = item.data(ROLE_INDEX)
        if i is None or i < 0 or not front_rect(lst.visualItemRect(item), lst.font()).contains(pos):
            return None
        return i

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and e.button() == Qt.LeftButton:
            i = self._layer_at(e.position().toPoint())
            if i is not None:
                if t == QEvent.MouseButtonPress:
                    self.panel.toggle_front(i)
                return True   # 押しても選び直し・名前の編集・ドラッグを始めない
        elif t == QEvent.ToolTip:
            if self._layer_at(e.pos()) is not None:
                QToolTip.showText(e.globalPos(), tr(PICKUP_TIP), self.panel.list.viewport())
                return True
        return False


def thumbnail(image, size: int = THUMB) -> QPixmap:
    """透明の所が分かるよう、市松の上に縮めた絵を置く"""
    pm = QPixmap(size, size)
    pm.fill(QColor("#d0d0d0"))
    p = QPainter(pm)
    s = size // 4
    for y in range(4):
        for x in range(4):
            if (x + y) % 2:
                p.fillRect(x * s, y * s, s, s, QColor("#f4f4f4"))
    if not image.isNull():
        small = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawImage((size - small.width()) // 2, (size - small.height()) // 2, small)
    p.end()
    return pm


class LayerPanel(QWidget):
    shared: dict = {}   # 窓の共の操作（コピー・貼り付けなど）。窓が渡す。無ければ右クリックは欄の中の操作だけ

    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self.list = QListWidget()
        self.list.setIconSize(QSize(THUMB, THUMB))
        self._icons = {}
        self.list.setToolTip("押すと選び、そのレイヤーに描きます。印で表示を切り替え、ダブルクリックで名前を変えます")
        self.list.setEditTriggers(QListWidget.DoubleClicked | QListWidget.EditKeyPressed)
        self.list.itemChanged.connect(self._changed)
        # ドラッグで並べ替える。右クリックで消す・上下へ・名前・結合。Delete キーで消す
        self.list.setDragDropMode(QListWidget.InternalMove)
        self.list.model().rowsMoved.connect(self._moved)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence.Delete, self.list, activated=self._delete)
        self.list.currentRowChanged.connect(self._selected)
        self.list.setItemDelegate(FrontDelegate(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # 長い名前は横に流さず、印の手前で省く
        self.list.viewport().installEventFilter(FrontClicks(self))
        self.list.viewport().setMouseTracking(True)
        self.active = QLabel()
        self.active.setToolTip("線を描くレイヤー")
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setToolTip("レイヤーの不透明度")
        self.opacity.valueChanged.connect(lambda v: group_rows.opacity_moved(self, v) or self.canvas.set_opacity(v / 100))
        self.opacity.sliderReleased.connect(lambda: setattr(self, "_group_drag", False))
        # よく使う「足す・消す」だけをボタンにし、並べ替え・ロック・名前は「…」のプルダウンにまとめる（欄を狭く保つ）
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenu, QToolButton
        self.buttons = {}
        row = QHBoxLayout()
        row.setSpacing(2)
        for key, label, tip, fn in (
                ("add", "＋", "新しいレイヤーを選んでいるレイヤーの上に足します（Ctrl+Shift+N）", canvas.add_layer),
                ("delete", "－", "選んでいるレイヤーを消します（Delete。元に戻すで戻せます）", self._delete),
                ("up_b", "▲", "選んでいるレイヤーを 1 つ上へ（ドラッグでも並べ替えられます）", lambda: self.step(1)),
                ("down_b", "▼", "選んでいるレイヤーを 1 つ下へ", lambda: self.step(-1))):
            bt = QPushButton(label)
            bt.setFixedWidth(34)
            bt.setToolTip(tip)
            bt.clicked.connect(fn)
            row.addWidget(bt)
            self.buttons[key] = bt
        self.more = QToolButton()
        self.more.setText("…")
        self.more.setToolTip("並べ替え・ロック・名前を変える")
        self.more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.more)
        for key, label, fn in (("up", "1 つ上へ", lambda: self.step(1)),
                               ("down", "1 つ下へ", lambda: self.step(-1)),
                               ("lock", "ロックする（描けなくする）", self.toggle_lock),
                               ("rename", "名前を変える", self.rename_current)):
            act = QAction(label, menu)
            act.triggered.connect(fn)
            menu.addAction(act)
            self.buttons[key] = act
        self.buttons["lock"].setCheckable(True)
        self.more.setMenu(menu)
        row.addWidget(self.more)
        group_rows.add_buttons(self, row)
        mask_rows.add_button(self, row)
        row.addStretch()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.active)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.opacity)
        lay.addWidget(self._tone_controls())
        lay.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        canvas.changed.connect(self.refresh)
        # 描いている行の縁の明滅。描いている間だけ回し、その行だけを描き直す（欄全体を作り直さない）
        self._glow_step = 0
        self.glow = QTimer(self)
        self.glow.setInterval(90)
        self.glow.timeout.connect(self._pulse)
        if hasattr(canvas, "drawing_changed"):
            canvas.drawing_changed.connect(self.mark_drawing)
        canvas.history_changed.connect(self.timer.start)
        canvas.stroke_done.connect(self.timer.start)
        self.refresh()

    def _tone_controls(self) -> QWidget:
        """トーンの模様と配置量の欄（atelier/paint/tone_layer.py）。濃さはこの上の不透明度"""
        from atelier.paint import tone_layer
        box = self.tone_box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(2)
        self.tone_pattern = QComboBox()
        for key, label in tone_layer.PATTERNS:
            self.tone_pattern.addItem(label, key)
        self.tone_pattern.setToolTip("トーンの模様を選びます。置く場所と量はそのままで、模様だけが替わります（元に戻すで戻せます）")
        self.tone_pattern.currentIndexChanged.connect(lambda _i: self._tone_apply())
        self.tone_amount = QSlider(Qt.Horizontal)
        self.tone_amount.setRange(0, 100)
        self.tone_amount.setToolTip("トーンを置く量です。減らすと、影の暗い所から順にトーンが残ります。"
                                    "模様はそのままで、量だけが変わります（元に戻すで戻せます）")
        self.tone_value = QLabel()
        self.tone_value.setMinimumWidth(self.tone_value.fontMetrics().horizontalAdvance("100%"))
        self.tone_value.setToolTip(self.tone_amount.toolTip())
        self._tone_drag = False   # スライダーを引いている間は、元に戻すに 1 手だけ積む
        self._tone_timer = QTimer(self)
        self._tone_timer.setSingleShot(True)
        self._tone_timer.setInterval(60)   # 引いている間は描き直しを間引く（1 回 832×1216 で数十ミリ秒）
        self._tone_timer.timeout.connect(self._tone_apply)
        self.tone_amount.valueChanged.connect(self._tone_amount_moved)
        self.tone_amount.sliderReleased.connect(self._tone_released)
        name_p, name_a = QLabel("模様"), QLabel("配置量")
        name_p.setToolTip(self.tone_pattern.toolTip())
        name_a.setToolTip(self.tone_amount.toolTip())
        grid.addWidget(name_p, 0, 0)
        grid.addWidget(self.tone_pattern, 0, 1, 1, 2)
        grid.addWidget(name_a, 1, 0)
        grid.addWidget(self.tone_amount, 1, 1)
        grid.addWidget(self.tone_value, 1, 2)
        grid.setColumnStretch(1, 1)
        box.setVisible(False)
        return box

    def _tone_amount_moved(self, v: int):
        self.tone_value.setText(f"{v}%")
        self._tone_timer.start()

    def _tone_released(self):
        self._tone_timer.stop()
        self._tone_apply()
        self._tone_drag = False

    def _tone_apply(self):
        """欄の値をトーンのレイヤーに掛ける（変えたほうだけが変わる。canvas.set_tone）"""
        from atelier.paint import pro_guard
        self._tone_timer.stop()
        c = self.canvas
        if pro_guard.active(c):   # Pro が描いている間は画素を筆でしか置けない（見張りが止める）。描き終えてから変える
            self._tone_refresh(c.layers[c.current])
            return
        # 引いている間の 2 回目からと、離したときの最後の 1 回は積まない（1 回の引きを 1 手として戻す）
        if c.set_tone(c.current, self.tone_pattern.currentData(), self.tone_amount.value(), push=not self._tone_drag) \
                and self.tone_amount.isSliderDown():
            self._tone_drag = True

    def _tone_refresh(self, layer):
        from atelier.paint import tone_layer
        from atelier.paint import pro_guard
        on = tone_layer.is_tone(layer)
        self.tone_box.setVisible(on)
        if not on:
            return
        self.tone_box.setEnabled(not pro_guard.active(self.canvas))
        pattern, amount = tone_layer.settings(layer.tone)
        for w in (self.tone_pattern, self.tone_amount):
            w.blockSignals(True)
        self.tone_pattern.setCurrentIndex(max(0, self.tone_pattern.findData(pattern)))
        if not self.tone_amount.isSliderDown():   # 引いている間は、利用者の手の位置を戻さない
            self.tone_amount.setValue(amount)
            self.tone_value.setText(f"{amount}%")
        for w in (self.tone_pattern, self.tone_amount):
            w.blockSignals(False)

    def drawing_row(self) -> int:
        """描いているレイヤーの行の番号。描いていなければ -1"""
        i = self.canvas.drawing_index() if hasattr(self.canvas, "drawing_index") else -1
        return self.row_of(i) if i >= 0 else -1

    def mark_drawing(self):
        """描いているレイヤーが替わったときに呼ぶ。欄を作り直して印を今の行へ移し、上の札も直す。
        その行が見える所まで流すのは refresh が行う（替わったときだけ）。筆の 1 コマごとには呼ばれない（canvas.note_drawing が替わり目だけ知らせる）"""
        self.refresh()
        self.list.viewport().update()

    def _pulse(self):
        import math
        self._glow_step += 1
        self.list.setProperty("glow", 0.5 + 0.5 * math.sin(self._glow_step * 0.45))
        row = self.drawing_row()
        item = self.list.item(row) if row >= 0 else None
        if item is None:
            self.mark_drawing()
            return
        self.list.viewport().update(self.list.visualItemRect(item))

    def row_of(self, index: int) -> int:
        # グループの見出しの行（atelier/panels/layer_group_rows.py）が間に入ると数えた行がずれるので、一覧にあればその行を返す
        for r in range(self.list.count()):
            item = self.list.item(r)
            if item.data(ROLE_INDEX) == index and item.data(group_rows.ROLE_GROUP) is None:
                return r
        pen = getattr(self.canvas, "redpen", None)
        return len(self.canvas.layers) - 1 - index + (len(pen.marks) if pen is not None else 0)

    def refresh(self):
        c = self.canvas
        # 赤ペンの行を選んでいたら、作り直したあとも同じ行を選ぶ。前は描くレイヤーの行に戻り、
        # 「－」を押すと選んだ印ではなくレイヤーが消えた
        old = self.list.currentItem()
        keep = old.data(ROLE_INDEX) if old is not None else None
        # 欄のスクロール位置は、利用者が自分で動かすまで変えない。作り直すと一番上へ戻り、選んだ行へ飛ぶので、前の位置に戻す
        # （前は AI がレイヤーを足すたびに欄が勝手に動き、見ていた行を見失った）
        scrolled = self.list.verticalScrollBar().value()
        self.list.blockSignals(True)
        self.list.clear()
        pen = getattr(c, "redpen", None)
        keep_item = None
        # 赤ペンの印は 1 つずつ別の行にし、一番上に置く（隠す・消す・指示を書き直すを印ごとにできるように）。
        # 指示は絵の上に札で出しっぱなしにすると絵が隠れるので、行の名前と説明に持つ
        for n in (reversed(range(1, len(pen.marks) + 1)) if pen is not None else ()):
            note = pen.texts[n - 1] if n - 1 < len(pen.texts) else ""
            item = QListWidgetItem(f"赤ペン {n}" + (f": {note}" if note else ""))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
            item.setCheckState(Qt.Unchecked if pen.hidden[n - 1] else Qt.Checked)
            item.setData(ROLE_INDEX, -n)
            item.setForeground(QColor("#ff2d2d"))
            item.setToolTip((f"指示: {note}\n" if note else "指示はまだありません。\n") +
                            "ダブルクリックで指示を書き直す。チェックで隠す・出す（隠した印は直しません）。「－」か Delete でこの印を消す。\n"
                            "保存する絵には入りません")
            self.list.addItem(item)
            if keep == -n:
                keep_item = item
        front = c.front_index()
        drawing = c.drawing_index() if hasattr(c, "drawing_index") else -1
        live_ids = {id(layer) for layer in c.layers}
        self._icons = {key: value for key, value in self._icons.items() if key in live_ids}
        for i in reversed(range(len(c.layers))):
            layer = c.layers[i]
            on = i == c.current
            key, revision = id(layer), layer.image.cacheKey()
            cached = self._icons.get(key)
            if cached is None or cached[0] != revision:
                cached = self._icons[key] = (revision, QIcon(thumbnail(layer.image)))
            item = QListWidgetItem(cached[1] if cached is not None else QIcon(), layer.name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
            item.setCheckState(Qt.Checked if layer.visible else Qt.Unchecked)
            item.setData(ROLE_INDEX, i)
            item.setData(ROLE_FRONT, i == front)
            item.setData(ROLE_CURRENT, on)
            item.setData(ROLE_DRAWING, i == drawing)
            f = QFont(item.font())
            f.setBold(on)
            item.setFont(f)
            marks = ("選んでいます " if on else "") + ("✎ 描いています " if i == drawing else "") + ("ロック中 " if layer.locked else "")
            item.setToolTip(marks + layer.name + ("（隠しています）" if not layer.visible else "") +
                            ("\nピックアップしています（画面の一番上に重ねて見せています）" if i == front else ""))
            self.list.addItem(item)
            if on and keep_item is None:
                self.list.setCurrentItem(item)
        if keep_item is not None:
            self.list.setCurrentItem(keep_item)
        self.list.doItemsLayout()   # スクロールの幅を今の行の数で決めてから戻す（遅らせた並べ直しのままだと 0 に切り詰められる）
        self.list.verticalScrollBar().setValue(scrolled)
        # 描いているレイヤーが替わったとき（AI が工程で次のレイヤーへ移った）だけは、その行が見える所まで流す
        drawn = c.layers[drawing] if drawing >= 0 else None
        if drawn is not None and drawn is not getattr(self, "_drawn_layer", None):
            self.list.scrollToItem(self.list.item(self.row_of(drawing)), QListWidget.EnsureVisible)
        self._drawn_layer = drawn
        if c.layers:
            layer = c.layers[max(0, min(c.current, len(c.layers) - 1))]   # 消した直後の古い番号でも落ちない
            self.opacity.blockSignals(True)
            self.opacity.setValue(int(layer.opacity * 100))
            self.opacity.blockSignals(False)
            self.buttons["lock"].setChecked(layer.locked)
            state = "（ロック中）" if layer.locked else "（隠しています）" if not layer.visible else ""
            text = f"選んでいるレイヤー: {layer.name}{state}"
            if 0 <= drawing < len(c.layers) and drawing != c.current:
                text += f"　✎ 描いている: {c.layers[drawing].name}"   # AI が別のレイヤーに描いている（選択は動かさない）
            self.active.setText(text)
            self._tone_refresh(layer)
        self.buttons["delete"].setEnabled(len(c.layers) > 1 or bool(pen is not None and pen.marks))
        self.buttons["up"].setEnabled(c.current < len(c.layers) - 1)
        self.buttons["up_b"].setEnabled(c.current < len(c.layers) - 1)
        self.buttons["down_b"].setEnabled(c.current > 0)
        self.buttons["down"].setEnabled(c.current > 0)
        group_rows.decorate(self)
        mask_rows.decorate(self)
        self.list.blockSignals(False)
        if drawing >= 0 and not self.glow.isActive():
            self.glow.start()
        elif drawing < 0:
            self.glow.stop()
            self.list.setProperty("glow", 0.0)

    def _selected(self, row: int):
        item = self.list.item(row)
        if item is None:
            return
        i = item.data(ROLE_INDEX)
        pen = getattr(self.canvas, "redpen", None)
        if pen is not None:
            pen.set_focus(-i if i is not None and i < 0 else 0)   # 選んだ印だけ、絵の上に指示を出す
        if i is not None and i >= 0:
            self.canvas.select(i)

    def _changed(self, item: QListWidgetItem):
        i = item.data(ROLE_INDEX)
        if i is not None and i < 0:
            pen, n = self.canvas.redpen, -i
            pen.set_hidden(n, item.checkState() != Qt.Checked)
            text = item.text()
            head = f"赤ペン {n}"
            note = text[len(head):].lstrip(":： ") if text.startswith(head) else text
            if note.strip() != pen.texts[n - 1]:
                pen.set_text(n, note)
            QTimer.singleShot(0, self.refresh)
            return
        if i is None or not 0 <= i < len(self.canvas.layers):
            return
        layer = self.canvas.layers[i]
        visible = item.checkState() == Qt.Checked
        if visible != layer.visible:
            self.canvas.set_visible(i, visible, record=True)
        if item.text().strip() and item.text() != layer.name:
            # 一覧の中で一覧を作り直すと、編集中の項目を消して落ちることがあるので、あとで描き直す
            name = item.text()
            QTimer.singleShot(0, lambda: self.canvas.rename_layer(i, name))
        else:
            QTimer.singleShot(0, self.refresh)

    def _moved(self, _parent, start, _end, _dest, row):
        """ドラッグで並べ替えたとき。一覧の行（上が一番上のレイヤー）をキャンバスの順に直す"""
        if group_rows.moved(self, start, row):   # グループの見出し・グループへの出し入れ
            return
        item_rows = [self.list.item(r).data(ROLE_INDEX) for r in range(self.list.count())]
        layer_rows = [i for i in item_rows if i is not None and i >= 0]
        n = len(self.canvas.layers)
        moved = self.list.item(row if row < start else row - 1)
        i = moved.data(ROLE_INDEX) if moved is not None else None
        if i is None or i < 0 or i not in layer_rows:
            QTimer.singleShot(0, self.refresh)
            return
        j = n - 1 - layer_rows.index(i)
        QTimer.singleShot(0, lambda: self.canvas.move_layer_to(i, j))

    def _menu(self, pos):
        from atelier.app.main_window import exec_once
        exec_once(self.context_menu(pos), self.list.viewport().mapToGlobal(pos))

    def context_menu(self, pos):
        """右クリックの窓の中身（試験からも同じ項目を押せるよう、開くのと分ける）"""
        from PySide6.QtWidgets import QMenu
        item = self.list.itemAt(pos)
        m = QMenu(self)
        m.setToolTipsVisible(True)
        m.addAction("新しいレイヤー", self.canvas.add_layer)
        if item is not None and group_rows.menu_items(self, m, item):
            item = None   # グループの見出しの行。レイヤーの項目は出さない
        if item is not None:
            if item.data(ROLE_INDEX) < 0:
                n = -item.data(ROLE_INDEX)
                m.addAction(f"赤ペン {n} の指示を書き直す", lambda: self.list.editItem(item))
                m.addAction(f"赤ペン {n} を消す", lambda: self.canvas.redpen.remove(n))
                m.addAction("赤ペンの印を全部消す", self.canvas.redpen.clear)
            else:
                i = item.data(ROLE_INDEX)   # select は一覧を作り直して item を消すので、番号は先に取る
                self.canvas.select(i)
                S = self.shared
                # コピー・切り取り・貼り付け・複製は、メニューと同じ操作（同じキー）を出す
                if S:
                    m.addAction(S["dup_layer"])
                    m.addSeparator()
                    for k in ("layer_cut", "layer_copy", "layer_paste"):
                        m.addAction(S[k])
                    m.addAction(S["via_copy"])
                    m.addSeparator()
                m.addAction("このレイヤーを消す（Delete）", self._delete).setEnabled(len(self.canvas.layers) > 1)
                if S:
                    m.addAction(S["clear_layer"])
                m.addAction("1 つ上へ", lambda: self.canvas.move_layer(1))
                m.addAction("1 つ下へ", lambda: self.canvas.move_layer(-1))
                if S:
                    m.addAction(S["flip_layer_h"])
                    m.addAction(S["flip_layer_v"])
                    m.addAction(S["merge_down"])
                else:
                    m.addAction("下のレイヤーと結合", self.canvas.merge_down)
                pick = m.addAction(PICKUP)
                pick.setCheckable(True)
                pick.setChecked(self.canvas.front_index() == i)
                pick.setToolTip(PICKUP_TIP)
                pick.toggled.connect(lambda on: self.canvas.set_front(i if on else None))
                m.addAction("名前を変える", self.rename_current)
                m.addAction("ロックを切り替える", self.toggle_lock)
                group_rows.layer_menu_items(self, m)
                mask_rows.menu_items(self, m)
        m.addAction("見えているレイヤーを結合", self.canvas.merge_visible)
        w = self.window()   # 欄は窓の中の dock にあるので、上の窓が Window
        if hasattr(w, "edit_context_menu"):   # 項目を出す・隠す・並べ替える（atelier/ui/menu_editor.py）
            m.addAction("この右クリックを編集…", lambda: w.edit_context_menu("レイヤー")).setToolTip("項目を出す・隠す・並べ替える")
            w.arrange_context("レイヤー", m)
        return m

    def toggle_front(self, i: int):
        """行の右端の「ピックアップ」のチェックボックス。入れるとピックアップし、外すと元の見え方に戻す（選んでいるレイヤーは変えない）"""
        self.canvas.toggle_front(i)

    def step(self, n: int):
        """▲▼。グループの見出しを選んでいればグループを丸ごと、ほかは選んでいるレイヤーを動かす"""
        if not group_rows.step(self, n):
            self.canvas.move_layer(n)

    def _delete(self):
        """「－」。赤ペンの行を選んでいればその印だけを消し、グループの見出しならグループを、ほかは選んでいるレイヤーを消す"""
        if group_rows.delete(self):
            return
        item = self.list.currentItem()
        if item is not None and item.data(ROLE_INDEX) is not None and item.data(ROLE_INDEX) < 0:
            self.canvas.redpen.remove(-item.data(ROLE_INDEX))
            return
        self.canvas.delete_layer()

    def rename_current(self):
        item = self.list.item(self.row_of(self.canvas.current))
        if item is not None:
            self.list.editItem(item)

    def toggle_lock(self):
        c = self.canvas
        if group_rows.toggle_lock(self):
            return
        if c.layers:
            c.set_locked(c.current, not c.layers[c.current].locked)
            self.refresh()
