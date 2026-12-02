"""StampMaker を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し、本体は atelier/extensions.py の BUNDLED に書いた名前でこのモジュールを読んで EXTENSION だけを使う
（本体はこの中身を知らない）。窓の「ロゴ・スタンプ」の前に「スタンプデザイン」のメニューと、印影（はんこ）を作るダイアログを足し、
メニューは本体のロゴ・エンブレム・スタンプのモードでだけ出す。
印影の生成はこのパッケージの中の stamp_core（検証と SVG 生成、標準ライブラリのみ）を使う。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from xml.sax.saxutils import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QFontDatabase, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox,
                               QVBoxLayout)

MENU = "スタンプデザイン"
ITEM = "印影を作る…"
FAILED = "印影を作れません"
LOGO_MODE = "logo"   # 本体の「ロゴ・エンブレム・スタンプ」のモード（atelier/app/modes.py）
CLEAR = "透明"       # 背景色の欄で透明を表す語。英語の transparent を打たせない

SHAPE_LABELS = (("circle", "円形"), ("square", "角形"))
BORDER_LABELS = (("double", "二重"), ("single", "一重"))

# 仕様の鍵と、画面の見出し・説明。見出しは短い語にし、書き方の説明はツールチップに出す
FIELDS = (
    ("text", "文字", "印影に入れる文字です（1〜4 文字）。2・3 文字は縦に 1 列、4 文字は右の列の上から下、"
                     "次に左の列の上から下の順に並べます"),
    ("shape", "形", "印影の外の形です"),
    ("border", "枠", "外の枠を二重にするか一重にするかです"),
    ("color", "印影の色", "枠と文字の色です。#RRGGBB の形で書きます（例: #c73e2c）"),
    ("background", "背景色", "#RRGGBB の形で書きます。透明にするときは「透明」と書きます"),
    ("size", "大きさ", "保存する絵の一辺の画素の数です（128〜2048 px）"),
)
LABELS = {key: label for key, label, _tip in FIELDS}

# core（stamp_core）の知らせは、頭に仕様の鍵（text、color など）が付き、値を Python の書き方（'red'）で添える。
# 画面の見出しの語に換えて出す。core は画面を知らない部品（標準ライブラリだけ）なので、画面に出す文はこの拡張が持つ
_SAY = (
    (re.compile(r"^(text) は必須です$"), "{label}を入れてください"),
    (re.compile(r"^(text) は空にできません$"), "{label}を入れてください"),
    (re.compile(r"^(text) は (\d+) 文字以内である必要があります$"), "{label}は {0} 文字までです"),
    (re.compile(r"^(text) に制御文字を含めることはできません$"), "{label}にタブや改行などの制御文字は使えません"),
    (re.compile(r"^(background) は #RRGGBB 形式である必要があります: .*$", re.S),
     "{label}は #RRGGBB の形か「" + CLEAR + "」で書きます"),
    (re.compile(r"^(\w+) は #RRGGBB 形式である必要があります: .*$", re.S), "{label}は #RRGGBB の形で書きます（例: #c73e2c）"),
    (re.compile(r"^(size) は整数である必要があります$"), "{label}は整数で書きます"),
    (re.compile(r"^(size) は (\d+) から (\d+) の範囲である必要があります$"), "{label}は {0}〜{1} px です"),
    (re.compile(r"^(\w+) が不明です: .*$", re.S), "{label}は一覧から選びます"),
    (re.compile(r"^(\w+) は文字列である必要があります$"), "{label}は文字で書きます"),
)

_SHORT_HEX = re.compile(r"#([0-9a-fA-F]{3})")
_FONT_FAMILY = re.compile(r"font-family='([^']*)'")


def load_core():
    """stamp_core を読む。AtelIer の同梱では、このパッケージの中の物を先に見つけて使う。
    残りの 2 つは別のリポジトリだったころの置き場（拡張の置き場の直下、リポジトリの根）で、同梱では見つからない"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "stamp_core.py",              # パッケージの中（AtelIer 同梱のとき）
                  here.parents[1] / "stamp_core.py",          # 別のリポジトリだったころの、拡張の置き場の直下
                  here.parents[2] / "stamp_core.py"]          # 別のリポジトリだったころの、リポジトリの根
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("stamp_maker_core", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("stamp_core.py が見つかりません")


def _say(error) -> str:
    """core の知らせを、画面の見出しの語に換える。鍵の名前（text、color など）と 'red' のような値の書き方のままでは、
    利用者がどの欄の誤りかを見出しから引けなかった。表に無い知らせはそのまま出す"""
    text = str(error)
    for pattern, said in _SAY:
        m = pattern.match(text)
        if m and m.group(1) in LABELS:
            return said.format(*m.groups()[1:], label=LABELS[m.group(1)])
    return text


def _color(text: str, clear_ok: bool = False) -> str:
    """欄に書いた色を core の形（#RRGGBB か transparent）にする。背景色の「透明」と、#fff のような 3 桁の色を受ける。
    前は英語の transparent と 6 桁しか通らず、「透明」と打つと誤りになった"""
    value = text.strip()
    if clear_ok and value == CLEAR:
        return "transparent"
    m = _SHORT_HEX.fullmatch(value)
    if m:
        return "#" + "".join(ch * 2 for ch in m.group(1))
    return value


def _installed_family(families: str) -> str:
    """CSS の font-family の並びから、この PC に入っている最初の字体の名前を返す。どれも無ければ並びの最後（serif）"""
    names = [n.strip().strip("\"'") for n in families.split(",") if n.strip().strip("\"'")]
    return next((n for n in names if QFontDatabase.hasFamily(n)), names[-1] if names else "serif")


def for_qt(svg: str) -> str:
    """Qt の SVG（QSvgRenderer）で描く形にする。font-family の並びを、入っている 1 つの字体の名前に換える。
    Qt の SVG は並びを 1 つの名前として読み、どの候補も選ばずに既定の字体で描いたので、明朝の字体が入っていても
    見本と PNG はゴシックになった。保存する SVG は並びのままにする（ブラウザーは並びから選ぶ）"""
    return _FONT_FAMILY.sub(
        lambda m: "font-family='" + escape(_installed_family(m.group(1)), {"'": "&apos;"}) + "'", svg)


def _render(svg: str, paint_device) -> None:
    p = QPainter(paint_device)
    QSvgRenderer(for_qt(svg).encode("utf-8")).render(p)
    p.end()


def _save_dir(owner) -> Path:
    """保存の窓を初めに開く場所。本体の書き出しと同じ、設定の「描いた絵の保存先」（output_dir）にする。
    相対の名前（stamp.svg）だけを渡すと処理の作業フォルダーで開き、インストーラーのショートカットから起動すると
    書けない C:\\Program Files\\AtelIer を指した。無い保存先は作ってから開き、設定を読めない・作れないときはホームにする"""
    get = getattr(getattr(owner, "settings", None), "get", None)
    try:
        folder = Path(str(get("output_dir"))).expanduser() if callable(get) else None
    except Exception:   # noqa: BLE001  設定が読めなくても、保存の窓はホームで開く
        folder = None
    if folder is None or not folder.is_absolute():
        return Path.home()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return Path.home()
    return folder


class StampDialog(QDialog):
    """印影の仕様を選び、プレビューを見て、SVG / PNG で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = load_core()
        self.owner = parent
        self.setAttribute(Qt.WA_DeleteOnClose)   # 開くたびに作るので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）
        self.setWindowTitle("印影を作る")
        self.text = QLineEdit("佐藤")
        self.shape = self._combo(SHAPE_LABELS)
        self.border = self._combo(BORDER_LABELS)
        self.color = QLineEdit("#c73e2c")
        self.background = QLineEdit(CLEAR)
        # size は QWidget のメソッドの名前なので、欄には使わない（隠すと dlg.size() が TypeError で落ちた）
        self.size_box = QSpinBox()
        self.size_box.setRange(128, 2048)
        self.size_box.setValue(512)
        self.size_box.setSuffix(" px")
        inputs = {"text": self.text, "shape": self.shape, "border": self.border, "color": self.color,
                  "background": self.background, "size": self.size_box}
        form = QFormLayout()
        for key, label, tip in FIELDS:
            # 書き方の説明は見出しに重ねず、ツールチップに出す（見出しと欄のどちらに合わせても出る）
            inputs[key].setToolTip(tip)
            form.addRow(label, inputs[key])
            form.labelForField(inputs[key]).setToolTip(tip)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(320, 320)
        self.status = QLabel("")
        # 保存した道は長いことがある（利用者の名前や OneDrive の下）。折り返さないと、窓が道の長さまで横に広がった
        self.status.setWordWrap(True)
        save_svg = QPushButton("SVGで保存…")
        save_svg.setToolTip("印影を SVG のファイルに保存します。拡大しても線が崩れません")
        save_png = QPushButton("PNGで保存…")
        save_png.setToolTip("印影を「大きさ」の画素の PNG に保存します。背景色を「透明」にすると透明になります")
        close = QPushButton("閉じる")
        close.setToolTip("この窓を閉じます")
        save_svg.clicked.connect(self._save_svg)
        save_png.clicked.connect(self._save_png)
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(save_svg)
        row.addWidget(save_png)
        row.addStretch(1)
        row.addWidget(close)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.preview)
        lay.addWidget(self.status)
        lay.addLayout(row)
        for w in (self.text, self.color, self.background):
            w.textChanged.connect(self._refresh)
        for w in (self.shape, self.border):
            w.currentIndexChanged.connect(self._refresh)
        self.size_box.valueChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _combo(labels):
        box = QComboBox()
        for key, label in labels:
            box.addItem(label, key)
        return box

    def spec(self) -> dict:
        """今の入力を仕様 dict にする（検証は core が行う）"""
        return {"text": self.text.text(), "shape": self.shape.currentData(),
                "border": self.border.currentData(), "color": _color(self.color.text()),
                "background": _color(self.background.text(), clear_ok=True), "size": self.size_box.value()}

    def current_svg(self) -> str:
        """今の入力で印影の SVG を作る。入力が不正なら core のエラーをそのまま上げる"""
        return self.core.build_svg(self.core.validate_spec(self.spec()))

    def _refresh(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self._show(_say(e))
            self.preview.setPixmap(QPixmap())
            return
        self._show("")
        pix = QPixmap(320, 320)
        pix.fill(Qt.transparent)
        _render(svg, pix)
        self.preview.setPixmap(pix)

    def _show(self, text: str):
        """状態の文字を出す。折り返した行の分の高さを取る（折り返す文字の高さは窓の大きさの計算に入らず、
        長い道を出すと見本の下に重なった）"""
        self.status.setText(text)
        self.status.setMinimumHeight(self.status.heightForWidth(self.status.width()) if text else 0)

    def _ask_path(self, title: str, name: str, kind: str) -> str:
        path, _ = QFileDialog.getSaveFileName(self, title, str(_save_dir(self.owner) / name), kind)
        return path

    def _saved(self, path: str):
        """押したら答えを返す。どこに書いたかを状態の文字に出す（何も出さないと、保存できたのか分からなかった）"""
        self._show(f"保存しました: {path}")

    def _cannot_save(self, path: str, why: str):
        self._show("")   # 前の「保存しました」を残すと、今回も保存できたように読めた
        QMessageBox.warning(self, FAILED, f"{path} に保存できませんでした（{why}）")

    def _save_svg(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, _say(e))
            return
        path = self._ask_path("SVGで保存", "stamp.svg", "SVG (*.svg)")
        if not path:
            return
        try:
            Path(path).write_text(svg, encoding="utf-8")
        except OSError as e:
            # 無いフォルダー・書けないフォルダー・ディスクがいっぱいなど。スロットの外へ出すと crash.log に行くだけで、
            # 画面には何も出なかった
            self._cannot_save(path, e.strerror or str(e))
            return
        self._saved(path)

    def _save_png(self):
        try:
            svg = self.current_svg()
            size = self.core.validate_spec(self.spec())["size"]
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, _say(e))
            return
        path = self._ask_path("PNGで保存", "stamp.png", "PNG (*.png)")
        if not path:
            return
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        _render(svg, img)
        if not img.save(path, "PNG"):
            # QImage.save は書けなかった理由を返さず False だけを返す。見ないと、黙って何もできていなかった
            self._cannot_save(path, "書ける場所か、空きがあるかを確かめてください")
            return
        self._saved(path)


def _open_dialog(window) -> None:
    """項目を押したときに窓を開く。核が読めないなどで開けないときは、窓の知らせで理由を出す
    （スロットの外へ出すと crash.log に行くだけで、押しても何も起きないように見えた）"""
    try:
        dialog = StampDialog(window)
    except Exception as e:   # noqa: BLE001
        window.notify(FAILED, "error", str(e))
        return
    dialog.exec()


def _join_logo_mode(join: bool) -> None:
    """本体のロゴ・エンブレム・スタンプのモードが出すメニューに、このメニューを足す（join=False で外す）。
    モードに入れないと、どのモードでも出たままになり、メニューの数が増え続けた（modes.py が避けた形）。
    モードの口（modes.register）は同じ鍵を入れ替えるので、今の並びのすぐ後ろを after に渡して並びを変えない"""
    from atelier.app import modes
    spec = modes.MODES.get(LOGO_MODE)
    if spec is None:
        return
    menus = tuple(m for m in spec["menus"] if m != MENU) + ((MENU,) if join else ())
    keys = list(modes.MODES)
    at = keys.index(LOGO_MODE)
    modes.register(LOGO_MODE, dict(spec, menus=menus), after=keys[at - 1] if at else None)


class StampExtension:
    name = "stamp-maker"

    def attach(self, window) -> None:
        menu = QMenu(MENU, window)
        menu.setToolTipsVisible(True)   # 項目の説明はツールチップで出す。QMenu の既定（False）では出なかった
        act = QAction(ITEM, window)
        act.setToolTip("名前と形・色から印影（はんこ）を作り、SVG / PNG で保存します")
        act.triggered.connect(lambda _=False: _open_dialog(window))
        menu.addAction(act)
        # ロゴ・エンブレム・スタンプの入口の「ロゴ・スタンプ」の前に入れる。addMenu ではヘルプの後ろに付き、
        # 幅の狭い窓ではメニューバーからはみ出したうえ、同じ仕事の入口から離れた
        window.menuBar().insertMenu(window.logo_menu.menuAction(), menu)
        window.stamp_maker_menu = menu   # 窓に参照を持たせる（メニューが消えないように）
        _join_logo_mode(True)

    def unload(self) -> None:
        _join_logo_mode(False)


EXTENSION = StampExtension()
