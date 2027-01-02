"""作画の欄。レイヤー、筆圧つきのペン、消しゴム、ぼかし、スポイト、塗りつぶし、グラデーション、直線・四角・楕円、
移動、四角の選択範囲、元に戻す、拡大・回転を持つ。

描くたびに全部を描き直すと、大きな絵（4096 画素）で線が遅れる。レイヤーごとに絵の部品を持ち、
線を引いた所の四角だけを描き直す。元に戻すは、触ったレイヤーの分だけを覚える。
"""
from __future__ import annotations

import itertools
import math

import weakref
from dataclasses import dataclass, field, fields
from functools import reduce

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtGui import QPolygonF
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView

from atelier.paint import brush as brush_media
from atelier.paint.brush import PRESETS, Brush, Dabs, apply_tooth, pressure_width, stamp
from atelier.paint import hand_ink
from atelier.paint import layer_groups as groups
from atelier.paint import layer_mask
from atelier.paint.group_ops import GroupOps
from atelier.paint.mask_ops import MaskOps

UNDO_BYTES = 1_500_000_000   # 元に戻すに使うメモリの上限（約 1.5GB）
TOOL_NAMES = {"redpen": "赤ペン", "eraser": "消しゴム", "blur": "ぼかし", "fill": "塗りつぶし", "gradient": "グラデーション", "line": "直線",
              "rect": "四角", "ellipse": "楕円", "move": "移動", "select": "四角の選択", "lasso": "投げなわの選択", "polygon": "多角形の選択", "autosel": "自動選択",
              "spray": "スプレー", "smudge": "指先", "text": "文字",
              "polyshape": "多角形", "regpoly": "正多角形"}
COLOR_MODES = ("単色", "虹色", "描く色と背景色を行き来")   # ペンの色の出方（色の欄で選ぶ）
CURSOR_STYLES = ("十字と筆の輪", "点と筆の輪", "筆の輪だけ", "矢印")   # 設定の「カーソル」で選ぶ形
BRUSH_TOOLS = ("pen", "eraser", "blur", "spray", "smudge")                     # なぞって描く道具（筆の輪を出す）
DRAG_TOOLS = ("line", "rect", "ellipse", "regpoly", "gradient", "move", "select", "lasso")   # 押した所から離した所までで決まる道具
SELECT_TOOLS = ("select", "lasso", "polygon", "autosel")   # 範囲を選ぶ道具。レイヤーを変えないので、隠したレイヤーでも使える
# 対称の形。線対称は左右（縦の軸）・上下（横の軸）・上下左右、点対称は軸の中心の周りに半回転して写す
SYMMETRY = {"lr": "左右（縦の軸）", "ud": "上下（横の軸）", "both": "上下左右", "point": "点対称（中心の周り）"}
AXIS_GRIP = 7   # 軸をつかむ丸の半径（画面の画素）
STABILIZER_MAX = 100   # 手ぶれ補正の強さの上限
QUICKSHAPE_MS = 500    # 描いて止めてから形を整えるまでの時間（ミリ秒）
TRAIL_WAIT_MS = 40     # 入力が止まってから、待っていた最後の区切りを描くまでの時間（ミリ秒）
# 筆圧の曲線（読んだ筆圧の何乗を使うか）。1 で読んだまま、1 より小さいと軽い力で太く濃く、大きいと強く押すまで細く薄い。
# 道具の欄で選ぶ。値は作画ソフトの「柔らかい〜硬い」の段に合わせた私の推測（docs/knowledge/paint-quality.md）
PRESSURE_CURVES = (("とても柔らかい", 0.4), ("柔らかい", 0.65), ("普通", 1.0), ("硬い", 1.5), ("とても硬い", 2.2))
# 読んだ筆圧の揺れを均す強さ（新しい値をどれだけ取るか）。安いペンは同じ力でも 1 点ごとに ±0.1 ほど揺れ、線の縁が波打った。
# 1 秒に 100〜200 点届くので、半分ずつ寄せても筆圧の上げ下げの遅れは 1〜2 点（10 ミリ秒ほど）で目に見えない
PRESSURE_SMOOTH = 0.5
STABILIZER_PX = 0.6    # 手ぶれ補正の強さ 1 あたりの、追いつく長さ（画面の画素）


def _color_diff(arr, ref):
    """色（4 つの値）ごとの差のいちばん大きい物。np.abs(arr - ref).max(axis=2) と同じ値を、4 つの面に分けて求める
    （最後の軸でまとめると、1200×1600 で 1 回 60 ミリ秒かかった）"""
    import numpy as np
    out = np.abs(arr[..., 0] - ref[0])
    for i in range(1, arr.shape[-1]):
        np.maximum(out, np.abs(arr[..., i] - ref[i]), out=out)
    return out


def _near_color(arr, ref, tolerance: int):
    return _color_diff(arr, ref) <= tolerance


def _rgba(img: QImage):
    """QImage を、透明度を前掛けしない H×W×4 の uint8 にする"""
    import numpy as np
    img = img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(img.constBits(), np.uint8, img.bytesPerLine() * img.height()).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 4].reshape(img.height(), img.width(), 4).copy()


_LAYER_UID = itertools.count(1)
_SEEN = itertools.count(1)


def seen_mark() -> int:
    """今の時点の印。これより後に利用者が表示を替えたレイヤーは、Layer.seen_at がこれより大きい"""
    return next(_SEEN)


@dataclass
class Layer:
    name: str
    image: QImage
    visible: bool = True
    opacity: float = 1.0
    locked: bool = False   # ロックしたレイヤーには描けない（AI の絵を線で汚さないため）
    redpen: bool = False   # 赤ペンの直しのレイヤー（消したら絵・履歴・ライブラリー・作業の保存に何も残さない）
    path: str = ""         # AI の結果を置いたレイヤーの元の画像ファイル（レイヤーを消したら、そのファイルもごみ箱へ移す）
    tone: dict | None = None   # トーンのレイヤーの模様・配置量・置く場所（atelier/paint/tone_layer.py。変えるまでは None）
    # レイヤーそのものを見分ける番号。元に戻すの控え（share）は同じ番号を持ち、写し（copy）は新しい番号を持つ。
    # 名前で追うと、同じ名前のレイヤーが 2 枚あるときに、元に戻すでピックアップが先頭の同名のレイヤーへ移った（#575）
    uid: int = field(default_factory=lambda: next(_LAYER_UID), compare=False, repr=False)
    group: groups.LayerGroup | None = None   # 入っているグループ（atelier/paint/layer_groups.py）。None はグループの外
    # レイヤーマスク（atelier/paint/layer_mask.py）。隠す量を透明度に持つ絵。None はマスクの無いレイヤー
    mask: QImage | None = None
    mask_on: bool = True   # False は一時的に無効（マスクは残したまま、全部見せる）
    # 元に戻す・やり直すで中身を戻した回数。筆で見せ終えたあとに絵を書く所が、見せている間に戻されたかをこれで見分ける
    put_backs: int = field(default=0, compare=False, repr=False)
    # 加工の結果を見せるために place_result が隠したか（利用者が隠した物と見分ける）。元に戻すの控えにも入れて、並びと一緒に行き来させる。
    # キャンバスの側に番号と戻した回数で控えると、元に戻す・やり直すのあとに合わなくなり、隠れたまま仕上がった（B-710）
    hid_for_result: bool = field(default=False, compare=False, repr=False)
    lines: tuple = field(default=(), compare=False, repr=False)   # Pro のアタリで、このレイヤーに引くと決めた線（pro_atari_lines）
    hand: hand_ink.HandInk | None = field(default=None, compare=False, repr=False)   # 利用者が描き足した画素の覚え（Pro のアタリと、描く前からあったレイヤー）
    seen_at: int = field(default=0, compare=False, repr=False)   # 利用者がレイヤーの欄で表示を最後に替えたときの印（seen_mark と同じ数）
    mend_of: int = field(default=0, compare=False, repr=False)   # Pro の直しのレイヤーが、どの工程のレイヤー（uid）の直しか
    # Pro が付け直した工程の名前（隠した物を描き直した「塗り（前）」）。空は付け直していない。名前と違い、利用者の改名では変わらず、
    # 元に戻す・やり直すで一緒に戻るので、どの工程の物かをこれで見分ける
    stage_key: str = field(default="", compare=False, repr=False)

    def copy(self) -> "Layer":
        return Layer(self.name, self.image.copy(), self.visible, self.opacity, self.locked, self.redpen, self.path,
                     dict(self.tone) if self.tone else None, group=self.group.copy() if self.group else None,
                     mask=self.mask.copy() if self.mask is not None else None, mask_on=self.mask_on)

    def share(self) -> "Layer":
        """元に戻すに積む控え。絵は Qt の暗黙の共有で持ち、どちらかに描いたときに初めて写す（同じ画素を 2 度持たない）。
        深い写しで積むと、レイヤーを 1 枚足すたびに全部の写しが増え、2480x3508 の 10 枚で履歴が 1.4GB になった"""
        return Layer(self.name, QImage(self.image), self.visible, self.opacity, self.locked, self.redpen, self.path,
                     dict(self.tone) if self.tone else None, self.uid,
                     group=self.group.copy() if self.group else None,
                     mask=QImage(self.mask) if self.mask is not None else None, mask_on=self.mask_on,   # 設定も控える（元に戻すで、絵と一緒に模様・配置量も戻る）
                     hid_for_result=self.hid_for_result, lines=self.lines, hand=self.hand, seen_at=self.seen_at, mend_of=self.mend_of, stage_key=self.stage_key)

    def put_back(self, kept: "Layer"):
        """中身を、同じ番号の控え kept の物に戻す。元に戻すで別の物に入れ替えると、レイヤーを実物で見分けている所（Pro の工程の
        レイヤーの覚え、見張り、一時停止の覚え）がそろって見失い、次の工程が白い紙を足して利用者の絵を隠した"""
        n = self.put_backs + 1
        for f in fields(self):
            setattr(self, f.name, getattr(kept, f.name))
        self.put_backs = n


_PRELOADED: dict[str, tuple[int, QImage]] = {}


def preload(path) -> bool:
    """絵を裏の糸で先に読んでおく（PNG を戻すのに 832×1216 で 25〜50 ミリ秒かかり、置くたびに画面が止まった）。
    次に同じ絵を _load で読むときに使う。ファイルが替わっていれば使わない。
    読めたかを返す。絵を開く前に、今の絵を置き換えてよいかを 1 回の読み込みで決めるため（2 度読まない）"""
    import os
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return False
    img = QImage(str(path))
    if img.isNull():
        return False
    _PRELOADED[str(path)] = (stamp, img.convertToFormat(QImage.Format_ARGB32_Premultiplied))
    while len(_PRELOADED) > 4:   # 置かれなかった絵で覚えが膨らまないように、古い物から捨てる
        _PRELOADED.pop(next(iter(_PRELOADED)))
    return True


def _load(path: str) -> QImage:
    """絵を読む。読めない絵で置き換えると 0×0 のキャンバスになり、何も出なくなったので先に止める"""
    import os
    got = _PRELOADED.pop(str(path), None)
    if got is not None:
        try:
            if os.stat(path).st_mtime_ns == got[0]:
                return got[1]
        except OSError:
            pass
    img = QImage(str(path))
    if img.isNull():
        raise ValueError(f"絵を読めません: {path}")
    return img.convertToFormat(QImage.Format_ARGB32_Premultiplied)


def blank(w: int, h: int, color: QColor | None = None) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(color or QColor(0, 0, 0, 0))
    return img


class LayerItem(QGraphicsItem):
    """1 枚のレイヤーを、頼まれた四角だけ描く"""

    def __init__(self, layer: Layer):
        super().__init__()
        self.layer = layer
        self.buffer: QImage | None = None   # 描いている途中の線（手を離すとレイヤーへ重ねる）
        self.buffer_opacity = 1.0
        self.buffer_blend = "normal"         # 描いている途中の線の重ね方（ブラシの blend。手を離したときと同じ式で見せる）
        self.buffer_mask = False             # 描いている途中の線がマスクへ入る（絵ではなく、隠す量として見せる）
        # 大きさは作ったときに覚える。layer.image を差し替えて大きさが変わったまま場面から外すと、
        # 場面の索引が古い四角で項目を探せず、消したあとの描き直しで落ちた（レイヤーを消すとクラッシュ）
        self._rect = QRectF(0, 0, layer.image.width(), layer.image.height())
        self.front = False   # ピックアップ（最前面に重ねて見せる）の間だけ True。隠したレイヤーでも見せる（確かめるための表示）

    def sync(self):
        """layer.image の大きさが変わったら、場面に知らせてから四角を直す"""
        r = QRectF(0, 0, self.layer.image.width(), self.layer.image.height())
        if r != self._rect:
            self.prepareGeometryChange()
            self._rect = r
        self.update()

    def boundingRect(self) -> QRectF:
        return self._rect

    def paint(self, p: QPainter, option, widget=None):
        if not groups.shown(self.layer) and not self.front:
            return
        r = option.exposedRect.toAlignedRect().intersected(self.layer.image.rect())
        p.setOpacity(groups.alpha(self.layer))
        if self.layer.mask is not None:
            # マスクのあるレイヤーは、隠した所を削ってから重ねる（書き出し・合成の Canvas.flatten と同じ計算）
            part = layer_mask.compose(self.layer, r, self.buffer, self.buffer_opacity, self.buffer_blend, self.buffer_mask)
            if part is not None:
                p.drawImage(r.topLeft(), part)
                return
            if self.buffer_mask:   # マスクを無効にしたままマスクに描いている。絵は全部見せ、線は絵に出さない
                p.drawImage(r.topLeft(), self.layer.image, r)
                return
        if self.buffer is not None and self.buffer_blend != "normal":
            # 掛け算の線は、このレイヤーの絵とだけ掛ける（下のレイヤーまで掛けると、手を離したときと色が変わった）
            p.drawImage(r.topLeft(), with_buffer(self.layer.image, self.buffer, r, self.buffer_opacity, self.buffer_blend))
            return
        p.drawImage(r.topLeft(), self.layer.image, r)
        if self.buffer is not None:
            p.setOpacity(groups.alpha(self.layer) * self.buffer_opacity)
            p.drawImage(r.topLeft(), self.buffer, r)


# erase は練り消し: 線の濃さの割合だけレイヤーの濃さを持ち上げる（1 本の中は wash で濃い方を取るので、1 回で消えきらない）
BLEND_MODES = {"normal": QPainter.CompositionMode_SourceOver, "multiply": QPainter.CompositionMode_Multiply,
               "erase": QPainter.CompositionMode_DestinationOut}


def with_buffer(image: QImage, buffer: QImage, r: QRect, opacity: float, blend: str) -> QImage:
    """レイヤーの絵 image の四角 r に、描いている途中の線 buffer を blend の式で重ねた絵（r の大きさ）"""
    out = image.copy(r)
    p = QPainter(out)
    p.setCompositionMode(BLEND_MODES.get(blend, QPainter.CompositionMode_SourceOver))
    p.setOpacity(opacity)
    p.drawImage(0, 0, buffer, r.x(), r.y(), r.width(), r.height())
    p.end()
    return out


def _plain(img: QImage) -> bool:
    """絵が無い（空か、1 色の紙だけ）か"""
    if img.isNull():
        return True
    one = img.copy()
    one.fill(img.pixelColor(0, 0))
    return one == img


