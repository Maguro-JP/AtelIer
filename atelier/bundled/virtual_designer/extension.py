"""VirtualDesigner を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し、本体は atelier/extensions.py の BUNDLED に書いた名前でこのモジュールを読んで EXTENSION だけを使う
（本体はこの中身を知らない）。窓の「ロゴ・スタンプ」の前に「バーチャルデザイン」のメニューを足し、
アバター・空間・道具の 3 つのタブを持つダイアログを開く。合う本体のモードが無いので「バーチャルデザイナー」のモードを足し、
メニューはそのモードでだけ出す。
生成はこのパッケージの中の各 core（検証と SVG 生成、標準ライブラリのみ）を使う。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

MENU = "バーチャルデザイン"
ITEM = "アバター・空間・道具を作る…"
TITLE = "アバター・空間・道具を作る"          # 窓の題は項目から「…」を取った物（ほかの同梱の窓と同じ形）
FAILED = "アバター・空間・道具を作れません"   # 窓を開けないとき。タブの中の失敗は「アバターを作れません」などタブの物で出す
MODE = "virtual"
MODE_SPEC = dict(name="バーチャルデザイナー", sub="アバター、空間、道具の SVG・PNG",
                 tip="アバターの見た目、部屋、道具をパーツと色で作り、SVG・PNG で保存します",
                 menus=(MENU,), hide_panels=(), presets=("標準",))

NAME_LIMIT = 30   # core（vd_common.require_text）の名前の上限。欄で止めないと、31 文字目を打ったところで誤りが出た
COLOR_TIP = "色を #RRGGBB の形で書きます（例: #4a6fd4）"
SIZE_TIP = "保存する絵の一辺の画素の数です（128〜2048）"

FACE_LABELS = (("round", "丸"), ("oval", "卵"), ("square", "四角"), ("sharp", "シャープ"))
HAIR_LABELS = (("none", "無し"), ("buzz", "坊主"), ("short", "ショート"), ("bob", "ボブ"),
               ("long", "ロング"), ("twintails", "ツインテール"), ("ponytail", "ポニーテール"),
               ("bun", "お団子"), ("mohawk", "モヒカン"), ("wavy", "ウェーブ"),
               ("curly", "カーリー"), ("sidepart", "サイドパート"))
EYE_LABELS = (("round", "丸目"), ("almond", "アーモンド"), ("upturned", "つり目"),
              ("downturned", "たれ目"), ("closed", "閉じ目"))
BROW_LABELS = (("straight", "まっすぐ"), ("arch", "アーチ"), ("angled", "キリッ"), ("gentle", "やさしい"))
NOSE_LABELS = (("dot", "点"), ("line", "線"), ("shadow", "影"), ("none", "無し"))
MOUTH_LABELS = (("smile", "笑顔"), ("grin", "にっこり"), ("open", "開いた口"), ("flat", "まっすぐ"),
                ("small", "小さい口"), ("surprised", "おどろき"))
FACIAL_HAIR_LABELS = (("none", "無し"), ("stubble", "無精髭"), ("mustache", "口髭"),
                      ("beard", "顎髭"), ("full", "フル（口髭＋顎髭）"))
GLASSES_LABELS = (("none", "無し"), ("round", "丸眼鏡"), ("square", "四角眼鏡"), ("sunglasses", "サングラス"))
EARRING_LABELS = (("none", "無し"), ("stud", "スタッド"), ("hoop", "フープ"), ("drop", "ドロップ"))
HAT_LABELS = (("none", "無し"), ("cap", "キャップ"), ("beret", "ベレー帽"), ("beanie", "ニット帽"), ("straw", "麦わら帽子"))
ACCESSORY_LABELS = (("none", "無し"), ("ribbon", "リボン"), ("hairpin", "ヘアピン"), ("flower", "花"))
OUTFIT_LABELS = (("tshirt", "Tシャツ"), ("shirt", "シャツ"), ("hoodie", "パーカー"),
                 ("suit", "スーツ"), ("dress", "ドレス"), ("kimono", "着物"))
DECORATION_LABELS = (("none", "無し"), ("dots", "ドット"), ("stripes", "ストライプ"), ("stars", "星"))
BG_STYLE_LABELS = (("solid", "単色"), ("gradient", "グラデーション"), ("pattern", "柄"))
BG_PATTERN_LABELS = (("dots", "ドット"), ("stripes", "ストライプ"), ("check", "チェック"))
WALL_PATTERN_LABELS = (("none", "無し"), ("dots", "ドット"), ("stripes", "ストライプ"),
                       ("check", "チェック"), ("wainscot", "腰壁"))
FLOOR_PATTERN_LABELS = (("plain", "無地"), ("wood", "木目"), ("tile", "タイル"), ("carpet", "カーペット"))
WINDOW_LABELS = (("none", "無し"), ("left", "左"), ("center", "中央"), ("right", "右"))
DOOR_LABELS = (("none", "無し"), ("left", "左"), ("right", "右"))
LIGHTING_LABELS = (("bright", "明るい"), ("warm", "暖かい"), ("dim", "薄暗い"), ("night", "夜"))

# 配置 1 つの鍵と、空間のタブの配置の欄の見出し（core の知らせの items[0].main などを見出しに換える）
PLACEMENT_LABELS = {"item": "置く物", "x": "x", "y": "y", "scale": "大きさ", "flip": "左右反転",
                    "main": "メイン色", "accent": "差し色"}
_PLACEMENT = re.compile(r"^items\[(\d+)\](?:\.(\w+))?")


def _mode_tour(w) -> list:
    """モードの短いツアー（atelier/app/modes.py の tour が呼ぶ）。無いと本体のイラストレーターのツアーが出た"""
    from atelier.ui.tour import Step
    bar = lambda: w.menuBar()   # noqa: E731
    return [
        Step(lambda: None, "バーチャルデザイナーのモード", "アバター・空間・道具を、パーツと色で作るモードです。"),
        Step(bar, MENU, "「バーチャルデザイン」の「アバター・空間・道具を作る…」で、タブごとに作る物を選びます。"),
        Step(bar, "保存", "「SVGで保存…」「PNGで保存…」で書き出します。\nモードは「表示」の「モード」で替えられます。"),
    ]


def load_cores():
    """各 core を、このパッケージのモジュール（atelier.bundled.virtual_designer.avatar_core など）として読む。
    前は vd_common・avatar_core などの素の名前で sys.modules に入れ、窓を開くたびに読み直して入れ替えていたので、
    拡張の置き場の VirtualDesigner のように同じ名前のモジュールを持つ物とぶつかった。
    core どうしはパッケージの中の物を読み合う（各 core の頭の import）"""
    from importlib import import_module
    package = __package__ or __name__.rpartition(".")[0]
    return tuple(import_module(f"{package}.{name}") for name in ("avatar_core", "space_core", "item_core"))


def _combo(labels, value):
    """選ぶ欄。初めの値は core の既定にする（先頭の項目で開くと、髪の無いアバターや窓の無い部屋で開いた）"""
    box = QComboBox()
    for key, label in labels:
        box.addItem(label, key)
    box.setCurrentIndex(max(0, box.findData(value)))
    return box


def _name_field() -> QLineEdit:
    field = QLineEdit("")
    field.setMaxLength(NAME_LIMIT)
    return field


def _size_field(value: int) -> QSpinBox:
    box = QSpinBox()
    box.setRange(128, 2048)
    box.setValue(value)
    return box


def _form(rows) -> QFormLayout:
    """(見出し, 欄, 説明) を並べる。説明は見出しに重ねず、ツールチップに出す（見出しと欄のどちらに合わせても出る）"""
    form = QFormLayout()
    for label, field, tip in rows:
        form.addRow(label, field)
        if tip:
            field.setToolTip(tip)
            head = form.labelForField(field)
            if head is not None:
                head.setToolTip(tip)
    return form


def _render_preview(label: QLabel, svg: str, width: int, height: int) -> None:
    renderer = QSvgRenderer(svg.encode("utf-8"))
    pix = QPixmap(width, height)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    renderer.render(painter)
    painter.end()
    label.setPixmap(pix)


class _FieldScroll(QScrollArea):
    """入力の欄を流す枠。欄を全部並べた窓は最小の高さが 1140 ほどになり、画面に収めるときに欄の高さだけが削られて
    文字が読めなかった。高さは中身の全部を望み（広い画面ではそのまま全部見える）、低い画面では流して見せる。
    幅は中身の最小より狭くしない（横には流さない）"""

    def __init__(self, body: QWidget):
        super().__init__()
        self.setWidget(body)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def _extra_width(self) -> int:
        return self.verticalScrollBar().sizeHint().width() + 2 * self.frameWidth()

    def sizeHint(self) -> QSize:
        hint = self.widget().sizeHint()
        return QSize(hint.width() + self._extra_width(), hint.height() + 2 * self.frameWidth())

    def minimumSizeHint(self) -> QSize:
        return QSize(self.widget().minimumSizeHint().width() + self._extra_width(),
                     super().minimumSizeHint().height())


class _BaseTab(QWidget):
    """欄（流す枠の中）、見本、状態の文字を持つタブの共通部分。保存はダイアログの保存のボタンが今のタブの物を呼ぶ"""

    core = None
    what = ""                    # 作る物。作れないときの見出し「<作る物>を作れません」に使う
    filename = "virtual.svg"
    preview_size = (320, 320)
    labels: dict = {}            # 仕様の鍵 → 欄の見出し

    def _build(self, *parts) -> None:
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        for part in parts:
            if isinstance(part, QWidget):
                lay.addWidget(part)
            else:
                lay.addLayout(part)
        lay.addStretch(1)
        self.fields = _FieldScroll(body)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(*self.preview_size)
        self.status = QLabel("")
        self.status.setWordWrap(True)   # 長い誤りや保存した道で、窓の幅が広がらないように折り返す
        outer = QVBoxLayout(self)
        outer.addWidget(self.fields, 1)
        outer.addWidget(self.preview)
        outer.addWidget(self.status)

    def _watch(self, *widgets) -> None:
        for w in widgets:
            if isinstance(w, QLineEdit):
                w.textChanged.connect(self._refresh)
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.valueChanged.connect(self._refresh)
            elif isinstance(w, QCheckBox):
                w.stateChanged.connect(self._refresh)
            else:
                w.currentIndexChanged.connect(self._refresh)

    def spec(self) -> dict:
        raise NotImplementedError

    def png_size(self) -> tuple[int, int]:
        size = self.core.validate_spec(self.spec())["size"]
        return size, size

    def current_svg(self) -> str:
        """今の入力で SVG を作る。入力が不正なら core のエラーをそのまま上げる"""
        return self.core.build_svg(self.core.validate_spec(self.spec()))

    def say(self, error) -> str:
        """core の知らせの頭にある仕様の鍵（skin、background2、items[0].main など）を、欄の見出しの語に換える。
        鍵のままでは、利用者がどの欄の誤りかを見出しから引けなかった"""
        text = str(error)
        m = _PLACEMENT.match(text)
        if m:
            key = m.group(2)
            where = f"{int(m.group(1)) + 1} つ目の配置" + (f"の{PLACEMENT_LABELS.get(key, key)}" if key else "")
            return where + text[m.end():].lstrip()
        key, _sep, rest = text.partition(" ")
        return self.labels[key] + rest if key in self.labels and rest else text

    def _refresh(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self.status.setText(self.say(e))
            self.preview.setPixmap(QPixmap())
            return
        self.status.setText("")
        _render_preview(self.preview, svg, *self.preview_size)

    def failed(self) -> str:
        return f"{self.what}を作れません"

    def _saved(self, path: str):
        """押したら答えを返す。どこに書いたかを状態の文字に出す（何も出さないと、保存できたのか分からなかった）"""
        self.status.setText(f"保存しました: {path}")

    def _save_svg(self):
        try:
            svg = self.current_svg()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, self.failed(), self.say(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "SVGで保存", self.filename, "SVG (*.svg)")
        if not path:
            return
        try:
            Path(path).write_text(svg, encoding="utf-8")
        except OSError as e:
            # 無いフォルダー・書けないフォルダー・ディスクがいっぱいなど。スロットの外へ出すと crash.log に行くだけで、
            # 画面には何も出なかった
            QMessageBox.warning(self, self.failed(), f"{path} に保存できませんでした（{e.strerror or e}）")
            return
        self._saved(path)

    def _save_png(self):
        try:
            svg = self.current_svg()
            width, height = self.png_size()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, self.failed(), self.say(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, "PNGで保存",
                                              self.filename.replace(".svg", ".png"), "PNG (*.png)")
        if not path:
            return
        renderer = QSvgRenderer(svg.encode("utf-8"))
        img = QImage(width, height, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        painter = QPainter(img)
        renderer.render(painter)
        painter.end()
        if not img.save(path, "PNG"):
            # QImage.save は書けなかった理由を返さず False だけを返す。見ないと、黙って何もできていなかった
            QMessageBox.warning(self, self.failed(),
                                f"{path} に保存できませんでした（書ける場所か、空きがあるかを確かめてください）")
            return
        self._saved(path)


class AvatarTab(_BaseTab):
    what = "アバター"
    filename = "avatar.svg"
    labels = {"name": "名前", "face_shape": "顔の形", "skin": "肌の色", "hair_style": "髪型", "hair_color": "髪の色",
              "eye_shape": "目の形", "eye_color": "瞳の色", "brow_style": "眉", "nose_style": "鼻",
              "mouth_style": "口", "facial_hair": "髭", "glasses": "眼鏡", "earrings": "耳飾り", "hat": "帽子",
              "hair_accessory": "髪飾り", "outfit": "服", "outfit_color": "服の色", "outfit_accent": "服の差し色",
              "bg_style": "背景の種類", "background": "背景色", "background2": "背景色2", "bg_pattern": "背景の柄",
              "size": "大きさ"}

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        d = core.DEFAULTS
        self.name = _name_field()
        self.face_shape = _combo(FACE_LABELS, d["face_shape"])
        self.skin = QLineEdit(d["skin"])
        self.hair_style = _combo(HAIR_LABELS, d["hair_style"])
        self.hair_color = QLineEdit(d["hair_color"])
        self.eye_shape = _combo(EYE_LABELS, d["eye_shape"])
        self.eye_color = QLineEdit(d["eye_color"])
        self.brow_style = _combo(BROW_LABELS, d["brow_style"])
        self.nose_style = _combo(NOSE_LABELS, d["nose_style"])
        self.mouth_style = _combo(MOUTH_LABELS, d["mouth_style"])
        self.facial_hair = _combo(FACIAL_HAIR_LABELS, d["facial_hair"])
        self.glasses = _combo(GLASSES_LABELS, d["glasses"])
        self.earrings = _combo(EARRING_LABELS, d["earrings"])
        self.hat = _combo(HAT_LABELS, d["hat"])
        self.hair_accessory = _combo(ACCESSORY_LABELS, d["hair_accessory"])
        self.outfit = _combo(OUTFIT_LABELS, d["outfit"])
        self.outfit_color = QLineEdit(d["outfit_color"])
        self.outfit_accent = QLineEdit(d["outfit_accent"])
        self.bg_style = _combo(BG_STYLE_LABELS, d["bg_style"])
        self.background = QLineEdit(d["background"])
        self.background2 = QLineEdit(d["background2"])
        self.bg_pattern = _combo(BG_PATTERN_LABELS, d["bg_pattern"])
        # size は QWidget のメソッドの名前なので、欄には使わない（隠すと tab.size() が落ちた）
        self.size_box = _size_field(d["size"])
        t = self.labels
        form = _form((
            (t["name"], self.name, "絵の下に書く名前です（30 文字まで。空なら書きません）"),
            (t["face_shape"], self.face_shape, ""), (t["skin"], self.skin, COLOR_TIP),
            (t["hair_style"], self.hair_style, ""), (t["hair_color"], self.hair_color, COLOR_TIP),
            (t["eye_shape"], self.eye_shape, ""), (t["eye_color"], self.eye_color, COLOR_TIP),
            (t["brow_style"], self.brow_style, ""), (t["nose_style"], self.nose_style, ""),
            (t["mouth_style"], self.mouth_style, ""), (t["facial_hair"], self.facial_hair, ""),
            (t["glasses"], self.glasses, ""), (t["earrings"], self.earrings, ""), (t["hat"], self.hat, ""),
            (t["hair_accessory"], self.hair_accessory, ""), (t["outfit"], self.outfit, ""),
            (t["outfit_color"], self.outfit_color, COLOR_TIP), (t["outfit_accent"], self.outfit_accent, COLOR_TIP),
            (t["bg_style"], self.bg_style, "グラデーションと柄は、背景色と背景色2 の 2 色で描きます"),
            (t["background"], self.background, COLOR_TIP), (t["background2"], self.background2, COLOR_TIP),
            (t["bg_pattern"], self.bg_pattern, "背景の種類が「柄」のときの柄です"),
            (t["size"], self.size_box, SIZE_TIP)))
        self._build(form)
        self._watch(self.name, self.face_shape, self.skin, self.hair_style, self.hair_color,
                    self.eye_shape, self.eye_color, self.brow_style, self.nose_style,
                    self.mouth_style, self.facial_hair, self.glasses, self.earrings,
                    self.hat, self.hair_accessory, self.outfit, self.outfit_color,
                    self.outfit_accent, self.bg_style, self.background, self.background2,
                    self.bg_pattern, self.size_box)
        self._refresh()

    def spec(self) -> dict:
        return {"name": self.name.text(), "face_shape": self.face_shape.currentData(),
                "skin": self.skin.text(), "hair_style": self.hair_style.currentData(),
                "hair_color": self.hair_color.text(), "eye_shape": self.eye_shape.currentData(),
                "eye_color": self.eye_color.text(), "brow_style": self.brow_style.currentData(),
                "nose_style": self.nose_style.currentData(), "mouth_style": self.mouth_style.currentData(),
                "facial_hair": self.facial_hair.currentData(), "glasses": self.glasses.currentData(),
                "earrings": self.earrings.currentData(), "hat": self.hat.currentData(),
                "hair_accessory": self.hair_accessory.currentData(), "outfit": self.outfit.currentData(),
                "outfit_color": self.outfit_color.text(), "outfit_accent": self.outfit_accent.text(),
                "bg_style": self.bg_style.currentData(), "background": self.background.text(),
                "background2": self.background2.text(), "bg_pattern": self.bg_pattern.currentData(),
                "size": self.size_box.value()}


class ItemTab(_BaseTab):
    what = "道具"
    filename = "item.svg"
    labels = {"item": "道具", "name": "名前", "main": "メイン色", "accent": "差し色", "decoration": "模様",
              "bg_style": "背景の種類", "background": "背景色", "background2": "背景色2", "bg_pattern": "背景の柄",
              "size": "大きさ"}

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        d = core.DEFAULTS
        self.item = _combo(tuple((key, core.ITEM_LABELS[key]) for key in core.ITEMS), d["item"])
        self.name = _name_field()
        self.main = QLineEdit(d["main"])
        self.accent = QLineEdit(d["accent"])
        self.decoration = _combo(DECORATION_LABELS, d["decoration"])
        self.bg_style = _combo(BG_STYLE_LABELS, d["bg_style"])
        self.background = QLineEdit(d["background"])
        self.background2 = QLineEdit(d["background2"])
        self.bg_pattern = _combo(BG_PATTERN_LABELS, d["bg_pattern"])
        self.size_box = _size_field(d["size"])
        t = self.labels
        form = _form((
            (t["item"], self.item, ""),
            (t["name"], self.name, "絵の下に書く名前です（30 文字まで。空なら書きません）"),
            (t["main"], self.main, COLOR_TIP), (t["accent"], self.accent, COLOR_TIP),
            (t["decoration"], self.decoration, ""),
            (t["bg_style"], self.bg_style, "グラデーションと柄は、背景色と背景色2 の 2 色で描きます"),
            (t["background"], self.background, COLOR_TIP), (t["background2"], self.background2, COLOR_TIP),
            (t["bg_pattern"], self.bg_pattern, "背景の種類が「柄」のときの柄です"),
            (t["size"], self.size_box, SIZE_TIP)))
        self._build(form)
        self._watch(self.item, self.name, self.main, self.accent, self.decoration,
                    self.bg_style, self.background, self.background2, self.bg_pattern, self.size_box)
        self._refresh()

    def spec(self) -> dict:
        return {"item": self.item.currentData(), "name": self.name.text(),
                "main": self.main.text(), "accent": self.accent.text(),
                "decoration": self.decoration.currentData(),
                "bg_style": self.bg_style.currentData(), "background": self.background.text(),
                "background2": self.background2.text(), "bg_pattern": self.bg_pattern.currentData(),
                "size": self.size_box.value()}


class SpaceTab(_BaseTab):
    what = "空間"
    filename = "space.svg"
    preview_size = (360, 270)
    labels = {"name": "部屋の名前", "wall_color": "壁の色", "wall_pattern": "壁の柄", "floor_color": "床の色",
              "floor_pattern": "床の柄", "window": "窓", "door": "ドア", "lighting": "照明", "size": "幅",
              "items": "配置した物"}

    def __init__(self, space_core, item_core, parent=None):
        super().__init__(parent)
        self.core = space_core
        self.item_core = item_core
        d = space_core.DEFAULTS
        self.placements: list[dict] = [
            {"item": "sofa", "x": 62, "y": 58, "scale": 1.0, "flip": False,
             "main": "#c96f4a", "accent": "#f0d9b5"},
            {"item": "lamp", "x": 88, "y": 40, "scale": 1.0, "flip": False,
             "main": "#8a6d3b", "accent": "#d9a441"},
        ]
        self.name = _name_field()
        self.wall_color = QLineEdit(d["wall_color"])
        self.wall_pattern = _combo(WALL_PATTERN_LABELS, d["wall_pattern"])
        self.floor_color = QLineEdit(d["floor_color"])
        self.floor_pattern = _combo(FLOOR_PATTERN_LABELS, d["floor_pattern"])
        # window・size は QWidget のメソッドの名前なので、欄には使わない（隠すと tab.window() などが落ちた）
        self.window_box = _combo(WINDOW_LABELS, d["window"])
        self.door = _combo(DOOR_LABELS, d["door"])
        self.lighting = _combo(LIGHTING_LABELS, d["lighting"])
        self.size_box = _size_field(d["size"])
        t = self.labels
        form = _form((
            (t["name"], self.name, "絵の上に書く名前です（30 文字まで。空なら書きません）"),
            (t["wall_color"], self.wall_color, COLOR_TIP), (t["wall_pattern"], self.wall_pattern, ""),
            (t["floor_color"], self.floor_color, COLOR_TIP), (t["floor_pattern"], self.floor_pattern, ""),
            (t["window"], self.window_box, ""), (t["door"], self.door, ""), (t["lighting"], self.lighting, ""),
            (t["size"], self.size_box, "保存する絵の横の画素の数です（128〜2048）。縦は横の 3/4 です")))

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._load_editor)
        self.p_item = _combo(tuple((key, item_core.ITEM_LABELS[key]) for key in item_core.ITEMS),
                             item_core.DEFAULTS["item"])
        self.p_x = QSpinBox(); self.p_x.setRange(0, 100); self.p_x.setValue(50)
        self.p_y = QSpinBox(); self.p_y.setRange(0, 100); self.p_y.setValue(50)
        self.p_scale = QDoubleSpinBox(); self.p_scale.setRange(0.3, 3.0)
        self.p_scale.setSingleStep(0.1); self.p_scale.setValue(1.0)
        self.p_flip = QCheckBox("左右反転")
        self.p_main = QLineEdit(item_core.DEFAULTS["main"])
        self.p_accent = QLineEdit(item_core.DEFAULTS["accent"])
        p = PLACEMENT_LABELS
        pform = _form((
            (p["item"], self.p_item, "選んだ配置の物です。「追加」はここで選んだ物を足します"),
            ("x（横 %）", self.p_x, "左端を 0、右端を 100 とした横の位置です"),
            ("y（奥行き %）", self.p_y, "床の上の位置です。奥（壁の際）を 0、手前を 100 とし、手前の物ほど前に描きます"),
            (p["scale"], self.p_scale, "物の大きさの倍率です（0.3〜3.0）"),
            ("", self.p_flip, "物の向きを左右で入れ替えます"),
            (p["main"], self.p_main, COLOR_TIP), (p["accent"], self.p_accent, COLOR_TIP)))
        add = QPushButton("追加")
        add.setToolTip("上の欄の物を、配置に 1 つ足します")
        self.remove_button = QPushButton("削除")
        self.remove_button.setToolTip("選んだ配置を消します")
        add.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        prow = QHBoxLayout()
        prow.addWidget(add)
        prow.addWidget(self.remove_button)
        prow.addStretch(1)

        self._build(form, QLabel(t["items"]), self.list, pform, prow)
        self._watch(self.name, self.wall_color, self.wall_pattern, self.floor_color,
                    self.floor_pattern, self.window_box, self.door, self.lighting, self.size_box)
        self._watch(self.p_item, self.p_x, self.p_y, self.p_scale, self.p_flip,
                    self.p_main, self.p_accent)
        self._syncing = False
        self._rebuild_list()
        self._refresh()

    # -- 配置リストの管理 --
    def _rebuild_list(self):
        self._syncing = True
        self.list.clear()
        for p in self.placements:
            label = self.item_core.ITEM_LABELS[p["item"]]
            self.list.addItem(f'{label}（x={p["x"]}, y={p["y"]}, ×{p["scale"]}）')
        if self.placements:
            self.list.setCurrentRow(0)
        self._syncing = False
        # 消す物が無いときは「削除」を押せなくする（押しても何も起きず、何も知らせなかった）
        self.remove_button.setEnabled(bool(self.placements))
        self._load_editor(self.list.currentRow())

    def _load_editor(self, row: int):
        if self._syncing or row < 0 or row >= len(self.placements):
            return
        p = self.placements[row]
        self._syncing = True
        self.p_item.setCurrentIndex(self.p_item.findData(p["item"]))
        self.p_x.setValue(int(p["x"]))
        self.p_y.setValue(int(p["y"]))
        self.p_scale.setValue(float(p["scale"]))
        self.p_flip.setChecked(bool(p["flip"]))
        self.p_main.setText(p["main"])
        self.p_accent.setText(p["accent"])
        self._syncing = False

    def _editor(self) -> dict:
        """配置の欄の今の値。選んだ配置を直すときと、「追加」で足すときに使う"""
        return {"item": self.p_item.currentData(), "x": self.p_x.value(),
                "y": self.p_y.value(), "scale": self.p_scale.value(),
                "flip": self.p_flip.isChecked(), "main": self.p_main.text(),
                "accent": self.p_accent.text()}

    def _apply_editor(self):
        row = self.list.currentRow()
        if self._syncing or row < 0 or row >= len(self.placements):
            return
        self.placements[row] = self._editor()
        label = self.item_core.ITEM_LABELS[self.placements[row]["item"]]
        p = self.placements[row]
        self.list.item(row).setText(f'{label}（x={p["x"]}, y={p["y"]}, ×{p["scale"]}）')

    def _add(self):
        # 欄で選んだ物（置く物・位置・大きさ・色）を足す。前はいつも椅子を足し、選んだ物と違う物が置かれた
        self.placements.append(self._editor())
        self._rebuild_list()
        self.list.setCurrentRow(len(self.placements) - 1)
        self._refresh()

    def _remove(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.placements):
            del self.placements[row]
            self._rebuild_list()
            self._refresh()

    def _refresh(self):
        self._apply_editor()
        super()._refresh()

    def spec(self) -> dict:
        return {"name": self.name.text(), "wall_color": self.wall_color.text(),
                "wall_pattern": self.wall_pattern.currentData(),
                "floor_color": self.floor_color.text(),
                "floor_pattern": self.floor_pattern.currentData(),
                "window": self.window_box.currentData(), "door": self.door.currentData(),
                "lighting": self.lighting.currentData(),
                "items": [dict(p) for p in self.placements],
                "size": self.size_box.value()}

    def png_size(self) -> tuple[int, int]:
        size = self.core.validate_spec(self.spec())["size"]
        return size, round(size * 0.75)


class VirtualDesignerDialog(QDialog):
    """アバター・空間・道具の 3 タブで作り、プレビューを見て SVG / PNG で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        avatar_core, space_core, item_core = load_cores()
        self.setAttribute(Qt.WA_DeleteOnClose)   # 開くたびに作るので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）
        self.setWindowTitle(TITLE)
        self.tabs = QTabWidget()
        self.avatar_tab = AvatarTab(avatar_core)
        self.space_tab = SpaceTab(space_core, item_core)
        self.item_tab = ItemTab(item_core)
        self.tabs.addTab(self.avatar_tab, "アバター")
        self.tabs.addTab(self.space_tab, "空間")
        self.tabs.addTab(self.item_tab, "道具")
        # 保存と閉じるは、ほかの同梱の窓と同じく 1 つの行に並べ、「閉じる」を右端に置く。保存は今のタブの物を書く
        save_svg = QPushButton("SVGで保存…")
        save_svg.setToolTip("今のタブの物を SVG のファイルに保存します。拡大しても線が崩れません")
        save_png = QPushButton("PNGで保存…")
        save_png.setToolTip("今のタブの物を PNG に保存します。大きさは、タブの「大きさ」か「幅」の画素です")
        close = QPushButton("閉じる")
        close.setToolTip("この窓を閉じます")
        save_svg.clicked.connect(lambda: self.tabs.currentWidget()._save_svg())
        save_png.clicked.connect(lambda: self.tabs.currentWidget()._save_png())
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(save_svg)
        row.addWidget(save_png)
        row.addStretch(1)
        row.addWidget(close)
        lay = QVBoxLayout(self)
        lay.addWidget(self.tabs)
        lay.addLayout(row)
        self._first_size(parent)

    def _first_size(self, parent) -> None:
        """初めの大きさは欄を流さずに全部見える高さにし、画面の使える高さで止める。
        Qt の既定（画面の 2/3 まで）では、高さ 800 の画面で欄が 3 行しか見えなかった。低い画面では欄の枠を流して見る"""
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        hint = self.sizeHint()
        if screen is None:
            self.resize(hint)
            return
        area = screen.availableGeometry()
        frame = 48   # 窓の見出しと枠の分（私の推測の値）。出たあとは本体の window_fit が実際の枠で画面に収め直す
        self.resize(min(hint.width(), area.width()), max(self.minimumSizeHint().height(), min(hint.height(), area.height() - frame)))


