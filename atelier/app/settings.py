"""設定。値は利用者ごとに残し（QSettings）、設定ウィンドウで変える。設定を足すときは FIELDS に 1 行足す。

模型（絵の模型・言葉の模型・模型の置き場）は設定ウィンドウに出さない。模型の管理（atelier/models/manager.py）の 1 か所で選ぶ。
設定と管理の 2 か所に入口があると、片方で選んだ物がもう片方に古いまま残って食い違ったため。値は同じ QSettings に置く（MODEL_FIELDS）。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from atelier.ui.i18n import t as tr
from atelier.app import debug_log as debuglog
from atelier.ai.engine import IMAGE_MODEL
from atelier.files.paths import default_output_dir

# 描き方の 2 つのモード。AI モードは今までの速い描き方（おまかせ・1 つの模型・2 段の判定は、この中の ai_way で選ぶ）。
# Pro モードは工程に分けて描く（atelier/ai/phases.py）。前は 4 つが 1 つの欄に並び、どれが今までの描き方か分からなかった
AI_MODE = "AI モード（今までの描き方。速い）"
PRECISE = "Pro モード（工程に分けて描く）"
PLUS = "Plus モード（生成した絵をなぞり、検品・修正）"  # 保存値。表示文とは分け、既存設定を維持する。
SELECT = "Select モード（案を並べて選ぶ）"   # 描き方は AI モードと同じで、提案数の案を描いて並べ、採用する 1 枚を選ぶ
DRAW_WAY_ORDER = (PRECISE, PLUS, SELECT, AI_MODE)   # 利用者が指定した表示順。保存する値は変更しない。
_OLD_WAY = {"精度優先（工程に分けて描く）": PRECISE,   # 前の版の呼び名で保存された設定を読めるようにする
            "工程に分けて描く": PRECISE, "おまかせ": AI_MODE, "1つの模型で描く": AI_MODE, "構図と仕上げを分けて描く": AI_MODE}


DRAW_WAYS = frozenset(DRAW_WAY_ORDER)


def normalize_draw_way(value) -> str:
    """保存された描き方を、4 つのモードのどれか 1 つに直す。前の版の呼び名は _OLD_WAY で読み替え、
    知らない値は Pro モードにする。知らない値をそのまま返すと、メニューは先頭の Pro を出し、
    描き手は AI モード（auto）で描いて、表示と実行が食い違った（#431）"""
    value = _OLD_WAY.get(str(value), str(value))
    return value if value in DRAW_WAYS else PRECISE


def studio_way(draw_way: str, ai_way: str) -> str:
    """設定の 2 つの欄から、engine.Studio.way（phases / plus / one / two / auto）を決める。
    描き方は先に normalize_draw_way で 1 つに直し、メニューの表示と同じモードで描く"""
    draw_way = normalize_draw_way(draw_way)
    if draw_way == PLUS:
        return "plus"
    if draw_way == PRECISE:
        return "phases"
    return {"1つの模型で描く": "one", "構図と仕上げを分けて描く": "two"}.get(ai_way, "auto")


from atelier.ui.notice_rules import KINDS as _NOTICE_KINDS, default as _notice_default  # noqa: E402

