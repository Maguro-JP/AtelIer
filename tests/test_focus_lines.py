"""ぼけた背景の切れ端の線だけを外し、くっきりした物の線と、長いぼけた縁は残すか（B-501）"""
import unittest

from PIL import Image, ImageDraw, ImageFilter

from atelier.ai import focus_lines, trace_lines

CIRCLE = [(150, 100), (135, 135), (100, 150), (65, 135), (50, 100)]     # 玉ぼけの縁
BOX = [(300, 300), (300, 340), (340, 340)]                              # くっきりした箱の角
LEDGE = [(20, 560), (400, 560), (780, 560)]                             # ぼけた長い段の縁
POST = [(500, 100), (500, 300)]


def picture():
    back = Image.new("RGB", (832, 832), (120, 130, 150))
    pen = ImageDraw.Draw(back)
    pen.ellipse([50, 50, 150, 150], fill=(200, 200, 220))
    pen.rectangle([0, 560, 832, 832], fill=(250, 240, 220))
    back = back.filter(ImageFilter.GaussianBlur(5))
    pen = ImageDraw.Draw(back)
    pen.rectangle([300, 240, 440, 340], fill=(250, 250, 250), outline=(20, 20, 30), width=3)
    pen.line([(500, 60), (500, 400)], fill=(30, 30, 40), width=4)
    return back


class FocusLinesTest(unittest.TestCase):
    def test_only_the_blurred_scrap_goes(self):
        image = picture()
        for k in (1, 2):   # 紙の大きさが元の絵と違っても同じ
            paths = [[(x * k, y * k) for x, y in p] for p in (BOX, CIRCLE, POST, LEDGE)]
            got, major = focus_lines.sharp(image, paths, 3, (832 * k, 832 * k))
            self.assertEqual(got, [paths[0], paths[2], paths[3]])
            self.assertEqual(major, 2)

    def test_small_picture_keeps_its_clear_edges(self):
        """短い辺が 832 より小さい絵でも、少しにじんだだけの物の縁は残し、玉ぼけの縁だけを外す。前は 1 画素より細かく刻んで
        測ったので、瓶の首と棚の縁まで外れた（B-660）"""
        back = Image.new("RGB", (512, 512), (70, 55, 40))
        ImageDraw.Draw(back).ellipse([20, 20, 120, 120], fill=(110, 95, 75))
        back = back.filter(ImageFilter.GaussianBlur(5))
        front = Image.new("L", (512, 512), 0)
        ImageDraw.Draw(front).rectangle([200, 60, 230, 130], fill=255)     # 瓶の首
        back.paste((40, 25, 15), (0, 0, 512, 512), front.filter(ImageFilter.GaussianBlur(1.1)))
        pen = ImageDraw.Draw(back)
        pen.rectangle([300, 240, 440, 340], fill=(250, 250, 250), outline=(20, 20, 30), width=3)
        box, neck = [(300, 260), (300, 340), (420, 340)], [(200, 65), (200, 125)]
        circle = [(120, 70), (105, 105), (70, 120), (35, 105), (20, 70)]
        self.assertEqual(focus_lines.sharp(back, [box, neck, circle], 3)[0], [box, neck])

    def test_marks_and_soft_pictures_are_left(self):
        """目や口の印の線は外さない。絵の全体が柔らかいときも外さない"""
        mark = trace_lines.MarkPath(CIRCLE)
        self.assertIn(mark, focus_lines.sharp(picture(), [BOX, POST, mark], 3)[0])
        soft = picture().filter(ImageFilter.GaussianBlur(5))
        paths = [BOX, POST, CIRCLE]
        self.assertEqual(focus_lines.sharp(soft, paths, 3), (paths, 3))


if __name__ == "__main__":
    unittest.main()
