"""レイヤーのグループ（フォルダー）。

レイヤーの並び（Canvas.layers）は平らなまま持ち、グループに入ったレイヤーに同じ LayerGroup を持たせる。
入れ子の木にすると、レイヤーの番号で動いている部品（元に戻すの「1 枚だけ」の記録、AI の道具の作業のレイヤー、
Pro の工程のレイヤー、赤ペンの直し）がすべて番号の数え方を変える必要があり、どれかが取り違えて別のレイヤーへ描く。
平らなままなら、グループを作っても解いても並びの番号の意味は変わらない。

グループの中のレイヤーは並びの中で続けて置く（作るときに寄せる）。グループの表示・不透明度・ロックは、
中のレイヤーの値を書き換えずに、合成するときに掛ける（shown・alpha・held）。中のレイヤーの値を書き換えると、
グループを出し直したときに、利用者が 1 枚ずつ隠していたレイヤーまで出てしまう。
グループの不透明度は、中のレイヤーの不透明度に掛ける（グループを 1 枚に重ねてから薄めるのとは、重なった所の色が少し違う）。
1 枚に重ねてから薄める形は、場面の部品（LayerItem）をグループごとに作り直す必要があり、描いている途中の線の見せ方と食い違う。

元に戻すは、並びの丸ごと（Canvas.snapshot_all）の控えにグループも入る（Layer.share が写す）。控えから戻すと
メンバーごとに別の LayerGroup の写しになるので、link で同じ id の物を 1 つにまとめ直す。
"""
from __future__ import annotations

from dataclasses import dataclass, replace

GROUP_NAME = "グループ"


@dataclass
class LayerGroup:
    id: str
    name: str
    visible: bool = True
    locked: bool = False
    opacity: float = 1.0
    open: bool = True   # レイヤーの欄で中の行を出しているか（閉じると中の行をたたむ。保存にも残す）

    def copy(self) -> "LayerGroup":
        return replace(self)


def shown(layer) -> bool:
    """合成に入るか（レイヤーとグループの両方が見えている）"""
    g = getattr(layer, "group", None)
    return bool(layer.visible) and (g is None or g.visible)


def alpha(layer) -> float:
    """合成に使う不透明度（レイヤーの不透明度にグループの不透明度を掛ける）"""
    g = getattr(layer, "group", None)
    return float(layer.opacity) * (float(g.opacity) if g is not None else 1.0)


def held(layer) -> bool:
    """描けないか（レイヤーかグループがロックしている）"""
    g = getattr(layer, "group", None)
    return bool(layer.locked) or (g is not None and g.locked)


def link(layers: list) -> None:
    """同じ id のグループを 1 つの物にまとめ、続きの中に挟まったグループの無いレイヤーをそのグループに入れる。
    並びが変わるたび（Canvas.rebuild）に呼ぶ。挟まったレイヤーを入れるのは、グループの中に足したレイヤー
    （AI が番号で差し込んだ物を含む）が、欄でグループの外に見えるのに、合成ではグループの間に描かれる、を避けるため"""
    seen: dict[str, LayerGroup] = {}
    for layer in layers:
        g = getattr(layer, "group", None)
        if g is None:
            continue
        if g.id in seen:
            layer.group = seen[g.id]
        else:
            seen[g.id] = g
    for k in range(1, len(layers) - 1):
        if layers[k].group is None:
            below, above = layers[k - 1].group, layers[k + 1].group
            if below is not None and below is above:
                layers[k].group = below


def members(layers: list, gid: str) -> list[int]:
    """グループ gid に入っているレイヤーの番号（下から）"""
    return [i for i, layer in enumerate(layers) if layer.group is not None and layer.group.id == gid]


def find(layers: list, gid: str) -> LayerGroup | None:
    return next((layer.group for layer in layers if layer.group is not None and layer.group.id == gid), None)


def groups(layers: list) -> list[LayerGroup]:
    """並びにあるグループ（下から、重ねずに）"""
    out: list[LayerGroup] = []
    for layer in layers:
        g = layer.group
        if g is not None and not any(g is x for x in out):
            out.append(g)
    return out


def new_id(layers: list) -> str:
    used = {g.id for g in groups(layers)}
    n = 1
    while f"g{n}" in used:
        n += 1
    return f"g{n}"


def new_name(layers: list) -> str:
    used = {g.name for g in groups(layers)}
    n = 1
    while f"{GROUP_NAME} {n}" in used:
        n += 1
    return f"{GROUP_NAME} {n}"


def to_row(group: LayerGroup | None) -> dict | None:
    """作業ファイルに書く形（レイヤーの行の "group" に入れる）"""
    if group is None:
        return None
    return {"id": group.id, "name": group.name, "visible": bool(group.visible), "locked": bool(group.locked),
            "opacity": float(group.opacity), "open": bool(group.open)}


def from_row(row) -> LayerGroup | None:
    """to_row の逆。グループの無い前の版の作業ファイル（行に "group" が無い）は None。壊れた値は None にして読み進める"""
    if not isinstance(row, dict) or not row.get("id"):
        return None
    try:
        return LayerGroup(str(row["id"]), str(row.get("name") or GROUP_NAME), bool(row.get("visible", True)),
                          bool(row.get("locked", False)), max(0.0, min(1.0, float(row.get("opacity", 1.0)))),
                          bool(row.get("open", True)))
    except (TypeError, ValueError):
        return None


def blocks(layers: list) -> list[tuple]:
    """並びを上下に動かす単位に分ける。グループの無いレイヤーは 1 枚、グループは続きの丸ごとで 1 つ。
    返すのは（グループか None, 始めの番号, 終わりの番号）の並び（下から）"""
    out: list[tuple] = []
    k = 0
    while k < len(layers):
        g = layers[k].group
        end = k
        if g is not None:
            while end + 1 < len(layers) and layers[end + 1].group is g:
                end += 1
        out.append((g, k, end))
        k = end + 1
    return out
