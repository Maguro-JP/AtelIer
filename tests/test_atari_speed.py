"""部位分けの無い絵からアタリの部位を取る処理（_regions_from_mask）が、実寸の絵で止まらないことと、
速くした形でも前と同じ領域を返すことを確かめる。

色の塊を塊ごとに全画面で数え直していたころは、細かい塊の多い絵で塊の数だけ全画面を舐め、
Pro の窓の経路では 832x1216 でラフ画のあと 180 秒以上止まり、4K では約 34 分かかった。
ラベル付けの結果から 1 回で全塊を数える形にしたので、その時間に戻らないことを見る"""
import hashlib
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from atelier.ai import atari_guides as ag

FIXTURES = Path(__file__).parent / "fixtures"

# 塊ごとに全画面を数えていた版が返した領域の指紋（部位ごとの真偽の配列の sha1 の頭 16 文字）
BEFORE = {
    "swordswoman-front.png": {
        "arms": "5686cf4bdb277804", "face": "b1c2622c6542bca7", "legs": "8ed3c9c4ec0b0782",
        "pants": "f76bc3600db12ac5", "props": "3d61b44edfd8ae3c", "shoes": "9b666070cc0bea65",
        "torso": "c0abbdca86a74997", "upper": "c6aa5f430911b52a",
    },
    "yukionna.png": {
        "arms": "9e3c18c791770b31", "dress": "f508f4e96d387bb5", "face": "b8900ae85e2beeea",
        "hair": "c071f1b8c8cbf8e2", "legs": "e6ea287991602ea3", "pants": "81c16666fa71e5c0",
        "props": "24a7cacf50f1ad4c", "shoes": "710cbcb6511ff05b", "upper": "3fe5361dd7075d35",
    },
}

# 前の版は 832x1216 の yukionna.png で、手元で 22〜38 秒、利用者の窓では 180 秒を超えた。今の版は約 1 秒
LIMIT_832 = 10.0


def _fingerprint(regions):
    return {k: hashlib.sha1(np.packbits(v).tobytes()).hexdigest()[:16] for k, v in sorted(regions.items())}


class RegionsFromMaskSpeed(unittest.TestCase):
    def test_same_regions_as_before(self):
        for name, want in BEFORE.items():
            with self.subTest(name=name):
                im = Image.open(FIXTURES / name).convert("RGB")
                regions, _mask, unread = ag._regions_from_mask(im)
                self.assertEqual(_fingerprint(regions), want)
                self.assertEqual(unread, [])

    def test_832x1216_does_not_stall(self):
        im = Image.open(FIXTURES / "yukionna.png").convert("RGB").resize((832, 1216), Image.LANCZOS)
        ag._regions_from_mask(im.resize((64, 96)))   # 読み込み（scipy の import）を測る時間から外す
        t = time.perf_counter()
        regions, _mask, _unread = ag._regions_from_mask(im)
        took = time.perf_counter() - t
        self.assertTrue(regions)
        self.assertLess(took, LIMIT_832, f"832x1216 で {took:.1f} 秒かかった")


if __name__ == "__main__":
    unittest.main()
