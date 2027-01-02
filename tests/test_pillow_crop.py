"""numpy で数えた囲みのまま絵を切り出せるか。Pillow 13.1.0 の crop は numpy の数で落ち、Pro が線画の前で止まった（B-902）"""
import unittest

import numpy as np
from PIL import Image

import atelier  # noqa: F401  切り出しの受け口を入れる


class NumpyBoxTest(unittest.TestCase):
    def test_numpy_box_cuts_the_same_picture(self):
        im = Image.fromarray(np.random.default_rng(3).integers(0, 256, (20, 30, 3), np.uint8))
        want = im.crop((3, 2, 19, 11)).tobytes()
        for kind in (np.int64, np.int32, np.float32):
            with self.subTest(kind.__name__):
                self.assertEqual(want, im.crop(tuple(kind(v) for v in (3, 2, 19, 11))).tobytes())
        self.assertEqual(im.tobytes(), im.crop().tobytes())


if __name__ == "__main__":
    unittest.main()
