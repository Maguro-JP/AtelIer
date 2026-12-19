"""一発描画は、PNG を書けてから「保存しました」を出す（#511）。書けなかったときは、保存できなかったと分かる文を出す"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai.engine import Studio  # noqa: E402
from atelier.files import storage  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


class SaveOrderTest(unittest.TestCase):
    def test_failed_write_does_not_say_saved(self):
        with TemporaryDirectory() as d:
            said = []
            with mock.patch.object(storage, "save_png", side_effect=OSError(28, "No space left on device")):
                with self.assertRaises(OSError):
                    Studio(FakeWords(), FakePainter(), Path(d)).draw("赤いマフラーの子", 7, said.append)
            self.assertFalse([s for s in said if "保存しました" in s], said)
            self.assertTrue([s for s in said if "保存できませんでした" in s], said)
            self.assertEqual(list(Path(d).rglob("*.png")), [])

    def test_saved_after_write(self):
        with TemporaryDirectory() as d:
            said, order = [], []
            real = storage.save_png

            def spy(*a, **kw):
                order.append(("write", len(said)))
                return real(*a, **kw)
            with mock.patch.object(storage, "save_png", side_effect=spy):
                _prompt, path = Studio(FakeWords(), FakePainter(), Path(d)).draw("赤いマフラーの子", 7, said.append)
            self.assertTrue(path.exists())
            done = [i for i, s in enumerate(said) if "保存しました" in s]
            self.assertTrue(done, said)
            self.assertGreaterEqual(done[0], order[0][1])   # 書いたあとに出す


if __name__ == "__main__":
    unittest.main()
