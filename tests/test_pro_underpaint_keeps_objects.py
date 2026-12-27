"""下塗りの手本（pro_layers.layer_target の「塗り」）が、別々の物を 1 つの色につぶさないことを確かめる試験（B-514）。

面は隣どうしの平均の色でまとめるので、境目のぼけと線の切れ目を伝って、顔とマフラー、背景の木と壁が 1 つの面になっていた。
つぶれた物は影の工程が細い筆で描き直し、下塗りだけの見え方では、赤いマフラーが肌色、手が背景の色になった。
清書の線を面の境目にし、まとめたあとに色の離れた塊を分ける（線で分かれた同じ物が 1 色のままなのは tests/test_shade_layers が見る）。
影の工程は大きな調子で置き、細かい合わせは明暗が受け持つので、影の運びは細かく合わせるときより少ない。"""
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

W, H = 240, 320
WALL, SKIN, SHADED, PINK, RED, TREE = (232, 218, 225), (252, 226, 210), (230, 203, 188), (238, 160, 160), (206, 20, 32), (70, 84, 104)


def scene():
    """(工程の絵, 清書)。顔（光の側と影の側）の下に、桃色から赤へ変わるマフラーが続き、線は 1 か所で切れている。左に線の無い木"""
    im = Image.new("RGB", (W, H), WALL)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 40, 40, 200), fill=TREE)
    d.ellipse((80, 50, 180, 170), fill=SKIN)
    d.pieslice((80, 50, 180, 170), -60, 60, fill=SHADED)
    ramp = [(150, (247, 200, 184)), (165, (244, 176, 168)), (180, PINK), (200, (226, 90, 96)), (220, RED), (250, RED)]
    for y in range(150, 251):   # 桃色から赤へ、なだらかに変わる布
        (y0, a), (y1, b) = next((u, v) for u, v in zip(ramp, ramp[1:]) if u[0] <= y <= v[0])
        t = (y - y0) / (y1 - y0)
        d.line((70, y, 190, y), fill=tuple(round(p + (q - p) * t) for p, q in zip(a, b)))
    im = im.filter(ImageFilter.GaussianBlur(4))   # 境目のぼけ（移り目を伝って面がつながる）
    ink = Image.new("RGB", (W, H), "white")
    p = ImageDraw.Draw(ink)
    p.arc((80, 50, 180, 170), 150, 390, fill=(20, 20, 20), width=3)
    p.rectangle((70, 150, 190, 250), outline=(20, 20, 20), width=3)
    p.line((120, 150, 126, 150), fill="white", width=5)   # 線の切れ目
    return im, ink


