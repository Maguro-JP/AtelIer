"""アタリは完成形（土台の一発の絵）から起こす。土台と別の絵を白紙から描くと最初から構図がずれ、
描き直しが確定する（利用者の指摘、2026-11-27 / 2026-12-02）。アタリのガイドは土台の絵そのものから
機械的に取り出し、部位ごとに色分けする。ここでは部品（部位分け・土台・ガイドの合成）が
土台からずれないことを、数字で確かめる"""
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import atari_guides as ag
from atelier.ai import phase_tools as pt


def base_figure(size=(128, 192)):
    """土台の絵（色の付いた人物）。部位ごとに違う色で塗り、横に離れた鞄も置く"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.36, h * 0.03, w * 0.64, h * 0.13], fill=(90, 60, 40))      # 髪（頭の上の濃い色）
    d.ellipse([w * 0.38, h * 0.08, w * 0.62, h * 0.24], fill=(232, 190, 160))   # 顔（肌）
    d.rectangle([w * 0.40, h * 0.26, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着（青）
    d.rectangle([w * 0.30, h * 0.27, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕（肌）
    d.rectangle([w * 0.62, h * 0.27, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕（肌）
    d.polygon([(w * 0.40, h * 0.58), (w * 0.60, h * 0.58), (w * 0.66, h * 0.72), (w * 0.34, h * 0.72)], fill=(200, 50, 50))  # スカート（赤）
    d.rectangle([w * 0.42, h * 0.72, w * 0.48, h * 0.92], fill=(232, 190, 160))  # 左脚（肌）
    d.rectangle([w * 0.52, h * 0.72, w * 0.58, h * 0.92], fill=(232, 190, 160))  # 右脚（肌）
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    d.rectangle([w * 0.78, h * 0.42, w * 0.90, h * 0.56], fill=(40, 160, 60))    # 鞄（体から離れた持ち物）
    return im


def base_trousers(size=(128, 192)):
    """土台の絵（ズボンの人物）。ズボンは腰から足首まで 1 つの塊で、下の方は左右 2 本に分かれる"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.36, h * 0.03, w * 0.64, h * 0.13], fill=(90, 60, 40))      # 髪
    d.ellipse([w * 0.38, h * 0.08, w * 0.62, h * 0.24], fill=(232, 190, 160))   # 顔
    d.rectangle([w * 0.40, h * 0.26, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着
    d.rectangle([w * 0.30, h * 0.27, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕
    d.rectangle([w * 0.62, h * 0.27, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕
    d.rectangle([w * 0.40, h * 0.58, w * 0.60, h * 0.75], fill=(70, 70, 120))    # ズボン（腰）
    d.rectangle([w * 0.42, h * 0.75, w * 0.48, h * 0.92], fill=(70, 70, 120))    # ズボン（左脚）
    d.rectangle([w * 0.52, h * 0.75, w * 0.58, h * 0.92], fill=(70, 70, 120))    # ズボン（右脚）
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    d.rectangle([w * 0.78, h * 0.42, w * 0.90, h * 0.56], fill=(40, 160, 60))    # 鞄
    return im


def base_dress(size=(128, 192)):
    """土台の絵（ワンピースの人物）。服は胴から裾まで 1 つの塊で、腰を越えて下まで続く"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.36, h * 0.03, w * 0.64, h * 0.13], fill=(90, 60, 40))      # 髪
    d.ellipse([w * 0.38, h * 0.08, w * 0.62, h * 0.24], fill=(232, 190, 160))   # 顔
    d.polygon([(w * 0.40, h * 0.26), (w * 0.60, h * 0.26), (w * 0.66, h * 0.72), (w * 0.34, h * 0.72)], fill=(200, 50, 120))  # ワンピース
    d.rectangle([w * 0.30, h * 0.27, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕
    d.rectangle([w * 0.62, h * 0.27, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕
    d.rectangle([w * 0.42, h * 0.72, w * 0.48, h * 0.92], fill=(232, 190, 160))  # 左脚
    d.rectangle([w * 0.52, h * 0.72, w * 0.58, h * 0.92], fill=(232, 190, 160))  # 右脚
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    return im


def labels_of(size=(128, 192)):
    """部位分けの模型が返す番号の配列（tools/gen/edit.py の LABELS と同じ並び）を、土台の絵に合わせて作る"""
    w, h = size
    lab = np.zeros((h, w), dtype=np.uint8)
    lab[int(h * 0.03):int(h * 0.13), int(w * 0.36):int(w * 0.64)] = 2    # hair
    lab[int(h * 0.10):int(h * 0.24), int(w * 0.38):int(w * 0.62)] = 11   # face
    lab[int(h * 0.26):int(h * 0.58), int(w * 0.40):int(w * 0.60)] = 4    # upper
    lab[int(h * 0.27):int(h * 0.55), int(w * 0.30):int(w * 0.38)] = 14   # left arm
    lab[int(h * 0.27):int(h * 0.55), int(w * 0.62):int(w * 0.70)] = 15   # right arm
    lab[int(h * 0.58):int(h * 0.72), int(w * 0.36):int(w * 0.64)] = 5    # skirt
    lab[int(h * 0.72):int(h * 0.92), int(w * 0.42):int(w * 0.48)] = 12   # left leg
    lab[int(h * 0.72):int(h * 0.92), int(w * 0.52):int(w * 0.58)] = 13   # right leg
    lab[int(h * 0.92):int(h * 0.97), int(w * 0.41):int(w * 0.49)] = 9    # left shoe
    lab[int(h * 0.92):int(h * 0.97), int(w * 0.51):int(w * 0.59)] = 10   # right shoe
    lab[int(h * 0.42):int(h * 0.56), int(w * 0.78):int(w * 0.90)] = 16   # bag
    return lab


def color_share(image, color):
    """絵の中に、その色（ガイドの色）がどれだけあるか（割合）"""
    a = np.asarray(image.convert("RGB"), dtype=np.int16)
    d = np.abs(a - np.array(color, dtype=np.int16)).max(axis=2)
    return float((d <= 24).mean())


class FromLabelsTest(unittest.TestCase):
    def test_each_part_gets_its_own_color(self):
        img, info = ag.derived_atari(base_figure(), labels=labels_of())
        self.assertEqual(info["source"], "parts")
        for name in ("hair", "face", "upper", "arms", "skirt", "legs", "shoes", "props"):
            self.assertIn(name, info["elements"], info["elements"])
            self.assertGreater(color_share(img, ag.GUIDE_COLORS[name]), 0.0005, name)   # その部位の色でガイドが引かれている
        colors = {ag.GUIDE_COLORS[n] for n in info["elements"]}
        self.assertEqual(len(colors), len(info["elements"]))   # 部位ごとに違う色

    def test_boxes_follow_the_base(self):
        _img, info = ag.derived_atari(base_figure(), labels=labels_of())
        w, h = 128, 192
        fx0, fy0, fx1, fy1 = info["elements"]["face"]["box"]
        self.assertAlmostEqual(fx0, w * 0.38, delta=3)
        self.assertAlmostEqual(fy0, h * 0.10, delta=3)
        self.assertAlmostEqual(fx1, w * 0.62, delta=3)
        bx0, _by0, bx1, _by1 = info["elements"]["props"]["box"]
        self.assertAlmostEqual(bx0, w * 0.78, delta=3)   # 鞄は体の右に離れた所
        self.assertAlmostEqual(bx1, w * 0.90, delta=3)


class FromMaskTest(unittest.TestCase):
    """部位分けの模型が無いときも、土台の形と色から部位を取り出して色分けする"""

    def derive(self, img):
        with mock.patch.object(pt, "parts", lambda _im: None):
            return ag.derived_atari(img)

    def test_parts_found_and_colored(self):
        img, info = self.derive(base_figure())
        self.assertEqual(info["source"], "mask")
        for name in ("hair", "face", "upper", "arms", "legs", "shoes", "props"):
            self.assertIn(name, info["elements"], info["elements"])
            self.assertGreater(color_share(img, ag.GUIDE_COLORS[name]), 0.0005, name)

    def test_trousers_are_pants_not_skirt(self):
        """腰から足首まで 1 つの塊のズボンを、スカートと色分けしない。下の方が左右 2 本に
        分かれているのがズボンで、スカートは下まで 1 枚の広がり（下に脚が見える）"""
        img, info = self.derive(base_trousers())
        self.assertEqual(info["source"], "mask")
        self.assertIn("pants", info["elements"], info["elements"])
        self.assertNotIn("skirt", info["elements"], info["elements"])
        self.assertGreater(color_share(img, ag.GUIDE_COLORS["pants"]), 0.0005)
        self.assertIn("shoes", info["elements"], info["elements"])

    def test_dress_is_dress_not_upper(self):
        """胴から裾まで 1 つの塊で、腰よりずっと下まで続く服はワンピース。全部を上着として
        色分けすると、腰から下の部分が部位の色分けから消える"""
        img, info = self.derive(base_dress())
        self.assertEqual(info["source"], "mask")
        self.assertIn("dress", info["elements"], info["elements"])
        self.assertNotIn("upper", info["elements"], info["elements"])
        self.assertGreater(color_share(img, ag.GUIDE_COLORS["dress"]), 0.0005)
        self.assertIn("legs", info["elements"], info["elements"])

    def test_guides_sit_on_the_base_subject(self):
        base = base_figure()
        img, _info = self.derive(base)
        self.assertGreater(ag.alignment(img, base), 0.9)   # ガイドの線は土台の主役の上（または縁）に乗る

    def test_better_than_a_fresh_atari_drawn_apart(self):
        """土台と別の構図で描いたアタリ（ずれたラフ）より、土台から起こしたガイドの方が土台に合う"""
        base = base_figure()
        guides, _info = self.derive(base)
        shifted = Image.new("RGB", base.size, "white")
        shifted.paste(base, (10, 6))   # 別の絵として描くと、構図がこのくらいずれる
        fresh = pt.rough_from(shifted)
        got, old = ag.alignment(guides, base), ag.alignment(fresh, base)
        self.assertGreater(got, old + 0.2, f"derived={got:.3f} fresh={old:.3f}")


class PhasesUsesDerivedAtariTest(unittest.TestCase):
    def test_atari_phase_records_derived_guides(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest import mock as _mock
        from atelier.ai import phases
        from tests.test_phases import Painter, checks
        C, _seen = checks(False)
        with TemporaryDirectory() as d, _mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=lambda m: None, checks=C)
        self.assertTrue(got["complete"], got["left"])
        rows = {r["phase"]: r for r in got["phases"]}
        atari = rows["アタリ"]["numbers"].get("atari")
        self.assertIsNotNone(atari, rows["アタリ"]["numbers"])
        self.assertIn(atari["source"], ("parts", "mask"))
        self.assertTrue(atari["elements"], atari)
        self.assertIn("アタリ", rows["下塗り"]["numbers"]["layers"])   # アタリは自分のレイヤーに残る


if __name__ == "__main__":
    unittest.main()
