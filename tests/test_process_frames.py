"""絵師の描く過程を学んだ模型が出す途中の絵の並びを、アプリの道具の工程（ToolJob）の並びにする所の試験。

模型は途中の絵（画素）しか出さないので、隣り合う 2 枚の差を段にし、増えた物が線なら線の道具、面なら塗りの道具で描く。
ここでは、白い紙 → 鉛筆の下描き → 墨の線 → 色の面 の 4 枚に、揺らぎだけの 1 枚を混ぜた並びで、
段の数と種類と道具、段ごとの操作が増えた所の中だけを描くことを確かめる。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy.ndimage import binary_dilation  # noqa: E402

from atelier.ai import process_frames  # noqa: E402

SIZE = (240, 240)


def frames():
    paper = Image.new("RGB", SIZE, "white")
    rough = paper.copy()
    ImageDraw.Draw(rough).ellipse([60, 40, 180, 160], outline=(150, 150, 150), width=2)
    jitter = np.asarray(rough).astype(np.int16)
    jitter[::7, ::5] -= 6            # 模型の途中の絵の小さな揺らぎ（段にしない）
    jitter = Image.fromarray(np.clip(jitter, 0, 255).astype(np.uint8))
    ink = jitter.copy()
    d = ImageDraw.Draw(ink)
    d.ellipse([60, 40, 180, 160], outline=(20, 20, 20), width=3)
    d.line([(120, 160), (120, 220)], fill=(20, 20, 20), width=3)
    color = ink.copy()
    ImageDraw.Draw(color).ellipse([64, 44, 176, 156], fill=(240, 200, 170))
    ImageDraw.Draw(color).ellipse([60, 40, 180, 160], outline=(20, 20, 20), width=3)
    return [paper, rough, jitter, ink, color]


class ProcessFramesTest(unittest.TestCase):
    def test_stages_follow_the_process(self):
        st = process_frames.stages(frames())
        self.assertEqual([(s["kind"], s["tool"]) for s in st], [("line", "pencil"), ("line", "pen"), ("fill", "brush")])

    def test_each_stage_draws_only_what_it_added(self):
        st = process_frames.stages(frames())
        for s, job in zip(st, process_frames.jobs(frames())):
            ops = [op for op in job.first_ops() if op.kind != "erase"]
            self.assertTrue(ops, s["kind"])
            near = binary_dilation(s["changed"], iterations=4)
            pts = np.concatenate([op.points for op in ops])
            xs = np.clip(np.rint(pts[:, 0]).astype(int), 0, SIZE[0] - 1)
            ys = np.clip(np.rint(pts[:, 1]).astype(int), 0, SIZE[1] - 1)
            self.assertGreater(float(near[ys, xs].mean()), 0.95, s["kind"])

    def test_resizes_to_the_canvas(self):
        st = process_frames.stages(frames(), size=(480, 480))
        self.assertEqual(st[0]["sample"].shape, (480, 480, 3))

    def test_no_frames(self):
        self.assertEqual(process_frames.stages([]), [])


if __name__ == "__main__":
    unittest.main()
