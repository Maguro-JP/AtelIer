"""利用者と同じ大きさ・同じ経路で Pro を 1 枚描き切り、黒い斑点・白い線・段差・塗り残しを数える品質台（Actions の hires-bench）。

前の Pro の試験は、偽の模型と 228×280 の小さな絵だけで確かめていた。画素の数で決め打ちした閾値は、小さな絵では
線や塊の大きさに合っていても、利用者の大きさ（AI の欄の既定 832×1216 の絵を、既定の 1200×1600 のキャンバスへ置く）では
効き方が変わる。ここでは窓をそのまま開き（atelier.app.main_window.Window）、AI の欄の既定の大きさのまま「Pro」で描くを押し、
描き終わるまで待ってから、キャンバスに見えている絵（利用者が見る物）を数える。描く回数・秒で切らない（止めるのは Actions の
時間の上限だけ）。

  QT_QPA_PLATFORM=offscreen python -m atelier.bench.hires_bench 出力の置き場
  python -m atelier.bench.hires_bench --wait 出力の置き場 分   （裏で動かした台を、終わるか「分」が過ぎるまで待ち、記録を流す。Actions 用）
  環境変数: BENCH_MODEL（既定は目録のおすすめ。窓の初めの選びと同じ）、BENCH_PROMPT、BENCH_SEED、
            BENCH_FAKE=1（偽の模型と崩れを返さない偽の検品で流す。手元で経路と数え方を確かめるとき。数字は本物の絵の数字ではない）、
            BENCH_PAUSE_MINUTES・BENCH_CUT_MINUTES（時間の上限の前で途中を残して止める。同じ置き場でもう一度流すと続きから描く。
            atelier/bench/continued.py）、
            BENCH_TOOL_RATE（Pro の道具の再生の速さの倍率。既定 1 は利用者と同じ速さ。絵は変わらず、待つ時間だけが変わる）

数える物（どれも、模型が初めに描いた 1 枚の絵（土台）を同じ大きさに置いた物と比べる。大きさに比例させた物差しで数える）:
- 黒い斑点: 土台より明るさ 100 以上暗い画素の塊のうち、長い辺が短い辺の 1.2% 以下の物（土台に無い黒い点・短い筋）
- 白い線: 人物の中で、土台より 60 以上明るい紙のような画素（明るさ 200 以上、色味 40 以下）のうち、細い所（太さが短い辺の 0.4% 未満）
- 段差: 人物の中で、土台がなめらかな所（勾配が小さい）に、仕上げの絵だけが急な明るさの段を持つ画素
- 塗り残し: 人物の内側（縁から短い辺の 0.5% 内）で、土台は色があるのに仕上げの絵は紙の白のままの画素
絵（final.png、reference.png、印を付けた marks.png、Pro のレイヤーごとの絵）と数字（bench.json）を出力の置き場に残す。
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"
PROMPT = "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer"
W8 = np.array([0.299, 0.587, 0.114], np.float32)

# 物差し（短い辺に対する割合）。どの大きさの絵でも同じ見え方の崩れを同じに数えるため、画素の数で決め打ちしない
SPECK_SHARE = 0.012     # 黒い斑点とみる塊の長い辺の上限（1200 画素で 14 画素。phase_dirt.SPECK_SIDE を、測った絵の大きさ 1200 で割った値）
THIN_SHARE = 0.004      # 白い線とみる太さの上限（1200 画素で 5 画素）
INSIDE_SHARE = 0.005    # 塗り残しを見る人物の内側の幅（1200 画素で 6 画素。縁のにじみを数えない）
SMOOTH_SHARE = 0.0015   # 段差を見る前に、両方の絵をならすぼかし（1200 画素で 1.8 画素。紙の目・筆の粒を段にしない）
STEP_JUMP = 6.0         # 段差: 仕上げの絵の隣どうしの明るさの差がこれ以上（0〜255、ならしたあと）
STEP_CALM = 1.5         # 段差: 土台の隣どうしの明るさの差がこれ以下の所を、なめらかな所とみる
DARK_NEW = 100          # 黒い斑点: 土台より暗い差
WHITE_NEW = 60          # 白い線: 土台より明るい差


def lum_of(rgb: np.ndarray) -> np.ndarray:
    return rgb.astype(np.float32) @ W8


def chroma_of(rgb: np.ndarray) -> np.ndarray:
    a = rgb.astype(np.int16)
    return (a.max(axis=2) - a.min(axis=2)).astype(np.float32)


def figure_mask(ref: np.ndarray) -> np.ndarray:
    """土台で紙でない所（人物と描いた物）の、囲まれた穴を埋めた形"""
    from scipy import ndimage
    paper = (lum_of(ref) >= 235) & (chroma_of(ref) <= 20)
    m = ndimage.binary_fill_holes(~paper)
    return ndimage.binary_opening(m, structure=np.ones((3, 3), bool))


def defects(final: np.ndarray, ref: np.ndarray) -> dict:
    """final（利用者が見る絵）と ref（土台を同じ大きさに置いた絵）の、黒い斑点・白い線・段差・塗り残し。
    どちらも (h, w, 3) の uint8。数と画素の数と、印を付けるための真偽の配列（masks）を返す"""
    from scipy import ndimage
    h, w = final.shape[:2]
    short = min(w, h)
    lf, lr = lum_of(final), lum_of(ref)
    cf, cr = chroma_of(final), chroma_of(ref)
    fig = figure_mask(ref)

    # 黒い斑点: 土台に無い暗い画素の、小さな塊
    dark = lf < lr - DARK_NEW
    lab, n = ndimage.label(dark, structure=np.ones((3, 3), bool))
    longest = max(2, round(SPECK_SHARE * short))
    speck = np.zeros_like(dark)
    speck_n = 0
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        if max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) <= longest:
            speck[sl] |= lab[sl] == i
            speck_n += 1

    # 白い線: 人物の中で、土台より明るい紙のような画素のうち、細い所
    white = fig & (lf >= 200) & (cf <= 40) & (lf > lr + WHITE_NEW)
    r = max(1, round(THIN_SHARE * short / 2))
    thick = ndimage.binary_opening(white, structure=np.ones((2 * r + 1, 2 * r + 1), bool))
    thin = white & ~thick
    _l, thin_n = ndimage.label(thin, structure=np.ones((3, 3), bool))

    # 段差: 土台がなめらかな所に、仕上げの絵だけが急な段を持つ
    s = max(0.5, SMOOTH_SHARE * short)
    gf, gr = ndimage.gaussian_filter(lf, s), ndimage.gaussian_filter(lr, s)
    jump_f = np.maximum(np.abs(np.diff(gf, axis=0, append=gf[-1:])), np.abs(np.diff(gf, axis=1, append=gf[:, -1:])))
    jump_r = np.maximum(np.abs(np.diff(gr, axis=0, append=gr[-1:])), np.abs(np.diff(gr, axis=1, append=gr[:, -1:])))
    step = fig & (jump_f >= STEP_JUMP) & (jump_r <= STEP_CALM)

    # 塗り残し: 人物の内側で、土台に色があるのに仕上げは紙の白
    inner = ndimage.binary_erosion(fig, iterations=max(1, round(INSIDE_SHARE * short)))
    unpainted = inner & (lf >= 240) & (cf <= 12) & ((lr < 215) | (cr > 30))
    _l, unpainted_n = ndimage.label(unpainted, structure=np.ones((3, 3), bool))

    area = max(int(fig.sum()), 1)
    return {"size": [w, h], "figure_px": int(fig.sum()),
            "black_specks": speck_n, "black_speck_px": int(speck.sum()),
            "white_line_pieces": int(thin_n), "white_line_px": int(thin.sum()), "white_px_all": int(white.sum()),
            "step_px": int(step.sum()), "step_share": round(float(step.sum()) / area, 5),
            "unpainted_pieces": int(unpainted_n), "unpainted_px": int(unpainted.sum()),
            "unpainted_share": round(float(unpainted.sum()) / area, 5),
            "rulers": {"speck_longest_px": longest, "thin_radius_px": r, "smooth_sigma_px": round(s, 2)},
            "masks": {"black_speck": speck, "white_line": thin, "step": step, "unpainted": unpainted}}


def canvas_gap(w, canvas) -> dict:
    """キャンバスの見え方と、窓が受けた一番新しい工程の手本の、違う塊（atelier/paint/canvas_confirm.py の基準）。
    黒い斑点・白い線・段差・塗り残しの 4 つは土台と比べるので、手本と違う色の塊（茶色のマフラー、黒い靴）を数えなかった（B-455）"""
    from atelier.paint import canvas_confirm
    from atelier.paint import pro_layers as pro
    last = getattr(w, "_pro_last_target", None)
    if last is None:
        return {"read": False}
    kind, target = last
    placed = pro.fit(target, canvas.size)
    found = canvas_confirm.inspect(kind, canvas, None, placed.convert("RGB"), np.asarray(placed)[..., 3] > 0)
    return {"read": True, "kind": kind, "regions": len(found["regions"]), "px": found["px"],
            "worst": found["regions"][:5], "log": [e["say"] for e in getattr(w, "_pro_confirm", [])][-20:]}


def marks(final: np.ndarray, masks: dict) -> np.ndarray:
    """崩れの所に色を置いた絵（黒い斑点は赤、白い線は青、段差は黄、塗り残しは緑）。人が元の大きさで見て場所を探すため"""
    from scipy import ndimage
    out = (final.astype(np.float32) * 0.55 + 255 * 0.45).astype(np.uint8)
    colors = {"step": (230, 200, 0), "unpainted": (0, 170, 60), "white_line": (0, 90, 255), "black_speck": (255, 0, 0)}
    for key, color in colors.items():
        m = masks[key]
        if key == "black_speck":
            m = ndimage.binary_dilation(m, iterations=2)   # 小さな点も見えるように広げて印を付ける
        out[m] = color
    return out


class FakePainter:
    """偽の模型。どの頼みにも剣士の絵（tests/fixtures）を、頼まれた大きさの白い紙の真ん中に置いて返す。
    描き重ねと囲みの直しは、絵を少しだけ明るくして返す（本物と同じく絵全体を返す。囲みの外を戻すのは Pro の役目）"""
    model = "fake"
    abilities = (True, True)
    steps = 20

    def ready(self):
        return True

    def _picture(self, size):
        from PIL import Image
        w, h = size or (832, 1216)
        src = Image.open(FIXTURE).convert("RGB")
        k = min(w / src.width, h / src.height)
        sw, sh = max(1, round(src.width * k)), max(1, round(src.height * k))
        out = Image.new("RGB", (w, h), "white")
        out.paste(src.resize((sw, sh), Image.LANCZOS), ((w - sw) // 2, (h - sh) // 2))
        return out

    def paint(self, prompt, seed, on_step=None, **kw):
        if on_step:
            on_step(1, 1)
        base = kw.get("base")
        size = kw.get("size") or (base.size if base is not None else None)
        return self._picture(size)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        from PIL import ImageChops
        im = image.convert("RGB")
        return ImageChops.add(im, im.point(lambda _v: 3 + seed % 5))

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        from PIL import ImageChops
        im = image.convert("RGB")
        return ImageChops.add(im, im.point(lambda _v: 5 + seed % 7))


class CleanChecks:
    """偽の検品（BENCH_FAKE=1 のときだけ）。崩れを返さない。体の点は絵の大きさに合わせた決まった位置"""

    @staticmethod
    def request(image, prompt):
        return {"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": []}

    @staticmethod
    def body(image, prompt, tags=None):
        return {"readable": True, "bad": [], "avoid": []}

    @staticmethod
    def points(image):
        w, h = image.size
        return {"readable": True, "points": {"left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15),
                                             "nose": (w * 0.5, h * 0.18), "left_ear": (w * 0.4, h * 0.15),
                                             "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}}

    @staticmethod
    def pose(image):
        return {"readable": True, "bad": [], "map": image}

    @staticmethod
    def hands(image, prompt):
        return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}


class Recorder:
    """描き手を包み、白紙から初めに描いた 1 枚（土台）を取っておく。ほかの呼び出しはそのまま渡す"""

    def __init__(self, painter):
        self.__dict__["_p"] = painter
        self.__dict__["first"] = None
        self.__dict__["keep"] = None    # 裏の描き直しの絵を残す置き場
        self.__dict__["redraws"] = 0    # 前の処理の続きなら、残した絵の数から

    def __getattr__(self, name):
        return getattr(self._p, name)

    def __setattr__(self, name, value):
        setattr(self._p, name, value)

    def paint(self, prompt, seed, *a, **kw):
        im = self._p.paint(prompt, seed, *a, **kw)
        if self.__dict__["first"] is None and kw.get("base") is None and im is not None:
            self.__dict__["first"] = im.convert("RGB").copy()
        return im

    def redraw(self, prompt, seed, image, mask, *a, **kw):
        im = self._p.redraw(prompt, seed, image, mask, *a, **kw)
        if self.keep is not None and im is not None:
            self.__dict__["redraws"] += 1
            self.keep.mkdir(parents=True, exist_ok=True)
            im.save(self.keep / f"{self.redraws:03d}-{kw.get('strength')}.png")
            print("REDRAW", self.redraws, kw.get("strength"), prompt[:80], flush=True)
        return im


def fetch_checkers():
    """本物の検品の部品を先に取る（取らないと検品できず、崩れ 0 と読み違える。phase_bench と同じ物）"""
    from huggingface_hub import snapshot_download
    from atelier.ai import two_stage as twostage
    from atelier.files.paths import HUB
    from atelier.person import hand_check as handcheck
    from atelier.qc import parts as qcparts
    from atelier.qc import request_check as requestcheck
    pose_files = dict(twostage.PARTS)[twostage.POSE]
    for fetch in (lambda: snapshot_download(twostage.POSE, cache_dir=str(HUB), allow_patterns=pose_files),
                  lambda: requestcheck._tagger(True), lambda: handcheck.ensure_models(True), lambda: handcheck.ensure_feet_model(True),
                  lambda: qcparts.fetch(only=["person", "parts"])):
        try:
            fetch()
        except Exception as e:   # noqa: BLE001
            print("検品の部品を取れませんでした:", e, flush=True)


def fetch_painter(model: str):
    """絵の模型を先に取る。窓は手元に無い模型では描き始めない（「模型を取る」を促して止まる）ので、
    Actions の新しい機械では、利用者が「模型を取る」で取ったのと同じ物を先に置く。
    名前の形をしていない物は取りに行かない。取れなければ、どの模型かを言って止める（ほかの模型には替えない。違う模型の数字を残すため）"""
    from huggingface_hub import snapshot_download
    from atelier.files.paths import HUB
    from atelier.models.catalog import SINGLE_BASE, catalog_images, image_model, is_local, single_base_files
    if is_local(model):
        return
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", model, re.ASCII) and all(m.repo != model for m in catalog_images()):
        raise ValueError(f"絵の模型の名前「{model}」が違います。目録の名前か、Hugging Face の「持ち主/名前」を書いてください（BENCH_MODEL）")
    info = image_model(model)
    try:
        snapshot_download(info.hub, cache_dir=str(HUB), **info.files)
        if info.file and info.family in SINGLE_BASE:
            snapshot_download(SINGLE_BASE[info.family], cache_dir=str(HUB), **single_base_files(info.family))
    except Exception as e:   # noqa: BLE001  401 や 404 の写しだけでは、名前の違いか、網の不調かを追えなかった
        raise RuntimeError(f"絵の模型「{model}」を取れませんでした（{type(e).__name__}: {' '.join(str(e).split())[:300]}）") from e


def on_paper(rgba):
    """キャンバスの大きさに置いた透明の余りのある絵を、白い紙の上に置く（窓の紙と同じ）"""
    from PIL import Image
    paper = Image.new("RGB", rgba.size, "white")
    paper.paste(rgba, (0, 0), rgba)
    return paper


def memory_note() -> str:
    """進みの行に添えるメモリ（この処理の RSS と機械の空き）。Actions の機械はメモリを使い切ると、記録も絵も残さずに落ちる
    （hires-bench の 165 分の落ち）。落ちる前の増え方を記録に残す"""
    try:
        import psutil
        rss = psutil.Process().memory_info().rss / 2 ** 30
        avail = psutil.virtual_memory().available / 2 ** 30
        return f"メモリ {rss:.1f} GB（機械の空き {avail:.1f} GB）"
    except Exception as e:   # noqa: BLE001  psutil が無い手元でも、台は止めない
        return f"メモリを測れません（{type(e).__name__}）"


def keep_stages(out: Path, seen: set) -> None:
    """窓が工程ごとに残す絵（studio/.stages の下。点で始まる置き場は artifact に上がらない）を、出来た順に stages/ へ写す。
    機械が途中で落ちても、それまでに出来た工程の絵が、途中で上げる artifact に入る"""
    import shutil
    dest = out / "stages"
    for src in sorted((out / "studio" / ".stages").glob("*/*.png")):
        if src in seen:
            continue
        dest.mkdir(exist_ok=True)
        try:
            shutil.copy2(src, dest / f"{src.parent.name[-14:]}-{src.name}")
            seen.add(src)
        except OSError:
            pass   # 窓が書いている途中の絵は、次の見回りで写す


def wait(out: Path, minutes: float) -> bool:
    """裏で動かした台（Actions の hires-bench が出力の置き場の pid と exit を書く）を、終わるか minutes 分が過ぎるまで待つ。
    待つ間は台の記録（run.log）の新しい行を流す。返すのは、まだ動いているか。台そのものは止めない（回数・秒で切らない）"""
    log, offset_file, done = out / "run.log", out / ".log_offset", out / "exit"
    end = time.time() + minutes * 60

    def flush():
        at = int(offset_file.read_text()) if offset_file.exists() else 0
        if log.exists():
            with log.open("rb") as f:
                f.seek(at)
                chunk = f.read()
            if chunk:
                sys.stdout.write(chunk.decode("utf-8", "replace"))
                sys.stdout.flush()
                offset_file.write_text(str(at + len(chunk)))

    while not done.exists() and time.time() < end:
        flush()
        time.sleep(15)
    flush()
    return not done.exists()


def keep_window(w, key: str, folder: Path) -> None:
    """止めた窓のキャンバスと、どのレイヤーがどの工程の物かを残す。別の処理で再開すると、窓は工程の絵からレイヤーを作り直す
    （アプリを閉じて開き直したときの動き）。数えるのは筆で描いたキャンバスなので、同じ窓で再開したのと同じ形で続ける"""
    import pickle
    from atelier.files import project_file
    live, src, _undo, left, drawn, *_ = (getattr(w, "_pro_paused", None) or {}).get(key) or ({}, {}, None, {}, set())
    at = {kind: next(i for i, x in enumerate(w.canvas.layers) if x is layer) for kind, layer in live.items()}
    folder.mkdir(parents=True, exist_ok=True)
    project_file.save(w.canvas, folder / "window.atelier")
    (folder / "window.pickle").write_bytes(pickle.dumps((at, src, left, drawn)))


def same_window(w, key: str, folder: Path) -> None:
    """keep_window が残したキャンバスを開き、止めた窓でそのまま再開する形にする"""
    import pickle
    from atelier.files import project_file
    at, src, left, drawn = pickle.loads((folder / "window.pickle").read_bytes())   # noqa: S301  前のジョブの同じ台が書いた物だけを読む
    project_file.load(w.canvas, folder / "window.atelier")
    if at:
        w._pro_paused = {key: ({kind: w.canvas.layers[i] for kind, i in at.items()}, src, None, left, drawn)}


def default_model() -> str:
    """窓の初めの選びと同じ、目録のおすすめ（動作を確かめた模型のうち点の一番高い物。first_setup の best_repo）"""
    from atelier.models.catalog import verified_images
    checked = verified_images()
    return checked[0].repo if checked else "cagliostrolab/animagine-xl-4.0"


def count_midway(out: Path, w, mid, first, seconds: float, said: list) -> None:
    """描いている途中の見え方 mid と、その時点の数字を残す（描き終わりを待つ輪から、別のスレッドで呼ぶ）"""
    from atelier.paint import pro_layers as pro
    try:
        mid.save(out / "midway.png")
        if first is None:
            return
        got = defects(np.asarray(mid), np.asarray(on_paper(pro.fit(first, mid.size))))
        got.pop("masks")
        got["canvas_vs_target"] = canvas_gap(w, mid)
        (out / "midway.json").write_text(json.dumps({"minutes": round(seconds / 60, 1), "said": said, "defects": got},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:   # noqa: BLE001  途中の数字が残らなくても台は止めない（理由は記録に出す）
        print(f"途中の数字を残せませんでした: {type(e).__name__}: {e}", flush=True)


def run(out: Path) -> dict:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    out.mkdir(parents=True, exist_ok=True)
    fake = os.environ.get("BENCH_FAKE") == "1"
    prompt = os.environ.get("BENCH_PROMPT", PROMPT)
    seed = int(os.environ.get("BENCH_SEED", "7"))
    model = "fake" if fake else (os.environ.get("BENCH_MODEL") or default_model())
    rate = float(os.environ.get("BENCH_TOOL_RATE", "1"))

    import atelier.app.main_window as app   # 起動と同じ順に読む
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PIL import Image
    from unittest import mock
    qapp = QApplication.instance() or QApplication([])
    from atelier.ai import phases
    from atelier.ai.engine import Painter, Studio, Words
    from atelier.app.settings import PRECISE
    from atelier.bench import continued
    from atelier.app.window.image_convert import qimage_to_pil
    from atelier.paint import pro_layers as pro

    if not fake:
        fetch_painter(model)
        fetch_checkers()
    was = continued.before(out)
    continued.keep_here(out)
    paused = continued.key(was)
    painter = Recorder(continued.Timed(FakePainter() if fake else Painter(model)))
    painter.__dict__["keep"] = out / "redraws"
    if paused:   # 数えの比べる相手（土台）と描き直しの番号も、前の処理から続ける
        painter.__dict__["first"] = Image.open(out / "base.png").convert("RGB") if (out / "base.png").exists() else None
        painter.__dict__["redraws"] = len(list((out / "redraws").glob("*.png")))
    studio = Studio(Words(Path("")), painter, out / "studio")
    from atelier import extensions, figure
    extensions.load_entry_points()   # 台に拡張を入れたときは、人物をその部品で描く（窓が付ける）
    print("人物の部品:", figure.in_use() or "本体のまま", flush=True)
    w = app.Window(studio)
    w.settings.set("phase_confirm", 0)   # 工程ごとに聞く窓を出さない（見る人がいない）
    w.tour_first = lambda *a, **k: False
    w._two_parts_asked = True
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)   # 見る人のいない機械で、聞く窓のまま止まらない
    w.choose_way(PRECISE)
    w.mode.setCurrentIndex(0)
    # 種を固定する。前は受け取った種を窓に渡さず、回ごとに違う絵を描いて、版どうしの崩れを比べられなかった
    w.ai_panel.seed.setValue(seed)
    w.ai_panel.seed_lock.setChecked(True)
    w.show()
    qapp.processEvents()
    draw_size = tuple(w.size_pick.currentData())   # AI の欄の既定の大きさ（利用者が初めに描く大きさ）
    canvas_size = tuple(w.canvas.size_px())        # 起動したときのキャンバスの大きさ
    print(f"模型 {model}{'（偽の模型）' if fake else ''}、描く大きさ {draw_size}、キャンバス {canvas_size}", flush=True)
    said: list = []
    w.say = (lambda say: (lambda text, *a, **k: (said.append(str(text)), print("SAY", text, flush=True), say(text, *a, **k))[-1]))(w.say)
    status = w.activity.status

    def heard(msg, *a, **k):
        """工程の知らせも記録に残す（歩数の進みは除く）。前は最後の 1 行だけを 5 分ごとに書き、直しが全部捨てられていたことに気づけなかった"""
        said.append(str(msg))
        if not re.search(r"（\d+/\d+）", str(msg)) and said[-1] not in said[-6:-1]:
            print("STEP", msg, flush=True)
        return status(msg, *a, **k)
    w.activity.status = heard

    patches = []
    if fake:
        patches = [mock.patch.object(w, "check_ai", return_value={"image": True, "words": False, "reason": ""})]
        for name in ("request", "body", "points", "pose", "hands"):
            patches.append(mock.patch.object(phases.Checks, name, staticmethod(getattr(CleanChecks, name))))
    for p in patches:
        p.start()
    t0 = time.time()
    try:
        if rate != 1:
            w._tool_queue().rate = rate
        if paused:
            same_window(w, paused, out / "paused")
            w.resume_paused(paused)
        else:
            w._draw_now(prompt)
        if w.thread is None:
            raise RuntimeError("描くを押しても描き始めなかった: " + " / ".join(said[-3:]))
        job = w.job
        last_note = t0
        last_keep = t0
        stage_seen: set = set()
        counting = None
        while True:   # 描き終わるまで待つ（回数・秒で切らない）
            qapp.processEvents()
            time.sleep(0.01)
            pp = getattr(w, "_phase_player", None)
            if w.thread is None and not (pp is not None and pp.active()) and not w._tool_drawing() and time.time() - t0 > 3:
                break
            if time.time() - last_keep > 30:
                last_keep = time.time()
                keep_stages(out, stage_seen)
                # 線がなぞる元の絵を、描けたらすぐ残す。前は描き終わりにだけ残したので、時間の上限で止まった回では、
                # 線の崩れが元の絵にあるのか、なぞりで出たのかを分けられなかった
                if painter.first is not None and not (out / "base.png").exists():
                    painter.first.save(out / "base.png")
            if time.time() - last_note > 300:
                last_note = time.time()
                print(f"描いています（{(last_note - t0) / 60:.0f} 分、{memory_note()}）: {said[-1] if said else ''}", flush=True)
                # 時間の上限で切られても、途中の絵と、その時点の数字が残る
                mid = qimage_to_pil(w.canvas.flatten()).convert("RGB")
                # 数えるのは別のスレッド。前はこの輪（画面のスレッド）で数え、測っている窓を台が 29〜50 秒止めた（B-552）
                if counting is None or not counting.is_alive():
                    counting = threading.Thread(target=count_midway, args=(out, w, mid, painter.first, last_note - t0, said[-5:]),
                                                daemon=True)
                    counting.start()
        if counting is not None:
            counting.join()
        for _ in range(50):
            qapp.processEvents()
        keep_stages(out, stage_seen)
    finally:
        for p in patches:
            p.stop()
    secs = round(time.time() - t0, 1)
    if painter.first is not None:
        painter.first.save(out / "base.png")
    if getattr(job, "paused", None):
        qimage_to_pil(w.canvas.flatten()).convert("RGB").save(out / "midway.png")
        keep_window(w, job.paused, out / "paused")
        continued.note(out, was, "paused", secs, said, job.paused)
        print(f"PAUSED {job.paused} {secs} 秒: {said[-1] if said else ''}", flush=True)
        w.thread = None
        w.dirty = False
        w.close()
        return {"paused": job.paused}
    continued.note(out, was, "done", secs, said)
    secs = round(was["seconds"] + secs, 1)
    final = qimage_to_pil(w.canvas.flatten()).convert("RGB")
    final.save(out / "final.png")
    base = painter.first
    if base is None:
        raise RuntimeError("模型が描いた土台の絵を受け取れなかった")
    paper = on_paper(pro.fit(base, final.size))
    paper.save(out / "reference.png")
    layers = out / "layers"
    layers.mkdir(exist_ok=True)
    names = []
    for i, layer in enumerate(w.canvas.layers):
        names.append({"name": layer.name, "visible": bool(layer.visible), "opacity": round(float(layer.opacity), 2)})
        try:
            from atelier.app.window.image_convert import qimage_to_pil_rgba
            qimage_to_pil_rgba(layer.image).save(layers / f"{i:02d}-{layer.name.replace('/', '_')}.png")
        except Exception as e:   # noqa: BLE001
            print("レイヤーの絵を残せませんでした:", layer.name, e, flush=True)
    got = defects(np.asarray(final), np.asarray(paper))
    got["canvas_vs_target"] = canvas_gap(w, final)
    Image.fromarray(marks(np.asarray(final), got.pop("masks"))).save(out / "marks.png")
    passed = any("全部の工程が検品を通りました" in m for m in said)   # 描き終わりの知らせなので、この処理の分だけを見る
    result = {"model": model, "fake": fake, "prompt": prompt, "seed": seed, "draw_size": list(draw_size),
              "canvas_size": list(canvas_size), "tool_rate": rate, "seconds": secs, "passed_all_checks": passed,
              "defects": got, "layers": names, "said": said[-60:]}
    (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("HIRES " + json.dumps({k: v for k, v in result.items() if k not in ("said", "layers")}, ensure_ascii=False), flush=True)
    w.thread = None
    w.dirty = False
    w.close()
    return result


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--wait":
        more = wait(Path(sys.argv[2]), float(sys.argv[3]))
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write(f"more={'true' if more else 'false'}\n")
    else:
        run(Path(sys.argv[1] if len(sys.argv) > 1 else "hires-out"))
