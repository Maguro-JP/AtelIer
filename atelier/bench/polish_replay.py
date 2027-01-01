"""本物の回の原画と、本物の模型が描いた高画質の絵を使い、Pro の流れ（筆で描く工程と本物の検品）を模型なしで流して、
仕上げの前の高画質の描き込みが、流れの中で採られるかを確かめる（確かめ用。main には入れない）。"""
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image


class Replay:
    """描き済みの絵を返す描き手。構図の絵は本物の回の原画、高画質の描き込みは本物の模型が描いた絵。ほかの描き重ねと直しは、絵を変えずに返す"""
    model = "fake"
    abilities = (True, True)
    steps = 15
    stop = False

    def __init__(self, source, polished):
        self.source, self.polished, self.calls = source, polished, []

    def ready(self):
        return True

    def paint(self, prompt, seed, on_step=None, **kw):
        base = kw.get("base")
        self.calls.append(["paint", seed, base is not None, kw.get("strength")])
        if on_step:
            on_step(1, 1)
        return (base if base is not None else self.source).convert("RGB").copy()

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.calls.append(["refine", seed, strength])
        return image.convert("RGB").copy()

    def redraw(self, prompt, seed, image, mask, strength=0.45, on_step=None, reference=None, ref_scale=0.6, clean=False,
               max_scale=None, sharp=False):
        from atelier.ai import phases
        whole = mask.getextrema()[0] == 255
        self.calls.append(["redraw", seed, strength, max_scale, sharp, whole])
        if sharp and strength == phases.POLISH and whole and image.size == self.polished.size:
            out = self.polished.copy()
            out.scale, out.widened = 1.5, True
            return out
        return image.convert("RGB").copy()


def main(out: Path) -> None:
    from atelier.ai import phases
    from tests import pro_stop
    out.mkdir(parents=True, exist_ok=True)
    checks = phases.Checks
    if os.environ.get("REPLAY_CHECKS") == "clean":   # 手元で台本の流れだけを確かめるとき
        from tests.test_phase_tools import Clean as checks
    else:
        from huggingface_hub import snapshot_download
        from atelier.ai import two_stage
        from atelier.files.paths import HUB
        from atelier.person import hand_check
        from atelier.qc import parts as qcparts
        from atelier.qc import request_check
        for fetch in (lambda: snapshot_download(two_stage.POSE, cache_dir=str(HUB), allow_patterns=dict(two_stage.PARTS)[two_stage.POSE]),
                      lambda: request_check._tagger(True), lambda: hand_check.ensure_models(True),
                      lambda: hand_check.ensure_feet_model(True), lambda: qcparts.fetch(only=["person", "parts"])):
            try:
                fetch()
            except Exception as e:   # noqa: BLE001
                print("FETCH_FAILED", repr(e), flush=True)
    root = Path(__file__).resolve().parents[2] / "library" / "handtries"
    source, polished = (Image.open(root / name).convert("RGB") for name in ("source-p03.png", "polished-p03.png"))
    painter, bases, t = Replay(source, polished), [], time.time()

    def say(message):
        print(f"[{round(time.time() - t)}s] {message}", flush=True)

    def on_base(image):   # 原画が替わるたびに知らせる（高画質の絵を採ると、仕上げの始めに 1 回来る）
        bases.append(image)
        print("BASE", len(bases), flush=True)

    got = pro_stop.draw(painter, os.environ["BENCH_PROMPT"], 7, source.size, out / "s", checks=checks, prefer_quality=True,
                        say=say, on_base=on_base)
    print("CALLS", json.dumps(painter.calls, default=str), flush=True)
    rows = [row for row in got["phases"] if row["phase"] == "仕上げ"]
    print("POLISH", json.dumps([(row.get("numbers") or {}).get("polish") for row in rows], ensure_ascii=False, default=float), flush=True)
    print("GATE", json.dumps(got.get("gate"), ensure_ascii=False, default=str)[:4000], flush=True)
    for i, base in enumerate(bases):
        base.save(out / f"base{i + 1}.png")
    if got.get("image") is not None:
        got["image"].save(out / "final.png")
    print("END", json.dumps({"seconds": round(time.time() - t), "bases": len(bases), "stopped": got.get("stopped"),
                             "complete": got.get("complete")}), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
