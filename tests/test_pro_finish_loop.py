"""Pro の仕上げが、検品と直しの同じ繰り返しに入らずに完成まで進むことを、窓の経路で確かめる（B-408）。

前は、アタリの検品が鉛筆の頭の輪郭の中の両目を「体から離れている物がある（2 個）」と読み違え、どの工程の手でも消せない崩れとして
最後の検品まで持ち越した。最後の検品は毎回それを出し、仕上げへ戻って「アタリ／直す 最終検品」（アタリのレイヤーの描き直し。
測り直さないので崩れは外れない）と「仕上げ／直す 線の完全性」（数画素の線の戻し）を 1 回の直しとして足し続け、
測った数字が少しでも動くと止まらなかった。
"""
import os
import re
import unittest
from unittest import mock

from PIL import Image, ImageDraw

from tests import test_quiet_check as QC


class DetachedInsideOutlineTest(unittest.TestCase):
    def test_eyes_inside_a_broken_pencil_head_are_not_detached(self):
        """鉛筆の輪郭は薄い所が抜けて数本の塊に分かれる。頭の輪郭の中の目は、輪郭が閉じていなくても体から離れた物にしない。
        輪郭の外に浮いた塊は今まで通り数える"""
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (128, 192), "white")
        d = ImageDraw.Draw(im)
        # 頭と体の輪郭を 1 本の線で引き、左の首の所だけ 4 画素抜く（鉛筆の薄い所が線にならない形）
        outline = [(48, 44), (46, 60), (46, 184), (82, 184), (82, 60), (80, 44), (84, 30), (78, 12), (64, 6),
                   (50, 12), (44, 26), (46, 36)]
        d.line(outline, fill=(60, 60, 60), width=2)
        d.line([64, 50, 64, 176], fill=(60, 60, 60), width=2)            # 中心の線
        d.ellipse([54, 24, 60, 31], outline=(60, 60, 60), width=2)       # 左の目
        d.ellipse([67, 24, 73, 31], outline=(60, 60, 60), width=2)       # 右の目
        self.assertEqual(pt.detached(im)["count"], 0, pt.detached(im))
        d.rectangle([90, 90, 98, 98], fill=(60, 60, 60))                  # 体の右に浮いた塊
        self.assertEqual(pt.detached(im)["count"], 1, pt.detached(im))


class ProFinishLoopFlow(QC.QuietCheckFlow):
    test_pro_checks_quietly = None   # 窓の組み立てだけを借りる。静かさの試験は tests/test_quiet_check.py が流す
    test_plus_checks_quietly = None

    def test_pro_finish_reaches_complete_without_repeating(self):
        from atelier.ai import phases, progress_watch
        from atelier.app.settings import PRECISE
        from atelier.files import pause_keep
        from tests.test_draw import wait_bg, wait_idle
        from tests.test_phase_tools import Clean
        from tests.test_proposals import choose

        class Readable(Clean):
            """崩れを返さない模型の検品に、顔の左右がそろった体の点を足す（仕上げの検品が読めるように）"""
            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {
                    "left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15), "nose": (w * 0.5, h * 0.18),
                    "left_ear": (w * 0.4, h * 0.15), "right_ear": (w * 0.6, h * 0.15),
                    "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}}

        w = self.w
        w.size_pick.addItem("finish loop", (128, 192))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PRECISE)
        log = []
        on_status = w.on_status
        w.on_status = lambda msg: (log.append(msg), on_status(msg))[1]
        w._tool_queue().rate = 50.0
        draw = phases.draw
        with mock.patch.object(pause_keep, "ROOT", self.d / "paused"), \
                mock.patch.object(phases, "draw", side_effect=lambda *a, **kw: draw(*a, **kw, checks=Readable)):
            self.start("1girl, manga, red scarf")
            watch = progress_watch.StallClock(120.0)
            while w.thread is not None and not watch.stalled():
                wait_idle(self.qapp, w, 1)
            wait_bg(self.qapp, w)
        self.assertIsNone(w.thread, "回の進みが 120 秒止まった")
        rounds = [m for m in log if "から直しの工程を足して続けます" in m]
        stalled = [m for m in log if "進みが止まったので" in m]
        unfinished = [m for m in log if "途中の絵として保存します" in m]
        self.assertEqual(stalled, [], "最後の検品の崩れが直らず、進みが止まった所で描き終えた")
        self.assertEqual(unfinished, [], "検品を通らないまま途中の絵として描き終えた")
        self.assertIn("描きました", self.said, self.said)
        # 最後の検品のあとで足した直しの工程（仕上げに戻った回の直し）が、同じ崩れで 2 回出ない
        mends = [re.sub(r"^工程 \d+/\d+", "", m) for m in log if re.match(r"工程 \d+/\d+「[^」]*／直す", m)]
        repeated = sorted({m for m in mends if mends.count(m) > 1 and ("最終検品" in m or "線の完全性" in m)})
        self.assertEqual(repeated, [], f"同じ直しを同じ崩れで繰り返した（仕上げへ戻った回 {len(rounds)}）")


if __name__ == "__main__":
    unittest.main()
