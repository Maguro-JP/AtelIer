"""2 段の仕上げは、Union を読むために並べ直した一時のフォルダーを残さない。

promax の重みは別の名前で置かれているので、load_render は読める名前のフォルダーを一時の置き場に作る。
前は読んだあとも消さず、仕上げの 1 回ごとに 1 つ残った。リンクを作れない機械（権限の無い Windows）では、
重みの写し（約 2.5GB）がそのたびに残った。

模型の部品（torch、diffusers）は偽物に替え、重みは小さなファイルにする。一時の置き場は試験ごとの空のフォルダーに向け、
残った物をそのまま数える。仕上げを別の処理で動かす道（run_stages、draw）は、本物の処理を起こして止める所まで通す。"""
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WEIGHTS = b"w" * 65536

# 仕上げの処理の代わり。模型の部品だけを偽物に替え、load_render は本物を呼ぶ
CHILD = r'''
import os
import shutil
import sys
import time
import types

mode, hub, root = sys.argv[1:4]
sys.path.insert(0, root)


class Union:
    @staticmethod
    def from_pretrained(d, torch_dtype=None):
        if mode == "held":   # 重みを読んでいる途中（止められるまで終わらない）
            print("仕上げ 読んでいます", flush=True)
            time.sleep(300)
        return object()


class Pipe:
    @staticmethod
    def from_pretrained(model, **kw):
        return object()


torch = types.ModuleType("torch")
torch.cuda = types.SimpleNamespace(is_available=lambda: False)
diffusers = types.ModuleType("diffusers")
diffusers.ControlNetUnionModel, diffusers.StableDiffusionXLControlNetUnionPipeline = Union, Pipe
sys.modules.update(torch=torch, diffusers=diffusers)
import huggingface_hub
huggingface_hub.hf_hub_download = lambda repo, name, cache_dir=None: os.path.join(hub, name)
from atelier.ai import engine, two_stage
engine.cpu_dtype, engine.dtype_note = (lambda gb: "f32"), (lambda dtype: "")


def no_link(src, dst):
    raise OSError(1314, "no privilege")


os.symlink = no_link   # 権限の無い Windows と同じく、重みを写す道を通す
if mode == "refused":   # Windows は、処理が開いて読んでいる間の写しを消せない
    shutil.rmtree = lambda path, *a, **k: None
two_stage.load_render("render")
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="atelier-two-stage-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.hub = self.root / "hub"   # 取ってある模型の置き場の代わり
        self.hub.mkdir()
        (self.hub / "config_promax.json").write_text("{}", encoding="utf-8")
        self.weights = self.hub / "diffusion_pytorch_model_promax.safetensors"
        self.weights.write_bytes(WEIGHTS)
        self.tmp = self.root / "tmp"   # 一時の置き場。ここに残った物を数える
        self.tmp.mkdir()
        for p in (mock.patch.object(tempfile, "tempdir", str(self.tmp)),
                  mock.patch.dict(os.environ, {"TMPDIR": str(self.tmp), "TEMP": str(self.tmp), "TMP": str(self.tmp)})):
            p.start()
            self.addCleanup(p.stop)

    def left(self):
        return sorted(str(p.relative_to(self.tmp)) for p in self.tmp.rglob("*"))


class LoadRenderTest(Base):
    def load(self, times=1, symlink=None, fail=None):
        """load_render を times 回呼び、Union を読む所に渡ったフォルダーの中身を返す"""
        from atelier.ai import engine, two_stage
        seen = []

        class Union:
            @staticmethod
            def from_pretrained(d, torch_dtype=None):
                at = Path(d) / "diffusion_pytorch_model.safetensors"
                seen.append({"config": (Path(d) / "config.json").read_text(encoding="utf-8"), "weights": at.read_bytes(),
                             "link": at.is_symlink()})
                if fail:
                    raise fail
                return object()

        class Pipe:
            @staticmethod
            def from_pretrained(model, **kw):
                return types.SimpleNamespace(model=model, controlnet=kw["controlnet"])
        torch = types.ModuleType("torch")
        torch.cuda = types.SimpleNamespace(is_available=lambda: False)
        diffusers = types.ModuleType("diffusers")
        diffusers.ControlNetUnionModel, diffusers.StableDiffusionXLControlNetUnionPipeline = Union, Pipe
        patches = [mock.patch.dict(sys.modules, {"torch": torch, "diffusers": diffusers}),
                   mock.patch("huggingface_hub.hf_hub_download", lambda repo, name, cache_dir=None: str(self.hub / name)),
                   # 読む型は CPU の速さを別の処理で測って決める。ここで確かめる中身ではないので決め打ちにする
                   mock.patch.object(engine, "cpu_dtype", lambda gb: "f32"), mock.patch.object(engine, "dtype_note", lambda dtype: "")]
        if symlink is not None:
            patches.append(mock.patch("os.symlink", side_effect=symlink))
        for p in patches:
            p.start()
        try:
            for _ in range(times):
                two_stage.load_render("render")
        finally:
            for p in reversed(patches):
                p.stop()
        return seen

    def test_nothing_left_when_links_cannot_be_made(self):
        seen = self.load(times=2, symlink=OSError(1314, "no privilege"))
        # 読むときには、読める名前の 2 つがそろっている（読む前に消していない）
        self.assertEqual([(s["config"], s["weights"] == WEIGHTS, s["link"]) for s in seen], [("{}", True, False)] * 2)
        self.assertEqual(self.left(), [], "重みの写しが一時の置き場に残っています")
        self.assertEqual(self.weights.read_bytes(), WEIGHTS)

    def test_nothing_left_with_links_and_weights_stay(self):
        seen = self.load(times=2)
        self.assertEqual([s["weights"] == WEIGHTS for s in seen], [True, True])
        self.assertEqual(self.left(), [], "並べ直したフォルダーが一時の置き場に残っています")
        # リンクを消しても、取ってある模型の重みは消えない
        self.assertEqual(self.weights.read_bytes(), WEIGHTS)

    def test_nothing_left_when_reading_fails(self):
        with self.assertRaises(RuntimeError):
            self.load(symlink=OSError(1314, "no privilege"), fail=RuntimeError("読めない"))
        self.assertEqual(self.left(), [])
        self.assertEqual(self.weights.read_bytes(), WEIGHTS)


class FinishProcessTest(Base):
    """仕上げを別の処理で動かす道。処理が自分で消せなかった物も、処理が終わったあとに残さない"""

    def setUp(self):
        super().setUp()
        self.child = self.root / "finish_child.py"
        self.child.write_text(CHILD, encoding="utf-8")
        self.keep = self.root / "keep"
        self.keep.mkdir()
        (self.keep / "1-composition.png").write_bytes(b"png")   # 構図は描いてある（構図の段はとばす）

    def children(self, mode):
        """finish の処理だけを、模型の部品を偽物にした処理に替える（処理を起こす・出力を読む・止めるは本物）"""
        real = subprocess.Popen

        def popen(args, **kw):
            if "finish" in args:
                args = [sys.executable, "-u", str(self.child), mode, str(self.hub), str(ROOT)]
            proc = real(args, **kw)

            def end():   # 試験が途中で落ちても、起こした処理を残さない
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                if proc.stdout:
                    proc.stdout.close()
            self.addCleanup(end)
            return proc
        return mock.patch("subprocess.Popen", popen)

    def test_run_stages_leaves_nothing(self):
        from atelier.ai import two_stage
        with self.children("ends"):
            two_stage.run_stages("s", "t", 1, "c", "r", (8, 8), self.keep, two_stage.VARIANTS[0], say=lambda m: None)
        self.assertEqual(self.left(), [])

    def test_run_stages_leaves_nothing_when_stopped_while_reading(self):
        from atelier.ai import two_stage
        said = []
        with self.children("held"), self.assertRaises(InterruptedError):
            two_stage.run_stages("s", "t", 1, "c", "r", (8, 8), self.keep, two_stage.VARIANTS[0], say=said.append,
                                 stopped=lambda: "仕上げ 読んでいます" in said)
        self.assertIn("仕上げ 読んでいます", said)   # 読んでいる途中で止めた
        self.assertEqual(self.left(), [], "止めた仕上げの処理の写しが一時の置き場に残っています")

    def test_run_stages_leaves_nothing_when_process_cannot_remove(self):
        from atelier.ai import two_stage
        with self.children("refused"):
            two_stage.run_stages("s", "t", 1, "c", "r", (8, 8), self.keep, two_stage.VARIANTS[0], say=lambda m: None)
        self.assertEqual(self.left(), [], "処理が消せなかった写しが一時の置き場に残っています")

    def test_draw_leaves_nothing_when_process_cannot_remove(self):
        from atelier.ai import two_stage
        with self.children("refused"):
            two_stage.draw("s", "t", 1, "c", "r", (8, 8), say=lambda m: None, keep=self.keep, stage="finish")
        self.assertEqual(self.left(), [], "処理が消せなかった写しが一時の置き場に残っています")
        self.assertEqual(self.weights.read_bytes(), WEIGHTS)


if __name__ == "__main__":
    unittest.main()
