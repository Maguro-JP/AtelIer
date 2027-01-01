"""アタリが、裏で、元の絵の腕と脚の骨の長さの食い違いを直す。

前は骨の比の崩れに「直す手がありません」と返し、長すぎる前腕や 3 本目の腕をまたいだ骨のまま線画へ進んだ。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from atelier.ai import limb_check, trace_lines  # noqa: E402
from atelier.ai.phases import FIXES  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402

GOOD = {"nose": (32, 14), "left_eye": (35, 12), "right_eye": (29, 12), "left_ear": (38, 13), "right_ear": (26, 13),
        "left_shoulder": (40, 28), "right_shoulder": (24, 28), "left_elbow": (43, 40), "right_elbow": (21, 40),
        "left_wrist": (44, 51), "right_wrist": (20, 51), "left_hip": (37, 52), "right_hip": (27, 52),
        "left_knee": (37, 69), "right_knee": (27, 69), "left_ankle": (37, 86), "right_ankle": (27, 86)}
LONG_FOREARM = {**GOOD, "left_elbow": (41, 33), "left_wrist": (46, 62)}


class LimbCheckTest(unittest.TestCase):
    def test_only_the_limb_whose_bones_disagree_is_named(self):
        self.assertEqual(limb_check.broken(GOOD), [])
        self.assertEqual([b["name"] for b in limb_check.broken(LONG_FOREARM)], ["左腕"])

    def test_an_arm_bent_toward_the_viewer_is_right(self):
        """鞄の持ち手を握って手前へ曲げた前腕は短く写る。正しい腕なので描き直さない（前は描き直し、肩とマフラーがにじんだ）"""
        self.assertEqual(limb_check.broken({**GOOD, "left_wrist": (42, 38)}), [])
        self.assertEqual(limb_check.broken({**GOOD, "left_elbow": (41, 30)}), [])   # 上腕が手前を向いた腕
        self.assertEqual(limb_check.broken({**GOOD, "left_knee": (37, 57), "left_ankle": (37, 74)}), [])   # 太ももが手前を向いた脚

    def test_the_mended_band_follows_the_limb_and_leaves_the_body(self):
        limb = limb_check.broken(LONG_FOREARM)[0]
        band = limb_check.mask((64, 96), limb)
        for x, y in limb["path"]:
            self.assertEqual(band.getpixel((int(x), int(y))), 255)
        for name in ("nose", "right_shoulder", "right_hip", "right_knee"):
            self.assertEqual(band.getpixel(GOOD[name]), 0, name)

    def test_a_limb_is_settled_only_when_it_is_read_again_in_place(self):
        limb = limb_check.broken(LONG_FOREARM)[0]
        self.assertTrue(limb_check.settled(limb, LONG_FOREARM, GOOD))
        self.assertFalse(limb_check.settled(limb, LONG_FOREARM, LONG_FOREARM))
        self.assertFalse(limb_check.settled(limb, LONG_FOREARM, {k: v for k, v in GOOD.items() if k != "left_wrist"}))   # 消えた腕
        moved = {**GOOD, "left_shoulder": (60, 28), "left_elbow": (61, 40), "left_wrist": (62, 51)}
        self.assertFalse(limb_check.settled(limb, LONG_FOREARM, moved))
        self.assertFalse(limb_check.settled(limb, LONG_FOREARM, {**GOOD, "right_elbow": (23, 32), "right_wrist": (18, 62)}))   # 反対の腕が外れた


class AtariLimbStageTest(unittest.TestCase):
    def run_pro(self, prompt, needed):
        """needed 回目の描き直しで腕が直る絵を、Pro で描く。返すのは（描き直しの数, 線をなぞった時に直っていたか, 知らせ）"""
        state = {"redraws": 0, "traced": []}

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if "natural arm" in prompt:
                    state["redraws"] += 1
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def points(image):
                return {"readable": True, "points": dict(GOOD if state["redraws"] >= needed else LONG_FOREARM)}

        real = trace_lines.paths

        def paths(*args, **kw):
            state["traced"].append(state["redraws"] >= needed)
            return real(*args, **kw)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(trace_lines, "paths", side_effect=paths):
            self.got = pro_stop.draw(Painter(), prompt, 7, (64, 96), Path(d) / "s", checks=Checks, prefer_quality=True,
                          pause_key=f"atari-limb-{needed}", say=said.append)
        return state["redraws"], state["traced"], said

    def test_the_arm_is_mended_before_any_line_is_drawn(self):
        redraws, traced, said = self.run_pro("1girl, waving, red scarf", 2)
        self.assertEqual(redraws, 2, [s for s in said if "腕" in s])
        self.assertTrue(traced)
        self.assertTrue(all(traced), "直す前の絵の線をなぞっている")

    def test_a_limb_that_never_comes_right_is_told_as_left(self):
        """強さを替え切っても合わない腕は、囲みを広げた手まで試し、それでも残れば「残った崩れ」に出す。元の絵のままを完成と言わない"""
        redraws, _traced, said = self.run_pro("1girl, waving, red scarf", 99)
        self.assertGreater(redraws, len(FIXES), [s for s in said if "腕" in s])
        self.assertTrue([f for f in self.got["left"] if "左腕" in f], self.got["left"])
        self.assertFalse(self.got["complete"])

    def test_a_picture_of_two_people_is_not_judged_by_one_skeleton(self):
        redraws, _traced, _said = self.run_pro("2girls, red scarf", 99)
        self.assertEqual(redraws, 0)


if __name__ == "__main__":
    unittest.main()
