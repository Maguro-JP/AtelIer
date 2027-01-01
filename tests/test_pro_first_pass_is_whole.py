"""Pro の色の工程は、1 回目の筆だけで、その工程の受け持ちを描き切る（B-853）。

- 塗り: なだらかな色の変化に、手本に無い段や面の継ぎ目を残さない。下の紙も見せない
- 影: 広い暗がりだけを描く。細い折り目は細部が描く（濃い所だけが選ばれると、途切れた切れ端に見える）
- 細部・影・明暗・ハイライト: ここまでで完成の絵になる。仕上げは、残った違いの所だけに触れる
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

LUM = np.array([0.299, 0.587, 0.114])


def picture(h=128, w=128):
    """なだらかな壁の手前に、丸い影のある布と、細い折り目の線・粒の入った絵"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    im = np.stack([214 - 0.25 * yy, 196 - 0.2 * yy + 0.1 * xx, 180 + 0.12 * xx], 2)
    im[30:, 24:104] = (150, 62, 70)
    im -= 45 * np.clip(1 - np.hypot(xx - 80, yy - 90) / 26, 0, 1)[..., None] * (yy >= 30)[..., None]
    im[36:80, 44:45] -= 40   # 1 画素の折り目
    for y, x in ((50, 60), (58, 90), (100, 36)):
        im[y:y + 2, x:x + 2] -= 40   # 粒
    return Image.fromarray(np.clip(im, 0, 255).round().astype(np.uint8))


def coat(kind, picture_, below, prior):
    """窓と同じ手本と塗り方で、1 回目の筆だけで塗った見え方と、手本"""
    from atelier.paint import pro_layers as pro
    from atelier.paint.patch_job import PatchJob
    size = below.size
    job = PatchJob(below, lambda: pro.layer_target(kind, picture_, below, prior=prior), np.zeros((size[1], size[0], 4), np.uint8), pro.WAYS[kind])
    job.AHEAD_MAX = 10 ** 9
    job._layer = job.existing.copy()
    job._placed = np.zeros(size[::-1], bool)
    job._plan()
    if job._error:
        raise job._error
    for e in job._events:
        if e[0] == "move":
            job._take_color(e[4])
            job._put(e[2])
    from atelier.paint import coats
    return coats.seen(np.asarray(below), job._layer), np.asarray(job.after, np.float32), job._layer[..., 3] > 0


class FirstPassIsWholeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atelier.ai import light_steps, scene_strokes
        cls.goal = picture()
        cls.fill = scene_strokes.flat_color(cls.goal, cls.goal.size, stop=lambda: None)[0]
        cls.pictures = {"塗り": cls.fill}
        now, ink = cls.fill, Image.new("RGB", cls.goal.size, "white")
        for kind in ("細部", "影", "明暗", "ハイライト"):
            now, _note = light_steps.from_reference(now, cls.goal, kind, ink=ink)
            cls.pictures[kind] = now
        cls.pictures["仕上げ"] = cls.goal
        from atelier.paint import pro_layers as pro
        cls.seen, cls.aim, cls.touched, below = {}, {}, {}, ink
        for kind, im in cls.pictures.items():
            got, cls.aim[kind], cls.touched[kind] = coat(kind, im, below, pro.prior_of(kind, cls.pictures))
            cls.seen[kind] = got
            below = Image.fromarray(got.round().clip(0, 255).astype(np.uint8))

    def test_every_stage_reaches_its_own_target_in_one_pass(self):
        for kind, got in self.seen.items():
            with self.subTest(kind):
                off = np.abs(got - self.aim[kind]).max(2)
                self.assertLess(off.mean(), 1.7)
                self.assertLess((off > 8).mean(), 0.01)

    def test_the_undercoat_has_no_steps_on_a_smooth_wall(self):
        """面ごとに 1 色で塗っただけの継ぎ目は、なだらかな壁で 3 以上の段になる"""
        wall = self.seen["塗り"][4:26, 4:-4]
        for axis in (0, 1):
            self.assertLess(np.abs(np.diff(wall, axis=axis)).max(), 3)

    def test_the_shade_is_a_broad_mass_and_the_fold_is_already_there(self):
        flat, detail, shade = ((self.seen[k] @ LUM) for k in ("塗り", "細部", "影"))
        drop = detail - shade
        self.assertGreater(drop[86:94, 76:84].mean(), 4)     # 広い影は、影のレイヤーが持つ（下塗りには入れない）
        self.assertGreater(flat[86:94, 76:84].mean() - (np.asarray(self.goal, float) @ LUM)[86:94, 76:84].mean(), 4)
        self.assertLess(drop[36:62, 42:47].max(), 3)         # 細い折り目と粒は描かない
        self.assertLess(drop[49:53, 59:63].max(), 3)
        fold = detail[38:60, 48] - detail[38:60, 44]         # 折り目は、影の前に、上から下まで切れ目なくある
        self.assertGreater(fold.min(), 15)

    def test_the_finish_touches_only_what_is_left(self):
        """仕上げの前にほぼ完成していて、仕上げは残った所だけに筆を置く（前は絵の 6〜8 割を塗り直した）"""
        off = np.abs(self.seen["ハイライト"] - np.asarray(self.goal, np.float32)).max(2)
        self.assertLessEqual((off > 3).mean(), 0.10)
        self.assertLessEqual((off > 8).mean(), 0.01)
        self.assertLessEqual(self.touched["仕上げ"].mean(), 0.15)
        self.assertLess((self.touched["仕上げ"] & (off < 1)).mean(), 0.02)

    def test_a_dark_area_gets_no_colored_dots_under_the_shade(self):
        """黒に近い所の影の膜を逆に解いても、下塗りと細部に、面にも完成の絵にも無い色を置かない"""
        from atelier.paint import undercoat
        yy, xx = np.mgrid[0:96, 0:96].astype(np.float32)
        im = np.full((96, 96, 3), (200, 190, 170), np.float32)
        im[12:84, 12:84] = (60, 40, 30)
        dark = np.clip(1.4 - np.hypot(xx - 48, yy - 48) / 20, 0, 1)[..., None]
        im = im * (1 - dark) + np.array((4, 1, 0)) * dark
        got = undercoat.stages(Image.fromarray(im.round().astype(np.uint8)))[0]
        for kind in ("下塗り", "細部"):
            with self.subTest(kind):
                self.assertLess(np.asarray(got[kind], int)[20:76, 20:76].max(), 67)   # 止めないと 72（面の色は 60 まで）


if __name__ == "__main__":
    unittest.main()
