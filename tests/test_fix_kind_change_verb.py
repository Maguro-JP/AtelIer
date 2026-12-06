"""色や形を変える頼みを「〜に直して」「〜く直して」で言ったときの、直しの言葉・種類・強さ。
「目を青に直して」の「直して」は変える動詞で、崩れを直す頼みではない。前は部位の無い「直して」として
best quality, correct anatomy を足し、種類が repair になって強さが利用者の値のまま（0.75 では色が変わらなかった）だった"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai.engine import Studio, Words, fix_strength  # noqa: E402
from atelier.words.japanese_terms import fix_kind, fix_tags  # noqa: E402
from tests.test_draw import FakePainter  # noqa: E402

# 頼み、入るはずのタグ、種類
CHANGES = [
    ("目を青に直して", "blue eyes", "color"),
    ("目を青く直して", "blue eyes", "color"),
    ("目を青色に直してください", "blue eyes", "color"),
    ("瞳を緑に直して", "green eyes", "color"),
    ("髪を赤く直して", "red hair", "color"),
    ("目を大きく直して", "large eyes", "shape"),
]


class ChangeVerbTest(unittest.TestCase):
    def test_change_said_with_naoshite_is_a_change(self):
        for note, want, kind in CHANGES:
            with self.subTest(note=note):
                tags, unread = fix_tags(note)
                self.assertIn(want, tags)
                self.assertNotIn("best quality", tags, f"頼んでいない言葉を足している: {tags}")
                self.assertNotIn("correct anatomy", tags, f"頼んでいない言葉を足している: {tags}")
                self.assertEqual(fix_kind(tags), kind, tags)
                self.assertEqual(fix_strength(0.75, tags), 0.95, "色や形を変える指示は 0.95 より下げない")
                self.assertEqual(unread, [], "「直して」を読めなかった語に出さない")

    def test_repair_requests_stay_repair(self):
        # 変える語の付かない「直して」は、今までどおり崩れを直す頼み
        for note in ("直して", "崩れを直して", "目を青にして、崩れを直して"):
            with self.subTest(note=note):
                tags = fix_tags(note)[0]
                self.assertIn("correct anatomy", tags)
                self.assertEqual(fix_kind(tags), "repair")
        self.assertEqual(fix_kind(fix_tags("手を直して")[0]), "repair")


class ChangeVerbThroughFixTest(unittest.TestCase):
    """赤ペンの直しの経路（Studio.fix）で、模型に渡る言葉と強さを見る"""

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.painter = FakePainter()
        self.studio = Studio(Words(Path("")), self.painter, Path(self.tmp.name))   # 言葉の模型なし（辞書の訳）

    def tearDown(self):
        self.tmp.cleanup()

    def test_eye_color_reaches_model_with_change_strength(self):
        image = Image.new("RGB", (64, 96), (200, 180, 160))
        m = Image.new("L", (64, 96), 0)
        m.paste(255, (16, 16, 48, 48))
        said = []
        self.studio.fix(image, [(m, "目を青に直して")], 1, on_status=said.append, strength=0.75,
                        source="1girl, solo, brown eyes, outdoors")
        prompt = next(c for c in self.painter.calls if c[0] == "redraw")[1]
        tags = [t.strip() for t in prompt.split(",")]
        self.assertEqual(tags[0], "blue eyes", prompt)
        self.assertNotIn("brown eyes", tags, "ぶつかる元の色は外す")
        self.assertNotIn("correct anatomy", tags, prompt)
        self.assertNotIn("best quality", tags, prompt)
        self.assertEqual(self.painter.kw.get("strength"), 0.95, self.painter.kw)
        self.assertTrue(any("強さ 0.95" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
