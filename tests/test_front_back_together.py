"""表（窓の筆）と裏（原画の直しと次の工程の計算）が同時に動く回の試験（B-874）。

前は、筆が工程を描き終わるまで裏の糸が止まり、原画の直しの間は筆が止まった。筆の代わりに 1 枚に決まった秒が掛かる口を使い、
時間の掛かる偽の描き手と偽の検品で、最後まで流す。同時に進めても、工程の絵は 1 画素も変わらない。

    python3 -m tests.test_front_back_together   # 前（筆を待つ）と後（同時に進める）の秒の表を出す
"""
import os
import sys
import threading
import time
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
HAND = (180, 180, 220, 220)
BODY = {"nose": (128, 70), "left_eye": (140, 62), "right_eye": (116, 62), "left_ear": (160, 66), "right_ear": (96, 66),
        "left_shoulder": (158, 125), "right_shoulder": (98, 125), "left_elbow": (175, 160), "right_elbow": (90, 170),
        "left_wrist": (192, 195), "right_wrist": (92, 215), "left_hip": (148, 230), "right_hip": (108, 230),
        "left_knee": (148, 300), "right_knee": (108, 300), "left_ankle": (148, 370), "right_ankle": (108, 370)}


class Front:
    """筆の代わり。渡された絵を届いた順に、1 枚 seconds 秒で描く。wait_only の印では、全部描き終わるまで返さない"""

    def __init__(self, seconds, apart, stop_when=None):
        self.seconds, self.apart, self.stop_when = seconds, apart, stop_when
        self.rows, self.waits, self.tags, self.most, self.end = [], [], [], 0, 0.0

    def left(self):
        return sum(1 for r in self.rows if r["end"] > time.monotonic())

    def __call__(self, img):
        tag = img.info.get(phases.PHASE_TAG)
        if tag is None:
            return
        now = time.monotonic()
        if not tag.get("wait_only"):
            self.end = max(now, self.end) + (seconds := self.seconds.get(tag["layer"], 0.0) if isinstance(self.seconds, dict) else self.seconds)
            self.rows.append({"layer": tag["layer"], "at": now, "start": self.end - seconds, "end": self.end})
            self.tags.append((tag, img))
            self.most = max(self.most, self.left())
            if self.stop_when is not None:
                self.stop_when(tag)
            if tag.get("go_on"):
                return
        left = max(0.0, self.end - time.monotonic())
        self.waits.append((tag["layer"], left))
        time.sleep(left)


