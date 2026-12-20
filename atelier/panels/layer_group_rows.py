"""レイヤーの欄のグループの行（見出しの行・中の行の字下げ・まとめて選ぶ・ドラッグでの出し入れ・右クリック・帯のボタン）。

レイヤーの行を作る所（LayerPanel.refresh の行の並べ方）には手を入れず、作り終えた一覧にあとから見出しの行を差し込む（decorate）。
レイヤーの行の見た目（選んでいる行・描いている行の強調）を直す作業と、同じ所を書き換えて食い違わないようにするため。

見出しの行は、印（チェック）でグループの表示、ダブルクリックで名前、左の三角で開く・閉じる、ドラッグで丸ごと動かす。
見出しを選んでいる間は、欄の不透明度・ロック・上下・消すがグループに効く。
Ctrl を押して行を押すと、レイヤーを 1 枚ずつ足して選び、Shift で間をまとめて選ぶ（「グループにする」はその全部をまとめる）。
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QListWidgetItem

from atelier.paint import layer_groups as groups

ROLE_GROUP = Qt.UserRole + 8    # 見出しの行のグループの id
ROLE_DEPTH = Qt.UserRole + 9    # グループの中のレイヤーの行（字下げする）
INDENT = 14
TINT = QColor(61, 123, 255)     # グループの色（見出しの地と中の行の左の線）
PICKED = QColor(61, 123, 255, 60)
GROUP_KEY, UNGROUP_KEY = "Ctrl+G", "Ctrl+Shift+G"
GROUP_TIP = f"選んでいるレイヤーをグループにまとめます（{GROUP_KEY}）。Ctrl を押して行を押すと、まとめるレイヤーを足せます"
UNGROUP_TIP = f"選んでいるグループを解きます。中のレイヤーはそのまま残ります（{UNGROUP_KEY}）"


def folder_icon(size: int = 40, open_: bool | None = None, mark: str = "") -> QIcon:
    """フォルダーの形。open_ が True なら下向き、False なら右向きの三角を左に添える。mark は "+" か "-"（帯のボタン）"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 40
    if open_ is not None:
        tri = QPainterPath()
        if open_:
            tri.moveTo(2 * s, 15 * s)
            tri.lineTo(12 * s, 15 * s)
            tri.lineTo(7 * s, 22 * s)
        else:
            tri.moveTo(4 * s, 13 * s)
            tri.lineTo(11 * s, 18.5 * s)
            tri.lineTo(4 * s, 24 * s)
        tri.closeSubpath()
        p.fillPath(tri, QColor("#8a8f98"))
    x0 = 14 * s if open_ is not None else 6 * s
    body = QPainterPath()
    body.moveTo(x0, 11 * s)
    body.lineTo(x0 + 9 * s, 11 * s)
    body.lineTo(x0 + 12 * s, 14 * s)
    body.lineTo(x0 + (24 if open_ is not None else 28) * s, 14 * s)
    body.lineTo(x0 + (24 if open_ is not None else 28) * s, 30 * s)
    body.lineTo(x0, 30 * s)
    body.closeSubpath()
    p.setPen(QPen(TINT.darker(130), max(1.0, 1.5 * s)))
    p.setBrush(QColor(TINT.red(), TINT.green(), TINT.blue(), 150))
    p.drawPath(body)
    if mark:
        p.setPen(QPen(QColor("white"), max(1.5, 3 * s)))
        cx, cy = x0 + 14 * s, 22 * s
        p.drawLine(QPointF(cx - 5 * s, cy), QPointF(cx + 5 * s, cy))
        if mark == "+":
            p.drawLine(QPointF(cx, cy - 5 * s), QPointF(cx, cy + 5 * s))
    p.end()
    return QIcon(pm)


