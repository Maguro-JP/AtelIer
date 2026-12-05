"""途中で切れた取得と、1 つのファイルの模型のために借りた設定だけの元の模型を、模型の管理が「取得済み」として並べない試験。

Hugging Face の取得は小さい設定（model_index.json、部品の config.json、tokenizer）が先にそろい、数 GB の重みは後から来る。
model_index.json があるだけで手元にあると数えると、重みの無い模型に「使う」が出て描けず、続きから取る「取る」も消えていた。
1 つのファイルの模型は、元の模型（SDXL 1.0 など）から設定と tokenizer だけを借りるので、借りた元の模型も同じく並んでいた。
"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ANIMAGINE = "cagliostrolab/animagine-xl-4.0"
SDXL_BASE = "stabilityai/stable-diffusion-xl-base-1.0"
# diffusers の SDXL の model_index.json と同じ並び。重みの要る部品は text_encoder、text_encoder_2、unet、vae の 4 つ
INDEX = {"_class_name": "StableDiffusionXLPipeline", "_diffusers_version": "0.30.0", "force_zeros_for_empty_prompt": True,
         "feature_extractor": [None, None], "image_encoder": [None, None],
         "scheduler": ["diffusers", "EulerDiscreteScheduler"], "text_encoder": ["transformers", "CLIPTextModel"],
         "text_encoder_2": ["transformers", "CLIPTextModelWithProjection"], "tokenizer": ["transformers", "CLIPTokenizer"],
         "tokenizer_2": ["transformers", "CLIPTokenizer"], "unet": ["diffusers", "UNet2DConditionModel"],
         "vae": ["diffusers", "AutoencoderKL"]}
WEIGHTS = {"text_encoder": "model.safetensors", "text_encoder_2": "model.safetensors",
           "unet": "diffusion_pytorch_model.safetensors", "vae": "diffusion_pytorch_model.safetensors"}


def _snapshot(hub: Path, repo: str, weights=()) -> Path:
    """取得の初めにそろう設定を置き、weights に挙げた部品だけ重みを置く（取得が途中で切れた形）"""
    snap = hub / ("models--" + repo.replace("/", "--")) / "snapshots" / "rev"
    snap.mkdir(parents=True)
    (snap / "model_index.json").write_text(json.dumps(INDEX), encoding="utf-8")
    for part in ("scheduler", "text_encoder", "text_encoder_2", "tokenizer", "tokenizer_2", "unet", "vae"):
        (snap / part).mkdir()
        (snap / part / ("scheduler_config.json" if part == "scheduler" else "config.json")).write_text("{}", encoding="utf-8")
    for part in weights:
        (snap / part / WEIGHTS[part]).write_bytes(b"w" * 8)
    return snap


class PartialFetchListTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        self.hub = d / "huggingface"
        self.hub.mkdir()
        from atelier.models import manager
        self.patches = [mock.patch.dict(os.environ, {"ATELIER_HOME": str(d)}),
                        mock.patch.object(manager, "HUB", self.hub),
                        mock.patch.object(manager, "GGUF", d / "gguf"),
                        mock.patch.object(manager, "OWN_LLM", d / "none"),
                        mock.patch("atelier.models.catalog.manual_images", lambda: []),
                        mock.patch("atelier.files.paths.llm_dirs", lambda: [])]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def _images(self):
        from atelier.models import manager
        return [i.name for i in manager.installed() if i.kind == "image"]

    def _dialog(self):
        from PySide6.QtCore import QSettings
        from atelier.app.settings import Settings
        from atelier.models import manager
        return manager.ModelManager(Settings(QSettings(str(Path(self.tmp.name) / "s.ini"), QSettings.IniFormat)))

    def _row(self, dlg, repo):
        rows = [w for w in (dlg.list.itemAt(i).widget() for i in range(dlg.list.count()))
                if w is not None and getattr(w, "model", None) is not None and w.model.repo == repo]
        return rows[0] if rows else None

    def _buttons(self, row):
        from PySide6.QtWidgets import QPushButton
        return [b.text() for b in row.findChildren(QPushButton)]

    def test_fetch_cut_before_weights_offers_fetch_instead_of_use(self):
        from PySide6.QtWidgets import QLabel
        _snapshot(self.hub, ANIMAGINE)
        self.assertNotIn("Animagine XL 4.0", self._images())
        row = self._row(self._dialog(), ANIMAGINE)
        self.assertIsNotNone(row)
        self.assertEqual(self._buttons(row), ["取る"])                  # 続きから取れる入口を出す
        self.assertNotIn("取得済み", row.findChildren(QLabel)[1].text())
        self.assertIn("まだ取っていません", row.toolTip())

    def test_fetch_cut_while_the_largest_part_is_coming_is_not_listed(self):
        # 小さい部品の重みが先にそろい、数 GB の unet が来る前に切れた形
        _snapshot(self.hub, ANIMAGINE, weights=("text_encoder", "text_encoder_2", "vae"))
        self.assertNotIn("Animagine XL 4.0", self._images())
        self.assertEqual(self._buttons(self._row(self._dialog(), ANIMAGINE)), ["取る"])

    def test_borrowed_settings_of_base_model_are_not_listed_as_that_model(self):
        # 1 つのファイルの SDXL 模型のために、元の模型から設定と tokenizer だけを借りた形（重みは無い）
        _snapshot(self.hub, SDXL_BASE)
        self.assertNotIn("SDXL 1.0", self._images())
        dlg = self._dialog()
        self.assertNotIn(SDXL_BASE, [m.repo for m in dlg._have_models()])   # 役目ごとの編成の選択にも出さない
        self.assertIsNone(self._row(dlg, SDXL_BASE))                       # 外した模型なので、手元に無ければ並べない

    def test_complete_fetch_is_listed_and_usable(self):
        from PySide6.QtWidgets import QLabel
        _snapshot(self.hub, ANIMAGINE, weights=tuple(WEIGHTS))
        self.assertIn("Animagine XL 4.0", self._images())
        row = self._row(self._dialog(), ANIMAGINE)
        self.assertEqual(self._buttons(row), ["使う"])
        self.assertIn("取得済み", row.findChildren(QLabel)[1].text())


if __name__ == "__main__":
    unittest.main()
