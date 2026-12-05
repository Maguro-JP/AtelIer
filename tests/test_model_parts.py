"""描く部品（torch、diffusers）の無い機械でも試験が流れる仕組み（tests/model_parts.py、tests/stubs）を確かめる。

前は部品の無い機械（Actions の regression、手元の Linux）で 21 ファイルを丸ごと飛ばし、赤ペン・レイヤー・言葉・欄の試験が
変更を確かめる所のどこでも流れていなかった。空の部品は「置いてある」とだけ読ませ、本物としては数えない。
ここが崩れると、空の部品の機械で本物の模型を読みに行くか、また丸ごと飛ばす形に戻る"""
import contextlib
import importlib
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests import model_parts

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("run_tests", ROOT / "scripts" / "run_tests.py")
run_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_tests)


@contextlib.contextmanager
def only_empty_parts():
    """空の部品だけが見える機械と同じにする（本物を入れた機械でも、空の部品を先に見つける）。出たら元に戻す"""
    kept = {k: v for k, v in sys.modules.items() if k.split(".")[0] in model_parts.NAMES}
    with mock.patch.object(sys, "path", [str(model_parts.STUBS)] + sys.path), mock.patch.dict(sys.modules):
        for k in kept:
            del sys.modules[k]
        importlib.invalidate_caches()
        yield
    importlib.invalidate_caches()


class EmptyPartsTest(unittest.TestCase):
    def test_empty_parts_are_found_but_not_real(self):
        with only_empty_parts():
            for name in model_parts.NAMES:
                self.assertIsNotNone(importlib.util.find_spec(name), f"空の {name} が見つからない")
                self.assertFalse(model_parts.real(name), f"空の {name} を本物と数えた")
            self.assertFalse(model_parts.have_real())

    def test_app_check_sees_parts_with_empty_parts(self):
        """アプリの入り口の確かめ（engine.check）が、空の部品で「部品はある」と答え、偽の描き手の確かめまで進む"""
        from atelier.ai import engine

        class Ready:
            model = "fake"

            def ready(self):
                return True
        with only_empty_parts():
            got = engine.check(Ready(), Ready())
        self.assertTrue(got["torch"], got)
        self.assertTrue(got["image"], got)
        self.assertEqual(got["reason"], "")

    def test_empty_parts_have_no_contents(self):
        """空の部品に中身を足さない。中身を使う所が、空の部品のまま通ったことにならないようにする"""
        with only_empty_parts():
            torch = importlib.import_module("torch")
            diffusers = importlib.import_module("diffusers")
            self.assertEqual([n for n in vars(torch) if not n.startswith("__")], [])
            self.assertEqual([n for n in vars(diffusers) if not n.startswith("__")], [])

    def test_assume_installed_is_undone_after_the_module(self):
        """足した空の部品は、そのファイルの試験が終わったら外す（1 つの処理でほかのファイルを続けて流しても残らない）"""
        path = list(sys.path)
        with mock.patch.object(model_parts, "have_real", return_value=False):   # 本物を入れた機械でも、無い機械の道を通す
            model_parts.assume_installed()
            self.assertEqual(sys.path, path + [str(model_parts.STUBS)])   # 最後に足す（本物を隠さない）
            model_parts.assume_installed()
            self.assertEqual(sys.path.count(str(model_parts.STUBS)), 1)   # 2 度呼んでも 1 つ
        unittest.doModuleCleanups()   # ファイルの試験が終わったときに unittest が呼ぶ片付け
        self.assertEqual(sys.path, path)

    def test_real_parts_are_left_alone(self):
        with mock.patch.object(model_parts, "have_real", return_value=True):
            path = list(sys.path)
            model_parts.assume_installed()
            self.assertEqual(sys.path, path)

    def test_installed_part_counts_as_real(self):
        """入れてある部品は本物と数え、無い部品は数えない（何でも「無い」と答えると、本物を入れた機械で本物の試験が飛ぶ）"""
        self.assertTrue(model_parts.real("numpy"))
        self.assertFalse(model_parts.real("no_such_part_for_atelier_tests"))


class RunnerTest(unittest.TestCase):
    def test_runner_does_not_count_empty_parts_as_models(self):
        """空の部品を本物と読むと、本物の部品が要る物まで「流せる」と判定する"""
        with only_empty_parts():
            self.assertFalse(run_tests.have_models())

    def test_no_file_is_skipped_whole(self):
        self.assertEqual(run_tests.needs_models(), set(),
                         "tests/needs_models.txt にファイルを足すと、そのファイルの試験が部品の無い機械のどこでも流れなくなる。"
                         "部品の有無だけが要るなら setUpModule で model_parts.assume_installed()、"
                         "本物の中身を使う試験にだけ model_parts.needs_real を付ける")


if __name__ == "__main__":
    unittest.main()
