"""暗い物のまわりの白い光の縁（輪郭を強めた絵に付く後光）を、物から離れた線として線画と清書に引かないか（B-661）。

線画の段で外しても、清書の足す線が別の決まりで測り直して足し戻したので、工程を通した清書の絵で見る。
白い動物は、輪郭の近くに黒い目やぶちがあると、輪郭の内側が光の縁と同じ並び（白い帯の先に暗い物）になる。白い窓枠・皿・時計・フードは、
暗い中身を白が細く囲む形まで光の縁と同じになる。本当の輪郭が残るかも見る。"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402
from scipy.ndimage import binary_erosion, distance_transform_edt  # noqa: E402

from atelier.ai import phase_tools, phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402

SIZE = (512, 512)
BODY = [130, 110, 370, 330]
PAPER = [60, 380, 200, 470]      # 白い紙の上に黒い四角。紙の縁はくっきりしているので、光の縁ではない


def picture():
    """灰色の壁の前の黒い動物。体のまわりだけが白く光る"""
    glow = Image.new("L", SIZE, 0)
    ImageDraw.Draw(glow).ellipse([BODY[0] - 18, BODY[1] - 18, BODY[2] + 18, BODY[3] + 18], fill=255)
    im = Image.new("RGB", SIZE, (205, 200, 192))
    im.paste((255, 255, 255), (0, 0), glow.filter(ImageFilter.GaussianBlur(4)))
    pen = ImageDraw.Draw(im)
    pen.ellipse(BODY, fill=(22, 20, 20))
    pen.rectangle(PAPER, fill=(255, 255, 255))
    pen.rectangle([PAPER[0] + 15, PAPER[1] + 15, PAPER[2] - 15, PAPER[3] - 15], fill=(22, 20, 20))
    return im


CAT = ([("ellipse", [136, 120, 376, 320]), ("ellipse", [160, 280, 352, 496]),            # 白い体（頭、胴、両耳）
        ("polygon", [(152, 192), (160, 72), (240, 128)]), ("polygon", [(360, 192), (352, 72), (272, 128)])],
       [("ellipse", [152, 192, 200, 248]), ("ellipse", [312, 192, 360, 248]), ("ellipse", [244, 256, 268, 272]),   # 黒い目、鼻、ぶち
        ("ellipse", [180, 336, 224, 416]), ("ellipse", [296, 344, 336, 448])])
PANDA = ([("ellipse", [136, 40, 376, 260]), ("ellipse", [106, 220, 406, 490])],
         [("ellipse", [156, 120, 216, 200]), ("ellipse", [296, 120, 356, 200]), ("ellipse", [240, 190, 272, 212]),
          ("ellipse", [124, 270, 194, 430]), ("ellipse", [318, 270, 388, 430])])
SKUNK = ([("ellipse", [110, 170, 380, 380]), ("ellipse", [350, 90, 480, 230])],            # 背中と尾の上だけが白い、黒い動物
         [("ellipse", [110, 190, 380, 400]), ("ellipse", [360, 110, 480, 250]), ("ellipse", [50, 230, 170, 350]),
          ("rectangle", [150, 360, 185, 450]), ("rectangle", [310, 360, 345, 450])])
# 白い物が暗い中身を細く囲む形
WINDOW = ([("rectangle", [110, 90, 400, 380])], [("rectangle", [128, 108, 382, 362])])
PLATE = ([("ellipse", [100, 110, 410, 420])], [("ellipse", [122, 132, 388, 398])])
HOOD = ([("ellipse", [150, 60, 360, 300]), ("polygon", [(170, 240), (340, 240), (420, 511), (90, 511)])],
        [("ellipse", [168, 80, 342, 290]), ("polygon", [(195, 290), (315, 290), (385, 511), (125, 511)])])


def shape(parts, blur=0.0):
    sheet = Image.new("L", SIZE, 0)
    for kind, where in parts:
        getattr(ImageDraw.Draw(sheet), kind)(where, fill=255)
    return sheet.filter(ImageFilter.GaussianBlur(blur)) if blur else sheet


def animal(kind, back, blur):
    """縁が少しやわらかい白い体に、黒い所のある動物"""
    im = Image.new("RGB", SIZE, back)
    im.paste((252, 252, 252), (0, 0), shape(kind[0], blur))
    im.paste((25, 22, 22), (0, 0), shape(kind[1], 1.0))
    return im


def framed(kind, back, blur):
    """白い枠と暗い中身を描いてから、全体を同じだけぼかした絵（ピントや縮小のぼけは、外の縁と内の縁に同じだけ掛かる）"""
    im = Image.new("RGB", SIZE, back)
    im.paste((252, 252, 252), (0, 0), shape(kind[0]))
    im.paste((30, 34, 60), (0, 0), shape(kind[1]))
    return im.filter(ImageFilter.GaussianBlur(blur))


def drawn(ref, prompt):
    """工程を通した線画と清書の、線の画素の並び"""
    shown = {}

    class Painter:
        def paint(self, *_args, **_options):
            return ref.copy()

    def observe(image):
        tag = image.info.get(phases.PHASE_TAG)
        if tag:
            shown[tag["phase"]] = np.asarray(image.convert("L").resize(ref.size)) < 170

    with TemporaryDirectory() as folder, patch.object(pause_keep, "ROOT", Path(folder) / "paused"):
        phases.draw(Painter(), prompt, 7, ref.size, Path(folder) / "out", checks=Clean, only_draw=True, prefer_quality=True, on_preview=observe)
    return {phase: shown[phase] for phase in ("線画", "清書")}


class SceneHaloLinesTest(unittest.TestCase):
    def test_glow_around_a_dark_thing_gets_no_line(self):
        body = Image.new("L", SIZE, 0)
        ImageDraw.Draw(body).ellipse(BODY, outline=255)
        paper = Image.new("L", SIZE, 0)
        ImageDraw.Draw(paper).rectangle(PAPER, outline=255)
        off = distance_transform_edt(np.asarray(body) == 0)
        y, x = np.mgrid[:SIZE[1], :SIZE[0]]
        outside = ((x - 250) / 120) ** 2 + ((y - 220) / 110) ** 2 > 1
        for phase, ink in drawn(picture(), "no humans, capybara, full body").items():
            near = distance_transform_edt(~ink) <= 3
            self.assertGreater(near[np.asarray(body) > 0].mean(), 0.95, f"{phase}: 体の輪郭")
            self.assertGreater(near[np.asarray(paper) > 0].mean(), 0.95, f"{phase}: 紙の縁")
            self.assertLess(int((ink & outside & (off > 6) & (off < 36)).sum()), 20, f"{phase}: 光の縁の線")

    def test_white_animal_keeps_its_outline(self):
        for name, kind, back, blur in (("白い猫", CAT, (205, 200, 192), 2.0), ("雪の中の白い猫", CAT, (228, 230, 235), 1.0),
                                       ("パンダ", PANDA, (205, 200, 192), 2.0), ("背中の白い動物", SKUNK, (205, 200, 192), 3.0)):
            body = np.asarray(shape(kind[0] + kind[1])) > 0
            edge = body & ~binary_erosion(body)
            for phase, ink in drawn(animal(kind, back, blur), "no humans, white animal, full body").items():
                with self.subTest(name, phase=phase):
                    self.assertGreater((distance_transform_edt(~ink) <= 5)[edge].mean(), 0.95)

    def test_white_frame_around_a_dark_middle_keeps_its_outline(self):
        gray, light = (205, 200, 192), (222, 222, 222)
        for name, kind, back, blur, side in (("窓枠", WINDOW, gray, 2.0, 512), ("明るい壁の窓枠", WINDOW, light, 1.0, 512),
                                             ("皿・時計", PLATE, gray, 2.0, 512), ("フード", HOOD, gray, 2.0, 512), ("小さい皿", PLATE, gray, 0.7, 96)):
            body = np.asarray(shape(kind[0]).resize((side, side))) > 127
            edge = body & ~binary_erosion(body, border_value=1)
            for phase, ink in drawn(framed(kind, back, blur).resize((side, side), Image.LANCZOS), "no humans, still life").items():
                with self.subTest(name, phase=phase):
                    near = 5 if side == 512 else 2   # 小さい絵は白い縁が 4 画素なので、内の縁の線を外の縁と数えない
                    self.assertGreater((distance_transform_edt(~ink) <= near)[edge].mean(), 0.9)

    def test_small_picture_is_drawn(self):
        """短い辺が短く、物の縁までの上限（HALO_REACH）が背景を測る距離（HALO_WIDE）より短い絵"""
        for size in ((160, 160), (240, 144)):
            with self.subTest(size=size):
                for phase, ink in drawn(picture().resize(size), "no humans, capybara, full body").items():
                    self.assertTrue(ink.any(), phase)

    def test_short_hair_is_not_thickened(self):
        """清書の線の強弱は、耳の外に出た短い毛を、外の輪郭として太らせない"""
        im = Image.new("RGB", SIZE, "white")
        pen = ImageDraw.Draw(im)
        pen.ellipse(BODY, outline=(22, 22, 25), width=1)
        pen.line([(110, 220), (123, 220)], fill=(22, 22, 25), width=1)
        out, _ = phase_tools.weight_lines(im)
        ink = np.asarray(out.convert("L")) < 170
        self.assertGreater(int(ink[95:125, 250].sum()), 1, "体の輪郭は太くなる")
        self.assertLessEqual(int(ink[210:230, 117].sum()), 1, "毛")


if __name__ == "__main__":
    unittest.main()