# (キー, 見出し, 欄の名前, 種類, 既定値, 補足)。種類で入力の部品が決まる
MODEL_FIELDS = [
    ("image_model", "絵の模型", "模型", "image_model", IMAGE_MODEL, ""),
    ("words_model", "言葉の模型", "模型", "words_model", "", ""),   # "" は未選択、NO_WORDS は「使わない」
    ("model_dir", "模型の置き場", "模型", "model_dir", "", ""),
]
FIELDS = [
    ("draw_way", "描き方", "描き方", "choice:" + ",".join(DRAW_WAY_ORDER), AI_MODE,
     "AI モード: 今までの描き方で、速く描く。中の描き方は下の「AI モードの描き方」で選ぶ。"
     "Plus モード: 構図ラフから仕上げまで、工程を追って描いて見せる。検品は結果を知らせるだけで、加工・修正は別機能で行う。"
     "Select モード: AI モードと同じ描き方で、A 案、B 案…と提案数の案を描いて並べ、採用する 1 枚を選ぶ。採用した絵に赤ペンで指示すると、"
     "直しも案を並べる。どれも採用しないときはやり直せる。"
     "Pro モード: 1 つの模型で、人の描き方の 11 の工程（構図ラフ・アタリ・描き込みラフ・線画・清書・下塗り・細部・影・明暗・ハイライト・仕上げ）に分けて描き、影・明暗・ハイライトはそれぞれ別のレイヤーに描き、"
     "工程ごとに見る物を数字で測って崩れを直し、崩れが決まった工程へ戻る。"
     "時間はかかるが崩れにくい。途中の絵は隠したレイヤーに残る。描くボタンのすぐ上の「描き方」でも切り替えられる"),
    ("proposals", "提案数", "描き方", "int:2:26", 3,
     "Select モードで一度に並べる案の数。描く枚数とは別の数。描くボタンのすぐ上の「提案数」でも変えられる"),
    ("phase_confirm", "工程ごとに確かめる", "描き方", "bool", 0,
     "Pro モードで描くとき、工程が終わるたびに止まり、その工程の絵を見せる。「進める」「この工程を描き直す」「言葉を足して描き直す」から選ぶ。"
     "切ると止まらずに最後まで描く"),
    ("intent_way", "直しの頼みが元の頼みと食い違ったとき", "描き方", "choice:今の頼みにする,元のまま,毎回聞く", "今の頼みにする",
     "赤ペン・加工・描き直しの頼みが、元の描くワードや赤ペンの指示と食い違ったときの決め方。既定は今書いた頼みのとおりに直す（聞かない）。"
     "直した絵は一番上のレイヤーに置くので、元に戻すで戻せる"),
    ("ai_way", "AI モードの描き方", "描き方", "choice:おまかせ,1つの模型で描く,構図と仕上げを分けて描く", "おまかせ",
     "AI モードの中の描き方。構図と仕上げを分けて描く: 文で頼める模型（FLUX.2 klein など）が構図を描き、その骨組みと奥行きに沿って"
     " SDXL のアニメの模型が白紙から描き直す（2 段の判定）。おまかせは、要る模型と部品がそろっていれば分けて描く"),
    ("steps", "描く工程の数", "描き方", "int:4:1000", 24, "多いほど細かく描けて、時間がかかる"),
    ("guidance", "頼みの効き", "描き方", "float:1:15", 5.0, "大きいほど頼みの言葉に寄せる"),
    ("rough_follow", "ラフに沿う強さ", "描き方", "float:0.3:1", 1.0, "大きいほどラフの線の形に沿う。小さいほど AI が形を変える"),
    ("mem_mode", "メモリの使い方", "描き方", "choice:自動,優先して動かす,控えめに動かす", "自動",
     "自動: 空きの 8 割を目安に、足りなければ軽い設定に落として描く。優先して動かす: 空きをほぼ使い切って描く（ほかのアプリが重くなることがある）。"
     "控えめに動かす: 空きの 6 割までにとどめ、ほかのアプリに余裕を残す。どれでも危なくなったら途中の絵を残して止まり、アプリは落とさない"),
    ("output_dir", "描いた絵の保存先", "保存", "dir", str(default_output_dir()), ""),
    ("notify", "知らせ", "操作", "choice:デスクトップにも出す,画面の中だけ", "デスクトップにも出す",
     "ほかのウィンドウを見ている間に描き終わったら、デスクトップの通知とタスクバーの点滅で知らせる"),
    ("first_tool", "起動したときの道具", "操作", "choice:前に使った道具,ペン,手", "前に使った道具", "起動したときに持つ道具。初めはペン（なぞれば線が出る）で、次からは前に使った道具。右ボタンのドラッグでは、どの道具でも絵を動かせる"),
    ("shortcuts", "ショートカットキー", "操作", "choice:使う,使わない", "使う",
     "使わないにすると、メニュー・道具・欄の操作に付いたキー（Ctrl+S、F5 など）を全部効かなくする。"
     "文字の入力欄での入力とコピー・貼り付け、緊急停止（Shift+Esc）は効く。使うに戻すと元のキーに戻る。保存するとすぐ効く"),
    ("cursor_hide", "カーソルを隠す", "操作", "choice:止まったら隠す,いつも出す", "止まったら隠す",
     "絵の上でマウスを止めて 1.5 秒たつとカーソルを隠す。動かすとすぐ出る"),
    ("timelapse", "タイムラプス", "操作", "choice:記録する,記録しない", "記録する", "線を引くたび、AI が描く工程ごとに写しを撮り、描いた過程を残す"),
    ("sns", "SNS 連携", "操作", "choice:オフ,X（Twitter）,Bluesky,Misskey", "オフ",
     "オンにすると、履歴の右クリックから絵をコピーして投稿の画面を開ける。投稿するのはユーザーで、アプリが勝手に送ることはない"),
    ("result_place", "AI の結果の置き場", "操作", "choice:上のレイヤー,別ファイル", "上のレイヤー",
     "AI が描いた・直した・加工した結果を置く所。上のレイヤーは一番上の新しいレイヤーに置く（選んでいるレイヤーはそのまま）。別ファイルは新しい作業ファイルとして別のウィンドウで開く"),
    ("language", "言語", "操作", "choice:日本語,English", "日本語", "画面の言葉の言語（メニュー・ボタン・欄・ツールチップ・ダイアログ）。次に開いたときから変わる（訳の無い言葉は日本語のまま）"),
    ("cursor", "カーソル", "操作", "choice:十字と筆の輪,点と筆の輪,筆の輪だけ,矢印", "十字と筆の輪", "絵の上で描くときのカーソルの形"),
    ("debug", "デバッグモード", "デバッグ", "bool", 0,
     "下に「記録」の欄を出し、工程・模型に渡した言葉・例外の全文・空きメモリを流す。記録は HOME の logs にも残し、"
     "7 日より古い物は消す。落ちたとき・描けなかったときは理由の全文を窓で出す"),
    ("debug_dev", "AtelIer Dev を使う", "デバッグ", "bool", 0,
     "本体の開発中の描画経路や絵画モデルを試す。デバッグモードがオンのときだけ有効。通常の描画は変えない"),
    ("debug_fast", "高速モード", "デバッグ", "bool", 0,
     "Pro と Plus の描く様子を、どの工程も直しも人の手の 16 倍以上の速さで描く（試すときに待たないため）。オフなら工程と直しの回数の"
     "速さ（初回は Pro が 2 倍、Plus が 4 倍。直しは 1 回ごとに 2 倍ずつ速くなる）。描いている途中で切り替えたら、次の工程から効く"),
    ("debug_labs", "AtelIer Labs を使う", "デバッグ", "bool", 0,
     "Designer連携など、Labsに対応した試験用の拡張を使う。デバッグモードがオンのときだけ有効。既存の拡張は変えない"),
] + [(f"notice_{k}", label, "通知", "notice", _notice_default(k),
       "この種類の通知を出すか、何秒で消すか、押すまで残すか。消えた通知は進み具合の欄の「知らせ」で見返せる")
      for k, label, *_ in _NOTICE_KINDS] + [(f"debug_{k}", f"外す: {label}", "デバッグ", "bool", 0, tip + "（デバッグモードがオンのときだけ効く）")
     for k, label, tip in debuglog.LIFTS]