# ---- 一覧の見た目 ----
def decorate(panel):
    """refresh で作った一覧に、グループの見出しの行を差し込み、中の行を字下げし、閉じたグループの中の行をたたむ"""
    c = panel.canvas
    lst = panel.list
    ROLE_INDEX = Qt.UserRole
    live = {id(layer) for layer in c.layers}
    panel.picked = [layer for layer in getattr(panel, "picked", []) if id(layer) in live]
    picked = {id(layer) for layer in panel.picked}
    focus = getattr(panel, "group_focus", None)
    if focus is not None and (groups.find(c.layers, focus) is None or getattr(panel, "_focus_layer", None) is not _current(c)):
        # 見出しを選んだあとに、絵の上や AI の操作で描くレイヤーが替わったら、見出しの選択を外す（欄の操作を替わったレイヤーに向ける）
        focus = panel.group_focus = None
    scrolled = lst.verticalScrollBar().value()
    row = 0
    last = None
    focus_item = None
    while row < lst.count():
        item = lst.item(row)
        i = item.data(ROLE_INDEX)
        if i is None or i < 0 or i >= len(c.layers):
            last = None
            row += 1
            continue
        layer = c.layers[i]
        g = layer.group
        if id(layer) in picked:
            item.setBackground(PICKED)
        if g is None:
            last = None
            row += 1
            continue
        if g is not last:
            head = _header(g, len(groups.members(c.layers, g.id)))
            lst.insertItem(row, head)
            if g.id == focus:
                focus_item = head
            row += 1
            last = g
        item.setData(ROLE_DEPTH, 1)
        item.setHidden(not g.open)
        if not g.visible:   # グループを隠している間は、中の行の名前を薄くする（自分の印は入っていても合成に入らない）
            item.setForeground(QColor("#9aa0a6"))
        row += 1
    if focus_item is not None:
        lst.setCurrentItem(focus_item)
        _show_group_values(panel, groups.find(c.layers, focus))
    lst.doItemsLayout()
    lst.verticalScrollBar().setValue(scrolled)
    for key in ("group_make", "group_break"):
        if key in panel.buttons:
            panel.buttons[key].setEnabled(bool(c.layers) if key == "group_make" else current_group(panel) is not None)


def _current(c):
    return c.layers[c.current] if 0 <= c.current < len(c.layers) else None


def set_focus(panel, gid):
    """見出しを選ぶ（None で外す）。選んだときの描くレイヤーを覚え、それが替わったら外す"""
    panel.group_focus = gid
    panel._focus_layer = _current(panel.canvas)


def _header(g, count: int) -> QListWidgetItem:
    item = QListWidgetItem(folder_icon(open_=g.open), g.name)
    item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
    item.setCheckState(Qt.Checked if g.visible else Qt.Unchecked)
    item.setData(Qt.UserRole, None)
    item.setData(ROLE_GROUP, g.id)
    f = QFont(item.font())
    f.setBold(True)
    item.setFont(f)
    item.setBackground(QColor(TINT.red(), TINT.green(), TINT.blue(), 28))
    state = [s for s, on in (("隠しています", not g.visible), ("ロック中", g.locked),
                             (f"不透明度 {round(g.opacity * 100)}%", g.opacity < 1.0)) if on]
    item.setToolTip(f"グループ「{g.name}」（レイヤー {count} 枚）" + (f"・{'・'.join(state)}" if state else "") +
                    "\n左の三角で開く・閉じる、印でまとめて隠す、ダブルクリックで名前を変えます。"
                    "\nドラッグで丸ごと動かし、レイヤーをドラッグで出し入れできます。右クリックで解く・複製・消す")
    return item


def _show_group_values(panel, g):
    """見出しを選んでいる間は、欄の不透明度とロックにグループの値を出す"""
    if g is None:
        return
    panel.opacity.blockSignals(True)
    panel.opacity.setValue(int(round(g.opacity * 100)))
    panel.opacity.blockSignals(False)
    if "lock" in panel.buttons:
        panel.buttons["lock"].setChecked(g.locked)
    panel.active.setText(f"グループ: {g.name}" + ("（ロック中）" if g.locked else "（隠しています）" if not g.visible else ""))


def paint_member(p, option, index):
    """中の行を字下げした option を返し、空けた所にグループの色の線を引く（FrontDelegate.paint から呼ぶ）"""
    if not index.data(ROLE_DEPTH):
        return option
    from PySide6.QtWidgets import QStyleOptionViewItem
    r = option.rect
    p.fillRect(QRect(r.left() + 5, r.top() + 2, 3, r.height() - 4), TINT)
    out = QStyleOptionViewItem(option)
    out.rect = QRect(r.left() + INDENT, r.top(), r.width() - INDENT, r.height())
    return out


# ---- 選んでいる物 ----
def current_group(panel):
    """見出しを選んでいればそのグループ、グループの中のレイヤーを選んでいればそのグループ"""
    c = panel.canvas
    focus = getattr(panel, "group_focus", None)
    if focus is not None:
        g = groups.find(c.layers, focus)
        if g is not None:
            return g
    return c.group_of() if c.layers else None


def picked_indices(panel) -> list[int]:
    c = panel.canvas
    keep = {id(layer) for layer in getattr(panel, "picked", [])}
    out = {i for i, layer in enumerate(c.layers) if id(layer) in keep}
    if 0 <= c.current < len(c.layers):
        out.add(c.current)
    return sorted(out)


def make_group(panel):
    """「グループにする」。Ctrl・Shift で選んだレイヤーと選んでいるレイヤーをまとめる"""
    g = panel.canvas.group_layers(picked_indices(panel))
    panel.picked = []
    if g is not None:
        set_focus(panel, g.id)
        panel.refresh()


