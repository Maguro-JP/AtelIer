"""途中で切れた取得と、1 つのファイルの模型のために借りた設定だけの元の模型を、模型の管理が「取得済み」として並べない試験。

Hugging Face の取得は小さい設定（model_index.json、部品の config.json、tokenizer）が先にそろい、数 GB の重みは後から来る。
model_index.json があるだけで手元にあると数えると、重みの無い模型に「使う」が出て描けず、続きから取る「取る」も消えていた。
1 つのファイルの模型は、元の模型（SDXL 1.0 など）から設定と tokenizer だけを借りるので、借りた元の模型も同じく並んでいた。
分けて配られた重み（model-00001-of-00003.safetensors など）は、1 つ目だけ来た途中でも「重みがある」と見えていた。
1 つのファイルの模型も、借りる設定が来る前に切れると、ファイルがあるだけで取得済みに並んでいた。
途中まで取った物は、続きから取る「取る」と、取った分を消す「削除」の両方を出す（取得済みから外しても、消す入口は無くさない）。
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
ZIMAGE = "Tongyi-MAI/Z-Image-Turbo"
# Z-Image Turbo の model_index.json の並び。transformer と text_encoder は 3 つに分けて配られている（Hugging Face の置き場の形）
ZIMAGE_INDEX = {"_class_name": "ZImagePipeline", "_diffusers_version": "0.36.0",
                "scheduler": ["diffusers", "FlowMatchEulerDiscreteScheduler"], "text_encoder": ["transformers", "Qwen3Model"],
                "tokenizer": ["transformers", "Qwen2Tokenizer"], "transformer": ["diffusers", "ZImageTransformer2DModel"],
                "vae": ["diffusers", "AutoencoderKL"]}
ILLUSTRIOUS = "OnomaAIResearch/Illustrious-XL-v1.0/Illustrious-XL-v1.0.safetensors"   # 1 つのファイルの SDXL 模型
OTHER = "someone/other-app-model"   # 目録に無い、ほかのアプリが共有の置き場に取った模型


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


def _sharded(hub: Path, repo: str, index: dict, shards: dict, have: dict) -> Path:
    """分けて配られた重みの置き場。shards は 部品 → (目録のファイル名, 分けた数)。have は 部品 → 置く分けた番号"""
    snap = hub / ("models--" + repo.replace("/", "--")) / "snapshots" / "rev"
    snap.mkdir(parents=True)
    (snap / "model_index.json").write_text(json.dumps(index), encoding="utf-8")
    for part in ("scheduler", "tokenizer", "transformer", "text_encoder", "vae"):
        (snap / part).mkdir()
        (snap / part / ("scheduler_config.json" if part == "scheduler" else "config.json")).write_text("{}", encoding="utf-8")
    (snap / "vae" / "diffusion_pytorch_model.safetensors").write_bytes(b"w" * 8)
    for part, (index_name, n) in shards.items():
        stem = index_name.split(".")[0]
        names = [f"{stem}-{i:05d}-of-{n:05d}.safetensors" for i in range(1, n + 1)]
        weight_map = {f"layer.{i}.weight": name for i, name in enumerate(names)}
        (snap / part / index_name).write_text(json.dumps({"metadata": {}, "weight_map": weight_map}), encoding="utf-8")
        for i in have.get(part, range(1, n + 1)):
            (snap / part / names[i - 1]).write_bytes(b"w" * 8)
    return snap


ZIMAGE_SHARDS = {"transformer": ("diffusion_pytorch_model.safetensors.index.json", 3), "text_encoder": ("model.safetensors.index.json", 3)}


def _single(hub: Path, repo: str) -> Path:
    """1 つのファイルの模型の置き場（Hugging Face の名前は 持ち主/名前、ファイルはその根）"""
    owner, name, file = repo.split("/")
    snap = hub / f"models--{owner}--{name}" / "snapshots" / "rev"
    snap.mkdir(parents=True)
    (snap / file).write_bytes(b"w" * 8)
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

    def _more(self, row):
        """行の「…」の中の項目の名前"""
        return [a.text() for a in row.more.actions() if a.text()]

    def _named_row(self, dlg, name):
        """目録に無い模型の行（model を持たない）を、出している名前で引く"""
        from PySide6.QtWidgets import QLabel
        for w in (dlg.list.itemAt(i).widget() for i in range(dlg.list.count())):
            if w is not None and getattr(w, "model", None) is None and any(l.text() == name for l in w.findChildren(QLabel)):
                return w
        return None

    def _press_delete(self, dlg, row):
        """「…」の「削除」を押し、確かめの問いに「はい」と答える"""
        from PySide6.QtWidgets import QMessageBox
        (act,) = [a for a in row.more.actions() if a.text() == "削除"]
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            act.trigger()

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
        _single(self.hub, ILLUSTRIOUS)
        _snapshot(self.hub, SDXL_BASE)
        self.assertNotIn("SDXL 1.0", self._images())
        self.assertIn("Illustrious XL 1.0", self._images())
        dlg = self._dialog()
        self.assertNotIn(SDXL_BASE, [m.repo for m in dlg._have_models()])   # 役目ごとの編成の選択にも出さない
        self.assertIsNone(self._row(dlg, SDXL_BASE))   # 借りている設定は 1 つのファイルの模型の一部。別の模型として並べず、消させない
        self.assertEqual(self._buttons(self._row(dlg, ILLUSTRIOUS)), ["使う"])

    def test_leftover_borrowed_settings_are_not_usable_but_deletable(self):
        # 借りていた 1 つのファイルの模型を消した後に残った設定。描けないので取得済みにはしないが、消せるようにする
        _snapshot(self.hub, SDXL_BASE)
        self.assertNotIn("SDXL 1.0", self._images())
        dlg = self._dialog()
        self.assertNotIn(SDXL_BASE, [m.repo for m in dlg._have_models()])
        row = self._row(dlg, SDXL_BASE)
        self.assertEqual(self._buttons(row), ["取る"])
        self.assertIn("削除", self._more(row))

    def test_complete_fetch_is_listed_and_usable(self):
        from PySide6.QtWidgets import QLabel
        _snapshot(self.hub, ANIMAGINE, weights=tuple(WEIGHTS))
        self.assertIn("Animagine XL 4.0", self._images())
        row = self._row(self._dialog(), ANIMAGINE)
        self.assertEqual(self._buttons(row), ["使う"])
        self.assertIn("取得済み", row.findChildren(QLabel)[1].text())

    # ---- 分けて配られた重み、途中の物の削除、目録に無い途中の物、1 つのファイルの模型の借りる設定 ----
    def test_only_first_shard_is_not_listed(self):
        # transformer の 3 つに分けた重みのうち、1 つ目だけが来たところで切れた形
        _sharded(self.hub, ZIMAGE, ZIMAGE_INDEX, ZIMAGE_SHARDS, {"transformer": [1]})
        self.assertNotIn("Z-Image Turbo", self._images())
        row = self._row(self._dialog(), ZIMAGE)
        self.assertEqual(self._buttons(row), ["取る"])
        self.assertIn("削除", self._more(row))

    def test_text_encoder_shards_missing_is_not_listed(self):
        _sharded(self.hub, ZIMAGE, ZIMAGE_INDEX, ZIMAGE_SHARDS, {"text_encoder": [1, 3]})
        self.assertNotIn("Z-Image Turbo", self._images())

    def test_all_shards_are_listed_and_usable(self):
        _sharded(self.hub, ZIMAGE, ZIMAGE_INDEX, ZIMAGE_SHARDS, {})
        self.assertIn("Z-Image Turbo", self._images())
        self.assertEqual(self._buttons(self._row(self._dialog(), ZIMAGE)), ["使う"])

    def test_partial_catalog_model_offers_delete_and_deletes_it(self):
        from atelier.models import manager
        snap = _snapshot(self.hub, ANIMAGINE, weights=("text_encoder", "text_encoder_2", "vae"))
        dlg = self._dialog()
        row = self._row(dlg, ANIMAGINE)
        self.assertEqual(self._buttons(row), ["取る"])     # 続きから取る入口
        self.assertIn("削除", self._more(row))            # 途中まで取った数 GB を消す入口
        from PySide6.QtWidgets import QLabel
        self.assertIn("途中まで", row.findChildren(QLabel)[1].text())
        with mock.patch.object(manager.ModelManager, "_changed", lambda _self: None):
            self._press_delete(dlg, row)
        self.assertFalse(snap.exists(), dlg.status.text())
        self.assertIn("消しました", dlg.status.text())

    def test_partial_hub_folder_outside_catalog_offers_fetch_and_delete(self):
        snap = _snapshot(self.hub, OTHER, weights=("text_encoder", "text_encoder_2", "vae"))
        self.assertNotIn("other-app-model", self._images())
        dlg = self._dialog()
        row = self._named_row(dlg, "other-app-model")
        self.assertIsNotNone(row)                          # 行ごと消さない（消す入口が無くなる）
        self.assertEqual(self._buttons(row), ["取る", "削除"])
        from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton
        self.assertFalse(any("取得済み" in l.text() for l in row.findChildren(QLabel)))
        fetched = []
        with mock.patch.object(dlg, "fetch", lambda m: fetched.append(m)):
            next(b for b in row.findChildren(QPushButton) if b.text() == "取る").click()
        self.assertEqual([(m.hub, m.family) for m in fetched], [(OTHER, "sdxl")])   # 置き場の model_index.json の世代で取る
        from atelier.models import manager
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                mock.patch.object(manager.ModelManager, "_changed", lambda _self: None):
            next(b for b in row.findChildren(QPushButton) if b.text() == "削除").click()
        self.assertFalse(snap.exists(), dlg.status.text())

    def test_single_file_without_borrowed_settings_is_not_listed(self):
        # 1 つのファイルは来たが、読むのに借りる SDXL 1.0 の設定を取る前に切れた形
        _single(self.hub, ILLUSTRIOUS)
        self.assertNotIn("Illustrious XL 1.0", self._images())
        dlg = self._dialog()
        self.assertNotIn(ILLUSTRIOUS, [m.repo for m in dlg._have_models()])
        row = self._row(dlg, ILLUSTRIOUS)
        self.assertEqual(self._buttons(row), ["取る"])
        self.assertIn("削除", self._more(row))

    def test_single_file_with_borrowed_settings_cut_midway_is_not_listed(self):
        # 借りる設定の取得が、model_index.json の後で切れた形（unet と vae の設定がまだ無い）
        _single(self.hub, ILLUSTRIOUS)
        snap = _snapshot(self.hub, SDXL_BASE)
        for part in ("unet", "vae"):
            (snap / part / "config.json").unlink()
        self.assertNotIn("Illustrious XL 1.0", self._images())

    def test_delete_partial_single_file_keeps_its_folder_mates(self):
        # 同じ置き場の diffusers の Animagine XL 4.0 は取り終え、1 つのファイルの Opt は借りる設定が無い。Opt を消しても 4.0 は残す
        from atelier.models import manager
        snap = _snapshot(self.hub, ANIMAGINE, weights=tuple(WEIGHTS))
        (snap / "animagine-xl-4.0-opt.safetensors").write_bytes(b"o" * 8)
        opt = [i for i in manager.installed() if i.key == ANIMAGINE + "/animagine-xl-4.0-opt.safetensors"]
        self.assertEqual([i.kind for i in opt], ["partial"])
        manager.delete(opt[0])
        self.assertFalse((snap / "animagine-xl-4.0-opt.safetensors").exists())
        self.assertIn("Animagine XL 4.0", self._images())


if __name__ == "__main__":
    unittest.main()
