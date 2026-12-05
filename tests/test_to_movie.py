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
        self.thumb = solid(self.keep / "001-02-ラフ画.png", (200, 30, 30))
        self.line = solid(self.keep / "002-04-線画.png", (30, 200, 30))
        self.finish = solid(self.keep / "003-10-仕上げ.png", (30, 30, 200))
        # 並びはわざと崩す。下塗りの絵は無くなったことにし、光源は絵なし
        self.rows = [
            {"phase": "仕上げ", "image": str(self.finish)},
            {"phase": "下塗り", "image": str(self.keep / "gone.png")},
            {"phase": "ラフ画", "image": str(self.thumb)},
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
                         ["ラフ画", "線画", "仕上げ", "完成"])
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
                         ["ラフ画", "線画", "仕上げ"])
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
                         ["ラフ画", "線画", "仕上げ"])

    def test_picture_without_phase_record_is_refused(self):
        src = solid(self.d / "plain.png", (1, 2, 3))
        with self.assertRaises(ValueError):
            to_movie.export_keyframes(src, self.d / "pkg")

    def test_default_out_dir_next_to_picture(self):
        src = self.final_png(self.meta())
        out = to_movie.export_keyframes(src)
        self.assertEqual(out, src.parent / f"{src.stem}-movie")
        self.assertTrue((out / "manifest.json").is_file())


def frame_color(im: Image.Image, i: int):
    im.seek(i)
    return im.convert("RGB").getpixel((1, 1))


def near(pixel, color, tol=24) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(pixel, color))


def frames_of(path: Path):
    with Image.open(path) as im:
        out = []
        for i in range(im.n_frames):
            im.seek(i)
            out.append((im.convert("RGB").copy(), im.info.get("duration")))
        return out, im.info.get("loop")


def mean_jump(a: Image.Image, b: Image.Image) -> float:
    import numpy as np
    return float(np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).mean())


def dark_count(im: Image.Image) -> int:
    import numpy as np
    return int((np.asarray(im.convert("L")) < 100).sum())


