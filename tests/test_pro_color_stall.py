"""Pro の色の工程（replay_job.ReplayJob）で、筆が動かずに画面が変わらない間を縮めたことを止める試験（B-374）。

利用者の報告（2026-12-19）: 描く様子が「止まりすぎ」「長すぎ」。窓の経路（ToolQueue → ToolPlayer → ReplayJob）を偽の時計で
実寸（768×1152）で流すと、画面が変わらない秒の一番多い物は、色の工程で筆を上げて次のストロークへ運ぶ間（128.5 秒）だった。
上げて運ぶ道のりも筆の半径で刻んでいたので（半径 2 の筆で 1 コマ 2.5 画素）、絵の端から端へ移る間、画面が止まって見えた。
次が色の工程の始めの、塗る順を全部作り終えるまでの待ち（工程ごとに 4〜8 秒、合わせて 33.5 秒）。
- 上げて運ぶ所は筆の太さによらず、塗る速さの TRAVEL_X 倍で運ぶ（塗る所の速さ、置く画素、運びの順は前のまま）
- 塗る順を作り終える前でも、出来た運びが START_AHEAD 秒ぶん貯まったら描き始める
"""
import math
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"   # 模型が描いた実寸の人物の絵


class ProColorStallTest(unittest.TestCase):
    def test_lifted_travel_does_not_crawl_by_brush_radius(self):
        """塗りの工程を最後まで流し、筆を上げて運ぶだけのコマ（画素を置かない）の割合を数える。
        塗ったコマとの合計に対して、前（筆の半径で刻む運び）は頭から胸までの絵で 73%（7,091 コマ）、今は 44%（2,096 コマ）。塗ったコマの数はほぼ同じ（2,668 と 2,671）"""
        from atelier.paint.replay_job import ReplayJob
        with Image.open(SAMPLE) as im:
            pic = im.convert("RGB").crop((0, 0, 285, 350))
        w, h = pic.size
        job = ReplayJob(Image.new("RGB", pic.size, "white"), pic, np.zeros((h, w, 4), np.uint8), opaque=True)
        job.begin()
        end = time.time() + 300
        while not job._planned and time.time() < end:
            time.sleep(0.02)
        self.assertTrue(job._planned, "塗る順を作り終えない")
        lifted = painted = still = longest = 0
        prev_tip, prev_up = None, False
        while not job.done:
            before = int(job._placed.sum())
            job.advance(1)
            painted_now = int(job._placed.sum()) > before
            tip = job.tip
            if int(job._placed.sum()) > before:
                painted += 1
            elif tip is None or not job.touching:
                lifted += 1
            if tip is not None and prev_tip is not None and (prev_up or not job.touching):
                # 上げて運ぶ 1 回は LIFT_FRAMES コマまで（B-513）。筆の印は出ないので、画面では跳んで見えない。続けて止まらない
                still = 0 if painted_now else still + 1
                longest = max(longest, still)
            prev_tip, prev_up = tip, tip is not None and not job.touching
            self.assertLess(lifted + painted, 200000)
        share = lifted / max(1, lifted + painted)
        print(f"\n筆を上げて運ぶだけのコマ {lifted}、塗ったコマ {painted}（運ぶだけ {share:.0%}）", file=sys.stderr)
        self.assertGreater(painted, 1000, "塗ったコマが少ない（試せていない）")
        self.assertLess(share, 0.35, f"筆を上げて運ぶだけのコマが多い（画面が止まって見える）: {lifted}/{lifted + painted}")

    def test_starts_painting_before_the_whole_plan_is_made(self):
        """塗る順の運びが START_AHEAD 秒ぶん出来ていれば、全部を作り終える前（_planned が立つ前）でも塗り始める。
        足りないうちは待つ（描き始めてすぐ裏の計算に追いついて止まらないように）"""
        from atelier.paint.replay_job import ReplayJob
        size = (400, 300)
        w, h = size
        job = ReplayJob(Image.new("RGB", size, "white"), Image.new("RGB", size, (200, 40, 40)),
                        np.zeros((h, w, 4), np.uint8), opaque=True)
        job._layer = job.existing.copy()
        job._placed = np.zeros((h, w), bool)
        job._start_speed()
        color = (200, 40, 40, 255)
        per_second = job.speed * 60.0

        def stroke(y, length):
            pts = [(10.0 + k, float(y), 6.0) for k in range(0, int(length), 2)]
            return [("move", p, np.array([int(p[1]) * w + int(p[0])]), [((p[0], p[1]), (p[0], p[1]), 6.0)], color) for p in pts]

        job._events = stroke(20, min(per_second * ReplayJob.START_AHEAD * 0.3, 300))
        self.assertIsNone(job.advance(1), "運びが足りないのに描き始めた")
        self.assertFalse(job._started)
        y = 40
        while job._path_ahead(1.0 / ReplayJob.TRAVEL_X) < per_second * ReplayJob.START_AHEAD:
            job._events += [("lift",)] + stroke(y, 360)
            y = 40 + (y + 7) % 250
        self.assertFalse(job._planned)
        job.advance(1)
        self.assertTrue(job._started, "運びが貯まっても、全部を作り終えるまで塗り始めない（工程の始めに画面が止まる）")
        self.assertTrue(job._placed.any(), "描き始めたコマで画素を置いていない")

    def test_filling_line_art_looks_only_near_the_last_step(self):
        """線を除いた所を隣の色で埋める計算（pro_layers._fill_from_one_neighbour）が、1 画素進むたびに絵全体を見直さない（B-552）。
        前は 832×1216 の清書で 607 回、絵全体の紙の色を調べ直し、1 回の計算に CPU で 58 秒かかった"""
        from unittest import mock
        from atelier.paint import pro_layers as pro
        a = np.full((240, 200, 3), 250, np.uint8)
        a[:, 150:] = (200, 60, 40)          # 右は赤い面、左は紙
        todo = np.zeros((240, 200), bool)
        todo[20:220, 20:150] = True         # 赤い面の側から 130 回かけて埋まる
        seen = []
        real = pro._paper_like
        with mock.patch.object(pro, "_paper_like", lambda x: (seen.append(int(np.prod(np.shape(x)[:-1]))), real(x))[1]):
            out = pro._fill_from_one_neighbour(a, todo)
        self.assertTrue((out[todo] == (200, 60, 40)).all(), "色のある隣があるのに、紙の側から埋めた")
        self.assertTrue((out[~todo] == a[~todo]).all(), "埋める所の外が変わった")
        self.assertLess(sum(seen), 5 * todo.size, f"絵の {sum(seen) / todo.size:.0f} 枚ぶんの画素を調べた")

    def test_rank_filters_are_run_in_short_bands(self):
        """裏のスレッドの汚れの検品と下塗りのならしが、Pillow の順位のフィルターを絵全体に 1 回で掛けない（掛けると GIL を離さず、
        画面のスレッドが 0.4〜1.2 秒止まる。B-552）。帯に分けた結果は、絵全体に掛けた物と画素まで同じ"""
        from unittest import mock
        from PIL import ImageFilter
        from atelier.ai import edit_tools, phase_dirt, phase_tools
        from atelier.ai.morphology import banded
        with Image.open(SAMPLE) as im:
            pic = im.convert("RGB").resize((416, 608))
        for f in (ImageFilter.MedianFilter(3), ImageFilter.MedianFilter(7), ImageFilter.ModeFilter(5), ImageFilter.MaxFilter(9)):
            self.assertEqual(banded(pic, f).tobytes(), pic.filter(f).tobytes(), (f.name, f.size))
        for what, run in (("斑点", phase_dirt.speck_mask), ("下塗り", phase_tools.flatten_base), ("ゴミ", edit_tools.despeckle)):
            rows = []
            real = Image.Image.filter

            def watched(im, f, rows=rows):
                if getattr(f, "size", 0) >= 5:
                    rows.append(im.height)
                return real(im, f)
            with self.subTest(what), mock.patch.object(Image.Image, "filter", watched):
                run(pic)
                self.assertTrue(rows, "フィルターを使っていない（試せていない）")
                self.assertLessEqual(max(rows), 64, "絵全体に 1 回で掛けた")


if __name__ == "__main__":
    unittest.main()
