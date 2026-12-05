"""描いた絵の工程を、MovieMaker 用のキーフレーム一式に書き出す入口。

絵を描くのは AtelIer、動画にするのは MovieMaker（Maguro-JP/MovieMaker）。
ここはその受け渡し: Pro モード（工程で描く描き方）で描いた絵について、
工程ごとの絵（ラフ画・アタリ・線画・下塗り・…・仕上げ）を工程の順に
並べ、最後に完成した絵そのものを置いた一式をフォルダに書き出す。
MovieMaker は一式の manifest.json を読んで、工程の絵をキーフレームにし、
間を補完して「描く過程」の動画にする。

工程の絵は、その回の作業の置き場（.stages の下）に phases.json と一緒に
残っている（atelier/ai/phases.py の save_img）。完成した絵の PNG には
置き場と工程の記録が埋めてある（atelier/ai/engine.py の _save）ので、
保存済みの絵からでも一式を作れる。工程で描いていない絵（工程の記録が
無い絵）は、過程の動画にはできないので、その旨を言って断る。

見せ方の並び（一式・GIF 共通）: 過程は白紙から始めて、最初に見せる絵の
ラフ画を筆の順に描く（描いている画面と同じ）。アタリのある絵では、続けて
アタリ（土台から起こした色分けガイドのレイヤーが残っていれば、その絵）を
筆の順に描き、それ以降の工程を順に重ねる。土台（頼みの言葉そのままで
描いた色の付いた一発の絵）は内側の基準で、最初から完成に近い絵を見せる
ことになるので見せない（利用者の決まり。土台は工程の絵に入っていない）。
前の版が残した記録は、ラフ画の工程を前の名前で持っている。読むときに
今の名前に読み替える（atelier/ai/phases.py の phase_name）。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

FORMAT = "atelier.keyframes.v1"   # 一式の形式の名前。MovieMaker 側と合わせる
FINAL_NAME = "完成"               # 工程の絵と完成した絵が違うときに、最後に足す絵の名前
ROUGH_NAME = "ラフ画"             # 最初に見せる工程の絵
ATARI_NAME = "アタリ"             # ガイドのレイヤーに替えて、筆の順に描いて見せる工程
PAPER_NAME = "白紙"               # 一式の先頭に置く、まだ何も描かれていない紙の絵の名前
ATARI_PARTS = 6                   # アタリを白紙から何枚に分けて見せるか（途中の枚数。完成したアタリは別に足す）


def _phase_rows(meta: dict, keep: Path | None) -> list[dict]:
    """工程の記録（名前と絵の置き場）を読む。PNG に埋めた記録を先にし、
    無ければ作業の置き場の phases.json を読む"""
    rows = meta.get("phases")
    if not (isinstance(rows, list) and any(isinstance(r, dict) and r.get("image") for r in rows)):
        rows = None
        if keep is not None:
            try:
                rec = json.loads((keep / "phases.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rec = {}
            if isinstance(rec, dict) and isinstance(rec.get("phases"), list):
                rows = rec["phases"]
    return [r for r in (rows or []) if isinstance(r, dict)]


def collect(src: str | Path) -> tuple[dict, list[tuple[str, Path]], Path]:
    """完成した絵から、工程の絵を工程の順に集める。

    返すのは (埋まっていた記録, [(工程の名前, 絵の置き場), ...], 完成した絵の置き場)。
    工程の絵が 1 枚も無い絵は ValueError で断る"""
    from atelier.ai import phases
    from atelier.ai.finishers import sidecar

    src = Path(src)
    if not src.is_file():
        raise ValueError(f"絵が見つかりません: {src}")
    meta = sidecar(src)
    keep = Path(str(meta.get("stages") or "")) if meta.get("stages") else None
    rows = _phase_rows(meta, keep)
    order = {name: i for i, name in enumerate(phases.NAMES)}
    picked: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    def name_of(row) -> str:
        return phases.phase_name(str(row.get("phase") or ""))   # 前の名前で残した記録も、今の名前の工程として並べる

    for row in sorted((r for r in rows if r.get("image")),
                      key=lambda r: order.get(name_of(r), len(order))):
        p = Path(str(row["image"]))
        if not p.is_file() or p in seen:
            continue   # 無くなった工程の絵は飛ばす（残りの工程で一式は作れる）
        seen.add(p)
        picked.append((name_of(row) or p.stem, p))
    if not picked:
        raise ValueError("この絵には工程の記録がありません。工程で描いた絵（Pro モード）だけが、過程の動画用に書き出せます")
    return meta, picked, src


def _atari_guide(meta: dict) -> Path | None:
    """アタリのガイド（土台の絵から起こした、部位ごとに色分けしたガイド）の絵。

    工程の作業置き場にレイヤーのファイル（layer-*-アタリ.png）として残っている
    （atelier/ai/phases.py が下塗りのときにレイヤーをファイルにも残す）。
    無ければ None（アタリの工程の絵を使う）"""
    keep = Path(str(meta.get("stages") or "")) if meta.get("stages") else None
    if keep is None or not keep.is_dir():
        return None
    found = sorted(keep.glob("layer-*-アタリ.png"))
    return found[-1] if found else None


def _process_sequence(meta: dict, picked: list[tuple[str, Path]]) -> list[tuple[str, Path]] | None:
    """過程の見せ方の並び。アタリのある絵では、最初に見せるラフ画（あれば）、
    アタリ（ガイドのレイヤーが残っていればその絵）、アタリより後の工程の順に
    する。アタリの無い絵では None（工程の絵をそのまま並べる）"""
    for i, (name, _p) in enumerate(picked):
        if name == ATARI_NAME:
            guide = _atari_guide(meta)
            rough = [x for x in picked[:i] if x[0] == ROUGH_NAME]
            return rough + [(ATARI_NAME, guide if guide is not None else picked[i][1])] + picked[i + 1:]
    return None


def _atari_steps(atari, parts: int = ATARI_PARTS, before=None) -> list | None:
    """前の絵（before。無ければ白紙）からアタリの絵までを、筆の順（brush_reveal）に
    分けた途中の絵。ラフ画を白紙から描く所にも同じ分け方を使う。

    [前の絵, 途中…, アタリの絵] を返す。線は 1 本ずつ順に現れる（Plan の決まり）。
    再構成できないとき（部品が無い・差が無い）は None"""
    try:
        from PIL import Image
        from atelier.paint import brush_reveal
        paper = before if before is not None else Image.new("RGB", atari.size, "white")
        plan = brush_reveal.Plan(paper, atari)
        if plan.empty():
            return None
        frames = [paper]
        for j in range(1, parts + 1):
            f = plan.frame(j / (parts + 1))
            if f.tobytes() != frames[-1].tobytes():
                frames.append(f)
        if frames[-1].tobytes() != atari.tobytes():
            frames.append(atari)
        return frames if len(frames) >= 3 else None
    except Exception:   # noqa: BLE001  再構成が使えない環境では、白紙→アタリの 2 枚で出す（呼び側）
        return None


def export_keyframes(src: str | Path, out_dir: str | Path | None = None) -> Path:
    """工程の絵と完成した絵を、MovieMaker 用の一式（フォルダ）に書き出す。

    一式の中身: 工程の順の PNG（01-工程名.png …）と manifest.json。
    アタリのある絵では見せ方の並びにする: 先頭は白紙、次にラフ画（あれば）と
    アタリを、それぞれ筆の順に分けた途中の絵（工程の名前で複数枚）、それ以降の
    工程が続く。アタリの無い絵では工程の絵をそのまま並べる。
    最後のキーフレームは完成した絵そのものにする: 最後の工程の絵が
    完成した絵とバイト単位で同じならそれを最後とし、違うなら完成した
    絵を final.png として足す。返すのは一式のフォルダ"""
    from PIL import Image

    meta, picked, src = collect(src)
    out = Path(out_dir) if out_dir else src.parent / f"{src.stem}-movie"
    out.mkdir(parents=True, exist_ok=True)
    final_bytes = src.read_bytes()
    with Image.open(src) as im:
        size = [im.width, im.height]
    stages: list[dict] = []

    def put(name: str, path: Path | None = None, image=None) -> None:
        fname = f"{len(stages) + 1:02d}-{name}.png"
        if image is not None:
            image.save(out / fname)
        else:
            shutil.copyfile(path, out / fname)
        stages.append({"name": name, "file": fname})

    seq = _process_sequence(meta, picked)
    if seq is not None:
        # 見せ方: 白紙から、ラフ画（あれば）とアタリを筆の順に 1 本ずつ描き、それ以降の工程を重ねる
        k = next(j for j, (name, _p) in enumerate(seq) if name == ATARI_NAME)
        prev = Image.new("RGB", (size[0], size[1]), "white")
        put(PAPER_NAME, image=prev)
        for name, p in seq[:k + 1]:
            img = _on_canvas(p, (size[0], size[1]))
            steps = _atari_steps(img, before=prev)
            # 筆の再構成が使えないときも、出だしは白紙にして、工程の絵を 1 枚で足す
            for f in (steps[1:] if steps is not None else [img]):
                put(name, image=f)
            prev = img
        rest = seq[k + 1:]
    else:
        rest = picked
    for name, p in rest:
        put(name, path=p)
    if (out / stages[-1]["file"]).read_bytes() == final_bytes:
        stages[-1]["final"] = True
    else:
        shutil.copyfile(src, out / "final.png")
        stages.append({"name": FINAL_NAME, "file": "final.png", "final": True})
    manifest = {
        "format": FORMAT,
        "request": str(meta.get("text") or ""),
        "size": size,
        "source": src.name,
        "stages": stages,
        "final": stages[-1]["file"],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def _gif_target(size: tuple[int, int], max_size: int) -> tuple[int, int]:
    """GIF のキャンバスの大きさ。長い辺が max_size を超えるときだけ、比を保って縮める"""
    w, h = size
    scale = min(1.0, max_size / max(w, h))
    return max(1, round(w * scale)), max(1, round(h * scale))


def _on_canvas(path: Path, target: tuple[int, int]):
    """絵を GIF のキャンバスに載せる。透明な所は紙（白）で埋め、比を保って中央に置く"""
    from PIL import Image
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
    paper = Image.new("RGBA", rgba.size, "white")
    paper.alpha_composite(rgba)
    rgb = paper.convert("RGB")
    rgb.thumbnail(target)
    canvas = Image.new("RGB", target, "white")
    canvas.paste(rgb, ((target[0] - rgb.width) // 2, (target[1] - rgb.height) // 2))
    return canvas


def _stroke_frames(images: list, total_frames: int) -> list | None:
    """工程の絵の列を、brush_reveal の筆の運びでつないだフレームにする。
    白紙から最初の工程へ、工程から工程へ、最後の工程から完成へと、前の絵から
    次の絵への Plan を作り、筆の進みに沿って等間隔に絵を取る。線が筆先から
    伸び、塗りが広がる、連続した過程になる。差の無い移りは飛ばす。
    再構成できないとき（部品が無い・全ての移りに差が無い）は None"""
    try:
        from PIL import Image
        from atelier.paint import brush_reveal
        plans = []
        prev = Image.new("RGB", images[0].size, "white")
        first = prev   # 過程は白紙から始まる。先頭の 1 枚はまだ何も描かれていない紙
        for im in images:
            plan = brush_reveal.Plan(prev, im)
            if not plan.empty():
                plans.append(plan)
            prev = im
        if not plans:
            return None
        weights = [max(1, len(p.strokes)) for p in plans]
        whole = sum(weights)
        frames = [first]
        for plan, wgt in zip(plans, weights):
            m = max(3, round(total_frames * wgt / whole))
            frames.extend(plan.frame(j / m) for j in range(1, m + 1))
        return frames
    except Exception:   # noqa: BLE001  再構成が使えない絵・環境では簡易版に落とす（呼び側がその旨を出す）
        return None


def export_gif(src: str | Path, out_path: str | Path | None = None, *,
               max_size: int = 512, frame_ms: int = 90, stage_ms: int = 600,
               final_ms: int = 2000, total_frames: int = 120) -> tuple[Path, str]:
    """描く過程をアニメーション GIF に書き出す。返すのは (GIF の置き場, 作り方)。

    作り方は "strokes"（工程の絵の列を筆の運びでつないだ再構成。線が伸びて
    塗りが広がる連続した過程）か "stages"（工程の絵をそのままつないだ簡易版）。
    簡易版になるのは、工程の絵が 1 枚しか残っていない絵や、再構成できない
    絵だけ。呼び側は "stages" のとき、その旨を利用者に出すこと。
    並びは一式と同じ見せ方: 白紙からラフ画を描き始め、アタリのある絵では
    続けてアタリ（ガイドのレイヤーがあればその絵）を描く。
    最後のフレームは完成した絵そのもので、final_ms だけ長く止める。
    工程の記録が無い絵は collect と同じく ValueError で断る"""
    _meta, picked, src = collect(src)
    out = Path(out_path) if out_path else src.parent / f"{src.stem}-process.gif"
    seq = _process_sequence(_meta, picked)
    base = seq if seq is not None else picked
    paths = [p for _, p in base]
    if paths[-1].read_bytes() != src.read_bytes():
        paths.append(src)   # 最後は完成した絵そのもの（キーフレーム一式と同じ並び）
    from PIL import Image
    with Image.open(src) as im:
        target = _gif_target(im.size, max_size)
    images = [_on_canvas(p, target) for p in paths]
    frames = _stroke_frames(images, total_frames) if len(base) >= 2 else None
    if frames:
        source = "strokes"
        kept = frames[:1]
        for f in frames[1:]:   # 何も変わっていないフレームは足さない（タイムラプスの記録と同じ）
            if f.tobytes() != kept[-1].tobytes():
                kept.append(f)
        frames = kept
        durations = [frame_ms] * (len(frames) - 1) + [final_ms]
    else:
        source = "stages"
        frames = images
        durations = [stage_ms] * (len(frames) - 1) + [final_ms]
    frames[0].save(out, save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)
    return out, source
