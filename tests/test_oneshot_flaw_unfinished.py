"""一発描画（通常の AI）で検品が崩れを具体的に見つけた絵は、保存の印とライブラリーで未完成になること（#510）。

会話では「途中」と知らせるのに、PNG の欄に未完成の印が無く、ライブラリーでは通常の作品として並んでいた。
崩れの見つからなかった絵と、検品できなかっただけの絵（崩れが無いのではなく見ていない）は、崩れの確かな絵と分けて扱う。
描く模型と検品の部品だけを偽物にし、engine の一発描画の道と storage・library は本物を通す"""
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


class OneShotFlawUnfinishedTest(unittest.TestCase):
    def draw(self, bad, readable=True):
        from atelier.ai import engine
        from atelier.qc import hand_check, request_check, sanity
        engine.STOP.clear()
        p = self.enterContext
        p(mock.patch.object(hand_check, "check", lambda image, asked="", **k: {"readable": True, "bad": [], "hands": []}))
        p(mock.patch.object(request_check, "check",
                            lambda image, tags, **k: {"readable": True, "missing": [], "extra": [], "read": {"1girl": 0.9}}))
        p(mock.patch.object(sanity, "check",
                            lambda image, text, tags=None, **k: {"readable": readable, "bad": list(bad), "avoid": []}))
        d = Path(self.enterContext(TemporaryDirectory(dir="/dev/shm")))
        st = Studio(FakeWords(), FakePainter(), d)
        said = []
        _prompt, path = st.draw("赤いマフラーの女の子", 1, on_status=said.append, size=(64, 64))
        from atelier.ai.finishers import KEY
        meta = json.loads(Image.open(path).text[KEY])
        from atelier.files import storage
        from atelier.files.library import Library
        lib = Library(d / "lib")
        item = lib.add_work(str(path), meta)
        return said, meta, storage.is_unfinished(path, meta), item

    def test_found_flaw_is_unfinished(self):
        said, meta, unfinished, item = self.draw(["余分な腕"])
        self.assertTrue(any("途中" in s for s in said), said)
        self.assertFalse(meta["passed"])
        self.assertTrue(unfinished, meta)
        self.assertTrue(item["unfinished"], item)

    def test_clean_is_not_unfinished(self):
        _said, meta, unfinished, item = self.draw([])
        self.assertTrue(meta["passed"], meta)
        self.assertFalse(unfinished)
        self.assertFalse(item["unfinished"])

    def test_unchecked_without_flaw_is_not_marked_as_flawed(self):
        # 検品できなかっただけの絵は通ったことにしない（passed は偽）が、崩れの確かな絵の印は付けない
        _said, meta, unfinished, item = self.draw([], readable=False)
        self.assertFalse(meta["passed"])
        self.assertFalse(unfinished)


if __name__ == "__main__":
    unittest.main()
