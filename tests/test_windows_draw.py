"""The Windows draw CLI must reflect its final quality verdict."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atelier.bench import windows_draw


class WindowsDrawGateTest(unittest.TestCase):
    def test_exit_matches_final_quality_and_retains_reports(self):
        from atelier.ai import engine, finishers
        from atelier.models import first_setup
        from atelier.qc import hand_check, request_check
        from atelier.words import japanese_terms

        for readable, missing, expected in ((True, [], 0), (True, ["hat"], 1),
                                              (False, [], 1)):
            with self.subTest(readable=readable, missing=missing), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                asked = {"readable": readable, "missing": missing, "extra": []}
                hands = {"readable": True, "bad": []}
                with mock.patch.object(sys, "argv", ["windows_draw", directory, "帽子", "7"]), \
                     mock.patch.object(first_setup, "Fetcher"), \
                     mock.patch.object(hand_check, "ensure_models"), \
                     mock.patch.object(request_check, "_tagger"), \
                     mock.patch.object(engine, "bf16_fast", return_value=False), \
                     mock.patch.object(engine, "total_ram_gb", return_value=16), \
                     mock.patch.object(engine, "Words") as words, \
                     mock.patch.object(engine, "Painter"), \
                     mock.patch.object(engine, "Studio") as studio, \
                     mock.patch.object(japanese_terms, "leftover", return_value=[]), \
                     mock.patch.object(finishers, "sidecar", return_value={}), \
                     mock.patch.object(hand_check, "check", return_value=hands), \
                     mock.patch.object(hand_check, "summary", return_value="hands"), \
                     mock.patch.object(request_check, "check", return_value=asked), \
                     mock.patch.object(request_check, "summary", return_value="requested objects"), \
                     mock.patch("builtins.print"):
                    words.return_value.to_prompt.return_value = "hat"
                    studio.return_value.draw.return_value = "hat", out / "drawing.png"
                    with self.assertRaises(SystemExit) as exit_signal:
                        windows_draw.main()
                self.assertEqual(exit_signal.exception.code, expected)
                result = json.loads((out / "result.json").read_text(encoding="utf-8"))
                report = json.loads((out / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(result["passed"], expected == 0)
                self.assertEqual(report["ok"], expected == 0)
                self.assertEqual(report["steps"][-1]["ok"], expected == 0)
                self.assertEqual(report["steps"][-1]["detail"], result)
