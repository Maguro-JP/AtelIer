"""描画モデルに見せた絵の状態を 1 つの識別子にする。

提案のあとに絵やレイヤーが変わったら、提案は古い絵を見て出した物なので当てない。そのために、
全部のレイヤーの画素・並び・表示・ロックと、選んでいるレイヤーと選択範囲から識別子を作り、採用の直前に作り直して照らす。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    """利用者が示した対象。layer は選んでいるレイヤーの番号、region は選択範囲の外の四角 (x, y, w, h)"""
    layer: int
    layer_name: str
    region: tuple[int, int, int, int]
    state_id: str


def state_id(canvas) -> str:
    digest = hashlib.sha256()
    digest.update(repr((canvas.current, len(canvas.layers), _rect(canvas.selection))).encode())
    for layer in canvas.layers:
        digest.update(repr((layer.name, layer.visible, layer.locked, round(layer.opacity, 4))).encode())
        image = layer.image
        digest.update(repr((image.width(), image.height(), image.format().value)).encode())
        digest.update(bytes(image.constBits()))
    return digest.hexdigest()[:32]


def _rect(rect) -> tuple[int, int, int, int] | None:
    if rect is None:
        return None
    return (rect.x(), rect.y(), rect.width(), rect.height())


def target_of(canvas) -> tuple[Target | None, str]:
    """今の選択範囲と選んでいるレイヤーを対象にする。示されていなければ理由を返す"""
    if not canvas.layers:
        return None, "キャンバスがありません"
    if canvas.selection is None or canvas.selection.isEmpty():
        return None, "直す所を選択範囲で囲んでください"
    layer = canvas.layers[canvas.current]
    if layer.locked or not layer.visible:
        return None, f"レイヤー「{layer.name}」は{'ロック' if layer.locked else '非表示'}なので描けません"
    return Target(canvas.current, layer.name, _rect(canvas.selection), state_id(canvas)), ""