class UnderpaintKeepsObjectsTest(unittest.TestCase):
    def test_each_object_keeps_its_own_color(self):
        from atelier.paint import pro_layers as pro
        im, ink = scene()
        got = np.asarray(pro.layer_target("塗り", im, ink), np.int16)
        for name, (x, y), want in (("顔", (110, 100), SKIN), ("赤い所", (130, 236), RED), ("木", (15, 120), TREE), ("壁", (215, 280), WALL)):
            off = int(np.abs(got[y, x] - np.array(want)).max())
            self.assertLessEqual(off, 32, f"{name}の下塗りの色 {tuple(got[y, x])} が、物の色 {want} と違う")

    def test_skin_next_to_a_wall_of_the_same_hue(self):
        """色相が壁と同じで明るさだけ違う足が、線の切れ目を伝って壁の色に塗られない（B-541）"""
        from atelier.paint import pro_layers as pro
        wall, skin = (196, 141, 119), (238, 178, 152)
        im = Image.new("RGB", (W, H), wall)
        d = ImageDraw.Draw(im)
        for y in (0, H - 20):   # 四隅の色は紙とみるので、壁とは別の色にする
            d.rectangle((0, y, W, y + 20), fill=(70, 84, 104))
        d.rectangle((70, 60, 130, H - 20), fill=skin)
        im = im.filter(ImageFilter.GaussianBlur(2))
        ink = Image.new("RGB", (W, H), "white")
        p = ImageDraw.Draw(ink)
        p.line((70, 60, 130, 60), fill=(20, 20, 20), width=3)
        for x in (70, 130):
            p.line((x, 60, x, 319), fill=(20, 20, 20), width=3)
            p.line((x, 200, x, 270), fill="white", width=5)
        got = np.asarray(pro.layer_target("塗り", im, ink), np.int16)
        for name, (x, y), want in (("足", (100, 150), skin), ("壁", (30, 150), wall)):
            off = int(np.abs(got[y, x] - np.array(want)).max())
            self.assertLessEqual(off, 16, f"{name}の下塗りの色 {tuple(got[y, x])} が、物の色 {want} と違う")

    def test_pleats_sock_and_mouth_keep_their_own_color(self):
        """暗い折り目で上着にじかに続くスカートのひだ、灰の壁の前の紺の靴下、壁と同じ色相の顔の中の口が、隣の面の色に塗られない。
        なだらかに暗くなる壁は、段のある別の面に割れない（B-551）"""
        from atelier.paint import pro_layers as pro
        coat, pleat, sock, mouth, face = (62, 68, 106), (112, 110, 143), (26, 36, 59), (240, 150, 135), (249, 238, 220)
        w, h = 480, 640
        a = np.zeros((h, w, 3), np.float32)
        a[:] = (216, 196, 190)
        a[400:] = (118, 108, 119)
        a[:, 400:] -= np.linspace(0, 14, 80)[None, :, None]   # 右へなだらかに暗くなる壁
        im = Image.fromarray(a.astype(np.uint8))
        d = ImageDraw.Draw(im)
        for y in (0, h - 32):   # 四隅の色は紙とみるので、壁とは別の色にする
            d.rectangle((0, y, w, y + 32), fill=(70, 84, 60))
        d.rectangle((120, 180, 320, 380), fill=coat)
        for x in (130, 178, 226, 274):   # ひだの間は、上着と同じ暗さの折り目
            d.rectangle((x, 300, x + 38, 379), fill=pleat)
        d.rectangle((200, 381, 250, 430), fill=face)
        d.rectangle((200, 431, 250, h - 32), fill=sock)
        d.ellipse((170, 70, 270, 170), fill=face)
        d.ellipse((200, 130, 240, 152), fill=mouth)
        im = im.filter(ImageFilter.GaussianBlur(1.2))
        ink = Image.new("RGB", (w, h), "white")
        p = ImageDraw.Draw(ink)
        p.arc((170, 70, 270, 170), 20, 300, fill=(20, 20, 20), width=3)   # 線の切れ目で、顔が壁に続く
        p.arc((200, 130, 240, 152), 0, 200, fill=(20, 20, 20), width=2)
        p.line((200, 430, 200, 600), fill=(20, 20, 20), width=3)
        got = np.asarray(pro.layer_target("塗り", im, ink), np.int16)
        for name, (x, y), want in (("上着", (220, 240), coat), ("ひだ 1", (149, 340), pleat), ("ひだ 2", (197, 340), pleat),
                                   ("ひだ 3", (245, 340), pleat), ("ひだ 4", (293, 340), pleat), ("靴下", (225, 520), sock),
                                   ("顔", (190, 110), face), ("口", (220, 141), mouth), ("壁", (60, 200), (216, 196, 190))):
            off = int(np.abs(got[y, x] - np.array(want)).max())
            self.assertLessEqual(off, 16, f"{name}の下塗りの色 {tuple(got[y, x])} が、物の色 {want} と違う")
        steps = np.abs(np.diff(got[200, 340:], axis=0)).max(axis=1)
        self.assertLessEqual(int(steps.max()), 8, "なだらかな壁が、段のある面に割れた")

    def test_gray_cloth_beside_a_red_belt_is_not_its_shine(self):
        """赤い帯の隣の小さな灰の布は、ほかの物とも接するので帯の光ではない。帯の中の光は、今まで通り帯の色にまとめる（B-551）"""
        from atelier.ai import light_steps
        belt, cloth, dark, shine = (222, 80, 80), (192, 188, 189), (45, 34, 42), (240, 180, 180)
        im = Image.new("RGB", (400, 400), dark)
        d = ImageDraw.Draw(im)
        for y in (0, 368):   # 四隅の色は紙とみるので、物とは別の色にする
            d.rectangle((0, y, 399, y + 31), fill=(70, 84, 160))
        d.rectangle((0, 300, 399, 340), fill=belt)
        d.rectangle((180, 270, 220, 299), fill=cloth)
        d.rectangle((60, 315, 90, 322), fill=shine)
        ink = np.zeros((400, 400), bool)
        ink[10, 10:14] = True
        got = np.asarray(light_steps.base_colors(im, ink=ink)).astype(int)
        self.assertLessEqual(int(np.abs(got[285, 200] - cloth).max()), 8, f"灰の布が {tuple(got[285, 200])} になった")
        self.assertLessEqual(int(np.abs(got[320, 200] - belt).max()), 12, f"赤い帯が {tuple(got[320, 200])} になった")
        self.assertLessEqual(int(np.abs(got[318, 75] - belt).max()), 12, f"帯の光が {tuple(got[318, 75])} のまま残った")

    def test_a_pale_face_is_not_a_shine_on_the_scarf(self):
        """赤い面とまとまった、明るく淡い塊のうち、分けないのは小さな光だけ。顔の大きさの塊は、その色に分ける（B-541）"""
        from atelier.ai import light_steps
        red, pale = (200, 60, 66), (240, 200, 188)
        im = Image.new("RGB", (200, 200), red)
        d = ImageDraw.Draw(im)
        d.ellipse((60, 60, 140, 140), fill=pale)
        d.ellipse((10, 10, 20, 20), fill=pale)
        ink = np.zeros((200, 200), bool)
        ink[190, 100:104] = True
        got = np.asarray(light_steps.base_colors(im, ink=ink))
        self.assertLessEqual(int(np.abs(got[100, 100].astype(int) - pale).max()), 4, "顔の大きさの塊が、赤いまま残った")
        self.assertLessEqual(int(np.abs(got[15, 15].astype(int) - red).max()), 4, "小さな光を、別の物として分けた")


