"""ラフにあった斑点を、線画のゴミとして数えて消すことを確かめる試験。

線画の清書・線画の検品・ゴミの直しは、ゴミの物差し（phase_tools.dust と dust_mask）に
ラフを base として渡す。ラフの汚れをペンでなぞった斑点は、主役の近くにあっても
線画のゴミで、数えて消す対象のまま（線は下絵として扱い、線画は奇麗な線にし、
検品は崩れを逃がさない）。ラフを渡したことで、ラフ自身の物差しでもゴミだった
斑点が数えられなくなったり、消す範囲から外れたりしないことを見る。

絵の大きさは描く絵と同じ 832×1216 にする。主役の輪郭から 20〜60 画素の所は、
線の近くの欠片とみなす幅（短い辺の 1/50 = 16 画素）より外で、ラフの斑点を
「主役の近くの効果の印」として守っていた幅（短い辺の 8% = 66 画素）の内側に当たる。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from atelier.ai import phase_tools as pt  # noqa: E402

W, H = 832, 1216
GAPS = (20, 40, 60)   # 主役の輪郭（体の右の線の外側）から斑点までの画素
SPECK = 6             # 斑点の 1 辺（36 画素の塊。DUST_MAX_PIXELS より小さい）


def figure():
    """白い紙に、幅 4 の黒い線で描いた人の形（頭・体・脚）"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse([316, 100, 516, 330], outline=(0, 0, 0), width=4)    # 頭
    d.rectangle([296, 330, 536, 900], outline=(0, 0, 0), width=4)  # 体
    d.line([340, 900, 340, 1150], fill=(0, 0, 0), width=4)         # 脚
    d.line([492, 900, 492, 1150], fill=(0, 0, 0), width=4)
    return im


def with_speck(im, x, y):
    from PIL import ImageDraw
    im = im.copy()
    ImageDraw.Draw(im).rectangle([x, y, x + SPECK - 1, y + SPECK - 1], fill=(0, 0, 0))
    return im


def speck_at(gap):
    """体の右の輪郭から gap 画素離れた斑点の左上"""
    return 536 + gap, 600


class RoughSpeckIsDustTest(unittest.TestCase):

    def test_rough_speck_near_subject_is_counted(self):
        """ラフにも線画にもある主役の近くの斑点は、ラフを渡しても 1 個のゴミとして数える
        （ラフを渡さないときと同じ数と枠）"""
        for gap in GAPS:
            with self.subTest(gap=gap):
                x, y = speck_at(gap)
                rough = with_speck(figure(), x, y)
                line = with_speck(figure(), x, y)
                alone = pt.dust(line)
                got = pt.dust(line, base=rough)
                self.assertEqual(alone["count"], 1, alone)
                self.assertEqual(got["count"], 1, got)
                self.assertEqual(got["boxes"], [(x, y, x + SPECK, y + SPECK)], got)

    def test_rough_speck_near_subject_is_in_erase_mask(self):
        """清書とゴミの直しが消す範囲（dust_mask にラフを渡した物）に、その斑点の画素が全部入り、
        主役の線は入らない"""
        import numpy as np
        for gap in GAPS:
            with self.subTest(gap=gap):
                x, y = speck_at(gap)
                rough = with_speck(figure(), x, y)
                line = with_speck(figure(), x, y)
                mask = pt.dust_mask(line, base=rough)
                self.assertIsNotNone(mask)
                m = np.asarray(mask) > 0
                self.assertEqual(int(m.sum()), SPECK * SPECK)
                self.assertTrue(m[y:y + SPECK, x:x + SPECK].all())
                self.assertFalse(m[600, 534:539].any())   # 体の右の輪郭の線は消さない


if __name__ == "__main__":
    unittest.main()
