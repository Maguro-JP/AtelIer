"""精度優先（Pro）で、アタリの検品が「頼んだ人数がそろっていない」と判定し、直す手も無いときに、線画へ進まないこと（#458）。

前は queue_fix が人数の崩れを「残った崩れ」に回し、工程の出口（finish_phase）も止めずに線画・清書・着彩へ進めた。
人が欠けたままのアタリを線画でなぞっても、あとの工程では人を足せない。アタリの絵を保留として保存し、再開でアタリから描き直す"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atelier.ai import phases
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProAtariGateTest(unittest.TestCase):
    def test_missing_person_at_atari_holds_before_line_art(self):
        log = []

        class MissingPerson(Clean):
            @staticmethod
            def request(image, prompt):
                # 頼んだ 2 人のうち 1 人しか読めない（人数の崩れ）。どの絵でも同じ
                return {"readable": True, "missing": [], "extra": [], "read": {}, "people": ["2girls 0.1"], "body": []}

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            keep = Path(d) / "k"
            with self.assertRaises(pause_keep.Paused) as paused:
                phases.draw(Rec(), "2girls, red scarf", 7, (64, 96), keep, checks=MissingPerson,
                            prefer_quality=True, say=log.append, pause_key="atari")
            self.assertEqual(paused.exception.key, "atari")
            steps = [m for m in log if m.startswith("工程 ")]
            # アタリの検品で人数の崩れが残ったら、線画から先の工程に入らない
            self.assertTrue(any("「アタリ／" in m for m in steps), steps)
            self.assertFalse(any(k in m for m in steps for k in ("「線画／", "「清書／", "「下塗り／", "「影／")), steps)
            self.assertTrue(any("人数" in m and "保留" in m for m in log), log[-10:])
            report = json.loads((keep / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual((report["state"], report["phase"]), ("paused", "アタリ"))
            self.assertTrue(any("人数" in f for f in report["left"]), report["left"])
            self.assertTrue(Path(report["image"]).is_file())   # 保留にしたアタリの絵を隠さずに残す
            saved = pause_keep.state("atari")
            position = saved["plan"]["pos"]
            current = saved["plan"]["steps"][position]
            # 再開はアタリを描く所から（線画から始めない）
            self.assertEqual((phases.NAMES[current["phase"]], current["kind"], current["status"]), ("アタリ", "draw", "todo"))

    def test_clean_atari_goes_on_to_line_art(self):
        """人数がそろったアタリは止めずに線画へ進む（関門を足しても、通る絵は止めない）"""
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(Rec(), "1girl, red scarf", 7, (64, 96), Path(d) / "k", checks=Clean,
                          prefer_quality=True, say=log.append, pause_key="atari-ok")
        steps = [m for m in log if m.startswith("工程 ")]
        self.assertTrue(any("「線画／" in m for m in steps), steps)
        self.assertFalse(any("保留" in m and "アタリ" in m for m in log))


if __name__ == "__main__":
    unittest.main()
