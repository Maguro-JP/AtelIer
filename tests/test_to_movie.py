"""MovieMaker 用のキーフレーム一式の書き出し（atelier/ai/to_movie.py）。

工程の絵が工程の順に並ぶこと、無くなった工程の絵は飛ばすこと、
最後のキーフレームが完成した絵そのものになること、工程の記録が
無い絵は断ることを確かめる。絵は小さい単色の PNG で作る"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, PngImagePlugin  # noqa: E402

from atelier.ai import to_movie  # noqa: E402
from atelier.ai.finishers import KEY  # noqa: E402


def solid(path: Path, color, size=(16, 24)) -> Path:
    Image.new("RGB", size, color).save(path)
    return path


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.keep = self.d / ".stages" / "run-phases"
        self.keep.mkdir(parents=True)
        self.thumb = solid(self.keep / "001-02-サムネイル.png", (200, 30, 30))
        self.line = solid(self.keep / "002-04-線画.png", (30, 200, 30))
        self.finish = solid(self.keep / "003-10-仕上げ.png", (30, 30, 200))
        # 並びはわざと崩す。下塗りの絵は無くなったことにし、光源は絵なし
        self.rows = [
            {"phase": "仕上げ", "image": str(self.finish)},
            {"phase": "下塗り", "image": str(self.keep / "gone.png")},
            {"phase": "サムネイル", "image": str(self.thumb)},
            {"phase": "光源", "image": None},
            {"phase": "線画", "image": str(self.line)},
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def final_png(self, meta: dict, color=(30, 30, 200)) -> Path:
        path = self.d / "20261202-000000-5.png"
        info = PngImagePlugin.PngInfo()
        info.add_itxt(KEY, json.dumps(meta, ensure_ascii=False))
        Image.new("RGB", (16, 24), color).save(path, pnginfo=info)
        return path

    def meta(self, **kw) -> dict:
        base = {"text": "赤いマフラーの子", "way": "phases",
                "stages": str(self.keep), "phases": self.rows}
        base.update(kw)
        return base

    def test_stages_in_phase_order_missing_skipped(self):
        src = self.final_png(self.meta(), color=(200, 200, 30))   # 完成は仕上げと違う絵
        out = to_movie.export_keyframes(src, self.d / "pkg")
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["format"], "atelier.keyframes.v1")
        self.assertEqual(manifest["request"], "赤いマフラーの子")
        self.assertEqual(manifest["size"], [16, 24])
        self.assertEqual([s["name"] for s in manifest["stages"]],
                         ["サムネイル", "線画", "仕上げ", "完成"])
        for s in manifest["stages"]:
            self.assertTrue((out / s["file"]).is_file(), s["file"])
        self.assertEqual(manifest["final"], "final.png")
        self.assertEqual((out / "final.png").read_bytes(), src.read_bytes())

    def test_final_same_as_last_stage_is_not_duplicated(self):
        # 仕上げの絵に記録を埋めた物を、完成した絵としてそのまま使う（バイト単位で同じ絵）
        info = PngImagePlugin.PngInfo()
        info.add_itxt(KEY, json.dumps(self.meta(), ensure_ascii=False))
        Image.new("RGB", (16, 24), (30, 30, 200)).save(self.finish, pnginfo=info)
        src = self.d / "20261202-000000-5.png"
        src.write_bytes(self.finish.read_bytes())
        out = to_movie.export_keyframes(src, self.d / "pkg")
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in manifest["stages"]],
                         ["サムネイル", "線画", "仕上げ"])
        self.assertTrue(manifest["stages"][-1]["final"])
        self.assertEqual(manifest["final"], manifest["stages"][-1]["file"])
        self.assertFalse((out / "final.png").exists())

    def test_rows_from_phases_json_when_not_embedded(self):
        (self.keep / "phases.json").write_text(
            json.dumps({"phases": self.rows}, ensure_ascii=False), encoding="utf-8")
        src = self.final_png(self.meta(phases=[]))
        out = to_movie.export_keyframes(src, self.d / "pkg")
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in manifest["stages"]][:3],
                         ["サムネイル", "線画", "仕上げ"])

    def test_picture_without_phase_record_is_refused(self):
        src = solid(self.d / "plain.png", (1, 2, 3))
        with self.assertRaises(ValueError):
            to_movie.export_keyframes(src, self.d / "pkg")

    def test_default_out_dir_next_to_picture(self):
        src = self.final_png(self.meta())
        out = to_movie.export_keyframes(src)
        self.assertEqual(out, src.parent / f"{src.stem}-movie")
        self.assertTrue((out / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
