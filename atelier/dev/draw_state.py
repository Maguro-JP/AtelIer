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
    digest.update(repr((canvas.current, len(canvas.layers), _rect(canvas.selection), canvas.editing_mask())).encode())
    for layer in canvas.layers:
        digest.update(repr((layer.name, layer.visible, layer.locked, round(layer.opacity, 4))).encode())
        image = layer.image
        digest.update(repr((image.width(), image.height(), image.format().value)).encode())
        digest.update(bytes(image.constBits()))
        # 見え方は、マスク・トーンの設定・グループでも変わる。画素だけを見ると、マスクを描き替えたあとに前の提案を当てる
        digest.update(repr((layer.mask_on, layer.mask is not None)).encode())
        if layer.mask is not None:
            digest.update(bytes(layer.mask.constBits()))
        tone = layer.tone or {}
        digest.update(repr((layer.tone is not None, sorted((k, v) for k, v in tone.items() if k not in ("region", "shade")))).encode())
        if tone.get("region") is not None:   # 置く場所は画素の並び（repr は途中を略すので、中身で見る）
            digest.update(tone["region"].tobytes())
        if tone.get("shade") is not None:
            digest.update(tone["shade"].tobytes())
        group = layer.group
        digest.update(repr(group and (group.id, group.visible, group.locked, round(group.opacity, 4))).encode())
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
