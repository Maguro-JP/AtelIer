"""Pro は、裏で、小さく写った顔と髪を元の絵より良く描き込む。正しかった所は変えない。

前の Pro は元の絵をそのまま写したので、うまく写せても一発で描いた絵（Plus）と同じ止まりだった（F183）。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from atelier import without_parts  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
SKIN = (240, 200, 180)
FACE = {"nose": (128, 90), "left_eye": (148, 75), "right_eye": (108, 75), "left_ear": (165, 80), "right_ear": (91, 80)}


def tint(image):
    """模型の色ずれ（青みが 20 増える）"""
    return Image.merge("RGB", [c.point(lambda v: min(255, v + 20)) if n == 2 else c for n, c in enumerate(image.split())])


def drawn_at(image, x, y):
    """顔のそこに、描き込んだ細部があるか（色みは元の絵に戻るので、肌との明るさの差で見る）"""
    return sum(SKIN) - sum(image.getpixel((x, y))) > 60


def eyes(draw, moved=0):
    """両目（白目と瞳）。moved は右へのずれ"""
    for x, y in (FACE["left_eye"], FACE["right_eye"]):
        draw.ellipse((x + moved - 10, y - 7, x + moved + 10, y + 7), fill=(250, 250, 250), outline=(50, 30, 30), width=2)
        draw.ellipse((x + moved - 4, y - 5, x + moved + 4, y + 5), fill=(120, 40, 30))


BAD_EYES = ("片目が無い", "溶けた目", "閉じた目", "別人の目")


def bad_eyes(image, how):
    """同じ所の目を、別の目に描き替える（体の点の読みは動かない）"""
    out = image.copy()
    draw = ImageDraw.Draw(out)
    (lx, y), rx = FACE["left_eye"], FACE["right_eye"][0]
    if how == "溶けた目":
        box = (rx - 16, y - 14, lx + 16, y + 14)
        out.paste(out.crop(box).filter(ImageFilter.GaussianBlur(4)), box[:2])
        return out
    for x in (lx,) if how == "片目が無い" else (lx, rx):
        draw.rectangle((x - 12, y - 9, x + 12, y + 9), fill=SKIN)
        if how == "閉じた目":
            draw.arc((x - 10, y - 8, x + 10, y + 5), 10, 170, fill=(50, 30, 30), width=2)
        if how == "別人の目":
            draw.ellipse((x - 5, y - 9, x + 5, y + 9), fill=(30, 60, 160), outline=(20, 20, 40), width=2)
    return out


def run(spoil=None, points=FACE):
    """顔の描き込みが済むまで Pro を流す。spoil は描き込んだ絵を悪くする物。返すのは（元の絵にした絵の一覧, 描き込みの囲みの一覧, 知らせ）"""
    masks, bases, said, new = [], [], [], []

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((70, 30, 186, 150), fill=SKIN, outline=(60, 40, 40), width=3)
            draw.rectangle((80, 150, 176, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            if spoil in ("shifted reading", "eyes moved", *BAD_EYES):
                eyes(draw)
            return img

        def redraw(self, prompt, seed, image, mask, on_step=None, strength=None, **kw):
            if strength != phases.LIFT:
                return super().redraw(prompt, seed, image, mask, on_step=on_step, strength=strength, **kw)
            masks.append(mask)
            out = image.convert("RGB")
            if spoil == "eyes moved":
                draw = ImageDraw.Draw(out)
                draw.rectangle((94, 60, 162, 90), fill=SKIN)
                eyes(draw, 20)
            if spoil in BAD_EYES:
                out = bad_eyes(out, spoil)
            out = tint(out)
            draw = ImageDraw.Draw(out)
            for x, y in ((128, 90), (185, 80), (128, 300)):   # 顔、手、胴
                draw.rectangle((x - 9, y - 9, x + 9, y + 9), fill=(120, 130, 240))
            if spoil == "dirt":
                for k in range(40):
                    x, y = 90 + 7 * (k % 10), 112 + 7 * (k // 10)
                    draw.rectangle((x, y, x + 1, y + 1), fill=(5, 5, 5))
            new.append(out)
            return out

    class Checks(Clean):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"] if spoil == "request" and new else [], "extra": [], "read": []}

        @staticmethod
        def points(image):
            moved = 20 if spoil in ("moved", "shifted reading", "eyes moved") and new else 0
            return {"readable": True, "points": {k: (x + moved, y) for k, (x, y) in points.items()}}

        @staticmethod
        def hands(image, prompt):
            if spoil == "no extension":
                return without_parts._unread_hands()
            shaken = ["左手: 指が 6 本ある"] if spoil == "hand reading" and new else []
            face = ["顔: 目を読めない"] if spoil == "face" and new else []
            return {**CLEAN_HAND, "readable": True, "bad": shaken + face, "hands": [{"box": (190, 60, 230, 100), "seen": True, "bad": shaken}],
                    "faces": [{"box": (90, 40, 166, 140), "seen": True, "bad": face}]}

    painter = Painter()

    def say(message):
        said.append(message)
        if message.startswith("構図ラフ（種"):
            painter.stop = True   # 見たいのは描き込みまで

    with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
        pro_stop.draw(painter, "1girl, solo, red scarf", 7, SIZE, Path(d) / "s", checks=Checks, prefer_quality=True,
                      say=say, on_base=bases.append)
    return bases, masks, said


class SmallFaceTest(unittest.TestCase):
    def test_the_face_is_drawn_further_and_the_rest_is_kept(self):
        bases, masks, said = run()
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), "顔の描き込みが、先の工程の使う元の絵に入っていない")
        self.assertEqual(bases[-1].getpixel((128, 300)), (90, 120, 190), "正しかった体を変えた")
        self.assertLessEqual(abs(bases[-1].getpixel((100, 60))[2] - 180), 3, "模型の色ずれが残った")

    def test_a_worse_face_is_not_taken(self):
        for spoil in ("dirt", "request", "moved", "face"):
            with self.subTest(spoil):
                bases, masks, said = run(spoil)
                self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])   # 種を替えて試す
                self.assertFalse(any(drawn_at(b, 128, 90) for b in bases))

    def test_a_face_drawn_in_the_same_place_is_taken_even_when_the_point_reading_shifts(self):
        """体の点の読みは、整った顔に描き直すほど動く。目の画素が同じ所にある顔は、1 回目で採る。前は同じ所の良い顔を
        「顔の位置」で 3 回とも捨て、36 歩を使って溶けた瞳のまま仕上げた（B-781）"""
        bases, masks, said = run("shifted reading")
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])

    def test_a_face_whose_eyes_really_moved_is_not_taken(self):
        """読みだけでなく、目の画素も動いた顔（別の顔）は、今までどおり採らない"""
        bases, masks, said = run("eyes moved")
        self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])
        self.assertFalse(any(drawn_at(b, 128, 90) for b in bases))

    def test_a_face_whose_eyes_are_lost_or_replaced_is_not_taken(self):
        """目が無い・溶けた・閉じた・別人の顔は、体の点が同じ所に読めても採らない（B-785）"""
        for how in BAD_EYES:
            with self.subTest(how):
                bases, masks, said = run(how)
                self.assertEqual(len(masks), phases.LIFT_TRIES, said[-5:])
                self.assertFalse(any(drawn_at(b, 128, 90) for b in bases), said[-5:])

    def test_a_hand_that_was_not_touched_does_not_block(self):
        """触っていない手は、検品の読みが揺れても、描き込みを捨てる理由にしない"""
        bases, masks, said = run("hand reading")
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])
        self.assertEqual(masks[0].getpixel((200, 80)), 0, "直し終えた手まで描き直している")

    def test_without_the_person_extension_the_better_face_is_still_taken(self):
        """人物の拡張が無いと手・足・顔を読めないが、読めないことを「悪くなった」と数えない"""
        bases, masks, said = run("no extension")
        self.assertEqual(len(masks), 1, said[-5:])
        self.assertTrue(drawn_at(bases[-1], 128, 90), said[-5:])

    def test_a_large_face_is_left_alone(self):
        """大きく写った顔は、模型が細部まで描けているので触らない"""
        big = {**FACE, "left_eye": (178, 75), "right_eye": (78, 75)}
        _bases, masks, _said = run(points=big)
        self.assertEqual(masks, [])


if __name__ == "__main__":
    unittest.main()
