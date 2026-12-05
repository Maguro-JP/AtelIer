"""Select モードで赤ペンの直しの案を採用したとき、採用した案の崩れと全体の確かめを知らせる（窓から通す。偽の模型）。
直しの案は種ごとに Studio.fix で 1 枚ずつ描き、Studio の last_flaws・last_whole は案ごとに上書きされる。
採用のときに Studio に残った値を読むと、最後に描いた案の崩れを、採用した案の物として出してしまう"""
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.test_proposals import ADOPT, Flow


class FixProposalFlawsTest(Flow):
    def setUp(self):
        super().setUp()
        from atelier.ai.engine import Studio
        real = Studio.fix
        self.fix_seeds = []

        def fix(st, image, regions, seed, *a, **k):
            """本物の直しを通したあと、案ごとに違う崩れと全体の確かめを残す（どの案の値が知らされたかを種で見分ける）"""
            got = real(st, image, regions, seed, *a, **k)
            self.fix_seeds.append(seed)
            st.last_flaws = [f"FLAW-seed{seed}"]
            st.last_whole = {"left": ["境目"], "note": f"WHOLE-seed{seed}"}
            return got
        Studio.fix = fix
        self.addCleanup(lambda: setattr(Studio, "fix", real))

    def test_adopted_fix_proposal_reports_its_own_flaws(self):
        """3 つの直しの案を描き終えてから A 案を採用すると、A 案の崩れと全体の確かめだけを知らせる（最後の C 案の値は出さない）"""
        self.w.proposal_spin.setValue(3)
        self.draw()
        self.pick(ADOPT, 0)
        self.mark()
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.until(lambda: self.box() is not None and self.box().fix)
        self.settle()
        self.assertEqual(len(self.fix_seeds), 3)
        a, c = self.fix_seeds[0], self.fix_seeds[2]
        said0 = len(self.said)
        self.pick(ADOPT, 0)
        said = self.said[said0:]
        self.assertIn(f"崩れ: FLAW-seed{a}", said)
        self.assertIn(f"WHOLE-seed{a}", said)
        self.assertFalse([t for t in said if f"seed{c}" in t], said)
        top = self.w.canvas.layers[self.w.canvas.current]
        self.assertIn("（崩れあり）", top.name)


if __name__ == "__main__":
    unittest.main()
