"""検品の閾値の境目の取り違え（atelier/qc の request_check・sanity・hand_check・subject_check、tools/gen/tagger.py）。

模型を使わず、読んだタグ・体の点を偽物にして、良い絵を崩れと取り違えないかを見る。読めない手・足・顔を崩れとする決まりは変えない"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.modules.setdefault("onnxruntime", types.ModuleType("onnxruntime"))   # check() は部品の有無だけ見る

import tagger  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402


def fake_tagger(probs: dict):
    """本物と同じく、threshold より低い確からしさのタグを返さない偽物の tagger"""
    return types.SimpleNamespace(
        read=lambda path, threshold=0.35: {t: p for t, p in probs.items() if p >= threshold},
        missing=tagger.missing, extras=tagger.extras)


def run_check(prompt, probs):
    from PIL import Image
    fake = fake_tagger(probs)
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.object(tagger, "vocabulary", lambda: set(probs)), \
            mock.patch.object(requestcheck, "judged_extras", lambda tags, extra, model="auto": (extra, [])), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), prompt)


class ReadThresholdTest(unittest.TestCase):
    """頼んだ物の検品は「0.2 以上で読めた物は描かれている」と決めているのに、タグを 0.35 未満は捨てて読んでいたので、
    0.2〜0.35 で読めた頼んだ物を「描かれていない」、solo を「人数が違う（solo 0.0）」としていた"""

    def test_asked_tag_read_between_least_and_read_threshold_is_drawn(self):
        res = run_check("1girl, solo, red scarf", {"1girl": 0.95, "solo": 0.9, "red scarf": 0.27})
        self.assertTrue(res["readable"], res)
        self.assertEqual(res["missing"], [])

    def test_solo_read_low_but_above_least_is_not_wrong_people(self):
        res = run_check("1girl, solo", {"1girl": 0.95, "solo": 0.28})
        self.assertEqual(res["people"], [])

    def test_really_missing_tag_is_still_missing(self):
        # 弱めていないこと: 0.2 未満の頼んだ物と solo は、今まで通り崩れ
        res = run_check("1girl, solo, red scarf", {"1girl": 0.95, "solo": 0.1, "red scarf": 0.1})
        self.assertEqual(res["missing"], ["red scarf"])
        self.assertEqual(res["people"], ["solo 0.1"])

    def test_returned_read_keeps_the_old_threshold(self):
        # 他の検品（人がいるか、体の数と目）に渡す read は、今まで通り 0.35 以上だけ
        res = run_check("1girl, solo", {"1girl": 0.95, "solo": 0.9, "hat": 0.3})
        self.assertNotIn("hat", res["read"])



if __name__ == "__main__":
    unittest.main()