class GifExportTest(ExportTest):
    """工程の絵からアニメーション GIF を作る（atelier/ai/to_movie.py の export_gif）。
    既定は工程の絵の列を brush_reveal で筆の順につないだ再構成（"strokes"）で、
    工程写真のスライドショーではないこと。工程が 1 枚しか無い絵は写真を
    つなぐ簡易版（"stages"）に落ち、その旨が返ること。大きさの上限と、
    工程の記録が無い絵を断ることも確かめる"""

    def test_gif_stroke_level_is_continuous_not_slideshow(self):
        src = self.final_png(self.meta(), color=(200, 200, 30))   # 完成は仕上げと違う絵
        out, source = to_movie.export_gif(src, self.d / "process.gif")
        self.assertEqual(source, "strokes")
        frames, loop = frames_of(out)
        self.assertEqual(loop, 0)
        self.assertGreater(len(frames), 6)   # 工程写真 4 枚より多い（筆の途中の絵がある）
        durations = [d for _, d in frames]
        self.assertEqual(durations[:-1], [90] * (len(frames) - 1))
        self.assertEqual(durations[-1], 2000)   # 最後の絵で長く止める
        # 隣り合うフレームの差は、工程写真どうしの差（単色の全面入れ替え）よりずっと小さい
        direct = mean_jump(Image.new("RGB", (16, 24), (200, 30, 30)),
                           Image.new("RGB", (16, 24), (30, 200, 30)))
        jumps = [mean_jump(a, b) for (a, _), (b, _) in zip(frames, frames[1:])]
        self.assertLess(max(jumps), direct / 2)
        # 最初のフレームは白紙に描き始め（全面が最初の工程の色にはなっていない）
        first = frames[0][0]
        self.assertFalse(near(first.getpixel((1, 1)), (200, 30, 30), tol=8)
                         and near(first.getpixel((14, 22)), (200, 30, 30), tol=8))
        # 最後のフレームは完成した絵そのもの
        self.assertTrue(near(frames[-1][0].getpixel((8, 12)), (200, 200, 30)))

    def test_gif_line_grows_partially(self):
        # 線が途中まで引かれたフレームがあること（線画が一気に出ないこと）
        keep = self.keep
        white = Image.new("RGB", (24, 24), (255, 255, 255))
        white.save(keep / "001-02-ラフ画.png")
        lined = white.copy()
        for y in range(10, 14):
            for x in range(24):
                lined.putpixel((x, y), (0, 0, 0))
        lined.save(keep / "002-04-線画.png")
        done = lined.copy()
        for y in range(18, 24):
            for x in range(18, 24):
                done.putpixel((x, y), (200, 30, 30))
        done.save(keep / "003-10-仕上げ.png")
        rows = [{"phase": "ラフ画", "image": str(keep / "001-02-ラフ画.png")},
                {"phase": "線画", "image": str(keep / "002-04-線画.png")},
                {"phase": "仕上げ", "image": str(keep / "003-10-仕上げ.png")}]
        src = self.final_png(self.meta(phases=rows))
        Image.new("RGB", (24, 24), (255, 255, 255)).save(src)   # 記録を埋め直す（大きさ 24×24）
        info = PngImagePlugin.PngInfo()
        info.add_itxt(KEY, json.dumps(self.meta(phases=rows), ensure_ascii=False))
        done.save(src, pnginfo=info)
        out, source = to_movie.export_gif(src, self.d / "process.gif")
        self.assertEqual(source, "strokes")
        frames, _ = frames_of(out)
        full = dark_count(done)
        counts = [dark_count(f) for f, _ in frames]
        self.assertIn(full, counts)                       # 線が全部出る所はある
        self.assertTrue(any(0 < c < full for c in counts))   # 途中まで引かれた所もある
        self.assertEqual(counts[-1], full)                # 最後は完成と一致

    def test_gif_fallback_when_only_one_stage(self):
        rows = [{"phase": "仕上げ", "image": str(self.finish)}]
        src = self.final_png(self.meta(phases=rows), color=(200, 200, 30))
        out, source = to_movie.export_gif(src, self.d / "process.gif")
        self.assertEqual(source, "stages")   # 簡易版であることが返る
        frames, _ = frames_of(out)
        self.assertEqual(len(frames), 2)     # 仕上げ＋完成
        self.assertEqual([d for _, d in frames], [600, 2000])
        self.assertTrue(near(frames[-1][0].getpixel((8, 12)), (200, 200, 30)))

    def test_gif_size_cap(self):
        for name, color in (("001-02-ラフ画.png", (200, 30, 30)),
                            ("002-04-線画.png", (30, 200, 30)),
                            ("003-10-仕上げ.png", (30, 30, 200))):
            Image.new("RGB", (120, 240), color).save(self.keep / name)
        info = PngImagePlugin.PngInfo()
        info.add_itxt(KEY, json.dumps(self.meta(), ensure_ascii=False))
        src = self.d / "20261202-000000-5.png"
        Image.new("RGB", (120, 240), (30, 30, 200)).save(src, pnginfo=info)
        out, _ = to_movie.export_gif(src, self.d / "process.gif", max_size=60)
        with Image.open(out) as im:
            self.assertEqual(im.size, (30, 60))

    def test_gif_picture_without_phase_record_is_refused(self):
        src = solid(self.d / "plain.png", (1, 2, 3))
        with self.assertRaises(ValueError):
            to_movie.export_gif(src, self.d / "process.gif")

    def test_gif_default_out_path_next_to_picture(self):
        src = self.final_png(self.meta())
        out, _ = to_movie.export_gif(src)
        self.assertEqual(out, src.parent / f"{src.stem}-process.gif")
        self.assertTrue(out.is_file())


