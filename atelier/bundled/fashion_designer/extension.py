"""FashionDesigner を AtelIer の拡張として付ける（atelier/extensions.py の口）。

AtelIer に同梱し、本体は atelier/extensions.py の BUNDLED に書いた名前でこのモジュールを読んで EXTENSION だけを使う
（本体はこの中身を知らない）。窓の「ロゴ・スタンプ」の前に「ファッションデザイン」のメニューと、衣服の形を作るダイアログを足す。
合う本体のモードが無いので「ファッションデザイナー」のモードを足し、メニューはそのモードでだけ出す。
FashionDesigner の製品（Setup.exe が拡張の置き場に置く「服飾」）は同じ name の拡張なので、製品を入れるとそちらに入れ替わる。
生成はこのパッケージの中の mesh_core（2D 輪郭を押し出した閉じた三角形メッシュ、標準ライブラリのみ）を使う。
プレビューはメッシュを斜めから見た線画（2D 投影）で、正確なレンダリングではない。
このファイルは AtelIer の中で動くので、画面には AtelIer と同じ PySide6 を使う。
"""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QMenu, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

MENU = "ファッションデザイン"
ITEM = "衣服の形を作る…"
FAILED = "衣服の形を作れません"
MODE = "fashion"
MODE_SPEC = dict(name="ファッションデザイナー", sub="衣服の輪郭の形と厚みから立体、OBJ・GLB",
                 tip="衣服の輪郭の形と厚みから立体の形を作り、OBJ・GLB で保存します",
                 menus=(MENU,), hide_panels=(), presets=("標準",))
# 幅・高さ・厚みの数は、そのまま OBJ・GLB の座標に書く。mm などの単位を決めて付けると、書き出した数と食い違う
SIZE_TIP = "単位の無い数で、OBJ・GLB の座標にそのまま書きます（GLB を開くソフトの多くは 1 を 1 m として読みます）"


def _mode_tour(w) -> list:
    """モードの短いツアー（atelier/app/modes.py の tour が呼ぶ）。無いと本体のイラストレーターのツアーが出た"""
    from atelier.ui.tour import Step
    bar = lambda: w.menuBar()
    return [
        Step(lambda: None, "ファッションデザイナーのモード", "衣服の輪郭の形と厚みから、立体の形を作るモードです。"),
        Step(bar, MENU, "「ファッションデザイン」の「衣服の形を作る…」で、形・幅・高さ・厚みを選ぶと見本が出ます。"),
        Step(bar, "保存", "「OBJで保存…」「GLBで保存…」で書き出します。\nモードは「表示」の「モード」で替えられます。"),
    ]

SHAPE_LABELS = (("rect", "長方形"), ("circle", "円"), ("triangle", "三角形"), ("ell", "L字"))