def _open(path: str):
    if path:
        from atelier.files.folders import open_folder
        open_folder(path)


class Settings:
    def __init__(self, store: QSettings | None = None):
        self.store = store or QSettings("AtelIer", "atelier-settings")

    def get(self, key: str):
        field = next(f for f in FIELDS + MODEL_FIELDS if f[0] == key)
        if key == "model_dir":
            from atelier.files.paths import chosen_model_dir
            return chosen_model_dir()
        value = self.store.value(key, field[4])
        if key == "draw_way":   # 前の版の呼び名と知らない値を 1 つのモードに直し、保存する値も直す（表示・保存・実行を揃える）
            way = normalize_draw_way(value)
            if self.store.contains(key) and str(value) != way:
                self.set(key, value)
            return way
        if key == "ai_way" and self.store.value("ai_way", None) is None:
            old = str(self.store.value("draw_way", ""))
            if old in ("1つの模型で描く", "構図と仕上げを分けて描く"):
                return old
        kind = field[3]
        number = int if kind.startswith("int") or kind == "bool" else float if kind.startswith("float") else None
        if number is None:
            return str(value)
        try:
            return number(value)
        except (TypeError, ValueError, OverflowError):   # 壊れた値で落ちると、設定の窓も開けず、直す道が無くなる
            return number(field[4])

    def experimental_enabled(self, channel: str) -> bool:
        """試験項目の表示・実行直前に確認する。通常機能はこの判定に通さない。"""
        if channel not in ("dev", "labs"):
            return False
        try:
            return self.get("debug") == 1 and self.get(f"debug_{channel}") == 1
        except (TypeError, ValueError):
            return False

    def set(self, key: str, value):
        if key == "draw_way":
            if str(value) in ("1つの模型で描く", "構図と仕上げを分けて描く") and self.store.value("ai_way", None) is None:
                self.store.setValue("ai_way", str(value))   # 前の版の AI の中の描き方を、描き方を書き直す前に ai_way へ移す
            value = normalize_draw_way(value)
        self.store.setValue(key, value)


