"""描いた絵の工程を、MovieMaker 用のキーフレーム一式に書き出す入口。

絵を描くのは AtelIer、動画にするのは MovieMaker（Maguro-JP/MovieMaker）。
ここはその受け渡し: Pro モード（工程で描く描き方）で描いた絵について、
工程ごとの絵（サムネイル・アタリ・線画・下塗り・…・仕上げ）を工程の順に
並べ、最後に完成した絵そのものを置いた一式をフォルダに書き出す。
MovieMaker は一式の manifest.json を読んで、工程の絵をキーフレームにし、
間を補完して「描く過程」の動画にする。

工程の絵は、その回の作業の置き場（.stages の下）に phases.json と一緒に
残っている（atelier/ai/phases.py の save_img）。完成した絵の PNG には
置き場と工程の記録が埋めてある（atelier/ai/engine.py の _save）ので、
保存済みの絵からでも一式を作れる。工程で描いていない絵（工程の記録が
無い絵）は、過程の動画にはできないので、その旨を言って断る。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

FORMAT = "atelier.keyframes.v1"   # 一式の形式の名前。MovieMaker 側と合わせる
FINAL_NAME = "完成"               # 工程の絵と完成した絵が違うときに、最後に足す絵の名前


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
    for row in sorted((r for r in rows if r.get("image")),
                      key=lambda r: order.get(str(r.get("phase") or ""), len(order))):
        p = Path(str(row["image"]))
        if not p.is_file() or p in seen:
            continue   # 無くなった工程の絵は飛ばす（残りの工程で一式は作れる）
        seen.add(p)
        picked.append((str(row.get("phase") or p.stem), p))
    if not picked:
        raise ValueError("この絵には工程の記録がありません。工程で描いた絵（Pro モード）だけが、過程の動画用に書き出せます")
    return meta, picked, src


def export_keyframes(src: str | Path, out_dir: str | Path | None = None) -> Path:
    """工程の絵と完成した絵を、MovieMaker 用の一式（フォルダ）に書き出す。

    一式の中身: 工程の順の PNG（01-工程名.png …）と manifest.json。
    最後のキーフレームは完成した絵そのものにする: 最後の工程の絵が
    完成した絵とバイト単位で同じならそれを最後とし、違うなら完成した
    絵を final.png として足す。返すのは一式のフォルダ"""
    from PIL import Image

    meta, picked, src = collect(src)
    out = Path(out_dir) if out_dir else src.parent / f"{src.stem}-movie"
    out.mkdir(parents=True, exist_ok=True)
    final_bytes = src.read_bytes()
    stages: list[dict] = []
    for i, (name, p) in enumerate(picked):
        fname = f"{i + 1:02d}-{name}.png"
        shutil.copyfile(p, out / fname)
        stages.append({"name": name, "file": fname})
    if (out / stages[-1]["file"]).read_bytes() == final_bytes:
        stages[-1]["final"] = True
    else:
        shutil.copyfile(src, out / "final.png")
        stages.append({"name": FINAL_NAME, "file": "final.png", "final": True})
    with Image.open(src) as im:
        size = [im.width, im.height]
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
