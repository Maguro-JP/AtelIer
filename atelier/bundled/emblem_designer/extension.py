"""EmblemDesigner を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し、本体は atelier/extensions.py の BUNDLED に書いた名前でこのモジュールを読んで EXTENSION だけを使う
（本体はこの中身を知らない）。窓の「ロゴ・スタンプ」の前に「エンブレムデザイン」のメニューと、エンブレムを作るダイアログを足し、
メニューは本体のロゴ・エンブレム・スタンプのモードでだけ出す。
エンブレムの生成はこのパッケージの中の emblem_core（検証と SVG 生成、標準ライブラリのみ）を使う。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox,
                               QVBoxLayout)

MENU = "エンブレムデザイン"
ITEM = "エンブレムを作る…"
FAILED = "エンブレムを作れません"
LOGO_MODE = "logo"   # 本体の「ロゴ・エンブレム・スタンプ」のモード（atelier/app/modes.py）

CREST_LABELS = (("shield", "盾（シールド）"), ("crest", "クレスト"), ("circle-badge", "サークルバッジ"),
                ("laurel", "月桂樹"), ("star", "スター"))
STYLE_LABELS = (("classic", "クラシック"), ("modern", "モダン"), ("minimal", "ミニマル"), ("vintage", "ヴィンテージ"))
LAYOUT_LABELS = (("crest-top", "紋章上"), ("crest-left", "紋章左"), ("crest-only", "紋章のみ"), ("text-only", "文字のみ"))

# 仕様の鍵と、画面の見出し・説明。見出しは短い語にし、書き方の説明はツールチップに出す
FIELDS = (
    ("name", "名前", "エンブレムに書く名前です（30 文字まで）。紋章の中には頭文字を書きます"),
    ("motto", "モットー", "紋章上では名前の下の帯に、紋章左と文字のみでは名前の下に書く言葉です（60 文字まで。空でもかまいません）"),
    ("crest", "紋章の形", "紋章の外の形です"),
    ("style", "スタイル", "紋章の塗り方です。クラシックはアクセント色で縁取り、モダンは縁取りなし、"
                         "ミニマルはメイン色の線だけ、ヴィンテージは縁を二重にします"),
    ("layout", "レイアウト", "紋章と名前の並べ方です。紋章のみでは名前とモットーを書かず、文字のみでは紋章を描きません"),
    ("primary", "メイン色", "紋章の色です。#RRGGBB の形で書きます（例: #132c45）"),
    ("accent", "アクセント色", "縁取り・星・葉・帯の端の色です。#RRGGBB の形で書きます"),
    ("text_color", "文字色", "名前とモットーの色です。#RRGGBB の形で書きます"),
    ("background", "背景色", "#RRGGBB の形で書きます。透明にするときは transparent と書きます"),
    ("size", "大きさ", "保存する絵の一辺の画素の数です（128〜2048）"),
)
LABELS = {key: label for key, label, _tip in FIELDS}

# core（emblem_core）の知らせは英語の文で、頭に仕様の鍵（primary など）が付く。画面の見出しの語の日本語に換える。
# core は画面を知らない部品（標準ライブラリだけ）なので、画面に出す文と見出しの語はこの拡張が持つ
_SAY = (
    (re.compile(r"^(\w+) must not be empty$"), "{label}を入れてください"),
    (re.compile(r"^(\w+) must be at most (\d+) characters$"), "{label}は {0} 文字までです"),
    (re.compile(r"^(\w+) must not contain control characters$"), "{label}に制御文字は使えません"),
    (re.compile(r"^(background) must be a #RRGGBB colour$"), "{label}は #RRGGBB の形か transparent で書きます"),
    (re.compile(r"^(\w+) must be a #RRGGBB colour$"), "{label}は #RRGGBB の形で書きます（例: #132c45）"),
    (re.compile(r"^(size) must be between (\d+) and (\d+)$"), "{label}は {0}〜{1} の数です"),
    (re.compile(r"^(size) must be an integer$"), "{label}は整数です"),
    (re.compile(r"^(\w+) must be a string$"), "{label}は文字で書きます"),
    (re.compile(r"^(\w+) must be one of .*$"), "{label}は一覧から選びます"),
)


def load_core():
    """emblem_core を読む。AtelIer の同梱では、このパッケージの中の物を先に見つけて使う。
    残りの 2 つは別のリポジトリだったころの置き場（拡張の置き場の直下、リポジトリの根）で、同梱では見つからない"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "emblem_core.py",              # パッケージの中（AtelIer 同梱のとき）
                  here.parents[1] / "emblem_core.py",          # 別のリポジトリだったころの、拡張の置き場の直下
                  here.parents[2] / "emblem_core.py"]          # 別のリポジトリだったころの、リポジトリの根
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("emblem_designer_core", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("emblem_core.py が見つかりません")


def _say(error) -> str:
    """core の英語の知らせを、画面の見出しの語の日本語に換える。英語の文と鍵の名前（primary など）のままでは、
    日本語の見出しの窓で、利用者がどの欄の誤りかを引けなかった。表に無い知らせはそのまま出す"""
    text = str(error)
    for pattern, said in _SAY:
        m = pattern.match(text)
        if m and m.group(1) in LABELS:
            return said.format(*m.groups()[1:], label=LABELS[m.group(1)])
    return text


class EmblemDialog(QDialog):
    """エンブレムの仕様を選び、プレビューを見て、SVG / PNG で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = load_core()
        self.setAttribute(Qt.WA_DeleteOnClose)   # 開くたびに作るので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）
        self.setWindowTitle("エンブレムを作る")
        # 既定の名前は、同梱のロゴデザインと同じく製品名にする（人の名前を既定にしない）
        self.name = QLineEdit("AtelIer")
        self.motto = QLineEdit("")
        self.crest = self._combo(CREST_LABELS)
        # style・layout・size は QWidget のメソッドの名前なので、欄には使わない（隠すと dlg.size() などが TypeError で落ちた）
        self.style_box = self._combo(STYLE_LABELS)
        self.layout_box = self._combo(LAYOUT_LABELS)
        self.primary = QLineEdit("#132c45")
        self.accent = QLineEdit("#c9a227")
        self.text_color = QLineEdit("#17212b")
        self.background = QLineEdit("#ffffff")
        self.size_box = QSpinBox()
        self.size_box.setRange(128, 2048)
        self.size_box.setValue(512)
        inputs = {"name": self.name, "motto": self.motto, "crest": self.crest, "style": self.style_box,
                  "layout": self.layout_box, "primary": self.primary, "accent": self.accent,
                  "text_color": self.text_color, "background": self.background, "size": self.size_box}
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
        save_svg = QPushButton("SVGで保存…")
        save_svg.setToolTip("エンブレムを SVG のファイルに保存します。拡大しても線が崩れません")
        save_png = QPushButton("PNGで保存…")
        save_png.setToolTip("エンブレムを「大きさ」の画素の PNG に保存します。背景色を transparent にすると透明になります")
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
        for w in (self.name, self.motto, self.primary, self.accent, self.text_color, self.background):
            w.textChanged.connect(self._refresh)
        for w in (self.crest, self.style_box, self.layout_box):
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
        return {"name": self.name.text(), "motto": self.motto.text(),
                "crest": self.crest.currentData(), "style": self.style_box.currentData(),
                "layout": self.layout_box.currentData(), "primary": self.primary.text(),
                "accent": self.accent.text(), "text_color": self.text_color.text(),
                "background": self.background.text(), "size": self.size_box.value()}

    def current_svg(self) -> str:
        """今の入力でエンブレムの SVG を作る。入力が不正なら core のエラーをそのまま上げる"""
        return self.core.build_svg(self.core.validate_spec(self.spec()))

    def _refresh(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self.status.setText(_say(e))
            self.preview.setPixmap(QPixmap())
            return
        self.status.setText("")
        renderer = QSvgRenderer(svg.encode("utf-8"))
        pix = QPixmap(320, 320)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        renderer.render(p)
        p.end()
        self.preview.setPixmap(pix)

    def _saved(self, path: str):
        """押したら答えを返す。どこに書いたかを状態の文字に出す（何も出さないと、保存できたのか分からなかった）"""
        self.status.setText(f"保存しました: {path}")

    def _cannot_save(self, path: str, why: str):
        self.status.setText("")
        QMessageBox.warning(self, FAILED, f"{path} に保存できませんでした（{why}）")

    def _save_svg(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, _say(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "SVGで保存", "emblem.svg", "SVG (*.svg)")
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
        path, _ = QFileDialog.getSaveFileName(self, "PNGで保存", "emblem.png", "PNG (*.png)")
        if not path:
            return
        renderer = QSvgRenderer(svg.encode("utf-8"))
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        renderer.render(p)
        p.end()
        if not img.save(path, "PNG"):
            # QImage.save は書けなかった理由を返さず False だけを返す。見ないと、黙って何もできていなかった
            self._cannot_save(path, "書ける場所か、空きがあるかを確かめてください")
            return
        self._saved(path)


def _open_dialog(window) -> None:
    """項目を押したときに窓を開く。核が読めないなどで開けないときは、窓の知らせで理由を出す
    （スロットの外へ出すと crash.log に行くだけで、押しても何も起きないように見えた）"""
    try:
        dialog = EmblemDialog(window)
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


class EmblemExtension:
    name = "emblem-designer"

    def attach(self, window) -> None:
        menu = QMenu(MENU, window)
        menu.setToolTipsVisible(True)   # 項目の説明はツールチップで出す。QMenu の既定（False）では出なかった
        act = QAction(ITEM, window)
        act.setToolTip("名前と紋章の形・色からエンブレムを作り、SVG / PNG で保存します")
        act.triggered.connect(lambda _=False: _open_dialog(window))
        menu.addAction(act)
        # ロゴ・エンブレム・スタンプの入口の「ロゴ・スタンプ」の前に入れる。addMenu ではヘルプの後ろに付き、
        # 幅の狭い窓ではメニューバーからはみ出したうえ、同じ仕事の入口から離れた
        window.menuBar().insertMenu(window.logo_menu.menuAction(), menu)
        window.emblem_designer_menu = menu   # 窓に参照を持たせる（メニューが消えないように）
        _join_logo_mode(True)

    def unload(self) -> None:
        _join_logo_mode(False)


EXTENSION = EmblemExtension()
