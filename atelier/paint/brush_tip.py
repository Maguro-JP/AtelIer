"""AI がアプリの道具で描いている間、いま使っている道具の先と柄を画面に見せる（Canvas.show_tool_tip が使う）。

- 穂先の丸: 白い縁と濃い縁の 2 重の輪で、白い紙の上でも濃い色の上でも見える。紙に付いている間は、いま置いている 1 色で塗る。
  紙から離れている間は塗らず、点線の輪にする（描く動きと移る動きを見分ける）
- 道具の柄: 穂先から右上へ伸びる柄を、画面の大きさで描く（絵を縮めて見ていても見失わない）。筆を上げている間は少し浮かせる
- 丸の大きさは、穂先の太さ（絵の画素）に拡大率を掛けた物。画面で MIN_SCREEN_R 画素より小さくしない
- 紙の外には描かない（紙の端の近くでは、筆先と柄の紙の外の部分を切る）
前は半透明の小さな丸 1 つで、細い線を描く間は画面で 2〜4 画素になり、窓の写しでは筆が見えなかった。
"""
from __future__ import annotations

MIN_SCREEN_R = 9.0     # 画面での穂先の丸の半径の下限（画素）。6 では縮めて見ているときに丸が 13 画素ほどになり、窓の写しで見落とした
SHAFT = 64.0           # 柄の長さ（画面の画素）
LIFT_PX = 5.0          # 筆を上げている間に柄を浮かせる幅（画面の画素）

# 道具ごとの柄の形（太さと先の長さ、画面の画素）と色。色は形が分かるための物で、実物の色の再現ではない
SHAPES = {
    "pencil": (7.0, 16.0), "color_pencil": (8.0, 16.0), "pen": (6.0, 20.0), "gpen": (6.0, 20.0),
    "brush": (7.0, 22.0), "watercolor": (7.0, 22.0), "eraser": (14.0, 0.0),
}


class TipView:
    """キャンバス（QGraphicsView）の上の筆先と柄。set(x, y, r, color, tool, drawing) で動かし、hide() で隠す"""

    def __init__(self, canvas):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPen
        from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsRectItem
        self.canvas = canvas
        paper = QGraphicsRectItem()
        paper.setPen(QPen(Qt.NoPen))
        paper.setAcceptedMouseButtons(Qt.NoButton)
        paper.setZValue(1e8 + 1)
        paper.setFlag(QGraphicsRectItem.ItemClipsChildrenToShape, True)   # 筆先と柄を紙の外に描かない（紙の外の灰色を汚さない）
        canvas.scene().addItem(paper)
        self.paper = paper
        self.anchor = QGraphicsRectItem(paper)     # 穂先の位置。子は画面の大きさで描く
        self.anchor.setPen(QPen(Qt.NoPen))
        self.anchor.setFlag(QGraphicsRectItem.ItemIgnoresTransformations, True)
        self.shaft = QGraphicsPathItem(self.anchor)
        self.halo = QGraphicsEllipseItem(self.anchor)
        self.ring = QGraphicsEllipseItem(self.anchor)
        for it in (self.shaft, self.halo, self.ring):
            it.setAcceptedMouseButtons(Qt.NoButton)
        self._shape_key = None

    def items(self):
        return [self.shaft, self.halo]

    def hide(self):
        self.anchor.setVisible(False)
        self.ring.setVisible(False)

    def set(self, x, y, r_img, color, tool, drawing, size_px, image_size):
        """x, y, r_img は絵の画素。color は (r, g, b)、tool は画材の名前（tool_motion.TOOLS の key）"""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QBrush, QColor, QPen
        w, h = size_px
        fw, fh = image_size
        self.paper.setRect(0, 0, w, h)
        z = self.canvas.transform().m11() if hasattr(self.canvas, "transform") else 1.0
        sx = w / max(1, fw)
        rs = max(MIN_SCREEN_R, r_img * sx * z)
        self.anchor.setPos(x * w / max(1, fw), y * h / max(1, fh))
        self.halo.setRect(-rs - 2, -rs - 2, 2 * rs + 4, 2 * rs + 4)
        self.halo.setPen(QPen(QColor(255, 255, 255, 230), 3))
        self.halo.setBrush(QBrush(Qt.NoBrush))
        self.ring.setRect(-rs, -rs, 2 * rs, 2 * rs)
        dark = QPen(QColor(20, 20, 20, 235), 1.5)
        if drawing:
            self.ring.setBrush(QBrush(QColor(*color, 210)))
        else:
            dark.setStyle(Qt.DashLine)
            self.ring.setBrush(QBrush(QColor(0, 0, 0, 0)))
        self.ring.setPen(dark)
        self._shaft(tool, color, rs, drawing)
        self.anchor.setVisible(True)
        self.ring.setVisible(True)

    def _shaft(self, tool, color, rs, drawing):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QPolygonF
        width, cone = SHAPES.get(tool, SHAPES["pen"])
        lift = 0.0 if drawing else LIFT_PX
        # 柄は右上へ 45 度。先（穂先の丸の縁）から根元へ
        ux, uy = 0.7071, -0.7071
        nx, ny = 0.7071, 0.7071
        s0 = rs + 2 + lift
        path = QPainterPath()
        if cone > 0:
            tip = QPointF(ux * s0, uy * s0)
            base = s0 + cone
            poly = QPolygonF([tip, QPointF(ux * base + nx * width / 2, uy * base + ny * width / 2),
                              QPointF(ux * (s0 + SHAFT) + nx * width / 2, uy * (s0 + SHAFT) + ny * width / 2),
                              QPointF(ux * (s0 + SHAFT) - nx * width / 2, uy * (s0 + SHAFT) - ny * width / 2),
                              QPointF(ux * base - nx * width / 2, uy * base - ny * width / 2)])
        else:   # 消しゴムは角の丸い四角の塊
            L = SHAFT * 0.5
            poly = QPolygonF([QPointF(ux * s0 + nx * width / 2, uy * s0 + ny * width / 2),
                              QPointF(ux * (s0 + L) + nx * width / 2, uy * (s0 + L) + ny * width / 2),
                              QPointF(ux * (s0 + L) - nx * width / 2, uy * (s0 + L) - ny * width / 2),
                              QPointF(ux * s0 - nx * width / 2, uy * s0 - ny * width / 2)])
        path.addPolygon(poly)
        path.closeSubpath()
        self.shaft.setPath(path)
        self.shaft.setPen(QPen(QColor(255, 255, 255, 230), 2.0))
        body = QColor(235, 235, 235) if tool == "eraser" else QColor(70, 72, 80)
        self.shaft.setBrush(QBrush(body))
