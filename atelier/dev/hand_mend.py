"""広げた絵の上で、本当に崩れた手だけを描き直す。"""
from __future__ import annotations

from dataclasses import dataclass, field

WORDS = {
    "open": "correct hand, five fingers, anatomically correct fingers",
    "lowered": "arm at side, relaxed hand, hand hanging down, curled fingers, thumb, clean hand outline",
    "loose": "relaxed open hand, four fingers side by side, thumb, separate fingers, clean hand outline",
}


@dataclass
class Hand:
    box: list                 # 検品の枠（見た絵の座標）
    points: object            # 関節 21 点（同じ座標）
    measure: dict = field(default_factory=dict)
    bad: list = field(default_factory=list)
    score: float | None = None

    def grown(self, k: float) -> list:
        return [v * k for v in self.box]

    def told(self) -> dict:
        return {"box": [round(float(v)) for v in self.box], "bad": self.bad, "score": self.score, "fingers": self.measure.get("fingers")}


def look(image) -> list[Hand]:
    """絵の中の、関節まで読める手の全部（左から）"""
    from atelier.person import hand_check
    got = hand_check.check(image)
    spots = hand_check.finger_points(image.convert("RGB"))
    out = []
    for h in got["hands"]:
        x0, y0, x1, y1 = h["box"]
        mine = [p for p in spots if x0 <= p[[5, 9, 13, 17], 0].mean() <= x1 and y0 <= p[[5, 9, 13, 17], 1].mean() <= y1]
        if not mine:
            continue
        near = min(mine, key=lambda p: abs(p[:, 0].mean() - (x0 + x1) / 2) + abs(p[:, 1].mean() - (y0 + y1) / 2))
        out.append(Hand([x0, y0, x1, y1], near, h["measure"], list(h["bad"]), looks(image, h["box"])))
    return sorted(out, key=lambda h: h.box[0])


_READER: dict = {}


def looks(image, box) -> float | None:
    """手の見た目の点（大きいほど良い手）。模型が無ければ None"""
    import json
    import numpy as np
    from atelier.person import hand_judge
    if "session" not in _READER:
        try:
            import onnxruntime as ort
            if not hand_judge.ensure_model(True):
                return None
            _READER["session"] = ort.InferenceSession(str(hand_judge._model()), providers=["CPUExecutionProvider"])
            _READER["weights"] = np.asarray(json.loads(hand_judge.WEIGHTS.read_text(encoding="utf-8"))["weights"], np.float32)
        except (OSError, ValueError, ImportError):
            return None
    f = hand_judge._features(_READER["session"], image.convert("RGB"), box)
    return round(float((f / np.linalg.norm(f, axis=1, keepdims=True) @ _READER["weights"]).mean()), 2)


def labels_of(image):
    from atelier.ai import phase_tools
    return phase_tools.parts(image)


def gain(before, after, box):
    """同じ所の手の描き直しが、どれだけ良いか（1 より大きければはっきり良い）。比べられなければ None"""
    from atelier.ai import phases
    got = phases.Checks.hand_change(before, after, [box])
    return got["gains"][0] if got.get("readable") and got["gains"] else None


def area(base, hand: Hand, size, labels=None, things=()):
    """広げた絵の大きさ size に合わせた、手の囲み（0〜1）と、今の手の画素（真偽）"""
    import numpy as np
    from PIL import Image
    from atelier.dev import hand_shape
    m = Image.fromarray(hand_shape.soft_mask(base, hand.points, labels, things))
    mine = Image.fromarray(hand_shape.hand(base, hand.points, labels)[0])
    return np.clip(np.asarray(m.resize(size, Image.Resampling.BICUBIC)), 0, 1), np.asarray(mine.resize(size, Image.Resampling.NEAREST))


def asked(words: str, prompt: str) -> str:
    """手だけを描く回に渡す言葉"""
    from atelier.dev import base_quality as bq
    name, _, only = words.partition("-")
    if only:      # 頼みの言葉は、人数と服だけを残す試し
        return WORDS[name]
    if name != "open":
        prompt = ", ".join(t for t in (t.strip() for t in prompt.split(",")) if t.lower() not in bq.RAISED_TAGS)
    return f"{WORDS[name]}, {prompt}"


CHANGED = 12.0    # 描き直しで、これより大きく変わった画素だけを使う（私の推測）


def only_hand(drawn, big, grid, mine):
    """描き直した絵のうち、手の変わった所だけを、広げた絵に載せた物。囲みの中の壁や地は、模型の読み書きで色がわずかに変わり、
    囲みの形の薄い跡になるので、広げた絵の画素のまま残す"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a, b = np.asarray(big.convert("RGB"), np.float32), np.asarray(drawn.convert("RGB"), np.float32)
    k = np.clip(np.asarray(grid, np.float32) / 0.15, 0, 1)
    s = max(1.0, min(big.size) / 768)
    moved = (np.abs(ndimage.gaussian_filter(b, (0.7 * s, 0.7 * s, 0)) - ndimage.gaussian_filter(a, (0.7 * s, 0.7 * s, 0))).max(2) > CHANGED) & (k > 0)
    part, _n = ndimage.label(moved)
    size = np.bincount(part.ravel())
    size[0] = 0
    moved = (size > 40 * s * s)[part]
    moved |= mine      # 前の手があった所は、まるごと新しい絵にする（前の手の線を混ぜない）
    moved = ndimage.binary_fill_holes(ndimage.distance_transform_edt(~moved) <= 3 * s)
    k = k * np.clip(ndimage.gaussian_filter(moved.astype(np.float32), 1.2 * s) * 2 - 0.4, 0, 1)
    return Image.fromarray(np.clip(np.rint(a + (b - a) * k[..., None]), 0, 255).astype(np.uint8))
