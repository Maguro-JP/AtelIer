"""背景の奥へ向かう線から消失点を測り、アタリの目の高さと、奥へ向かう線に使う"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import atari_strokes, body_frame, vanish_point  # noqa: E402
from tests.test_rough_atari_strokes import SIZE, STAND, doll  # noqa: E402

W, H = SIZE


def corridor(spot):
    """spot へ向かう壁と床の境が左右にある廊下に、人形を立たせる"""
    back = Image.new("RGB", SIZE, (225, 225, 220))
    d = ImageDraw.Draw(back)
    for x, y in ((0, 20), (0, 90), (0, 330), (W, 20), (W, 90), (W, 330), (0, H - 10), (W, H - 10)):
        d.line([(x, y), spot], fill=(70, 70, 80), width=2)
    person = doll(STAND)
    paper = Image.eval(person.convert("L"), lambda v: 0 if v == 255 else 255)
    back.paste(person, (0, 0), paper)
    return back


class VanishPointTest(unittest.TestCase):
    def test_the_lines_of_a_corridor_meet_at_the_eye_level(self):
        for spot in ((128, 130), (118, 250)):   # 胸の高さと、低い所から見上げた膝の高さ
            base = corridor(spot)
            atari, info = atari_strokes.strokes(base, body_frame.measure(base, points=STAND))
            eyes = [s for s in atari if s["what"] == "目の高さ"]
            self.assertEqual(len(eyes), 1, (spot, info["perspective"]))
            self.assertLessEqual(abs(eyes[0]["points"][0][1] - spot[1]), 0.02 * H, spot)
            to = [s["points"][-1] for s in atari if s["what"] == "消失点への線"]
            self.assertGreaterEqual(len(to), vanish_point.WAYS_LEAST)
            for x, y, *_ in to:
                self.assertLessEqual(abs(x - spot[0]) + abs(y - spot[1]), 0.04 * H, spot)

    def test_a_flared_skirt_is_not_a_corridor(self):
        """広がった服の両脇の縁は 1 点を指すが、奥へ向かう線ではない"""
        base = doll(STAND)
        ImageDraw.Draw(base).polygon([(128, 60), (20, 370), (236, 370)], fill=(150, 20, 30))
        self.assertIsNone(vanish_point.measure(base))

    def test_lines_that_do_not_agree_give_no_point(self):
        base = Image.new("RGB", SIZE, "white")
        d = ImageDraw.Draw(base)
        for a, b in (((0, 40), (100, 90)), ((250, 10), (190, 150)), ((10, 380), (90, 200)), ((250, 300), (150, 340)),
                     ((30, 150), (90, 260)), ((200, 200), (250, 240)), ((120, 20), (170, 60))):
            d.line([a, b], fill="black", width=2)
        self.assertIsNone(vanish_point.measure(base))

    def test_a_floor_that_meets_at_another_height_is_found(self):
        """床の線だけ別の高さへ集まる廊下を見つけ、正しい廊下では見つけない。人物の縁は数えない"""
        for bad in (None, 60, 300):
            base = Image.new("RGB", (512, 512), (225, 225, 220))
            d = ImageDraw.Draw(base)
            for x, y in ((0, 10), (0, 60), (0, 110), (512, 10), (512, 60), (512, 110)):   # 壁と天井
                near = 0.55
                d.line([(x, y), (x + near * (256 - x), y + near * (180 - y))], fill=(70, 70, 80), width=2)
            row = 180 if bad is None else bad
            for x in (0, 90, 180, 332, 422, 512):   # 床
                near = 90 / (512 - row)
                d.line([(x, 510), (x + near * (256 - x), 510 + near * (row - 510))], fill=(70, 70, 80), width=2)
            got = vanish_point.contradiction(base)
            if bad is None:
                self.assertIsNone(got)
            else:
                self.assertIsNotNone(got, bad)
                self.assertLessEqual(abs(got["rows"][0] - 180) + abs(got["rows"][1] - bad), 20, got)


if __name__ == "__main__":
    unittest.main()
