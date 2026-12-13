"""ラフ画は鉛筆のスケッチとして、何を描いた絵か一目で分かる線で描くこと（rough_strokes.pencil_plan）。

0.1.27x の鉛筆画のラフ画は、手本の暗さの段ごとの斜線（調子）を背景にも引き、背景の暗い絵（雪女）では余白の 67% を
斜線で埋め、筆圧 1.0 の重ねた斜線がペンで塗りつぶしたように見えた。0.1.292 で斜線と細部を全部外すと、外形だけの
スカスカな線になり、顔の中も無く、絵として読めなかった。そのあと 6 段の斜線で塗り込んだ版は、明暗の境目まで線にして
物の線が光の所で途切れ、ラフ画として描き込みすぎた。
ここでは、余白を斜線で埋めないこと、明暗は影の面に軽く色を付ける程度にすること（筆圧と濃さの上限）、
主役の外形が明るい所でも途切れないこと、顔の中と頭・胴・脚の高さのどこにも中の線があること、形の線に軽い探りの線を
重ねることを確かめる。線の本数は目標にしないので、本数の上限は見ない。
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402

# 絵と、その絵の顔の枠（元の大きさの画素。手本を見て決めた）
PICTURES = [(ROOT / "tests/fixtures/yukionna.png", (215, 70, 290, 135)),
            (ROOT / "tests/fixtures/people/base-female.png", (108, 30, 145, 78)),
            (ROOT / "tests/fixtures/people/anime-ideal-female.png", (185, 65, 235, 120))]
OUTSIDE_INK_MOST = 0.03   # 主役の外（余白）で墨の乗る画素の割合の上限。斜線で埋めた版は雪女で 0.67、今の版は 0.001 未満
TONE_PRESSURE_MOST = 0.35  # 斜線の筆圧の上限（軽く色を付ける程度）。ペンで塗ったように見えた版は 1.0、6 段で塗り込んだ版は 0.65
PRESSURE_MOST = 0.8       # どの線も、この筆圧より強く押さない（鉛筆。前の鉛筆画の版は 1.0）
TONE_DARK_MOST = 6.0      # 主役の画素での調子の暗さの平均（0〜255）の上限。6 段で塗り込んだ版は 13.5〜26.2、今の版は 1.0〜2.5
TONE_COVER_MOST = 0.15    # 主役の画素のうち調子の乗る割合の上限。塗り込んだ版は 0.28〜0.45、今の版は 0.03〜0.07
TONE_ON_SHADE_LEAST = 20.0   # 調子の乗る所の手本の灰色が、主役の平均よりこれだけ暗い（影の面にだけ乗る）。今の版は 86〜97
FACE_INK_LEAST = 0.02     # 顔の枠の中で、細部の線の墨が乗る画素の割合の下限（外形だけの版は 0）
PART_LINE_LEAST = 3       # 主役を高さで 3 つ（頭・胴・脚）に分けたとき、それぞれに通る中の線（外形でない線）の本数の下限
BRIGHT_RIM_LEAST = 0.8    # 主役の外形のうち手本の境目の上にある所で、明るい側（上の 1/3）を形の線が覆う割合の下限。
                          # 0.1.292 は 0.89〜1.0、今の版は 0.83〜1.0
RIM_GAP_MOST = 0.08       # 外形の上で、形の線が覆わない所の一番長い続き（絵の長い辺の倍）の上限。0.1.292 は 0〜0.052、今の版は 0.042〜0.063

def subject_full(raw):
    """主役の塊（rough_strokes.subject_mask）を元の大きさにした物"""
    from skimage import color
    edges, _k = rough_strokes.outline_edges(raw)
    small, _ = rough_strokes._work_image(raw)
    sub = rough_strokes.subject_mask(color.rgb2lab(np.asarray(small, np.float32) / 255.0), edges)
    return np.asarray(Image.fromarray(sub.astype(np.uint8) * 255).resize(raw.size, Image.NEAREST)) > 0


def figure_full(raw):
    """主役の塊の内で、背景の色から離れた画素（人物と物そのもの）。元の大きさ"""
    from skimage import color
    small, _ = rough_strokes._work_image(raw)
    off = rough_strokes.background_off(color.rgb2lab(np.asarray(small, np.float32) / 255.0)) > rough_strokes.BG_DIFF
    off = np.asarray(Image.fromarray(off.astype(np.uint8) * 255).resize(raw.size, Image.NEAREST)) > 0
    return off & subject_full(raw)


def outside_share(raw, pic):
    """主役の塊を長い辺の 3% 太らせた外で、墨の乗った画素の割合"""
    from scipy import ndimage
    near = ndimage.binary_dilation(subject_full(raw), iterations=max(2, round(0.03 * max(raw.size))))
    ink = np.asarray(pic.convert("L")) < 240
    return float((ink & ~near).sum() / max(1, (~near).sum()))


class RoughQuickPencilTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got = []
        for path, face in PICTURES:
            raw = Image.open(path).convert("RGB")
            strokes, info = rough_strokes.pencil_plan(raw)
            cls.got.append((path.name, raw, strokes, info, stroke_render.render(strokes, raw.size), face))

    def test_every_line_is_the_pencil(self):
        for name, _raw, strokes, _info, _pic, _face in self.got:
            self.assertTrue(strokes, name)
            self.assertEqual({s["tool"] for s in strokes}, {"pencil"}, name)

    def test_margin_is_not_filled_with_hatching(self):
        for name, raw, _strokes, _info, pic, _face in self.got:
            share = outside_share(raw, pic)
            self.assertLess(share, OUTSIDE_INK_MOST, (name, round(share, 4)))

    def test_hatching_stays_on_the_subject(self):
        """斜線の調子は主役の塊の内だけに引く（余白には 1 画素も乗せない）"""
        for name, raw, strokes, _info, _pic, _face in self.got:
            tone = [s for s in strokes if s["what"] == "調子"]
            self.assertTrue(tone, name)
            ink = np.asarray(stroke_render.render(tone, raw.size).convert("L")) < 240
            from scipy import ndimage
            near = ndimage.binary_dilation(subject_full(raw), iterations=max(2, round(0.01 * max(raw.size))))
            self.assertEqual(int((ink & ~near).sum()), 0, name)

    def test_pencil_is_not_pressed_like_a_pen(self):
        for name, _raw, strokes, _info, _pic, _face in self.got:
            tone_high = max(p[2] for s in strokes if s["what"] == "調子" for p in s["points"])
            self.assertLessEqual(tone_high, TONE_PRESSURE_MOST, name)
            high = max(p[2] for s in strokes for p in s["points"])
            self.assertLessEqual(high, PRESSURE_MOST, name)

    def test_light_and_dark_are_only_a_light_touch_on_the_shade(self):
        """明暗は影の面に鉛筆で軽く色を付ける程度（濃く塗り込まない）。ハイライトは描かずに紙の白を残す"""
        for name, raw, strokes, _info, _pic, _face in self.got:
            tone = [s for s in strokes if s["what"] == "調子"]
            fig = figure_full(raw)
            tp = np.asarray(stroke_render.render(tone, raw.size).convert("L"), float)
            dark = float((255 - tp)[fig].mean())
            cover = float((tp < 240)[fig].mean())
            self.assertLess(dark, TONE_DARK_MOST, (name, round(dark, 2)))
            self.assertLess(cover, TONE_COVER_MOST, (name, round(cover, 3)))
            g = np.asarray(raw.convert("L"), float)
            on = (tp < 240) & fig
            self.assertTrue(on.any(), name)
            self.assertGreater(float(g[fig].mean() - g[on].mean()), TONE_ON_SHADE_LEAST, name)

    def test_outline_does_not_break_in_the_light(self):
        """主役の外形は、光の当たる明るい所でも途切れない（明暗の境目を線にすると、物の線が光の所で途切れた）"""
        from scipy import ndimage
        from skimage import measure
        for name, raw, strokes, _info, _pic, _face in self.got:
            sub = subject_full(raw)
            L0 = max(raw.size)
            lines = [s for s in strokes if s["what"] in ("輪郭", "探り")]
            ink = np.asarray(stroke_render.render(lines, raw.size).convert("L")) < 235
            near = ndimage.binary_dilation(ink, iterations=max(2, round(0.008 * L0)))
            edges, _k = rough_strokes.outline_edges(raw)
            ef = np.asarray(Image.fromarray(edges.astype(np.uint8) * 255).resize(raw.size, Image.NEAREST)) > 0
            ef = ndimage.binary_dilation(ef, iterations=max(2, round(0.006 * L0)))
            ring = max(measure.find_contours(np.pad(sub, 1).astype(float), 0.5), key=len)
            pts = np.clip(np.round(ring - 1).astype(int), 0, [raw.size[1] - 1, raw.size[0] - 1])
            pts = pts[ef[pts[:, 0], pts[:, 1]]]   # 手本の境目の上にある外形（主役の塊を閉じて埋めた作り物の縁は見ない）
            gray = np.asarray(raw.convert("L"), float)
            inner = ndimage.uniform_filter(np.where(sub, gray, 0), 7) / np.maximum(ndimage.uniform_filter(sub.astype(float), 7), 1e-3)
            bright = inner[pts[:, 0], pts[:, 1]] >= np.quantile(inner[pts[:, 0], pts[:, 1]], 2 / 3)
            covered = near[pts[:, 0], pts[:, 1]]
            self.assertGreater(float(covered[bright].mean()), BRIGHT_RIM_LEAST, name)
            step = np.minimum(np.append(np.hypot(*np.diff(pts, axis=0).T), 0), 3.0)
            run = worst = 0.0
            for c, d in zip(np.concatenate([covered, covered]), np.concatenate([step, step])):
                run = 0.0 if c else run + d
                worst = max(worst, run)
            self.assertLess(worst / L0, RIM_GAP_MOST, (name, round(worst / L0, 3)))

    def test_face_has_lines_inside(self):
        """顔の中（目・鼻・口・前髪）に線がある。外形だけの版は顔の枠の中が空だった"""
        for name, raw, strokes, _info, _pic, face in self.got:
            inner = [s for s in strokes if s["what"] in ("細部", "調子")]
            ink = np.asarray(stroke_render.render(inner, raw.size).convert("L").crop(face)) < 240
            self.assertGreater(float(ink.mean()), FACE_INK_LEAST, (name, round(float(ink.mean()), 4)))

    def test_eyes_nose_mouth_are_drawn_where_they_are(self):
        """目が測れる絵（アニメ調の手本）には、目・眉・鼻・口の軽い線を置き、上から目・鼻・口の順で、口は顎の線より上にある。
        前は顔の中が前髪と輪郭の線だけで、顔の向きが読めなかった。口を両目の間の距離の 1.0 倍の下に置いた版は、顎の線に乗った"""
        from atelier.ai import eye_strokes
        name, raw, strokes = [g[:3] for g in self.got if g[0].endswith("anime-ideal-female.png")][0]
        eyes = eye_strokes.find(raw)
        self.assertIsNotNone(eyes, name)
        marks = rough_strokes._face_marks(raw, 2.0)
        self.assertEqual(len(marks), 10)   # 片目ずつ上まぶた・下まぶた・瞳・眉、鼻、口
        self.assertTrue(all(m["what"] == "細部" and m["tool"] == "pencil" for m in marks))
        mid = lambda m: float(np.mean([p[1] for p in m["points"]]))   # noqa: E731
        eye_y = float(np.mean([e["iris"][1] for e in eyes]))
        cx = int(np.mean([e["iris"][0] for e in eyes]))
        gray = np.asarray(raw.convert("L"), np.float32)
        chin = next(y for y in range(int(eye_y) + 5, raw.height) if gray[y, cx - 6:cx + 6].min() < 100)
        nose, mouth = mid(marks[-2]), mid(marks[-1])
        self.assertLess(eye_y, nose, name)
        self.assertLess(nose, mouth, name)
        self.assertLess(mouth, chin - 2, (name, mouth, chin))

    def test_every_part_is_drawn_inside(self):
        """頭・胴・脚の高さ（主役の高さを 3 つに分けた帯）のどれにも、中の線（外形でない、部位の境・服・しわの線）がある"""
        from scipy import ndimage
        for name, raw, strokes, _info, _pic, _face in self.got:
            sub = subject_full(raw)
            depth = ndimage.distance_transform_edt(sub)
            ys = np.nonzero(sub.any(axis=1))[0]
            top, bottom = int(ys[0]), int(ys[-1])
            bands = [0, 0, 0]
            for s in strokes:
                if s["what"] not in ("細部", "輪郭"):
                    continue
                d = [depth[min(raw.size[1] - 1, int(p[1])), min(raw.size[0] - 1, int(p[0]))] for p in s["points"]]
                if float(np.median(d)) < 0.01 * max(raw.size):
                    continue   # 外形の上の線は中の線に数えない
                y = float(np.mean([p[1] for p in s["points"]]))
                i = min(2, max(0, int(3 * (y - top) / max(1, bottom - top))))
                bands[i] += 1
            self.assertGreaterEqual(min(bands), PART_LINE_LEAST, (name, bands))

    def test_outlines_are_sketched_with_light_overlapping_lines(self):
        """形の線は 1 本の固い線にせず、形の線と同じ数の軽い探りの線を重ねる"""
        for name, _raw, strokes, info, _pic, _face in self.got:
            self.assertGreaterEqual(info["stages"]["探り"], 0.8 * info["stages"]["形"], name)
            light = max(p[2] for s in strokes if s["what"] == "探り" for p in s["points"])
            form = max(p[2] for s in strokes if s["what"] == "輪郭" for p in s["points"])
            self.assertLess(light, form, name)



class RoughHasNoEraserTest(unittest.TestCase):
    """ラフ画を窓で描く道具は消しゴムを使わない（描き重ねるだけ。ハイライトも消して作らない）"""

    def test_rough_job_draws_without_the_eraser(self):
        from atelier.paint.tool_player import ToolJob
        sample = Image.new("RGB", (64, 64), "white")
        from PIL import ImageDraw
        ImageDraw.Draw(sample).line([(10, 32), (54, 32)], fill=(60, 60, 60), width=3)
        layer = np.zeros((64, 64, 4), np.uint8)
        layer[10:14, 10:54] = (60, 60, 60, 255)   # 手本に無い線（はみ出し）
        with_eraser = ToolJob(sample, "line", "pencil").refine(layer, 0)   # 同じ工程がいま置いたはみ出し
        rough = ToolJob(sample, "line", "pencil", erase=False).refine(layer, 0)
        self.assertTrue([op for op in with_eraser if op.kind == "erase"])   # 試験の絵が消しゴムを呼ぶ形であること
        self.assertEqual([op for op in rough if op.kind == "erase"], [])


class OutlinePiecesJoinTest(unittest.TestCase):
    """長い外形を分けた線は、分け目で途切れない（となりの線と重なる）。前は分け目の内にある頂点だけを拾い、
    まっすぐな長い辺の途中で分けると、分け目をまたぐ辺がどの線にも入らなかった。偽の模型の絵（128×192、種 19）で、
    体の左の外形が y 77〜99 で途切れて頭の輪が閉じず、目が「体から離れている物」と数えられ、Pro の 1 枚目が
    検品を通らない途中の絵になってキャンバスに置かれなかった（tests/test_reveal_pro_only.py）"""

    def test_split_pieces_cover_the_whole_line(self):
        pts = [(42.0, 175.0), (42.0, 55.0), (44.0, 49.0), (52.0, 43.0)]   # まっすぐな長い辺（120 画素）に短い辺が続く
        parts = rough_strokes._split(pts, 57.6, 3.84)
        self.assertGreater(len(parts), 1)
        self.assertEqual(tuple(parts[0][0][:2]), pts[0][:2])
        self.assertAlmostEqual(parts[-1][-1][0], pts[-1][0], places=6)
        self.assertAlmostEqual(parts[-1][-1][1], pts[-1][1], places=6)
        for a, b in zip(parts, parts[1:]):
            # となりの線の始まりは、前の線の終わりより手前（重なっている）。左の外形は上へ進むので y で比べる
            self.assertLessEqual(b[0][1], 175.0)
            self.assertGreaterEqual(b[0][1], a[-1][1] - 1e-6, (a[-1], b[0]))


if __name__ == "__main__":
    unittest.main()
