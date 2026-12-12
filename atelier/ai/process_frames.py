"""絵師の描く過程を学んだ模型（PaintsUndo・ProcessPainter・Inverse Painting など）が出す「途中の絵の並び」を、
アプリの道具で描く工程（tool_player.ToolJob）の並びにする。

手本の絵 1 枚をなぞる作りでは、何をどの順に描くか（ラフ → 線 → 塗り、物ごと、奥から手前）を AtelIer の決まりで決めていた。
過程を学んだ模型は、人の制作の動画から「どの段で何が増えるか」を出せるが、出すのは途中の絵（画素）で、ストロークではない。
そこで、隣り合う 2 枚の差を 1 つの段とし、増えた物が線なら線の道具、面なら塗りの道具の工程にする。順は模型に、
1 本ずつの線と塗りの動きは AtelIer の道具（line_ops・fill_ops と ToolPlayer の再生）に任せる
（docs/knowledge/tech/2026-12-12-human-like-drawing.md）。模型そのものはここでは動かさない（重みが大きく、GPU が要るため）。
"""
from __future__ import annotations

import numpy as np

CHANGE = 24          # 前の絵からこの差（RGB の最大の差）より変わった画素を、その段で描いた所とみる（fill_ops の色の差 24 と同じ。私の推測）
LEAST_SHARE = 0.0005  # 描いた所が絵の広さのこの割合に届かない段は飛ばす（模型の途中の絵の揺らぎ。私の推測）
INK_LUM = 200        # 描いた所のうち、これより暗く…
COLORLESS = 30       # …色の付いていない（RGB の幅がこれより小さい）画素を線の墨とみる（私の推測）
LINE_SHARE = 0.6     # 描いた所の、この割合より多くが線の墨なら線の段（私の推測）
THIN = 2             # 線の段の墨は、この回数の縮め（erosion）で消える細い物（太い黒い面は塗りの段。私の推測）


def _as_rgb(frame, size):
    from PIL import Image
    im = frame if isinstance(frame, Image.Image) else Image.fromarray(np.asarray(frame))
    im = im.convert("RGB")
    if im.size != tuple(size):
        im = im.resize(tuple(size), Image.LANCZOS)
    return np.asarray(im)


def stages(frames, size=None) -> list:
    """途中の絵の並び（白い紙から描き終わりまで。PIL の絵か配列）を段の並びにする。size を渡すとその大きさにそろえる。
    返すのは [{"kind": "line"|"fill", "tool", "sample", "below", "changed", "share"}]。sample は、線の段は増えた線だけを白い紙に
    置いた絵、塗りの段は段の後の絵。below は段の前の絵。描いた所が LEAST_SHARE に届かない段は返さない"""
    from scipy import ndimage
    frames = list(frames)
    if not frames:
        return []
    if size is None:
        first = frames[0]
        size = first.size if hasattr(first, "size") and not isinstance(first, np.ndarray) else (first.shape[1], first.shape[0])
    rgb = [_as_rgb(f, size) for f in frames]
    h, w = rgb[0].shape[:2]
    paper = np.full((h, w, 3), 255, np.uint8)
    prev = paper
    out = []
    first_line = True
    for cur in rgb:
        diff = np.abs(cur.astype(np.int16) - prev.astype(np.int16)).max(axis=2)
        changed = diff > CHANGE
        share = float(changed.mean())
        if share < LEAST_SHARE:
            continue
        c = cur.astype(np.int16)
        lum = c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114
        ink = changed & (lum < INK_LUM) & ((c.max(axis=2) - c.min(axis=2)) < COLORLESS)
        thick = ndimage.binary_erosion(ink, iterations=THIN)
        line = ink.sum() > LINE_SHARE * changed.sum() and thick.sum() < 0.2 * max(1, ink.sum())
        if line:
            sample = paper.copy()
            sample[ink] = cur[ink]
            # 初めの線の段は鉛筆（下描き）、そのあとはペン（人の描き方の順。道具の名前は tool_motion.TOOLS の鍵）
            tool = "pencil" if first_line else "pen"
            first_line = False
            out.append({"kind": "line", "tool": tool, "sample": sample, "below": prev, "changed": ink, "share": share})
        else:
            out.append({"kind": "fill", "tool": "brush", "sample": cur, "below": prev, "changed": changed, "share": share})
        prev = cur
    return out


def jobs(frames, size=None) -> list:
    """段の並びを、tool_player.ToolJob の並びにする（工程を 1 つずつ道具で描く頼み）"""
    from atelier.paint.tool_player import ToolJob
    return [ToolJob(s["sample"], s["kind"], s["tool"], below=s["below"]) for s in stages(frames, size)]
