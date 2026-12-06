"""頼んだ通りに描けたかを測る台（atelier/bench/adherence_bench.py）が、文で頼む模型の絵でも、人数の違いと手・足・顔の
検品を頼みのタグの形で数えるかを見る。

台はアプリと同じ形（文で頼む模型には「a woman」の文）で描くが、人数の検品（request_check.people）は 1girl・solo の
タグだけを読む。描く言葉をそのまま数える側に渡すと、文で頼む模型では人数の違う絵が 1 枚も数えられず、
模型の点（atelier/bench/verify_models.py の one_number）が高く出る。
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SENTENCE_REPO = "black-forest-labs/FLUX.2-klein-4B"
TEXT = "金髪の女の子が海辺で笑顔で手を振っている"   # 頼みの 30 本の 0 番。1 人を頼む


class FakePainter:
    def __init__(self, model=SENTENCE_REPO, steps=4, size=(1024, 1024), guidance=1.0):
        self.model, self.avoid = model, ""

    def paint(self, prompt, seed, **kw):
        from PIL import Image
        return Image.new("RGB", (8, 8))


class TwoGirls:
    """2 人を描いた絵を読んだタグの模型"""

    def read(self, path, threshold=0.05):
        return {"2girls": 0.9, "multiple girls": 0.9, "blonde hair": 0.9, "beach": 0.8, "smile": 0.8, "waving": 0.7}

    def missing(self, tags, got):
        return [t.strip() for t in tags.split(",") if t.strip() and t.strip() not in got]


class AdherenceBenchScore(unittest.TestCase):
    def test_sentence_model_pictures_are_counted_for_people_and_hands_in_tag_form(self):
        from atelier.bench import adherence_bench as ab
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"ATELIER_HOME": tmp}):
            out = Path(tmp) / "bench"
            with mock.patch("atelier.ai.engine.Painter", FakePainter), mock.patch.object(ab, "sentences", lambda texts="words": [TEXT]):
                ab.draw(out, SENTENCE_REPO, 0, 1, 7)
            meta = json.loads((out / "00-s7.json").read_text(encoding="utf-8"))
            # 描く言葉はアプリと同じ文の形（試験の前提: タグの 1girl は描く言葉に無い）
            self.assertNotIn("1girl", meta["prompt"])
            seen = []

            def hands(png, fetch=True, **kw):
                seen.append(kw.get("asked", ""))
                return {"readable": True, "bad": []}

            with mock.patch("atelier.qc.hand_check.check", hands):
                row = ab.score_one(out / "00-s7.png", meta, TwoGirls())
        self.assertTrue(row["people"], "1 人を頼んで 2 人を描いた絵を、人数の違う絵として数えていない")
        self.assertIn("1girl", seen[0].split(", "), "手・足・顔の検品に、頼みのタグ（1girl）を渡していない")

    def test_old_records_without_tag_form_are_still_counted(self):
        """台を直す前の版で描いた記録（tags の欄が無い）も、前と後の比べで数えられる（描く言葉で数える）"""
        from atelier.bench import adherence_bench as ab
        meta = {"index": 0, "text": TEXT, "prompt": "blonde hair, 1girl, beach, smile, waving", "seed": 7}
        with mock.patch("atelier.qc.hand_check.check", lambda png, fetch=True, asked="": {"readable": True, "bad": []}):
            row = ab.score_one(Path("x.png"), meta, TwoGirls())
        self.assertTrue(row["people"])

    def test_table_shows_unfinished_pictures_and_changed_words(self):
        """前と後の表は、模型に渡った言葉の違いと、頼んだ通りに描けたかの点を並べる（改悪しない決まり）。Pro モードの絵は、
        全部の工程が検品を通った絵・崩れが残った絵・聞いて止まった途中の絵を分けて数え、途中の絵を描けた絵の点に入れない"""
        from atelier.bench import adherence_bench as ab

        def row(i, prompt, negative, complete, interim=False):
            return {"index": i, "text": TEXT, "prompt": prompt, "negative": negative, "asked": ["smile"],
                    "missing": [] if complete else ["smile"], "people": [], "qc": [], "complete": complete, "interim": interim}

        before = ab.summarize([row(0, "1girl, smile", "hat", True), row(1, "1girl, beach", "", True), row(2, "1girl, waving", "", True)])
        after = ab.summarize([row(0, "smile, 1girl", "hat", False), row(1, "1girl, beach", "hat, cape", True),
                              row(2, "1girl, waving", "", False, interim=True)])
        self.assertEqual((after["images"], after["complete"], after["unfinished"], after["interim"]), (3, 1, 1, 1))
        self.assertEqual(after["asked"], 2, "聞いて止まった途中の絵を、描けた語の数に入れている")
        text = ab.table(before, after)
        self.assertIn("| 全部の工程が検品を通った絵 | 3 | 1 |", text)
        self.assertIn("| 崩れが残ったまま最後の工程まで描いた絵 | 0 | 1 |", text)
        self.assertIn("| 聞いて止まった途中の絵（点に入れない） | 0 | 1 |", text)
        self.assertIn("模型に渡った言葉が変わった頼み: 2 本", text)
        self.assertIn("1girl, smile", text)   # どの頼みの言葉がどう変わったかを、前と後で並べる
        self.assertIn("hat, cape", text)


if __name__ == "__main__":
    unittest.main()
