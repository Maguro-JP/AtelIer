"""EmblemDesigner を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し（atelier/extensions.py の BUNDLED）、本体の窓の「ロゴ・スタンプ」の前に「エンブレムデザイン」のメニューと、
エンブレムを作るダイアログを足す。メニューは本体の「ロゴ・エンブレム・スタンプ」のモードで出す。
EmblemDesigner の製品が同じ name の拡張を置き場か entry points で出すと、そちらに入れ替わる。
エンブレムの生成は EmblemDesigner 本体の emblem_core（検証と SVG 生成、標準ライブラリのみ）を使う。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox,
                               QVBoxLayout)

MENU = "エンブレムデザイン"
MODE = "logo"   # 本体のモード「ロゴ・エンブレム・スタンプ」（atelier/app/modes.py）

CREST_LABELS = (("shield", "盾（シールド）"), ("crest", "クレスト"), ("circle-badge", "サークルバッジ"),
                ("laurel", "月桂樹"), ("star", "スター"))
STYLE_LABELS = (("classic", "クラシック"), ("modern", "モダン"), ("minimal", "ミニマル"), ("vintage", "ヴィンテージ"))
LAYOUT_LABELS = (("crest-top", "紋章上"), ("crest-left", "紋章左"), ("crest-only", "紋章のみ"), ("text-only", "文字のみ"))


def load_core():
    """emblem_core を探して読む。置き場に一緒に入れた物（インストール時）を先に、
    無ければこのリポジトリの根の物（開発時）を使う"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "emblem_core.py",              # パッケージの中（AtelIer 同梱のとき）
                  here.parents[1] / "emblem_core.py",          # 拡張の置き場 / atelier_extension の直下
                  here.parents[2] / "emblem_core.py"]          # リポジトリの根
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("emblem_designer_core", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("emblem_core.py が見つかりません")


def _write(parent, title: str, path: str, write) -> None:
    """保存する。書けない場所（無いフォルダー、権限の無い所）でも例外を外へ出さず、理由を窓に出す。
    前は OSError がスロットの外へ出て crash.log に書かれるだけで、PNG は書けなくても何も言わなかった"""
    try:
        ok = write()
    except OSError as e:
        ok, why = False, e.strerror or str(e)
    else:
        why = "書き込めませんでした"
    if ok is False:
        QMessageBox.warning(parent, title, f"{path} に保存できませんでした（{why}）")


class EmblemDialog(QDialog):
    """エンブレムの仕様を選び、プレビューを見て、SVG / PNG で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = load_core()
        self.setWindowTitle("エンブレムを作る")
        self.name = QLineEdit("Maguro")
        self.motto = QLineEdit("")
        self.crest = self._combo(CREST_LABELS)
        self.style = self._combo(STYLE_LABELS)
        self.layout = self._combo(LAYOUT_LABELS)
        self.primary = QLineEdit("#132c45")
        self.accent = QLineEdit("#c9a227")
        self.text_color = QLineEdit("#17212b")
        self.background = QLineEdit("#ffffff")
        self.size = QSpinBox()
        self.size.setRange(128, 2048)
        self.size.setValue(512)
        form = QFormLayout()
        form.addRow("名前", self.name)
        form.addRow("モットー", self.motto)
        form.addRow("紋章の形", self.crest)
        form.addRow("スタイル", self.style)
        form.addRow("レイアウト", self.layout)
        form.addRow("メイン色 (#RRGGBB)", self.primary)
        form.addRow("アクセント色", self.accent)
        form.addRow("文字色", self.text_color)
        form.addRow("背景色（transparent で透明）", self.background)
        form.addRow("大きさ", self.size)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(320, 320)
        self.status = QLabel("")
        save_svg = QPushButton("SVGで保存…")
        save_png = QPushButton("PNGで保存…")
        close = QPushButton("閉じる")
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
        for w in (self.crest, self.style, self.layout):
            w.currentIndexChanged.connect(self._refresh)
        self.size.valueChanged.connect(self._refresh)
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
                "crest": self.crest.currentData(), "style": self.style.currentData(),
                "layout": self.layout.currentData(), "primary": self.primary.text(),
                "accent": self.accent.text(), "text_color": self.text_color.text(),
                "background": self.background.text(), "size": self.size.value()}

    def current_svg(self) -> str:
        """今の入力でエンブレムの SVG を作る。入力が不正なら core のエラーをそのまま上げる"""
        return self.core.build_svg(self.core.validate_spec(self.spec()))

    def _refresh(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self.status.setText(str(e))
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

    def _save_svg(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, "エンブレムを作れません", str(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "SVGで保存", "emblem.svg", "SVG (*.svg)")
        if path:
            _write(self, "エンブレムを作れません", path, lambda: Path(path).write_text(svg, encoding="utf-8"))

    def _save_png(self):
        try:
            svg = self.current_svg()
            size = self.core.validate_spec(self.spec())["size"]
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, "エンブレムを作れません", str(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "PNGで保存", "emblem.png", "PNG (*.png)")
        if path:
            renderer = QSvgRenderer(svg.encode("utf-8"))
            img = QImage(size, size, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            renderer.render(p)
            p.end()
            _write(self, "エンブレムを作れません", path, lambda: img.save(path, "PNG"))


class EmblemExtension:
    name = "emblem-designer"
    words = {MENU: "Emblem Design", "エンブレムを作る…": "Create an Emblem…", "エンブレムを作る": "Create an Emblem",
             "名前と紋章の形・色からエンブレムを作り、SVG / PNG で保存します":
                 "Create an emblem from a name, crest shape and colors, and save it as SVG / PNG",
             "SVGで保存…": "Save as SVG…", "PNGで保存…": "Save as PNG…"}

    def attach(self, window) -> None:
        # 本体の口は、付けるときに読む（モジュールの頭で読むのは PySide6 と標準ライブラリだけにし、本体が無くても import できる形を保つ）
        from atelier import extensions
        from atelier.app import modes
        menu = QMenu(MENU, window)
        act = QAction("エンブレムを作る…", window)
        act.setToolTip("名前と紋章の形・色からエンブレムを作り、SVG / PNG で保存します")
        # 押したときの失敗（核が読めないなど）は、crash.log だけでなく窓の知らせに出す
        act.triggered.connect(extensions.guard(window, "エンブレムを作る…", lambda: EmblemDialog(window).exec()))
        menu.addAction(act)
        extensions.add_menu(window, menu)     # 本体の決めた置き場（「ロゴ・スタンプ」の前）。「ヘルプ」の後ろに足さない
        modes.add_menus(MODE, (MENU,))        # ロゴ・エンブレム・スタンプのモードでだけ出す（どのモードでも出すとメニューが増え続けた）
        window.emblem_designer_menu = menu   # 窓に参照を持たせる（メニューが消えないように）

    def unload(self) -> None:
        from atelier.app import modes
        modes.remove_menus(MODE, (MENU,))


EXTENSION = EmblemExtension()
