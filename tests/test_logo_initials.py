"""同梱の LogoDesigner が、名前から正しい頭文字を作ること。

製品名 AtelIer は A と I を差し色にする（atelier/ui/logo.py の ACCENT_LETTERS）ので、
頭文字は先頭 2 文字の「AT」ではなく「AI」になる。1 語の中のキャメルケースの切れ目を語の頭として拾い、
切れ目の無い名前と、空白で分かれた名前は今まで通りの結果にする。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.bundled.logo_designer.logo_core import build_svg, initials, validate_spec  # noqa: E402
from atelier.ui.logo import ACCENT_LETTERS  # noqa: E402


class CamelCaseInitialsTest(unittest.TestCase):
    def test_product_name_uses_accent_letters(self):
        self.assertEqual(initials("AtelIer"), "AI")
        self.assertEqual(initials("AtelIer"), "".join(sorted(ACCENT_LETTERS, key="AtelIer".index)))

    def test_camel_case_boundaries(self):
        self.assertEqual(initials("CharacterDesigner"), "CD")
        self.assertEqual(initials("acmeStudio"), "AS")
        self.assertEqual(initials("GitHub"), "GH")

    def test_svg_carries_ai_for_product_name(self):
        svg = build_svg(validate_spec({"brand": "AtelIer"}))
        self.assertIn(">AI<", svg)
        self.assertNotIn(">AT<", svg)


class UnchangedInitialsTest(unittest.TestCase):
    """切れ目の無い名前は、直す前と同じ結果のまま。"""

    CASES = {
        "Acme Studio": "AS",
        "atelier": "AT",
        "Acme": "AC",
        "IBM": "IB",
        "ACME": "AC",
        "ab": "AB",
        "A": "A",
        "x": "X",
        "Sunrise Coffee Roasters": "SC",
        "アトリエ": "ア",
        "My App": "MA",
        "hello world": "HW",
        "Studio9": "ST",
        "9Lives": "9",
        "café": "CA",
        "iPhone": "IP",
        "GitHub Inc": "GI",
    }

    def test_cases(self):
        for name, expected in self.CASES.items():
            with self.subTest(name=name):
                self.assertEqual(initials(name), expected)


if __name__ == "__main__":
    unittest.main()
