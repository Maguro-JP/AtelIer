"""レイヤーマスクの操作の入口（メニューの項目・レイヤーの欄のボタンと右クリック・行の縮小の絵と描く先の表示）。

キャンバスの操作は atelier/paint/mask_ops.py にあり、ここは押す所と見える所だけを持つ。
メニュー（窓の「レイヤー」）と欄のボタンは同じ make_actions で作り、項目名・ツールチップ・効き方が食い違わないようにする。

マスクのあるレイヤーの行は、縮小の絵の右下にマスクの小さな絵を重ね、マスクに描いている間はその枠を差し色で囲む。
作画ソフトの「絵とマスクの 2 つの縮小の絵のうち、描く方に枠が付く」見え方を、欄の幅を広げずに出すため。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap

ROLE_INDEX = Qt.UserRole   # layer_panel.ROLE_INDEX と同じ（読み込みの輪を作らないよう、値で持つ）
EDIT_COLOR = QColor(61, 123, 255)
OFF_COLOR = QColor(220, 40, 40)

# (鍵, 項目名, ツールチップ)
ITEMS = (
    ("add", "マスクを足す（全部見せる）",
     "選んでいるレイヤーに、何も隠さないマスクを足します。足したあとはマスクに描きます（ブラシで隠し、消しゴムで見せます）"),
    ("add_sel", "選択範囲の外を隠すマスクを足す",
     "選んでいるレイヤーに、選択範囲の外を隠すマスクを足します（選択範囲が要ります）"),
    ("edit", "マスクに描く",
     "入れるとマスクに描きます（ブラシで描くと隠し、消しゴムで消すと見せ、濃さで半分だけ隠せます）。外すと絵に描きます"),
    ("enable", "マスクを有効にする",
     "外すとマスクを一時的に無効にし、隠した所も見せます。マスクは残ります"),
    ("apply", "マスクを適用する",
     "マスクを絵の画素に焼き込み、マスクを外します。隠していた所は透明になります（元に戻すで戻せます）"),
    ("delete", "マスクを消す",
     "マスクだけを捨てます。絵はそのままで、隠していた所がまた見えます（元に戻すで戻せます）"),
)


def make_actions(canvas, parent) -> dict[str, QAction]:
    acts: dict[str, QAction] = {}
    fns = {"add": lambda: canvas.add_mask(False), "add_sel": lambda: canvas.add_mask(True),
           "apply": canvas.apply_mask, "delete": canvas.delete_mask}
    for key, label, tip in ITEMS:
        a = QAction(label, parent)
        a.setToolTip(tip)
        if key == "edit":
            a.setCheckable(True)
            a.toggled.connect(lambda on: canvas.set_mask_edit(on))
        elif key == "enable":
            a.setCheckable(True)
            a.toggled.connect(lambda on: canvas.set_mask_enabled(on))
        else:
            a.triggered.connect(lambda _=False, fn=fns[key]: fn())
        acts[key] = a
    sync(acts, canvas)
    canvas.changed.connect(lambda: sync(acts, canvas))
    canvas.history_changed.connect(lambda: sync(acts, canvas))
    return acts


def sync(acts: dict[str, QAction], canvas):
    """今のレイヤーに合わせて、押せる項目とチェックを直す（チェックを直すときは押したことにしない）"""
    try:
        _sync(acts, canvas)
    except RuntimeError:   # 欄や窓を閉じて項目が消えたあとに届いた知らせ
        pass


def _sync(acts: dict[str, QAction], canvas):
    has = canvas.has_mask()
    layer = canvas.layers[canvas.current] if has else None
    acts["add"].setEnabled(bool(canvas.layers) and not has)
    acts["add_sel"].setEnabled(bool(canvas.layers) and not has and canvas.selection is not None)
    for key in ("edit", "enable", "apply", "delete"):
        acts[key].setEnabled(has)
    for key, on in (("edit", canvas.editing_mask()), ("enable", bool(layer is not None and layer.mask_on))):
        acts[key].blockSignals(True)
        acts[key].setChecked(on)
        acts[key].blockSignals(False)


def fill_menu(menu, acts: dict[str, QAction]):
    menu.setToolTipsVisible(True)
    menu.addAction(acts["add"])
    menu.addAction(acts["add_sel"])
    menu.addSeparator()
    menu.addAction(acts["edit"])
    menu.addAction(acts["enable"])
    menu.addSeparator()
    menu.addAction(acts["apply"])
    menu.addAction(acts["delete"])
    return menu


def add_button(panel, row):
    """欄の帯の「マスク」ボタン（押すとマスクの項目が出る）"""
    from PySide6.QtWidgets import QMenu, QToolButton
    panel.mask_actions = make_actions(panel.canvas, panel)
    bt = QToolButton()
    bt.setText("◐")
    bt.setToolTip("レイヤーマスク: 足す・マスクに描く・無効にする・適用する・消す")
    bt.setPopupMode(QToolButton.InstantPopup)
    menu = QMenu(bt)
    menu.aboutToShow.connect(lambda: sync(panel.mask_actions, panel.canvas))
    bt.setMenu(fill_menu(menu, panel.mask_actions))
    row.addWidget(bt)
    panel.buttons["mask"] = bt


def menu_items(panel, m):
    """レイヤーの行の右クリックに足す「レイヤーマスク」の項目"""
    acts = getattr(panel, "mask_actions", None)
    if acts is None:
        return
    sync(acts, panel.canvas)
    sub = m.addMenu("レイヤーマスク")
    fill_menu(sub, acts)


def mask_icon(base: QPixmap, mask, editing: bool, on: bool) -> QIcon:
    """縮小の絵 base の右下に、マスク（白が見せる・黒が隠す）の小さな絵を重ねる。描いている方を差し色の枠で囲む"""
    from atelier.paint import layer_mask
    pm = QPixmap(base)
    size = pm.width()
    s = size // 2
    gray = layer_mask.to_gray(mask).scaled(s - 2, s - 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p = QPainter(pm)
    x, y = size - s, size - s
    p.fillRect(x, y, s, s, QColor("#808080"))
    p.drawImage(x + 1 + (s - 2 - gray.width()) // 2, y + 1 + (s - 2 - gray.height()) // 2, gray)
    if not on:   # 無効にしたマスクは、作画ソフトと同じく赤い × を付ける
        p.setPen(QPen(OFF_COLOR, 2))
        p.drawLine(x + 2, y + 2, x + s - 3, y + s - 3)
        p.drawLine(x + s - 3, y + 2, x + 2, y + s - 3)
    p.setPen(QPen(EDIT_COLOR if editing else QColor("#404040"), 2 if editing else 1))
    p.setBrush(Qt.NoBrush)
    if editing:
        p.drawRect(x + 1, y + 1, s - 2, s - 2)
    else:
        p.drawRect(x, y, s - 1, s - 1)
    p.end()
    return QIcon(pm)


def decorate(panel):
    """作り終えた一覧の、マスクのあるレイヤーの行に、マスクの小さな絵と説明を足す。描く先が分かるよう上の札も直す"""
    from atelier.panels.layer_panel import thumbnail
    c = panel.canvas
    for r in range(panel.list.count()):
        item = panel.list.item(r)
        i = item.data(ROLE_INDEX)
        if not isinstance(i, int) or not 0 <= i < len(c.layers) or c.layers[i].mask is None:
            continue
        layer = c.layers[i]
        editing = i == c.current and c.editing_mask()
        item.setIcon(mask_icon(thumbnail(layer.image), layer.mask, editing, layer.mask_on))
        state = "マスクに描いています（ブラシで隠し、消しゴムで見せます）" if editing else \
            "マスクがあります" + ("" if layer.mask_on else "（無効にしています）")
        item.setToolTip(item.toolTip() + "\n" + state)
    if c.layers and c.editing_mask():
        panel.active.setText(panel.active.text() + "　◐ マスクに描いています")
        panel.active.setToolTip("ブラシで描くと隠し、消しゴムで消すと見せます。絵に描くには「◐」の「マスクに描く」を外します")
    else:
        panel.active.setToolTip("線を描くレイヤー")
