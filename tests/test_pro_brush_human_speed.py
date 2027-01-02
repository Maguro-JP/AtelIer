"""Pro の色の工程の筆（replay_job.ReplayJob）が、道のりの長い実寸の絵でも、決めた速さ（人の筆の速さ tool_motion の筆の
tool_motion.PRO_SPEED 倍）を超えずに、その速さより遅くもならずに一定の速さで塗ることを止める試験。
1 コマの道のりは、人の筆の PRO_SPEED 倍と、筆の半径の ReplayJob.STEP_R 倍（筆の跡が筆の丸の半分ずつ伸びて見える）の小さい方。

前は 1 工程を目安の秒（22 秒）に収めようと、道のりが長い工程だけ筆の速さを上げた。模型の描いた実寸の人物の絵
（設定画の横向きの 540×1952）で、塗りは人の筆の 2.5 倍、影は 2.2 倍で走った（0.1.313 の運びでは 36.8 倍と 12.8 倍）。
手本は合成の絵でなく、模型が描いた設定画の人物を元の大きさのまま切り出して使う（合成の平らな絵では道のりが短く、速める所を通らない）。
紙に付けて塗っているコマの筆先の 1 コマの移りを、決めた速さの 1 コマの道のりと比べる。
"""
import math
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SHEET = Path(__file__).resolve().parents[1] / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
SIDE = (964, 216, 1504, 2168)   # 三面図の横向きの人物（元の画素のまま）


