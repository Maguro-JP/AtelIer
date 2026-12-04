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


def base_hat_over_hair(size=(128, 192)):
    """土台の絵（帽子をかぶった人物）。帽子は頭の上に乗る幅広い塊で、その下の両側に髪が見える"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.41, h * 0.09, w * 0.59, h * 0.25], fill=(232, 190, 160))   # 顔（肌）
    d.rectangle([w * 0.36, h * 0.09, w * 0.43, h * 0.23], fill=(90, 60, 40))    # 髪（左: 顔の横に沿って下りる）
    d.rectangle([w * 0.57, h * 0.09, w * 0.64, h * 0.23], fill=(90, 60, 40))    # 髪（右）
    d.rectangle([w * 0.40, h * 0.01, w * 0.60, h * 0.05], fill=(176, 48, 56))   # 帽子（頭頂）
    d.rectangle([w * 0.30, h * 0.05, w * 0.70, h * 0.09], fill=(176, 48, 56))   # 帽子（つば）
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


def base_hat_only(size=(128, 192)):
    """土台の絵（つばの広い帽子の人物）。髪は見えず、帽子が顔の上に直接乗る"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.40, h * 0.01, w * 0.60, h * 0.05], fill=(176, 48, 56))   # 帽子（頭頂）
    d.rectangle([w * 0.28, h * 0.05, w * 0.72, h * 0.09], fill=(176, 48, 56))   # 帽子（つば）
    d.ellipse([w * 0.38, h * 0.09, w * 0.62, h * 0.25], fill=(232, 190, 160))   # 顔（肌）
    d.rectangle([w * 0.40, h * 0.26, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着（青）
    d.rectangle([w * 0.30, h * 0.27, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕（肌）
    d.rectangle([w * 0.62, h * 0.27, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕（肌）
    d.polygon([(w * 0.40, h * 0.58), (w * 0.60, h * 0.58), (w * 0.66, h * 0.72), (w * 0.34, h * 0.72)], fill=(200, 50, 50))  # スカート（赤）
    d.rectangle([w * 0.42, h * 0.72, w * 0.48, h * 0.92], fill=(232, 190, 160))  # 左脚（肌）
    d.rectangle([w * 0.52, h * 0.72, w * 0.58, h * 0.92], fill=(232, 190, 160))  # 右脚（肌）
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    return im


def base_hat_merged_with_hair(size=(128, 192)):
    """土台の絵（帽子と髪が同色の人物）。帽子と髪が 1 つの塊に溶けていて、色では分けられない"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    dark = (50, 40, 35)
    d.rectangle([w * 0.40, h * 0.01, w * 0.60, h * 0.05], fill=dark)   # 帽子（頭頂）
    d.rectangle([w * 0.30, h * 0.05, w * 0.70, h * 0.09], fill=dark)   # 帽子（つば）
    d.rectangle([w * 0.36, h * 0.09, w * 0.43, h * 0.23], fill=dark)   # 髪（左: 顔の横に沿って下りる）
    d.rectangle([w * 0.57, h * 0.09, w * 0.64, h * 0.23], fill=dark)   # 髪（右）
    d.ellipse([w * 0.41, h * 0.09, w * 0.59, h * 0.25], fill=(232, 190, 160))   # 顔（肌）
    d.rectangle([w * 0.40, h * 0.26, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着
    d.rectangle([w * 0.30, h * 0.27, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕
    d.rectangle([w * 0.62, h * 0.27, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕
    d.rectangle([w * 0.40, h * 0.58, w * 0.60, h * 0.75], fill=(70, 70, 120))    # ズボン（腰）
    d.rectangle([w * 0.42, h * 0.75, w * 0.48, h * 0.92], fill=(70, 70, 120))    # ズボン（左脚）
    d.rectangle([w * 0.52, h * 0.75, w * 0.58, h * 0.92], fill=(70, 70, 120))    # ズボン（右脚）
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    return im


def base_beanie_merged_with_hair(size=(128, 192)):
    """土台の絵（ニット帽と髪が同色の人物）。つばの無い帽子と髪が 1 つの塊に溶けていて、
    頭頂はドーム状に広がる。色でも形でも帽子と髪の境が無い"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    dark = (50, 40, 35)
    d.ellipse([w * 0.41, h * 0.09, w * 0.59, h * 0.25], fill=(232, 190, 160))   # 顔（肌）
    d.rectangle([w * 0.36, h * 0.09, w * 0.43, h * 0.23], fill=dark)   # 髪（左: 顔の横に沿って下りる）
    d.rectangle([w * 0.57, h * 0.09, w * 0.64, h * 0.23], fill=dark)   # 髪（右）
    d.pieslice([w * 0.35, h * 0.005, w * 0.65, h * 0.12], 180, 360, fill=dark)  # ニット帽（ドーム、同色）
    d.rectangle([w * 0.35, h * 0.06, w * 0.65, h * 0.095], fill=dark)  # ニット帽の下端（同色で溶ける）
    d.rectangle([w * 0.40, h * 0.26, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着
    d.rectangle([w * 0.30, h * 0.27, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕
    d.rectangle([w * 0.62, h * 0.27, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕
    d.rectangle([w * 0.40, h * 0.58, w * 0.60, h * 0.75], fill=(70, 70, 120))    # ズボン（腰）
    d.rectangle([w * 0.42, h * 0.75, w * 0.48, h * 0.92], fill=(70, 70, 120))    # ズボン（左脚）
    d.rectangle([w * 0.52, h * 0.75, w * 0.58, h * 0.92], fill=(70, 70, 120))    # ズボン（右脚）
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    return im


def base_bangs(size=(128, 192)):
    """土台の絵（前髪のある人物、帽子は無い）。前髪の下端は真っ直ぐで、
    その下は顔と横の髪だけになる。形は帽子の縁と見分けが付かない"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    hair = (90, 60, 40)
    d.ellipse([w * 0.41, h * 0.09, w * 0.59, h * 0.25], fill=(232, 190, 160))   # 顔（肌）
    d.ellipse([w * 0.36, h * 0.03, w * 0.64, h * 0.13], fill=hair)      # 髪（頭頂）
    d.rectangle([w * 0.36, h * 0.09, w * 0.43, h * 0.45], fill=hair)    # 髪（左: 長く下りる）
    d.rectangle([w * 0.57, h * 0.09, w * 0.64, h * 0.45], fill=hair)    # 髪（右）
    d.rectangle([w * 0.415, h * 0.10, w * 0.585, h * 0.155], fill=hair)  # 前髪（真っ直ぐな下端）
    d.rectangle([w * 0.40, h * 0.46, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着
    d.rectangle([w * 0.30, h * 0.47, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕
    d.rectangle([w * 0.62, h * 0.47, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕
    d.rectangle([w * 0.40, h * 0.58, w * 0.60, h * 0.75], fill=(70, 70, 120))    # ズボン（腰）
    d.rectangle([w * 0.42, h * 0.75, w * 0.48, h * 0.92], fill=(70, 70, 120))    # ズボン（左脚）
    d.rectangle([w * 0.52, h * 0.75, w * 0.58, h * 0.92], fill=(70, 70, 120))    # ズボン（右脚）
    d.rectangle([w * 0.41, h * 0.92, w * 0.49, h * 0.97], fill=(40, 40, 40))     # 左靴
    d.rectangle([w * 0.51, h * 0.92, w * 0.59, h * 0.97], fill=(40, 40, 40))     # 右靴
    return im


def base_long_hair(size=(128, 192)):
    """土台の絵（帽子の無い人物）。髪は頭頂から肩まで 1 つの塊で続く"""
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    hair = (90, 60, 40)
    d.ellipse([w * 0.36, h * 0.03, w * 0.64, h * 0.13], fill=hair)      # 髪（頭頂）
    d.rectangle([w * 0.36, h * 0.09, w * 0.43, h * 0.45], fill=hair)    # 髪（左: 長く下りる）
    d.rectangle([w * 0.57, h * 0.09, w * 0.64, h * 0.45], fill=hair)    # 髪（右）
    d.ellipse([w * 0.41, h * 0.09, w * 0.59, h * 0.25], fill=(232, 190, 160))   # 顔（肌）
    d.rectangle([w * 0.40, h * 0.46, w * 0.60, h * 0.58], fill=(60, 90, 200))   # 上着
    d.rectangle([w * 0.30, h * 0.47, w * 0.38, h * 0.55], fill=(232, 190, 160))  # 左腕
    d.rectangle([w * 0.62, h * 0.47, w * 0.70, h * 0.55], fill=(232, 190, 160))  # 右腕
    d.rectangle([w * 0.40, h * 0.58, w * 0.60, h * 0.75], fill=(70, 70, 120))    # ズボン（腰）
    d.rectangle([w * 0.42, h * 0.75, w * 0.48, h * 0.92], fill=(70, 70, 120))    # ズボン（左脚）
    d.rectangle([w * 0.52, h * 0.75, w * 0.58, h * 0.92], fill=(70, 70, 120))    # ズボン（右脚）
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

    def test_hat_over_hair_is_hat_and_hair(self):
        """帽子は髪の上に乗る別の塊。帽子まで髪として色分けすると、帽子が髪として
        扱われてしまう。髪は顔の横に沿って下りる塊、帽子はその上に乗る塊として分ける"""
        img, info = self.derive(base_hat_over_hair())
        self.assertEqual(info["source"], "mask")
        self.assertIn("hat", info["elements"], info["elements"])
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertIn("face", info["elements"], info["elements"])
        hat_box = info["elements"]["hat"]["box"]
        hair_box = info["elements"]["hair"]["box"]
        self.assertGreaterEqual(hair_box[1], hat_box[3] - 2)   # 髪は帽子の下から始まる
        self.assertGreater(color_share(img, ag.GUIDE_COLORS["hat"]), 0.0005)

    def test_wide_brim_hat_without_hair_is_hat(self):
        """髪が見えない人物でも、つばの広い帽子は帽子として色分けする。髪として
        色分けすると、無い髪があることになる"""
        img, info = self.derive(base_hat_only())
        self.assertEqual(info["source"], "mask")
        self.assertIn("hat", info["elements"], info["elements"])
        self.assertNotIn("hair", info["elements"], info["elements"])
        self.assertGreater(color_share(img, ag.GUIDE_COLORS["hat"]), 0.0005)

    def test_plain_hair_is_not_a_hat(self):
        """帽子の無い人物の髪（頭に沿う丸い塊）を、帽子と色分けしない"""
        _img, info = self.derive(base_figure())
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertNotIn("hat", info["elements"], info["elements"])

    def test_hat_merged_with_hair_color_is_split_at_the_brim(self):
        """帽子と髪が同色で 1 つの塊に溶けているときも、つばの段差（上に細い頭頂、
        広い帯、その下で顔の横の髪だけが残って急に細くなる）で帽子と髪に分ける。
        全部を髪とすると、帽子が部位の色分けから消える"""
        img, info = self.derive(base_hat_merged_with_hair())
        self.assertEqual(info["source"], "mask")
        self.assertIn("hat", info["elements"], info["elements"])
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertIn("face", info["elements"], info["elements"])
        hat_box = info["elements"]["hat"]["box"]
        hair_box = info["elements"]["hair"]["box"]
        self.assertGreaterEqual(hair_box[1], hat_box[3] - 2)   # 髪はつばの下から始まる
        self.assertGreater(color_share(img, ag.GUIDE_COLORS["hat"]), 0.0005)

    def test_beanie_merged_with_hair_color_is_hat_unreadable(self):
        """つばの無い帽子（ニット帽）が髪と同色で 1 つの塊に溶けた形は、
        帽子の縁の段差が真っ直ぐに切った髪の縁と見分けが付かず、
        帽子かどうかを決める手がかりが無い（実測で確認）。
        推測で帽子とは言わず、塊は髪として返すが、「帽子は無い」とも断定せず、
        帽子が読めないことを内訳に記録する"""
        _img, info = self.derive(base_beanie_merged_with_hair())
        self.assertEqual(info["source"], "mask")
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertIn("face", info["elements"], info["elements"])
        self.assertNotIn("hat", info["elements"], info["elements"])   # 推測で帽子にはしない
        self.assertIn("hat", info.get("unread", []), info)            # ただし「読めない」と記録する

    def test_bangs_edge_is_hat_unreadable(self):
        """真っ直ぐに切った前髪の下端は、帽子の縁と同じ段差（1〜2 行で
        細い髪だけの幅へ落ちる）になるので、形だけでは帽子と見分けが付かない。
        帽子とは言わず、読めないとして記録する"""
        _img, info = self.derive(base_bangs())
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertNotIn("hat", info["elements"], info["elements"])
        self.assertIn("hat", info.get("unread", []), info)

    def test_long_hair_gradual_silhouette_has_no_unreadable_hat(self):
        """髪その物の丸い塊は、幅が何行もかけてゆっくり細くなる（実測で
        36→30→26→24）。帽子の縁の段差が無い形には帽子は隠れていないので、
        読めないは記録しない"""
        _img, info = self.derive(base_long_hair())
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertNotIn("hat", info["elements"], info["elements"])
        self.assertNotIn("hat", info.get("unread", []), info)

    def test_brim_split_hat_is_decided_not_unreadable(self):
        """つばの段差で分けられた帽子は「決まった」のであって、読めないには入れない"""
        _img, info = self.derive(base_hat_merged_with_hair())
        self.assertIn("hat", info["elements"], info["elements"])
        self.assertNotIn("hat", info.get("unread", []), info)

    def test_small_hair_above_the_face_has_no_unreadable_hat(self):
        """顔の上に乗るだけの小さい髪の塊には、帽子が溶け込む形（顔より広い帯と
        その下の髪）が無いので、読めないは記録しない"""
        _img, info = self.derive(base_figure())
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertNotIn("hat", info.get("unread", []), info)

    def test_long_hair_is_not_split_into_a_hat(self):
        """頭頂から肩まで続く 1 つの塊の髪を、つばと見て帽子に割らない。
        頭の形そのものは一番上が一番広く、上に細い部分が無い"""
        _img, info = self.derive(base_long_hair())
        self.assertIn("hair", info["elements"], info["elements"])
        self.assertNotIn("hat", info["elements"], info["elements"])
        hair_box = info["elements"]["hair"]["box"]
        face_box = info["elements"]["face"]["box"]
        self.assertGreater(hair_box[3], face_box[3])   # 髪は顔の下まで届いている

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
        from contextlib import ExitStack
        from tests.test_phases import Painter, checks, surface_read
        C, _seen = checks(False)
        with TemporaryDirectory() as d, _mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                ExitStack() as stack:
            for p in surface_read():   # 偽の絵の目の色・透けを、偽の検品と同じく読めた形にそろえる（tests/test_phases.surface_read）
                stack.enter_context(p)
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
