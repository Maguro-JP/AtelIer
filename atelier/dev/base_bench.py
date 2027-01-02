"""元の絵の質を上げる方法（base_quality.py）を、同じ頼み・同じ種の 1 枚から描いて並べる台。

どれが良いかは絵を見て決める。数字（検品の指摘、瞳の色の差、細部の濃さ、秒、メモリの山）は見る所を探すために残す。
1 つ描くたびに保存し、1 つが落ちても残りを描く（終わりは失敗で返す）。

  python -m atelier.dev.base_bench 出力の置き場
  環境変数: BENCH_SUBJECT（SUBJECTS の名前）、BENCH_METHODS（コンマ区切り）、BENCH_SEED、BENCH_SIZE、BENCH_STEPS、BENCH_LARGE_STEPS、
            BENCH_FAKE=1（模型を読まずに、台の流れだけを確かめる）
方法: plain（拡大の模型だけ）、whole-強さ、map-崩れた手の強さ、hand-強さ（崩れた手だけを描く）、
      both-手の強さ@全体の強さ（崩れた手だけを描いてから、顔と手を弱めて全体を描き足し、広い色むらを元の絵に合わせる。@ が無ければ 0.35）、
      size-手の強さ@全体の強さ（both と同じ順で、大きく描けた顔と手だけを弱くする）、steps-歩数（1 段目の歩数を替えた絵）
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

SUBJECTS = {
    "wave": ((768, 1152), "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"),
    "mug": ((896, 1152), "1girl, solo, upper body, long hair, knit sweater, holding mug, indoors"),
    "room": ((1152, 896), "no humans, scenery, indoors, living room, wooden floor, window, curtains, sofa, table, plant"),
    "cat": ((1024, 1024), "no humans, cat, animal focus, sitting, windowsill, flower pot"),
}
METHODS = "plain,whole-0.35,map-0.55,whole-0.45,hand-0.6,steps-28"


class Peak:
    """囲んだ間の秒と、メモリの山（GB）"""

    def __enter__(self):
        from atelier.ai.memory_budget import rss_gb
        self.top, self._off, self._at = rss_gb(), threading.Event(), time.time()

        def watch():
            while not self._off.wait(0.5):
                self.top = max(self.top, rss_gb())
        self._thread = threading.Thread(target=watch, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._off.set()
        self._thread.join()
        self.seconds = round(time.time() - self._at, 1)


class Real:
    """本物の模型"""

    def __init__(self, steps):
        from atelier.ai.engine import Painter
        from atelier.bench.hires_bench import default_model, fetch_checkers, fetch_painter
        model = os.environ.get("BENCH_MODEL") or default_model()
        fetch_painter(model)
        fetch_checkers()
        self.painter = Painter(model, steps=steps)
        self.large_steps = int(os.environ.get("BENCH_LARGE_STEPS") or 28)

    def base(self, prompt, seed, size, steps=None):
        usual = self.painter.steps
        self.painter.steps = steps or usual
        try:
            return self.painter.paint(prompt, seed, size=size).convert("RGB")
        finally:
            self.painter.steps = usual

    def enlarge(self, image):
        from atelier.dev import base_quality as bq
        return bq.enlarge(image, self.painter.redraw_scale(image.size))   # 空きに合わせて倍率が下がる機械もある

    def large(self, prompt, seed, big, strengths):
        from atelier.dev import base_quality as bq
        return bq.draw_large(self.painter, prompt, seed, big, strengths, self.large_steps)

    def look(self, image, prompt):
        from atelier.ai import phases
        points = phases.Checks.points(image)["points"]
        return points, phases.Checks.hands(image, prompt)


class Fake:
    """模型を読まない偽物。台の流れ（どの方法が何を渡すか、残す物）だけを確かめる"""

    def __init__(self, _steps):
        self.asked = []

    def base(self, prompt, seed, size, steps=None):
        from atelier.bench.hires_bench import FakePainter
        return FakePainter()._picture(size)

    def enlarge(self, image):
        return image.resize(tuple(int(v * 1.5) for v in image.size))

    def large(self, prompt, seed, big, strengths):
        self.asked.append((prompt, big.size, strengths))
        return big.point(lambda v: min(255, v + 9))

    def look(self, image, prompt):
        w, h = image.size
        box = [int(w * .3), int(h * .5), int(w * .4), int(h * .6)]
        return ({"left_wrist": (w * .35, h * .52), "left_elbow": (w * .35, h * .4), "left_shoulder": (w * .35, h * .25),
                 "left_hip": (w * .4, h * .5), "nose": (w * .5, h * .1), "left_eye": (w * .52, h * .09), "right_eye": (w * .48, h * .09)},
                {"readable": True, "bad": ["偽の指摘"], "hands": [{"box": box, "bad": ["偽の指摘"]}]})


def detail(image) -> dict:
    """粒（1〜2 画素の揺れ）と、それより大きい細部の濃さ"""
    import numpy as np
    from scipy.ndimage import gaussian_filter
    y = np.asarray(image.convert("L"), np.float32)
    s = min(image.size) / 768   # 絵の大きさが違っても、同じ物の細かさで比べる
    return {"detail": round(float(np.abs(gaussian_filter(y, 1.5 * s) - gaussian_filter(y, 6 * s)).mean()), 3),
            "grain": round(float(np.abs(y - gaussian_filter(y, 1.0)).mean()), 3)}


def boxes_of(points, hands, person: bool):
    """(顔の枠, [(手の枠, 崩れているか)])。人のいない頼みでは見ない（猫の足を手と読む）"""
    from atelier.ai import phase_tools as pt
    if not person:
        return None, []
    return pt.face_box(points), [(list(h["box"]), bool(h.get("bad"))) for h in hands.get("hands", []) if h.get("seen", True)]


def run(out: Path, maker=None) -> int:
    from atelier.dev import base_quality as bq
    out.mkdir(parents=True, exist_ok=True)
    size, prompt = SUBJECTS[os.environ.get("BENCH_SUBJECT") or "wave"]
    if os.environ.get("BENCH_SIZE"):
        size = tuple(int(v) for v in os.environ["BENCH_SIZE"].split("x"))
    seed, steps = int(os.environ.get("BENCH_SEED") or 7), int(os.environ.get("BENCH_STEPS") or 40)
    person = "no humans" not in prompt
    kit = (maker or (Fake if os.environ.get("BENCH_FAKE") == "1" else Real))(steps)
    rows, failed = [], []

    def keep(name, image, peak):
        from atelier.qc import picture_flaws
        image.save(out / f"{name}.png")
        row = {"name": name, "size": list(image.size), "seconds": peak.seconds, "peak_gb": round(peak.top, 2), **detail(image)}
        points, hands = kit.look(image, prompt) if person else ({}, {})
        if person:
            row.update(points={k: [round(float(v), 1) for v in p[:2]] for k, p in points.items()},
                       hands=[{"box": list(h["box"]), "bad": h.get("bad")} for h in hands.get("hands", [])],
                       bad=hands.get("bad"), readable=hands.get("readable"), eyes=picture_flaws.eye_colors(image, points, True))
        rows.append(row)
        (out / "bench.json").write_text(json.dumps({"prompt": prompt, "seed": seed, "steps": steps, "rows": rows, "failed": failed},
                                                   ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print("BASE", json.dumps({k: v for k, v in row.items() if k != "points"}, ensure_ascii=False, default=str), flush=True)
        return points, hands

    with Peak() as peak:
        base = kit.base(prompt, seed, size)
    points, hands = keep("base", base, peak)
    face, spots = boxes_of(points, hands, person)
    with Peak() as peak:
        big = kit.enlarge(base)
    k = big.width / base.width

    def grow(box):
        return [v * k for v in box]

    made = {}   # 手を描き直した絵。続きの方法が、同じ描き直しを 2 度しない

    def mend(value, by_size):
        """崩れた手だけを描き直した絵。崩れた手が無ければ None"""
        now = None
        for words in (bq.OPEN_HAND, bq.LOWERED_HAND):   # 手の様子の違う手に、同じ言葉を渡さない
            mine = [(grow(b), bq.hand_strength(b, value) if by_size else value)
                    for b, bad in spots if bad and bq.hand_words(b, points) == words]
            if mine:
                now = now or big
                grid = bq.strength_map(big.size, mine, 0.0)
                now = bq.inside(kit.large(bq.hand_prompt(words, prompt), seed, now, grid), now, grid)
        return now

    def one(method, value, whole=bq.WHOLE):
        """1 つの方法の絵。この題材で意味の無い方法は None"""
        if method == "plain":
            return big
        if method == "steps":
            return kit.base(prompt, seed, size, int(value))
        if method == "whole":
            return kit.large(prompt, seed, big, value)
        if method == "map":
            if face is None and not spots:
                return None   # 顔も手も無い絵では、絵全体と同じになる
            at = [(grow(b), bq.KEEP) for b in ([face] if face else []) + [b for b, bad in spots if not bad]]
            at += [(grow(b), value) for b, bad in spots if bad]
            return kit.large(prompt, seed, big, bq.strength_map(big.size, at))
        if method in ("both", "size"):
            by_size = method == "size"
            key = f"{'mended' if by_size else 'hand'}-{value}"
            if key not in made:
                made[key] = mend(value, by_size)
            mended = made[key] or big
            keep_face = bq.face_keep(points) if by_size else bq.KEEP
            # 大きい手は、描き直しの上限の半分（0.2）に弱める。小さい手は both と同じ
            at = [(grow(b), min(bq.KEEP, bq.hand_strength(b, 1) / 2) if by_size else bq.KEEP) for b, _bad in spots]
            at += [(grow(face), keep_face)] if face else []
            drawn = kit.large(prompt, seed, mended, bq.strength_map(big.size, at, whole) if at else whole)
            return bq.tone(drawn, mended)
        if method == "hand":
            return mend(value, False)
        raise ValueError(f"知らない方法です: {method}")

    for name in (os.environ.get("BENCH_METHODS") or METHODS).split(","):
        method, _, rest = name.strip().partition("-")
        value, _, whole = rest.partition("@")
        try:
            if method == "plain":
                keep(name, big, peak)
                continue
            with Peak() as took:
                image = one(method, float(value or 0), float(whole or bq.WHOLE))
            if image is None:
                print("BASE", name, "この題材では描く所がありません", flush=True)
            else:
                if method == "hand":
                    made[f"hand-{float(value)}"] = image
                keep(name, image, took)
        except Exception:   # noqa: BLE001  1 つの方法が落ちても、残りの方法の絵を残す（最後に失敗で返す）
            traceback.print_exc()
            failed.append(name)
    if failed:
        print("描けなかった方法:", failed, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