class Canvas(MaskOps, GroupOps, QGraphicsView):
    changed = Signal()          # レイヤーの並びや中身が変わった（レイヤーの欄を描き直す）
    document_leaving = Signal()   # 元の絵に結び付いた一時操作を、入れ替え前に片付ける
    document_epoch = 0
    document_reset = Signal()   # 別の絵に替えるので、前の絵の一時表示を外す
    replay_finished = Signal()  # 描画結果を見せる筆が止まった
    replay_frame_changed = Signal()  # 筆の表示だけが進んだ（レイヤー欄・保存には通知しない）
    color_picked = Signal(QColor)
    zoomed = Signal(float)
    brush_changed = Signal(int)
    history_changed = Signal()  # 元に戻すの積み重ねが変わった（操作の履歴の欄を描き直す）
    refused = Signal(str)       # 描けなかった理由（隠した・ロックしたレイヤー）。黙って描けないと壊れて見えた
    text_wanted = Signal(QPointF)  # 文字の道具で押した。窓が文字を聞いて place_text で置く
    moved = Signal(int, int)    # カーソルのキャンバス上の位置（下の帯の座標に出す）
    used_color = Signal()       # 描く色で描き始めた（最近使った色に足す）
    marked = Signal()           # 赤ペンで印を付けた（AI の欄を「直す」にする）
    note_wanted = Signal(int)   # 赤ペンの印に、絵の上で指示を書く（印の番号、1 から）
    layer_deleted = Signal(str)   # AI の結果のレイヤーを消した（元の画像ファイルの置き場）。窓がごみ箱へ移す
    autosel_wanted = Signal(object, object, str)   # 自動選択を頼む（押した所か None、囲んだ四角か None、"select" か "redpen"）
    menu_wanted = Signal(QPoint)  # 右クリック（動かさずに離した）。画面の位置で右クリックのメニューを出す
    stroke_done = Signal()        # 線・塗り・レイヤーが 1 回変わった（タイムラプスの写しを撮る）
    shaped = Signal(str)          # 描いて止めた線を形に整えた（整えた形の名前。下の帯に出す）
    view_changed = Signal()       # 表示の回転・左右反転・グリッドが変わった（つまみと印を合わせる）
    drawing_changed = Signal()    # いま描いているレイヤー（drawing_index）が替わった。レイヤーの欄の鉛筆の印と光る縁を移す

    def drawBackground(self, painter, rect):
        """絵の周りはテーマの模様。画面に貼り付けて描く（拡大や移動で模様が流れない）"""
        if self.backdrop is None:
            return super().drawBackground(painter, rect)
        painter.save()
        painter.resetTransform()
        self.backdrop(painter, self.viewport().rect())
        painter.restore()
        self._draw_checker(painter)

    def _draw_checker(self, painter):
        """紙の下に市松模様を敷く。透明の所が模様で見え、透過した絵が透過できたと一目で分かる。
        前は紙の下が絵の周りと同じ暗い模様で、背景のレイヤーを隠しても透明かどうかが見分けにくかった"""
        from PySide6.QtGui import QBrush, QPixmap
        tile = getattr(self, "_checker_tile", None)
        if tile is None:
            tile = QPixmap(16, 16)
            tile.fill(QColor("#ffffff"))
            q = QPainter(tile)
            q.fillRect(0, 0, 8, 8, QColor("#d6d6d6"))
            q.fillRect(8, 8, 8, 8, QColor("#d6d6d6"))
            q.end()
            self._checker_tile = tile
        painter.fillRect(self.sceneRect(), QBrush(tile))

    def update_margins(self):
        """紙の外だけを描き直す。動く模様のために、毎回紙の中（レイヤー）まで描き直さない"""
        from PySide6.QtGui import QRegion
        page = self.mapFromScene(self.sceneRect()).boundingRect()
        self.viewport().update(QRegion(self.viewport().rect()).subtracted(QRegion(page)))

    # 全体表示のままか。初めは全体表示にし、窓の大きさが変わっても絵の全体が収まるように合わせ直す。
    # 利用者が自分で拡大・縮小したら外し、窓の大きさが変わっても勝手に全体へ戻さない
    auto_fit = True

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#0e0f11"))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.layers: list[Layer] = []
        self.backdrop = None          # 絵の周りの模様を描く関数 (painter, 画面の四角)。None なら無地
        self.items: list[LayerItem] = []
        # ピックアップしたレイヤー（1 枚だけ）。並びは変えず、画面の重ね順（z）だけを一番上にする。
        # 並びを動かすと、保存・書き出し・合成・元に戻すの履歴まで変わるので、見え方だけを変える
        self.front_layer: Layer | None = None
        self.current = 0
        self.tool = "pen"
        self.color = QColor("#000000")
        self.bg_color = QColor("#ffffff")   # 背景色（X で描く色と入れ替える）
        self.selection: QRect | None = None   # 選択範囲の外の四角。あれば描く・消す・塗るはこの中だけに効く
        self.selection_shape: QPainterPath | None = None   # 投げなわ・多角形で選んだ形。None なら四角そのもの
        self.poly_points: list[QPointF] = []   # 投げなわ・多角形の選択で、置きかけの角
        self.drag_start: QPointF | None = None
        self.fill_shapes = False   # 四角と楕円を塗りつぶすか（線だけか）
        self.size = 6
        self.brush_opacity = 1.0
        # 穂先の画像ごと写す（to_dict から作り直すと穂先が落ち、ペンキ・スプレー・ドライブラシが丸い点になっていた）
        self.brushes = {b.name: b.copy() for b in PRESETS}
        self.brush = self.brushes["ペン"]
        self.dabs = Dabs()
        self.buffer: QImage | None = None
        self._media: Brush | None = None     # 今の線の画材（ペンの道具で描いている線だけ。スプレーやぼかしの道具は None）
        self._wash: QImage | None = None     # wash のブラシが区切りごとの点を描く下書き（線用の下書きと同じ大きさ。使い回す）
        self._load_color: QColor | None = None   # 塗り込みの筆が今持っている色
        self._buffer_rect: QRectF | None = None   # 線の下書きに描いた四角。None は分からない（全面を重ねる）
        self._touched: set | None = None   # 今の線が触れた升（TOUCH_TILE 画素ごとの列と行）。描き足しの覚えはここだけを比べる。None は分からない
        self._spare: QImage | None = None         # 使い終えて消してある下書き（次の線で使い回す）
        self.carry = 0.0
        # 今の絵の作業を残す置き場の鍵（絵の道。窓が決める。絵ごとの作業に残さない絵は None）。並びの丸ごとの 1 手に一緒に積み、
        # 元に戻す・やり直すで絵の境目をまたいだら、戻った絵の鍵に戻す（_work_back）。窓が別に持つと、元に戻すで前の絵へ戻っても鍵が開いた絵のまま残り、
        # 絵を替える・閉じるときの保存が前の絵を開いた絵の作業に書いて、残っていた作業を上書きした。
        # 鍵には絵を置いた回の番号を添える（work_key の setter）。その絵をあとで置き直して作業が先へ進んでいれば、前の回の状態に戻っても鍵は戻さない
        self._work_key: str | None = None
        self._work_turn = 0                       # 今の鍵の絵を置いた回の番号（鍵が無ければ 0）
        self._work_turns = 0                      # これまでに振った回の番号の数
        self._work_newest: dict[str, int] = {}    # 絵ごとの、一番新しく置いた回の番号
        self.undo_stack: list[tuple] = []
        self._layer_bodies = weakref.WeakValueDictionary()   # レイヤーの番号 → 実物。消した・結合したレイヤーを元に戻すで戻すとき、同じ実物に戻す
        self.undo_names: list[str] = []
        self.redo_names: list[str] = []
        self.redo_stack: list[tuple] = []
        # 窓の保存先（作業ファイル・開いた画像の道）を読む関数と戻す関数の組。窓が渡す（無いときは保存先を積まない）。
        # 絵が丸ごと替わる 1 手（snapshot_all の whole）に保存先も積み、元に戻すで前の絵に戻ったら保存先も前の物に戻す。
        # 戻さないと保存先が開いた作業ファイルのまま残り、続けて保存すると、開いた作業ファイルを前の絵で確かめも無く上書きした
        self.file_state = None
        self.last: QPointF | None = None
        self.pressure = 1.0
        self._stroke_pressure: float | None = None   # 線の中で、前の区切りの終わりの筆圧（区切りの中でなめらかに変える）
        self._trail: list[tuple] = []     # 曲線でつなぐために覚える、直前の入力の点と筆圧（多くて 2 つ）
        self._trail_tan = None            # まだ描いていない区切りの、始めの点での線の向き
        self.angle = 0.0
        self.stabilizer = 0           # 手ぶれ補正（0 で無し、大きいほど線が遅れてなめらかになる）
        self.steady: QPointF | None = None
        self.pressure_curve = 1.0     # 筆圧の曲線（PRESSURE_CURVES の値）。ペンタブレットの筆圧にだけ掛ける
        self.mouse_taper = True       # マウスで引いた線にも、入りのある筆（Gペン・筆ペン）なら抜きを付ける
        self._pen_input = False       # 今の線をペンタブレットで描いているか（マウスなら False）
        self._tail: list | None = None   # 今の線の区切りの控え（抜きを付けるとき、離したあとに終わりを描き直す）
        self.symmetry = ""            # 対称の形（SYMMETRY の鍵）。"" は切る。描いた線・図形を軸の反対側にも描く
        self.sym_center: QPointF | None = None   # 対称の軸の中心（絵の座標）。None は絵の真ん中
        self._axis_drag = False
        self._over_axis = False
        # 描く補助（atelier/paint/drawing_assist.py）。Shift の角度の固定、正多角形の辺の数、定規、形の補正
        self.shift = False            # Shift を押しているか（直線は 15 度ごと、四角は正方形、楕円は正円）
        self.poly_sides = 6           # 正多角形の辺の数
        self.shape_points: list[QPointF] = []   # 多角形の道具で置きかけの角
        self.ruler = ""               # 定規の形（assist.RULERS の鍵）。"" は切る
        self.ruler_pts: list[QPointF] = []      # 定規の点（同心円・放射の中心、消失点、平行線の向きの 2 点）
        self.ruler_dir = None         # パース 2 点で、この線に決めた向き
        self._ruler_drag = -1
        self.stroke_start: QPointF | None = None
        self.quickshape = False       # 描いて止めると形を整える
        self.qs_points: list[tuple] = []
        self.qs_shape = None          # 整えた形（整える前の線は qs_raw）
        self.qs_raw: QImage | None = None
        self.color_mode = COLOR_MODES[0]
        self.stroke_len = 0.0         # 線の始めからの長さ（虹色の色相を進める）
        self.held: str | None = None   # Space や Alt を押している間だけ持ち替える前の道具
        # 筆の輪。白だけだと白い紙の上で見えなかったので、黒い輪の内側に白い輪を重ねる
        self.cursor_ring = QGraphicsEllipseItem()
        self.cursor_ring.setPen(QPen(QColor(0, 0, 0, 200), 0))
        self.cursor_ring.setZValue(1e9)
        self.scene().addItem(self.cursor_ring)
        self.cursor_ring_in = QGraphicsEllipseItem(self.cursor_ring)
        self.cursor_ring_in.setPen(QPen(QColor(255, 255, 255, 220), 0))
        self.cursor_style = CURSOR_STYLES[0]
        self.sel_item = QGraphicsRectItem()
        pen = QPen(QColor("#ff7a1a"), 0, Qt.DashLine)
        self.sel_item.setPen(pen)
        self.sel_item.setBrush(QColor(255, 122, 26, 18))
        self.sel_item.setZValue(1e9 - 1)
        self.sel_item.setVisible(False)
        self.scene().addItem(self.sel_item)
        self.sel_path_item = QGraphicsPathItem()   # 投げなわ・多角形の形（四角の枠と同じ色）
        self.sel_path_item.setPen(pen)
        self.sel_path_item.setBrush(QColor(255, 122, 26, 18))
        self.sel_path_item.setZValue(1e9 - 1)
        self.sel_path_item.setVisible(False)
        self.scene().addItem(self.sel_path_item)
        self.mirror_item = QGraphicsPathItem()   # 対称の軸（左右は縦の線、上下は横の線、点対称は十字）
        self.mirror_item.setPen(QPen(QColor(61, 123, 255, 200), 0, Qt.DashLine))
        self.mirror_item.setZValue(1e9 - 2)
        self.mirror_item.setVisible(False)
        self.scene().addItem(self.mirror_item)
        # 軸をつかむ丸。拡大しても同じ大きさで見えるよう、表示の拡大を受けない
        self.axis_handle = QGraphicsEllipseItem(-AXIS_GRIP, -AXIS_GRIP, 2 * AXIS_GRIP, 2 * AXIS_GRIP)
        self.axis_handle.setPen(QPen(QColor("white"), 1.5))
        self.axis_handle.setBrush(QColor(61, 123, 255, 220))
        self.axis_handle.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.axis_handle.setZValue(1e9 - 2)
        self.axis_handle.setVisible(False)
        self.axis_handle.setToolTip("ドラッグで対称の軸を動かします")
        self.scene().addItem(self.axis_handle)
        self.ruler_handles: list[QGraphicsEllipseItem] = []
        for _i in range(2):   # 定規の点をつかむ丸（対称の軸の丸と見分けるよう緑にする）
            hd = QGraphicsEllipseItem(-AXIS_GRIP, -AXIS_GRIP, 2 * AXIS_GRIP, 2 * AXIS_GRIP)
            hd.setPen(QPen(QColor("white"), 1.5))
            hd.setBrush(QColor(34, 170, 90, 220))
            hd.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            hd.setZValue(1e9 - 2)
            hd.setVisible(False)
            hd.setToolTip("ドラッグで定規の中心・消失点を動かします")
            self.scene().addItem(hd)
            self.ruler_handles.append(hd)
        from atelier.paint.redpen import RedPen
        self.redpen = RedPen()   # 赤ペン先生の印。レイヤーとは別に持ち、保存する絵にも AI に渡す絵にも入れない
        self.scene().addItem(self.redpen)
        self.redpen_shape = "free"   # 赤ペンの印の取り方（free・ellipse・rect・auto）
        self._shape_from: QPointF | None = None   # 丸・四角・自動選択を引き始めた所
        self.set_tool("pen")
        # 右ボタンでつかんで動かす。押して動かさずに離したら右クリックのメニュー
        self.pan_from: QPoint | None = None
        self.panned = False
        # 止まって少したったらカーソルを隠す（絵を見るときに邪魔にならない）。動かすとすぐ出る
        from PySide6.QtCore import QTimer
        self.hide_cursor_after = 1500
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.timeout.connect(self._hide_cursor)
        self.qs_timer = QTimer(self)
        self.qs_timer.setSingleShot(True)
        self.qs_timer.timeout.connect(self.quick_shape)
        # 曲線でつなぐために最後の 1 区切りは次の点を待って描く。手を止めたら待たずに描く（線がカーソルに届かないまま残さない）
        self._trail_timer = QTimer(self)
        self._trail_timer.setSingleShot(True)
        self._trail_timer.timeout.connect(self._trail_pause)

    def _hide_cursor(self):
        if self.last is None and self.drag_start is None and self.pan_from is None and self.underMouse():
            self.viewport().setCursor(Qt.BlankCursor)
            self.cursor_ring.setVisible(False)

    def _wake_cursor(self):
        if self.viewport().cursor().shape() == Qt.BlankCursor and not (self.tool in BRUSH_TOOLS and self.cursor_style == "筆の輪だけ"):
            self._apply_cursor()
        elif self.tool in BRUSH_TOOLS and not self.cursor_ring.isVisible():
            self.cursor_ring.setVisible(True)
        if self.hide_cursor_after > 0:
            self.idle.start(self.hide_cursor_after)

    # ---- 書類 ----
    def _leave_document(self):
        self.document_epoch += 1
        self._drop_pending()
        self.document_leaving.emit()

    def _drop_pending(self):
        """絵を替えるときに、置きかけの多角形（図形と選択）をやめる。残すと、Enter だけで前の絵の図形が新しい絵に描かれた（#628）"""
        if self.shape_points or self.poly_points:
            self.shape_points = []
            self.set_selection(self.selection, self.selection_shape)   # 置きかけの選択もやめ、線の見せ方を今の選択に戻す

    def size_px(self) -> tuple[int, int]:
        return (self.layers[0].image.width(), self.layers[0].image.height()) if self.layers else (0, 0)

    def new_canvas(self, w: int = 1200, h: int = 1600):
        self._reset([Layer("背景", blank(w, h, QColor("white"))), Layer("レイヤー 1", blank(w, h))], 1)

    def show_image(self, path: str):
        """絵を開く。絵を下に置き、その上に描くための空のレイヤーを足す。
        読めない絵（壊れた・Qt の読み込みの上限を超える）は _load が止める。前は確かめずに 0×0 のキャンバスにし、
        元に戻すの履歴も消していたので、前の絵に戻れなかった。
        前の絵は 1 手として積み、「元に戻す」で戻せる（新しいキャンバス・replace_with_image と同じ）。
        前は元に戻すの記録ごと消していたので、開くだけで保存していない絵が確かめも無く捨てられ、戻せなかった"""
        img = _load(path)
        keep = bool(self.layers)
        if keep:
            # 絵が丸ごと替わるので赤ペンの印と保存先も積む（whole）。積まないと、元に戻すで前の絵へ戻っても印が戻らず
            # （大きさが違えば rebuild も消す）、保存先も開いた画像のまま残った
            self.snapshot_all(whole=True)
        self._reset([Layer("絵", img), Layer("レイヤー 1", blank(img.width(), img.height()))], 1, keep_undo=keep)

    def replace_with_image(self, path: str, name: str = "AI の絵"):
        """AI が新しく描いた絵に、キャンバスを置き換える。一番下に透明の「レイヤー 1」、その上に AI の絵を置く。
        足したレイヤーは選んだ AI の絵の上に入る（下から 土台・AI の絵・足したレイヤー、赤ペンはいつも一番上）。
        前の絵の上に重ねると、大きさの違う絵が重なって見分けられなかった。前の状態は「元に戻す」で戻せる"""
        img = _load(path)
        if not self.layers:
            self._reset([Layer("レイヤー 1", blank(img.width(), img.height())), Layer(name, img)], 1)
            return
        # 消す前の印と保存先も積む（show_image と同じ）。積まないと、元に戻すで前の絵へ戻っても印が戻らず、
        # 戻った絵から別の絵へ移ると、その絵の作業の印を空で上書きした
        self.snapshot_all(whole=True)
        self._clear_marks()   # 前の絵の赤ペンの枠を新しい絵の上に残さない
        self.layers = [Layer("レイヤー 1", blank(img.width(), img.height())), Layer(name, img)]
        self.current = 1
        self.set_selection(None)
        self.rebuild()
        self.fit()

    def place_result(self, path: str, name: str, replace: bool = False, hide_below: bool = False, whole: bool = False):
        """AI が描いた・直した・加工した結果を、一番上の新しいレイヤーに置いて選ぶ（CLAUDE.md の「ユーザーの決めたこと」:
        一番上の新しいレイヤーに置いて選んだ状態にする。気づけるように）。0.1.205（062360a）で AI が根拠なく
        「選択を動かさない」に変えていたのを戻した。AI の道具が工程のレイヤーに描いている途中は、選択を動かさない（_paint_index）。
        前は結果を一番下に入れて空のレイヤーを上に選んでいたため、結果が出たことに気づけなかった。
        replace は新しく描いた絵・大きさの変わる結果（拡大・広げる）で、キャンバスを結果 1 枚に置き換える
        （大きさの違う前の絵とは重ねられない）。どちらも前の状態は「元に戻す」で戻せる。
        置き換えるときは、赤ペンの印と窓の保存先も 1 手に積む（元に戻すで印と保存先も戻る）。whole は置き換えでない結果でも積ませる"""
        img = _load(path)
        if not self.layers:
            self._reset([Layer("レイヤー 1", blank(img.width(), img.height())), Layer(name, img)], 1)
            return
        resized = (img.width(), img.height()) != self.size_px()
        if not replace and resized:
            return self.add_image_layer(path, name)   # 大きさだけ違う結果は、キャンバスに合わせて一番上に重ねる
        # 置き換えるときは印を消すので、印と保存先も積む（replace_with_image と同じ）。呼び手が whole を付けたときも積む
        self.snapshot_all(whole=whole or replace)
        if replace:   # 一番下は透明の土台、その上に結果（replace_with_image と同じ並び）
            self._clear_marks()
            self.layers = [Layer("レイヤー 1", blank(img.width(), img.height())), Layer(name, img)]
        else:
            if hide_below:   # 透過の結果: 下の絵を隠して透明の所を見せる（消さない。目の印で戻せ、元に戻すでも戻る）
                for layer in self.layers:
                    if layer.visible:
                        layer.hid_for_result = True
                    layer.visible = False
            self.layers.append(Layer(name, img, path=str(path)))
        self.current = len(self.layers) - 1   # 置いた結果（一番上）を選ぶ
        if replace:
            self.set_selection(None)
        self.rebuild()
        if replace and resized:
            self.fit()

    def add_image_layer(self, path: str, name: str = "絵"):
        img = _load(path)
        if not self.layers:
            self._reset([Layer(name, img)], 0)
            return
        w, h = self.size_px()
        self.snapshot_all()
        layer = blank(w, h)
        p = QPainter(layer)
        p.drawImage(0, 0, img.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        p.end()
        # 一番上に重ねて選ぶ。選んでいたレイヤーの真上に差し込むと、利用者の線の下に入ったり、次の線が AI の絵に描かれたりした
        self.layers.append(Layer(name, layer))
        self.current = len(self.layers) - 1
        self.rebuild()

    def _clear_marks(self):
        """絵を替えたら赤ペンの印（枠・番号・指示）と、やり直すの控えを消す。前の絵の印が新しい絵の上に残っていた"""
        self._drop_pending()   # 元に戻すの 1 手を積み直さずに絵を替える回（Plus の描き終わりの置き換え）は、_leave_document を通らない
        if hasattr(self, "redpen"):
            self.redpen.undone.clear()
            self.redpen.ops.clear()   # 前の絵で消した印を、新しい絵で元に戻さない
            if self.redpen.marks or self.redpen.preview is not None:
                self.redpen.clear()

    def add_phase_layers(self, items: list[tuple[str, str]]):
        """工程ごとの途中の絵を、一番下に隠したレイヤーとして足す（目の印で出して見比べる）。描いた絵と選んだレイヤーはそのまま。
        工程のレイヤーは 1 回の描画ごとの物。前の回の分は置き換える（積まない）。
        前は違う絵を描くたびに前の回の工程レイヤーが残り続け、直しのゴミごと
        レイヤーに溜まっていった（利用者の指摘、2026-11-27）"""
        if not self.layers:
            return
        # 一番下に差し込み、前の回の分を抜くと、上のレイヤーの番号がずれる。元に戻すの記録（("one", 番号, 絵, 描き足しの覚え)）は番号で持つので、
        # 記録を積まずにずらすと、元に戻すで並びの外を読んで落ちるか、隠した工程の絵へ前の絵を書き戻していた。
        # 並びを変えるほかの操作と同じく、変える前の並びを積む。積まないのは、番号で今の並びを指す記録が無いとき
        # （いちばん新しい記録が並びの丸ごとで、やり直すも無い。描いた絵や描いている絵を置いた直後がこれに当たる）だけ。
        # そのときにも積むと、描いた絵を元に戻すのに、隠したレイヤーだけが消える見えない 1 手が増える
        if (self.undo_stack and self.undo_stack[-1][0] != "all") or self.redo_stack:
            self.snapshot_all()
        cur_layer = self.layers[self.current] if 0 <= self.current < len(self.layers) else None
        old = getattr(self, "_phase_layers", [])
        rest = [l for l in self.layers if not any(l is x for x in old)]   # 実物で見分ける（同じ名前・同じ絵のレイヤーと取り違えない）
        # 利用者が前の回の絵を見える形にしていて、外すと見えている絵が無くなる（残るのは空か 1 色の紙だけ）なら、それが利用者の絵。
        # 外すと絵が消え、隠れた新しい絵に替わる。レイヤーがそれしか無いときは、大きさまで 0×0 になる（B-740）
        shown = [l for l in self.layers if any(l is x for x in old) and groups.shown(l)]
        below = self.flatten(without=old) if shown else None
        if below is not None and _plain(below) and self.flatten() != below:
            rest = [l for l in self.layers if any(l is x for x in rest) or any(l is x for x in shown)]
        if rest:
            self.layers[:] = rest
        w, h = self.size_px()
        added = []
        for name, path in items:
            layer = blank(w, h)
            p = QPainter(layer)
            p.drawImage(0, 0, _load(path).scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            p.end()
            added.append(Layer(name, layer, False))
        self.layers[:0] = added
        self._phase_layers = added
        self.current = next((idx for idx, l in enumerate(self.layers) if l is cur_layer), len(self.layers) - 1)
        self.rebuild()

    def _reset(self, layers: list[Layer], current: int, keep_undo: bool = False):
        """絵を替える。keep_undo なら元に戻すの記録を残す（呼び手が前の絵を先に積んでおく）"""
        if not keep_undo:
            self._leave_document()
        self.document_reset.emit()
        self._layer_bodies.clear()   # 前の絵のレイヤーの実物は、窓がその絵の覚えに持つ。この絵の元に戻すで書き換えない
        self.layers, self.current = layers, current
        self.front_layer = None   # 絵を替えたら、前の絵のピックアップは外す
        self._spare = None
        self._phase_layers = []   # 絵を替えたら、前の絵の工程レイヤーの記録も外す（実物は積み重ねごと替わっている）
        self.sym_center = None   # 新しい絵では軸を真ん中に戻す
        self._clear_marks()
        self.set_selection(None)
        if not keep_undo:
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.undo_names.clear()
            self.redo_names.clear()
        self.history_changed.emit()
        self.rebuild()
        w, h = self.size_px()
        self.scene().setSceneRect(QRectF(0, 0, w, h))
        self.redpen.set_size(w, h)
        self.fit()

    def merge_visible(self, name: str = "結合した絵"):
        """見えているレイヤーを 1 枚に結合する（隠したレイヤーは捨てる）。元に戻すで戻せる"""
        if not isinstance(name, str):
            name = "結合した絵"   # メニューからは triggered の真偽が来る。前はそれを名前にして、レイヤーの欄が描けずに落ちた
        if not self.layers:
            return
        img = self.flatten()
        self.snapshot_all()
        self.layers = [Layer(name, img)]
        self.current = 0
        self.rebuild()
        self.changed.emit()

    def merge_down(self):
        """選んでいるレイヤーを下のレイヤーに結合する。元に戻すで戻せる"""
        i = self.current
        if i <= 0 or i >= len(self.layers):
            return
        upper, lower = self.layers[i], self.layers[i - 1]
        # 隠した・ロックしたレイヤーへ結合すると、見えている線が消えたり、ロックした絵が変わったりした。
        # 隠した上のレイヤーを結合すると、その絵が黙って捨てられた。どれも結合せずに理由を出す
        for layer, where in ((upper, "選んでいるレイヤー"), (lower, "下のレイヤー")):
            if not groups.shown(layer) or groups.held(layer):
                self.refused.emit(f"{where}「{layer.name}」を{'隠して' if not groups.shown(layer) else 'ロックして'}いるので結合できません")
                return False
        self.snapshot_all()
        # マスクは結合する前に画素へ焼き込む（隠していた所を結合した絵に出さない。作画ソフトの結合と同じ見え方）
        def bake(layer):
            if layer.mask is not None:
                hand_ink.reshape(layer, lambda image: layer_mask.baked(Layer("", image, mask=layer.mask, mask_on=layer.mask_on)))
                layer.mask, layer.mask_on = None, True
        upper = upper.share()   # 元に戻すに積んだ控えと、消すレイヤーの絵は書き換えない
        bake(lower)
        bake(upper)
        # 下の濃さが 100% でないとき、結合した絵の全体に下の濃さが掛かり、上の線まで薄くなった（#504）。
        # 下の濃さを画素に焼き込んでから上を重ね、結合したレイヤーは 100% にする（見えている重なりを変えない）
        low_opacity, w, h = lower.opacity, lower.image.width(), lower.image.height()

        def lay(low, up):
            if low is None or low_opacity < 1.0:
                img = blank(w, h)
                p = QPainter(img)
                if low is not None:
                    p.setOpacity(low_opacity)
                    p.drawImage(0, 0, low)
            else:
                img = QImage(low)
                p = QPainter(img)
            if upper.visible and up is not None:
                # 結合したレイヤーには下のグループの不透明度が掛かるので、上は見えていた濃さをその値で割って重ねる（見え方を変えない）
                under = lower.group.opacity if lower.group is not None else 1.0
                p.setOpacity(min(1.0, groups.alpha(upper) / under) if under > 0 else upper.opacity)
                p.drawImage(0, 0, up)
            p.end()
            return img
        hand_ink.joined(lower, upper, lay(lower.image, upper.image), lay)
        lower.opacity = 1.0
        del self.layers[i]
        self.current = i - 1
        self.rebuild()
        self.changed.emit()
        return True

    # ---- レイヤーのコピー・切り取り・貼り付け・複製（普通の作画ソフトと同じ働き。どれも元に戻すで戻せる） ----
    def editable(self, i: int | None = None) -> bool:
        """レイヤー i（既定は選んでいるレイヤー）の絵を変えてよいか。隠した・ロックしたレイヤーは変えずに理由を出す
        （前は「選択範囲の中を消す」「切り取り」「塗る」がロックしたレイヤーの絵を消していた）"""
        if not self.layers:
            return False
        layer = self.layers[self.current if i is None else i]
        if groups.held(layer) or not groups.shown(layer):
            # グループを隠した・ロックしたときも、中のレイヤーには描かない（グループの値は合成のときに掛かる）
            where = f"グループ「{layer.group.name}」" if layer.group is not None and (layer.group.locked or not layer.group.visible) \
                else f"「{layer.name}」"
            self.refused.emit(f"{where}は{'ロックして' if groups.held(layer) else '隠して'}いるので変えられません。"
                              "レイヤーの欄で出すか、ロックを外してください")
            return False
        return True

    def _insert_above(self, layer: Layer):
        if self.layers and 0 <= self.current < len(self.layers):
            layer.group = self.layers[self.current].group   # グループの中で足したレイヤーは、同じグループに入れる
        self.layers.insert(self.current + 1, layer)
        self.current += 1
        self.rebuild()
        self.changed.emit()

    def duplicate_layer(self) -> bool:
        """選んでいるレイヤーを、すぐ上に同じ絵・濃さで複製して選ぶ"""
        if not self.layers:
            return False
        src = self.layers[self.current]
        self.snapshot_all()
        dup = src.copy()
        dup.name, dup.locked = f"{src.name} のコピー", False
        self._insert_above(dup)
        return True

    copied_layer: Layer | None = None

    def copy_layer(self) -> Layer | None:
        """選んでいるレイヤーを、名前・濃さごと覚える（貼るのは paste_layer）"""
        if not self.layers:
            return None
        self.copied_layer = self.layers[self.current].copy()
        return self.copied_layer

    def cut_layer(self) -> Layer | None:
        """選んでいるレイヤーを覚えてから消す。ロックしたレイヤーは切り取らない"""
        if not self.layers:
            return None
        if self.layers[self.current].locked:
            self.refused.emit(f"「{self.layers[self.current].name}」はロックしているので切り取れません")
            return None
        layer = self.copy_layer()
        self.delete_layer(keep_file=True)   # 切り取りは貼り付けで使うので、元のファイルは残す
        self.changed.emit()
        return layer

    def paste_layer(self) -> bool:
        """覚えたレイヤーを、選んでいるレイヤーのすぐ上に新しいレイヤーとして貼って選ぶ。大きさの違う絵には左上に合わせる"""
        if self.copied_layer is None or not self.layers:
            return False
        w, h = self.size_px()
        src = self.copied_layer
        img = layer_mask.baked(src)   # 貼るのは見えていた絵（マスクで隠していた所は出さない）
        if img.size() != QSize(w, h):
            img = blank(w, h)
            p = QPainter(img)
            p.drawImage(0, 0, src.image)
            p.end()
        self.snapshot_all()
        used = {layer.name for layer in self.layers}
        name = src.name if src.name not in used else f"{src.name} のコピー"
        self._insert_above(Layer(name, img.copy(), True, src.opacity, False))
        return True

    def layer_via(self, cut: bool = False) -> bool:
        """選択範囲の中を、同じ位置の新しいレイヤーへ写す（cut なら元から消す）。選択が無いときの写しはレイヤーの複製"""
        if not self.layers:
            return False
        if self.selection is None:
            if cut:
                self.refused.emit("選択範囲がありません。範囲を選んでから使ってください")
                return False
            return self.duplicate_layer()
        if cut and not self.editable():
            return False
        w, h = self.size_px()
        src = self.layers[self.current]
        part = blank(w, h)
        p = QPainter(part)
        p.setClipPath(self.selection_path())
        p.drawImage(0, 0, src.image)
        p.end()
        self.snapshot_all()
        if cut:
            q = QPainter(src.image)
            q.setCompositionMode(QPainter.CompositionMode_Clear)
            q.fillPath(self.selection_path(), Qt.transparent)
            q.end()
        self._insert_above(Layer(f"{src.name} の{'切り取り' if cut else 'コピー'}", part, True, src.opacity))
        return True

    def merged_image(self) -> QImage:
        """見えている絵を重ねた 1 枚の、選択範囲の中だけ（外は透明）。選択が無ければ全体"""
        img = self.flatten()
        if self.selection is None:
            return img
        out = QImage(self.selection.size(), QImage.Format_ARGB32_Premultiplied)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.translate(-QPointF(self.selection.topLeft()))
        p.setClipPath(self.selection_path())
        p.drawImage(0, 0, img)
        p.end()
        return out

    def clear_layer(self) -> bool:
        """選んでいるレイヤーの絵を全部消して透明にする（レイヤーは残す）"""
        if not self.editable():
            return False
        self.snapshot()
        self.layers[self.current].image.fill(Qt.transparent)
        self.items[self.current].update()
        self.changed.emit()
        return True

    def flip_layer(self, horizontal: bool = True) -> bool:
        """選んでいるレイヤーの絵を左右（horizontal）か上下に反転する。表示の左右反転と違い、絵そのものを変える"""
        if not self.editable():
            return False
        self.snapshot()
        layer = self.layers[self.current]
        hand_ink.moved(layer, lambda image: image.flipped(Qt.Horizontal if horizontal else Qt.Vertical))
        self.items[self.current].layer = layer
        self.items[self.current].sync()
        self.items[self.current].update()
        self.changed.emit()
        return True

    def flatten(self, rect: QRect | None = None, *, without=None) -> QImage:
        """見えているレイヤーを重ねた絵。rect を渡すと、その四角だけを重ねる（全体を重ねたときのその四角と同じ画素）。
        without に渡したレイヤー（1 つか、その並び）は重ねない（表示を切り替えずに、そのレイヤーの下の見え方を計算する。
        隠して重ねて出す往復は、Pro の見張り atelier/paint/pro_guard.py が例外にする）"""
        if rect is None:
            w, h = self.size_px()
            rect = QRect(0, 0, w, h)
        out = blank(rect.width(), rect.height())
        p = QPainter(out)
        p.translate(-rect.x(), -rect.y())
        painting = self._paint_index() if self.buffer is not None else -1
        skip = without if isinstance(without, (list, tuple)) else (without,)   # レイヤー 1 つか、その並び
        for i, layer in enumerate(self.layers):
            if groups.shown(layer) and not any(layer is x for x in skip):
                p.setOpacity(groups.alpha(layer))
                blend = self._stroke_blend()
                if layer.mask is not None:
                    # マスクのあるレイヤーは、画面（LayerItem.paint）と同じ計算で隠した所を削って重ねる
                    live = self.buffer is not None and i == painting
                    on_mask = live and self._mask_target(i)
                    part = layer_mask.compose(layer, rect, self.buffer if live else None, self.paint_opacity(), blend, on_mask)
                    if part is not None:
                        p.drawImage(rect.topLeft(), part)
                        continue
                    if on_mask:
                        p.drawImage(0, 0, layer.image)
                        continue
                if self.buffer is not None and i == painting and blend != "normal":
                    p.drawImage(rect.topLeft(), with_buffer(layer.image, self.buffer, rect, self.paint_opacity(), blend))
                    continue
                p.drawImage(0, 0, layer.image)
                if self.buffer is not None and i == painting:
                    p.setOpacity(groups.alpha(layer) * self.paint_opacity())
                    p.drawImage(0, 0, self.buffer)
        p.end()
        return out

    def rebuild(self):
        """レイヤーの並びが変わったときだけ、絵の部品を作り直す"""
        for it in self.items:
            self.scene().removeItem(it)
        self.items = []
        groups.link(self.layers)   # 元に戻すで戻した控えはグループが写しなので、同じ id の物を 1 つにまとめ直す
        for z, layer in enumerate(self.layers):
            it = LayerItem(layer)
            it.setZValue(z)
            self.scene().addItem(it)
            self.items.append(it)
        self._apply_front()
        painting = self._paint_index() if self.buffer is not None else -1
        if 0 <= painting < len(self.items):
            # 線を引いている途中に並びが変わった（AI が道具で描いている間に隠したレイヤーを足したなど）。
            # 引きかけの線の下書きを新しい部品に付け直す。付け直さないと、引きかけの線が見えなくなり、上げたときにまとめて現れた
            self.items[painting].buffer, self.items[painting].buffer_opacity = self.buffer, self.paint_opacity()
            self.items[painting].buffer_blend = self._stroke_blend()
            self.items[painting].buffer_mask = self._mask_target(painting)
        w, h = self.size_px()
        if self.scene().sceneRect() != QRectF(0, 0, w, h):   # 元に戻すで大きさの違う絵に戻ったとき
            self.scene().setSceneRect(QRectF(0, 0, w, h))
            self.redpen.set_size(w, h)
        # 大きさの違う絵にしたとき、軸が前の絵の真ん中に残り、線が軸と違う所で折り返された
        if self.sym_center is not None and not QRectF(0, 0, w, h).contains(self.sym_center):
            self.sym_center = None
        # 絵を作る前に選んだ定規は点が無く、大きさの違う絵では点が遠くに残る。どちらも今の絵の初めの所に置き直す
        if self.ruler and (not self.ruler_pts or any(not QRectF(-w, -h, 3 * w, 3 * h).contains(q) for q in self.ruler_pts)):
            self.ruler_pts = []
            self.set_ruler(self.ruler)
        self._update_axis()
        self._update_ruler()
        self.changed.emit()

    # ---- レイヤー ----
    def _new_name(self) -> str:
        """使っていない「レイヤー n」。数を len で決めると、消したあとに同じ名前が 2 つできた"""
        used = {layer.name for layer in self.layers}
        n = 1
        while f"レイヤー {n}" in used:
            n += 1
        return f"レイヤー {n}"

    def add_layer(self):
        if not self.layers:
            return
        w, h = self.size_px()
        self.snapshot_all()
        cur = self.layers[self.current] if 0 <= self.current < len(self.layers) else None
        self.layers.insert(self.current + 1, Layer(self._new_name(), blank(w, h), group=cur.group if cur is not None else None))
        self.current += 1
        self.rebuild()

    def delete_layer(self, keep_file: bool = False):
        """選んでいるレイヤーを、絵ごと消す。消したレイヤーの絵は手元の覚えから捨て（元に戻す用の写しだけ残る）、
        読み込んだ元のファイルからは読み直さない。1 枚だけのときは消せないので、絵を消して透明にする
        （前は何も起きず、押しても絵が残った）"""
        if not self.layers:
            return
        # 選んでいる番号が並びの外を指していたら（裏の処理がレイヤーを減らした直後など）、端に寄せてから消す
        self.current = max(0, min(self.current, len(self.layers) - 1))
        self.snapshot_all()
        if len(self.layers) <= 1:
            self.layers[0].image.fill(Qt.transparent)
        else:
            gone = self.layers.pop(self.current)
            self.current = max(0, self.current - 1)
            # 複製したレイヤーは元と同じファイルを指す。残ったレイヤーがまだ使うファイルを捨てると、
            # 元のレイヤーの絵の置き場とライブラリー・履歴の登録まで失う（B-397）
            if gone.path and not keep_file and not any(x.path == gone.path for x in self.layers):
                self.layer_deleted.emit(gone.path)
        # 前は消したレイヤーの絵を空にしてから場面を作り直しており、場面の索引が壊れて落ちた。
        # 消したレイヤーは元に戻す用の写しにだけ残り、項目を外せば手放される
        self.rebuild()

    def move_layer(self, step: int):
        j = self.current + step
        if 0 <= j < len(self.layers):
            here, there = self.layers[self.current].group, self.layers[j].group
            self.snapshot_all()
            if here is not there:
                # グループの端を越えるときは、並びを入れ替えずにグループから出る・入る（作画ソフトと同じ 1 手。
                # 入れ替えると、出たつもりのレイヤーが隣のグループの間に挟まって、そのグループに入ってしまう）
                self.layers[self.current].group = None if here is not None else there
                self.rebuild()
                return
            self.layers[self.current], self.layers[j] = self.layers[j], self.layers[self.current]
            self.current = j
            self.rebuild()

    def move_layer_to(self, i: int, j: int, group=...):
        """レイヤー i を j の位置へ動かす（ドラッグでの並べ替え）。元に戻すで戻せる。
        group を渡すと、動かした先でそのグループに入れる（None はグループの外へ出す。省けば今のまま）"""
        n = len(self.layers)
        new_group = self.layers[i].group if group is ... or not 0 <= i < n else group
        if not (0 <= i < n and 0 <= j < n) or (i == j and new_group is self.layers[i].group):
            return
        self.snapshot_all()
        layer = self.layers.pop(i)
        layer.group = new_group
        self.layers.insert(j, layer)
        self.current = j
        self.rebuild()
        self.changed.emit()

    def _paint_index(self) -> int:
        """線を描き込むレイヤーの番号。AI の道具が筆を紙に付けている間は道具の作業のレイヤー、ほかは利用者の選んだレイヤー。
        AI は選択を動かさずに自分のレイヤーへ描く。前は AI が描くたびに選択を作業のレイヤーへ移したので、
        利用者が選んだレイヤーが勝手に替わり、欄の選択も動いた"""
        if getattr(self, "_tool_live", None) is not None:
            i = self.tool_work_layer()
            if i >= 0:
                return i
        return self.current

    def select(self, i: int):
        if 0 <= i < len(self.layers):
            self.current = i
            self.changed.emit()

    def front_index(self) -> int:
        """ピックアップしたレイヤーの番号。無ければ -1"""
        f = self.front_layer
        return next((i for i, layer in enumerate(self.layers) if layer is f), -1) if f is not None else -1

    def set_front(self, i: int | None):
        """レイヤー i をピックアップする（画面の一番上に重ねて見せる。None か -1 で戻す）。1 枚だけで、別のレイヤーにすると入れ替わる。
        並び・中身・保存・書き出し・元に戻すの履歴は変えず、画面の重ね順だけを変える"""
        self.front_layer = self.layers[i] if i is not None and 0 <= i < len(self.layers) else None
        self._apply_front()
        self.changed.emit()

    def toggle_front(self, i: int):
        self.set_front(None if self.front_index() == i else i)

    def _apply_front(self):
        """部品の重ね順を並びの順に戻し、ピックアップしたレイヤーだけをどのレイヤーよりも上（AI の結果の札 1e8 より下）に置く"""
        if self.front_layer is not None and self.front_index() < 0:
            self.front_layer = None   # 消した・置き換えたレイヤー
        n = len(self.items)
        for z, it in enumerate(self.items):
            on = it.layer is self.front_layer and self.front_layer is not None
            if it.front != on or it.zValue() != (n if on else z):
                it.front = on
                it.setZValue(n if on else z)
                it.update()

    def set_visible(self, i: int, on: bool, record: bool = False):
        """レイヤー i を出す・隠す。record なら元に戻すに 1 手積む（人がレイヤーの欄で切り替えたとき。
        AI の工程が裏で切り替える分まで積むと、元に戻すが見えない切り替えで埋まる）"""
        if 0 <= i < len(self.layers):
            if record and self.layers[i].visible != on:
                self._push(("vis", i, self.layers[i].visible, self.layers[i].hid_for_result, self.layers[i].seen_at))
                self.layers[i].seen_at = seen_mark()
            self.layers[i].hid_for_result = False   # ここからは利用者の決めた表示
            self.layers[i].visible = on
            self.items[i].update()

    # ---- 色を置き換える・余白を足す ----
    def recolor_layer(self, old: QColor, new: QColor, tolerance: int = 24, i: int | None = None) -> int:
        """レイヤー i（既定は今のレイヤー）の、old に近い色（色ごとの差が tolerance 以下）の画素だけを new の色にする。
        透明度はそのまま残す（塗りの縁のアンチエイリアスの薄さが変わらない）。選択範囲があれば、その中だけ。
        ほかのレイヤーと、色の離れた画素（線・影・顔）は 1 画素も変えない。元に戻すに 1 手積む。変えた画素の数を返す"""
        import numpy as np
        i = self.current if i is None else i
        if not (0 <= i < len(self.layers)) or not self.editable(i):
            return 0
        img = self.layers[i].image
        w, h = img.width(), img.height()
        rgba = _rgba(img)
        ref = np.array([old.red(), old.green(), old.blue()], np.int16)
        hit = (rgba[..., 3] > 0) & (_color_diff(rgba[..., :3].astype(np.int16), ref) <= max(0, int(tolerance)))
        sel = self.selection_mask()
        if sel is not None:
            hit &= np.frombuffer(sel.constBits(), np.uint8).reshape(h, sel.bytesPerLine())[:, :w] > 127
        n = int(hit.sum())
        if not n:
            return 0
        if i == self.current and self.layers[i] is not getattr(self, "ai_brush_layer", None):   # snapshot は、筆の途中のレイヤーから描く先を替える
            self.snapshot()
        else:
            self._push(self._one(i))
        self.undo_names[-1] = "色を置き換える"
        self.history_changed.emit()
        rgba[hit, 0], rgba[hit, 1], rgba[hit, 2] = new.red(), new.green(), new.blue()
        out = QImage(np.ascontiguousarray(rgba).data, w, h, w * 4, QImage.Format_RGBA8888)
        self.layers[i].image = out.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        hand_ink.recolored(self.layers[i], hit, (new.red(), new.green(), new.blue()))
        self.items[i].layer = self.layers[i]
        self.items[i].sync()
        self.changed.emit()
        return n

    def add_margin(self, left: int, top: int, right: int, bottom: int) -> bool:
        """絵の周りに余白を足す（全部のレイヤーを広げ、元の画素は左上へ left・top だけずらしてそのまま写す）。
        足した所は透明で、いちばん下のレイヤーが不透明な紙なら、その四隅の色で埋める（紙の色の続き）。
        赤ペンの印と選択範囲も同じだけずらす。元に戻すで前の大きさに戻る"""
        import numpy as np
        left, top, right, bottom = (max(0, int(v)) for v in (left, top, right, bottom))
        if not self.layers or not (left or top or right or bottom):
            return False
        w, h = self.size_px()
        nw, nh = w + left + right, h + top + bottom
        pen = self.redpen
        marks = [[QPointF(q.x() + left, q.y() + top) for q in pts] for pts in pen.marks]
        shapes = [None if sh is None else sh.translated(left, top) for sh in pen.shapes]
        texts, hidden = list(pen.texts), list(pen.hidden)
        # 置きかけの多角形（図形と選択）も、同じ絵の続きなので一緒にずらす
        pending, picking = ([QPointF(q.x() + left, q.y() + top) for q in pts] for pts in (self.shape_points, self.poly_points))
        sel_rect = None if self.selection is None else self.selection.translated(left, top)
        sel_shape = None if self.selection_shape is None else self.selection_shape.translated(left, top)
        self.snapshot_all(whole=True)
        self.undo_names[-1] = "余白を足す"
        self.history_changed.emit()
        paper = None
        base = _rgba(self.layers[0].image)
        corners = base[[0, 0, -1, -1], [0, -1, 0, -1]]
        if (corners[:, 3] == 255).all() and (corners == corners[0]).all():
            paper = QColor(int(corners[0, 0]), int(corners[0, 1]), int(corners[0, 2]))
        for k, layer in enumerate(self.layers):
            def wider(image, fill=paper if k == 0 else None):
                img = blank(nw, nh, fill)
                p = QPainter(img)
                p.setCompositionMode(QPainter.CompositionMode_Source)
                p.drawImage(left, top, image)
                p.end()
                return img
            hand_ink.reshape(layer, wider)
            held = {k: v for k, v in (layer.tone or {}).items() if k in ("region", "shade") and isinstance(v, np.ndarray)}
            if held:
                layer.tone = dict(layer.tone, **{k: np.pad(v, ((top, bottom), (left, right))) for k, v in held.items()})
        self.rebuild()          # 大きさが変わると印を消すので、ずらした印をあとで置く
        pen.marks.extend(marks)
        pen.shapes.extend(shapes)
        pen.texts.extend(texts)
        pen.hidden.extend(hidden)
        pen.update()
        pen._changed()
        if sel_rect is not None:
            self.set_selection(sel_rect, sel_shape)
        if pending:
            self.shape_points = pending
            self._shape_preview()
        if picking:
            self.poly_points = picking
            self._show_points(picking)
        if self.sym_center is not None:
            self.sym_center = QPointF(self.sym_center.x() + left, self.sym_center.y() + top)
        self.view_changed.emit()
        return True

    def set_locked(self, i: int, on: bool):
        if 0 <= i < len(self.layers):
            self.layers[i].locked = on

    def rename_layer(self, i: int, name: str):
        """名前を変える（元に戻すで戻せる）。空の名前にはしない"""
        name = name.strip()
        if 0 <= i < len(self.layers) and name and name != self.layers[i].name:
            self.snapshot_all()
            self.layers[i].name = name
            self.changed.emit()

    def set_opacity(self, value: float):
        self.layers[self.current].opacity = value
        self.items[self.current].update()

    def set_tone(self, i: int, pattern: str | None = None, amount: int | None = None, push: bool = True) -> bool:
        """トーンのレイヤー i の模様・配置量を変え、絵を描き直す（atelier/paint/tone_layer.py）。変えないほうは今の値のまま。
        push なら元に戻すに 1 手積む（絵と設定を一緒に戻す）。スライダーを引いている間の 2 回目からは積まない。
        触るのはこのレイヤーの画素と設定だけ。変えたかを返す"""
        import numpy as np
        from atelier.paint import tone_layer as tl
        if not (0 <= i < len(self.layers)) or not tl.is_tone(self.layers[i]):
            return False
        layer = self.layers[i]
        old_pattern, old_amount = tl.settings(layer.tone)
        pattern = old_pattern if pattern is None else pattern
        amount = old_amount if amount is None else max(0, min(100, int(amount)))
        if pattern not in dict(tl.PATTERNS):
            return False
        w, h = self.size_px()
        region, shade = (layer.tone or {}).get("region"), (layer.tone or {}).get("shade")
        if shade is not None and shade.shape != (h, w):
            shade = None
        if region is None or region.shape != (h, w):
            region = tl.region_of(_rgba(layer.image)[..., 3])
        if (pattern, amount) == (old_pattern, old_amount) and layer.tone is not None:
            return False
        under = self.flatten(without=self.layers[i:])   # トーンより下の見え方（紙の無い所は白い紙とみなす）
        under_rgba = _rgba(under).astype(np.float32)
        a = under_rgba[..., 3:4] / 255.0
        rgb = (under_rgba[..., :3] * a + 255.0 * (1.0 - a)).round().astype(np.uint8)
        out = tl.render(rgb, region, pattern, amount) if shade is None else tl.screen(shade, pattern, amount)
        if push:
            self.snapshot_all()
        img = QImage(np.ascontiguousarray(out).data, w, h, w * 4, QImage.Format_RGBA8888).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        layer.image = img
        if layer.hand is not None and layer.hand.base is not None:   # 置き直した模様は描き足しではない（描き足した線は模様に置き換わる）
            hand_ink.start(layer, keep_base=True, run=layer.hand.run)
        layer.tone = {"pattern": pattern, "amount": amount, "region": region, **({} if shade is None else {"shade": shade})}
        self.items[i].layer = layer
        self.items[i].sync()
        self.changed.emit()
        return True

    # ---- 元に戻す ----
    # 線や塗りは触ったレイヤー 1 枚だけを覚える。並びを変えたときだけ全部を覚える
    def snapshot(self):
        if self.editing_mask():
            self.snapshot_mask()
            return
        self._leave_brush_layer()
        self._push(self._one(self.current))

    def _leave_brush_layer(self):
        """利用者が描く前に呼ぶ。AI の筆の途中の仮のレイヤー（Plus）を選んでいれば、すぐ上に利用者のレイヤーを足して選ぶ。
        仮のレイヤーは筆を上げるときに外すので、そこへ描いた線も一緒に消えた（B-753）"""
        brush = getattr(self, "ai_brush_layer", None)
        if brush is not None and 0 <= self.current < len(self.layers) and self.layers[self.current] is brush:
            self.add_layer()

    def _one(self, i: int) -> tuple:
        """レイヤー i の絵の 1 手。利用者が描き足した画素の覚えも一緒に持つ（絵だけを戻すと、消えた線を描き足しと覚えたままになる）"""
        layer = self.layers[i]
        hand_ink.look(layer)
        return "one", i, QImage(layer.image), layer.hand

    def snapshot_all(self, whole: bool = False):
        """並びの丸ごとを積む。絵ごとの作業の置き場の鍵もいつも一緒に積む（_work_back）。
        whole なら赤ペンの印と窓の保存先も積む（作業ファイルを開くなど、絵が丸ごと替わる操作）。
        印を積まないと、元に戻したとき開いた作業ファイルの印が前の絵の上に残った。
        保存先を積まないと、前の絵に戻っても保存先が開いた作業ファイルのままで、保存すると前の絵で上書きした"""
        if whole:
            self._leave_document()
        self._note_bodies()
        for layer in self.layers:
            hand_ink.look(layer)
        entry = ("all", [layer.share() for layer in self.layers], self.current, self._work_tag())
        self._push(entry + (self._whole_state(),) if whole else entry)

    # ---- 絵ごとの作業の置き場の鍵（窓の work_key はこれを読み書きする） ----
    @property
    def work_key(self):
        return self._work_key

    @work_key.setter
    def work_key(self, key):
        """窓が絵を置いた（開いた・残っていた作業を戻した・描いた絵を置いた）。置いたのはその絵の一番新しい作業なので、
        回の番号を振り、その絵の一番新しい回として覚える。None は絵ごとの作業に残さない絵"""
        self._work_key = key
        if key is None:
            self._work_turn = 0
            return
        self._work_turns += 1
        self._work_turn = self._work_newest[key] = self._work_turns

    def work_kept(self):
        """窓が今の絵の作業を残した。残した作業がその絵の一番新しい作業になるので、回の番号を振り直す。
        元に戻すで戻った絵（置き直していない）に描き足して離れると、その絵の前の状態がほかの絵の記録に同じ回の番号で残っていて、
        そこへ戻ったときに鍵も戻し、描き足した作業を古い絵で上書きしたため"""
        if self._work_key is not None:
            self.work_key = self._work_key

    def _work_tag(self) -> tuple:
        return self._work_key, self._work_turn

    def _work_back(self, tag: tuple):
        """元に戻す・やり直すで戻った並びの鍵に替える。戻った絵がその絵の一番新しく置いた回の物なら、鍵も戻す。
        絵ごとの作業に残さない絵（None）と、あとで置き直して作業が先へ進んだ絵の前の回の状態は、鍵を外す
        （どの絵の作業にも書かない。その絵は元に戻すの記録に残る）。前は前の回の古い状態にもその絵の鍵を付けて戻したので、
        絵を替える・閉じるときの保存がその絵の新しい作業を古い絵で上書きし、あとから描き足した線が元に戻すでもやり直すでも戻らなかった"""
        key, turn = tag
        if key == self._work_key:
            return   # 同じ絵の中の手（レイヤーの並べ替えなど）。鍵はそのまま
        if key is not None and self._work_newest.get(key) == turn:
            self._work_key, self._work_turn = key, turn
        else:
            self._work_key, self._work_turn = None, 0

    def _whole_state(self) -> tuple:
        pen = self.redpen
        marks = ([list(pts) for pts in pen.marks], list(pen.texts), list(pen.hidden), list(pen.shapes))
        return marks, (self.file_state[0]() if self.file_state else None)

    def _put_whole(self, state: tuple):
        """積んでおいた赤ペンの印と保存先に替える。印の元に戻す・やり直すの控えは替える前の印の物なので外す（_clear_marks と同じ）"""
        (marks, texts, hidden, shapes), files = state
        if files is not None and self.file_state:
            self.file_state[1](files)
        pen = self.redpen
        pen.undone.clear()
        pen.clear()
        pen.marks.extend(list(pts) for pts in marks)
        pen.texts.extend(texts)
        pen.hidden.extend(hidden)
        pen.shapes.extend(shapes)
        pen.update()
        pen._changed()   # レイヤーの欄の「赤ペン」の行を、戻した印に合わせる

    def _push(self, entry):
        self.undo_stack.append(entry)
        self.undo_names.append(self.action_name(entry))
        self.redo_stack.clear()
        self.redo_names.clear()
        while len(self.undo_stack) > 1 and self._held_bytes() > UNDO_BYTES:
            self.undo_stack.pop(0)
            self.undo_names.pop(0)
        self.history_changed.emit()

    def action_name(self, entry) -> str:
        """操作の履歴に出す名前。並びを変えた操作はレイヤー、ほかは今の道具の名前"""
        if entry[0] == "all":
            return "レイヤー"
        if entry[0] == "sel":
            return "選択範囲"
        if entry[0] == "vis":
            return "レイヤーの表示"
        if self.tool in SELECT_TOOLS:
            return "選択範囲の中を変える"   # 選ぶ道具はレイヤーを変えない。変えたのは消す・塗る
        return TOOL_NAMES.get(self.tool, "描く") if self.tool != "pen" else self.brush.name

    def _held_bytes(self) -> int:
        """履歴が持つ画素のバイト数。共有している絵（cacheKey が同じ）は 1 回だけ数える"""
        seen: dict[int, int] = {}
        for e in self.undo_stack:
            if e[0] in ("sel", "vis"):
                continue   # 選択範囲と表示の切り替えは画素を持たない
            for img in ([e[2]] if e[0] == "one" else [layer.image for layer in e[1]]):
                seen[img.cacheKey()] = img.sizeInBytes()
            for hand in ([e[3]] if e[0] == "one" else [layer.hand for layer in e[1]]):
                if hand is not None and hand.cover is not None:
                    seen[-id(hand.cover)] = hand.cover.nbytes   # 描き足しの覚え（同じ物を指す手は 1 回だけ数える）
        return sum(seen.values())

    @staticmethod
    def _bytes(entry) -> int:
        if entry[0] in ("sel", "vis"):
            return 0
        if entry[0] == "one":
            return entry[2].sizeInBytes()
        return sum(layer.image.sizeInBytes() for layer in entry[1])

    def drop_tool_layer(self, gone: Layer):
        """道具が見せる間だけ置いたレイヤーを、今の並びと、元に戻す・やり直すの記録の全部から外す（番号 uid で見分ける）。
        今の並びからだけ外すと、見せている間に積んだ控えに残り、元に戻すで普通のレイヤーとして戻った（B-710）。
        ("one"・"vis") の記録は並びの番号で持つので、外したレイヤーより上の番号を詰める"""
        def place(layers):
            return next((i for i, layer in enumerate(layers) if layer.uid == gone.uid), None)

        def closed(current, at, count):
            return current - 1 if current > at else max(0, min(current, count - 1))
        now = place(self.layers)
        for stack, names in ((self.undo_stack, self.undo_names), (self.redo_stack, self.redo_names)):
            at = now   # 記録は新しい順に、1 つ上の並びの丸ごとの番号を指す
            for k in range(len(stack) - 1, -1, -1):
                entry = stack[k]
                if entry[0] == "all":
                    at = place(entry[1])
                    if at is not None:   # 記録はほかの絵の覚えも持つので、中身を書き換えずに作り直す
                        kept = [layer for i, layer in enumerate(entry[1]) if i != at]
                        stack[k] = ("all", kept, closed(entry[2], at, len(kept)), *entry[3:])
                elif at is not None and entry[0] in ("one", "vis"):
                    if entry[1] == at:
                        del stack[k], names[k]
                    elif entry[1] > at:
                        stack[k] = (entry[0], entry[1] - 1, *entry[2:])
        if now is not None:
            del self.layers[now]
            self.current = closed(self.current, now, len(self.layers))

    def _note_bodies(self):
        """今の並びのレイヤーの実物を番号で控える（弱い参照。持ち主が無くなれば消える）"""
        for layer in self.layers:
            self._layer_bodies[layer.uid] = layer

    def _apply(self, entry, other: list):
        if entry[0] == "sel":
            other.append(("sel", None if self.selection is None else QRect(self.selection),
                          None if self.selection_shape is None else QPainterPath(self.selection_shape)))
            self.set_selection(entry[1], entry[2])
            return
        if entry[0] == "vis":
            _, i, on, hid, seen_at = entry
            if 0 <= i < len(self.layers):
                layer = self.layers[i]
                other.append(("vis", i, layer.visible, layer.hid_for_result, layer.seen_at))
                layer.visible, layer.hid_for_result, layer.seen_at = on, hid, seen_at
                self.items[i].update()
                self.changed.emit()
            return
        if entry[0] == "one":
            _, i, img, hand = entry
            other.append(self._one(i))
            before = self.layers[i].hand
            self.layers[i].image, self.layers[i].hand = img, hand
            hand_ink.put_back(self.layers[i], before)
            self.current = i
            self.items[i].layer = self.layers[i]
            self.items[i].sync()
            self.changed.emit()
        else:
            _, layers, cur, tag, *whole = entry
            if whole:
                self._leave_document()
            self._note_bodies()
            for layer in self.layers:
                hand_ink.look(layer)
            other.append(("all", [layer.share() for layer in self.layers], self.current, self._work_tag(),
                          *([self._whole_state()] if whole else [])))
            # 積んであるレイヤーそのものではなく控えを置く。同じ 1 手を窓が覚えているほかの絵の元に戻すの記録も持つので、
            # そのまま置くと、戻ったあとに描いた線がその記録の 1 手にも入り、その絵から前の状態へ戻れなくなった
            hands = {layer.uid: layer.hand for layer in self.layers}
            front = self.front_index()
            front_uid = self.layers[front].uid if front >= 0 else None
            back = [layer.share() for layer in layers]
            if not whole:   # 絵が丸ごと替わる手では、窓がほかの絵の覚えに今のレイヤーの実物を持つので、書き換えない
                for k, kept in enumerate(back):
                    body = self._layer_bodies.get(kept.uid)   # まだ誰かが覚えている実物だけ（無ければ控えをそのまま置く）
                    if body is not None:
                        body.put_back(kept)
                        back[k] = body
            else:
                self._layer_bodies.clear()
            for layer in back:
                hand_ink.put_back(layer, hands.get(layer.uid))
            self.layers, self.current = back, cur
            # 元に戻すはレイヤーを控えに置き換えるので、同じレイヤー（番号）にピックアップを付け直す。無くなったら外す
            self.front_layer = next((layer for layer in self.layers if layer.uid == front_uid), None) \
                if front_uid is not None else None
            self._work_back(tag)
            self.rebuild()
            if whole:   # rebuild は大きさの違う絵に戻ると印を消すので、印はそのあとに置く
                self._put_whole(whole[0])

    def undo(self):
        # 赤ペンで描いている間の元に戻すは、最後の印を外す（絵の元に戻すと混ぜない）
        if self.tool == "redpen" and self.redpen.undo():
            self.history_changed.emit()
            return
        if self.undo_stack:
            self.redo_names.append(self.undo_names.pop())   # 並びの知らせ（_apply の中）で記録を直す所があるので、名前を先に移してそろえる
            self._apply(self.undo_stack.pop(), self.redo_stack)
            self.history_changed.emit()

    def redo(self):
        if self.tool == "redpen" and self.redpen.redo():
            self.history_changed.emit()
            return
        self.redo_picture()

    def redo_picture(self):
        """絵のやり直すを 1 手。赤ペンの道具を持っていても、赤ペンの印ではなく絵の側を進める"""
        if self.redo_stack:
            self.undo_names.append(self.redo_names.pop())
            self._apply(self.redo_stack.pop(), self.undo_stack)
            self.history_changed.emit()

    def go_to(self, done: int):
        """操作の履歴で選んだ所まで戻す・進める（done は済んだ操作の数）"""
        while len(self.undo_stack) > done and self.undo_stack:
            self.undo()
        while len(self.undo_stack) < done and self.redo_stack:
            self.redo()

    # ---- 表示 ----
    def fit(self):
        """絵の全体が窓に収まる大きさで出す。以後、窓の大きさが変わっても全体表示を保つ"""
        self.auto_fit = True
        if self.layers:
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)
            self.zoomed.emit(self.zoom())

    def resizeEvent(self, e):
        # 起動したときは窓が出る前に絵を開くので、そのときの大きさで合わせると小さすぎた。窓が決まってから合わせ直す
        super().resizeEvent(e)
        if self.auto_fit and self.layers:
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)
            self.zoomed.emit(self.zoom())

    def actual(self):
        self.auto_fit = False
        self.resetTransform()
        self.angle = 0.0
        self.flipped = False
        self.zoomed.emit(1.0)
        self.view_changed.emit()

    def zoom(self) -> float:
        t = self.transform()
        return (t.m11() ** 2 + t.m12() ** 2) ** 0.5

    def set_zoom(self, z: float):
        """拡大率を z（1.0 で等倍）にする。回転はそのまま"""
        cur = self.zoom()
        self.auto_fit = False
        if cur > 0:
            f = z / cur
            self.scale(f, f)
            self.zoomed.emit(self.zoom())

    def rotate_view(self, deg: float):
        self.set_angle(self.angle + deg)

    def set_angle(self, deg: float):
        """表示の角度を deg 度にする（-180〜180 にそろえる）。絵そのものは回さない"""
        deg = (deg + 180) % 360 - 180
        step = deg - self.angle
        if abs(step) > 1e-9:
            # 左右反転で見ているときは向きが逆になるので、見た目の向きで回るよう符号を変える
            self.rotate(-step if self.flipped else step)
            self.angle = deg
        self.view_changed.emit()

    def reset_rotation(self):
        self.set_angle(0.0)

    flipped = False

    def flip_view(self, on: bool | None = None):
        """左右反転で見る（絵は変えない）。崩れは反転すると見つけやすい"""
        on = (not self.flipped) if on is None else on
        if on != self.flipped:
            c = self.mapToScene(self.viewport().rect().center())
            self.scale(-1, 1)
            self.flipped = on
            self.centerOn(c)
        self.view_changed.emit()

    def reset_view(self):
        """表示を初めに戻す（回転・左右反転・拡大・位置）。絵は変えない"""
        self.resetTransform()
        self.angle = 0.0
        self.flipped = False
        self.fit()
        self.view_changed.emit()

    # ---- グリッド ----
    grid = False
    grid_step = 32

    def set_grid(self, on: bool, step: int | None = None):
        self.grid = bool(on)
        if step:
            self.grid_step = max(4, int(step))
        self.viewport().update()
        self.view_changed.emit()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        detail = getattr(self, "_detail", None)
        if detail is not None:
            detail.paint_overlay(painter)
        if self.ruler and self.layers:
            self._draw_guides(painter)
        if not self.grid or not self.layers:
            return
        w, h = self.size_px()
        area = rect.intersected(QRectF(0, 0, w, h))
        if area.isEmpty():
            return
        step = self.grid_step
        painter.save()
        painter.setPen(QPen(QColor(61, 123, 255, 90), 0))
        x = int(area.left() // step) * step
        while x <= area.right():
            if x > 0:
                painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            x += step
        y = int(area.top() // step) * step
        while y <= area.bottom():
            if y > 0:
                painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            y += step
        painter.restore()

    # ---- R を押しながらドラッグで回す ----
    # R は「ぼかし」の道具のキーでもある。押して離しただけならぼかしに持ち替え（on_r_tap）、
    # 押したままドラッグしたら表示を回す
    rotating = False
    _rot_from = None
    _rot_used = False
    on_r_tap = None

    def event(self, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.ShortcutOverride and e.key() == Qt.Key_R and not e.modifiers():
            e.accept()   # 窓のキー（ぼかし）より先に、絵の上の R を受ける
            return True
        return super().event(e)

    def _angle_at(self, pt) -> float:
        import math
        c = self.viewport().rect().center()
        return math.degrees(math.atan2(pt.y() - c.y(), pt.x() - c.x()))

    def wheelEvent(self, e):
        self.auto_fit = False
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)
        self.zoomed.emit(self.zoom())

    # ---- 道具 ----
    def set_tool(self, tool: str):
        if tool == "pen" and getattr(self, "brush", None) is not None and self.brush.name == "消しゴム":
            self.brush = self.brushes["ペン"]   # ペンに持ち替えたのに消しゴムのブラシのままにしない
        if tool != self.tool and self.poly_points:
            self.poly_points = []   # 道具を替えたら置きかけの多角形はやめる
            self.set_selection(self.selection, self.selection_shape)
        if tool != self.tool and self.shape_points:
            self.shape_points = []   # 置きかけの多角形の図形もやめる
            self.sel_path_item.setVisible(False)
            self.set_selection(self.selection, self.selection_shape)
        self.tool = tool
        self.setDragMode(QGraphicsView.ScrollHandDrag if tool == "hand" else QGraphicsView.NoDrag)
        self._apply_cursor()

    def set_cursor_style(self, style: str):
        """絵の上のカーソルの形を変える（設定の「カーソル」）"""
        self.cursor_style = style if style in CURSOR_STYLES else CURSOR_STYLES[0]
        self._apply_cursor()

    def set_cursor_hide(self, on: bool):
        """止まったカーソルを隠すか（設定の「カーソルを隠す」）。切ったら、隠れているカーソルもすぐ出す"""
        self.hide_cursor_after = 1500 if on else 0
        if not on:
            self.idle.stop()
            self._wake_cursor()

    def _apply_cursor(self):
        tool = self.tool
        cursors = {"hand": Qt.OpenHandCursor, "move": Qt.SizeAllCursor, "zoom": Qt.PointingHandCursor}
        brush = tool in BRUSH_TOOLS
        if tool in cursors:
            shape = cursors[tool]
        elif self.cursor_style == "点と筆の輪":
            shape = _dot_cursor()
        elif self.cursor_style == "矢印":
            shape = Qt.ArrowCursor
        elif brush and self.cursor_style == "筆の輪だけ":
            shape = Qt.BlankCursor
        else:
            shape = Qt.CrossCursor
        self.viewport().setCursor(shape)
        self.cursor_ring.setVisible(brush)

    def hold(self, tool: str):
        """キーを押している間だけ道具を持ち替える（Space で手のひら、Alt でスポイト）"""
        if self.held is None and self.last is None:
            self.held = self.tool
            self.set_tool(tool)

    def release(self):
        if self.held is not None:
            self.set_tool(self.held)
            self.held = None

    def resize_brush(self, factor: float):
        self.size = max(1, min(500, max(self.size + 1, round(self.size * factor)) if factor > 1 else int(self.size * factor) or 1))
        self.brush_changed.emit(self.size)

    def _ring(self, pos: QPointF):
        r = (self.size * (2 if self.tool in ("eraser", "blur") and self.brush.name != "消しゴム" or self.tool == "spray" else 1)) / 2
        self.cursor_ring.setRect(pos.x() - r, pos.y() - r, r * 2, r * 2)
        k = 1.0 / max(self.zoom(), 1e-6)   # 内側の輪は画面で 1 画素だけ内に置く
        self.cursor_ring_in.setRect(pos.x() - r + k, pos.y() - r + k, max(0.0, r * 2 - 2 * k), max(0.0, r * 2 - 2 * k))

    def set_brush(self, name: str):
        self.brush = self.brushes[name]
        self.set_tool("eraser" if name == "消しゴム" else "pen")

    def draw_stroke(self, points, color: str = "#000000", size: int | None = None, brush: str = "ペン",
                    pressures: list[float] | None = None) -> int:
        """構造化された座標列で1本の線を描く。人間の筆入力と同じ stroke/_paint 経路を使うAI・自動処理向けAPI。

        画面座標ではなくキャンバス座標を受け取る。範囲外や不正な値は切り詰めず拒否する。
        1回の呼び出しを1つのUndo操作にし、途中で失敗した場合はレイヤーへ確定しない。
        """
        import math

        if not self.layers:
            raise RuntimeError("描画先のキャンバスがありません")
        if self.buffer is not None:
            raise RuntimeError("別の描画操作が進行中です")
        if not self.editable():
            layer = self.layers[self.current]
            raise PermissionError(f"レイヤー「{layer.name}」は非表示またはロック中です")
        if brush not in self.brushes or brush == "消しゴム":
            raise ValueError(f"使えないブラシです: {brush}")
        pts = list(points)
        if not 1 <= len(pts) <= 4096:
            raise ValueError("点の数は1〜4096個にしてください")
        w, h = self.size_px()
        parsed = []
        for i, point in enumerate(pts):
            if not isinstance(point, (tuple, list)) or len(point) != 2:
                raise ValueError(f"{i + 1}個目の点は[x, y]で指定してください")
            x, y = point
            if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                raise ValueError(f"{i + 1}個目の座標は数値にしてください")
            x, y = float(x), float(y)
            if not math.isfinite(x) or not math.isfinite(y) or not (0 <= x < w and 0 <= y < h):
                raise ValueError(f"{i + 1}個目の座標がキャンバス外です: ({x}, {y})")
            parsed.append(QPointF(x, y))
        if pressures is None:
            pressure_values = [1.0] * len(parsed)
        else:
            pressure_values = list(pressures)
            if len(pressure_values) != len(parsed):
                raise ValueError("筆圧の数は点の数と一致させてください")
            for i, value in enumerate(pressure_values):
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
                    raise ValueError(f"{i + 1}個目の筆圧は0〜1の数値にしてください")
                pressure_values[i] = float(value)
        from PySide6.QtGui import QColor
        ink = QColor(color)
        if not ink.isValid():
            raise ValueError(f"色を解釈できません: {color}")
        diameter = self.size if size is None else size
        if isinstance(diameter, bool) or not isinstance(diameter, int) or not 1 <= diameter <= 500:
            raise ValueError("ブラシの太さは1〜500画素の整数にしてください")

        old = (self.tool, self.brush, QColor(self.color), self.size, self.carry, self.stroke_len)
        self._leave_brush_layer()
        layer_index = self.current
        # この口の線は絵に描く（元に戻すも絵の 1 手で積む）。マスクを編集中でも、線がマスクへ入って絵と食い違わないようにする
        self._mask_hold = True
        before = self.layers[layer_index].image.copy()
        hand_ink.look(self.layers[layer_index])
        hand = self.layers[layer_index].hand
        try:
            self.tool = "pen"
            self.brush = self.brushes[brush]
            self.color = ink
            self.size = diameter
            self.begin_stroke()
            self.stroke(parsed[0], parsed[0], pressure_values[0])
            self._trail_begin(parsed[0], pressure_values[0])
            for i in range(1, len(parsed)):
                self._trail_add(parsed[i], pressure_values[i])
            self._trail_flush()
            self.end_stroke()
            self.items[layer_index].update()
            self._push(("one", layer_index, before, hand))
            self.stroke_done.emit()
            return len(parsed)
        except Exception:
            self._trail_drop()
            if self.buffer is not None:
                self.items[layer_index].buffer = None
                self.items[layer_index].update()
                self.buffer = None
            self.layers[layer_index].image, self.layers[layer_index].hand = before, hand
            self.items[layer_index].layer = self.layers[layer_index]
            self.items[layer_index].sync()
            raise
        finally:
            self.tool, self.brush, self.color, self.size, self.carry, self.stroke_len = old
            self._apply_cursor()
            self._mask_hold = False

    # ---- AI が道具で描く（人が筆で描くときと同じ経路を、1 本ずつ時間をかけて進める）----
    # 1 本のストロークは tool_stroke_begin → tool_stroke_to（何回でも）→ tool_stroke_end。中は begin_stroke → stroke →
    # _paint → brush.stamp → end_stroke で、人がマウスやペンで描くときと同じ。描く色はストロークごとに 1 つで、
    # 消しゴムはレイヤーから直接消す。いくつものストロークを tool_work_begin と tool_work_end で挟むと、元に戻すは 1 手になる。
    # 区切りの間を曲線でつながない（_trail を通さない）: 曲線でつなぐと、1 つ前の区切りを次の点が届いてから描くので、
    # 線が筆先より 1 区切り遅れて出た。呼ぶ側が筆先の動きに合わせて細かく点を渡す
    def tool_work_begin(self, layer: int | None = None, record: bool = True):
        """AI の道具の作業を始める。layer のレイヤー（省けば今のレイヤー）に描き、終わりに元に戻すの 1 手にまとめる。
        利用者の選んだレイヤー（current）は動かさない（描く先は _paint_index が作業のレイヤーにする）。
        record を外すと、終わりに元に戻すへ積まない（呼び手がレイヤーを立てる前に並びの丸ごとを積み、工程 1 つぶんを 1 手にするとき）"""
        if not self.layers:
            raise RuntimeError("描画先のキャンバスがありません")
        if getattr(self, "_tool_work", None) is not None:
            raise RuntimeError("別の道具の作業が進行中です")
        i = self.current if layer is None else int(layer)
        if not 0 <= i < len(self.layers):
            raise ValueError(f"レイヤーの番号が範囲の外です: {i}")
        if not self.editable(i):
            raise PermissionError(f"レイヤー「{self.layers[i].name}」は非表示またはロック中です")
        hand_ink.look(self.layers[i])
        self._tool_work = (i, QImage(self.layers[i].image), self.layers[i], record, self.layers[i].hand)
        self.note_drawing()

    def drawing_index(self) -> int:
        """いま描いているレイヤーの番号。描いていなければ -1。
        AI の道具の作業（Pro）、AI の筆の途中のレイヤー（Plus。窓が ai_brush_layer に置く）、人の手の線の順に見る。
        選んでいるレイヤー（current）とは別に持つ。AI は選択を動かさずに自分のレイヤーへ描くので、欄で 2 つを見分けられるようにする"""
        i = self.tool_work_layer()
        if i >= 0:
            return i
        brush = getattr(self, "ai_brush_layer", None)
        if brush is not None:
            i = next((k for k, x in enumerate(self.layers) if x is brush), -1)
            if i >= 0:
                return i
        if getattr(self, "_hand_down", False) and 0 <= self.current < len(self.layers):
            return self.current
        return -1

    def set_ai_brush_layer(self, layer):
        """Plus の筆が描き込んでいるレイヤーを知らせる（None で終わり）"""
        self.ai_brush_layer = layer
        self.note_drawing()

    def note_drawing(self):
        """描いているレイヤーが前に知らせた物から替わっていれば drawing_changed を出す（同じなら黙る。筆の 1 コマごとに欄を描き直さない）"""
        now = self.drawing_index()
        layer = self.layers[now] if now >= 0 else None
        if layer is not getattr(self, "_drawing_seen", None):
            self._drawing_seen = layer
            self.drawing_changed.emit()

    def viewportEvent(self, e):
        handled = super().viewportEvent(e)
        t = e.type()
        if t in (QEvent.MouseButtonRelease, QEvent.TabletRelease) and getattr(self, "_hand_down", False):
            self._hand_down = False
            self.note_drawing()
        elif t in (QEvent.MouseButtonPress, QEvent.TabletPress):
            self.note_drawing()
        return handled

    def tool_work_layer(self) -> int:
        """AI の道具の作業で描いているレイヤーの今の番号。並びが変わっても（隠したレイヤーを下に足したなど）実物で探す。
        無くなっていれば -1"""
        work = getattr(self, "_tool_work", None)
        if work is None:
            return -1
        return next((k for k, x in enumerate(self.layers) if x is work[2]), -1)

    def tool_work_end(self) -> bool:
        """AI の道具の作業を終える。描いたら（record なら元に戻すに 1 手として積み）True を返す"""
        i = self.tool_work_layer()
        if getattr(self, "_tool_live", None) is not None:
            self.tool_stroke_end()
        work, self._tool_work = getattr(self, "_tool_work", None), None
        self.note_drawing()
        if work is None:
            return False
        _i0, before, layer, record, hand = work
        if i < 0 or self.layers[i].image == before:
            return False
        if record:
            self._push(("one", i, before, hand))
        self.stroke_done.emit()
        return True

    def _tool_point(self, x, y) -> QPointF:
        import math
        w, h = self.size_px()
        if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise ValueError("座標は数値にしてください")
        x, y = float(x), float(y)
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("座標が数ではありません")
        # 紙の端を越えて塗る筆の運び（往復の折り返し）は、人の筆と同じに紙の外へ出てよい（紙の外の点は描かれない）。
        # 端に寄せて切り詰めると、運びと違う所（紙の縁に沿って）を塗った。遠くへ外れた点は誤りとして断る
        m = max(w, h)
        if not (-m <= x <= w + m and -m <= y <= h + m):
            raise ValueError(f"座標がキャンバスから遠く外れています: ({x}, {y})")
        return QPointF(x, y)

    def tool_stroke_begin(self, x: float, y: float, brush: str, color, size: float, pressure: float = 1.0, lead: float = 0.0,
                          aim=None):
        """1 本のストロークを (x, y) で紙に付けて始める。brush はブラシの欄の名前、color はこのストロークの 1 色、
        size は太さ（画素）。対称・虹色・ブラシの濃さの設定は人の描き方の設定なので、このストロークの間は外す。
        lead は、1 本の線の途中から続けるときの、線の始めからの長さ（画素）。渡すと、穂先の入り（G ペンの細い描き始め）を
        やり直さない（線の途中から切り出して引き直す線が、切り口ごとに細く始まった）。
        aim（atelier/paint/line_aim.py の LineAim）を渡すと、この 1 本は手本と合っている画素を変えない"""
        if getattr(self, "_tool_work", None) is None:
            raise RuntimeError("tool_work_begin を先に呼んでください")
        if getattr(self, "_tool_live", None) is not None or self.buffer is not None:
            raise RuntimeError("別の描画操作が進行中です")
        if brush not in self.brushes:
            raise ValueError(f"使えないブラシです: {brush}")
        i = self.tool_work_layer()
        if i < 0:
            raise RuntimeError("道具の作業で描くレイヤーがありません")
        ink = QColor(color) if not isinstance(color, (tuple, list)) else QColor(*[int(v) for v in color[:3]])
        if not ink.isValid():
            raise ValueError(f"色を解釈できません: {color}")
        ink.setAlpha(255)
        if not 0.5 <= float(size) <= 500:
            raise ValueError("ブラシの太さは 0.5〜500 画素にしてください")
        p = self._tool_point(x, y)
        hand_ink.look(self.layers[i])   # 消しゴムと馴染ませの筆は、下書きを使わずにじかに変える
        self._tool_live = (self.tool, self.brush, QColor(self.color), self.size, self.carry, self.stroke_len,
                           self.color_mode, self.brush_opacity, self.symmetry)
        self.tool = "eraser" if brush == "消しゴム" else "pen"
        self.brush = self.brushes[brush]
        self.color = ink
        self.size = float(size)
        self.color_mode = COLOR_MODES[0]
        self.brush_opacity = 1.0
        self.symmetry = ""
        self.begin_stroke()
        self._tool_aim = aim
        self.stroke_len = max(0.0, float(lead))
        pr = min(1.0, max(0.0, float(pressure)))
        self.stroke(p, p, pr)
        self._tool_last = p

    def tool_stroke_to(self, x: float, y: float, pressure: float = 1.0):
        """紙に付けたまま (x, y) まで動かす（その間を今の道具で描く）"""
        if getattr(self, "_tool_live", None) is None:
            raise RuntimeError("tool_stroke_begin を先に呼んでください")
        p = self._tool_point(x, y)
        self.stroke(self._tool_last, p, min(1.0, max(0.0, float(pressure))))
        self._tool_last = p

    def tool_stroke_end(self):
        """筆を紙から上げる（線用の下書きをレイヤーへ重ねる）。人の設定を元に戻す"""
        live = getattr(self, "_tool_live", None)
        if live is None:
            return
        try:
            self.end_stroke()   # _tool_live を残したまま重ねる（重ねる先は作業のレイヤー。利用者の選んだレイヤーではない）
        finally:
            self._tool_live = self._tool_aim = None
            (self.tool, self.brush, self.color, self.size, self.carry, self.stroke_len,
             self.color_mode, self.brush_opacity, self.symmetry) = live
            self._apply_cursor()

    def tool_tip(self):
        """AI の道具の先を見せる部品（atelier/paint/brush_tip.py の TipView）。初めて使うときに作る"""
        if getattr(self, "_tool_tip", None) is None:
            from atelier.paint.brush_tip import TipView
            self._tool_tip = TipView(self)
        return self._tool_tip

    def show_tool_tip(self, x: float, y: float, radius: float, color, tool: str, drawing: bool):
        """AI の道具の先を (x, y)（絵の画素）に見せる。radius は穂先の半径（絵の画素）、color は紙に付いている間の 1 色、
        tool は道具の種類（brush_tip.SHAPES の鍵）、drawing は紙に付いているか"""
        w, h = self.size_px()
        self.tool_tip().set(x, y, radius, tuple(int(v) for v in color[:3]), tool, drawing, (w, h), (w, h))

    def hide_tool_tip(self):
        if getattr(self, "_tool_tip", None) is not None:
            self._tool_tip.hide()

    def show_detail(self, x: float, y: float, radius: float, drawing: bool = True, ring: bool = True, color=None, stroke=None):
        """AI の描く様子の再生のコマごとに、いま描いている所（絵の画素）と筆の半径を渡す。筆が紙に付いている間は筆の大きさの円
        （外縁）を出し、細かい所を描いている間だけ枠と隅の拡大の小窓も出す（atelier/paint/detail_inset.py。画面にだけ描き、画素には入れない）。
        円は Pro でも Plus でも出す。前は Plus だけに出し、Pro の長い線・太い筆の間は何も出ず、どこを描いているか分からなかった（B-362）"""
        if getattr(self, "_detail", None) is None:
            from atelier.paint.detail_inset import DetailInset
            self._detail = DetailInset(self)
        # color: 今のストロークの色 (r, g, b)。円の輪と筆の中央の点をこの色で描く（F143）。None（消しゴム）は前と同じ見え方
        # stroke: ストロークの番号（離れた短いストロークの続きを、広い所と見ないために使う）
        self._detail.feed(x, y, radius, drawing, ring, color, stroke)   # ring: 細かくない所でも筆の大きさの円を出す（既定。Pro・Plus とも）

    def hide_detail(self):
        if getattr(self, "_detail", None) is not None:
            self._detail.hide()

    def begin_stroke(self):
        """線の描き始め。消しゴムはレイヤーから直接消し、ほかは線用の下書きに描く"""
        self.carry = 0.0
        self.stroke_len = 0.0
        self._stroke_pressure = None
        self._media = self.brush if self.tool == "pen" and self.brush.name != "消しゴム" else None
        self._load_color = None
        self._mix_carried = None
        self._touched = set()
        if not self._direct():
            w, h = self.size_px()
            # 前の線で使った下書きを使い回す（描いた四角だけ消してある）。大きな絵で毎回作り直すと、描き始めが数十ミリ秒遅れた
            spare, self._spare = self._spare, None
            self.buffer = spare if spare is not None and spare.size() == QSize(w, h) else blank(w, h)
            self._buffer_rect = QRectF()
            it = self.items[self._paint_index()]
            it.buffer, it.buffer_opacity = self.buffer, self.paint_opacity()
            it.buffer_blend = self._stroke_blend()
            it.buffer_mask = self.editing_mask()

    TOUCH_TILE = 128   # 描き足しの覚えで比べる升の大きさ（画素）。線を囲む 1 つの四角で比べると、斜めの長い線で絵の全部になった

    def _touch(self, rect: QRectF):
        """今の線が rect（絵の画素）に触れたと覚える"""
        if self._touched is None or rect.isEmpty():
            return
        n, (w, h) = self.TOUCH_TILE, self.size_px()
        r = rect.toAlignedRect().adjusted(-1, -1, 1, 1).intersected(QRect(0, 0, w, h))
        if not r.isEmpty():
            self._touched.update((x, y) for y in range(r.top() // n, r.bottom() // n + 1) for x in range(r.left() // n, r.right() // n + 1))

    def _touched_areas(self, pad: int = 0) -> list | None:
        """今の線が触れた升を、横に続く分をまとめた重ならない四角の並びにする。pad は升を広げる画素数。分からなければ None"""
        if self._touched is None:
            return None
        n, (w, h) = self.TOUCH_TILE, self.size_px()
        k = math.ceil(pad / n)
        tiles = {(x + i, y + j) for x, y in self._touched for i in range(-k, k + 1) for j in range(-k, k + 1)} if k else self._touched
        out, last = [], None
        for y, x in sorted((y, x) for x, y in tiles):
            if last == (y, x - 1):
                out[-1].setRight(x * n + n - 1)
            else:
                out.append(QRect(x * n, y * n, n, n))
            last = (y, x)
        return [r for r in (q.intersected(QRect(0, 0, w, h)) for q in out) if not r.isEmpty()]

    def _direct(self) -> bool:
        """線用の下書きを使わず、じかにレイヤーを変える道具か（消しゴム・ぼかし・指先と、馴染ませのブラシ）"""
        return self.tool in ("eraser", "blur", "smudge") or (self.tool == "pen" and self.brush.mix > 0)

    def _stroke_blend(self) -> str:
        """今の線をレイヤーへ重ねる式（ブラシの blend）。ペンの道具の線だけがブラシの式を使う"""
        media = getattr(self, "_media", None)
        if self.editing_mask():
            return "normal"   # マスクは隠す量だけを持つ。掛け算の式で重ねると、隠す量が線の色で変わってしまう
        return media.blend if media is not None and media.blend in BLEND_MODES else "normal"

    def end_stroke(self):
        """手を離したら、下書きの線を濃さを掛けてレイヤーへ重ねる"""
        self._stroke_pressure = None
        self._tail = None
        i = self._paint_index()
        layer = self.layers[i] if 0 <= i < len(self.layers) else None
        by_tool = getattr(self, "_tool_live", None) is not None
        by_hand = layer is not None and layer.hand is not None and not by_tool and not self._mask_target(i)
        if by_tool and self.buffer is not None and layer is not None and not self._mask_target(i):
            hand_ink.look(layer)   # 筆が線を引いている間に利用者が変えた画素を、筆が重ねる前に覚える
        smeared, laid = getattr(self, "_smeared", False), None
        areas = self._touched_areas()
        if self.buffer is not None:
            # 線を描いた四角が分かっていれば、そこだけを重ねる（大きな絵で全面を重ねると、離すたびに数十ミリ秒止まった）
            area, self._buffer_rect = self._buffer_rect, None
            media, blend = self._media, self._stroke_blend()
            if media is not None and media.wet_edge > 0:
                # 水彩: 乾くときに縁へ色が溜まる。線を引き終えて乾く所なので、手を離したときに 1 回だけ掛ける
                radius = max(1.5, float(self.size) * 0.12)
                brush_media.wet_edge(self.buffer, area if area is not None else QRectF(self.buffer.rect()), media.wet_edge, radius)
                if area is not None:
                    pad = math.ceil(radius * 3) + 2
                    area = area.adjusted(-pad, -pad, pad, pad)
                areas = self._touched_areas(pad)
            box = None if area is None else area.toAlignedRect().intersected(self.buffer.rect())
            if by_hand and blend != "erase":
                if areas is None:
                    areas = [self.buffer.rect()]
                if smeared:
                    hand_ink.drew(layer, areas)   # 木炭がじかに引きずった所は、線を重ねる前に覚える
                passed = [hand_ink.alpha(self.buffer.copy(r)) > 0 for r in areas]
            if media is not None and media.layer_cap > 0 and blend == "normal":
                # 硬い鉛筆: 重ねても上限より濃くしない（線を重ねる前に、上限を超える分だけ線を薄める）
                brush_media.cap_layer(self._paint_target(), self.buffer, box, media.layer_cap,
                                      self.paint_opacity())
            if by_hand and blend != "erase":
                laid = self._laid(areas, passed)
            p = QPainter(self._paint_target())
            if self.selection is not None:
                p.setClipPath(self.selection_path())
            if box is not None:
                p.setClipRect(box, Qt.IntersectClip)
            p.setCompositionMode(BLEND_MODES[blend])
            p.setOpacity(self.paint_opacity())
            p.drawImage(0, 0, self.buffer)
            p.end()
            if box is not None:
                p = QPainter(self.buffer)
                p.setCompositionMode(QPainter.CompositionMode_Clear)
                p.fillRect(box, Qt.transparent)
                p.end()
                self._spare = self.buffer
            if getattr(self, "_smeared", False):
                # 木炭がじかに引きずった所の、選択範囲の外を元に戻す（消しゴム・指先と同じ）
                self._smeared = False
                if self.selection is not None and self._before_target() is not None:
                    self._keep_outside(self._before_target())
            it = self.items[self._paint_index()]
            it.buffer = None
            it.buffer_blend = "normal"
            it.buffer_mask = False
            it.update()
            self.buffer = None
            self._media = None
        elif self.selection is not None and self._before_target() is not None:
            self._keep_outside(self._before_target())
        if by_tool and layer is not None:
            hand_ink.brushed(layer, None if areas is None else reduce(QRect.united, areas, QRect()))
        elif by_hand:
            hand_ink.drew(layer, areas, laid)

    def _laid(self, areas: list, passed: list) -> list:
        """利用者の線の下書きが、これから areas の四角ごとにレイヤーへ置く濃さ（0〜255）。passed は線が通った画素。
        濃さの上限で薄めて何も置かない画素も、通ったことは 1 として残す"""
        import numpy as np
        k = self.paint_opacity()
        sel = self.selection_mask()
        out = []
        for r, through in zip(areas, passed):
            a = np.maximum(np.rint(hand_ink.alpha(self.buffer.copy(r)) * np.float32(k)), 1).astype(np.uint8)
            if sel is not None:
                part = np.frombuffer(sel.constBits(), np.uint8).reshape(sel.height(), sel.bytesPerLine())
                through = through & (part[r.top():r.bottom() + 1, r.left():r.right() + 1] > 127)
            out.append(np.where(through, a, np.uint8(0)))
        return out

    def _paint_whole(self, target: QImage, draw):
        """下書きを使わずに target へじかに描く（draw は QPainter を受ける）。前からあるレイヤーには、置いた濃さも覚える"""
        p = QPainter(target)
        draw(p)
        p.end()
        layer = self.layers[self.current]
        if layer.hand is not None and layer.hand.base is not None and not self.editing_mask():
            alone = blank(target.width(), target.height())
            p = QPainter(alone)
            draw(p)
            p.end()
            hand_ink.drew(layer, [alone.rect()], [hand_ink.alpha(alone)])

    def _keep_outside(self, before: QImage):
        """じかにレイヤーを変えた道具（消しゴム・ぼかし）の、選択範囲の外を元に戻す"""
        img = self._paint_target()
        outside = QPainterPath()
        outside.addRect(QRectF(img.rect()))
        inside = self.selection_path()
        p = QPainter(img)
        p.setClipPath(outside.subtracted(inside))
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(0, 0, before)
        p.end()
        self.items[self._paint_index()].update()

    def stroke(self, a: QPointF, b: QPointF, pressure: float = 1.0):
        """a から b まで今のブラシで描く。線の途中でなければ、その 1 区切りだけで線を描き終える"""
        alone = self.buffer is None and not self._direct()
        if alone:
            self.begin_stroke()
        carry = self.carry
        before = pressure if self._stroke_pressure is None else self._stroke_pressure
        if self._tail is not None and not alone:
            self._tail.append((QPointF(a), QPointF(b), before, pressure, self.stroke_len, carry))
        for i, (a2, b2) in enumerate(self._mirrored(a, b)):
            if i:
                self.carry = carry   # 折り返した線も同じ間隔で点を置く
            if self.tool == "blur":
                self.blur(a2, b2)
            elif self.tool == "smudge":
                self.smudge(a2, b2)
            else:
                self._paint(a2, b2, pressure, before)
        self._stroke_pressure = pressure
        self.stroke_len += ((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5
        if alone:
            self.end_stroke()

    # ---- 抜き（マウスの線の終わりを細くする） ----
    def _wants_exit(self) -> bool:
        """今の線に、離したあとで抜きを付けるか。マウスで、入りのある筆（Gペン・筆ペン）で、人の手で描いているときだけ。
        ペンタブレットは筆圧を抜いて自分で抜きを作る。下の色を取る・こする・混ぜる筆は、描き直すとレイヤーの色が二度変わるので外す"""
        m = self._media
        return (self.tool == "pen" and self.mouse_taper and not self._pen_input and m is not None and m.taper > 0
                and m.pickup <= 0 and m.smear <= 0 and m.mix <= 0 and getattr(self, "_tool_live", None) is None)

    def _apply_exit(self):
        """離したとき、線の終わりの taper × 太さの長さを、細くなる形に描き直す。
        描きながらでは線がどこで終わるか分からないので、作画ソフトの「抜き」と同じく離したあとに直す。
        描き直すのは、終わりの区切りが触る四角に掛かる区切りだけ。その区切りの前の間隔の端数と線の長さも控えから戻すので、
        四角の中の点は、抜きの無い所では前と同じ所に置かれる"""
        tail, self._tail = self._tail, None
        media = self._media
        if not tail or media is None or self.buffer is None or self.qs_shape is not None:
            return
        total = self.stroke_len
        size = float(self.size)
        reach = media.taper * size
        if total <= 1.0 or reach <= 0:
            return
        pad = size + 4

        def boxes(rec):
            a, b = rec[0], rec[1]
            return [QRectF(a2, b2).normalized().adjusted(-pad, -pad, pad, pad) for a2, b2 in self._mirrored(a, b)]
        start = total - reach
        area = QRectF()
        for rec in tail:
            if rec[4] + math.hypot(rec[1].x() - rec[0].x(), rec[1].y() - rec[0].y()) >= start:
                for r in boxes(rec):
                    area = area.united(r)
        if area.isEmpty():
            return
        first = next(i for i, rec in enumerate(tail) if any(r.intersects(area) for r in boxes(rec)))
        box = area.toAlignedRect().intersected(self.buffer.rect())
        keep, scratch = self.buffer, blank(self.buffer.width(), self.buffer.height())
        self.buffer = scratch
        try:
            for a, b, p0, p1, length, carry in tail[first:]:
                seg = math.hypot(b.x() - a.x(), b.y() - a.y())
                g0 = brush_media.taper_gain(total - length, size, media.taper)
                g1 = brush_media.taper_gain(total - length - seg, size, media.taper)
                self.carry, self.stroke_len = carry, length
                self._stroke_pressure = p0 * g0
                self.stroke(a, b, max(0.0, p1 * g1))
        finally:
            self.buffer = keep
            self.stroke_len = total
        p = QPainter(keep)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(box.topLeft(), scratch, box)
        p.end()
        if self._buffer_rect is not None:
            self._buffer_rect = self._buffer_rect.united(QRectF(box))
        self._touch(QRectF(box))
        self.items[self._paint_index()].update(QRectF(box))

    # ---- 入力の点の間を曲線でつなぐ ----
    def _trail_begin(self, pos: QPointF, pressure: float):
        """線の始めの点を覚える（始めの点そのものは、呼ぶ側が stroke で置いている）"""
        self._trail_timer.stop()
        self._trail, self._trail_tan = [(QPointF(pos), pressure)], None

    def _trail_add(self, pos: QPointF, pressure: float):
        """入力の次の点。1 つ前の区切りを、この点から分かる向きで曲線にして描く（今の区切りは次の点を待つ）"""
        from atelier.paint import drawing_assist as assist
        if not self._trail:
            self._trail_begin(pos, pressure)
            return
        last = self._trail[-1][0]
        if last == pos:
            self.stroke(pos, pos, pressure)   # 同じ所で筆圧だけ変わった（押し込んで点を太らせる）
            return
        self._trail.append((QPointF(pos), pressure))
        if len(self._trail) == 3:
            (p0, _r0), (p1, r1), (p2, _r2) = self._trail
            tan = assist.curve_tangent((p0.x(), p0.y()), (p1.x(), p1.y()), (p2.x(), p2.y()))
            self._curve(p0, p1, r1, self._trail_tan, tan)
            self._trail_tan = tan
            self._trail.pop(0)

    def _trail_flush(self):
        """待っていた最後の区切りを描く（手を離したとき、手を止めたとき）。続きは、今の点から新しく始める"""
        self._trail_timer.stop()
        if len(self._trail) == 2:
            (p0, _r0), (p1, r1) = self._trail
            self._curve(p0, p1, r1, self._trail_tan, None)
            self._trail, self._trail_tan = [(p1, r1)], None

    def _trail_pause(self):
        """入力が止まった。線を引いている途中なら、待っていた区切りを描く（線を終えたあとに時計が鳴っても描かない）"""
        if self.last is not None and self.qs_shape is None:
            self._trail_flush()
            self.items[self._paint_index()].update()
        else:
            self._trail_drop()

    def _trail_drop(self):
        self._trail_timer.stop()
        self._trail, self._trail_tan = [], None

    def _curve(self, a: QPointF, b: QPointF, pressure: float, ta, tb):
        """a から b までを曲線でつないで描く。筆圧は a での値（前の区切りの終わり）から pressure へなめらかに変える"""
        from atelier.paint import drawing_assist as assist
        pts, ks = assist.curve_points((a.x(), a.y()), (b.x(), b.y()), ta, tb)
        start = pressure if self._stroke_pressure is None else self._stroke_pressure
        prev = a
        for q, k in zip(pts, ks):
            cur = QPointF(*q)
            self.stroke(prev, cur, start + (pressure - start) * k)
            prev = cur

    def _scene_pos(self, e) -> QPointF:
        """入力の位置を、小数のまま絵の座標にする。画面の画素に丸めると、ペンタブレットの細かい位置が捨てられ、
        ゆっくり引いた線が画面の 1 画素ごとの階段になった"""
        return self.viewportTransform().inverted()[0].map(QPointF(e.position()))

    def axis_center(self) -> QPointF:
        if self.sym_center is not None:
            return QPointF(self.sym_center)
        w, h = self.size_px()
        return QPointF(w / 2, h / 2)

    def sym_maps(self) -> list:
        """対称の写し方。1 つ目は描いたそのまま、残りが軸の反対側（線対称は折り返し、点対称は中心の周りに半回転）"""
        same = [lambda q: QPointF(q)]
        if not self.symmetry or not self.layers:
            return same
        c = self.axis_center()
        cx, cy = c.x(), c.y()
        lr = lambda q: QPointF(2 * cx - q.x(), q.y())         # noqa: E731
        ud = lambda q: QPointF(q.x(), 2 * cy - q.y())         # noqa: E731
        pt = lambda q: QPointF(2 * cx - q.x(), 2 * cy - q.y())   # noqa: E731
        return same + {"lr": [lr], "ud": [ud], "both": [lr, ud, pt], "point": [pt]}[self.symmetry]

    def _mirrored(self, a: QPointF, b: QPointF) -> list:
        """対称のときは、軸の反対側に写した区切りも返す"""
        return [(m(a), m(b)) for m in self.sym_maps()]

    def set_symmetry(self, mode):
        """対称の形を決める。True は左右（前の「左右対称」の印と同じ）、False・"" は切る"""
        mode = "lr" if mode is True else "" if not mode else str(mode)
        if mode and mode not in SYMMETRY:
            raise ValueError(mode)
        self.symmetry = mode
        self._update_axis()
        self.view_changed.emit()

    def set_axis_center(self, pos: QPointF | None):
        """対称の軸を pos へ動かす（絵の外には出さない）。None で絵の真ん中に戻す"""
        if pos is not None and self.layers:
            w, h = self.size_px()
            pos = QPointF(min(max(pos.x(), 0.0), float(w)), min(max(pos.y(), 0.0), float(h)))
        self.sym_center = pos
        self._update_axis()

    def _update_axis(self):
        on = bool(self.symmetry) and bool(self.layers)
        self.mirror_item.setVisible(on)
        self.axis_handle.setVisible(on)
        if not on:
            return
        w, h = self.size_px()
        c = self.axis_center()
        path = QPainterPath()
        if self.symmetry in ("lr", "both", "point"):
            path.moveTo(c.x(), 0)
            path.lineTo(c.x(), h)
        if self.symmetry in ("ud", "both", "point"):
            path.moveTo(0, c.y())
            path.lineTo(w, c.y())
        self.mirror_item.setPath(path)
        self.axis_handle.setPos(c)

    def on_axis_handle(self, view_pos) -> bool:
        """画面の点 view_pos が、軸をつかむ丸の上か"""
        if not self.axis_handle.isVisible():
            return False
        d = self.mapFromScene(self.axis_center()) - view_pos
        return d.x() ** 2 + d.y() ** 2 <= (AXIS_GRIP + 3) ** 2

    def stroke_color(self) -> QColor:
        """今の線の色。虹色は線の長さで色相を回し、行き来は描く色と背景色の間を行き来する（太さの 20 倍の長さで 1 周）"""
        if self.color_mode not in COLOR_MODES[1:]:
            return self.opaque()
        t = self.stroke_len / max(60.0, self.size * 20.0)
        if self.color_mode == COLOR_MODES[1]:
            h, s, v, _ = self.color.getHsvF()
            return QColor.fromHsvF(round((max(h, 0.0) + t) % 1.0, 2), max(s, 0.6), max(v, 0.6))   # 色相は 1% 刻み（点の作り置きを増やしすぎない）
        k = round(1 - abs((t % 2.0) - 1.0), 2)   # 0→1→0 の三角の波
        a, b = self.color, self.bg_color
        return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * k, a.greenF() + (b.greenF() - a.greenF()) * k,
                               a.blueF() + (b.blueF() - a.blueF()) * k)

    def opaque(self) -> QColor:
        """描く色から透明度を除いた色。透明度は paint_opacity でまとめて掛ける（線の点ごとに掛けると重なりで濃くなる）"""
        c = QColor(self.color)
        c.setAlpha(255)
        return c

    def paint_opacity(self) -> float:
        """線・形・塗りを重ねるときの濃さ。ブラシの濃さと、色の欄の透明度を掛けた値"""
        return self.brush_opacity * self.color.alphaF()

    def _paint(self, a: QPointF, b: QPointF, pressure: float, pressure_from: float | None = None):
        if self.tool == "pen" and self.brush.mix > 0:
            self._mix(a, b, pressure, pressure_from)
            return
        erase = self.tool == "eraser"
        target = self._paint_target() if erase else self.buffer
        if self.tool == "spray":
            dirty = self.spray(target, b, pressure)
        else:
            brush = self.brushes["消しゴム"] if erase and self.brush.name != "消しゴム" else self.brush
            size = self.size * (2 if erase and brush is not self.brush else 1)
            color = QColor(0, 0, 0) if erase else self.stroke_color()
            media = None if erase else self._media
            seg = math.hypot(b.x() - a.x(), b.y() - a.y())
            if media is not None and media.taper > 0:
                # Gペンの入り: 描き始めは細い先から太くなる（筆圧の無いマウスでも入りが出る）
                # 倍率は区切りの中の道のりごとに掛ける（両端に掛けて間を結ぶと、長い区切りで線の真ん中まで細くなった）
                begun, taper = self.stroke_len, media.taper

                def gain(t, begun=begun, size=size, taper=taper):
                    return brush_media.taper_gain(begun + t, size, taper)
            else:
                gain = None
            if media is not None and media.pickup > 0 and getattr(self, "_tool_live", None) is None:
                # 筆が下の色を取るのは人の手の線だけ。道具の作業（AI）は手本の色を 1 色で置く。取り込んだ色が手本からずれると、
                # 道具の作業がずれた色を誤りとみて消しゴムを出し、その縁で前の工程の塗りを削った（test_pro_eraser_keeps_work）
                color = self._picked(color, b, size, seg, media.pickup)
            if media is not None and media.wash and self.buffer is not None:
                # 1 本の中で濃さを足さない: 区切りの点を別の下書きに描いて上限で抑え、線の下書きへ濃い方を取って重ねる
                if self._wash is None or self._wash.size() != self.buffer.size():
                    self._wash = blank(self.buffer.width(), self.buffer.height())
                load = brush_media.water_load(self.stroke_len + seg, size, media.dry_out)
                # 点は流量 1 で置く（濃さは上限が決める）。区切りの点だけを描く下書きなので、流量の小さな点では
                # 区切りの中の点の数で濃さが変わり、線が薄く、むらになった
                if getattr(self, "_wash_brush", (None, None))[0] is not brush:
                    from dataclasses import replace
                    self._wash_brush = (brush, replace(brush, flow=1.0))
                dirty, self.carry = stamp(self._wash, self._wash_brush[1], self.dabs, a, b, size, color, pressure, self.carry,
                                          pressure_from=pressure_from, gain=gain)
                # 水が減ると薄くなり、紙の凸だけに付いてかすれる（鉛筆の紙の目と同じ向き）
                dry = (1.0 - load) / 0.65                 # 0（たっぷり）〜1（尽きた）
                # dry_fade が小さい画材（筆ペンの墨）は、尽きても薄まらずに紙の凸にだけ黒く残る（かすれ）
                ceiling = brush.max_alpha * (1.0 - media.dry_fade * (1.0 - load))
                brush_media.wash_merge(target, self._wash, dirty, ceiling, brush.grain + 0.9 * dry,
                                       media.granulation)
            else:
                dirty, self.carry = stamp(target, brush, self.dabs, a, b, size, color, pressure, self.carry, erase=erase,
                                          pressure_from=pressure_from, gain=gain)
                if not erase and (brush.grain > 0 or brush.max_alpha < 1.0):
                    # 鉛筆・色鉛筆は紙の凸にだけ付く（凹は何度なぞっても白く残る）。点ごとの乱数では重なりで消えた。
                    # 色鉛筆は 1 本の線では透ける（brush.apply_tooth）。木炭・パステルは粗い粒の紙の目
                    apply_tooth(target, dirty, brush.grain, brush.max_alpha, brush.coarse)
            if media is not None and media.smear > 0 and seg > 0 and getattr(self, "_tool_live", None) is None:
                # 木炭のこすれ: 前に描いた粉を、筆の進む向きへ引きずる（じかにレイヤーを変える）。人の手の線だけ
                # （道具の作業（AI）は手本どおりに置く。塗り込みの筆と同じ決まり）
                box = brush_media.smear(self._paint_target(), a, b, size * 0.9, media.smear)
                if box is not None:
                    self._smeared = True
                    self._touch(QRectF(*box))
                    self.items[self._paint_index()].update(QRectF(*box))
        if not erase and getattr(self, "_tool_aim", None) is not None and self.buffer is not None:
            self._tool_aim.hold(self.buffer, self._paint_target(), dirty, self.color.getRgb()[:3])
        if not erase and self._buffer_rect is not None:
            self._buffer_rect = self._buffer_rect.united(dirty)
        self._touch(dirty)
        self.items[self._paint_index()].update(dirty)   # 線を引いた四角だけ描き直す

    def _mix(self, a: QPointF, b: QPointF, pressure: float, pressure_from: float | None = None):
        """馴染ませ: a から b まで点を並べ、筆に取った色となぞった所の色を混ぜる（色は置かない。じかにレイヤーを変える）"""
        brush = self.brush
        img = self._paint_target()
        p0 = pressure if pressure_from is None else pressure_from
        dist = math.hypot(b.x() - a.x(), b.y() - a.y())
        carried = getattr(self, "_mix_carried", None)
        x0 = y0 = None
        x1 = y1 = 0
        t = self.carry
        if dist == 0:
            t = 0.0
        while t <= dist:
            k = t / dist if dist > 0 else 1.0
            pr = p0 + (pressure - p0) * k
            d = self.size * pressure_width(brush, pr)
            strength = brush.flow * (max(0.05, pr) if brush.opacity_pressure else 1.0) * self.brush_opacity
            carried, box = brush_media.mix_dab(img, a.x() + (b.x() - a.x()) * k, a.y() + (b.y() - a.y()) * k, d,
                                               brush.hardness, strength, brush.mix, carried)
            if box is not None:
                x0 = box[0] if x0 is None else min(x0, box[0])
                y0 = box[1] if y0 is None else min(y0, box[1])
                x1, y1 = max(x1, box[0] + box[2]), max(y1, box[1] + box[3])
            t += max(0.5, d * brush.spacing)
            if dist == 0:
                break
        self.carry = max(0.0, t - dist)
        self._mix_carried = carried
        if x0 is not None:
            self._touch(QRectF(x0, y0, x1 - x0, y1 - y0))
            self.items[self._paint_index()].update(QRectF(x0, y0, x1 - x0, y1 - y0))

    def _picked(self, color: QColor, at: QPointF, size: float, seg: float, pickup: float) -> QColor:
        """塗り込みの筆の色。筆に残っている色へ、at の下に塗ってある色を、塗ってある濃さと動いた長さに応じて取り込む。
        取り込んだ色は少しずつ選んだ色へ戻る（絵の具を筆に足し続けるので、下の色だけにはならない）"""
        held = QColor(color) if self._load_color is None else self._load_color
        under, cover = brush_media.picked_color(self._paint_target(), at.x(), at.y(), size * 0.35)
        step = min(1.0, seg / max(1.0, size * 0.5)) if seg > 0 else 0.25
        r, g, b_ = held.redF(), held.greenF(), held.blueF()
        if under is not None:
            k = pickup * cover * step
            r, g, b_ = r + (under.redF() - r) * k, g + (under.greenF() - g) * k, b_ + (under.blueF() - b_) * k
        back = 0.12 * step                          # 選んだ色へ戻る割合
        r, g, b_ = r + (color.redF() - r) * back, g + (color.greenF() - g) * back, b_ + (color.blueF() - b_) * back
        # 色は 1/64 刻みにそろえる（区切りごとに違う色の点を作り置きして、点の作り置きが膨らまないように）
        q = lambda v: min(255, int(round(v * 63)) * 255 // 63)   # noqa: E731
        self._load_color = QColor(q(r), q(g), q(b_))
        return self._load_color

    def spray(self, target: QImage, pos: QPointF, pressure: float = 1.0) -> QRectF:
        """スプレー。太さを半径にした円の中に細かな点を散らす（中ほど多い）。筆圧が強いほど点が多い"""
        import math
        import random
        r = max(2.0, float(self.size))
        n = max(6, int(r * 1.5 * max(0.2, pressure)))
        p = QPainter(target)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.stroke_color())
        dot = max(0.6, r / 30)
        for _ in range(n):
            d = r * random.random() ** 0.8
            ang = random.random() * 2 * math.pi
            p.drawEllipse(QPointF(pos.x() + d * math.cos(ang), pos.y() + d * math.sin(ang)), dot, dot)
        p.end()
        return QRectF(pos.x() - r - 2, pos.y() - r - 2, r * 2 + 4, r * 2 + 4)

    def smudge(self, a: QPointF, b: QPointF):
        """指先。a の所の絵をつまんで b へ引きずり、色を伸ばす（ぼかしと同じく、じかにレイヤーを変える）。
        つまんだ絵は縁のやわらかい丸で重ねる。縁のくっきりした丸で重ねると、引きずった跡が丸の縁の縞になった"""
        import numpy as np
        img = self._paint_target()
        r = max(2, int(self.size) // 2)
        d = 2 * r
        mask = brush_media.mix_mask(d, 0.3) * (0.6 * self.brush_opacity)
        dist = math.hypot(b.x() - a.x(), b.y() - a.y())
        n = max(1, int(dist / max(1.0, r / 3)))
        buf = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
        W, H = img.width(), img.height()
        dirty = QRect()
        prev = a
        for k in range(1, n + 1):
            t = k / n
            cur = QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)
            sx, sy = int(round(prev.x())) - r, int(round(prev.y())) - r
            dx, dy = int(round(cur.x())) - r, int(round(cur.y())) - r
            # つまむ所と置く所の両方が絵の中にある範囲だけを使う
            lo_x, lo_y = max(0, -sx, -dx), max(0, -sy, -dy)
            hi_x, hi_y = min(d, W - sx, W - dx), min(d, H - sy, H - dy)
            if hi_x > lo_x and hi_y > lo_y:
                src = buf[sy + lo_y:sy + hi_y, sx + lo_x:sx + hi_x].astype(np.float32)
                dst = buf[dy + lo_y:dy + hi_y, dx + lo_x:dx + hi_x]
                m = mask[lo_y:hi_y, lo_x:hi_x, None]
                dst[...] = np.clip(np.rint(dst + (src - dst) * m), 0, 255).astype(np.uint8)
                dirty = dirty.united(QRect(dx + lo_x, dy + lo_y, hi_x - lo_x, hi_y - lo_y))
            prev = cur
        # 選択範囲の外は、手を離したときに元へ戻す（end_stroke の _keep_outside。区切りごとに戻すと全面を描き直して重い）
        self._touch(QRectF(dirty))
        self.items[self._paint_index()].update(QRectF(dirty))

    def place_text(self, pos: QPointF, text: str, px: int | None = None):
        """文字の道具。押した所を左上にして、描く色で文字を置く（大きさは太さの 4 倍、最小 8 画素）"""
        if not text or not self.layers:
            return
        from PySide6.QtGui import QFont
        self.snapshot()

        def draw(p):
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.TextAntialiasing)
            if self.selection is not None:
                p.setClipPath(self.selection_path())
            f = QFont()
            f.setPixelSize(px or max(8, self.size * 4))
            p.setFont(f)
            p.setPen(self.opaque())
            p.setOpacity(self.paint_opacity())
            p.drawText(QRectF(pos.x(), pos.y(), 1e5, 1e5), Qt.AlignLeft | Qt.AlignTop, text)
        self._paint_whole(self.layers[self.current].image, draw)
        self.items[self.current].update()
        self.used_color.emit()
        self.changed.emit()
        self.stroke_done.emit()

    def steadied(self, pos: QPointF) -> QPointF:
        """手ぶれ補正。カーソルに少し遅れてついていく点を返す（強さ n で 1/(n+1) ずつ近づく）"""
        if self.stabilizer <= 0 or self.steady is None:
            self.steady = QPointF(pos)
            self._steady_in = QPointF(pos)
            return pos
        # 入力が進んだ長さ（画面の画素）だけ寄せる。前は入力の 1 点ごとに同じ割合で寄せたので、点の多いペンタブレットと
        # 点の少ないマウスで遅れが 10 倍以上違い、強さ 50 の円はマウスで半径が 21 画素縮んだ（ペンタブレットでは 2 画素）
        prev = getattr(self, "_steady_in", None) or self.steady
        ds = math.hypot(pos.x() - prev.x(), pos.y() - prev.y()) * max(0.01, self.zoom())
        self._steady_in = QPointF(pos)
        k = 1.0 - math.exp(-ds / (self.stabilizer * STABILIZER_PX))
        self.steady = QPointF(self.steady.x() + (pos.x() - self.steady.x()) * k, self.steady.y() + (pos.y() - self.steady.y()) * k)
        return QPointF(self.steady)

    # ---- 描く補助: Shift の固定・定規・形の補正 ----
    def constrained(self, a: QPointF, b: QPointF) -> QPointF:
        """図形の道具の終わりの点に、Shift の固定（直線・正多角形は 15 度ごと、四角は正方形、楕円は正円）と、直線への定規を掛ける"""
        from atelier.paint import drawing_assist as assist
        if self.tool == "line" and self.ruler and not self.shift:
            return QPointF(*assist.ruler_snap(self.ruler, (a.x(), a.y()), self._ruler_tuple(), (b.x(), b.y())))
        if not self.shift:
            return b
        if self.tool in ("line", "regpoly", "gradient", "polyshape"):
            return QPointF(*assist.snap_angle((a.x(), a.y()), (b.x(), b.y())))
        if self.tool in ("rect", "ellipse"):
            return QPointF(*assist.square_end((a.x(), a.y()), (b.x(), b.y())))
        return b

    def _ruler_tuple(self) -> list:
        return [(q.x(), q.y()) for q in self.ruler_pts]

    def set_ruler(self, kind: str):
        """定規を決める。"" で切る。同じ意味の点（中心どうし）の定規に替えたら点を残し、違えばその定規の初めの所に置く"""
        from atelier.paint.drawing_assist import RULERS
        kind = kind or ""
        if kind and kind not in RULERS:
            raise ValueError(kind)
        group = {"parallel": "dir", "persp2": "vp2"}.get(kind, "center") if kind else ""
        if kind and self.layers and (group != self._ruler_group or not self.ruler_pts):
            w, h = self.size_px()
            if group == "dir":
                self.ruler_pts = [QPointF(w * 0.3, h * 0.5), QPointF(w * 0.7, h * 0.5)]
            elif group == "vp2":
                self.ruler_pts = [QPointF(w * 0.05, h * 0.4), QPointF(w * 0.95, h * 0.4)]
            else:
                self.ruler_pts = [QPointF(w / 2, h / 2)]
        if kind:
            self._ruler_group = group
        self.ruler = kind
        self._update_ruler()
        self.view_changed.emit()

    _ruler_group = ""

    def set_ruler_point(self, i: int, pos: QPointF | None):
        """定規の i 番目の点を動かす（None で初めの所に戻す）"""
        if pos is None:
            self.ruler_pts = []
            self.set_ruler(self.ruler)
            return
        if 0 <= i < len(self.ruler_pts):
            self.ruler_pts[i] = QPointF(pos)
            self._update_ruler()

    def _update_ruler(self):
        on = bool(self.ruler) and bool(self.layers)
        for i, hd in enumerate(self.ruler_handles):
            vis = on and i < len(self.ruler_pts)
            hd.setVisible(vis)
            if vis:
                hd.setPos(self.ruler_pts[i])
        self.viewport().update()

    def on_ruler_handle(self, view_pos) -> int:
        """画面の点 view_pos が定規の点の丸の上なら、その番号。上でなければ -1"""
        for i, hd in enumerate(self.ruler_handles):
            if hd.isVisible():
                d = self.mapFromScene(hd.pos()) - view_pos
                if d.x() ** 2 + d.y() ** 2 <= (AXIS_GRIP + 3) ** 2:
                    return i
        return -1

    def _draw_guides(self, painter):
        """定規の案内の線を、絵の中だけに薄く描く"""
        from atelier.paint.drawing_assist import ruler_guides
        w, h = self.size_px()
        painter.save()
        painter.setClipRect(QRectF(0, 0, w, h))
        painter.setPen(QPen(QColor(34, 170, 90, 110), 0, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        for g in ruler_guides(self.ruler, self._ruler_tuple(), w, h):
            if g[0] == "circle":
                painter.drawEllipse(QPointF(g[1], g[2]), g[3], g[3])
            else:
                painter.drawLine(QPointF(g[0], g[1]), QPointF(g[2], g[3]))
        painter.restore()

    def assisted(self, pos: QPointF) -> QPointF:
        """なぞる道具の今の所を、定規に沿わせる。パース 2 点は少し動かしてから向きを決める"""
        if not self.ruler or self.stroke_start is None or not self.ruler_pts:
            return pos
        from atelier.paint import drawing_assist as assist
        a = (self.stroke_start.x(), self.stroke_start.y())
        now = (pos.x(), pos.y())
        if self.ruler == "persp2" and self.ruler_dir is None:
            if (pos - self.stroke_start).manhattanLength() < 6 / max(0.01, self.zoom()):
                return QPointF(self.stroke_start)   # 向きが決まるまでは始めの所から動かさない
            self.ruler_dir = assist.ruler_direction("persp2", a, self._ruler_tuple(), now)
        return QPointF(*assist.ruler_snap(self.ruler, a, self._ruler_tuple(), now, self.ruler_dir))

    def quick_shape(self) -> bool:
        """描いている線を止めたとき、形（直線・円・楕円・四角・三角）に見えれば、その形に描き直す。
        整える前の線は残し、離したあとの元に戻すで、整える前の線に戻せる"""
        if self.last is None or self.buffer is None or self.qs_shape is not None or self.tool != "pen":
            return False
        from atelier.paint import drawing_assist as assist
        shape = assist.recognize(self.qs_points, min_size=max(12.0, 3 * self.size))
        if shape is None:
            return False
        self._trail_drop()
        self.qs_raw = self.buffer.copy()
        self.buffer.fill(Qt.transparent)
        self.carry = 0.0
        self._stroke_pressure = None
        pts = [QPointF(*q) for q in assist.shape_points(shape)]
        for a, b in zip(pts, pts[1:]):
            self.stroke(a, b, self.pressure)
        self.qs_shape = shape
        self.items[self.current].update()
        self.shaped.emit(assist.SHAPE_NAMES[shape[0]])
        return True

    def _end_brush(self, pos: QPointF | None):
        """なぞる線を離したとき。手ぶれ補正で遅れた分を離した所まで引き、整えた形は 2 段の元に戻すにして置く"""
        self.qs_timer.stop()
        if self.qs_shape is None and pos is not None and self.stabilizer > 0 and self.last is not None:
            # 手ぶれ補正で、線の終わりが離した所まで届かずに短く切れていた
            end = self.assisted(pos)
            if (end - self.last).manhattanLength() > 0.01:
                self._brush_to(end)
        if self.qs_shape is None:
            self._trail_flush()
        self._trail_drop()
        if self._tail is not None:
            self._apply_exit()
        if self.qs_shape is not None and self.qs_raw is not None and self.undo_stack and self.undo_stack[-1][0] == "one":
            before, hand = self.undo_stack[-1][2:4]
            shaped, self.buffer = self.buffer, self.qs_raw
            self.items[self.current].buffer = self.buffer
            self.end_stroke()                    # 1 段目: 整える前の線
            self.snapshot()
            self.undo_names[-1] = "形を整える"
            self.layers[self.current].image, self.layers[self.current].hand = before.copy(), hand
            self.items[self.current].sync()
            self.buffer = shaped
            self.items[self.current].buffer = shaped
        self.end_stroke()
        self.qs_shape, self.qs_raw, self.qs_points = None, None, []
        self.stroke_start, self.ruler_dir = None, None

    # ---- 多角形の図形 ----
    def _shape_preview(self, closing: QPointF | None = None):
        path = QPainterPath()
        if self.shape_points:
            path.moveTo(self.shape_points[0])
            for q in self.shape_points[1:]:
                path.lineTo(q)
            if closing is not None:
                path.lineTo(closing)
        self.sel_item.setVisible(False)
        self.sel_path_item.setPath(path)
        self.sel_path_item.setVisible(bool(self.shape_points))

    def finish_shape(self) -> bool:
        """多角形の図形を閉じて描く（ダブルクリック、Enter、始めの角を押す）。角が 3 つ未満なら描かずにやめる"""
        pts, self.shape_points = self.shape_points, []
        self.sel_path_item.setVisible(False)
        self.set_selection(self.selection, self.selection_shape)
        if len(pts) < 3 or not self.layers:
            return False
        layer = self.layers[self.current]
        if not layer.visible or layer.locked:   # 角を置いたあとにロック・非表示にした、または別のレイヤーへ移った（#576）
            self.refused.emit(f"「{layer.name}」は{'隠して' if not layer.visible else 'ロックして'}いるので描けません。"
                              "レイヤーの欄で出すか、ロックを外すか、ほかのレイヤーを選んでください")
            return False
        self.used_color.emit()
        self.snapshot()

        def draw(p):
            p.setRenderHint(QPainter.Antialiasing)
            if self.selection is not None:
                p.setClipPath(self.selection_path())
            p.setOpacity(self.paint_opacity())
            p.setPen(QPen(self.opaque(), self.size, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(self.opaque() if self.fill_shapes else Qt.NoBrush)
            for m in self.sym_maps():
                p.drawPolygon(QPolygonF([m(q) for q in pts]))
        self._paint_whole(self.layers[self.current].image, draw)   # 控えを積むときに、描く先が新しいレイヤーに替わることがある
        self.items[self.current].update()
        self.stroke_done.emit()
        return True

    def pick(self, pos: QPointF):
        x, y = int(pos.x()), int(pos.y())
        w, h = self.size_px()
        if 0 <= x < w and 0 <= y < h:
            c = self.flatten(QRect(x, y, 1, 1)).pixelColor(0, 0)   # 押した 1 画素だけを重ねる（全体を重ねると 1 回 0.1 秒かかった）
            c.setAlpha(255)
            self.color = c
            self.color_picked.emit(c)

    def fill(self, pos: QPointF, tolerance: int = 24):
        """見えている絵で色の近い続きの範囲を、今のレイヤーに塗る"""
        import numpy as np
        x, y = int(pos.x()), int(pos.y())
        w, h = self.size_px()
        if not (0 <= x < w and 0 <= y < h):
            return
        src = self.flatten().convertToFormat(QImage.Format_RGBA8888)
        arr = np.frombuffer(src.constBits(), np.uint8).reshape(h, src.bytesPerLine() // 4, 4)[:, :w].astype(np.int16)
        near = _near_color(arr, arr[y, x], tolerance)
        mask = np.zeros((h, w), bool)
        stack = [(x, y)]
        while stack:
            cx, cy = stack.pop()
            if mask[cy, cx] or not near[cy, cx]:
                continue
            # 1 行ずつ左右へ広げる。続きの端は配列で探す（1 画素ずつ Python で進めると、1200×1600 の白い絵で 0.8 秒かかった）
            open_row = near[cy] & ~mask[cy]
            stop = np.flatnonzero(~open_row[:cx][::-1])
            lx = cx - int(stop[0]) if stop.size else 0
            stop = np.flatnonzero(~open_row[cx + 1:])
            rx = cx + int(stop[0]) if stop.size else w - 1
            mask[cy, lx:rx + 1] = True
            for ny in (cy - 1, cy + 1):
                if 0 <= ny < h:
                    row = near[ny, lx:rx + 1] & ~mask[ny, lx:rx + 1]
                    starts = np.flatnonzero(row & np.concatenate(([True], ~row[:-1])))   # 続きの始まりだけ積む
                    stack.extend((lx + int(k), ny) for k in starts)
        edge, part = self._fill_edge(arr, mask, (x, y))
        sel = self.selection_mask()
        if sel is not None:
            keep = np.frombuffer(sel.constBits(), np.uint8).reshape(h, sel.bytesPerLine())[:, :w] > 127
            mask &= keep
            edge &= keep
        self.snapshot()
        c = self.opaque()
        c.setAlphaF(self.paint_opacity())
        paint = np.zeros((h, w, 4), np.uint8)
        paint[mask] = (c.red(), c.green(), c.blue(), c.alpha())
        overlay = QImage(paint.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
        p = QPainter(self._current_target())
        p.drawImage(0, 0, overlay)
        p.end()
        laid = paint[..., 3].copy()   # 塗った濃さ
        if edge.any():
            laid[edge] = self._fill_under_edge(edge, part, arr[y, x, :3], c)
        layer = self.layers[self.current]
        if layer.hand is not None and not self.editing_mask():
            hand_ink.drew(layer, [QRect(0, 0, w, h)], [laid])
        self.items[self.current].update()

    FILL_EDGE = 4   # 塗りを線の薄い縁へ伸ばす幅の上限（画素）

    def _fill_edge(self, arr, mask, seed):
        """塗る範囲 mask の外側の、線の薄い縁（アンチエイリアスの画素）を探す。返すのは縁の画素と、その画素に残っている
        押した所の色の割合（0〜1）。色の近さだけで塗ると、線の縁の薄い画素が塗られずに、線の内側に白い輪が残った。
        縁は、塗る範囲から押した所の色との差が増える向きにだけたどる（細い線を越えて向こう側へは伸ばさない）"""
        import numpy as np
        h, w = mask.shape
        ys, xs = np.nonzero(mask)
        if ys.size == 0:
            return np.zeros_like(mask), np.zeros(mask.shape, np.float32)
        k = self.FILL_EDGE
        y0, y1, x0, x1 = max(0, ys.min() - k - 1), min(h, ys.max() + k + 2), max(0, xs.min() - k - 1), min(w, xs.max() + k + 2)
        diff = _color_diff(arr[y0:y1, x0:x1], arr[seed[1], seed[0]])   # 押した所の色との差（透明度も見る）
        far = np.int16(32767)

        def around(a, fill, pick):
            """上下左右の隣の値を pick（最小か最大）でまとめる"""
            q = np.pad(a, 1, constant_values=fill)
            return pick(pick(q[:-2, 1:-1], q[2:, 1:-1]), pick(q[1:-1, :-2], q[1:-1, 2:]))
        top = diff.copy()   # 近く（縁の幅の中）でいちばん差の大きい所。線の芯の色との差にあたる
        for _ in range(k):
            top = np.maximum(top, around(top, 0, np.maximum))
        part = np.clip(1.0 - diff / np.maximum(top, 1), 0.0, 1.0).astype(np.float32)
        inside = mask[y0:y1, x0:x1].copy()
        level = np.where(inside, diff, far)
        grown = np.zeros_like(inside)
        for _ in range(k):
            low = around(level, far, np.minimum)
            step = ~inside & (low <= diff) & (low < far) & (part > 0)
            if not step.any():
                break
            inside |= step
            grown |= step
            level[step] = diff[step]
        edge = np.zeros_like(mask)
        edge[y0:y1, x0:x1] = grown
        full = np.zeros(mask.shape, np.float32)
        full[y0:y1, x0:x1] = part
        return edge, full

    def _fill_under_edge(self, edge, part, seed_rgb, color: QColor):
        """線の薄い縁の画素へ、塗る色を線の下に入れる。
        - 今のレイヤーのその画素が不透明なら（線を同じ不透明の絵に描いた）、押した所の色の分だけを塗る色に入れ替える
        - 半透明なら（透明なレイヤーに描いた線の縁）、線の下に塗る色を敷く
        - 透明で、上のレイヤーに線があるなら、線の下に塗る色を敷く。上に何も無ければ（線が下のレイヤー）、残っている割合だけ塗る
          （全部塗ると、下の線の縁を塗りつぶして線が細く角ばる）
        返りは、縁の画素ごとに塗った濃さ（0〜255）"""
        import numpy as np
        img = self.layers[self.current].image
        h, w = edge.shape
        buf = np.frombuffer(img.bits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w]   # 前乗算の青・緑・赤・濃さ
        above = np.zeros((h, w), np.float32)
        if any(layer.visible for layer in self.layers[self.current + 1:]):
            top = blank(w, h)
            q = QPainter(top)
            for layer in self.layers[self.current + 1:]:
                if layer.visible:
                    q.setOpacity(layer.opacity)
                    q.drawImage(0, 0, layer.image)
            q.end()
            above = np.frombuffer(top.constBits(), np.uint8).reshape(h, top.bytesPerLine() // 4, 4)[:, :w, 3].astype(np.float32) / 255
        px = buf[edge].astype(np.float32) / 255            # 縁の画素だけ取り出す
        a_own, a_part, a_above = px[:, 3], part[edge], above[edge]
        fill = np.array([color.blue(), color.green(), color.red()], np.float32) / 255
        seed = np.array([seed_rgb[2], seed_rgb[1], seed_rgb[0]], np.float32) / 255
        strength = color.alphaF()
        solid = a_own >= 0.99
        out = px.copy()
        # 不透明の画素: 押した所の色の分を、塗る色に入れ替える
        swap = (strength * a_part)[:, None] * (fill - seed)[None, :]
        out[solid, :3] = np.clip(px[solid, :3] + swap[solid], 0.0, 1.0)
        # それ以外: 今ある色の下に、塗る色を敷く
        cover = np.where((a_own > 0.02) | (a_above > 0.02), 1.0, a_part) * strength
        under = (1.0 - a_own) * cover
        soft = ~solid
        out[soft, :3] = px[soft, :3] + under[soft, None] * fill[None, :]
        out[soft, 3] = a_own[soft] + under[soft]
        buf[edge] = np.rint(np.clip(out, 0.0, 1.0) * 255).astype(np.uint8)
        return np.rint(np.where(solid, strength * a_part, under) * 255).astype(np.uint8)

    def blur(self, a: QPointF, b: QPointF):
        """なぞった所をぼかす。筆の大きさの円の中を、縮めて戻した絵で置き換える"""
        img = self._paint_target()
        r = max(2, self.size // 2)
        n = max(1, int(((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5 / max(1, r / 2)))
        dirty = QRect()
        p = QPainter(img)
        if self.selection is not None:
            p.setClipPath(self.selection_path())
        for k in range(n + 1):
            t = k / n
            x, y = int(a.x() + (b.x() - a.x()) * t), int(a.y() + (b.y() - a.y()) * t)
            box = QRect(x - r, y - r, r * 2, r * 2).intersected(img.rect())
            if box.isEmpty():
                continue
            part = img.copy(box)
            small = part.scaled(max(1, box.width() // 4), max(1, box.height() // 4), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            soft = small.scaled(box.width(), box.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            path = QPainterPath()
            path.addEllipse(QRectF(box))
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            p.setOpacity(0.5 * self.brush_opacity)
            p.drawImage(box.topLeft(), soft)
            p.restore()
            dirty = dirty.united(box)
        p.end()
        self._touch(QRectF(dirty))
        self.items[self._paint_index()].update(QRectF(dirty))

    # ---- 押して離すまでで決まる道具 ----
    def set_selection(self, rect: QRect | None, shape: QPainterPath | None = None):
        """選択範囲を決める。shape を渡すと投げなわ・多角形の形にし、rect はその外の四角にする"""
        w, h = self.size_px()
        if shape is not None:
            whole = QPainterPath()
            whole.addRect(QRectF(0, 0, w, h))
            shape = shape.intersected(whole)
            rect = shape.boundingRect().toAlignedRect()
        if rect is not None:
            rect = rect.normalized().intersected(QRect(0, 0, w, h))
            if rect.width() < 2 or rect.height() < 2:
                rect, shape = None, None
        self.selection = rect
        self.selection_shape = shape if rect is not None else None
        self.poly_points = []
        self.sel_item.setVisible(rect is not None and shape is None)
        self.sel_path_item.setVisible(rect is not None and shape is not None)
        if rect is not None and shape is None:
            self.sel_item.setRect(QRectF(rect))
        if rect is not None and shape is not None:
            self.sel_path_item.setPath(shape)

    def change_selection(self, rect: QRect | None, shape: QPainterPath | None = None):
        """人が選択範囲を変えた（選ぶ道具・全部を選ぶ・選択を解除）。元に戻すに 1 手積んでから変える。
        前は選択範囲が元に戻すに入らず、選び直すと前の選択に戻れなかった"""
        before = (None if self.selection is None else QRect(self.selection),
                  None if self.selection_shape is None else QPainterPath(self.selection_shape))
        self.set_selection(rect, shape)
        after = (self.selection, self.selection_shape)
        same = before[0] == after[0] and (before[1] is None) == (after[1] is None) and \
            (before[1] is None or before[1] == after[1])
        if not same:
            self._push(("sel",) + before)

    def selection_path(self) -> QPainterPath:
        """選択範囲の形。四角でも投げなわでも、描く道具はこの形で切り抜く"""
        if self.selection_shape is not None:
            return QPainterPath(self.selection_shape)
        path = QPainterPath()
        if self.selection is not None:
            path.addRect(QRectF(self.selection))
        return path

    @staticmethod
    def _points_shape(pts: list) -> QPainterPath | None:
        if len(pts) < 3:
            return None
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(q) for q in pts]))
        path.closeSubpath()
        return path

    def finish_polygon(self) -> bool:
        """多角形の選択を閉じる（ダブルクリック、Enter、始めの角を押す）。角が 3 つ未満なら閉じずに捨てる"""
        shape = self._points_shape(self.poly_points)
        self.poly_points = []
        if shape is None:
            self.set_selection(self.selection, self.selection_shape)   # 前の選択の見た目に戻す
            return False
        self.change_selection(None, shape)
        self.stroke_done.emit()
        return self.selection is not None

    def _show_points(self, pts: list, closing: QPointF | None = None):
        path = QPainterPath()
        if pts:
            path.moveTo(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            if closing is not None:
                path.lineTo(closing)
        self.sel_item.setVisible(False)
        self.sel_path_item.setPath(path)
        self.sel_path_item.setVisible(True)

    def selection_mask(self) -> QImage | None:
        """四角の選択範囲を、直す所の形（白が直す所）にする。選択が無ければ None"""
        if self.selection is None or self.selection.isEmpty():
            return None
        w, h = self.size_px()
        m = QImage(w, h, QImage.Format_Grayscale8)
        m.fill(0)
        q = QPainter(m)
        q.fillPath(self.selection_path(), QColor("white"))
        q.end()
        return m

    def select_all(self):
        w, h = self.size_px()
        self.change_selection(QRect(0, 0, w, h))

    # ---- 赤ペンの丸・四角・全体、自動選択 ----
    def set_redpen_shape(self, shape: str):
        self.redpen_shape = shape if shape in ("free", "ellipse", "rect", "auto") else "free"

    def _shape_drag(self, pos: QPointF):
        r = QRectF(self._shape_from, pos).normalized()
        path = QPainterPath()
        if self.tool == "redpen" and self.redpen_shape == "ellipse":
            path.addEllipse(r)
        else:
            path.addRect(r)   # 四角、自動選択で囲む四角
        self.redpen.set_preview(path)

    def _shape_end(self, pos: QPointF):
        """丸・四角は引いた形を印にする。自動選択は、押しただけなら押した所、引いたら引いた四角を模型に渡す"""
        a, self._shape_from = self._shape_from, None
        self.redpen.set_preview(None)
        r = QRectF(a, pos).normalized()
        small = r.width() < 4 and r.height() < 4
        auto = self.tool == "autosel" or self.redpen_shape == "auto"
        if auto:
            target = "select" if self.tool == "autosel" else "redpen"
            if small:
                self.autosel_wanted.emit((a.x(), a.y()), None, target)
            else:
                self.autosel_wanted.emit(None, (r.left(), r.top(), r.right(), r.bottom()), target)
            return
        if small:
            return   # 押しただけは印にしない
        path = QPainterPath()
        if self.redpen_shape == "ellipse":
            path.addEllipse(r)
        else:
            path.addRect(r)
        n = self.redpen.add_shape(path, ring=True)
        if n:
            self.note_wanted.emit(n)

    def redpen_all(self) -> int:
        """絵の全体を赤ペンの印 1 つにする"""
        if not self.layers:
            return 0
        w, h = self.size_px()
        path = QPainterPath()
        path.addRect(QRectF(0, 0, w, h))
        n = self.redpen.add_shape(path)
        if n:
            self.marked.emit()
            self.note_wanted.emit(n)
        return n

    def apply_pick(self, mask, target: str) -> int:
        """自動選択で選んだ所（bool の配列）を、選択範囲か赤ペンの印にする。選んだ画素の数を返す"""
        from atelier.ai import auto_select as autosel
        count = int(mask.sum())
        if not count:
            return 0
        path = autosel.to_path(mask)
        if target == "redpen":
            n = self.redpen.add_shape(path)
            if n:
                self.marked.emit()
                self.note_wanted.emit(n)
        else:
            self.change_selection(None, path)
            self.stroke_done.emit()
        return count

    def clear_selection_area(self):
        """選択範囲の中を消す（Delete）。範囲が無ければ何もしない"""
        if self.selection is None or not self.editable():
            return False
        self.snapshot()
        p = QPainter(self._current_target())
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillPath(self.selection_path(), Qt.transparent)
        p.end()
        self.items[self.current].update()
        self.changed.emit()
        return True

    def fill_selection(self) -> bool:
        """選択範囲の中を描く色で塗る（濃さも効く）。範囲が無ければ何もしない"""
        if self.selection is None or not self.editable():
            return False
        self.snapshot()

        def draw(p):
            p.setOpacity(self.paint_opacity())
            p.fillPath(self.selection_path(), self.opaque())
        self._paint_whole(self._current_target(), draw)
        self.items[self.current].update()
        self.used_color.emit()
        self.changed.emit()
        return True

    def selection_image(self) -> QImage | None:
        """選んだレイヤーの、選択範囲の中だけを切り出した絵（外は透明）。範囲が無ければ None"""
        if self.selection is None or not self.layers:
            return None
        out = QImage(self.selection.size(), QImage.Format_ARGB32_Premultiplied)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.translate(-QPointF(self.selection.topLeft()))
        p.setClipPath(self.selection_path())
        p.drawImage(0, 0, self.layers[self.current].image)
        p.end()
        return out

    def paste_image(self, img: QImage, name: str = "貼り付け", at: QPoint | None = None) -> bool:
        """絵を一番上の新しいレイヤーに置く。選択範囲があればその左上、無ければ左上に置く（元に戻すで戻せる）"""
        if img is None or img.isNull() or not self.layers:
            return False
        w, h = self.size_px()
        self.snapshot_all()
        layer = blank(w, h)
        p = QPainter(layer)
        p.drawImage(at if at is not None else self.selection.topLeft() if self.selection is not None else QPoint(0, 0), img)
        p.end()
        self.layers.append(Layer(name, layer))
        self.current = len(self.layers) - 1
        self.rebuild()
        self.changed.emit()
        return True

    def swap_colors(self):
        self.color, self.bg_color = self.bg_color, self.color
        self.color_picked.emit(self.color)

    def reset_colors(self):
        self.color, self.bg_color = QColor("#000000"), QColor("#ffffff")
        self.color_picked.emit(self.color)

    def drag(self, a: QPointF, b: QPointF):
        """押した所 a から今の所 b までの形を、描き途中として見せる（手を離すと決まる）"""
        it = self.items[self.current]
        if self.tool == "move":
            it.setPos(b - a)
            return
        if self.tool == "select":
            self.sel_path_item.setVisible(False)
            self.sel_item.setVisible(True)
            self.sel_item.setRect(QRectF(a, b).normalized())
            return
        if self.tool == "lasso":
            if not self.poly_points:
                self.poly_points = [QPointF(a)]
            self.poly_points.append(QPointF(b))
            self._show_points(self.poly_points)
            return
        self.buffer.fill(Qt.transparent)
        p = QPainter(self.buffer)
        p.setRenderHint(QPainter.Antialiasing)
        b = self.constrained(a, b)
        if self.tool == "gradient":
            g = QLinearGradient(a, b)
            g.setColorAt(0, self.opaque())
            g.setColorAt(1, self.bg_color)
            p.fillRect(self.buffer.rect(), QBrush(g))
        else:
            p.setPen(QPen(self.opaque(), self.size, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(self.opaque() if self.fill_shapes and self.tool != "line" else Qt.NoBrush)
            # 図形も対称の軸の反対側に描く（前は線の道具だけが対称に効き、直線・四角・楕円は片側だけだった）
            for m in self.sym_maps():
                a2, b2 = m(a), m(b)
                if self.tool == "line":
                    p.drawLine(a2, b2)
                elif self.tool == "regpoly":
                    from atelier.paint.drawing_assist import regular_polygon
                    p.drawPolygon(QPolygonF([QPointF(*q) for q in regular_polygon((a2.x(), a2.y()), (b2.x(), b2.y()), self.poly_sides)]))
                elif self.tool == "rect":
                    p.drawRect(QRectF(a2, b2).normalized())
                else:
                    p.drawEllipse(QRectF(a2, b2).normalized())
        p.end()
        it.update()

    def end_drag(self, a: QPointF, b: QPointF):
        it = self.items[self.current]
        if self.tool == "move":
            it.setPos(0, 0)
            d = (b - a).toPoint()
            if d.isNull():
                return
            self.snapshot()

            def shifted(img):
                out = blank(img.width(), img.height())
                p = QPainter(out)
                p.drawImage(d, img)
                p.end()
                return out
            hand_ink.moved(self.layers[self.current], shifted)
            it.update()
            self.changed.emit()
            return
        if self.tool == "select":
            self.change_selection(QRectF(a, b).toAlignedRect())
            return
        if self.tool == "lasso":
            pts = self.poly_points + [QPointF(b)]
            self.poly_points = []
            shape = self._points_shape(pts)
            # 押しただけ（なぞっていない）は、四角の選択と同じく選択を外す
            if shape is None:
                self.change_selection(None)
            else:
                self.change_selection(None, shape)
            return
        self.end_stroke()

    # ---- マウスとペンタブレット ----
    def _brush_move(self, pos: QPointF):
        if self.qs_shape is not None:
            return   # 形に整えたあとは、離すまで線を足さない
        pos = self.assisted(self.steadied(pos))
        self._brush_to(pos)
        self.last = pos
        if self.quickshape and self.tool == "pen":
            self.qs_points.append((pos.x(), pos.y()))
            self.qs_timer.start(QUICKSHAPE_MS)   # 動かすたびに数え直し、止めて少したったら整える

    def _brush_to(self, pos: QPointF):
        """なぞる道具を今の所まで進める。点を並べて描く道具（ペン・消しゴム）は曲線でつなぐ。
        ぼかし・指先・スプレーは区切りごとに掛かる強さが決まるので、細かく分けずに真っすぐ進める"""
        if self.tool in ("pen", "eraser"):
            self._trail_add(pos, self.pressure)
            if len(self._trail) == 2:
                self._trail_timer.start(TRAIL_WAIT_MS)
        else:
            self.stroke(self.last, pos, self.pressure)

    def _press(self, pos: QPointF, pressure: float):
        if self.tool == "redpen" and self.layers and self.redpen_shape != "free":
            self._shape_from = QPointF(pos)
            self.marked.emit()
            return True
        if self.tool == "autosel" and self.layers:
            self._shape_from = QPointF(pos)
            return True
        if self.tool == "redpen" and self.layers:
            self.redpen.begin(pos)
            self.marked.emit()
            return True
        if not self.layers:
            return False
        if self.tool == "polygon":
            # 押すたびに角を置く。始めの角の近くを押すと閉じる
            if len(self.poly_points) >= 3 and (pos - self.poly_points[0]).manhattanLength() < 8 / max(0.01, self.zoom()):
                self.finish_polygon()
                return True
            self.poly_points.append(QPointF(pos))
            self._show_points(self.poly_points)
            return True
        if self.tool not in ("eyedropper", "zoom") + SELECT_TOOLS:
            layer = self.layers[self.current]
            if not layer.visible or layer.locked:
                self.refused.emit(f"「{layer.name}」は{'隠して' if not layer.visible else 'ロックして'}いるので描けません。"
                                  "レイヤーの欄で出すか、ロックを外すか、ほかのレイヤーを選んでください")
                return True
        if self.tool == "polyshape":
            if self.shape_points and self.shift:
                pos = self.constrained(self.shape_points[-1], pos)
            if len(self.shape_points) >= 3 and (pos - self.shape_points[0]).manhattanLength() < 8 / max(0.01, self.zoom()):
                self.finish_shape()
                return True
            self.shape_points.append(QPointF(pos))
            self._shape_preview()
            return True
        if self.tool == "eyedropper":
            self.pick(pos)
            return True
        if self.tool == "fill":
            self.fill(pos)
            return True
        if self.tool == "text":
            self.text_wanted.emit(pos)
            return True
        if self.tool == "zoom":
            f = 1 / 1.25 if self.zoom_out else 1.25
            self.auto_fit = False
            self.scale(f, f)
            self.zoomed.emit(self.zoom())
            return True
        if self.tool in DRAG_TOOLS:
            if self.tool not in ("move", "select", "lasso"):
                self.used_color.emit()
            # 移動は動かしたと分かった離すときに積む（end_drag）。押した時点で積むと、動かさないクリックでもやり直すの記録が消えた（#509）
            if self.tool not in ("move", "select", "lasso"):
                self.snapshot()
            if self.tool not in ("move", "select", "lasso"):
                w, h = self.size_px()
                self.buffer = blank(w, h)
                self._buffer_rect = self._touched = None   # 図形とグラデーションは描いた四角を追わない（全面を重ねる）
                it = self.items[self.current]
                it.buffer, it.buffer_opacity = self.buffer, self.paint_opacity()
            self.drag_start = pos
            return True
        if self.tool in BRUSH_TOOLS:
            if self.tool in ("pen", "spray"):
                self.used_color.emit()
            self.snapshot()
            self._hand_down = True   # 人の手で描いている（離すと viewportEvent が下ろす）
            self.begin_stroke()
            self.stroke_start, self.ruler_dir = QPointF(pos), None
            self.qs_points, self.qs_shape, self.qs_raw = [(pos.x(), pos.y())], None, None
            self.steady = QPointF(pos)
            self._steady_in = QPointF(pos)
            self.last = pos
            self._tail = [] if self._wants_exit() else None
            self.stroke(pos, pos, pressure)
            self._trail_begin(pos, pressure)
            return True
        return False

    zoom_out = False

    def mousePressEvent(self, e):
        if self.rotating and e.button() == Qt.LeftButton:
            self._rot_from = (self._angle_at(e.position()), self.angle)
            self._rot_used = True
            return
        if e.button() == Qt.RightButton and self.tool != "zoom":
            self.pan_from, self.panned = e.position().toPoint(), False
            return
        self.shift = bool(e.modifiers() & Qt.ShiftModifier)
        if e.button() == Qt.LeftButton and self.on_ruler_handle(e.position().toPoint()) >= 0:
            self._ruler_drag = self.on_ruler_handle(e.position().toPoint())   # 定規の丸をつかんだら、描かずに定規を動かす
            return
        if e.button() == Qt.LeftButton and self.on_axis_handle(e.position().toPoint()):
            self._axis_drag = True   # 軸の丸をつかんだら、描かずに軸を動かす
            return
        self.zoom_out = bool(e.modifiers() & Qt.ShiftModifier) or e.button() == Qt.RightButton and self.tool == "zoom"
        if self.tool == "zoom" and e.button() == Qt.RightButton and self._press(self._scene_pos(e), 1.0):
            return
        if e.button() == Qt.LeftButton:
            # マウスは筆圧を持たない。前はペンタブレットの離す知らせの筆圧（0.05）が残り、ペンのあとにマウスで引いた線が
            # 太さ 0.3 画素・濃さ 1 割になってほとんど見えなかった
            self.pressure = 1.0
            self._pen_input = False
            if self._press(self._scene_pos(e), 1.0):
                return
        super().mousePressEvent(e)

    def enterEvent(self, e):
        # 絵の上に来たらキー（Space、Alt、[ ]）を受ける。ただし文字の欄（赤ペンの指示など）に書いている間は取らない。
        # 取ると、欄に打った文字がキャンバスに吸われた（指示の欄はキャンバスの上にあるので、マウスが少し動くだけで起きた）
        from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QPlainTextEdit, QTextEdit
        f = QApplication.focusWidget()
        if not (isinstance(f, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)) and f.isVisible()):
            self.setFocus()
        super().enterEvent(e)

    def mouseDoubleClickEvent(self, e):
        """赤ペンの番号の丸をダブルクリックすると、その印の指示を書き直す"""
        if self.tool == "polygon" and self.poly_points:
            self.finish_polygon()   # ダブルクリックで多角形を閉じる
            return
        if self.tool == "polyshape" and self.shape_points:
            # ダブルクリックの 1 回目で置いた角と同じ所の角は外してから閉じる
            if len(self.shape_points) >= 2 and (self.shape_points[-1] - self.shape_points[-2]).manhattanLength() < 2:
                self.shape_points.pop()
            self.finish_shape()
            return
        n = self.redpen.number_at(self._scene_pos(e), self.zoom())
        if n:
            self.redpen.drawing = None
            self.note_wanted.emit(n)
            return
        super().mouseDoubleClickEvent(e)

    def mouseMoveEvent(self, e):
        self._wake_cursor()
        if self.rotating and self._rot_from is not None:
            a0, base = self._rot_from
            d = self._angle_at(e.position()) - a0
            self.set_angle(base + d)   # angle は見た目の角度（反転の向きは set_angle が直す）
            return
        if self.pan_from is not None and not e.buttons() & Qt.RightButton:
            # 右ボタンを離したのに離した知らせが来なかった（右クリックのメニューが離す知らせを取った）ときは、つかんだままにしない
            self.pan_from, self.panned = None, False
            self._apply_cursor()
        if self._shape_from is not None and not e.buttons() & Qt.LeftButton:
            self._shape_from = None   # 同じく、離した知らせを取られた丸・四角・自動選択の引きかけは捨てる
            self.redpen.set_preview(None)
        if self.pan_from is not None:
            now = e.position().toPoint()
            d = now - self.pan_from
            if self.panned or abs(d.x()) + abs(d.y()) > 4:   # 少し動かしただけでは、右クリックのままにする
                if not self.panned:
                    self.viewport().setCursor(Qt.ClosedHandCursor)
                self.panned = True
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
                self.pan_from = now
            return
        pos = self._scene_pos(e)
        self.shift = bool(e.modifiers() & Qt.ShiftModifier)
        if self._ruler_drag >= 0:
            self.set_ruler_point(self._ruler_drag, pos)
            return
        if self._axis_drag:
            self.set_axis_center(pos)
            return
        over = not e.buttons() and self.on_axis_handle(e.position().toPoint())
        if over != self._over_axis:   # 丸の上ではつかめると分かる形のカーソルにする
            self._over_axis = over
            self.viewport().setCursor(Qt.SizeAllCursor) if over else self._apply_cursor()
        self._ring(pos)
        self.moved.emit(int(pos.x()), int(pos.y()))
        if self.drag_start is not None:
            self.drag(self.drag_start, pos)
            return
        if self._shape_from is not None:
            self._shape_drag(pos)
            return
        if self.tool == "polygon" and self.poly_points:
            self._show_points(self.poly_points, pos)   # 次の角までの線を見せる
        if self.tool == "polyshape" and self.shape_points:
            self._shape_preview(self.constrained(self.shape_points[-1], pos))
        if self.redpen.drawing is not None:
            self.redpen.add(pos)
            return
        if self.last is not None:
            self._brush_move(pos)
            return
        if self.tool == "eyedropper" and e.buttons() & Qt.LeftButton:
            self.pick(pos)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._rot_from is not None and e.button() == Qt.LeftButton:
            self._rot_from = None
            return
        if self._ruler_drag >= 0 and e.button() == Qt.LeftButton:
            self._ruler_drag = -1
            self.view_changed.emit()
            return
        if self._axis_drag and e.button() == Qt.LeftButton:
            self._axis_drag = False
            self.view_changed.emit()
            return
        if e.button() == Qt.RightButton and self.pan_from is not None:
            moved, self.pan_from = self.panned, None
            self._apply_cursor()
            if not moved:
                # メニューは離す処理を終えてから開く（離す処理の中で開くと、メニューを閉じたあともつかんだ動きが残った）
                from PySide6.QtCore import QTimer
                at = e.globalPosition().toPoint()
                QTimer.singleShot(0, lambda: self.menu_wanted.emit(at))
            return
        if self._shape_from is not None and e.button() == Qt.LeftButton:
            self._shape_end(self._scene_pos(e))
            return
        if self.redpen.drawing is not None:
            short = len(self.redpen.drawing) < 3
            self.redpen.end()
            if short:
                self.redpen.undo()   # 押しただけ（ダブルクリックの 1 回目など）は印にしない
            else:
                self.note_wanted.emit(len(self.redpen.marks))   # 囲んだらすぐ、その横に指示を書ける
            return
        if self.drag_start is not None:
            self.shift = bool(e.modifiers() & Qt.ShiftModifier)
            self.end_drag(self.drag_start, self._scene_pos(e))
            self.drag_start = None
            self.stroke_done.emit()
            return
        if self.last is not None:
            self._end_brush(self._scene_pos(e))
            self.last = None
            self.pressure = 1.0
            self.stroke_done.emit()
            return
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton and self.tool in ("fill", "move", "select", "lasso", "line", "rect", "ellipse", "gradient"):
            self.stroke_done.emit()

    def tabletEvent(self, e):
        # ペンタブレットの筆圧で太さと濃さを変える
        pos = self._scene_pos(e)
        t = e.type()
        raw = max(0.0, min(1.0, e.pressure())) ** self.pressure_curve
        if t == e.Type.TabletMove and self.last is not None:
            # 線の途中は読んだ筆圧の揺れを均す（PRESSURE_SMOOTH）
            raw = self.pressure + (raw - self.pressure) * PRESSURE_SMOOTH
        self.pressure = max(0.05, raw)
        if t == e.Type.TabletPress:
            self._pen_input = True
        self._ring(pos)
        # ペンでも軸の丸をつかめるようにする（マウスと同じ働き）
        if t == e.Type.TabletPress and self.on_axis_handle(e.position().toPoint()):
            self._axis_drag = True
        if self._axis_drag:
            self.set_axis_center(pos)
            if t == e.Type.TabletRelease:
                self._axis_drag = False
                self.view_changed.emit()
            e.accept()
            return
        if t in (e.Type.TabletPress, e.Type.TabletMove, e.Type.TabletRelease):
            self.shift = bool(e.modifiers() & Qt.ShiftModifier)
        if t == e.Type.TabletPress:
            self._press(pos, self.pressure)
        elif t == e.Type.TabletMove and self._shape_from is not None:
            self._shape_drag(pos)
        elif t == e.Type.TabletRelease and self._shape_from is not None:
            self._shape_end(pos)
        elif t == e.Type.TabletMove and self.redpen.drawing is not None:
            self.redpen.add(pos)
        elif t == e.Type.TabletRelease and self.redpen.drawing is not None:
            short = len(self.redpen.drawing) < 3
            self.redpen.end()
            if short:
                self.redpen.undo()   # マウスと同じく、押しただけは印にしない（前はペンでだけ点の印が残った）
            else:
                self.note_wanted.emit(len(self.redpen.marks))
        elif t == e.Type.TabletMove and self.drag_start is not None:
            self.drag(self.drag_start, pos)
        elif t == e.Type.TabletRelease and self.drag_start is not None:
            self.end_drag(self.drag_start, pos)
            self.drag_start = None
            self.stroke_done.emit()   # 前はペンで引いた直線・図形だけタイムラプスの写しが撮られなかった
        elif t == e.Type.TabletMove and self.last is not None:
            self._brush_move(pos)
        elif t == e.Type.TabletRelease and self.last is not None:
            self._end_brush(pos)
            self.last = None
            self.stroke_done.emit()
        elif t == e.Type.TabletRelease:
            self.stroke_done.emit()   # 塗りつぶしなど、押しただけの道具
        e.accept()

    def keyPressEvent(self, e):
        if e.isAutoRepeat():
            return
        if e.key() == Qt.Key_Space:
            self.hold("hand")
        elif e.key() == Qt.Key_Alt:
            self.hold("eyedropper")
        elif e.key() == Qt.Key_R and not e.modifiers():
            self.rotating, self._rot_used = True, False   # R を押している間、ドラッグで表示を回す
            self.viewport().setCursor(Qt.SizeAllCursor)
        elif e.key() == Qt.Key_BracketRight:
            self.resize_brush(1.25)
        elif e.key() == Qt.Key_BracketLeft:
            self.resize_brush(0.8)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.poly_points:
            self.finish_polygon()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.shape_points:
            self.finish_shape()
        elif e.key() == Qt.Key_Escape and self.shape_points:
            self.shape_points = []   # 置きかけの多角形の図形をやめる
            self.sel_path_item.setVisible(False)
            self.set_selection(self.selection, self.selection_shape)
        elif e.key() == Qt.Key_Escape and self.poly_points:
            self.poly_points = []   # 置きかけの多角形をやめる（前の選択は残す）
            self.set_selection(self.selection, self.selection_shape)
        elif e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            if self.selection is None:
                # 前は押しても何も起きず、壊れたのか分からなかった。何をすれば消せるかを返す
                self.refused.emit("消す範囲がありません。四角・投げなわ・多角形の選択で範囲を選んでから Delete を押してください")
            else:
                self.clear_selection_area()
        else:
            super().keyPressEvent(e)

    def focusOutEvent(self, e):
        """キーやボタンを押したまま窓を離れる（Alt+Tab、別の窓が前に出る）と、離したことがキャンバスに届かない。
        前は R の回転、Space の手のひら、描きかけの線がそのまま残り、戻ってくると押していないのに回ったり描き続けたりした。
        離れたときに、押していた物を離したことにする（出し入れの小窓が開いたときは、すぐ戻るのでそのまま）"""
        if e.reason() != Qt.PopupFocusReason:
            if self.rotating:
                self.rotating, self._rot_from = False, None
                self._apply_cursor()
            self.release()
            if self.last is not None:
                self._end_brush(self.last)
                self.last = None
                self.pressure = 1.0
                self.stroke_done.emit()
        super().focusOutEvent(e)

    def keyReleaseEvent(self, e):
        if e.isAutoRepeat():
            return
        if e.key() == Qt.Key_R and self.rotating:
            self.rotating, self._rot_from = False, None
            self._apply_cursor()
            if not self._rot_used and self.on_r_tap is not None:
                self.on_r_tap()
        elif e.key() in (Qt.Key_Space, Qt.Key_Alt):
            self.release()
        else:
            super().keyReleaseEvent(e)


def _dot_cursor():
    """真ん中に小さな点だけのカーソル（白い縁の黒い点。どの色の上でも見える）"""
    from PySide6.QtGui import QCursor, QPainter, QPixmap
    pm = QPixmap(9, 9)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(255, 255, 255), 1.5))
    p.setBrush(QColor(0, 0, 0))
    p.drawEllipse(2, 2, 5, 5)
    p.end()
    return QCursor(pm, 4, 4)
