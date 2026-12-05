"""軽い拡大の重みが壊れていても、別の重みでやり直す経路を確かめる。"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest import mock

from atelier.ai import upscale


class StartedLoadingFallback(Exception):
    """重みを開いた所までで止める。画素を作る模型本体はこの試験に要らない。"""


class FallbackWeightsTest(unittest.TestCase):
    def test_fetches_missing_fallback_even_with_a_compact_file(self):
        with TemporaryDirectory() as temp:
            compact, weights = (Path(temp) / name for name in ("compact.pth", "fallback.pth"))
            compact.write_bytes(b"broken compact")
            served = Path(temp) / "served.pth"
            served.write_bytes(b"fallback data")

            def read(path, **kwargs):
                self.assertEqual(path, weights)
                self.assertEqual(path.read_bytes(), b"fallback data")
                raise StartedLoadingFallback()

            torch = ModuleType("torch")
            torch.load = mock.Mock(side_effect=read)
            torch.nn = ModuleType("torch.nn")
            torch.nn.Module = object
            torch.nn.functional = ModuleType("torch.nn.functional")
            modules = {"torch": torch, "torch.nn": torch.nn, "torch.nn.functional": torch.nn.functional}

            with mock.patch.multiple(upscale, COMPACT=compact, WEIGHTS=weights, URL=served.as_uri(),
                                     UPSCALE=Path(temp), _NET=[]), \
                    mock.patch.object(upscale, "_compact", side_effect=ValueError("broken compact")), \
                    mock.patch.object(upscale, "fetch", wraps=upscale.fetch) as fetch, \
                    mock.patch("atelier.ai.memory_budget.exclusive"), mock.patch.dict(sys.modules, modules):
                self.assertTrue(upscale.ready())   # 軽い網のファイルがあるだけでは予備の網は用意されていない
                with self.assertRaises(StartedLoadingFallback):
                    upscale.first()
                fetch.assert_called_once_with()
                torch.load.assert_called_once_with(weights, map_location="cpu", weights_only=True)
            self.assertEqual(compact.read_bytes(), b"broken compact")