class ProBrushHumanSpeedTest(unittest.TestCase):
    def setUp(self):
        from atelier.paint import tool_motion
        self._fast, tool_motion.FAST = tool_motion.FAST, False   # 速さを測る試験は、高速モード（ATELIER_FAST）でも表の倍率で流す

    def tearDown(self):
        from atelier.paint import tool_motion
        tool_motion.FAST = self._fast

    def test_brush_keeps_human_speed_on_real_size_figure(self):
        from atelier.paint import tool_motion
        from atelier.paint.replay_job import ReplayJob
        figure = Image.open(SHEET).convert("RGB").crop(SIDE)
        w, h = figure.size
        job = ReplayJob(Image.new("RGB", figure.size, "white"), figure, np.zeros((h, w, 4), np.uint8), opaque=True)
        job.begin()
        end = time.time() + 300
        # 裏のスレッドが筆の運びを作り終えるまで待ってから進める。窓は運びが START_AHEAD 秒ぶん貯まると描き始めるが（B-374）、
        # この試験はコマの間を空けずに進めるので、作り終える前に進めると裏の計算に追いついた待ちのコマが混ざる（速さを測る試験）
        while not job._planned and time.time() < end:
            time.sleep(0.05)
        job.advance(1)
        human = tool_motion.TOOLS["brush"].speed_px(tool_motion.px_per_mm(figure.size)) / 60.0 * tool_motion.PRO_SPEED
        self.assertAlmostEqual(human, job.speed, delta=human * 1e-6, msg="筆の速さが決めた速さ（人の筆の PRO_SPEED 倍）と違う")
        moves, prev = [], None
        while not job.done:
            strokes, at, cut, waited = job.strokes, job._at, job.trimmed, job.wait_frames
            job.advance(1)
            tip = job.tip if job.touching else None
            # 置く画素の無い区切り（塗り終えた所を通ってつなぐ所）は画面が変わらないので速く運ぶ（B-374）。そのコマは塗る速さに数えない
            # 先に作った運びは TRIM_AT ごとに前を捨てて番号を詰める（replay_job._release）。詰めたコマは、詰めた数だけ戻して読む。
            # 戻せない（このコマに通った運びを捨てた）コマは、通った区切りが読めないので、置く画素の無い区切りを通ったとみなす
            at -= job.trimmed - cut
            passed = job._events[max(at, 0):job._at + 1] + ([("move", (0, 0, 0), [], [], None)] if at < 0 else [])
            glided = any(e[0] == "move" and not len(e[2]) for e in passed)
            # 紙に付けたまま 1 コマを通したコマだけを見る（筆を上げて運び、置き直したコマは運ぶ速さが混ざる）
            # 裏の計算に追いついて待ったコマ（wait_frames）は筆が進まないので、速さに数えない。運びが AHEAD_MAX を超える絵では、
            # 計算を作り終える前に進め始める（上の待ちは 300 秒まで）。この試験はコマの間を空けずに進めるので、画面の 60 コマ毎秒より速く
            # 運びを読み、計算に追いつく（場所の幅で筆を選ぶ運びは、この絵で運びが AHEAD_MAX を超えた）
            if tip is not None and prev is not None and job.strokes == strokes and not glided and job.wait_frames == waited:
                # 筆圧で 1 本の中でも区切りごとに半径が変わる（0.1.466）。1 コマの道のりの上限は、そのコマで通った区切りの
                # いちばん太い筆の STEP_R 倍（区切りごとに、その区切りの半径で進む）。前は両端の半径だけで見て、間の太い区切りを数えなかった
                widest = max([tip[2], prev[2]] + [e[1][2] for e in passed if e[0] == "move"])
                # 細い筆も人の筆の FINE_FLOOR 倍までは進む（筆の半径の STEP_R 倍だけでは、半径 2 画素ほどの筆が人の 10 分の 1 の速さになった）
                limit = min(human, max(ReplayJob.STEP_R * widest, ReplayJob.FINE_FLOOR * human))
                # 1 コマの道のりは、筆先が通った区切りの角をたどった長さで測る。場所の幅で筆を選ぶと、細い筆が形に沿って短い区切りを
                # 折れながら進み、1 コマに角が 2 つ以上入る（この絵で 98%）。前の筆先との直線の距離では角の分だけ短く見え、
                # 決めた速さで進んでいても 0.88 になった（角をたどった長さでは中央値も 10 パーセンタイルも 1.00）
                at_end = [prev[:2]] + [e[1][:2] for e in passed[:-1] if e[0] == "move"] + [tip[:2]]
                moves.append(sum(math.dist(a, b) for a, b in zip(at_end, at_end[1:])) / limit)
            prev = tip if tip is not None else None
        moves = np.array(moves)
        human = 1.0   # 以下は、そのコマの筆の 1 コマの道のりを 1 とした移り
        # 筆を人の 4 倍の速さ（tool_motion.PRO_SPEED）にしてから、紙に付けたまま通すコマは 200 ほど（2 倍のときは 408）。
        # 速さを見るのに足りる数の下限
        self.assertGreater(len(moves), 600 / tool_motion.PRO_SPEED, "塗っているコマが少ない（実寸の道のりで試せていない）")
        # 角をたどった道のりは、直線の移り以上になる。その道のりが 1 コマの道のりを超えれば人より速い
        self.assertLessEqual(float(moves.max()), human * 1.001, "人の筆の PRO_SPEED 倍か、筆の半径の STEP_R 倍より速く動いた")
        # 同じ速さの表で、細い塗り筆が線の工程のペンより遅くならない（遅いと、下塗り 1 つに 30 分近くかかる。B-904）
        pen = tool_motion.TOOLS["gpen"].speed_px(tool_motion.px_per_mm(figure.size)) / 60.0 * tool_motion.PRO_SPEED
        self.assertGreaterEqual(job.speed * job._fine(1.0), pen * 0.99, "細い塗り筆が、線を引くペンより遅い")
        # 角をたどって測るので、角の分の余裕（前は直線の距離で 0.9）は要らない。決めた速さで進めば 1 になる
        self.assertGreaterEqual(float(np.median(moves)), human * 0.99, "筆が人の速さより遅い（一定の速さで進んでいない）")

    def test_brush_follows_the_stage_and_round_table(self):
        """窓が渡す速さの表の値（ReplayJob の pace_x。初回 2 倍、直しは 1 回ごとに 2 倍ずつ）で、筆の 1 コマの道のりが決まる。
        pace_x の無い頼みは前と同じ人の筆の PRO_SPEED 倍。太い筆も、直しの回ごとに 1 コマの道のりが 2 倍になる
        （前は筆の半径の半分で頭打ちになり、直しを重ねても速くならなかった。F216）"""
        from atelier.paint import tool_motion
        from atelier.paint.replay_job import ReplayJob
        size = (540, 1952)
        blank = np.zeros((size[1], size[0], 4), np.uint8)
        hand = tool_motion.TOOLS["brush"].speed_px(tool_motion.px_per_mm(size)) / 60.0
        for x in (None, tool_motion.stage_speed("塗り", 0), tool_motion.stage_speed("塗り", 1), tool_motion.stage_speed("塗り", 5)):
            job = ReplayJob(Image.new("RGB", size, "white"), Image.new("RGB", size, "gray"), blank, pace_x=x)
            job._start_speed()
            want = hand * (tool_motion.PRO_SPEED if x is None else x)
            self.assertAlmostEqual(job.speed, want, delta=want * 1e-6, msg=f"筆の速さが表の {x} 倍と違う")
        for radius in (2.0, 18.0, 60.0):
            steps = []
            for turn in range(5):
                job = ReplayJob(Image.new("RGB", size, "white"), Image.new("RGB", size, "gray"), blank,
                                pace_x=tool_motion.stage_speed("塗り", turn))
                job.round_x = tool_motion.round_ratio(turn)
                job._start_speed()
                steps.append(job.speed * job._fine(radius))
            for slow, fast in zip(steps, steps[1:]):
                self.assertAlmostEqual(fast / slow, 2.0, places=6, msg=f"半径 {radius:g} の筆が、直しの回ごとに 2 倍にならない: {steps}")

    def test_every_repaint_of_a_stage_is_twice_as_fast_as_the_one_before(self):
        """確かめのあとの塗り直しも直しの 1 回に数える。前は何回目でも同じ速さで、同じ所の塗り直しがいつまでも続いて見えた（F216）"""
        from atelier.app.window.pro_tool_draw import ProToolDrawMixin
        from atelier.paint import tool_motion
        window = type("Window", (), {"_mend_round": ProToolDrawMixin._mend_round})()
        window._pro_rounds = {"塗り": 1}   # 塗りの初回を描き終えた
        self.assertEqual([tool_motion.stage_speed("塗り", window._mend_round("塗り")) for _ in range(4)], [4.0, 8.0, 16.0, 32.0])
        window._pro_rounds["塗り"] = 2     # 直しの絵が 1 枚届いた
        self.assertEqual(window._mend_round("塗り"), 6)
        self.assertEqual(window._mend_round("影"), 1, "ほかの工程の直しまで数えている")


if __name__ == "__main__":
    unittest.main()
