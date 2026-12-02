"""3DDesigner を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し、本体は atelier/extensions.py の BUNDLED に書いた名前でこのモジュールを読んで EXTENSION だけを使う
（本体はこの中身を知らない）。窓の「ロゴ・スタンプ」の前に「3Dデザイン」のメニューと、3Dモデルを作るダイアログを足す。
合う本体のモードが無いので「3Dデザイナー」のモードを足し、メニューはそのモードでだけ出す。
生成はこのパッケージの中の mesh_core（2D 輪郭を押し出した閉じた三角形メッシュ、標準ライブラリのみ）を使う。
長さは mm で選ぶ。GLB は glTF 2.0 の決まり（長さはメートル）に合わせてメートルに直して書き、OBJ は mm のまま書いて見出しの注に単位を残す。
プレビューはメッシュを斜めから見た線画（2D 投影）で、正確なレンダリングではない。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QMenu, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

MENU = "3Dデザイン"
ITEM = "3Dモデルを作る…"
TITLE = "3Dモデルを作る"
FAILED = "3Dモデルを作れません"
MODE = "designer3d"
MODE_SPEC = dict(name="3Dデザイナー", sub="輪郭を押し出した 3D の形、OBJ・GLB",
                 tip="輪郭の形と厚みから 3D の形を作り、OBJ・GLB で保存します",
                 menus=(MENU,), hide_panels=(), presets=("標準",))

SHAPE_LABELS = (("rect", "長方形"), ("circle", "円"), ("triangle", "三角形"), ("ell", "L字"))

# 欄の長さの単位。OBJ には単位の決まりが無く、glTF 2.0 は 1 をメートルとして読むので、画面で単位を決めて出す
UNIT = " mm"
OBJ_UNITS = "millimeters"
METERS_PER_UNIT = 0.001

# 欄の見出しと説明。見出しは短い語にし、何を表すかはツールチップに出す（見ただけでは幅・高さ・厚みの向きが分からなかった）
FIELDS = (
    ("shape", "形", "押し出す輪郭の形です"),
    ("width", "幅", "輪郭の左右の長さです（mm）。保存した形の X の向きの大きさになります"),
    ("height", "高さ", "輪郭の上下の長さです（mm）。保存した形の Y の向き（上向き）の大きさになります"),
    ("depth", "厚み", "輪郭を押し出す長さです（mm）。保存した形の Z の向きの大きさになります"),
)

_core = None   # 読んだ mesh_core。開くたびに読み直すと、開いた回数だけ別のモジュールが残った


def load_core():
    """mesh_core を探して読む。AtelIer の同梱では、このパッケージの中の物を先に見つけて使う。
    残りの 2 つは別のリポジトリだったころの置き場（拡張の置き場の直下、そのリポジトリの根）で、同梱では見つからない"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "mesh_core.py",              # パッケージの中（AtelIer 同梱のとき）
                  here.parents[1] / "mesh_core.py",          # 別のリポジトリだったころの、拡張の置き場の直下
                  here.parents[2] / "mesh_core.py"]          # 別のリポジトリだったころの、リポジトリの根
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("designer3d_core", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("mesh_core.py が見つかりません")


def core():
    """mesh_core を 1 回だけ読んで使い回す。読めなかったときは覚えず、次に開くときに読み直す"""
    global _core
    if _core is None:
        _core = load_core()
    return _core


def preset_points(kind: str, width: float, height: float) -> list[tuple[float, float]]:
    """形の見本を、幅・高さに合わせて点列（画像座標、y は下向き）にする"""
    if kind == "circle":
        pts = [(50 + 50 * math.cos(2 * math.pi * i / 24), 50 + 50 * math.sin(2 * math.pi * i / 24))
               for i in range(24)]
    elif kind == "triangle":
        pts = [(50, 0), (100, 100), (0, 100)]
    elif kind == "ell":
        pts = [(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)]
    else:
        pts = [(0, 0), (100, 0), (100, 100), (0, 100)]
    return [(x * width / 100.0, y * height / 100.0) for x, y in pts]


def _start_path(window, name: str) -> str:
    """保存の窓を初めに開く道。本体の書き出しと同じく、設定の「描いた絵の保存先」（output_dir）から始める。
    相対の名前（model.obj）だけを渡すと処理の作業フォルダーで開き、インストールの置き場など書けない所を指した。
    設定を読めない・その場所が無いときはホームにする"""
    get = getattr(getattr(window, "settings", None), "get", None)
    try:
        folder = Path(str(get("output_dir"))).expanduser() if callable(get) else None
    except Exception:   # noqa: BLE001  設定が読めなくても、保存の窓はホームで開く
        folder = None
    if folder is None or not folder.is_dir():
        folder = Path.home()
    return str(folder / name)


class MeshDialog(QDialog):
    """輪郭の形と厚みを選び、押し出したメッシュの投影を見て、OBJ / GLB で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = core()
        self.owner = parent
        self.setAttribute(Qt.WA_DeleteOnClose)   # 開くたびに作るので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）
        self._custom_points = None   # 試験や将来の読み込み用: 点列を直接渡すとき
        self.setWindowTitle(TITLE)
        self.shape = QComboBox()
        for key, label in SHAPE_LABELS:
            self.shape.addItem(label, key)
        # width・height・depth は QWidget（QPaintDevice）のメソッドの名前なので、欄には使わない
        # （隠すと dlg.width() が TypeError で落ち、窓を画面に収める処理が効かなかった）
        self.width_box = self._spin(10, 1000, 100)
        self.height_box = self._spin(10, 1000, 100)
        self.depth_box = self._spin(1, 500, 20)
        inputs = {"shape": self.shape, "width": self.width_box, "height": self.height_box, "depth": self.depth_box}
        form = QFormLayout()
        for key, label, tip in FIELDS:
            # 説明は見出しに重ねず、ツールチップに出す（見出しと欄のどちらに合わせても出る）
            inputs[key].setToolTip(tip)
            form.addRow(label, inputs[key])
            form.labelForField(inputs[key]).setToolTip(tip)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(320, 320)
        self.status = QLabel("")
        # 保存した道は長いことがある（利用者の名前や OneDrive の下）。折り返さないと、窓が道の長さまで横に広がった
        self.status.setWordWrap(True)
        self._summary = ""   # 今の形の頂点と面の数。保存の答えを出したあとも、形を変えれば戻す
        save_obj = QPushButton("OBJで保存…")
        save_obj.setToolTip("形を OBJ のファイルに保存します。長さは mm の数のまま書きます"
                            "（OBJ には単位の決まりが無いので、読み込む道具で mm を選んでください）")
        save_glb = QPushButton("GLBで保存…")
        save_glb.setToolTip("形を GLB（glTF 2.0 のバイナリー）のファイルに保存します。"
                            "glTF の決まりに合わせて長さをメートルに直して書くので、読み込む道具で同じ大きさで開きます")
        close = QPushButton("閉じる")
        close.setToolTip("この窓を閉じます")
        save_obj.clicked.connect(self._save_obj)
        save_glb.clicked.connect(self._save_glb)
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(save_obj)
        row.addWidget(save_glb)
        row.addStretch(1)
        row.addWidget(close)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.preview)
        lay.addWidget(self.status)
        lay.addLayout(row)
        self.shape.currentIndexChanged.connect(self._refresh)
        for w in (self.width_box, self.height_box, self.depth_box):
            w.valueChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _spin(lo, hi, val):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(val)
        s.setSuffix(UNIT)   # 単位が出ないと、書き出した先の道具で思った大きさと食い違った
        return s

    def points(self) -> list[tuple[float, float]]:
        if self._custom_points is not None:
            return list(self._custom_points)
        return preset_points(self.shape.currentData(), self.width_box.value(), self.height_box.value())

    def current_mesh(self):
        """今の入力でメッシュ（頂点, 面）を作る。輪郭が不正なら core のエラーをそのまま上げる"""
        return self.core.extruded_mesh(self.points(), float(self.depth_box.value()))

    def current_obj(self) -> str:
        return self.core.export_obj(self.points(), float(self.depth_box.value()), units=OBJ_UNITS)

    def current_glb(self) -> bytes:
        return self.core.export_glb(self.points(), float(self.depth_box.value()), meters_per_unit=METERS_PER_UNIT)

    def _refresh(self):
        try:
            vertices, faces = self.current_mesh()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self._summary = str(e)
            self._show(self._summary)
            self.preview.setPixmap(QPixmap())
            return
        self._summary = f"頂点 {len(vertices)}、面 {len(faces)}"
        self._show(self._summary)
        self.preview.setPixmap(self._project(vertices, faces))

    def _show(self, text: str):
        """状態の文字を出す。折り返した行の分の高さを取る（折り返す文字の高さは窓の大きさの計算に入らず、
        長い道を出すと見本の下に重なった）"""
        self.status.setText(text)
        self.status.setMinimumHeight(self.status.heightForWidth(self.status.width()) if text else 0)

    @staticmethod
    def _project(vertices, faces, size=320) -> QPixmap:
        """メッシュを斜め方向へ単純投影した線画。奥行きは右上へずらして表す"""
        proj = [(x + 0.45 * z, y + 0.25 * z) for x, y, z in vertices]   # y は上向きのまま
        xs = [p[0] for p in proj]
        ys = [p[1] for p in proj]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
        scale = (size - 40) / span
        cx = size / 2 - (min(xs) + max(xs)) / 2 * scale
        cy = size / 2 + (min(ys) + max(ys)) / 2 * scale
        pix = QPixmap(size, size)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setPen(QPen(QColor(60, 60, 60), 1))
        p.setBrush(QColor(37, 99, 235, 60))
        for a, b, c in faces:
            pts = [QPointF(cx + proj[i][0] * scale, cy - proj[i][1] * scale) for i in (a, b, c)]
            p.drawPolygon(QPolygonF(pts))
        p.end()
        return pix

    def _save(self, make, title: str, name: str, kind: str, write):
        """作って、保存の窓で道を聞いて書く。押したら必ず答えを返す: 書けたら状態の文字に道を出し、
        作れない・書けないときは警告で理由を出す（例外をスロットの外へ出すと crash.log に行くだけで、画面には何も出なかった）"""
        try:
            data = make()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, str(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, title, _start_path(self.owner, name), kind)
        if not path:
            return
        try:
            write(Path(path), data)
        except OSError as e:
            # 無いフォルダー・書けないフォルダー・ほかのアプリが開いている・ディスクがいっぱいなど
            self._show(self._summary)   # 前の「保存しました」を残すと、今回も保存できたように読めた
            QMessageBox.warning(self, FAILED, f"{path} に保存できませんでした（{e.strerror or e}）")
            return
        self._show(f"保存しました: {path}")

    def _save_obj(self):
        self._save(self.current_obj, "OBJで保存", "model.obj", "OBJ (*.obj)",
                   lambda path, text: path.write_text(text, encoding="utf-8"))

    def _save_glb(self):
        self._save(self.current_glb, "GLBで保存", "model.glb", "GLB (*.glb)",
                   lambda path, data: path.write_bytes(data))


def _open_dialog(window) -> None:
    """項目を押したときに窓を開く。核が読めないなどで開けないときは、窓の知らせで理由を出す
    （スロットの外へ出すと crash.log に行くだけで、押しても何も起きないように見えた）"""
    try:
        dialog = MeshDialog(window)
    except Exception as e:   # noqa: BLE001
        window.notify(FAILED, "error", str(e))
        return
    dialog.exec()


def _mode_tour(w) -> list:
    """モードの短いツアー（atelier/app/modes.py の tour が呼ぶ）。無いと本体のイラストレーターのツアーが出た"""
    from atelier.ui.tour import Step
    bar = lambda: w.menuBar()
    return [
        Step(lambda: None, "3Dデザイナーのモード", "輪郭の形と厚みから、3D の形を作るモードです。"),
        Step(bar, MENU, "「3Dデザイン」の「3Dモデルを作る…」で、形・幅・高さ・厚みを選ぶと見本が出ます。"),
        Step(bar, "保存", "「OBJで保存…」「GLBで保存…」で書き出します。\nモードは「表示」の「モード」で替えられます。"),
    ]


class Designer3DExtension:
    name = "3d-designer"

    def attach(self, window) -> None:
        # 本体の口は付けるときに読む（モジュールの頭で読むのは PySide6 と標準ライブラリだけにする）
        from atelier.app import modes
        menu = QMenu(MENU, window)
        menu.setToolTipsVisible(True)   # 項目の説明はツールチップで出す。QMenu の既定（False）では出なかった
        act = QAction(ITEM, window)
        act.setToolTip("輪郭の形と厚みから押し出しメッシュを作り、OBJ / GLB で保存します")
        act.triggered.connect(lambda _=False: _open_dialog(window))
        menu.addAction(act)
        # 本体の決めた拡張の置き場（「ロゴ・スタンプ」の前）に入れる。addMenu ではヘルプの右に同梱の 6 本が並び、
        # 幅 1024 の窓では「»」の奥に隠れて見えなかった
        window.menuBar().insertMenu(window.logo_menu.menuAction(), menu)
        window.designer3d_menu = menu   # 窓に参照を持たせる（メニューが消えないように）
        # 自分のモードでだけ出す。どのモードでも出すと、モードでメニューを絞る設計（modes.py）と食い違い、メニューが増え続けた
        modes.register(MODE, dict(MODE_SPEC, tour=_mode_tour), after="logo")
        window.add_mode(MODE)

    def unload(self) -> None:
        from atelier.app import modes
        modes.unregister(MODE)


EXTENSION = Designer3DExtension()
