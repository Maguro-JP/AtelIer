"""2 段の仕上げの検品の門（atelier/ai/two_stage.py の finish が残す result-*.json）。
検品のどれかが読めなかった絵を、通ったことにしない（engine.draw の checked と同じ決まり）。
模型の部品は偽物に替え、検品の結果だけを差し替えて確かめる"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from atelier.ai import two_stage as twostage
from atelier.qc import hand_check, request_check, sanity


def _finish(keep: Path, asked: dict):
    src = keep / "composition.png"
    Image.new("RGB", (64, 64), "white").save(src)
    im = Image.new("RGB", (64, 64), "white")
    with mock.patch.object(twostage, "load_render", return_value=object()), \
            mock.patch.object(twostage, "structure", return_value={}), \
            mock.patch.object(twostage, "render", return_value=im), \
            mock.patch.object(twostage, "fix_hands", side_effect=lambda pipe, image, *a, **k: image), \
            mock.patch.object(twostage, "refine", side_effect=lambda pipe, image, *a, **k: image), \
            mock.patch("atelier.models.catalog.image_model", return_value=SimpleNamespace(steps=1, guidance=1.0)), \
            mock.patch.object(hand_check, "check", return_value={"readable": True, "bad": [], "hands": [], "feet": [], "faces": [],
                                                                  "face": {"readable": True}}), \
            mock.patch.object(request_check, "check", return_value=asked), \
            mock.patch.object(sanity, "check", return_value={"readable": True, "bad": [], "avoid": []}):
        twostage.finish("1girl", 7, "fake/render", (64, 64), src, keep, variants=[{"name": "v"}])
    return json.loads((keep / "result-v.json").read_text(encoding="utf-8"))


class FinishGateTest(unittest.TestCase):
    def test_unread_request_check_is_not_pass(self):
        """頼んだ物の検品が読めなかった（部品が無い）回は、手と体が通っても通ったことにしない"""
        with TemporaryDirectory() as d:
            res = _finish(Path(d), {"readable": False, "missing": [], "extra": []})
        self.assertFalse(res["checked"])
        self.assertFalse(res["passed"])

    def test_all_read_and_clean_is_pass(self):
        with TemporaryDirectory() as d:
            res = _finish(Path(d), {"readable": True, "missing": [], "extra": []})
        self.assertTrue(res["checked"])
        self.assertTrue(res["passed"])


if __name__ == "__main__":
    unittest.main()
