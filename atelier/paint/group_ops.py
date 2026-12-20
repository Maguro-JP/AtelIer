"""キャンバスのグループの操作（作る・解く・名前・開く閉じる・隠す・ロック・不透明度・動かす・複製・消す）。

Canvas がこの mixin を持つ。どの操作も、変える前の並びの丸ごとを元に戻すに積む（snapshot_all）。グループは
Layer.group に入っているので、並びの控えに一緒に入り、元に戻す・やり直すで戻る（atelier/paint/layer_groups.py）。

Pro が描いている間（pro_guard.active）は、並びを変える操作（作る・解く・動かす・複製・消す）を止めて理由を出す。
Pro は始めからあったレイヤーの並びが変わらないことを抜けるときに確かめるので、変えると工程が設計違反で止まる。
表示・ロック・不透明度・名前・開く閉じるは、レイヤーの値を書き換えないので、Pro の間も効く。
赤ペンの印はレイヤーの並びの外（RedPen）にあるので、グループには入らない。ピックアップは実物で持つので、
並びが動いても同じレイヤーに付いたまま（_apply_front）。
"""
from __future__ import annotations

from atelier.paint import layer_groups as groups


class GroupOps:
    # ---- 確かめ ----
    def _group_blocked(self) -> bool:
        from atelier.paint import pro_guard
        if pro_guard.active(self):
            self.refused.emit("AI が描いている間はレイヤーの並びを変えられません。描き終えてからグループを変えてください")
            return True
        return False

    def group_of(self, i: int | None = None) -> groups.LayerGroup | None:
        """レイヤー i（既定は選んでいるレイヤー）の入っているグループ"""
        i = self.current if i is None else i
        return self.layers[i].group if 0 <= i < len(self.layers) else None

    def group_members(self, gid: str) -> list[int]:
        return groups.members(self.layers, gid)

    # ---- 作る・解く ----
    def group_layers(self, indices=None, name: str | None = None) -> groups.LayerGroup | None:
        """選んだレイヤー（番号の並び。省けば選んでいるレイヤー 1 枚）を新しいグループにまとめる。
        離れたレイヤーは、一番上の選んだレイヤーの所へ寄せる（作画ソフトと同じ）。ほかのグループに入っていたレイヤーは、そこから出す。
        作ったグループを返す（作れなければ None）"""
        if not self.layers or self._group_blocked():
            return None
        picked = sorted({i for i in (indices if indices is not None else [self.current]) if 0 <= i < len(self.layers)})
        if not picked:
            return None
        g = groups.LayerGroup(groups.new_id(self.layers), (name or "").strip() or groups.new_name(self.layers))
        self.snapshot_all()
        chosen = [self.layers[i] for i in picked]
        current = self.layers[self.current] if 0 <= self.current < len(self.layers) else None
        top = picked[-1]
        rest = [layer for k, layer in enumerate(self.layers) if k not in picked]
        at = sum(1 for k in range(top) if k not in picked)   # 一番上の選んだレイヤーの下に残るレイヤーの数
        for layer in chosen:
            layer.group = g
        self.layers = rest[:at] + chosen + rest[at:]
        self.current = next((k for k, layer in enumerate(self.layers) if layer is current), at + len(chosen) - 1)
        self._split_neighbours(at, at + len(chosen) - 1)
        self.rebuild()
        self.changed.emit()
        return g

    def _split_neighbours(self, lo: int, hi: int):
        """作ったグループが別のグループの中へ差し込まれたとき、そのグループの上の切れ端を外へ出す（入れ子は持たない）。
        出さないと、上下に同じグループが残り、link が間のレイヤーを取り込まずに 2 つの続きに分かれて見える"""
        below = self.layers[lo - 1].group if lo > 0 else None
        if below is None:
            return
        k = hi + 1
        while k < len(self.layers) and self.layers[k].group is below:
            self.layers[k].group = None
            k += 1

    def ungroup(self, gid: str | None = None) -> bool:
        """グループを解く（中のレイヤーは並びの同じ所に残る）。グループの表示と不透明度は中のレイヤーに焼き込み、
        解く前と同じ見え方にする（グループを隠していたら中のレイヤーを隠す、50% なら中の不透明度を半分にする）"""
        g = self._group_by(gid)
        if g is None or self._group_blocked():
            return False
        self.snapshot_all()
        for i in groups.members(self.layers, g.id):
            layer = self.layers[i]
            layer.visible = layer.visible and g.visible
            layer.opacity = layer.opacity * g.opacity
            layer.group = None
        self.rebuild()
        self.changed.emit()
        return True

    def _group_by(self, gid: str | None) -> groups.LayerGroup | None:
        return groups.find(self.layers, gid) if gid else self.group_of()

    # ---- グループの値（並びは変えない） ----
    def _set_group(self, gid, **values) -> bool:
        g = self._group_by(gid)
        if g is None or all(getattr(g, k) == v for k, v in values.items()):
            return False
        self.snapshot_all()
        g = self._group_by(g.id)   # 積んだあとも同じ物（控えは写し）
        for k, v in values.items():
            setattr(g, k, v)
        for i in groups.members(self.layers, g.id):
            self.items[i].update()
        self.changed.emit()
        self.history_changed.emit()
        return True

    def rename_group(self, gid: str | None, name: str) -> bool:
        name = (name or "").strip()
        return bool(name) and self._set_group(gid, name=name)

    def set_group_open(self, gid: str | None, on: bool) -> bool:
        return self._set_group(gid, open=bool(on))

    def set_group_visible(self, gid: str | None, on: bool) -> bool:
        return self._set_group(gid, visible=bool(on))

    def set_group_locked(self, gid: str | None, on: bool) -> bool:
        return self._set_group(gid, locked=bool(on))

    def set_group_opacity(self, gid: str | None, value: float, push: bool = True) -> bool:
        """グループの不透明度。スライダーを引いている間の 2 回目からは push を外し、1 回の引きを 1 手にする"""
        value = max(0.0, min(1.0, float(value)))
        if push:
            return self._set_group(gid, opacity=value)
        g = self._group_by(gid)
        if g is None or g.opacity == value:
            return False
        g.opacity = value
        for i in groups.members(self.layers, g.id):
            self.items[i].update()
        return True

    # ---- 動かす・複製・消す ----
    def _span(self, g) -> tuple[int, int] | None:
        rows = groups.members(self.layers, g.id)
        return (rows[0], rows[-1]) if rows else None

    def move_group(self, gid: str | None, step: int) -> bool:
        """グループを丸ごと 1 つ上（step 1）か下（-1）へ。隣のグループは丸ごと 1 つとして越える"""
        g = self._group_by(gid)
        if g is None or self._group_blocked():
            return False
        units = groups.blocks(self.layers)
        k = next((n for n, (u, _lo, _hi) in enumerate(units) if u is g), None)
        j = None if k is None else k + (1 if step > 0 else -1)
        if j is None or not 0 <= j < len(units):
            return False
        current = self.layers[self.current] if 0 <= self.current < len(self.layers) else None
        self.snapshot_all()
        units[k], units[j] = units[j], units[k]
        self.layers = [self.layers[i] for _u, lo, hi in units for i in range(lo, hi + 1)]
        self.current = next((n for n, layer in enumerate(self.layers) if layer is current), self.current)
        self.rebuild()
        self.changed.emit()
        return True

    def move_group_to(self, gid: str | None, below: int) -> bool:
        """グループを丸ごと、並びの below 番目のレイヤー（グループの外の番号）の上へ動かす。-1 なら一番下（ドラッグでの並べ替え）。
        below がほかのグループの中なら、そのグループの上へ置く（入れ子は持たない）"""
        g = self._group_by(gid)
        if g is None or self._group_blocked():
            return False
        current = self.layers[self.current] if 0 <= self.current < len(self.layers) else None
        inner = [layer for layer in self.layers if layer.group is g]
        rest = [layer for layer in self.layers if layer.group is not g]
        anchor = self.layers[below] if 0 <= below < len(self.layers) and self.layers[below].group is not g else None
        if anchor is not None and anchor.group is not None:
            anchor = [layer for layer in rest if layer.group is anchor.group][-1]
        at = (next(n for n, layer in enumerate(rest) if layer is anchor) + 1) if anchor is not None else 0
        order = rest[:at] + inner + rest[at:]
        if all(a is b for a, b in zip(order, self.layers)):
            return False
        self.snapshot_all()
        self.layers = order
        self.current = next((n for n, layer in enumerate(self.layers) if layer is current), self.current)
        self.rebuild()
        self.changed.emit()
        return True

    def duplicate_group(self, gid: str | None = None) -> groups.LayerGroup | None:
        """グループを、中のレイヤーごと、すぐ上に複製する（新しいグループにする）。複製の一番上のレイヤーを選ぶ"""
        g = self._group_by(gid)
        if g is None or self._group_blocked():
            return None
        lo, hi = self._span(g)
        ng = g.copy()
        ng.id, ng.name = groups.new_id(self.layers), f"{g.name} のコピー"
        self.snapshot_all()
        dup = []
        for i in range(lo, hi + 1):
            layer = self.layers[i].copy()
            layer.group, layer.path = ng, ""   # 複製に元の画像の道を持たせない（消したときに元のファイルをごみ箱へ移さない）
            dup.append(layer)
        self.layers[hi + 1:hi + 1] = dup
        self.current = hi + len(dup)
        self.rebuild()
        self.changed.emit()
        return ng

    def delete_group(self, gid: str | None = None) -> bool:
        """グループを中のレイヤーごと消す。全部のレイヤーがグループの中なら、空のレイヤーを 1 枚残す（絵の大きさを保つ）"""
        g = self._group_by(gid)
        if g is None or self._group_blocked():
            return False
        from atelier.paint.canvas import Layer, blank
        lo, hi = self._span(g)
        self.snapshot_all()
        gone = self.layers[lo:hi + 1]
        del self.layers[lo:hi + 1]
        if not self.layers:
            w, h = gone[0].image.width(), gone[0].image.height()
            self.layers = [Layer(self._new_name(), blank(w, h))]
        self.current = max(0, min(lo - 1 if lo > 0 else 0, len(self.layers) - 1))
        for layer in gone:
            if layer.path:
                self.layer_deleted.emit(layer.path)
        self.rebuild()
        self.changed.emit()
        return True