def band(path: Path, color, size=(24, 24), vertical=True, lo=10, hi=14) -> Path:
    """白い絵に色の帯を 1 本引いた絵（アタリの線・ガイドの線の代わり）"""
    im = Image.new("RGB", size, (255, 255, 255))
    for a in range(lo, hi):
        for b in range(size[0] if vertical else size[1]):
            im.putpixel((a, b) if vertical else (b, a), color)
    im.save(path)
    return path


def color_count(im: Image.Image, color, tol=30) -> int:
    import numpy as np
    a = np.asarray(im.convert("RGB"), np.int16)
    return int((np.abs(a - np.array(color, np.int16)).max(axis=2) <= tol).sum())


class AtariSequenceTest(unittest.TestCase):
    """アタリのある絵の見せ方: 一式も GIF も、白紙から最初にラフ画を筆の順に
    描き、続けてアタリを筆の順に描く。アタリの絵は、土台から起こした色分け
    ガイドのレイヤーが残っていればそちらを使う。ラフ画は白い紙に鉛筆の線の
    絵で、完成に近い絵（色の付いた土台）は序盤のどこにも出ない"""

    GUIDE = (30, 175, 85)    # ガイドの色分けの 1 色（腕=緑）
    ROUGH = (110, 110, 110)  # ラフ画の鉛筆の線の色

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.keep = self.d / ".stages" / "run-phases"
        self.keep.mkdir(parents=True)
        # ラフ画は白い紙に鉛筆の線（灰色の帯）。アタリの帯とは別の所に引く（どの工程の線かを見分けられるように）
        band(self.keep / "001-02-ラフ画.png", self.ROUGH, vertical=True, lo=2, hi=6)
        # アタリの工程の絵は黒い帯、ガイドのレイヤーは緑の帯（どちらが使われたか見分けられるように）
        band(self.keep / "002-03-アタリ.png", (0, 0, 0), vertical=False)
        band(self.keep / "layer-05-アタリ.png", self.GUIDE, vertical=True)
        lined = Image.new("RGB", (24, 24), (255, 255, 255))
        for y in range(10, 14):
            for x in range(24):
                lined.putpixel((x, y), (0, 0, 0))
        for y in range(18, 24):
            for x in range(18, 24):
                lined.putpixel((x, y), (30, 30, 200))
        lined.save(self.keep / "003-04-線画.png")
        done = lined.copy()
        for y in range(0, 6):
            for x in range(0, 6):
                done.putpixel((x, y), (30, 30, 200))
        done.save(self.keep / "004-10-仕上げ.png")
        self.rows = [
            {"phase": "ラフ画", "image": str(self.keep / "001-02-ラフ画.png")},
            {"phase": "アタリ", "image": str(self.keep / "002-03-アタリ.png")},
            {"phase": "線画", "image": str(self.keep / "003-04-線画.png")},
            {"phase": "仕上げ", "image": str(self.keep / "004-10-仕上げ.png")},
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def final_png(self, color=(200, 200, 30)) -> Path:
        path = self.d / "20261202-000000-5.png"
        info = PngImagePlugin.PngInfo()
        meta = {"text": "赤いマフラーの子", "way": "phases",
                "stages": str(self.keep), "phases": self.rows}
        info.add_itxt(KEY, json.dumps(meta, ensure_ascii=False))
        Image.new("RGB", (24, 24), color).save(path, pnginfo=info)
        return path

    def test_package_starts_blank_then_atari_steps(self):
        src = self.final_png()
        out = to_movie.export_keyframes(src, self.d / "pkg")
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        names = [s["name"] for s in manifest["stages"]]
        self.assertEqual(names[0], "白紙")
        # 白紙の次はラフ画（最初に見せる工程の絵）。ラフ画を描き終えてからアタリに入る
        self.assertEqual(names[1], "ラフ画")
        rough_at = [k for k, x in enumerate(names) if x == "ラフ画"]
        self.assertLess(rough_at[-1], names.index("アタリ"))
        pencils = []
        for k in rough_at:
            with Image.open(out / manifest["stages"][k]["file"]) as im:
                pencils.append(color_count(im, self.ROUGH))
                self.assertEqual(color_count(im, self.GUIDE), 0)   # ラフ画の途中にアタリの線は出ない
        self.assertEqual(pencils, sorted(pencils))
        self.assertEqual(pencils[-1], 4 * 24)               # 最後はラフ画の絵そのもの
        self.assertGreaterEqual(names.count("アタリ"), 2)   # アタリは途中の絵に分かれる
        self.assertEqual(names[names.index("アタリ"):][-4:], ["アタリ", "線画", "仕上げ", "完成"])
        self.assertEqual(manifest["final"], "final.png")
        self.assertEqual((out / "final.png").read_bytes(), src.read_bytes())
        # 先頭は白紙そのもの
        with Image.open(out / manifest["stages"][0]["file"]) as im:
            self.assertEqual(color_count(im, (255, 255, 255), tol=0), 24 * 24)
        # アタリの絵はガイドのレイヤー（緑の帯）で、工程の絵（黒い帯）ではない。
        # 緑の画素はアタリの並びの中で増えていき、最後はガイドの全面になる
        atari_files = [s["file"] for s in manifest["stages"] if s["name"] == "アタリ"]
        greens, blacks = [], []
        for f in atari_files:
            with Image.open(out / f) as im:
                greens.append(color_count(im, self.GUIDE))
                blacks.append(color_count(im, (0, 0, 0)))
        self.assertEqual(greens, sorted(greens))
        self.assertEqual(greens[-1], 4 * 24)
        self.assertTrue(any(0 < g < 4 * 24 for g in greens))   # 途中まで描かれたアタリがある
        self.assertEqual(blacks[-1], 0)

    def test_package_without_guide_layer_uses_atari_stage_image(self):
        (self.keep / "layer-05-アタリ.png").unlink()
        src = self.final_png()
        out = to_movie.export_keyframes(src, self.d / "pkg")
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        names = [s["name"] for s in manifest["stages"]]
        self.assertEqual(names[0], "白紙")
        self.assertEqual(names[1], "ラフ画")   # ガイドのレイヤーが無い絵でも、最初に見せるのはラフ画
        last_atari = [s["file"] for s in manifest["stages"] if s["name"] == "アタリ"][-1]
        with Image.open(out / last_atari) as im:
            self.assertEqual(color_count(im, (0, 0, 0)), 4 * 24)   # 工程の絵の黒い帯

    def test_gif_draws_atari_from_blank_and_never_shows_thumbnail(self):
        src = self.final_png()
        out, source = to_movie.export_gif(src, self.d / "process.gif")
        self.assertEqual(source, "strokes")
        frames, _ = frames_of(out)
        self.assertGreater(len(frames), 6)
        # 最初は白紙（描かれた画素が無い）
        self.assertEqual(color_count(frames[0][0], (255, 255, 255), tol=8), 24 * 24)
        # ガイドの緑が、途中まで描かれた状態を経て全面になる
        greens = [color_count(f, self.GUIDE) for f, _ in frames]
        self.assertEqual(max(greens), 4 * 24)
        self.assertTrue(any(0 < g < 4 * 24 for g in greens))
        # ラフ画の鉛筆の線が、アタリより先に、途中まで描かれた状態を経て描き上がる
        pencils = [color_count(f, self.ROUGH) for f, _ in frames]
        first_green = next(k for k, g in enumerate(greens) if g)
        self.assertEqual(max(pencils[:first_green]), 4 * 24)
        self.assertTrue(any(0 < g < 4 * 24 for g in pencils[:first_green]))
        # アタリが描き上がるまでの序盤は、紙の白が大半（完成に近い絵が最初から出ない）
        full_guide = greens.index(4 * 24)
        for f, _d in frames[:full_guide + 1]:
            self.assertGreater(color_count(f, (255, 255, 255)), 24 * 24 // 2)
        # 最後は完成した絵そのもの
        self.assertTrue(near(frames[-1][0].getpixel((8, 12)), (200, 200, 30)))


if __name__ == "__main__":
    unittest.main()