def break_group(panel):
    g = current_group(panel)
    if g is not None and panel.canvas.ungroup(g.id):
        panel.group_focus = None
        panel.refresh()


# ---- 欄の操作をグループに向ける（見出しを選んでいるとき。向けたら True） ----
def focused(panel):
    focus = getattr(panel, "group_focus", None)
    return groups.find(panel.canvas.layers, focus) if focus is not None else None


def opacity_moved(panel, value: int) -> bool:
    g = focused(panel)
    if g is None:
        return False
    slider = panel.opacity
    first = not getattr(panel, "_group_drag", False)
    panel.canvas.set_group_opacity(g.id, value / 100, push=first)
    panel._group_drag = slider.isSliderDown()   # 引いている間は 1 手だけ積む
    return True


def step(panel, n: int) -> bool:
    g = focused(panel)
    if g is None:
        return False
    panel.canvas.move_group(g.id, n)
    return True


def delete(panel) -> bool:
    g = focused(panel)
    if g is None:
        return False
    panel.canvas.delete_group(g.id)
    panel.group_focus = None
    return True


def toggle_lock(panel) -> bool:
    g = focused(panel)
    if g is None:
        return False
    panel.canvas.set_group_locked(g.id, not g.locked)
    return True


# ---- 一覧の出来事 ----
class GroupClicks(QObject):
    """見出しの三角を押したら開く・閉じる。Ctrl・Shift を押して行を押したら、まとめて選ぶレイヤーを足す"""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        lst = panel.list
        lst.itemChanged.connect(self.changed)
        lst.currentItemChanged.connect(self.current)
        lst.viewport().installEventFilter(self)

    def current(self, item, _old):
        if item is None:
            return
        gid = item.data(ROLE_GROUP)
        set_focus(self.panel, gid)
        if gid is not None:
            g = groups.find(self.panel.canvas.layers, gid)
            _show_group_values(self.panel, g)
            for key in ("group_break",):
                if key in self.panel.buttons:
                    self.panel.buttons[key].setEnabled(True)

    def changed(self, item):
        gid = item.data(ROLE_GROUP)
        if gid is None:
            return
        c = self.panel.canvas
        g = groups.find(c.layers, gid)
        if g is None:
            return
        on = item.checkState() == Qt.Checked
        name = item.text().strip()
        # 一覧の中で一覧を作り直すと編集中の項目を消して落ちることがあるので、あとで変える（LayerPanel._changed と同じ）
        if on != g.visible:
            QTimer.singleShot(0, lambda: c.set_group_visible(gid, on))
        elif name and name != g.name:
            QTimer.singleShot(0, lambda: c.rename_group(gid, name))
        else:
            QTimer.singleShot(0, self.panel.refresh)

    def eventFilter(self, obj, e):
        if e.type() != QEvent.MouseButtonPress or e.button() != Qt.LeftButton:
            return False
        lst = self.panel.list
        pos = e.position().toPoint()
        item = lst.itemAt(pos)
        if item is None:
            return False
        gid = item.data(ROLE_GROUP)
        if gid is not None:
            rect = lst.visualItemRect(item)
            if pos.x() - rect.left() < 22:   # 三角の所
                g = groups.find(self.panel.canvas.layers, gid)
                if g is not None:
                    self.panel.canvas.set_group_open(gid, not g.open)
                return True
            return False
        mods = e.modifiers()
        i = item.data(Qt.UserRole)
        if i is None or i < 0:
            return False
        from atelier.panels.layer_panel import front_rect
        if front_rect(lst.visualItemRect(item), lst.font()).contains(pos):
            return False   # 右端の「ピックアップ」は、Ctrl を押していてもピックアップの切り替え（FrontClicks）に任せる
        c = self.panel.canvas
        if mods & (Qt.ControlModifier | Qt.ShiftModifier):
            picked = list(getattr(self.panel, "picked", []))
            if mods & Qt.ShiftModifier:
                lo, hi = sorted((i, c.current))
                for k in range(lo, hi + 1):
                    if not any(c.layers[k] is x for x in picked):
                        picked.append(c.layers[k])
            elif any(c.layers[i] is x for x in picked):
                picked = [x for x in picked if x is not c.layers[i]]
            else:
                picked.append(c.layers[i])
            self.panel.picked = picked
            self.panel.refresh()
            return True   # 選んでいるレイヤー（描く先）は変えない
        if getattr(self.panel, "picked", None):
            self.panel.picked = []
        return False


