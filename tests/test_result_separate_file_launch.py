"""設定「AI の結果の置き場」が「別ファイル」のとき、結果を開く子の処理が本当に窓の入口（main_window.main）へ
`--open <絵>` を持って届くか。

前は子に渡す台本が、窓を役目ごとのファイルに分けたあとの results_and_progress.py（入口の無いファイル）を指していた。
子は atelier を読めずにすぐ終わるのに、親は起動できたとして何も知らせず、キャンバスにも置かないので、結果がどこにも出なかった。
引数の末尾（`--open` と絵）だけを見る試験はこれを通したので、ここでは渡した引数のとおりに子を本当に起動して確かめる。
窓そのものは開かない（初めての起動の窓や模型の取得が走るため）。子の処理が main に入った所で、届いた引数を書いて終わらせる。"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

# 子の処理の起動時に読ませる見張り。main_window.py の main に入ったら、届いた引数とファイルを書いてすぐ終わる。
# 子の処理には手を入れず、渡された引数のままで起動する（-m でも台本でも、main に入れば同じに捉える）。
# 環境にもともとある sitecustomize（あれば）も続けて読み、起動の仕方をこの試験のために変えない
WATCH = r'''
import json, os, sys

def _watch(frame, event, arg):
    code = frame.f_code
    if event == "call" and code.co_name == "main" and code.co_filename.replace("\\", "/").endswith("atelier/app/main_window.py"):
        with open(os.environ["ATELIER_TEST_REACHED"], "w", encoding="utf-8") as out:
            json.dump({"file": code.co_filename, "argv": sys.argv[1:]}, out)
        os._exit(0)
    return None

sys.settrace(_watch)

_here = os.path.dirname(os.path.abspath(__file__))
for _d in sys.path:
    _p = os.path.join(_d or os.getcwd(), "sitecustomize.py")
    if os.path.abspath(os.path.dirname(_p)) != _here and os.path.isfile(_p):
        import importlib.util
        _spec = importlib.util.spec_from_file_location("_next_sitecustomize", _p)
        _spec.loader.exec_module(importlib.util.module_from_spec(_spec))
        break
'''


class SeparateFileLaunchTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.old_place = self.w.settings.store.value("result_place")
        self.w.settings.set("output_dir", str(self.d / "out"))
        self.src = self.d / "a.png"
        figure().save(self.src)
        self.w.edit_image(str(self.src))

    def tearDown(self):
        if self.old_place is None:
            self.w.settings.store.remove("result_place")
        else:
            self.w.settings.set("result_place", self.old_place)
        self.w.dirty = False
        self.w.close()
        self.tmp.cleanup()

    def test_child_reaches_window_entry_with_open(self):
        self.w.settings.set("result_place", "別ファイル")
        result = self.d / "r.png"
        Image.new("RGB", (96, 128), (10, 200, 30)).save(result)
        names = [l.name for l in self.w.canvas.layers]
        with mock.patch("PySide6.QtCore.QProcess.startDetached", return_value=(True, 1)) as start:
            placed = self.w.put_result(str(result), "AI の直し 1")
        self.assertFalse(placed)
        self.assertEqual([l.name for l in self.w.canvas.layers], names, "別ファイルなのに今のキャンバスに置きました")
        self.assertTrue(start.called, "別ファイルで開いていません")
        program, args = start.call_args[0][0], list(start.call_args[0][1])
        where = start.call_args[0][2] if len(start.call_args[0]) > 2 else start.call_args[1].get("workingDirectory", "")

        hook = self.d / "hook"
        hook.mkdir()
        (hook / "sitecustomize.py").write_text(WATCH, encoding="utf-8")
        reached = self.d / "reached.json"
        home = self.d / "home"
        home.mkdir()
        env = dict(os.environ)
        env.update({"QT_QPA_PLATFORM": "offscreen", "ATELIER_HOME": str(home), "ATELIER_TEST_REACHED": str(reached),
                    "PYTHONPATH": os.pathsep.join(p for p in (str(hook), os.environ.get("PYTHONPATH", "")) if p)})
        # 作業フォルダーを渡さない起動は、親の作業フォルダーを受け継ぐ。親の作業フォルダーは入れた場所とは限らない
        # （ほかの場所から起動した、ファイルの関連付けで開いた）ので、渡されていなければリポジトリの外で起動する
        cwd = where or str(self.d)
        run = subprocess.run([program, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, errors="replace", timeout=900)
        self.assertTrue(reached.exists(), f"子の処理が窓の入口に届きませんでした（終わりのコード {run.returncode}）\n"
                                          f"引数: {args}\n作業フォルダー: {cwd}\n{run.stderr[-2000:]}")
        got = json.loads(reached.read_text(encoding="utf-8"))
        self.assertEqual(Path(got["file"]).resolve(), (ROOT / "atelier" / "app" / "main_window.py").resolve(),
                         "入れたものとは別の AtelIer を起動しました")
        self.assertEqual(got["argv"][-2:], ["--open", str(result)])


if __name__ == "__main__":
    unittest.main()
