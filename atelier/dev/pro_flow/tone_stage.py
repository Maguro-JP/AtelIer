"""新しい Pro の「トーン」の工程。清書の後、下塗りの前に、漫画のように面ごとのトーンを貼る。

- 貼る所は清書のレイヤーの線だけから求める（tone_gaps、tone_shade）。貼る前に線の切れと段差を見つけ、その所にかかるトーンは後に回す。
  ほかを貼り終えたら、間違いの線だけを清書のレイヤーで 1 本ずつ直し、直した所のトーンを続けて貼ってから下塗りへ進む
- トーンのレイヤーは清書の線のすぐ下に立てる。色の絵では、下塗りが上から不透明に覆って見えなくなる（隠しも消しもしない）。
  下塗りの行き先と塗る順は、トーンを外した見え方から決める（点の色を絵の具に混ぜない）
- 貼る運びを作り終えたら、同じ裏のスレッドで下塗りの塗る順を作り始める。トーンを貼っている間に進むので、下塗りの始めで待たない
- 白黒の絵は漫画として、線とトーンで完成にする。色の工程には描く物が無い
"""
from __future__ import annotations

import time

import numpy as np
from PIL import Image

NAME = "トーン"
LAYER = "線の下のトーン"   # 工程のレイヤーの鍵。画面のレイヤーの名前は「トーン」。頼みの網点のレイヤー（pro_layers.SPLITS の「トーン」）は塗りの上に
                           # 置く物で、同じ鍵にすると順位の表（pro_layers.rank）が塗りをトーンの下に差し込む
MEDIUM = "tone"
MONO = 12          # 色みの幅（0〜255）がこれより小さい絵は、白黒の漫画とみる（私の推測）
SAME = 1 / 400     # 線の画素の違いがこの割合までなら、絵を作るときに求めた面と濃さを使う（私の推測）
NEAR = 3           # 直す所のまわりの、後に回すトーンを決める近さ（画素）


# ---- 工程の並び ----
def names() -> list:
    """新しい Pro の工程の名前を、描く順に"""
    from atelier.ai import pro_design
    return [p.name for p in pro_design.LINES] + [NAME] + [p.name for p in pro_design.COLORS]


def is_mono(picture) -> bool:
    """白と黒だけで描いた絵か"""
    a = np.asarray(picture.convert("RGB")).astype(int)
    return bool(np.percentile(np.ptp(a, axis=2), 99) < MONO)


def plan(picture, rgba, made=None):
    """塗り終わりの絵と清書のレイヤー（RGBA）から、(直す所, 濃さ, 種類, 線の画素)。
    made は前に求めた (線の画素, 濃さ, 種類)。線がほぼ同じなら、面と濃さを求め直さずに使う（描き始めを待たせない）"""
    from atelier.dev.pro_flow import tone_gaps, tone_shade
    gaps = tone_gaps.find(rgba)
    ink = tone_gaps.with_mends(np.asarray(rgba)[..., 3], gaps)
    if made is not None and made[0].shape == ink.shape and _alike(made[0], ink):
        return gaps, made[1], made[2], ink
    return gaps, *tone_shade.shade(picture, ink), ink


def _alike(a, b) -> bool:
    """2 枚の線の画素が、縁の 1 画素の違いを除いて同じか"""
    from scipy import ndimage
    near = np.ones((3, 3), bool)
    lost = (a & ~ndimage.binary_dilation(b, near)) | (b & ~ndimage.binary_dilation(a, near))
    return int(lost.sum()) <= SAME * max(1, int(a.sum()))


def make(picture, clean):
    """トーンの工程の Stage。clean は清書の Stage"""
    from atelier.dev.pro_flow import stages
    from atelier.paint import tone_layer
    t = time.perf_counter()
    _gaps, dense, kind, ink = plan(picture, np.asarray(clean.image))
    image = Image.fromarray(tone_layer.screen(dense), "RGBA")
    seen = Image.new("RGBA", image.size, "white")
    seen.alpha_composite(image)
    seen.alpha_composite(clean.image)
    stage = stages.Stage(NAME, LAYER, MEDIUM, image, seen.convert("RGB"), [], time.perf_counter() - t)
    stage.picture, stage.made = picture, (ink, dense, kind)
    return stage