def moved(panel, start: int, row: int) -> bool:
    """ドラッグで行を動かしたとき。見出しならグループを丸ごと、レイヤーなら動かした先のグループに出し入れする。
    グループの無い一覧では何もしない（今までの並べ替えのまま）"""
    lst = panel.list
    c = panel.canvas
    to = row if row < start else row - 1
    item = lst.item(to)
    if item is None:
        return False
    gid = item.data(ROLE_GROUP)
    if gid is None and not groups.groups(c.layers):
        return False
    rows = [lst.item(r) for r in range(lst.count())]
    if gid is not None:
        # 見出しの下に続く、このグループでないレイヤーの行を探す。その上に丸ごと置く（無ければ一番下）
        below = -1
        for it in rows[to + 1:]:
            i = it.data(Qt.UserRole)
            if it.data(ROLE_GROUP) is None and i is not None and i >= 0 and \
                    (c.layers[i].group is None or c.layers[i].group.id != gid):
                below = i
                break
        QTimer.singleShot(0, lambda: c.move_group_to(gid, below))
        return True
    i = item.data(Qt.UserRole)
    if i is None or i < 0:
        return False
    layer_rows = [it.data(Qt.UserRole) for it in rows if it.data(ROLE_GROUP) is None and it.data(Qt.UserRole) is not None
                  and it.data(Qt.UserRole) >= 0]
    j = len(c.layers) - 1 - layer_rows.index(i)
    # 入る先: すぐ下の行がグループの中のレイヤーならそのグループ、見出しや外のレイヤーならグループの外
    nxt = rows[to + 1] if to + 1 < len(rows) else None
    target = None
    if nxt is not None and nxt.data(ROLE_GROUP) is None:
        k = nxt.data(Qt.UserRole)
        if k is not None and 0 <= k < len(c.layers) and nxt.data(ROLE_DEPTH):
            target = c.layers[k].group
    QTimer.singleShot(0, lambda: c.move_layer_to(i, j, group=target))
    return True


# ---- 右クリック ----
def menu_items(panel, m, item):
    """右クリックに、グループの項目を足す。見出しの行なら True（レイヤーの項目は出さない）"""
    from PySide6.QtGui import QAction
    c = panel.canvas
    gid = item.data(ROLE_GROUP) if item is not None else None
    S = panel.shared or {}
    if gid is None:
        return False
    m.addSeparator()
    if gid is not None:
        g = groups.find(c.layers, gid)
        if g is None:
            return True
        set_focus(panel, gid)
        m.addAction("グループの名前を変える", lambda: panel.list.editItem(item))
        m.addAction("グループを閉じる" if g.open else "グループを開く", lambda: c.set_group_open(gid, not g.open))
        hide = m.addAction("グループを隠す")
        hide.setCheckable(True)
        hide.setChecked(not g.visible)
        hide.toggled.connect(lambda on: c.set_group_visible(gid, not on))
        lock = m.addAction("グループをロックする")
        lock.setCheckable(True)
        lock.setChecked(g.locked)
        lock.toggled.connect(lambda on: c.set_group_locked(gid, on))
        m.addAction("グループを 1 つ上へ", lambda: c.move_group(gid, 1))
        m.addAction("グループを 1 つ下へ", lambda: c.move_group(gid, -1))
        m.addAction("グループを複製", lambda: c.duplicate_group(gid))
        m.addAction("グループを中のレイヤーごと消す", lambda: (c.delete_group(gid), setattr(panel, "group_focus", None)))
        act = S.get("ungroup_layers") or QAction(f"グループを解く（{UNGROUP_KEY}）", m, triggered=lambda: break_group(panel))
        m.addAction(act)
        return True
    return False


def layer_menu_items(panel, m):
    """レイヤーの行の右クリックに「グループにする」「グループを解く」を足す"""
    from PySide6.QtGui import QAction
    c = panel.canvas
    S = panel.shared or {}
    m.addSeparator()
    act = S.get("group_layers") or QAction(f"グループにする（{GROUP_KEY}）", m, triggered=lambda: make_group(panel))
    act.setToolTip(GROUP_TIP)
    m.addAction(act)
    if c.group_of() is not None:
        un = S.get("ungroup_layers") or QAction(f"グループを解く（{UNGROUP_KEY}）", m, triggered=lambda: break_group(panel))
        un.setToolTip(UNGROUP_TIP)
        m.addAction(un)


def add_buttons(panel, row):
    """欄の帯に「グループにする」「グループを解く」のボタンを足す（説明はツールチップ）"""
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QPushButton
    for key, mark, tip, fn in (("group_make", "+", GROUP_TIP, lambda: make_group(panel)),
                               ("group_break", "-", UNGROUP_TIP, lambda: break_group(panel))):
        bt = QPushButton()
        bt.setIcon(folder_icon(40, None, mark))
        bt.setIconSize(QSize(20, 20))
        bt.setFixedWidth(34)
        bt.setToolTip(tip)
        bt.clicked.connect(fn)
        row.addWidget(bt)
        panel.buttons[key] = bt
    GroupClicks(panel)
