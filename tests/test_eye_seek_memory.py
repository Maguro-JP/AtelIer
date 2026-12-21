"""大きな顔の絵で、目を探す所（eyes_on）がメモリーを使い切って落ちない（B-452）。

アプリの既定の大きさ 832×1216 に広げた狼の絵では、体の点の目の距離が 373 画素になり、瞳を探す所（_eye_blobs）が
太い髪の塊を外すのに半径 76 の円（153×153）で二値の収縮を掛けた。scipy の二値の収縮は、構造の画素の数と縁の場合の数の積に
比例する表を作るので、メモリーを 3 GB に限った回は MemoryError、限らない回はカーネルにプロセスを消された。
円の収縮と膨張を距離変換で求める形に変え、メモリーが半径によらないことと、結果が scipy の収縮と同じことを確かめる"""
import os
import resource
import subprocess
import sys
import unittest

import numpy as np
from scipy import ndimage

from atelier.ai import phase_tools as pt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WOLF = os.path.join(ROOT, "library", "eyes", "eyes-wolf.jpg")
LIMIT = 1500 * 1024 * 1024   # 直す前は、目の距離 373 画素の 1 回目の収縮だけで 3 GB を超えた

RUN = """
from PIL import Image
from atelier.ai import phase_tools as pt
src = Image.open(%r).convert("RGB")
im = Image.new("RGB", (832, 1216), (240, 240, 240))
im.paste(src.resize((832, 832), Image.LANCZOS), (0, 192))
pts = {"left_eye": (184, 532), "right_eye": (550, 604)}   # 狼の両目の上。目の距離 373 画素
print(pt.eyes_on(im, pts))
print(pt.catchlights(im, pts)["readable"])
"""


def _limit():
    resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))


class EyeSeekMemoryTest(unittest.TestCase):
    def test_big_face_does_not_run_out_of_memory(self):
        res = subprocess.run([sys.executable, "-c", RUN % WOLF], cwd=ROOT, capture_output=True, text=True,
                             preexec_fn=_limit, timeout=600)
        self.assertEqual(res.returncode, 0, "832×1216 の狼の絵で目を探す所が落ちた:\n" + res.stderr[-2000:])
        self.assertIn("True", res.stdout.splitlines()[-1])

    def test_disk_morphology_matches_scipy(self):
        """距離変換の収縮・膨張・開く処理が、_disk の円での scipy の結果と 1 画素も違わない（検品の読みを変えない）"""
        rng = np.random.default_rng(452)
        for trial in range(120):
            h, w = (int(v) for v in rng.integers(5, 70, 2))
            m = ndimage.gaussian_filter(rng.random((h, w)), trial % 3) < rng.uniform(0.3, 0.7)
            if trial == 0:
                m[:] = True
            if trial == 1:
                m[:] = False
            r = int(rng.integers(1, 20))
            disk = pt._disk(r)
            with self.subTest(trial=trial, r=r):
                for dark in (True, False):
                    np.testing.assert_array_equal(pt._disk_erode(m, r, dark),
                                                  ndimage.binary_erosion(m, structure=disk, border_value=int(dark)))
                np.testing.assert_array_equal(pt._disk_dilate(m, r), ndimage.binary_dilation(m, structure=disk))
                np.testing.assert_array_equal(pt._disk_open(m, r), ndimage.binary_opening(m, structure=disk))


if __name__ == "__main__":
    unittest.main()
