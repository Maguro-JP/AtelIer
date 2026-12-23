"""拡張（各 Designer）の有無で、同じ絵の引き方と速さがどう変わるかを、並べて測る台。

    python3 -m atelier.bench.with_without <出力> [絵 ...]     絵を渡さなければ、人物 3 枚と物 1 枚の見本を使う

絵の模型は使わない。土台の絵から AtelIer が引くアタリと線画（目・前髪を含む）を、拡張ありと拡張なしの別々の起動で引き、
かかった秒、引いた線の数、絵に在る線のうち引けた割合を比べる。模型で 1 枚を描き切って比べるのは hires-bench の
「extensions: なし」（同じ種で、あり・なしの 2 回を動かす）。
見るのは 2 つ。拡張を入れた人の絵が、入れない人より良いこと。人物の写らない絵は、有無で 1 本も変わらないこと。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PEOPLE = ROOT / "library" / "samples" / "people"   # 開発の置き場の手本。道の文字列で書くと、配る一覧に絵が入る
SAMPLES = tuple(str(PEOPLE / f"{name}.png") for name in ("outfit-white-hoodie", "outfit-plaid-skirt", "age-teen-male"))
SIDE = 1024      # 利用者の絵と同じくらいの大きさで引く（長い辺）
NEAR = 2         # 引いた線から何画素の中なら、在る線を引けたとみるか


def thing():
    """人物の写らない見本。机の上のカップを、決まった形で描く"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (768, SIDE), (236, 230, 220))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 760, 768, SIDE), fill=(150, 110, 80), outline=(60, 40, 30), width=4)
    d.rounded_rectangle((230, 420, 520, 800), 40, fill=(200, 60, 50), outline=(50, 20, 20), width=5)
    d.ellipse((230, 385, 520, 455), fill=(90, 50, 40), outline=(50, 20, 20), width=5)
    d.arc((470, 500, 640, 700), -100, 100, fill=(50, 20, 20), width=14)
    return im


def opened(path: str):
    from PIL import Image
    if path == "thing":
        return thing()
    im = Image.open(path).convert("RGBA")
    paper = Image.new("RGBA", im.size, "white")
    paper.alpha_composite(im)
    k = SIDE / max(im.size)
    return paper.convert("RGB").resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)


def covered(picture, drawn) -> float:
    """絵の中の濃い線の画素のうち、引いた線のそばにある割合"""
    import numpy as np
    from scipy import ndimage as nd
    gray = np.asarray(picture.convert("L"), np.float32)
    lines = (nd.grey_closing(gray, 9) - gray) > 45
    ink = np.asarray(drawn.convert("L")) < 170
    if not lines.any():
        return 1.0
    return float((nd.distance_transform_edt(~ink) <= NEAR)[lines].mean())


def draw(path: str, person: bool, out: Path) -> dict:
    """1 枚のアタリと線画を引いて置き、数字を返す"""
    from atelier.ai import atari_strokes, focus_lines, scene_strokes, trace_lines
    from atelier.paint import stroke_render
    from atelier.person import bangs_lines, body_frame, eye_fit, eye_strokes, hair_strokes
    picture, name = opened(path), Path(path).stem
    t = time.perf_counter()
    frame = body_frame.measure(picture, {})
    frame = body_frame.with_guess(picture, frame) if person else frame
    atari, record = atari_strokes.strokes(picture, frame, person=person)
    got = {"atari_seconds": round(time.perf_counter() - t, 1), "atari_lines": len(atari), "atari_found": len(record["present"])}
    stroke_render.render(atari, picture.size).save(out / f"{name}-atari.png")
    t = time.perf_counter()
    lines, major = trace_lines.paths(picture)
    points = frame.get("points") or {}
    eyes = (eye_strokes.find(picture) or eye_fit.measure(picture, points)) if person else None
    hair = hair_strokes.mask(picture, picture.size) if person else None
    if person:
        lines, major = bangs_lines.place(picture, lines, major, points, eyes, picture.size)
        lines, major = focus_lines.sharp(picture, lines, major, picture.size)
    ink = scene_strokes.ink(picture, lines, "丸ペン", major_count=major, accepted_pen_grid=True, hair=hair, eyes=eyes, even=True)
    drawn = stroke_render.render(ink, picture.size)
    got.update(ink_seconds=round(time.perf_counter() - t, 1), ink_lines=len(ink), eyes=len(eyes or ()), covered=round(covered(picture, drawn), 4))
    drawn.save(out / f"{name}-ink.png")
    return got


def sheet(out: Path, path: str) -> None:
    """元の絵、なし（アタリ・線画）、あり（アタリ・線画）を 1 枚に並べる"""
    from PIL import Image
    name = Path(path).stem
    row = [opened(path)] + [Image.open(out / way / f"{name}-{kind}.png").convert("RGB") for way in ("without", "with") for kind in ("atari", "ink")]
    whole = Image.new("RGB", (sum(i.width + 12 for i in row), row[0].height), (120, 120, 120))
    x = 0
    for i in row:
        whole.paste(i, (x, 0))
        x += i.width + 12
    whole.save(out / f"{name}-compare.png")


def main(out: Path, pictures: list[str]) -> dict:
    from atelier import specialties
    pictures = pictures or [*SAMPLES, "thing"]
    runs = {}
    for way in ("without", "with"):
        (out / way).mkdir(parents=True, exist_ok=True)
        env = {**os.environ, **({specialties.dir_env(f): "none" for f in specialties.FIELDS} if way == "without" else {})}
        got = {}
        for p in pictures:   # 秒を比べるので、同時には動かさない
            r = subprocess.run([sys.executable, "-m", "atelier.bench.with_without", "--one", str(out / way), p], env=env, cwd=ROOT,
                               capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(f"{way} {p}: {r.stderr[-2000:]}")
            got[Path(p).stem] = json.loads(r.stdout.strip().split("\n")[-1])
        runs[way] = got
    for p in pictures:
        sheet(out, p)
        name = Path(p).stem
        a, b = runs["without"][name], runs["with"][name]
        print(name, "　".join(f"{k} {a[k]}→{b[k]}" for k in a), flush=True)
    (out / "with_without.json").write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    return runs


if __name__ == "__main__":
    if sys.argv[1] == "--one":
        print(json.dumps(draw(sys.argv[3], sys.argv[3] != "thing", Path(sys.argv[2]))))
    else:
        main(Path(sys.argv[1]).resolve(), sys.argv[2:])