def left_blank(names_and_layers, seen):
    """白黒の漫画の、描く物の無い色の工程"""
    from atelier.dev.pro_flow import stages
    return [stages.Stage(p.name, p.layer, p.medium, Image.new("RGBA", seen.size), seen) for p in names_and_layers]


# ---- 窓で描く（brush.Run から呼ぶ） ----
def _tone_layer(run):
    """トーンのレイヤー（無ければ、清書の線のすぐ下に立てる）"""
    from atelier.paint import pro_layers as pro
    from atelier.paint.canvas import Layer, blank
    layer = run.live.get(LAYER)
    if layer is not None:
        return layer
    canvas = run.window.canvas
    layer = Layer(NAME, blank(*canvas.size_px()))
    at = run._index(run.live.get("清書"))
    pro.insert_layer(canvas, at if at >= 0 else pro.insert_at(canvas.layers, run.live, "塗り"), layer)
    run.live[LAYER] = layer
    return layer


def prepare(run, stage):
    """トーンを貼る頼み。直す線のある所のトーンは、直した後に回す（steps）"""
    from atelier.dev.pro_flow import tone_gaps
    from atelier.dev.pro_flow.tone_rub import RubJob
    from atelier.paint import tone_layer, tool_motion
    window, canvas = run.window, run.window.canvas
    layer = _tone_layer(run)
    canvas.rebuild()
    if hasattr(window, "_refresh_layers"):
        window._refresh_layers()
    index = run._index(layer)
    size = tuple(canvas.size_px())
    clean = run.live.get("清書")
    lines = run._pixels(clean).copy() if clean is not None else np.zeros((size[1], size[0], 4), np.uint8)
    picture = stage.picture if stage.picture.size == size else _fitted(stage.picture, size)
    undone = run.undrawn.pop(stage.name, [])   # 線を直している途中で止めた回の、まだ引いていない線
    for op in undone:
        if op.kind == "line":   # これから引く線として見る（同じ所をもう一度、切れとして数えない）
            wall = np.zeros(lines.shape[:2], bool)
            tone_gaps.draw_on(wall, op.points, op.size)
            lines[wall] = (*op.color, 255)
    run.tone = state = {"undone": undone, "gaps": [], "target": None, "dense": None, "kind": None, "mended": []}

    def work():
        gaps, dense, kind, _ink = plan(picture, lines, stage.made)
        target = tone_layer.screen(dense)
        state.update(gaps=gaps, dense=dense, kind=kind, target=target, found=len(gaps))
        return target, np.where(_waiting(gaps, kind), 0, kind), dense
    run.goal = None
    return index, RubJob(size, run._pixels(layer), work, tool_motion.stage_speed(LAYER, 0), after=ahead(run))


def _waiting(gaps, kind):
    """直す所にかかるトーンの 1 枚（bool）。線を直してから貼る"""
    from scipy import ndimage
    from atelier.dev.pro_flow import tone_gaps
    if not gaps:
        return np.zeros(kind.shape, bool)
    near = np.zeros(kind.shape, bool)
    for g in gaps:
        tone_gaps.draw_on(near, g.path, g.width + 2 * NEAR)
    out = np.zeros(kind.shape, bool)
    for k in np.unique(kind[near & (kind > 0)]):
        lab, _n = ndimage.label(kind == k)
        out |= np.isin(lab, np.unique(lab[near & (kind == k)]))
    return out


def steps(run, stage) -> list:
    """貼り始めたあとに続ける仕事: 線を 1 本ずつ直す、直した所のトーンを貼る、記録する"""
    return [lambda: mend(run, stage), lambda: rest(run, stage), lambda: note(run, stage)]


def mend(run, stage):
    """清書のレイヤーの、切れと段差の線だけを 1 本ずつ直す頼み。直す所が無ければ None"""
    from atelier.dev.pro_flow import tone_gaps
    from atelier.paint import tool_motion
    from atelier.paint.draft_line_job import DraftLineJob
    log = run.window._pro_tool_queue.log
    run.tone["rub"] = dict(log[-1]) if log and log[-1]["name"] == stage.name else {}
    run.tone["frames"] = getattr(run.window._pro_tool_queue.player.job, "frames", 0)
    gaps, clean = run.tone["gaps"], run.live.get("清書")
    index = run._index(clean)
    if not (gaps or run.tone["undone"]) or index < 0 or run._shut_out(stage, clean):
        return None
    ops = run.tone["undone"] + [op for g in gaps for op in tone_gaps.ops(g)]
    size = tuple(run.window.canvas.size_px())
    job = DraftLineJob(Image.new("RGB", size, "white"), "line", "gpen", plan=ops, erase=True,
                       pace_x=tool_motion.stage_speed("清書", 0))
    job.line_x = tool_motion.line_ratio("清書", 0)
    run.tone["mended"] = gaps
    return index, job