def run(folder, apart=True, front_s=0.0, step_s=0.0, check_s=0.0, mended_by=2, stop_when=None, resume=False, die_at=None):
    """Pro を最後まで流す。mended_by 回目の描き直しで手が直る。die_at 回目の描き直しで模型が落ちる。返すのは記録の dict"""
    calls, before_check = [], []

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((90, 30, 166, 110), fill=(240, 200, 180), outline=(60, 40, 40), width=3)
            draw.rectangle((95, 110, 161, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            draw.line((161, 130, 195, 195), fill=(90, 120, 190), width=14)
            draw.ellipse(HAND, fill=(240, 200, 180), outline=(60, 40, 40), width=3)
            return img

        def redraw(self, prompt, seed, image, mask, on_step=None, strength=None, clean=False, max_scale=None):
            row = {"start": time.monotonic(), "strength": strength, "thread": threading.current_thread().name}
            calls.append(row)
            if len(calls) == die_at:
                raise MemoryError("途中で止めた")
            for i in range(4):
                time.sleep(step_s / 4)
                if on_step is not None:
                    on_step(i + 1, 4)
            row["end"] = time.monotonic()
            out = image.convert("RGB")
            if strength != phases.LIFT:
                # 何回目の描き直しかは、呼ばれた数ではなく強さで数える。呼ばれた数だと、止めて続けた回で 1 から数え直し、同じ頼みに違う絵を返す
                n = phases.FIXES.index(strength) + 1 if strength in phases.FIXES else 0
                ImageDraw.Draw(out).ellipse((185, 185, 215, 215), fill=(200 + n, 160, 140))
            return Image.composite(out, image, mask)

    def fixed(image):
        return mended_by is not None and 200 + mended_by <= image.convert("RGB").getpixel((200, 200))[0] < 236

    class Checks(Clean):
        @staticmethod
        def points(image):
            return {"readable": True, "points": dict(BODY)}

        @staticmethod
        def hands(image, prompt):
            time.sleep(check_s)
            colored = image.convert("RGB").getpixel((130, 250)) == (90, 120, 190)
            bad = ["指が 6 本", "爪が無い"] if colored and not fixed(image) else []
            return {**CLEAN_HAND, "readable": True, "hands": [{"box": list(HAND), "seen": True, "bad": bad}], "bad": [f"手: {x}" for x in bad]}

    front = Front(front_s, apart, stop_when)
    painter, said, bases = Painter(), [], []
    out, paused, t0 = None, False, time.monotonic()
    with patch.object(pause_keep, "ROOT", Path(folder) / "paused"):
        try:
            out = pro_stop.draw(painter, "1girl, solo, red scarf", 7, SIZE, Path(folder) / "s", checks=Checks, prefer_quality=True,
                                say=said.append, on_preview=front, on_base=bases.append, pause_key="together", resume=resume)
        except pause_keep.Paused:
            paused = True
    files = {p.name: sha256(Image.open(p).tobytes()).hexdigest() for p in sorted((Path(folder) / "s").glob("[0-9]*.png"))}
    return {"out": out, "front": front, "calls": calls, "said": said, "files": files, "paused": paused, "t0": t0,
            "total": max(time.monotonic(), front.end) - t0, "bases": bases, "before_check": before_check}


def layers(got):
    return [r["layer"] for r in got["front"].rows]


class TogetherTest(unittest.TestCase):
    def setUp(self):
        self.d = self.enterContext(TemporaryDirectory())

    def one(self, name, **kw):
        folder = Path(self.d) / name
        folder.mkdir()
        return run(folder, **kw)

    def test_same_pictures_whichever_side_is_faster(self):
        """表が速い回、裏が速い回、筆を待つ回の、工程の絵と描き直しの頼みが全部同じ"""
        waits = self.one("wait", apart=False)
        for name, kw in (("fast-front", {"step_s": 0.8}), ("fast-back", {"front_s": 0.8}), ("both", {"front_s": 0.3, "step_s": 0.4, "check_s": 0.02})):
            with self.subTest(name):
                got = self.one(name, **kw)
                self.assertEqual(waits["files"], got["files"])
                self.assertEqual(waits["out"]["image"].tobytes(), got["out"]["image"].tobytes())
                self.assertEqual([c["strength"] for c in waits["calls"]], [c["strength"] for c in got["calls"]])
                self.assertLessEqual(got["front"].most, phases.QUEUE_MOST)

    def test_back_mends_while_the_front_draws(self):
        """筆が構図ラフを描いている間に原画の直しが始まり、原画を直している間に、筆が描き込みラフ・線画・清書を引き、トーンを貼る"""
        got = self.one("run", front_s={"構図ラフ": 15.0}, step_s=25.0)
        rough = got["front"].rows[0]
        self.assertEqual("構図ラフ", rough["layer"])
        self.assertLess(got["calls"][0]["start"], rough["end"], "筆が描き終わるまで原画の直しを始めていない")
        # 清書を先に引いたあとは、隠れているアタリを引き直さない
        self.assertEqual(["構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "線の下のトーン", "線画"], layers(got)[:7])
        self.assertEqual(1, layers(got).count("描き込みラフ"), "先に描いた工程をもう一度描いた")
        x0, y0, x1, y1 = HAND
        for layer in ("線画", "清書"):
            tags = [tag for tag, _img in got["front"].tags if tag["layer"] == layer]
            # 先に渡した線は、直している手に触らず、直したあとは足りない線だけを足す
            self.assertFalse([p for s in tags[0]["strokes"] for p in s["points"] if x0 <= p[0] <= x1 and y0 <= p[1] <= y1], layer)
            self.assertTrue(len(tags) > 1 and all("added" in tag for tag in tags[1:]), layer)

    def test_stop_in_the_middle_and_go_on(self):
        """途中で模型が落ちて止まった回も、続きから同じ絵になる"""
        want = self.one("whole", front_s=0.2)
        folder = Path(self.d) / "cut"
        folder.mkdir()
        got = run(folder, front_s=0.2, die_at=2)
        self.assertTrue(got["paused"])
        self.assertFalse([t for t in threading.enumerate() if t.name == "source-polish"], "止めたあとに裏の計算が残った")
        more = run(folder, front_s=0.2, resume=True)
        self.assertEqual(want["out"]["image"].tobytes(), more["out"]["image"].tobytes())
        self.assertIn("線画", layers(more))

    def test_front_failure_is_kept_and_drawn_again(self):
        """筆が描けずに止まった工程は、続きの初めにもう一度渡す"""
        folder = Path(self.d) / "fail"
        folder.mkdir()

        def broken(self, img, call=Front.__call__):
            tag = img.info.get(phases.PHASE_TAG) or {}
            if tag.get("wait_only") and tag["layer"] == "清書":
                raise pause_keep.PhaseInstallFailed("筆が止まった")
            return call(self, img)
        with patch.object(Front, "__call__", broken):
            self.assertTrue(run(folder)["paused"])
        # 線画の締めの影の斜線も、清書と一緒に描き終わりを待っていた
        self.assertEqual(["線画", "清書"], layers(run(folder, resume=True))[:2])


def table(front_s=20.0, step_s=60.0, check_s=0.2):
    for name, apart in (("前", False), ("後", True)):
        with TemporaryDirectory() as d:
            got = run(d, apart=apart, front_s=front_s, step_s=step_s, check_s=check_s)
        rows = got["front"].rows
        print(f"== {name}: 全体 {got['total']:.0f} 秒、裏が筆を待った {sum(w for _l, w in got['front'].waits):.0f} 秒、"
              f"筆が裏を待った {sum(max(0.0, b['start'] - a['end']) for a, b in zip(rows, rows[1:])):.0f} 秒、"
              f"筆が動いた {len(rows) * front_s:.0f} 秒、列の最大 {got['front'].most}")
        last = got["t0"]
        for r in rows:
            print(f"  {r['layer']}: 届いた {r['at'] - got['t0']:.0f}、描いた {r['start'] - got['t0']:.0f}〜{r['end'] - got['t0']:.0f}、筆の待ち {max(0.0, r['start'] - last):.0f}")
            last = r["end"]
        for c in got["calls"]:
            print(f"  模型（強さ {c['strength']}）: {c['start'] - got['t0']:.0f}〜{c['end'] - got['t0']:.0f}")
        for r in got["out"]["phases"]:
            by = {}
            for s in got["out"]["plan"]:
                if s.get("name", "").startswith(r["phase"] + "／"):
                    by[s["kind"]] = by.get(s["kind"], 0) + (s.get("seconds") or 0)
            print(f"  {r['phase']}: " + "、".join(f"{k} {v:.1f}" for k, v in by.items()))
        sys.stdout.flush()


if __name__ == "__main__":
    table()
