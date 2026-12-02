"""同梱のエンブレムデザインの核（emblem_core）の頭文字。

日本語と英字が混ざった名前では日本語の語を、数字で始まる語も黙って飛ばし、'東京 FC' が 'F'、'3D Lab' が 'L' になって、
紋章の中の文字が名前と合わなかった。語を飛ばさず、名前の頭から 2 語の頭の字を使う。
英字だけの名前と、英字の無い名前（1 字）は前と同じ。
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "emblem_designer_core_initials", ROOT / "atelier/bundled/emblem_designer/emblem_core.py")
core = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(core)


class InitialsTest(unittest.TestCase):
    def test_mixed_and_digit_words_are_not_skipped(self):
        self.assertEqual(core.initials("東京 FC"), "東F")
        self.assertEqual(core.initials("FC 東京"), "F東")
        self.assertEqual(core.initials("3D Lab"), "3L")

    def test_unchanged_cases(self):
        cases = {"Maguro JP": "MJ", "the atelier": "TA", "AtelIer": "A", "将史": "将", "山田 太郎": "山",
                 "A & B": "AB", "  ": ""}
        for name, want in cases.items():
            with self.subTest(name=name):
                self.assertEqual(core.initials(name), want)


if __name__ == "__main__":
    unittest.main()
