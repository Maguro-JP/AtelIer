"""採用した一筆を、照らしてから既存の筆の道具（Canvas.draw_stroke）で足す。

足すだけにする。消しゴム・上書き・絵の差し替えは提案に含めない（試作で直せない壊し方をしないため）。
照らす物: 対象のレイヤーが今も選ばれていて描けるか、提案のあとに絵・レイヤー・選択範囲が変わっていないか、
点が全部、利用者が示した範囲の中にあるか。どれかが外れたら描かずに理由を返す。
"""
from __future__ import annotations

from atelier.dev.draw_proposal import STROKE, Proposal
from atelier.dev.draw_state import Target, state_id


def refusal(canvas, target: Target, proposal: Proposal) -> str:
    """当ててはいけない理由。当ててよければ空"""
    if proposal.kind != STROKE:
        return "この提案は一筆ではないので描けません"
    if proposal.brush == "消しゴム":
        return "消す提案は当てません（足すだけにしています）"
    if not canvas.layers or not 0 <= target.layer < len(canvas.layers) or canvas.current != target.layer:
        return "選んでいるレイヤーが、提案を受けたときと違います"
    layer = canvas.layers[target.layer]
    if layer.locked:
        return f"レイヤー「{layer.name}」がロック中です"
    if not layer.visible:
        return f"レイヤー「{layer.name}」が非表示です"
    if proposal.state_id != target.state_id or state_id(canvas) != target.state_id:
        return "提案のあとに絵か選択範囲が変わりました。もう一度「次の一筆を提案」を押してください"
    x, y, w, h = target.region
    outside = [p for p in proposal.points if not (x <= p[0] < x + w and y <= p[1] < y + h)]
    if outside:
        return f"範囲の外の点が {len(outside)} 個あります（最初の点: {outside[0][0]:.0f}, {outside[0][1]:.0f}）"
    return ""


def apply(canvas, target: Target, proposal: Proposal) -> str:
    """照らしてから一筆を足す。足せなければ理由を返す（足したら空）。元に戻すの 1 手になる（draw_stroke が積む）"""
    why = refusal(canvas, target, proposal)
    if why:
        return why
    try:
        canvas.draw_stroke(proposal.points, color=proposal.color, size=proposal.size, brush=proposal.brush,
                           pressures=proposal.pressures)
    except (ValueError, PermissionError, RuntimeError) as e:
        return f"描けませんでした: {e}"
    return ""