def load_core():
    """mesh_core を読む。AtelIer の同梱では、このパッケージの中の物を先に見つけて使う。
    残りの 2 つは別のリポジトリだったころの置き場（拡張の置き場の直下、リポジトリの根）で、同梱では見つからない"""
    here = Path(__file__).resolve()
    candidates = [here.parent / "mesh_core.py",              # パッケージの中（AtelIer 同梱のとき）
                  here.parents[1] / "mesh_core.py",          # 別のリポジトリだったころの、拡張の置き場の直下
                  here.parents[2] / "mesh_core.py"]          # 別のリポジトリだったころの、リポジトリの根
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("fashion_designer_core", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("mesh_core.py が見つかりません")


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


def _save_dir(owner) -> Path:
    """保存の窓を初めに開く場所。本体の書き出しと同じ、設定の「描いた絵の保存先」（output_dir）にする。
    相対の名前（model.obj）だけを渡すと処理の作業フォルダーで開き、インストーラーのショートカットから起動すると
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


class MeshDialog(QDialog):
    """輪郭の形と厚みを選び、押し出したメッシュの投影を見て、OBJ / GLB で保存するダイアログ"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.core = load_core()
        self.owner = parent
        self.setAttribute(Qt.WA_DeleteOnClose)   # 開くたびに作るので、閉じたら消す（残すと開いた数だけ窓の子に溜まった）
        self.setWindowTitle("衣服の形を作る")
        self.shape = QComboBox()
        for key, label in SHAPE_LABELS:
            self.shape.addItem(label, key)
        # width・height は QWidget のメソッドの名前なので、欄には使わない。隠すと、窓を画面に収める処理
        # （atelier/ui/window_fit.py）が w.width() を呼んで TypeError で落ち、この窓は画面に収まらなかった
        self.width_spin = self._spin(10, 1000, 100)
        self.height_spin = self._spin(10, 1000, 100)
        self.depth_spin = self._spin(1, 500, 20)
        tips = ((self.shape, "形", "押し出す輪郭の形です"),
                (self.width_spin, "幅", f"輪郭の横の長さです（10〜1000）。{SIZE_TIP}"),
                (self.height_spin, "高さ", f"輪郭の縦の長さです（10〜1000）。{SIZE_TIP}"),
                (self.depth_spin, "厚み", f"輪郭を押し出す奥行きです（1〜500）。{SIZE_TIP}"))
        form = QFormLayout()
        for field, label, tip in tips:
            # 説明は見出しに重ねず、ツールチップに出す（見出しと欄のどちらに合わせても出る）
            field.setToolTip(tip)
            form.addRow(label, field)
            form.labelForField(field).setToolTip(tip)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(320, 320)
        self.status = QLabel("")
        # 保存した道は長いことがある。折り返さないと、状態の文字に合わせて窓が横に広がった
        self.status.setWordWrap(True)
        save_obj = QPushButton("OBJで保存…")
        save_obj.setToolTip("形を OBJ のファイルに保存します。多くの 3D のソフトで開けます")
        save_glb = QPushButton("GLBで保存…")
        save_glb.setToolTip("形を GLB（glTF の 1 ファイルの形）に保存します")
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
        for w in (self.width_spin, self.height_spin, self.depth_spin):
            w.valueChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _spin(lo, hi, val):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(val)
        return s

    def points(self) -> list[tuple[float, float]]:
        return preset_points(self.shape.currentData(), self.width_spin.value(), self.height_spin.value())

    def current_mesh(self):
        """今の入力でメッシュ（頂点, 面）を作る。輪郭が不正なら core のエラーをそのまま上げる"""
        return self.core.extruded_mesh(self.points(), float(self.depth_spin.value()))

    def current_obj(self) -> str:
        return self.core.export_obj(self.points(), float(self.depth_spin.value()))

    def current_glb(self) -> bytes:
        return self.core.export_glb(self.points(), float(self.depth_spin.value()))

    def _refresh(self):
        try:
            vertices, faces = self.current_mesh()
        except Exception as e:   # noqa: BLE001  入力の誤りはプレビューの代わりに理由を出す
            self.status.setText(str(e))
            self.preview.setPixmap(QPixmap())
            return
        self.status.setText(f"頂点 {len(vertices)}、面 {len(faces)}")
        self.preview.setPixmap(self._project(vertices, faces))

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
        """作って、保存先を聞いて、書く。書けない所は警告で理由を出し、書けたら書いた所を状態の文字に出す"""
        try:
            data = make()
        except Exception as e:   # noqa: BLE001
            QMessageBox.warning(self, FAILED, str(e))
            return
        path, _ = QFileDialog.getSaveFileName(self, title, str(_save_dir(self.owner) / name), kind)
        if not path:
            return
        try:
            write(Path(path), data)
        except OSError as e:
            # 無いフォルダー・書けないフォルダー・ディスクがいっぱいなど。スロットの外へ出すと crash.log に行くだけで、
            # 画面には何も出ず、押しても何も起きないように見えた
            QMessageBox.warning(self, FAILED, f"{path} に保存できませんでした（{e.strerror or e}）")
            return
        # 押したら答えを返す。何も出さないと、保存できたのか取り消したのか見分けられなかった。
        # 形を変えると _refresh が頂点と面の数に戻すので、変えた形まで保存したようには読めない
        self.status.setText(f"保存しました: {path}")

    def _save_obj(self):
        self._save(self.current_obj, "OBJで保存", "model.obj", "OBJ (*.obj)",
                   lambda p, obj: p.write_text(obj, encoding="utf-8"))

    def _save_glb(self):
        self._save(self.current_glb, "GLBで保存", "model.glb", "GLB (*.glb)",
                   lambda p, glb: p.write_bytes(glb))


def _open_dialog(window) -> None:
    """項目を押したときに窓を開く。核が読めないなどで開けないときは、窓の知らせで理由を出す
    （スロットの外へ出すと crash.log に行くだけで、押しても何も起きないように見えた）"""
    try:
        dialog = MeshDialog(window)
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


class FashionDesignerExtension:
    # FashionDesigner の製品の拡張（服飾）と同じ name。別の name だと、製品を入れた窓に服のメニューが 2 本並んだ。
    # 同じ name なら、同梱のあとに読む置き場・entry points の製品の物に入れ替わる（extensions.register）
    name = "fashion"

    def attach(self, window) -> None:
        menu = QMenu(MENU, window)
        menu.setToolTipsVisible(True)   # 項目の説明はツールチップで出す。QMenu の既定（False）では出なかった
        act = QAction(ITEM, window)
        act.setToolTip("衣服の輪郭の形と厚みから立体メッシュを作り、OBJ / GLB で保存します")
        act.triggered.connect(lambda _=False: _open_dialog(window))
        menu.addAction(act)
        # 拡張のメニューの置き場の「ロゴ・スタンプ」の前に入れる。addMenu ではヘルプの右に付き、
        # 幅の狭い窓ではメニューバーからはみ出して見えなかった
        window.menuBar().insertMenu(window.logo_menu.menuAction(), menu)
        window.fashion_designer_menu = menu   # 窓に参照を持たせる（メニューが消えないように）
        # 自分のモードでだけ出す。どのモードでも出すと、上のメニューが増え続けて幅の狭い窓からはみ出した
        _register_mode()
        window.add_mode(MODE)

    def unload(self) -> None:
        from atelier.app import modes
        modes.unregister(MODE)


EXTENSION = FashionDesignerExtension()
