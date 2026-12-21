"""キャンバスのレイヤーマスクの操作（足す・消す・一時的に無効にする・適用する・マスクに描くかを切り替える）。

画素の計算は atelier/paint/layer_mask.py に置き、ここはレイヤーの並びと元に戻すの記録だけを扱う。
どの操作も元に戻すで戻せるよう、レイヤーの並びを丸ごと積んでから変える（絵とマスクは Qt の暗黙の共有なので、画素は 2 度持たない）。
"""
from __future__ import annotations

from atelier.paint import layer_mask

MASK_HIDE_TIP = "マスクに描いています。ブラシで描くと隠し、消しゴムで消すと見せます（濃さで半分だけ隠せます）"


class MaskOps:
    mask_edit = False    # True の間、選んでいるレイヤーのマスクに描く（マスクが無ければ絵に描く）
    _mask_hold = False   # 外から渡された線（draw_stroke）を描いている間は、マスクではなく絵に描く

    # ---- どこに描くか ----
    def _mask_target(self, i: int) -> bool:
        """レイヤー i に描く線がマスクへ入るか。AI の道具が描いている間（_tool_live）は、利用者の選んだ描く先に触れない"""
        return (self.mask_edit and not self._mask_hold and getattr(self, "_tool_live", None) is None
                and i == self.current and 0 <= i < len(self.layers) and self.layers[i].mask is not None)

    def editing_mask(self) -> bool:
        """今、選んでいるレイヤーのマスクに描いているか（欄と帯の表示もこれを見る）"""
        return bool(self.layers) and self._mask_target(self.current)

    def _paint_target(self):
        """筆・消しゴム・塗りが変える絵。マスクを編集中ならマスク、ほかはレイヤーの絵"""
        i = self._paint_index()
        layer = self.layers[i]
        return layer.mask if self._mask_target(i) else layer.image

    def _current_target(self):
        """選んでいるレイヤーで変える絵（塗りつぶし・選択範囲の中を消す・塗る）。マスクを編集中ならマスク"""
        layer = self.layers[self.current]
        return layer.mask if self.editing_mask() else layer.image

    def _before_target(self):
        """直前に積んだ控えのうち、今描いている絵（マスクか絵）の前の状態。選択範囲の外を戻すのに使う。無ければ None"""
        if not self.undo_stack:
            return None
        entry = self.undo_stack[-1]
        if entry[0] == "one":
            return entry[2]
        i = self._paint_index()
        if entry[0] == "all" and self._mask_target(i) and i < len(entry[1]):
            return entry[1][i].mask
        return None

    def snapshot_mask(self):
        """マスクに描く前の控え。並びを丸ごと積む（マスクの絵は共有なので、描いた所だけが写しになる）"""
        self.snapshot_all()
        self.undo_names[-1] = "マスクに描く"
        self.history_changed.emit()

    def has_mask(self, i: int | None = None) -> bool:
        i = self.current if i is None else i
        return 0 <= i < len(self.layers) and self.layers[i].mask is not None

    def _mask_step(self, name: str):
        self.snapshot_all()
        self.undo_names[-1] = name
        self.history_changed.emit()

    def _mask_done(self, i: int):
        if 0 <= i < len(self.items):
            self.items[i].update()
        self.changed.emit()
        if hasattr(self, "drawing_changed"):
            self.drawing_changed.emit()

    # ---- 操作 ----
    def add_mask(self, outside_selection: bool = False) -> bool:
        """選んでいるレイヤーにマスクを足し、マスクに描く状態にする。
        outside_selection なら選択範囲の外を隠し、ほかは全部見せるマスク。もうマスクがあれば足さずに理由を出す"""
        if not self.layers:
            return False
        i = self.current
        layer = self.layers[i]
        if layer.mask is not None:
            self.refused.emit(f"「{layer.name}」にはもうマスクがあります")
            return False
        if outside_selection and self.selection is None:
            self.refused.emit("選択範囲がありません。範囲を選んでから使ってください")
            return False
        if not self.editable(i):
            return False
        w, h = layer.image.width(), layer.image.height()
        mask = layer_mask.hide_outside(w, h, self.selection_path()) if outside_selection else layer_mask.reveal_all(w, h)
        self._mask_step("マスクを足す")
        layer.mask, layer.mask_on = mask, True
        self.mask_edit = True
        self._mask_done(i)
        return True

    def delete_mask(self) -> bool:
        """選んでいるレイヤーのマスクを捨てる（絵はそのまま。隠していた所がまた見える）"""
        i = self.current
        if not self.has_mask(i) or not self.editable(i):
            return False
        self._mask_step("マスクを消す")
        self.layers[i].mask, self.layers[i].mask_on = None, True
        self.mask_edit = False
        self._mask_done(i)
        return True

    def set_mask_enabled(self, on: bool) -> bool:
        """マスクを一時的に無効にする・戻す（マスクは残す）"""
        i = self.current
        if not self.has_mask(i) or self.layers[i].mask_on == bool(on):
            return False
        self._mask_step("マスクを有効にする" if on else "マスクを無効にする")
        self.layers[i].mask_on = bool(on)
        self._mask_done(i)
        return True

    def apply_mask(self) -> bool:
        """マスクを絵の画素に焼き込んでマスクを外す（隠していた所は透明になる）。無効にしたマスクは焼き込まずに外す"""
        i = self.current
        if not self.has_mask(i) or not self.editable(i):
            return False
        self._mask_step("マスクを適用する")
        layer = self.layers[i]
        layer.image = layer_mask.baked(layer).copy()
        layer.mask, layer.mask_on = None, True
        self.mask_edit = False
        if 0 <= i < len(self.items):
            self.items[i].layer = layer
            self.items[i].sync()
        self._mask_done(i)
        return True

    def set_mask_edit(self, on: bool) -> bool:
        """マスクに描くか、絵に描くかを切り替える。マスクの無いレイヤーでは絵に描く"""
        on = bool(on) and self.has_mask()
        if self.mask_edit == on:
            return False
        self.mask_edit = on
        self.changed.emit()
        if hasattr(self, "drawing_changed"):
            self.drawing_changed.emit()
        return True
