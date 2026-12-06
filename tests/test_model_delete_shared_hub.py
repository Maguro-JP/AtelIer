"""同じ Hugging Face の置き場（models--持ち主--名前）に 2 つの模型があるとき、選んだ模型のファイルだけを消す試験。

目録には、diffusers の形の模型と 1 つのファイルの模型が同じ置き場を使う組がある（Animagine XL 4.0 と、その Opt）。
前は置き場ごと消していたので、片方を選んで消すと、選んでいないもう片方も一緒に消えていた。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = "cagliostrolab/animagine-xl-4.0"
OPT = "animagine-xl-4.0-opt.safetensors"


def _models():
    from atelier.models.catalog import ImageModel
    full = ImageModel(REPO, "Animagine XL 4.0", "", "", 6.9, 28, 5.0)
    single = ImageModel(f"{REPO}/{OPT}", "Animagine XL 4.0 Opt", "", "", 6.9, 28, 5.0, file=OPT)
    return [full, single]


def _put(d: Path, rel: str, blob: str, data: bytes):
    """Hugging Face の置き場と同じ形で置く。中身は blobs に 1 つ、snapshots からは別名（symlink）で指す"""
    (d / "blobs").mkdir(parents=True, exist_ok=True)
    (d / "blobs" / blob).write_bytes(data)
    link = d / "snapshots" / "rev" / rel
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(os.path.relpath(d / "blobs" / blob, link.parent), link)


def _hub(root: Path, full: bool = True, single: bool = True) -> Path:
    d = root / "huggingface" / ("models--" + REPO.replace("/", "--"))
    if full:
        # 重みの要る部品（unet）を書き、その重みも置く。model_index.json だけでは取得の途中と見て、手元の模型に数えない
        _put(d, "model_index.json", "b-index", b'{"unet": ["diffusers", "UNet2DConditionModel"]}')
        _put(d, "unet/diffusion_pytorch_model.safetensors", "b-unet", b"u" * 10)
    if single:
        _put(d, OPT, "b-opt", b"o" * 10)
        # 1 つのファイルの模型は、読むのに借りる SDXL 1.0 の設定（重みは借りない）までそろって取り終わる。借りる設定が無ければ取得の途中と見る
        base = root / "huggingface" / "models--stabilityai--stable-diffusion-xl-base-1.0"
        _put(base, "model_index.json", "b-base-index", b'{"unet": ["diffusers", "UNet2DConditionModel"]}')
        _put(base, "unet/config.json", "b-base-unet", b"{}")
    (d / "refs").mkdir(parents=True, exist_ok=True)
    (d / "refs" / "main").write_text("rev")
    return d


class SharedHubDeleteTest(unittest.TestCase):
    def _patch(self, d):
        from atelier.models import manager
        return (mock.patch.object(manager, "HUB", Path(d) / "huggingface"),
                mock.patch.object(manager, "GGUF", Path(d) / "gguf"),
                mock.patch.object(manager, "OWN_LLM", Path(d) / "none"),
                mock.patch.object(manager, "catalog_images", _models),
                mock.patch("atelier.models.catalog.manual_images", lambda: []),
                mock.patch("atelier.files.paths.llm_dirs", lambda: []))

    def test_deleting_single_file_model_keeps_diffusers_model_in_same_hub(self):
        """Opt を画面から消しても、使っている最中の 4.0 は残り、降ろされもしない"""
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QMessageBox
        from atelier.app.settings import Settings
        from atelier.models import manager
        QApplication.instance() or QApplication([])
        with TemporaryDirectory() as d:
            hub = _hub(Path(d))
            patches = self._patch(d)
            for p in patches:
                p.start()
            try:
                items = {i.name: i for i in manager.installed() if i.kind == "image"}
                self.assertEqual(sorted(items), ["Animagine XL 4.0", "Animagine XL 4.0 Opt"])
                painter = mock.Mock(model=REPO)
                parent = mock.Mock(studio=mock.Mock(painter=painter))
                dlg = manager.ModelManager(Settings(QSettings(str(Path(d) / "s.ini"), QSettings.IniFormat)))
                with mock.patch.object(dlg, "parent", return_value=parent), \
                        mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                    dlg.ask_delete(items["Animagine XL 4.0 Opt"])
                snap = hub / "snapshots" / "rev"
                self.assertTrue((snap / "model_index.json").exists())
                self.assertTrue((snap / "unet" / "diffusion_pytorch_model.safetensors").exists())
                self.assertFalse((snap / OPT).exists() or (snap / OPT).is_symlink())
                self.assertFalse((hub / "blobs" / "b-opt").exists())     # 消した模型の中身（blob）も残さない
                painter.unload.assert_not_called()
                self.assertEqual([i.name for i in manager.installed() if i.kind == "image"], ["Animagine XL 4.0"])
            finally:
                for p in reversed(patches):
                    p.stop()

    def test_deleting_diffusers_model_keeps_single_file_model_in_same_hub(self):
        from atelier.models import manager
        with TemporaryDirectory() as d:
            hub = _hub(Path(d))
            patches = self._patch(d)
            for p in patches:
                p.start()
            try:
                full = next(i for i in manager.installed() if i.key == REPO)
                manager.delete(full)
                snap = hub / "snapshots" / "rev"
                self.assertTrue((snap / OPT).exists())
                self.assertFalse((snap / "model_index.json").exists() or (snap / "model_index.json").is_symlink())
                self.assertFalse((snap / "unet").exists())
                self.assertFalse((hub / "blobs" / "b-unet").exists())
                self.assertEqual([i.name for i in manager.installed() if i.kind == "image"], ["Animagine XL 4.0 Opt"])
            finally:
                for p in reversed(patches):
                    p.stop()

    def test_deleting_the_only_model_removes_the_whole_hub(self):
        """置き場にほかの模型が無ければ、前と同じく置き場ごと片付ける（空の置き場を残さない）"""
        from atelier.models import manager
        with TemporaryDirectory() as d:
            hub = _hub(Path(d), full=False)
            patches = self._patch(d)
            for p in patches:
                p.start()
            try:
                (only,) = [i for i in manager.installed() if i.kind == "image"]
                manager.delete(only)
                self.assertFalse(hub.exists())
            finally:
                for p in reversed(patches):
                    p.stop()


if __name__ == "__main__":
    unittest.main()