def rest(run, stage):
    """まだ貼っていないトーン（直した線にかかる面と、途中で止めた残り）を貼る頼み。無ければ None"""
    from atelier.dev.pro_flow.tone_rub import RubJob
    from atelier.paint import tool_motion
    layer, state = run.live.get(LAYER), run.tone
    index = run._index(layer)
    if index < 0 or state["target"] is None:
        return None
    have = run._pixels(layer)
    if not _apart(state["target"], have).any() or run._shut_out(stage, layer):
        return None
    return index, RubJob(have.shape[1::-1], have, lambda: (state["target"], state["kind"], state["dense"]),
                         tool_motion.stage_speed(LAYER, 0))


def _apart(target, have):
    return np.abs(target[..., 3].astype(int) - have[..., 3]) > 2


def note(run, stage):
    """描いた秒と、見つけた線・直した線・貼り残しを記録する"""
    layer, state = run.live.get(LAYER), run.tone
    if run._index(layer) < 0 or state["target"] is None:
        return None
    from atelier.dev.pro_flow import brush
    far = _apart(state["target"], run._pixels(layer))
    layer.tone = {"pattern": "halftone", "amount": 100, "shade": state["dense"]}   # 描いたあとに、レイヤーの欄で柄と濃さを変えられる
    row = {"name": stage.name, "seconds": round(time.monotonic() - run.began, 1), "strokes": state.get("rub", {}).get("strokes", 0),
           "frames": state.get("frames", 0), "waited": 0, "topped": 0, "gaps": len(state["gaps"]), "mended": len(state["mended"]),
           "left": int(far.sum()), "spots": brush._spots(far), "mean": round(float(far.mean()), 4), "most": int(far.any())}
    run.report = [x for x in run.report if x["name"] != stage.name] + [row]
    return None


def under_paint(run, stage) -> list:
    """塗る順を決めるときに外して見るレイヤー。下塗りはトーンを不透明に覆うので、点の色を行き先と絵の具に混ぜない"""
    layer = run.live.get(LAYER)
    return [layer] if layer is not None and stage.layer == "塗り" else []


# ---- 次の工程の計算を先に進める ----
def ahead(run):
    """トーンの次に描く下塗りの塗る順を、裏のスレッドで作り始める関数。先に作れない回（続き・下塗りの無い絵）は None"""
    from atelier.paint import pro_layers as pro, tool_motion
    from atelier.dev.pro_flow import brush
    drop(run)
    stage = next((s for s in run.stages if s.layer == "塗り"), None)
    if stage is None or stage.name in run.settled or "塗り" in run.live:
        return None
    image = pro.fit(stage.image, run.window.canvas.size_px())
    if brush.coats.way_of(image) != "cover":
        return None
    below = image.convert("RGB")   # 残らず覆うので、下の見え方は塗る順に入らない
    job = brush.PatchJob(below, below, np.zeros((*below.size[::-1], 4), np.uint8), "cover", tool_motion.stage_speed("塗り", 0),
                         least=brush.EARLY)
    run.ready = job

    def begin():
        if run.ready is job:
            job.ahead_from = time.monotonic()
            job.begin()
            job.begin = lambda: None   # 筆が受け取ったときに、もう一度作り始めない
    return begin


def take_ready(run, stage, below, goal, existing, way):
    """先に作り始めておいた頼みが、これから描く物と同じなら、それを返す"""
    job = getattr(run, "ready", None)
    if job is None or stage.layer != "塗り":
        return None
    run.ready = None
    if way == "cover" and not existing[..., 3].any() and np.array_equal(np.asarray(job.after), goal):
        return job
    job.close()
    return None


def drop(run):
    """使わなかった先回りの計算を終わらせる"""
    job, run.ready = getattr(run, "ready", None), None
    if job is not None:
        job.close()


def _fitted(picture, size):
    from atelier.paint import pro_layers as pro
    paper = Image.new("RGBA", size, "white")
    paper.alpha_composite(pro.fit(picture.convert("RGBA"), size))
    return paper.convert("RGB")