class SettingsDialog(QDialog):
    """設定ウィンドウ。タブごとに項目を並べる。tab を渡すと、そのタブを開いた形で出す（欄の歯車から「保存」を開く）"""

    def __init__(self, settings: Settings, parent=None, tab: str = ""):
        super().__init__(parent)
        self.setWindowTitle("設定")
        self.resize(560, 360)
        first = tab   # 下の for で tab を使い回すので、開くタブは先に控える
        self.settings = settings
        self.inputs = {}
        tabs = QTabWidget()
        forms: dict[str, QFormLayout] = {}
        for key, label, tab, kind, _default, tip in FIELDS:
            if tab not in forms:
                page = QWidget()
                forms[tab] = QFormLayout(page)
                tabs.addTab(page, tab)
            w = self._input(kind, settings.get(key))
            if key == "draw_way":
                for index, mode in enumerate(DRAW_WAY_ORDER):
                    w.setItemData(index, mode)
                    if mode == PLUS:
                        w.setItemText(index, "Plus モード（工程を追って描いて見せる）")
            w.setToolTip(tip)
            forms[tab].addRow(label, w)
            self.inputs[key] = (kind, w)
        debug = self.inputs["debug"][1]
        for channel in ("debug_dev", "debug_labs"):
            choice = self.inputs[channel][1]
            choice.setEnabled(debug.isChecked())
            debug.toggled.connect(choice.setEnabled)
        self.tabs, self.pages = tabs, {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
        self._linked_rows(forms["保存"])
        # 好みはライブラリーの評価から裏で読み取る。読み取った言葉と「好みで描く」の切り替えは、欄ではなくここに置く
        win = parent if parent is not None and hasattr(parent, "library") and hasattr(parent, "layout_store") else None
        self.window = win
        if win is not None:
            self.pages["好み"] = self._taste_page(win)
            tabs.addTab(self.pages["好み"], "好み")
        if first:
            self.open_tab(first)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("やめる")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)

    def open_tab(self, name: str) -> bool:
        page = self.pages.get(name)
        if page is not None:
            self.tabs.setCurrentWidget(page)
        return page is not None

    def _linked_rows(self, form: QFormLayout):
        """ライブラリーの「フォルダ」のタブに並べるフォルダ。画像は写さず、登録だけを持つ"""
        from PySide6.QtWidgets import QListWidget
        from atelier.panels.library_folders import linked_folders
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        self.linked = QListWidget()
        self.linked.setToolTip("ライブラリーの「フォルダー」のタブで見るフォルダー。画像は写さず、そのまま見ます")
        self.linked.addItems(linked_folders(self.settings.store))
        self.linked.setMaximumHeight(96)
        row = QHBoxLayout()
        add = QPushButton("フォルダーを追加…")
        add.setToolTip("画像が入っているフォルダーを、ライブラリーの「フォルダー」のタブに足します")
        add.clicked.connect(lambda: self.add_linked())
        drop = QPushButton("一覧から外す")
        drop.setToolTip("選んだフォルダーの登録だけを外します。画像やフォルダーは消しません")
        drop.clicked.connect(self.drop_linked)
        row.addWidget(add)
        row.addWidget(drop)
        row.addStretch(1)
        col.addWidget(self.linked)
        col.addLayout(row)
        from PySide6.QtWidgets import QSizePolicy
        box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)   # 余った高さで一覧とボタンの間が空かないように
        form.addRow("ライブラリーのフォルダー", box)

    def add_linked(self, folder: str | None = None):
        import os
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, tr("画像が入っているフォルダーを選ぶ"), "")
            if not folder:
                return
        folder = os.path.abspath(folder)
        have = {os.path.normcase(self.linked.item(i).text()) for i in range(self.linked.count())}
        if os.path.normcase(folder) not in have:
            self.linked.addItem(folder)

    def drop_linked(self):
        for it in self.linked.selectedItems() or ([self.linked.currentItem()] if self.linked.currentItem() else []):
            self.linked.takeItem(self.linked.row(it))

    def _taste_page(self, win) -> QWidget:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel
        from atelier.panels.library_panel import taste_text
        page = QWidget()
        col = QVBoxLayout(page)
        self.taste_summary = QLabel(taste_text(win.library.profile()))
        self.taste_summary.setWordWrap(True)
        self.taste_summary.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.taste_summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.use_taste = QCheckBox("好みで描く（読み取った言葉を描く言葉に足す）")
        self.use_taste.setToolTip("好きな絵に多い言葉を足し、いまいち・嫌い・不快な絵に多い言葉を避けて描きます。既定は切っています")
        self.use_taste.setChecked(bool(int(win.layout_store.value("use_taste", 0))))
        make = QPushButton("好みを AI プリセットにする")
        make.setToolTip("読み取った好み（画風と言葉）を、自分の AI プリセットとして残します")
        make.clicked.connect(lambda: win.library_panel.make_preset())
        row = QHBoxLayout()
        row.addWidget(make)
        row.addStretch(1)
        col.addWidget(self.taste_summary, 1)
        col.addWidget(self.use_taste)
        col.addLayout(row)
        return page

    def _input(self, kind: str, value):
        if kind.startswith("int"):
            _, lo, hi = kind.split(":")
            w = QSpinBox()
            w.setRange(int(lo), int(hi))
            w.setValue(int(value))
            return w
        if kind.startswith("float"):
            _, lo, hi = kind.split(":")
            w = QDoubleSpinBox()
            w.setRange(float(lo), float(hi))
            w.setSingleStep(0.05)
            w.setValue(float(value))
            return w
        if kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(int(value)))
            return w
        if kind.startswith("choice:"):
            w = QComboBox()
            w.addItems(kind.split(":", 1)[1].split(","))
            w.setCurrentText(str(value))
            return w
        if kind == "notice":   # 通知の出し方と、消すまでの秒を 1 行に並べる（秒は「数秒で消す」のときだけ選べる）
            from atelier.ui.notice_rules import AUTO, CHOICES, parse
            how, sec = parse(value)
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            pick = QComboBox()
            pick.addItems(CHOICES)
            pick.setCurrentText(how)
            secs = QSpinBox()
            secs.setRange(1, 120)
            secs.setSuffix(" 秒")
            secs.setValue(sec)
            secs.setToolTip("消えるまでの秒")
            secs.setEnabled(how == AUTO)
            pick.currentTextChanged.connect(lambda t: secs.setEnabled(t == AUTO))
            row.addWidget(pick, 1)
            row.addWidget(secs)
            box.pick, box.secs = pick, secs
            return box
        if kind == "dir":
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit(str(value))
            pick = QPushButton("選ぶ…")
            pick.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(self, tr("保存先"), edit.text())) and edit.setText(d))
            show = QPushButton("開く")
            show.setToolTip("このフォルダーをエクスプローラーで開きます。無ければ作ってから開きます")
            show.clicked.connect(lambda: _open(edit.text().strip()))
            row.addWidget(edit)
            row.addWidget(pick)
            row.addWidget(show)
            box.edit = edit
            return box
        return QLineEdit(str(value))

    def value(self, key: str):
        kind, w = self.inputs[key]
        if isinstance(w, QComboBox):
            return w.currentData() if key == "draw_way" else w.currentText().strip()
        if isinstance(w, QCheckBox):
            return int(w.isChecked())
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        if kind == "dir":
            return w.edit.text().strip()
        if kind == "notice":
            return f"{w.pick.currentText()}:{w.secs.value()}"
        return w.text().strip()

    def save(self):
        from atelier.panels.library_folders import save_linked
        for key in self.inputs:
            self.settings.set(key, self.value(key))
        save_linked(self.settings.store, [self.linked.item(i).text() for i in range(self.linked.count())])
        if self.window is not None:
            self.window.layout_store.setValue("use_taste", int(self.use_taste.isChecked()))
        apply_debug(self.settings)
        self.accept()


def apply_debug(settings: Settings) -> None:
    """設定のデバッグモードと外す制限を、裏の処理（atelier/app/debug_log.py）に渡す。高速モードは描く様子の速さ（tool_motion.FAST）に渡す"""
    debuglog.configure(bool(settings.get("debug")),
                       [k for k, *_ in debuglog.LIFTS if settings.get(f"debug_{k}")])
    from atelier.paint import tool_motion
    import os
    # 高速モード（描く様子の速さ。tool_motion.stage_speed が読む）。試験の ATELIER_FAST=1 も残す
    tool_motion.FAST = bool(settings.get("debug_fast")) or os.environ.get("ATELIER_FAST") == "1"
