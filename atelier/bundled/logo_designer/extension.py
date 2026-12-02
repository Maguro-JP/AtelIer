"""LogoDesigner を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し、本体は atelier/extensions.py の BUNDLED に書いた名前でこのモジュールを読んで EXTENSION だけを使う
（本体はこの中身を知らない）。窓に「ロゴデザイン」のメニューと、ロゴを作るダイアログを足す。
ロゴの生成はこのパッケージの中の logo_core（検証と SVG 生成、標準ライブラリのみ）を使う。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox,
                               QVBoxLayout)

MENU = "ロゴデザイン"
ITEM = "ロゴを作る…"
FAILED = "ロゴを作れません"
LOGO_MODE = "logo"   # 本体の「ロゴ・エンブレム・スタンプ」のモード（atelier/app/modes.py）

# 形の badge は二重円を描く。スタイルの badge（縁取り）と同じ「バッジ」の見出しでは、どちらか見分けられなかった
SHAPE_LABELS = (("circle", "円"), ("rounded-square", "角丸四角"), ("hexagon", "六角形"),
                ("shield", "盾"), ("triangle", "三角形"), ("badge", "二重円"))
STYLE_LABELS = (("monogram", "モノグラム"), ("badge", "バッジ"), ("minimal", "ミニマル"), ("geometric", "幾何学"))
LAYOUT_LABELS = (("icon-top", "アイコン上"), ("icon-left", "アイコン左"), ("icon-only", "アイコンのみ"), ("text-only", "文字のみ"))

# 仕様の鍵と、画面の見出し・説明。core の知らせは鍵の名前（primary など）で始まるので、見出しに換えてから出す
FIELDS = (
    ("brand", "ブランド名", "ロゴに書く名前です（30 文字まで）。マークの中には頭文字を書きます"),
    ("tagline", "タグライン", "名前の下に小さく添える言葉です（60 文字まで。空でもかまいません）"),
    ("shape", "形", "マークの外の形です"),
    ("style", "スタイル", "マークの塗り方です。モノグラムはメイン色で塗り、バッジはアクセント色で縁取り、"
                         "ミニマルはメイン色の線だけ、幾何学はアクセント色で塗って小さな丸を添えます"),
    ("layout", "レイアウト", "マークと名前の並べ方です。文字のみではマークを描きません"),
    ("primary", "メイン色", "マークの色です。#RRGGBB の形で書きます（例: #2563eb）"),
    ("accent", "アクセント色", "縁取りや飾りの色です。#RRGGBB の形で書きます"),
    ("text_color", "文字色", "名前とタグラインの色です。#RRGGBB の形で書きます"),
    ("background", "背景色", "#RRGGBB の形で書きます。透明にするときは transparent と書きます"),
    ("size", "大きさ", "保存する絵の一辺の画素の数です（128〜2048）"),
)
LABELS = {key: label for key, label, _tip in FIELDS}


def load_core():
    """logo_core を読む。AtelIer の同梱では、このパッケージの中の物を先に見つけて使う。
    残りの 2 つは別のリポジトリだったころの置き場（拡張の置き場の直下、リポジトリの根）で、同梱では見つからない"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "logo_core.py",              # パッケージの中（AtelIer 同梱のとき）
                  here.parents[1] / "logo_core.py",          # 別のリポジトリだったころの、拡張の置き場の直下
                  here.parents[2] / "logo_core.py"]          # 別のリポジトリだったころの、リポジトリの根
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("logo_designer_core", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("logo_core.py が見つかりません")


def _say(error) -> str:
    """core の知らせの頭にある仕様の鍵（primary、brand など）を、画面の見出し（メイン色、ブランド名など）に換える。
    鍵のままでは、利用者がどの欄の誤りかを見出しから引けなかった"""
    text = str(error)
    key, _sep, rest = text.partition(" ")
    return LABELS[key] + rest if key in LABELS and rest else text


class LogoDialog(QDialog):
    """ロゴの仕様を選び、プレビューを見て、SVG / PNG で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = load_core()
        self.setAttribute(Qt.WA_DeleteOnClose)   # 開くたびに作るので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）
        self.setWindowTitle("ロゴを作る")
        self.brand = QLineEdit("AtelIer")
        self.tagline = QLineEdit("")
        self.shape = self._combo(SHAPE_LABELS)
        # style・layout・size は QWidget のメソッドの名前なので、欄には使わない（隠すと dlg.size() などが落ちた）
        self.style_box = self._combo(STYLE_LABELS)
        self.layout_box = self._combo(LAYOUT_LABELS)
        self.primary = QLineEdit("#2563eb")
        self.accent = QLineEdit("#f59e0b")
        self.text_color = QLineEdit("#111827")
        self.background = QLineEdit("#ffffff")
        self.size_box = QSpinBox()
        self.size_box.setRange(128, 2048)
        self.size_box.setValue(512)
        inputs = {"brand": self.brand, "tagline": self.tagline, "shape": self.shape, "style": self.style_box,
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
        save_svg.setToolTip("ロゴを SVG のファイルに保存します。拡大しても線が崩れません")
        save_png = QPushButton("PNGで保存…")
        save_png.setToolTip("ロゴを「大きさ」の画素の PNG に保存します。背景色を transparent にすると透明になります")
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
        for w in (self.brand, self.tagline, self.primary, self.accent, self.text_color, self.background):
            w.textChanged.connect(self._refresh)
        for w in (self.shape, self.style_box, self.layout_box):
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
        return {"brand": self.brand.text(), "tagline": self.tagline.text(),
                "shape": self.shape.currentData(), "style": self.style_box.currentData(),
                "layout": self.layout_box.currentData(), "primary": self.primary.text(),
                "accent": self.accent.text(), "text_color": self.text_color.text(),
                "background": self.background.text(), "size": self.size_box.value()}

    def current_svg(self) -> str:
        """今の入力でロゴの SVG を作る。入力が不正なら core のエラーをそのまま上げる"""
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

    def _save_svg(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, _say(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "SVGで保存", "logo.svg", "SVG (*.svg)")
        if not path:
            return
        try:
            Path(path).write_text(svg, encoding="utf-8")
        except OSError as e:
            # 親がファイル・書けないフォルダー・ディスクがいっぱいなど。スロットの外へ出すと crash.log に行くだけで、
            # 画面には何も出なかった
            QMessageBox.warning(self, FAILED, f"{path} に保存できませんでした（{e.strerror or e}）")
            return
        self._saved(path)

    def _save_png(self):
        try:
            svg = self.current_svg()
            size = self.core.validate_spec(self.spec())["size"]
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, _say(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "PNGで保存", "logo.png", "PNG (*.png)")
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
            QMessageBox.warning(self, FAILED, f"{path} に保存できませんでした（書ける場所か、空きがあるかを確かめてください）")
            return
        self._saved(path)


def _open_dialog(window) -> None:
    """項目を押したときに窓を開く。核が読めないなどで開けないときは、窓の知らせで理由を出す
    （スロットの外へ出すと crash.log に行くだけで、押しても何も起きないように見えた）"""
    try:
        dialog = LogoDialog(window)
    except Exception as e:   # noqa: BLE001
        window.notify(FAILED, "error", str(e))
        return
    dialog.exec()


def _join_logo_mode(join: bool) -> None:
    """本体のロゴ・エンブレム・スタンプのモードが出すメニューに、このメニューを足す（join=False で外す）。
    モードに入れないと、どのモードでも出たままになり、メニューの数が増えて幅の狭い窓ではみ出した。
    モードの口（modes.register）は同じ鍵を入れ替えるので、今の並びのすぐ後ろを after に渡して並びを変えない"""
    from atelier.app import modes
    spec = modes.MODES.get(LOGO_MODE)
    if spec is None:
        return
    menus = tuple(m for m in spec["menus"] if m != MENU) + ((MENU,) if join else ())
    keys = list(modes.MODES)
    at = keys.index(LOGO_MODE)
    modes.register(LOGO_MODE, dict(spec, menus=menus), after=keys[at - 1] if at else None)


class LogoExtension:
    name = "logo-designer"

    def attach(self, window) -> None:
        menu = QMenu(MENU, window)
        menu.setToolTipsVisible(True)   # 項目の説明はツールチップで出す。QMenu の既定（False）では出なかった
        act = QAction(ITEM, window)
        act.setToolTip("ブランド名と形・色からロゴを作り、SVG / PNG で保存します")
        act.triggered.connect(lambda _=False: _open_dialog(window))
        menu.addAction(act)
        # ロゴを作るもう 1 つの入口の「ロゴ・スタンプ」のすぐ前に入れる。addMenu ではヘルプの右に付き、
        # ロゴの入口が離れたうえ、幅の狭い窓ではメニューバーからはみ出して見えなかった
        window.menuBar().insertMenu(window.logo_menu.menuAction(), menu)
        window.logo_designer_menu = menu   # 窓に参照を持たせる（メニューが消えないように）
        _join_logo_mode(True)

    def unload(self) -> None:
        _join_logo_mode(False)


EXTENSION = LogoExtension()