def _open_dialog(window) -> None:
    """項目を押したときに窓を開く。核が読めないなどで開けないときは、窓の知らせで理由を出す
    （スロットの外へ出すと crash.log に行くだけで、押しても何も起きないように見えた）"""
    try:
        dialog = VirtualDesignerDialog(window)
    except Exception as e:   # noqa: BLE001
        window.notify(FAILED, "error", str(e))
        return
    dialog.exec()


def _register_mode() -> None:
    """自分のモードを足す。2 つ目の窓で付け直しても、モードの並びの位置を変えない（register は鍵を入れ替えて並べ直す）"""
    from atelier.app import modes
    keys = list(modes.MODES)
    at = keys.index(MODE) if MODE in keys else -1
    modes.register(MODE, dict(MODE_SPEC, tour=_mode_tour), after=keys[at - 1] if at > 0 else None)


class VirtualDesignerExtension:
    name = "virtual-designer"

    def attach(self, window) -> None:
        menu = QMenu(MENU, window)
        menu.setToolTipsVisible(True)   # 項目の説明はツールチップで出す。QMenu の既定（False）では出なかった
        act = QAction(ITEM, window)
        act.setToolTip("アバターの見た目、部屋、道具をパーツと色で作り、SVG / PNG で保存します")
        act.triggered.connect(lambda _=False: _open_dialog(window))
        menu.addAction(act)
        # 拡張のメニューの置き場の「ロゴ・スタンプ」の前に入れる。addMenu ではヘルプの右に付き、
        # 幅の狭い窓ではメニューバーからはみ出して見えなかった
        window.menuBar().insertMenu(window.logo_menu.menuAction(), menu)
        window.virtual_designer_menu = menu   # 窓に参照を持たせる（メニューが消えないように）
        # 自分のモードでだけ出す。どのモードでも出すと、上のメニューが増え続けて幅の狭い窓からはみ出した
        _register_mode()
        window.add_mode(MODE)

    def unload(self) -> None:
        from atelier.app import modes
        modes.unregister(MODE)


EXTENSION = VirtualDesignerExtension()
