"""「ロング」の付いた服の語の読み取りの試験。

「ロングドレス」「ロングコート」「ロングブーツ」の「ロング」は服の丈で、髪の長さではない。髪の「ロング」（黒髪ロング、ロングの少女）と
取り違えると、頼んでいない long hair が絵の模型に渡り、服の丈は落ちる。服の丈は服に付け、髪の「ロング」は今までどおり long hair に読む。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.words import japanese_terms as jaterms  # noqa: E402

NO_USER_TERMS = {}   # 利用者が直した語（手元の words.json）に左右されないよう、表だけで読む


def tags(text: str) -> list[str]:
    spans, _taken = jaterms._spans(text, NO_USER_TERMS)
    return [t for _a, _b, tag, neg in spans if tag and not neg for t in tag.split(", ") if t]


class LongClothesTest(unittest.TestCase):
    def test_long_clothes_do_not_add_long_hair(self):
        for text, cloth in (("ロングドレスの女性", "long dress"), ("ロングコートの男性", "long coat"),
                            ("ロングブーツの女性", "long boots")):
            with self.subTest(text=text):
                got = tags(text)
                self.assertNotIn("long hair", got)   # 髪の長さは頼んでいない
                self.assertIn(cloth, got)            # 服の丈を落とさない

    def test_hair_long_still_reads_as_long_hair(self):
        for text in ("黒髪ロングの少女", "ロングの少女", "ロングヘアの女性", "髪ロングの少女"):
            with self.subTest(text=text):
                self.assertIn("long hair", tags(text))

    def test_long_skirt_unchanged(self):
        self.assertEqual(tags("ロングスカートの女性"), ["long skirt", "1girl"])

    def test_tags_from_and_align_show_the_cloth_word(self):
        # 描く流れが使う入口（tags_from）と、画面に語ごとの対応を出す入口（align）でも同じに読む
        self.assertNotIn("long hair", jaterms.tags_from("ロングドレスの女性"))
        rows = {r["word"]: r for r in jaterms.align("ロングコートの男性")}
        self.assertEqual(rows["ロングコート"]["tags"], ["long coat"])
        self.assertEqual(rows["ロングコート"]["kind"], "draw")


if __name__ == "__main__":
    unittest.main()