class DarkHairTest(unittest.TestCase):
    def test_shine_does_not_spread_over_black_hair_and_lines_still_go(self):
        """黒い髪の光の筋の間の細い髪は線ではないので、光の色で埋めない。肌の上の線は、今まで通り面の色で埋める"""
        from atelier.paint.pro_layers import without_lines
        hair, shine, skin = (45, 32, 48), (146, 100, 104), (240, 200, 184)
        im = Image.new("RGB", (160, 240), skin)
        d = ImageDraw.Draw(im)
        d.rectangle((20, 20, 139, 119), fill=hair)
        for x in (60, 65, 70):   # 2 画素の光の筋と、間の 3 画素の髪
            d.rectangle((x, 40, x + 1, 100), fill=shine)
        d.line((30, 180, 130, 180), fill=hair, width=2)
        got = without_lines(np.asarray(im)).astype(int)
        self.assertEqual(int((np.abs(got[45:96, 62:65] - hair).max(axis=2) > 8).sum()), 0, "光の筋の間の髪が、光の色になった")
        self.assertLessEqual(int(np.abs(got[176:185, 40:120] - skin).max()), 8, "肌の上の線が残った")

    def test_red_strap_on_black_fur_is_not_taken_for_a_shine(self):
        """黒い毛の上の赤い肩ひもは、明るさがほとんど同じでも別の物。毛の光の筋とみて、黒く塗らない（B-840）。灰色の光の筋は、今まで通り毛の面にまとめる"""
        from atelier.ai.flat_shapes import flat_shapes
        fur, strap, shine = (13, 10, 10), (46, 13, 13), (60, 54, 56)
        for streak, kept in ((strap, True), (shine, False)):
            im = Image.new("RGB", (800, 400), fur)
            ImageDraw.Draw(im).rectangle((400, 150, 404, 190), fill=streak)
            out, _ = flat_shapes(np.asarray(im), np.zeros((400, 800), bool))
            off = int(np.abs(out[170, 402].astype(int) - streak).max())
            (self.assertLessEqual if kept else self.assertGreater)(off, 8, f"{streak} が {out[170, 402].tolist()} になった")


class BroadShadowTest(unittest.TestCase):
    def _run(self, broad):
        from atelier.paint.replay_job import ReplayJob
        x = np.linspace(0, 1, 256)[None, :, None]
        y = np.linspace(0, 1, 256)[:, None, None]
        base = np.full((256, 256, 3), 220.0)
        goal = base * (0.55 + 0.4 * (0.6 * x + 0.4 * y))
        below = Image.fromarray(base.astype(np.uint8))
        target = Image.fromarray(np.round(goal).astype(np.uint8))
        job = ReplayJob(below, target, np.zeros((256, 256, 4), np.uint8), below=below, tool="brush", light=True, broad=broad)
        job.begin()
        end = time.time() + 120
        while not job._planned and time.time() < end:
            time.sleep(0.02)
        self.assertTrue(job._planned, "塗る順を作り終えない")
        n = len(job._events)
        while not job.done:
            job.advance(8)
        lay = np.asarray(job._layer, np.float32).reshape(256, 256, 4)
        a = lay[..., 3:] / 255.0
        seen = np.asarray(below, np.float32) * (1 - a) + lay[..., :3] * a
        return n, float(np.abs(seen - np.asarray(target, np.float32)).max())

    def test_broad_shadow_moves_less_and_stays_near_the_target(self):
        from atelier.paint.human_paint import FINISH, MISS
        fine, _off = self._run(False)
        broad, off = self._run(True)
        self.assertLess(broad, fine * 0.8, f"影の筆の運びが減っていない（{fine} から {broad}）")
        self.assertLessEqual(off, MISS, f"影が手本から {off:.1f} 外れた（FINISH {FINISH}）")


if __name__ == "__main__":
    unittest.main()
