"""線画が、線だけで形の分かる絵になるか。元の絵で続いている縁が線の途中で切れないこと、部屋の物の縁が灰色で残らないこと、
鼻のような小さな線が消えないこと、目をなぞる所が本当の目に来ることを見る（B-721〜B-729、B-733、B-743〜B-750、B-790〜B-794）。

どれも、元の絵に無い線と、影と光の境の線を足さないことと対で見る。"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from atelier.ai import border_lines, focus_lines, part_labels, trace_lines


def reach(lines, x0, x1, y, near=2.5):
    """横の縁（高さ y の x0 から x1）のうち、線がある所の割合"""
    pts = np.concatenate([np.asarray(trace_lines._dense([q[:2] for q in p])) for p in lines])
    return float(np.mean([(np.hypot(pts[:, 0] - x, pts[:, 1] - y) <= near).any() for x in range(x0, x1)]))


def ledge(end=(196, 178, 172)):
    """壁と巾木の境。左は色がはっきり違い、右へ行くほど巾木の色が壁に近づく（縁は右の端まで切り立ったまま続く）"""
    a = np.empty((400, 600, 3), np.float32)
    a[:] = (205, 180, 170)
    t = np.linspace(0, 1, 600)[None, :, None]
    a[200:] = (1 - t) * np.array((110, 120, 150)) + t * np.array(end)
    return Image.fromarray(a.astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))


class EdgeGoesOnTest(unittest.TestCase):
    def test_a_line_runs_on_while_its_edge_does(self):
        """縁の色が薄くなった所で線が終わらない（B-721）"""
        got = trace_lines._carry_on(ledge(), [[(5.0, 199.5), (260.0, 199.5)]], scene=True)
        self.assertEqual(len(got), 1)
        self.assertGreater(reach(got, 10, 520, 199.5), 0.97)

    def test_nothing_is_added_where_the_edge_ends(self):
        """縁が無くなった所から先へは延ばさない"""
        image = ledge()
        image.paste((205, 180, 170), (300, 150, 600, 250))
        got = trace_lines._carry_on(image, [[(5.0, 199.5), (260.0, 199.5)]], scene=True)
        self.assertLess(max(x for x, _ in got[0]), 312)

    def test_the_line_stops_at_the_line_it_meets(self):
        """ほかの線に届いたら、そこで止まる"""
        post = [(400.0, 100.0), (400.0, 300.0)]
        got = trace_lines._carry_on(ledge(), [[(5.0, 199.5), (260.0, 199.5)], post], scene=True)
        self.assertAlmostEqual(max(x for x, _ in got[0]), 400, delta=3)
        self.assertEqual([tuple(q) for q in got[1]][:2], post)

    def test_a_shadow_edge_is_not_followed(self):
        """同じ布に落ちた影の境へは延ばさない"""
        image = Image.new("RGB", (600, 400), (120, 40, 40))
        pen = ImageDraw.Draw(image)
        pen.rectangle([0, 200, 300, 400], fill=(60, 70, 110))
        pen.rectangle([300, 200, 600, 400], fill=(98, 32, 32))   # 同じ赤い布の、影の側
        image = image.filter(ImageFilter.GaussianBlur(0.8))
        got = trace_lines._carry_on(image, [[(5.0, 199.5), (290.0, 199.5)]])
        self.assertLess(max(x for x, _ in got[0]), 330)


class GapInAStraightEdgeTest(unittest.TestCase):
    """窓の枠のような 1 本の直線は、途中で両脇の明るさが入れ替わっても 1 本で引く。間に縁の無い 2 本はつながない（B-750）"""

    LINES = [[(200.0, 20.0), (200.0, 180.0)], [(200.0, 206.0), (200.0, 380.0)], [(90.0, 20.0), (90.0, 180.0)], [(90.0, 206.0), (90.0, 380.0)]]

    def test_only_the_gap_with_an_edge_is_joined(self):
        paper = np.full((600, 600, 3), 150, np.uint8)
        paper[:193, 200:] = 180
        paper[193:, 200:] = 120
        paper[:180, 60:90] = paper[206:, 60:90] = 110
        image = Image.fromarray(paper).filter(ImageFilter.GaussianBlur(0.8))
        from atelier.ai import phase_tools
        with mock.patch.object(phase_tools, "parts_known", return_value=np.full((600, 600), 11, np.uint8)):
            self.assertEqual(trace_lines._over_gaps(image, self.LINES), self.LINES)   # 人の中（鼻筋の明暗の境など）ではつながない
        with mock.patch.object(phase_tools, "parts_known", return_value=np.zeros((600, 600), np.uint8)):
            got = trace_lines._over_gaps(image, self.LINES)
        self.assertEqual(sorted(len({y for _, y in p}) for p in got), [2, 2, 4])
        self.assertEqual([p[0][0] for p in got if len(p) == 4], [200.0])


class ClothDetailTest(unittest.TestCase):
    """紺の服の中の線。暗い布の線は浅く、白い飾り線は小さな輪になるので、どちらも形の線なのに落ちていた"""

    @staticmethod
    def _coat(draw):
        big = Image.new("RGB", (1600, 1600), (30, 32, 58))
        draw(ImageDraw.Draw(big))
        return big.resize((800, 800), Image.LANCZOS)

    @staticmethod
    def _spots(image):
        lines, _ = trace_lines.paths(image, figure=False)
        return np.concatenate([np.asarray(trace_lines._dense([q[:2] for q in p])) for p in lines]) if lines else np.zeros((0, 2))

    def _share(self, spots, along):
        return float(np.mean([len(spots) > 0 and np.hypot(*(spots - np.asarray(q)).T).min() <= 2.5 for q in along]))

    def test_a_dark_line_on_dark_cloth_is_drawn(self):
        """上着の合わせのように、暗い布に描かれた浅い線（B-728）"""
        image = self._coat(lambda d: d.line([(800, 300), (810, 1300)], fill=(22, 23, 43), width=4))
        self.assertGreater(self._share(self._spots(image), [(400 + (y - 150) / 100, y) for y in range(160, 640)]), 0.9)

    def test_a_dark_line_does_not_push_out_the_edge_beside_it(self):
        """暗い所の浅い線は、線の無い所の補い。もう縁の線がある所の脇には引かない（引くと、脇 4 画素の縁が同じ線とみなされて消える。B-736）"""
        image = self._coat(lambda d: (d.rectangle([700, 300, 797, 720], fill=(39, 41, 68)),
                                      d.line([(804, 300), (804, 1300)], fill=(22, 23, 43), width=4)))
        edge = np.zeros((800, 800), bool)
        edge[160:360, 399] = True
        with mock.patch.object(trace_lines, "_color_edges", return_value=edge):
            _, edges, strokes = trace_lines.drawn_and_edges(image)
        self.assertGreater(edges[165:355, 399].mean(), 0.95)
        rows = [q[1] for p in strokes for q in trace_lines._dense(p)]
        self.assertFalse([y for y in rows if 175 < y < 345])
        self.assertGreater(len({round(y) for y in rows if y > 370}), 200)   # 縁の無い所の線は、今までどおり引く

    def test_a_shade_on_dark_cloth_is_not(self):
        """同じ暗い布の、片側だけが暗い所（影の境）と、短いむらは線にしない"""
        image = self._coat(lambda d: (d.rectangle([800, 0, 1600, 1600], fill=(24, 26, 48)),
                                      d.line([(400, 400), (402, 440)], fill=(22, 23, 43), width=4)))
        self.assertEqual(len(self._spots(image)), 0)

    def test_a_white_stripe_on_dark_cloth_is_drawn(self):
        """襟の白い線のような、短くて細長い輪（B-729）"""
        image = self._coat(lambda d: d.line([(700, 700), (790, 790)], fill=(225, 226, 235), width=16))
        self.assertGreater(self._share(self._spots(image), [(352 + t, 344 + t) for t in range(4, 40)] + [(344 + t, 352 + t) for t in range(4, 40)]), 0.9)

    def test_a_ring_is_not_drawn_twice(self):
        """途中で切れたボタンの輪は、切れた所だけを延ばして閉じる（同じ縁を 2 周しない。B-733）"""
        image = Image.new("RGB", (400, 400), (30, 32, 58))
        ImageDraw.Draw(image).ellipse([180, 180, 220, 220], fill=(225, 200, 140))
        image = image.filter(ImageFilter.GaussianBlur(0.8))
        turn = np.radians(np.arange(0, 300, 3))
        ring = [(200 + 20.0 * float(np.cos(a)), 200 + 20.0 * float(np.sin(a))) for a in turn]
        got, = trace_lines._carry_on(image, [ring], scene=True)
        length = float(np.hypot(*np.diff(np.asarray(got), axis=0).T).sum())
        self.assertGreater(length, 2 * np.pi * 20 * 0.93)
        self.assertLess(length, 2 * np.pi * 20 * 1.12)


class RoomBehindAFigureTest(unittest.TestCase):
    """部位分けで人の外と分かっている所は、同じ色で明るさだけが違っても、切り立った段なら物の縁（B-722）"""

    def setUp(self):
        self.image = Image.new("RGB", (400, 400), (214, 190, 178))
        pen = ImageDraw.Draw(self.image)
        pen.rectangle([0, 200, 400, 400], fill=(176, 154, 143))
        self.image = self.image.filter(ImageFilter.GaussianBlur(0.8))
        parts = np.zeros((400, 400), np.uint8)
        parts[:, 250:] = 12   # 右は脚
        key = part_labels._key(self.image)
        part_labels._SEG[key] = Image.fromarray(parts)
        self.addCleanup(part_labels._SEG.pop, key, None)

    def test_the_room_keeps_its_edge_and_the_skin_does_not(self):
        room, leg = trace_lines._shade_of(self.image, [[(float(x), 199.5) for x in range(20, 200)], [(float(x), 199.5) for x in range(270, 390)]])
        self.assertLess(room.mean(), 0.1)
        self.assertGreater(leg.mean(), 0.9)

    def test_no_pale_line_is_left_in_the_line_art(self):
        """線画の仕上げでは、部屋の縁は輪郭のまま引き、肌の影の境は引かない。薄い灰色の線を残さない（B-723）"""
        strokes = [{"points": [(float(x), 199.5, 1.0) for x in range(a, b, 4)], "width": 3.0, "color": (20, 20, 24)} for a, b in ((20, 200), (270, 390))]
        strokes += [{"points": [(float(x), 40.0, 1.0) for x in range(20, 380, 4)], "width": 3.0, "color": (20, 20, 24)}] * 3
        with mock.patch.object(border_lines, "_flags", side_effect=lambda st, *a, **k: np.full(len(st["points"]), st["points"][0][1] > 100)):
            got = border_lines.soften(self.image, [dict(s) for s in strokes], self.image.size, split=False, finish=True)
        low = [s for s in got if s["points"][0][1] > 100]
        self.assertEqual([s["points"][0][0] for s in low], [20.0])
        self.assertEqual((low[0]["color"], low[0]["width"]), ((20, 20, 24), 3.0))


class SoftLedgeTest(unittest.TestCase):
    def test_a_soft_edge_between_two_sharp_things_stays(self):
        """巾木のように、手前の物で両端を区切られた柔らかい縁は残し、どこにも届かない同じ柔らかさの縁は外す（B-724）"""
        image = Image.new("RGB", (832, 832), (120, 130, 150))
        ImageDraw.Draw(image).rectangle([0, 400, 832, 832], fill=(205, 210, 222))
        image = image.filter(ImageFilter.GaussianBlur(3))
        pen = ImageDraw.Draw(image)
        for x in (300, 390):
            pen.line([(x, 200), (x, 600)], fill=(20, 20, 30), width=4)
        posts = [[(300, 210), (300, 590)], [(390, 210), (390, 590)]]
        ledge, loose = [(303, 400), (387, 400)], [(500, 400), (584, 400)]
        self.assertEqual(focus_lines.sharp(image, posts + [ledge, loose], 2)[0], posts + [ledge])


class FaceTest(unittest.TestCase):
    def test_a_soft_shade_is_not_joined_to_the_nose(self):
        """鼻の短い線を延ばした先がぼけた陰の境でも、1 本につながない（つなぐと、外れるはずの陰の境が鼻筋の線として残る。B-734）"""
        from atelier.ai import focus_lines
        x = np.arange(400)[None, :].repeat(400, 0).astype(float)
        soft = 1 / (1 + np.exp(-(x - 200) / 3.0))
        hard = 1 / (1 + np.exp(-(x - 200) / 0.8))
        y = np.arange(400)[:, None]
        step = np.where(y < 230, soft, hard)
        paper = np.stack([232 - v * step for v in (0, 75, 60)], -1)
        paper[20:380, 60:64] = paper[20:380, 330:334] = paper[40:44, 60:334] = (30, 30, 35)   # くっきりした線のある絵
        image = Image.fromarray(paper.clip(0, 255).astype("uint8"))
        crisp = [[(62.0, 20.0), (62.0, 379.0)], [(332.0, 20.0), (332.0, 379.0)], [(62.0, 42.0), (332.0, 42.0)]]
        shade, nose = [(200.0, 120.0), (200.0, 226.0)], [(200.0, 245.0), (200.0, 280.0)]
        lines = crisp + [shade, nose]
        known = focus_lines.widths(image, lines)
        self.assertEqual([focus_lines.blurred(g, known) for g in known[-2:]], [True, False])
        grown = trace_lines._carry_on(image, lines)[-1]
        self.assertGreater(min(q[1] for q in grown), 229.0)

    def test_the_nose_is_not_lost_with_the_mouth_box(self):
        """口の囲みの中を大きくしてなぞり直しても、そこで拾えなかった鼻の線は元のまま残る（B-725）"""
        from tests.test_small_eyes_traced_closer import EYES, SIZE, face
        image = face()
        box = trace_lines.closer_boxes(EYES, SIZE)[-1]
        nose = [(404.0, box[1] + 3), (400.0, box[1] + 7), (403.0, box[1] + 10)]
        lines, major = trace_lines.closer(image, [nose], 1, trace_lines.closer_boxes(EYES, SIZE))
        self.assertIn(nose, [list(p) for p in lines])
        self.assertGreater(len(lines), 1)
        # 目の囲みと口の囲みの境をまたぐ鼻も同じ
        eye = trace_lines.closer_boxes(EYES, SIZE)[0]
        nose = [(eye[2] - 6.0, box[1] - 3), (eye[2] - 8.0, box[1] + 1), (eye[2] - 7.0, box[1] + 4)]
        self.assertLess(box[1] - 3, eye[3])
        lines, major = trace_lines.closer(image, [nose], 1, trace_lines.closer_boxes(EYES, SIZE))
        self.assertIn(nose, [list(p) for p in lines])

    def test_the_line_art_reads_the_face_again_up_close(self):
        """全身の絵では、絵全体から読んだ目の点がずれる。線画の目と口の囲みは、顔の周りだけを読み直した点から取る（B-726）"""
        from atelier.ai import phases
        from tests.test_phases import checks
        from tests.test_plus_fill_gaps import figure
        guide = figure()
        far = {"nose": (120.0, 80.0), "left_eye": (130.0, 70.0), "right_eye": (110.0, 70.0)}
        close = {"nose": (118.0, 84.0), "left_eye": (138.0, 76.0), "right_eye": (102.0, 74.0)}

        class Painter:
            model, abilities, steps = "fake", (True, True), 20

            def paint(self, prompt, seed, on_step=None, **kw):
                size = kw.get("size") or guide.size
                return guide.resize(size) if size != guide.size else guide.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                return image.convert("RGB").copy()

        base, _ = checks(False)

        class Checks(base):
            points = staticmethod(lambda image: {"readable": True, "points": dict(far)})
            face_points = staticmethod(lambda image, points: {"readable": True, "points": dict(close)})

        class Seen(Exception):
            pass
        seen = []

        def boxes(points, size):
            seen.append(points)
            raise Seen
        with TemporaryDirectory() as d, mock.patch.object(trace_lines, "closer_boxes", boxes):
            try:
                phases.draw(Painter(), "a girl in a blue shirt and red skirt", 7, guide.size, Path(d) / "k", checks=Checks, prefer_quality=True)
            except (Seen, RuntimeError):
                pass
        self.assertTrue(seen)
        self.assertEqual({k: seen[0][k] for k in close}, close)

    def test_the_face_is_read_in_a_box_around_its_points(self):
        from atelier.ai import two_stage
        got = []

        class Values(list):
            def tolist(self):
                return list(self)

        def read(image, box):
            got.append(box)
            return {"keypoints": Values([[i, i] for i in range(17)]), "scores": Values([.4, .9, .7] + [.4] * 14)}
        face = {"nose": (431, 179), "left_eye": (446, 155), "right_eye": (399, 155), "left_ear": (464, 156), "right_ear": (345, 159)}
        with mock.patch.object(two_stage, "_read_pose", read):
            points = two_stage.face_points(Image.new("RGB", (768, 1152)), face)
            self.assertEqual(two_stage.face_points(Image.new("RGB", (768, 1152)), {"nose": (1, 1)}), {})
        self.assertEqual(sorted(points), ["left_ear", "left_eye", "nose", "right_ear"])   # 目は、確かな点だけを使う（面で目の隠れた顔）
        x, y, w, h = got[0]
        self.assertTrue(all(x < p[0] < x + w and y < p[1] < y + h for p in face.values()))
        self.assertLess(h, 0.4 * 1152)


class NoShadeEdgeTest(unittest.TestCase):
    """影と照りの境が、部屋の縁や鼻の続きに見えて、濃い線で足されない"""

    def test_a_bent_shade_between_two_outlines_is_not_kept(self):
        """両脇の輪郭に届いていても、丸みに沿って曲がる柔らかい境（脚に落ちたスカートの影）は、部屋の物の縁として残さない（B-743）"""
        image = Image.new("RGB", (832, 832), (120, 130, 150))
        bow = [(x, 400 - 16 * (1 - ((x - 345) / 45.0) ** 2)) for x in range(297, 394, 6)]
        pen = ImageDraw.Draw(image)
        pen.polygon(bow + [(832, 400), (832, 832), (0, 832), (0, 400)], fill=(205, 210, 222))
        image = image.filter(ImageFilter.GaussianBlur(3))
        pen = ImageDraw.Draw(image)
        for x in (300, 390):
            pen.line([(x, 200), (x, 600)], fill=(20, 20, 30), width=4)
        posts = [[(300, 210), (300, 590)], [(390, 210), (390, 590)]]
        shade = [q for q in bow if 303 <= q[0] <= 387]
        self.assertEqual(focus_lines.sharp(image, posts + [shade], 2)[0], posts)

    def test_a_lit_leg_is_not_read_as_the_background(self):
        """背景と近い色に光った脚でも、部位分けで両脇とも脚と分かっていれば、影の境は影の境（B-743）"""
        image = Image.new("RGB", (400, 400), (244, 214, 200))
        ImageDraw.Draw(image).rectangle([100, 0, 300, 199], fill=(202, 166, 152))
        image = image.filter(ImageFilter.GaussianBlur(2))
        parts = np.zeros((400, 400), np.uint8)
        parts[:, 100:301] = 12
        key = part_labels._key(image)
        part_labels._SEG[key] = Image.fromarray(parts)
        self.addCleanup(part_labels._SEG.pop, key, None)
        dark, = trace_lines._shade_of(image, [[(float(v), 199.5) for v in range(120, 280)]])
        self.assertGreater(dark.mean(), 0.9)

    def test_a_pale_lit_leg_has_no_line_round_the_light(self):
        """白く光った肌と、落ちた影の中の赤い肌は色相が違うが、同じ脚の中なら影の境。脚の外の輪郭は、部位分けがはみ出していても線（B-748）"""
        image = Image.new("RGB", (400, 400), (232, 200, 170))
        pen = ImageDraw.Draw(image)
        pen.rectangle([100, 0, 299, 199], fill=(243, 152, 140))
        pen.rectangle([100, 200, 299, 399], fill=(255, 240, 226))
        image = image.filter(ImageFilter.GaussianBlur(1.5))
        parts = np.zeros((400, 400), np.uint8)
        parts[:, 94:306] = 12
        key = part_labels._key(image)
        part_labels._SEG[key] = Image.fromarray(parts)
        self.addCleanup(part_labels._SEG.pop, key, None)
        shade, side = trace_lines._shade_of(image, [[(float(v), 199.5) for v in range(120, 280)], [(99.5, float(v)) for v in range(20, 180)]])
        self.assertGreater(shade.mean(), 0.9)
        self.assertLess(side.mean(), 0.1)

    def test_a_cast_shadow_on_a_leg_is_not_taken_for_a_drawn_line(self):
        """影の側がわずかに暗く縁取られ、描かれた線と読まれても、脚に落ちた影の形は引かない。膝のしわ（両脇が同じ明るさ）は引く（B-749）"""
        image = Image.new("RGB", (400, 400), (255, 240, 226))
        ImageDraw.Draw(image).rectangle([0, 0, 400, 199], fill=(243, 152, 140))
        image = image.filter(ImageFilter.GaussianBlur(1.5))
        parts = np.full((400, 400), 12, np.uint8)
        key = part_labels._key(image)
        part_labels._SEG[key] = Image.fromarray(parts)
        self.addCleanup(part_labels._SEG.pop, key, None)
        shade, crease = [(120.0, 199.0), (280.0, 199.0)], [(120.0, 300.0), (160.0, 310.0)]
        self.assertEqual(trace_lines._without_limb_light(image, [shade, crease]), [crease])
        with mock.patch.object(trace_lines, "drawn_and_edges", return_value=(np.zeros((400, 400), bool), np.zeros((400, 400), bool), [shade, crease])):
            got, _ = trace_lines.paths(image, scale=1)
        self.assertFalse([p for p in got if abs(p[0][1] - 199) < 8 and abs(p[-1][1] - 199) < 8])

    def test_a_highlight_edge_is_not_added_as_a_missed_line(self):
        """塗りの照りの縁は、清書が足す「引いていない線」に数えない（B-744）"""
        image = Image.new("RGB", (400, 400), (226, 190, 176))
        pen = ImageDraw.Draw(image)
        pen.ellipse([180, 180, 214, 220], fill=(250, 220, 208))
        pen.line([(40, 60), (120, 60)], fill=(60, 40, 50), width=3)
        image = image.filter(ImageFilter.GaussianBlur(1))
        truth = np.zeros((400, 400), bool)
        for a in np.radians(np.arange(-60, 200)):
            truth[int(round(200 + 20 * np.sin(a))), int(round(197 + 17 * np.cos(a)))] = True
        truth[60, 40:120] = True
        with mock.patch.object(trace_lines, "drawn_truth", return_value=truth):
            got = trace_lines.missed(image, [])
        self.assertEqual(len(got), 1)
        self.assertLess(max(q[1] for q in got[0]), 100)

    def test_a_finger_before_a_plain_wall_is_not_taken_for_a_highlight(self):
        """灰色の壁の前の指は、壁と同じ色味で中が明るいが、照りではない（部位分けが無くても輪郭を引く。B-744）"""
        image = Image.new("RGB", (400, 400), (182, 169, 164))
        ImageDraw.Draw(image).rounded_rectangle([180, 180, 200, 260], 10, fill=(244, 222, 214))
        image = image.filter(ImageFilter.GaussianBlur(1))
        truth = np.zeros((400, 400), bool)
        truth[190:250, 180] = truth[190:250, 200] = truth[180, 190] = True
        for a in np.radians(np.arange(180, 361)):
            truth[int(round(190 + 10 * np.sin(a))), int(round(190 + 10 * np.cos(a)))] = True
        with mock.patch.object(trace_lines, "drawn_truth", return_value=truth):
            self.assertEqual(len(trace_lines.missed(image, [])), 1)

    def test_a_line_does_not_turn_back_round_a_tip(self):
        """髪の束の先のように縁が鋭く折れる所を回り込まない（回り込むと、隣の線と絡んだ鉤や輪になる。B-745）"""
        image = Image.new("RGB", (400, 400), (235, 205, 190))
        ImageDraw.Draw(image).polygon([(150, 0), (200, 0), (185, 196), (182, 203), (176, 206), (170, 203), (167, 196)], fill=(40, 36, 60))
        image = image.filter(ImageFilter.GaussianBlur(0.8))
        got, = trace_lines._carry_on(image, [[(151.5, 15.0), (164.0, 165.0)]])
        self.assertGreater(max(q[1] for q in got), 185)
        self.assertLess(max(q[0] for q in got), 178)


class BesideTheEyeTest(unittest.TestCase):
    def test_the_brow_stays_and_the_ear_is_left_alone(self):
        """目を大きくしてなぞり直す囲みには眉まで入り、目より下の脇（耳、頬の髪）は元の線のまま残る（B-746）"""
        from tests.test_small_eyes_traced_closer import EYES, SIZE, face
        image = face()
        brow = [(420.0, 180.0), (450.0, 176.0)]
        ear = [(464.0, 214.0), (463.0, 236.0)]
        pen = ImageDraw.Draw(image)
        pen.line(brow, fill=(60, 40, 50), width=2)
        pen.line(ear, fill=(60, 40, 50), width=2)
        lines, _ = trace_lines.closer(image, [ear, brow], 2, trace_lines.closer_boxes(EYES, SIZE))
        self.assertIn(ear, [[tuple(q) for q in p] for p in lines])
        self.assertGreater(reach(lines, 424, 444, 178.5, near=3), 0.9)
        self.assertLess(sum(1 for p in lines if all(q[0] > 459 and q[1] > 215 for q in p)), 2)


    def test_a_lock_above_the_brow_is_not_cut_off(self):
        """囲みの上から目の上まで下りる髪の束の線は、大きくしたなぞりが拾えなければ、囲みの縁で切り落とさない（B-746）"""
        from tests.test_small_eyes_traced_closer import EYES, SIZE, face
        boxes = trace_lines.closer_boxes(EYES, SIZE)
        x0, y0, x1, y1 = boxes[1]   # 高い方の目
        roof = y1 - 2 * trace_lines.CLOSER_EYE[2] * (x1 - x0) / (2 * trace_lines.CLOSER_EYE[0])
        x = x0 + 0.3 * (x1 - x0)
        lines, _ = trace_lines.closer(face(), [[(x, y0 - 40), (x, roof - 2)]], 1, boxes)
        low = max(q[1] for p in lines for q in p if abs(q[0] - x) < 0.5 and q[1] < roof)
        self.assertGreater(low, roof - 4)


class RoomBesideTheOutlineTest(unittest.TestCase):
    def test_a_narrow_stripe_under_the_outline_stays_white(self):
        """肩に沿う襟の白い線のように、太い外の輪郭のすぐ脇を中の線が並ぶ所で、間が黒く埋まらない（B-747）"""
        from atelier.ai import scene_strokes
        outer = {"points": [(float(x), 100.0, 1.0) for x in range(50, 351, 2)], "width": 9.0}
        inner = {"points": [(float(x), 107.0, 1.0) for x in range(100, 201, 2)], "width": 3.0}
        scene_strokes._fit_room([(outer, False)], [inner])
        wide = {x: 9.0 * p for x, _, p in outer["points"]}
        self.assertLessEqual(wide[150.0], 4.5)
        self.assertAlmostEqual(wide[300.0], 9.0)


class CastShadowInTheRoomTest(unittest.TestCase):
    """床に落ちた影や木漏れ日の淡い縁を、物の形のように濃く引かない（B-790）"""

    def picture(self, floor):
        image = Image.new("RGB", (832, 832), (222, 212, 200))
        pen = ImageDraw.Draw(image)
        pen.rectangle([0, 600, 500, 832], fill=floor)
        for x in (200, 300, 640):
            pen.line([(x, 100), (x, 780)], fill=(40, 30, 40), width=4)
        image = image.filter(ImageFilter.GaussianBlur(1.0))
        parts = np.zeros((832, 832), np.uint8)
        parts[:, 600:] = 12
        key = part_labels._key(image)
        part_labels._SEG[key] = Image.fromarray(parts)
        self.addCleanup(part_labels._SEG.pop, key, None)
        return image

    posts = [[(x, 110), (x, 770)] for x in (200, 300, 640)]

    def test_the_edge_of_a_cast_shadow_goes_and_a_board_stays(self):
        loose, held = [(20, 600), (150, 600)], [(203, 600), (297, 600)]
        self.assertEqual(focus_lines.sharp(self.picture((210, 200, 188)), self.posts + [loose, held], 3)[0], self.posts + [held])
        self.assertEqual(focus_lines.sharp(self.picture((120, 110, 100)), self.posts + [loose], 3)[0], self.posts + [loose])

    def test_a_picture_that_is_pale_all_over_keeps_its_lines(self):
        image = self.picture((210, 200, 188))
        lines = [[(20, 600), (150, 600)], [(320, 600), (480, 600)]]
        self.assertEqual(focus_lines.sharp(image, lines, 2)[0], lines)

    def test_a_soft_pool_of_light_is_not_followed(self):
        """日だまりの丸いぼけた縁は、つながって長くなっても残さない。まっすぐ渡るぼけた縁は残す"""
        image = Image.new("RGB", (832, 832), (120, 110, 90))
        pen = ImageDraw.Draw(image)
        pen.ellipse([100, 100, 400, 400], fill=(230, 200, 120))
        pen.rectangle([0, 600, 832, 832], fill=(230, 200, 120))
        image = image.filter(ImageFilter.GaussianBlur(5))
        pen = ImageDraw.Draw(image)
        posts = [[(x, 450), (x, 580)] for x in (500, 600, 700)]
        for a, b in posts:
            pen.line([a, b], fill=(20, 20, 30), width=4)
        t = np.linspace(0, np.pi, 60)
        pool = [(250 + 150 * float(np.cos(v)), 250 + 150 * float(np.sin(v))) for v in t]
        hedge = [(40.0, 600.0), (420.0, 600.0)]
        self.assertEqual(focus_lines.sharp(image, posts + [pool, hedge], 3)[0], posts + [hedge])


class PartsStayInTheirPlaceTest(unittest.TestCase):
    """線の一部を替える処理が、替える所の外の輪郭を切らない（B-791、B-792）"""

    EYES = {"left_eye": (240.0, 200.0), "right_eye": (160.0, 200.0)}

    def test_new_bangs_do_not_cut_the_cheek_and_the_ear(self):
        cheek = [(280.0, float(y)) for y in range(100, 301, 4)]
        lock = [(200.0, float(y)) for y in range(100, 181, 4)]
        tips = [(180.0, 180.0), (200.0, 160.0), (220.0, 180.0)]
        ear = [(300.0, 200.0), (310.0, 180.0), (320.0, 200.0)]
        kept, major = trace_lines.refringe([cheek, lock], [tips, ear], 1, self.EYES, (400, 400))
        self.assertEqual(major, 1)
        self.assertEqual(reach([[q[::-1] for q in p] for p in kept], 100, 300, 280), 1.0)
        self.assertTrue(any(tuple(q) == (200.0, 160.0) for p in kept for q in p))
        self.assertFalse(any(q[0] > 290 for p in kept for q in p))
        self.assertFalse(any(abs(q[0] - 200) < 1 and q[1] < 150 for p in kept for q in p))

    def test_only_a_hole_between_two_kept_ends_is_filled(self):
        line = [(100.0, float(y)) for y in range(0, 201, 4)]
        ends = [line[:20], line[30:]]
        self.assertEqual(reach([[q[::-1] for q in p] for p in ends + trace_lines.unbroken([line], ends)], 0, 200, 100), 1.0)
        self.assertEqual(trace_lines.unbroken([line], [line[:20]]), [])
        beside = [(103.5, float(y)) for y in range(76, 125, 4)]   # 同じ縁を少し脇で引き直した線がある所へは、2 本目を足さない
        self.assertEqual(trace_lines.unbroken([line], [*ends, beside]), [])
        self.assertEqual(trace_lines.unbroken([line], ends, [(80, 60, 120, 140)]), [])
        bowed = [(100.0 + max(0.0, 3.0 - 0.1 * abs(y - 100)), float(y)) for y in range(0, 201, 4)]   # 並んで走る線が、途中で少し離れただけの所
        self.assertEqual(trace_lines.unbroken([line], [bowed]), [])

    def test_a_whole_eye_is_not_swapped_for_scraps(self):
        """まぶたと瞳が長い線で取れている目は、大きくしたなぞりの切れ端に替えない。眉が無ければ足りていない"""
        box = (100.0, 100.0, 184.0, 200.0)   # 目の間は 100
        lid = [(float(x), 170.0) for x in range(105, 180, 3)]
        scraps = [[(float(x), 172.0), (float(x) + 12, 178.0)] for x in range(105, 170, 15)]
        brow = [(float(x), 130.0) for x in range(110, 170, 3)]
        lock = [(140.0, float(y)) for y in range(102, 145, 3)]
        self.assertTrue(trace_lines._enough([lid], scraps + [lock], box, 100.0))
        self.assertFalse(trace_lines._enough([lid], scraps + [brow], box, 100.0))
        self.assertFalse(trace_lines._enough(scraps, [lid], box, 100.0))


class LightOnClothTest(unittest.TestCase):
    def test_an_arc_round_a_highlight_is_not_closed_into_a_ring(self):
        """布の丸い照りを回り込む線だけを見分ける。暗い穴を回る線と、ゆるい弧は、延ばしてよい（B-795）"""
        t = np.linspace(0.3, 2 * np.pi - 0.9, 60)
        arc = [(100 + 30 * float(np.cos(v)), 100 + 30 * float(np.sin(v))) for v in t]
        for light, want in (((245, 125, 110), True), ((110, 15, 15), False)):
            image = Image.new("RGB", (200, 200), (205, 45, 40))
            ImageDraw.Draw(image).ellipse([70, 70, 130, 130], fill=light)
            image = image.filter(ImageFilter.GaussianBlur(1))
            self.assertIs(trace_lines._rounds_light(image, arc), want)
            self.assertFalse(trace_lines._rounds_light(image, arc[:20]))


class CheekBesideTheEyeTest(unittest.TestCase):
    def test_the_outline_beside_the_eye_is_not_cut(self):
        """目の囲みの角に掛かるだけで、目の線に触れずに脇を通る輪郭は切らない。目の上を通る線は切ったまま（B-794）"""
        from atelier.ai import scene_strokes
        eye = {"iris": (100.0, 100.0, 12.0, 16.0), "upper": [(80.0, 95.0), (100.0, 82.0), (118.0, 92.0)],
               "lower": [(82.0, 110.0), (116.0, 112.0)], "width": 40.0}
        cheek, lock = ([(x, float(y)) for y in range(40, 161, 2)] for x in (126.0, 110.0))
        cut = [[q for q in p if keep(q[1])] for p in (cheek, lock) for keep in (lambda y: y < 78, lambda y: y > 118)]
        got = scene_strokes._beside_eyes([cheek, lock], cut, [eye])
        self.assertEqual(len(got), 1)
        self.assertEqual({q[0] for q in got[0]}, {126.0})
        # 目の近くだけの短い線ではなく、両側の線と 1 本に戻る
        lines, major = scene_strokes._rejoin(cut, 1, got)
        self.assertEqual((len(lines), major), (3, 1))
        self.assertEqual((min(q[1] for q in lines[0]), max(q[1] for q in lines[0])), (40.0, 160.0))
        self.assertEqual({q[0] for q in lines[0]}, {126.0})


class PupilTest(unittest.TestCase):
    def test_the_measure_that_sees_the_pupils_is_used(self):
        """顔の点で瞳孔が測れず、体の点で同じ瞳の瞳孔が測れたら、そちらを使う。違う所の瞳なら使わない（B-793）"""
        from atelier.ai import phases
        blank = [{"iris": (x, 100.0, 18.0, 24.0), "sparks": []} for x in (100.0, 200.0)]
        seen = [dict(e, pupil_ring=(1, 2, 3, 4)) for e in blank]
        off = [dict(e, iris=(e["iris"][0] + 20, *e["iris"][1:])) for e in seen]
        self.assertIs(phases._with_pupils(blank, lambda: seen), seen)
        self.assertIs(phases._with_pupils(blank, lambda: off), blank)
        self.assertIs(phases._with_pupils(blank, lambda: None), blank)
        self.assertIs(phases._with_pupils(seen, lambda: self.fail("測り直さない")), seen)
        small = [{"iris": e["iris"]} for e in blank]
        self.assertIs(phases._with_pupils(small, lambda: self.fail("測り直さない")), small)
        filled = [dict(e, shade=[[(1, 1), (2, 1), (2, 2)]]) for e in blank]
        self.assertIs(phases._with_pupils(filled, lambda: self.fail("測り直さない")), filled)
        self.assertIsNone(phases._with_pupils(None, lambda: self.fail("測り直さない")))


if __name__ == "__main__":
    unittest.main()
