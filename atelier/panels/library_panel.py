"""ライブラリーの欄。作品（描いた絵）・資料（置いた参考）・フォルダのタブ。

作品に好みの評価（好き・いまいち・嫌い・不快）と印（壊れてる）を付け、資料に言葉を付けると、裏で好みを読み取る。
読み取った言葉と「好みで描く」の切り替えは、欄には出さず設定の窓の「好み」に置く（欄は絵を見る所にし、裏の情報で場所を取らない）。
保存先やフォルダの登録も設定の窓の「保存」に置き、欄の見出しの歯車から開く。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListView,
                               QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QPushButton, QStyledItemDelegate,
                               QTabWidget, QToolButton, QToolTip, QVBoxLayout, QWidget, QWidgetAction)

from atelier.ui.i18n import t as tr
from atelier.files.library import (BROKEN, DISLIKE, FINISHED, FLAGS, HATE, LIKE, NONE, UNFINISHED, UNPLEASANT, VERDICT_WORD,
                                   exists, format_check)

# 評価と印は、絵の隅に重ねる絵文字のスタンプ 1 つずつで見せる。文字で名前の横に並べると、段階を増やすたびに場所を取った
STAMP = {LIKE: "❤️", DISLIKE: "😐", HATE: "👎", UNPLEASANT: "🤢"}
RATING_WORD = {LIKE: "好き", DISLIKE: "いまいち", HATE: "嫌い", UNPLEASANT: "不快"}
FLAG_STAMP = {BROKEN: "💥"}
STAMPS_ROLE = Qt.UserRole + 2   # 一覧の項目に持たせる [(スタンプ, 意味), ...]
PENDING_ROLE = Qt.UserRole + 3   # 小さな絵をまだ読んでいない項目（見える所に来たときに読む）

# 作品の一覧に出す期間。作品が何百枚もあると、全部の小さな絵を読む間、起動が待たされた。
# 既定は 1 週間にし、ほかは利用者が選ぶ（選んだ物は覚える）。隠すだけで、索引からもファイルからも消さない
PERIODS = (("week", "1 週間", 7), ("month", "1 か月", 31), ("all", "全部", None))
PERIOD_KEY = "library_period"
HIDDEN_KEY = "library_hidden_folders"


def folder_key(path: str) -> str:
    """作品の入っているフォルダを見分ける鍵（大文字と小文字・区切りの違いをそろえる）"""
    return os.path.normcase(os.path.abspath(os.path.dirname(str(path))))


def changed_at(it: dict) -> float:
    """作品を作った・変えた時刻。ファイルの時刻と、索引に入れた時刻の新しい方"""
    try:
        t = Path(it["path"]).stat().st_mtime
    except (OSError, ValueError):
        t = 0.0
    try:
        t = max(t, time.mktime(time.strptime(str(it.get("added", ""))[:16], "%Y-%m-%d %H:%M")))
    except (ValueError, OverflowError):
        pass
    return t


def visible_works(rows: list[dict], period: str, hidden, now: float | None = None) -> list[dict]:
    """一覧に出す作品。期間の外と、隠したフォルダの作品は出さない（ファイルの無い項目は期間によらず出して気づけるようにする）"""
    days = dict((k, d) for k, _w, d in PERIODS).get(period, 7)
    since = None if days is None else (now or time.time()) - days * 86400
    hidden = set(hidden or ())
    out = []
    for it in rows:
        if hidden and folder_key(it["path"]) in hidden:
            continue
        if since is not None and exists(it) and changed_at(it) < since:
            continue
        out.append(it)
    return out


def stamps(it: dict) -> list[tuple[str, str]]:
    """作品に付いた評価と印のスタンプと意味。好きだけど壊れている絵は [(❤️, 好き), (💥, 壊れてる)]"""
    out = []
    if it.get("rating") in STAMP:
        out.append((STAMP[it["rating"]], RATING_WORD[it["rating"]]))
    for f in it.get("flags", []):
        if f in FLAGS:   # 知らない印（後の版の印）は索引に残すが、意味が分からないので出さない
            out.append((FLAG_STAMP.get(f, "🏷️"), FLAGS[f]))
    return out


def verdict_line(it: dict) -> str:
    """完成・未完成をだれが付けたかの 1 行。利用者の判定があれば、AI の元の判定を括弧に添える"""
    if it.get("kind") != "work":
        return ""
    ai = VERDICT_WORD[UNFINISHED if it.get("ai_unfinished") else FINISHED]
    if it.get("verdict") in VERDICT_WORD:
        return f"あなたの判定: {VERDICT_WORD[it['verdict']]}（AI の判定は{ai}）"
    return f"AI の判定: {ai}" if it.get("ai_unfinished") else ""


class StampDelegate(QStyledItemDelegate):
    """絵の右上の隅に、小さなスタンプを重ねて描く。スタンプにカーソルを合わせると意味を出す"""
    SIZE = 18

    def _rects(self, option, n):
        r = option.rect
        s = self.SIZE
        return [QRect(r.right() - 4 - s * (i + 1) - 2 * i, r.top() + 4, s, s) for i in range(n)]

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        marks = index.data(STAMPS_ROLE) or []
        if not marks:
            return
        painter.save()
        f = QFont(painter.font())
        f.setPixelSize(self.SIZE - 5)
        painter.setFont(f)
        for rect, (stamp, _word) in zip(self._rects(option, len(marks)), marks):
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 220))   # 暗い絵の上でも見えるよう、白い丸を敷く
            painter.drawEllipse(rect)
            painter.setPen(QColor("#000000"))
            painter.drawText(rect, Qt.AlignCenter, stamp)
        painter.restore()

    def helpEvent(self, event, view, option, index):
        marks = index.data(STAMPS_ROLE) or []
        if event.type() == QEvent.ToolTip:
            for rect, (stamp, word) in zip(self._rects(option, len(marks)), marks):
                if rect.contains(event.pos()):
                    QToolTip.showText(event.globalPos(), f"{stamp} {word}", view)
                    return True
        return super().helpEvent(event, view, option, index)


class LibraryCheckDialog(QDialog):
    """ライブラリーを確かめた結果の窓。何百件でも、報告の文を流して見られる。保存もできる"""

    def __init__(self, parent, report: dict):
        super().__init__(parent)
        self.report = report
        self.setWindowTitle("ライブラリーを確かめる")
        lay = QVBoxLayout(self)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(format_check(report))
        lay.addWidget(text, 1)
        row = QHBoxLayout()
        save = QPushButton("報告を保存…")
        save.clicked.connect(self.save)
        close = QPushButton("閉じる")
        close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(save)
        row.addWidget(close)
        lay.addLayout(row)
        self.resize(640, 480)

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("報告を保存"), "library-check.txt", tr("テキスト (*.txt)"))
        if not path:
            return
        try:
            Path(path).write_text(format_check(self.report), encoding="utf-8")
        except OSError as e:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "保存できませんでした", str(e))


class RowGrid(QListWidget):
    """サムネイルの並び。ホイールの 1 目盛りでちょうど 1 段動き、止まった所では一番上の行の上端を一覧の上端にそろえる。

    Qt の既定では 1 目盛りで 3 行分動き、その 1 行分も先頭の項目の高さ（格子の高さより 1〜2 画素短い）で数えるので、
    見たい絵を飛ばし、回すたびに上端が少しずつずれていった。動く量は格子の高さで数え、スクロールバーの
    位置はいつも段の境目に丸める（つかんで動かしたあとも、窓やサムネイルの大きさが変わったあとも）。
    """
    NOTCH = 120   # ホイールの 1 目盛り（Qt の angleDelta の単位）

    def __init__(self):
        super().__init__()
        self._wheel = 0   # 1 目盛りに満たない細かい量（トラックパッドなど）をためておく
        self._last = 0
        sb = self.verticalScrollBar()
        sb.valueChanged.connect(self._snap)
        sb.rangeChanged.connect(lambda *_: self._fit_bar())
        sb.sliderReleased.connect(self._snap)

    def row_pitch(self) -> int:
        g = self.gridSize()
        h = g.height() if g.isValid() else self.sizeHintForRow(0)
        return max(1, h + self.spacing())

    def _fit_bar(self):
        """1 段ずつの量・見えている段の数だけの 1 頁・段の境目で終わる最大値にする（最後の段も上端がそろう）"""
        sb = self.verticalScrollBar()
        p = self.row_pitch()
        if sb.singleStep() != p:
            sb.setSingleStep(p)
        page = max(p, self.viewport().height() // p * p)
        if sb.pageStep() != page:
            sb.setPageStep(page)
        top = -(-sb.maximum() // p) * p
        if sb.maximum() != top:
            sb.setMaximum(top)
        self._snap()

    def _snap(self, *_):
        sb = self.verticalScrollBar()
        if sb.isSliderDown():
            return   # つかんでいる間は手に付いてくるようにし、放したときにそろえる
        v, p = sb.value(), self.row_pitch()
        if v % p:
            # 下へ動いたときは切り上げ、上へ動いたときは切り捨てる（見せたい項目が丸めで隠れないように）
            v = -(-v // p) * p if v > self._last else v // p * p
            v = min(v, sb.maximum())
            sb.setValue(v if v % p == 0 else v // p * p)
            return   # setValue が valueChanged を出し、そこで _last を進める
        self._last = v

    def updateGeometries(self):
        super().updateGeometries()
        self._fit_bar()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if dy == 0 and e.pixelDelta().y() == 0:
            return super().wheelEvent(e)   # 横のホイールは今までどおり
        if dy == 0:   # 量を画素でしか言わない機器は、1 段の高さを 1 目盛りとして数える
            dy = round(e.pixelDelta().y() * self.NOTCH / self.row_pitch())
        if (dy > 0) != (self._wheel > 0) and self._wheel:
            self._wheel = 0   # 向きが変わったら、ためた分を捨てる
        self._wheel += dy
        rows = int(self._wheel / self.NOTCH)   # 0 へ向けて切る（上も下も同じ扱い）
        e.accept()
        if not rows:
            return
        self._wheel -= rows * self.NOTCH
        sb = self.verticalScrollBar()
        p = self.row_pitch()
        sb.setValue(sb.value() // p * p - rows * p)


def _grid() -> QListWidget:
    v = RowGrid()
    v.setViewMode(QListView.IconMode)
    v.setIconSize(QSize(88, 120))
    v.setGridSize(QSize(100, 150))
    v.setResizeMode(QListView.Adjust)
    v.setMovement(QListView.Static)
    v.setContextMenuPolicy(Qt.CustomContextMenu)
    v.setSelectionMode(QListWidget.ExtendedSelection)   # Ctrl や Shift で何枚か選んでまとめて消せる
    return v


class StampRow(QWidget):
    """メニューの中に置くスタンプの横 1 列。押すと付き、付いている物を押すと外れて、メニューを閉じる。
    キーボードでは、上下でこの列に来て、左右で選び、Enter か Space で押す"""

    def __init__(self, menu: QMenu):
        super().__init__(menu)
        self.menu = menu
        self.buttons: list[QToolButton] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(2)
        lay.addStretch(1)
        self.setFocusPolicy(Qt.StrongFocus)

    def add(self, stamp: str, word: str, checked: bool, apply, note: str = "") -> QToolButton:
        b = QToolButton(self)
        b.setAutoRaise(True)
        b.setCheckable(True)
        b.setChecked(checked)
        b.setText(stamp)
        b.setToolTip(f"{stamp} {word}" + ("（付いています。押すと外れます）" if checked else "") + note)
        b.setAccessibleName(word)
        b.setFocusPolicy(Qt.StrongFocus)
        b.setMinimumSize(30, 28)
        b.clicked.connect(lambda on: (apply(on), self.menu.close()))
        b.installEventFilter(self)   # 左右のキーは、ボタンが先に受けるとメニューの項目が動いたので、列で先に受ける
        self.layout().insertWidget(len(self.buttons), b)
        self.buttons.append(b)
        return b

    def focusInEvent(self, event):
        # メニューが上下のキーでこの列に来たら、付いているスタンプ（無ければ左端）に合わせる
        on = [b for b in self.buttons if b.isChecked()]
        if self.buttons:
            (on or self.buttons)[0].setFocus(Qt.TabFocusReason)
        super().focusInEvent(event)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and obj in self.buttons and self._key(self.buttons.index(obj), event.key()):
            return True
        return super().eventFilter(obj, event)

    def _key(self, now: int, key) -> bool:
        if key in (Qt.Key_Left, Qt.Key_Right):
            step = -1 if key == Qt.Key_Left else 1
            self.buttons[(now + step) % len(self.buttons)].setFocus(Qt.TabFocusReason)
            return True
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.buttons[now].click()
            return True
        return False


class LibraryPanel(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self._icons: dict = {}   # 絵の道 → ((時刻, 大きさ), 小さな絵)
        self._tag_wait: dict = {}   # 作品の id → 訳し終わるのを待っている言葉（最後に確かめた編集の分だけ）
        self._away: set = set()   # 絵のファイルが無いので並べていない作品の id（索引には残っている物）
        self.refresh_hooks: list = []   # 拡張が tabs に足したタブを、並べ直すたびに作り直す関数
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        lay.addWidget(self._make_filter_bar())
        lay.addWidget(self._make_stamp_bar())
        check = QPushButton("ライブラリーを確かめる")
        check.setToolTip("一覧の絵が本当にあるか、無い物の道がどこを指しているかを確かめます（絵は読みません）")
        check.clicked.connect(self.check_library)
        lay.addWidget(check)

        self.works = _grid()
        self.works.setToolTip("保存先にある絵。未完成の絵も「未完成」の印を付けて並びます。右クリックか下のスタンプで評価（❤️😐👎🤢）と印（💥）を付けると、"
                              "好みを学びます。右クリックの「キャラクターとして登録…」で、名前を付けてキャラクターにできます")
        self.works.setItemDelegate(StampDelegate(self.works))
        self.works.itemSelectionChanged.connect(self._sync_stamp_bar)
        self.works.customContextMenuRequested.connect(lambda pos: self._menu(self.works, pos))
        # ダブルクリックは見る窓で見るだけ（キャンバスに出すと、描いている途中の絵が入れ替わって邪魔になった）。
        # キャンバスに出すのは、見る窓か右クリックの「キャンバスに置く」を選んだときだけ
        self.works.itemDoubleClicked.connect(self.view_item)
        self.tabs.addTab(self.works, "作品")

        docs_page = QWidget()
        dl = QVBoxLayout(docs_page)
        dl.setContentsMargins(0, 4, 0, 0)
        self.docs = _grid()
        self.docs.setToolTip("置いた資料。右クリックで言葉を付けたり、参考画像にしたりできます")
        self.docs.customContextMenuRequested.connect(lambda pos: self._menu(self.docs, pos))
        self.docs.itemDoubleClicked.connect(self.view_item)
        add = QPushButton("資料を足す")
        add.setToolTip("好きな絵柄の絵やメモの画像を置きます。言葉を付けると、好みに入ります")
        add.clicked.connect(self.add_doc)
        dl.addWidget(self.docs, 1)
        dl.addWidget(add)
        self.tabs.addTab(docs_page, "資料")

        from atelier.panels.library_folders import LibraryFolders
        self.folder_images = LibraryFolders(self.w)
        self.tabs.addTab(self.folder_images, "フォルダー")
        self.tabs.currentChanged.connect(self._tab_changed)
        from PySide6.QtGui import QAction
        for view in (self.works, self.docs):   # 選んだ絵を Delete キーで消す（確かめてからごみ箱へ）
            act = QAction("消す（ごみ箱へ）", view, shortcut="Delete", shortcutContext=Qt.WidgetWithChildrenShortcut)
            act.triggered.connect(lambda _=False, v=view: self.w.delete_images([it.data(Qt.UserRole + 1) for it in v.selectedItems()]))
            view.addAction(act)
        # 小さな絵は、見える所に来た項目だけを読む（全部を先に読むと、何百枚で起動が数秒待たされた）
        self.icon_reads = 0   # 読んだ小さな絵の数（測るため）
        self._lazy = QTimer(self)
        self._lazy.setSingleShot(True)
        self._lazy.setInterval(15)
        self._lazy.timeout.connect(self.load_visible_icons)
        for view in (self.works, self.docs):
            view.verticalScrollBar().valueChanged.connect(self._lazy.start)
            view.verticalScrollBar().rangeChanged.connect(self._lazy.start)
            view.viewport().installEventFilter(self)
        self.refresh()

    # ---- 一覧の絞り込み（期間とフォルダ） ----
    def _make_filter_bar(self) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.period = QComboBox()
        for key, word, _days in PERIODS:
            self.period.addItem(word, key)
        self.period.setToolTip("作品の一覧に出す期間です。この期間に作った・変えた作品だけを出します（ほかの作品は隠すだけで消しません）")
        store = self.w.settings.store
        got = self.period.findData(str(store.value(PERIOD_KEY, "week") or "week"))
        self.period.setCurrentIndex(got if got >= 0 else 0)
        self.period.currentIndexChanged.connect(self._period_changed)
        row.addWidget(self.period)
        self.folder_button = QToolButton()
        self.folder_button.setText("フォルダー")
        self.folder_button.setToolTip("フォルダーごとに、作品の一覧へ出す・隠すを選びます（隠すだけで消しません）")
        self.folder_button.setPopupMode(QToolButton.InstantPopup)
        self.folder_menu = QMenu(self.folder_button)
        self.folder_menu.aboutToShow.connect(self._fill_folder_menu)
        self.folder_button.setMenu(self.folder_menu)
        row.addWidget(self.folder_button)
        row.addStretch(1)
        self.shown_label = QLabel()
        self.shown_label.setStyleSheet("color: palette(mid);")
        row.addWidget(self.shown_label)
        self.filter_bar = bar
        return bar

    def period_key(self) -> str:
        return self.period.currentData() or "week"

    def hidden_folders(self) -> set[str]:
        raw = self.w.settings.store.value(HIDDEN_KEY, [])
        if isinstance(raw, str):   # QSettings は 1 つだけの一覧を文字で返すことがある
            raw = [raw] if raw else []
        return {str(x) for x in (raw or [])}

    def _save_hidden(self, hidden):
        store = self.w.settings.store
        if hidden:
            store.setValue(HIDDEN_KEY, sorted(hidden))
        else:
            store.remove(HIDDEN_KEY)

    def set_period(self, key: str):
        got = self.period.findData(key)
        if got >= 0:
            self.period.setCurrentIndex(got)

    def _period_changed(self, _i):
        self.w.settings.store.setValue(PERIOD_KEY, self.period_key())
        self.refresh_works()

    def set_folder_hidden(self, folder: str, hide: bool):
        """folder（作品の入っているフォルダ。folder_key の形）を一覧から隠す・出す"""
        hidden = self.hidden_folders()
        (hidden.add if hide else hidden.discard)(folder)
        self._save_hidden(hidden)
        self.refresh_works()

    def show_all_folders(self):
        self._save_hidden(set())
        self.refresh_works()

    def folder_word(self, key: str) -> str:
        """フォルダの見出し。保存先の中なら保存先からの道、外なら道そのもの"""
        out = self.w.settings.get("output_dir")
        if out:
            base = os.path.normcase(os.path.abspath(str(out)))
            if key == base:
                return "保存先"
            if key.startswith(base + os.sep):
                return key[len(base) + 1:]
        return key

    def _fill_folder_menu(self):
        m = self.folder_menu
        m.clear()
        m.setToolTipsVisible(True)
        hidden = self.hidden_folders()
        keys = sorted({folder_key(it["path"]) for it in self._listed()} | hidden, reverse=True)
        if not keys:
            m.addAction("作品がありません").setEnabled(False)
            return
        for key in keys:
            act = m.addAction(self.folder_word(key))
            act.setCheckable(True)
            act.setChecked(key not in hidden)
            act.setToolTip(("チェックを外すと、このフォルダーの作品を一覧から隠します" if key not in hidden else
                            "隠しています。チェックを付けると一覧に戻します") + "（ファイルは消しません）")
            act.toggled.connect(lambda on, k=key: self.set_folder_hidden(k, not on))
        m.addSeparator()
        every = m.addAction("全部のフォルダーを出す", self.show_all_folders)
        every.setEnabled(bool(hidden))

    def _present_works(self) -> list[dict]:
        """絵のファイルが今ある作品。無い物は控え、枚数やフォルダーの一覧からも除く（_listed）"""
        lib = self.w.library
        rows = list(lib.present(lib.listing()))
        have = {i["id"] for i in rows}
        self._away = {i["id"] for i in lib.listing() if i["id"] not in have}
        return rows

    def _listed(self) -> list[dict]:
        """前に並べたときに絵のあった作品と、そのあと足した作品（ファイルは見ないので、1 枚足すたびに呼んでも軽い）"""
        return [i for i in self.w.library.listing() if i["id"] not in self._away]

    def _shown_works(self) -> list[dict]:
        return visible_works(self._present_works(), self.period_key(), self.hidden_folders())

    def refresh_works(self):
        """作品の一覧だけを並べ直す（絞り込みを変えたとき。読んだ小さな絵は使い回す）"""
        rows = self._present_works()
        shown = visible_works(rows, self.period_key(), self.hidden_folders())
        self.works.clear()
        for it in shown:
            self.works.addItem(self._item(it))
        self._count_shown(len(shown), len(rows))
        self._lazy.start()

    def _count_shown(self, shown: int, total: int):
        self.shown_label.setText(f"{shown} / {total} 枚" if shown != total else f"{total} 枚")
        self.shown_label.setToolTip(f"作品 {total} 枚のうち、{shown} 枚を出しています。期間とフォルダーで隠した作品は消えていません"
                                    if shown != total else f"作品 {total} 枚を全部出しています")

    # ---- 小さな絵を見える所だけ読む ----
    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Show, QEvent.Resize) and obj in (self.works.viewport(), self.docs.viewport()):
            self._lazy.start()
        return super().eventFilter(obj, event)

    def load_visible_icons(self):
        for view in (self.works, self.docs):
            port = view.viewport()
            if not port.isVisible():
                continue
            area = port.rect()
            for i in range(view.count()):
                item = view.item(i)
                if not item.data(PENDING_ROLE) or not view.visualItemRect(item).intersects(area):
                    continue
                item.setData(PENDING_ROLE, False)
                icon = self._icon(item.data(Qt.UserRole + 1))
                if icon is not None:
                    item.setIcon(icon)

    def _blank_icon(self) -> QIcon:
        """まだ読んでいない小さな絵の代わり（薄い灰色の板）"""
        if getattr(self, "_wait_icon", None) is None:
            pm = QPixmap(176, 240)
            pm.fill(QColor("#eeeeee"))
            self._wait_icon = QIcon(pm)
        return self._wait_icon

    # ---- 見る窓 ----
    def view_item(self, item: QListWidgetItem):
        """見る窓で見る（キャンバス・レイヤー・履歴・作業の保存には触らない）。前と次は今の一覧の並びで動く"""
        view = item.listWidget()
        path = item.data(Qt.UserRole + 1)
        entry = self.w.library.get(item.data(Qt.UserRole))
        if entry is None or not exists(entry):
            self._need(item.data(Qt.UserRole), path, lambda: None)
            return None
        paths = [view.item(i).data(Qt.UserRole + 1) for i in range(view.count())]
        paths = [p for p in paths if Path(p).is_file()]
        from atelier.panels.image_viewer import viewer_of
        v = viewer_of(self.w)
        v.show_paths(paths, paths.index(path) if path in paths else 0, self.place_path)
        return v

    def place_item(self, item: QListWidgetItem):
        """キャンバスに置く（利用者が選んだときだけ。前のダブルクリックの開き方と同じ）"""
        self._need(item.data(Qt.UserRole), item.data(Qt.UserRole + 1), lambda: self._place(item.data(Qt.UserRole + 1)))

    def place_path(self, path: str):
        """見る窓の「キャンバスに置く」。作品はレイヤーごと戻し、資料は絵 1 枚を開く"""
        entry = next((e for e in self.w.library.items if e["path"] == str(path)), None)
        if entry is None:
            self.w.open_path(str(path))
            return
        self._need(entry["id"], entry["path"], lambda: self._place(entry["path"]))

    def _place(self, path: str):
        entry = next((e for e in self.w.library.items if e["path"] == str(path)), None)
        if entry is not None and entry["kind"] == "work":
            self.w.open_library_work(path)
        else:
            self.w.open_path(str(path))

    # ---- スタンプの帯 ----
    def _make_stamp_bar(self) -> QWidget:
        """作品を選んでいる時だけ出す、スタンプの小さな帯。押すと付き、もう一度押すと外れる（評価は 1 つだけ、印は評価と一緒に）"""
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.stamp_buttons: dict = {}
        keys = [("rating", v) for v in STAMP] + [("flag", f) for f in FLAGS]
        for kind, key in keys:
            b = QToolButton()
            b.setAutoRaise(True)
            b.setCheckable(True)
            stamp = STAMP[key] if kind == "rating" else FLAG_STAMP.get(key, "🏷️")
            word = RATING_WORD[key] if kind == "rating" else FLAGS[key]
            b.setText(stamp)
            b.setToolTip(f"{stamp} {word}" + ("（好みとは別の印。好みには数えません）" if kind == "flag" else ""))
            b.clicked.connect(lambda on, k=kind, v=key: self._stamp_clicked(k, v, on))
            row.addWidget(b)
            self.stamp_buttons[(kind, key)] = b
        row.addStretch(1)
        bar.setVisible(False)
        self.stamp_bar = bar
        return bar

    def _selected_works(self) -> list[dict]:
        lib = self.w.library
        rows = [lib.get(it.data(Qt.UserRole)) for it in self.works.selectedItems()]
        return [r for r in rows if r and r.get("kind") == "work"]

    def _sync_stamp_bar(self):
        chosen = self._selected_works() if self.tabs.currentWidget() is self.works else []
        self.stamp_bar.setVisible(bool(chosen))
        for (kind, key), b in self.stamp_buttons.items():
            on = bool(chosen) and all((r["rating"] == key) if kind == "rating" else (key in r.get("flags", []))
                                      for r in chosen)
            b.setChecked(on)

    def _stamp_clicked(self, kind: str, key, on: bool):
        """選んでいる作品すべてに、スタンプを付ける・外す"""
        lib = self.w.library
        chosen = self._selected_works()
        for r in chosen:
            if kind == "rating":
                lib.rate(r["id"], key if on else NONE)
            else:
                lib.set_flag(r["id"], key, on)
        if chosen and kind == "rating":
            self.w.feature_tour("taste")
        self.relabel([r["path"] for r in chosen])
        self._sync_stamp_bar()

    def _tab_changed(self, _index):
        self._sync_stamp_bar()
        self.filter_bar.setVisible(self.tabs.currentWidget() is self.works)
        self._lazy.start()
        if self.tabs.currentWidget() is self.folder_images:
            self.folder_images.activate()

    # ---- 見せる ----
    def _cached_icon(self, path: str) -> QIcon | None:
        """前に読んだ小さな絵（ファイルの時刻と大きさが同じときだけ）。無ければ読まずに None"""
        hit = self._icons.get(path)
        if hit is None:
            return None
        try:
            st = Path(path).stat()
        except OSError:
            return None
        return hit[1] if hit[0] == (st.st_mtime_ns, st.st_size) else None

    def _icon(self, path: str) -> QIcon | None:
        """小さな絵。絵のファイルの時刻と大きさが同じなら、前に縮めた物を使い回す。
        前は評価を 1 つ付けるたびに一覧を作り直し、全部の絵（832×1216 の PNG）を画面の糸で読み直して、
        150 枚で 1 回 3〜5 秒固まった"""
        try:
            st = Path(path).stat()
        except OSError:
            self._icons.pop(path, None)
            return None
        key = (st.st_mtime_ns, st.st_size)
        hit = self._icons.get(path)
        if hit is not None and hit[0] == key:
            return hit[1]
        from PySide6.QtGui import QImageReader
        from atelier.files import project_file as project
        self.icon_reads += 1
        if path.lower().endswith(project.READABLE):   # 絵の無い作業ファイルの項目は、見えているレイヤーを重ねて縮める
            img = project.preview(path)
            img = img.scaled(176, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not img.isNull() else img
            icon = QIcon(QPixmap.fromImage(img)) if not img.isNull() else None
            self._icons[path] = (key, icon)
            return icon
        reader = QImageReader(path)
        size = reader.size()
        if size.isValid() and size.width() > 0 and size.height() > 0:
            reader.setScaledSize(size.scaled(176, 240, Qt.KeepAspectRatio))   # 読みながら縮める（全部の大きさで持たない）
        img = reader.read()
        icon = QIcon(QPixmap.fromImage(img)) if not img.isNull() else None
        self._icons[path] = (key, icon)
        return icon

    def _missing_icon(self) -> QIcon:
        """ファイルが無い項目の印。縮小の絵の代わりに、灰色の枠と「？」を描く"""
        if getattr(self, "_gone_icon", None) is None:
            from PySide6.QtGui import QColor, QFont, QPainter, QPen
            pm = QPixmap(176, 240)
            pm.fill(QColor("#e6e6e6"))
            qp = QPainter(pm)
            qp.setPen(QPen(QColor("#999999"), 4, Qt.DashLine))
            qp.drawRect(4, 4, 168, 232)
            f = QFont()
            f.setPixelSize(96)
            qp.setFont(f)
            qp.setPen(QColor("#888888"))
            qp.drawText(pm.rect(), Qt.AlignCenter, "?")
            qp.end()
            self._gone_icon = QIcon(pm)
        return self._gone_icon

    def _label(self, it: dict) -> str:
        if not exists(it):
            return "ファイルが無い"
        star = "★" if it["kind"] == "work" and it["path"] in self._favs else ""
        if it["kind"] == "work" and it.get("verdict") in VERDICT_WORD:
            # 利用者が付けた判定は「（手動）」を添え、AI の判定（印だけ）と見分けられるようにする
            return f"{star}{VERDICT_WORD[it['verdict']]}（手動）"
        if it["kind"] == "work" and it.get("unfinished"):
            return "未完成"
        return star if it["kind"] == "work" else (it["note"] or Path(it["path"]).name)[:10]

    @staticmethod
    def _stamp_tip(it: dict) -> str:
        marks = stamps(it) if it["kind"] == "work" else []
        return "評価: " + "　".join(f"{s} {w}" for s, w in marks) if marks else ""

    def _item(self, it: dict) -> QListWidgetItem:
        item = QListWidgetItem(self._label(it))
        gone = not exists(it)
        icon = self._missing_icon() if gone else self._cached_icon(it["path"])
        if icon is None and not gone:
            icon = self._blank_icon()
            item.setData(PENDING_ROLE, True)   # 見える所に来たら load_visible_icons が読む
        if icon is not None:
            item.setIcon(icon)
        item.setData(Qt.UserRole, it["id"])
        item.setData(Qt.UserRole + 1, it["path"])
        item.setData(STAMPS_ROLE, stamps(it) if it["kind"] == "work" else [])
        item.setToolTip(self._tip(it))
        return item

    def _tip(self, it: dict) -> str:
        gone = not exists(it)
        tip = [f"ファイルが見つかりません（{it['path']}）" if gone else
               "未完成の絵（完成の絵と同じ保存先にあります。好みと学習には入りません）" if it.get("unfinished") else "",
               verdict_line(it), self._stamp_tip(it), it["added"], it.get("text") or it.get("note", "")]
        if it.get("tags"):
            tip.append("言葉: " + ", ".join(it["tags"]))
        return "\n".join(t for t in tip if t)

    def add(self, item: dict):
        """足した 1 枚だけを先頭に並べる（全部を読み直さない）。同じ絵が並んでいれば並べ直さない"""
        view = self.works if item["kind"] == "work" else self.docs
        if any(view.item(i).data(Qt.UserRole) == item["id"] for i in range(view.count())):
            return
        if view is self.works and not visible_works([item], self.period_key(), self.hidden_folders()):
            return   # 隠したフォルダの絵は並べない（索引には入っている）
        view.insertItem(0, self._item(item))
        if view is self.works:
            self._away.discard(item["id"])
            self._count_shown(self.works.count(), len(self._listed()))
        self._lazy.start()

    def reicon(self, path: str):
        """絵のファイルを書き直した作品の小さな絵を作り直す（並びは変えない）"""
        self._icons.pop(str(path), None)
        items = [view.item(i) for view in (self.works, self.docs) for i in range(view.count())
                 if view.item(i).data(Qt.UserRole + 1) == str(path)]
        if not items:
            return   # 並べていない絵（隠した物）は読まない
        icon = self._icon(str(path))
        if icon is None:
            return
        for item in items:
            item.setIcon(icon)
            item.setData(PENDING_ROLE, False)

    def show_unfinished(self):
        """未完成の絵を見せる。未完成は作品の一覧に印付きで並んでいるので、作品のタブを出して先頭の未完成を選ぶ"""
        if not self.w.panel_in_front("library"):
            self.w.toggle_panel("library")
        self.tabs.setCurrentWidget(self.works)
        for attempt in range(2):
            for i in range(self.works.count()):
                entry = self.w.library.get(self.works.item(i).data(Qt.UserRole))
                if entry and entry.get("unfinished"):
                    self.works.setCurrentRow(i)
                    return
            if attempt or self.period_key() == "all" or not any(i.get("unfinished") for i in self._listed()):
                return
            self.set_period("all")   # 期間の外にしか未完成が無いときは、全部を出して見せる

    def refresh(self):
        from atelier.ai.own_style import favorites
        self._favs = set(favorites())   # 1 回だけ読み、並べる絵ごとに読み直さない
        lib = self.w.library
        # 保存先のファイルを正とする。ファイルの無くなった作品の行は索引から外す（「ファイルが無い」で並べて残さない）。
        # 外付けを外している間などフォルダーごと見えない作品は、並べないだけで索引には残る（外すかは apply が決める）
        rows = self._present_works()
        lib.apply({"gone": {i["id"]: i["path"] for i in lib.listing() if i["id"] in self._away}})
        shown = visible_works(rows, self.period_key(), self.hidden_folders())
        for view, got in ((self.works, shown), (self.docs, lib.docs())):
            view.clear()
            for it in got:
                view.addItem(self._item(it))
        self._count_shown(len(shown), len(rows))
        self._lazy.start()
        live = {it["path"] for it in lib.items}
        for gone in [p for p in self._icons if p not in live]:   # 消した絵の小さな絵は持ち続けない
            self._icons.pop(gone, None)
        for hook in self.refresh_hooks:
            hook()

    def relabel(self, paths=None):
        """評価・★ が変わった絵の見出しだけを書き直す（一覧は作り直さず、絵も読み直さない）"""
        from atelier.ai.own_style import favorites
        self._favs = set(favorites())
        want = None if paths is None else {str(p) for p in paths}
        lib = self.w.library
        for i in range(self.works.count()):
            item = self.works.item(i)
            path = item.data(Qt.UserRole + 1)
            if want is not None and path not in want:
                continue
            entry = lib.get(item.data(Qt.UserRole))
            if entry:
                item.setText(self._label(entry))
                item.setData(STAMPS_ROLE, stamps(entry))
                item.setToolTip(self._tip(entry))
        self._sync_stamp_bar()

    def drop(self, paths):
        """消した絵を一覧から外す（ほかの絵は作り直さない）"""
        gone = {str(p) for p in paths}
        for view in (self.works, self.docs):
            for i in reversed(range(view.count())):
                if view.item(i).data(Qt.UserRole + 1) in gone:
                    view.takeItem(i)
        for p in gone:
            self._icons.pop(p, None)

    # ---- 操作 ----
    def _stamp_row_action(self, menu: QMenu, item_id: str, entry: dict) -> QWidgetAction:
        """右クリックのメニューに入れる、スタンプ（評価 4 つと壊れてるの印）の横 1 列"""
        row = StampRow(menu)
        flags = entry.get("flags", [])
        for value in STAMP:
            row.add(STAMP[value], RATING_WORD[value], entry["rating"] == value,
                    lambda on, v=value: self.rate(item_id, v if on else NONE))
        for flag in FLAGS:
            row.add(FLAG_STAMP.get(flag, "🏷️"), FLAGS[flag], flag in flags,
                    lambda on, f=flag: self.set_flag(item_id, f, on),
                    "（好みの評価とは別の印です。壊れた絵は検品の崩れの手本として残し、好みには数えません）")
        act = QWidgetAction(menu)
        act.setDefaultWidget(row)
        act.setText("スタンプ")   # 項目の名前。ほかの試験や読み上げが文字で探せるように
        return act

    def _menu(self, view: QListWidget, pos, run: bool = True):
        from atelier.app.main_window import exec_once
        it = view.itemAt(pos)
        if not it:   # 絵の無い所でも、使えるメニューを出す
            m = self.w.area_menu("library")
            if not run:
                return m
            exec_once(m, view.mapToGlobal(pos))
            return None
        lib, item_id, path = self.w.library, it.data(Qt.UserRole), it.data(Qt.UserRole + 1)
        entry = lib.get(item_id)
        m = QMenu(self)
        m.setToolTipsVisible(True)
        if entry is None or not exists(entry):
            # 絵が無いので、開く・置く・参考にするは出さず、外すか探すかだけを選べるようにする
            head = m.addAction("ファイルが見つかりません")
            head.setEnabled(False)
            m.addAction("場所を探す…", lambda: self.locate(item_id, path)).setToolTip(path)
            m.addAction("一覧から外す", lambda: self.forget(self._chosen(view, path)))
            if not run:
                return m
            exec_once(m, view.mapToGlobal(pos))
            return None
        if entry["kind"] == "work":
            # 評価と印は、縦に 6 行並べると長かったので、スタンプを横 1 列に並べる。名前はツールチップに出す。
            # 好みは 1 つだけ選べ、選んでいる物をもう一度押すと外れる（「評価を外す」の行はこれと同じなので置かない）
            m.addAction(self._stamp_row_action(m, item_id, entry))   # キーの下 1 回で届くよう、スタンプの列を一番上に置く
            m.addSeparator()
            m.addAction("見る", lambda: self.view_item(it)).setToolTip(
                "別の窓で見ます。キャンバス・レイヤー・履歴には触らないので、描いている途中でも開けます")
            m.addAction("キャンバスに置く", lambda: self.place_item(it)).setToolTip(
                "この絵をキャンバスに開きます。今の絵は元に戻すで戻せます")
            m.addAction("このフォルダーを隠す", lambda: self.set_folder_hidden(folder_key(path), True)).setToolTip(
                "このフォルダーの作品を一覧から隠します（消しません）。「フォルダー」から戻せます")
            m.addSeparator()
            from atelier.ai import own_style as ownstyle
            m.addAction("★ お気に入りを外す" if ownstyle.is_favorite(path) else "★ お気に入りにする",
                        lambda: (ownstyle.toggle(path), self.relabel([path])))
            m.addAction("学習用に集める", self.w.collect_favorites)
            m.addSeparator()
            m.addAction("この設定で描き直す", lambda: self.w.redo_from(path))
            m.addSeparator()
            self._verdict_actions(m, item_id, entry)
            m.addSeparator()
            reg = m.addAction("キャラクターとして登録…", lambda: self.register_character(path))
            reg.setToolTip("この絵に名前を付けて、キャラクターとして登録します（絵は写さず、置き場の道だけを残します）")
            for ch in self.characters_of(path):
                name = ch["name"]
                m.addAction(f"キャラクター「{name}」の名前を直す…", lambda n=name: self.rename_character(n))
                m.addAction(f"キャラクター「{name}」の登録を外す", lambda n=name: self.unregister_character(n, path))
        else:
            m.addAction("見る", lambda: self.view_item(it)).setToolTip(
                "別の窓で見ます。キャンバス・レイヤー・履歴には触らないので、描いている途中でも開けます")
            m.addAction("キャンバスに置く", lambda: self.place_item(it)).setToolTip(
                "この絵をキャンバスに開きます。今の絵は元に戻すで戻せます")
            m.addSeparator()
            m.addAction("参考画像にする", lambda: (self.w.reference.load(path), self.w.ai_panel.use_ref.setChecked(True)))
        m.addAction("今の絵に重ねる", lambda: self.w.layer_from_file(path, "ライブラリーの絵"))
        m.addAction("編集する（囲んで直す）", lambda: self.w.edit_image(path))
        m.addAction("言葉を付ける…", lambda: self.tag(item_id))
        m.addSeparator()
        m.addAction("フォルダーを開く", lambda: self.w.open_folder(path)).setToolTip("この絵の置いてあるフォルダーを開きます")
        # 消すのはごみ箱へ移す 1 つにまとめる（「一覧から外す」と並ぶと、どちらを選ぶかで手間が増えた）。
        # 資料の写しも作品の絵も、すぐには消さずごみ箱へ移す（「ファイル」→「ごみ箱…」から戻せる）
        m.addAction("消す（ごみ箱へ）…", lambda: self.w.delete_images(self._chosen(view, path)))
        if not run:
            return m
        exec_once(m, view.mapToGlobal(pos))

    def _need(self, item_id: str, path: str, then):
        """絵があれば then を動かす。無ければ落とさずに知らせ、「一覧から外す」「場所を探す」を選べるようにする"""
        entry = self.w.library.get(item_id)
        if entry is not None and exists(entry):
            then()
            return
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("ファイルが見つかりません")
        box.setText(f"ファイルが見つかりません（{path}）")
        box.setInformativeText("消されたか、動かされた絵です。")
        find = box.addButton("場所を探す…", QMessageBox.AcceptRole)
        drop = box.addButton("一覧から外す", QMessageBox.DestructiveRole)
        box.addButton("閉じる", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is find:
            self.locate(item_id, path)
        elif box.clickedButton() is drop:
            self.forget([path])

    def locate(self, item_id: str, path: str):
        """ファイルが無い項目の絵を、利用者に探してもらって付け替える"""
        new, _ = QFileDialog.getOpenFileName(self, tr("絵の場所を探す"), "", tr("画像 (*.png *.jpg *.jpeg *.webp)"))
        if not new:
            return
        if self.w.library.relocate(item_id, new):
            self.refresh()
            self.w.notify("場所を付け替えました", "ok", new)
        else:
            self.w.notify("付け替えられませんでした", "error", f"ファイルが見つかりません（{new}）")

    def forget(self, paths: list[str]):
        """一覧から外す。ファイルの無い項目は、ごみ箱へ移す物が無いので記録だけを外す"""
        lib = self.w.library
        for entry in [e for e in lib.items if e["path"] in set(paths)]:
            if entry["kind"] == "doc" and exists(entry):
                continue   # 資料の写しがある物は、ここでは消さない（ごみ箱の経路で消す）
            lib.items.remove(entry)
        lib.save()
        self.drop(paths)

    def _chosen(self, view: QListWidget, path: str) -> list[str]:
        """右クリックした絵と、一緒に選んでいる絵"""
        picked = [it.data(Qt.UserRole + 1) for it in view.selectedItems()]
        return picked if path in picked else [path]

    # ---- キャラクターの登録（置き場は参考画像の組 atelier/ai/references.py の「キャラクター」の組） ----
    def characters_of(self, path: str) -> list[dict]:
        """この絵を持つキャラクター"""
        from atelier.ai.references import RefSets
        want = str(Path(path))
        return [d for d in RefSets().all() if d["kind"] == "character" and want in d.get("images", [])]

    def register_character(self, path: str, name: str | None = None) -> dict | None:
        """絵を、名前を付けたキャラクターとして登録する。同じ名前があれば、その組に絵を足す"""
        from atelier.ai.references import RefSets
        if name is None:
            name, ok = QInputDialog.getText(self, "キャラクターとして登録", "キャラクターの名前",
                                            text=Path(path).stem)
            if not ok:
                return None
        name = (name or "").strip()
        if not name:
            self.w.notify("名前が空なので登録しませんでした", "info")
            return None
        store = RefSets()
        old = store.get(name)
        if old is not None and old["kind"] != "character":
            self.w.notify("同じ名前の模型の組があります", "error", f"「{name}」は別の名前にしてください")
            return None
        d = store.put(name, "character", (old or {}).get("target") or name, [path])
        self.w.notify(f"キャラクター「{name}」を登録しました", "ok",
                      "右クリックで名前を直す・登録を外すができます。「学習セット」の窓でも直せます")
        return d

    def rename_character(self, old: str, new: str | None = None) -> dict | None:
        from atelier.ai.references import RefSets
        if new is None:
            new, ok = QInputDialog.getText(self, "キャラクターの名前を直す", "新しい名前", text=old)
            if not ok:
                return None
        try:
            d = RefSets().rename(old, new)
        except ValueError as e:
            self.w.notify("名前を直せませんでした", "error", str(e))
            return None
        self.w.notify(f"キャラクターの名前を「{d['name']}」に直しました", "ok")
        return d

    def unregister_character(self, name: str, path: str):
        """この絵をキャラクターから外す。絵が残っていなければ、キャラクターそのものを消す（絵のファイルは消さない）"""
        from atelier.ai.references import RefSets
        left = RefSets().drop_image(name, path)
        self.w.notify(f"キャラクター「{name}」の登録を外しました" if left is None else
                      f"キャラクター「{name}」からこの絵を外しました（残り {len(left['images'])} 枚）", "ok")

    # ---- 完成・未完成の判定（利用者が手で付ける。AI の判定より優先する） ----
    VERDICT_TIPS = {
        FINISHED: "この絵を完成にします。AI が未完成とした絵でも、あなたの判定を優先します。続きから描く一覧からは外します",
        UNFINISHED: "この絵を未完成にします。AI が完成とした絵でも、あなたの判定を優先します。続きから描く一覧（再開）に入ります",
        None: "あなたの判定を外し、AI の検品の判定に戻します",
    }

    def _verdict_actions(self, m: QMenu, item_id: str, entry: dict):
        """右クリックのメニューに、判定の付け替え・元に戻す・詳細を足す"""
        m.setToolTipsVisible(True)
        now = entry.get("verdict")
        for verdict, word in ((FINISHED, "完成にする"), (UNFINISHED, "未完成にする")):
            act = m.addAction(word, lambda v=verdict: self.set_verdict(item_id, v))
            act.setToolTip(self.VERDICT_TIPS[verdict])
            act.setEnabled(now != verdict)   # AI と同じ判定でも、利用者が確かめた印として付けられる
        if now is not None:
            m.addAction("AI の判定に戻す", lambda: self.set_verdict(item_id, None)).setToolTip(self.VERDICT_TIPS[None])
        if self.w.library.can_undo_verdict(item_id):
            m.addAction("判定の付け替えを元に戻す", self.undo_verdict).setToolTip("直前に付け替えた判定を、前の判定に戻します")
        m.addAction("詳細…", lambda: self.show_detail(item_id)).setToolTip(
            "この絵の AI の判定とあなたの判定を並べて見て、完成・未完成を付け替えます")

    def set_verdict(self, item_id: str, verdict: str | None, reason: str = "") -> dict | None:
        """判定を付け、続きから描く一覧と、検品の学びの記録を合わせる"""
        item = self.w.library.set_verdict(item_id, verdict, reason)
        if item is None:
            return None
        self._after_verdict(item)
        if verdict is not None:
            from atelier.ai import own_style as ownstyle
            # 利用者の判定は検品の学びの材料にする（完成は通す、未完成は戻す）。学べなくても判定は残す
            ownstyle.learn_from(item["path"], "pass" if verdict == FINISHED else "reject", item.get("verdict_reason", ""))
            self.w.say(f"「{Path(item['path']).name}」を{VERDICT_WORD[verdict]}にしました（元に戻せます）")
        else:
            self.w.say(f"「{Path(item['path']).name}」を AI の判定に戻しました")
        return item

    def undo_verdict(self) -> dict | None:
        item = self.w.library.undo_verdict()
        if item is not None:
            self._after_verdict(item)
            self.w.say(f"「{Path(item['path']).name}」の判定を元に戻しました")
        return item

    def _after_verdict(self, item: dict):
        sync_resume_list(item)
        self.relabel([item["path"]])
        if hasattr(self.w, "offer_paused"):
            self.w.offer_paused(quiet=True)   # 進み具合の欄の「再開」を、今の一覧に合わせる

    def show_detail(self, item_id: str):
        from atelier.panels.work_detail import WorkDetailDialog
        entry = self.w.library.get(item_id)
        if entry is None:
            return None
        dlg = WorkDetailDialog(self, item_id)
        dlg.show()
        self._detail = dlg   # 閉じるまで持つ
        return dlg

    def rate(self, item_id: str, rating: int):
        self.w.library.rate(item_id, rating)
        self.w.feature_tour("taste")
        entry = self.w.library.get(item_id)
        self.relabel([entry["path"]] if entry else None)

    def set_flag(self, item_id: str, flag: str, on: bool):
        self.w.library.set_flag(item_id, flag, on)
        entry = self.w.library.get(item_id)
        self.relabel([entry["path"]] if entry else None)

    def tag(self, item_id: str, text: str | None = None):
        entry = self.w.library.get(item_id)
        if not entry:
            return
        if text is None:
            # 訳し終わるのを待っている言葉があれば、それを初めの値にする。空で出すと、書き足したときに先の言葉が消えた
            text, ok = QInputDialog.getText(self, "言葉を付ける", "この絵の好きな所（読点かカンマで区切る。例: 赤い髪、水彩）",
                                            text=", ".join(t.strip() for t in self._tag_wait.get(item_id, entry["tags"])))
            if not ok:
                return
        words = [t for t in text.replace("、", ",").split(",")]
        tr = self.w.studio.words
        # 作品ごとに、最後に確かめた編集だけを残す。訳し終わる前に同じ作品を直すと、遅れて返った訳が後の編集を上書きした（#620）
        self._tag_wait[item_id] = words

        def work():
            return [tr.to_prompt(t) if _has_ja(t) else t for t in words]

        def done(tags):
            if self._tag_wait.get(item_id) is not words:
                return
            del self._tag_wait[item_id]
            if isinstance(tags, BaseException):
                tags = words   # 訳せなければ書いた言葉のまま残す
            self.w.library.set_tags(item_id, tags)
            self.refresh()
        if any(_has_ja(t) for t in words) and hasattr(tr, "ask") and hasattr(self.w, "in_background"):
            self.w.in_background(work, done)   # 言葉の模型で訳すのは裏で（画面の糸で訳すと数秒固まる）
        else:
            done(work())

    def add_doc(self, path: str | None = None, note: str | None = None):
        if not isinstance(path, (str, Path)):   # ボタンからは clicked の真偽（False）が来る。前はそれを道として読み、押すたびに落ちた
            path, _ = QFileDialog.getOpenFileName(self, tr("資料を足す"), "", tr("画像 (*.png *.jpg *.jpeg *.webp)"))
            if not path:
                return
        if note is None:
            note, ok = QInputDialog.getText(self, "資料のメモ", "この資料のどこが好きか（空でもよい）")
            if not ok:
                note = ""
        self.w.library.add_doc(path, note)
        self.w.feature_tour("library")
        self.tabs.setCurrentIndex(1)
        self.refresh()

    def check_library(self):
        """一覧の絵が本当にあるかを確かめ、結果の窓を出す（絵は読まず、あるかないかだけ見る）。
        開いてから外で一覧が変わっていても、一覧を読み直してから確かめる"""
        self.w.library.load()
        rep = self.w.library.check()
        if not self.w.library.unread:
            self.w.library.trouble = ""   # 壊れていたことは、下の結果の窓で伝える
        self.w._watch_index()
        self.refresh()
        LibraryCheckDialog(self, rep).exec()

    def make_preset(self):
        from atelier.panels.ai_panel import STYLE_TAGS
        p = self.w.library.profile()
        if not p["tags"] and not p["style"]:
            self.w.notify("まだ好みが足りません", "info", "「好き」を付けた絵が増えると作れます")
            return
        data = self.w.ai_panel.current()
        if p["style"] in STYLE_TAGS:
            data["style"] = p["style"]
        self.w.ai_panel.save_preset("あなたの好み", data)


def resume_key(path: str) -> str:
    from atelier.files import pause_keep as pausekeep
    return pausekeep.key("image", str(path))


def sync_resume_list(item: dict):
    """利用者が未完成にした絵は、続きから描く一覧（一時停止の再開と同じ置き場）に入れ、それ以外は外す"""
    from atelier.files import pause_keep as pausekeep
    k = resume_key(item["path"])
    if item.get("verdict") == UNFINISHED:
        pausekeep.save(k, "image", f"未完成にした絵「{Path(item['path']).name}」",
                       {"path": item["path"], "text": item.get("text", ""), "item": item["id"]})
    else:
        pausekeep.clear(k)


def _has_ja(text: str) -> bool:
    return any(ord(ch) > 0x3000 for ch in text)


def taste_text(p: dict) -> str:
    """読み取った好みを、設定の窓の「好み」に出す文にする"""
    if p["rated"] == 0:
        text = "まだ好みを読み取れていません。\nライブラリーの作品を右クリックして「好き」「いまいち」「嫌い」「不快」を付けるか、資料に言葉を付けてください。"
    else:
        lines = [f"「好き」の絵 {p['liked']} 枚から読み取りました。"]
        if p["style"]:
            lines.append(f"よく選ぶ画風: {p['style']}")
        if p["tags"]:
            lines.append("好きな要素: " + ", ".join(p["tags"]))
        if p["avoid"]:
            lines.append("避ける要素: " + ", ".join(p["avoid"]))
        if not p["tags"] and not p["avoid"]:
            lines.append("同じ要素が 2 回以上出るまで、言葉は足しません。")
        text = "\n".join(lines)
    if p.get("broken"):
        text += f"\n「壊れてる」の絵 {p['broken']} 枚は、好みに数えず、崩れの手本として残しています。"
    return text
