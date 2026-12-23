"""色の工程の手本（pro.fill_under_lines）が、清書の線の芯に重なった面の画素を、紙の白や隣の面の色で塗り替えないかを見る。

線の色に近い暗い面（服の暗い所など）は、清書の線の色と LINE_NEAR（48）の内に入り、線とみなされて周りの色で埋められていた。
紙の隣では紙の白が先に届いて白く埋まり（仕上げの筆が暗い面に白を置いた。塗り残し）、二つの面の境目では両方の色の平均で
埋まった（混ざった色）。試験の小さな描き手で Pro を最後まで描かせた 128×192 の絵で、白 1 画素、混ざった色 3 画素だった。
面の画素とみるのは、手本のその画素の色が、近くの線でない画素の色に、線の色より近いとき（そこに描かれているのは面の色）。
"""
import unittest

import numpy as np
from PIL import Image

from atelier.paint import pro_layers as pro

INK = (32, 32, 38)
DARK = (67, 67, 86)     # 線の色と各色の差の最大が 48（LINE_NEAR の内）
LIGHT = (152, 152, 172)


def picture():
    """左に紙、真ん中に暗い面、右に明るい面。暗い面の左の縁と、暗い面と明るい面の境目に清書の線（芯 3 画素）が乗る"""
    a = np.full((20, 40, 3), 255, np.uint8)
    a[:, 10:24] = DARK
    a[:, 24:] = LIGHT
    ink = np.zeros((20, 40), bool)
    ink[:, 9:12] = True    # 紙と暗い面の境目の線。左の 1 列だけ手本でも線の色で描かれている
    ink[:, 22:25] = True   # 暗い面と明るい面の境目の線。手本では面の色のまま
    a[:, 9] = INK
    rgb = np.zeros((20, 40, 3), np.int16)
    rgb[ink] = INK
    return Image.fromarray(a), ink, rgb


class FillUnderFaceTest(unittest.TestCase):
    def test_face_pixels_under_the_line_keep_the_face_color(self):
        im, ink, rgb = picture()
        got = np.asarray(pro.fill_under_lines(im, ink, rgb), np.int16)
        ref = np.asarray(im, np.int16)
        face = ink & (np.abs(ref - np.array(INK)).max(axis=2) > 0)   # 線の芯のうち、手本が面の色で描かれている画素
        moved = face & (np.abs(got - ref).max(axis=2) > 8)
        self.assertEqual(0, int(moved.sum()), "線の芯に重なった面の画素が、紙の白か隣の面の色に塗り替わった")

    def test_line_pixels_are_still_filled_with_the_face_color(self):
        im, ink, rgb = picture()
        got = np.asarray(pro.fill_under_lines(im, ink, rgb), np.int16)
        # 手本で線の色の列（紙と暗い面の境目）は、人物の側の面の色で埋める（線の色のまま残さない・紙の白にしない）
        self.assertTrue((np.abs(got[:, 9] - np.array(DARK)).max(axis=1) <= 8).all(), got[:3, 9].tolist())

    def test_long_line_is_filled_without_reading_the_picture_every_step(self):
        """同じ面の隣をたどって端から端まで埋める長い線でも、絵の全部を 1 画素進むたびに読み直さない（読み直すと、画面の処理と
        取り合って筆が 100 秒を超えて止まった。B-504）。埋めた色は端の面の色のまま届く"""
        from unittest import mock
        h, w = 60, 900
        a = np.full((h, w, 3), LIGHT, np.uint8)
        under = np.full((h, w, 3), LIGHT, np.uint8)
        ink = np.zeros((h, w), bool)
        ink[30:32, 10:] = True
        a[ink] = INK
        under[30:32] = DARK      # 線の下だけ別の面。その面の色が見えているのは左の端の 10 画素だけ
        a[30:32, :10] = DARK
        rgb = np.zeros((h, w, 3), np.int16)
        rgb[ink] = INK
        real, seen = pro._paper_like, []
        with mock.patch.object(pro, "_paper_like", lambda x: (seen.append(np.asarray(x).size // 3), real(x))[1]):
            got = np.asarray(pro.fill_under_lines(Image.fromarray(a), ink, rgb, under=under))
        self.assertTrue((got[30:32] == np.array(DARK)).all())
        self.assertLessEqual(sum(seen), 3 * h * w)   # 前の作りでは、線の長さ（890 画素）の回数だけ絵の全部を読んだ


if __name__ == "__main__":
    unittest.main()
