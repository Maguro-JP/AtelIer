"""本物の窓（Window）で、利用者が押すのと同じ道を通して Pro モードで 1 枚描かせ、画面に何が起きたかを時刻つきで残す。

偽の描き手の試験は、崩れが 1〜2 回で消え、描くのが一瞬で、途中の絵が 1 枚という理想的な回しか通らず、
本物の回（崩れが最後まで残る、1 工程に何分もかかる、途中の絵が何十枚も届く）で筆が動くか・絵が出るかを見ていなかった。
この台は製品のコードを変えずに、実行時に窓と筆の関数を包んで記録を取る。古い版の木（--tree）でも動かせる。

  python -u -m atelier.bench.window_bench 出力の置き場 [--tree 動かす版の木] [--fake]

  環境変数: BENCH_MODEL、BENCH_PROMPT、BENCH_SEED、BENCH_STEPS、BENCH_SIZE（幅x高さ）、ATELIER_FETCH など（phase_bench と同じ）
  --fake: 本物の模型の代わりに、1 回に 2〜5 秒かかり、途中の絵を 10 枚以上出し、手の検品が最後まで崩れを返す偽の描き手で流す

出す物（出力の置き場の下）:
  timeline.jsonl   始まりからの秒（t）つきの出来事（進みの知らせ、工程の始まり、筆の再生、重ね絵、結果を置いた呼び出し）
  shots/           20 秒ごとと工程が替わるたびの窓の写し（NNNN-<秒>-<工程>.png）
  final.png        終わったときに画面（キャンバスの欄）に見えている絵。flatten.png はレイヤーを重ねた絵
  layers.json      レイヤーの名前・表示・不透明度
  summary.json     工程ごとの秒、筆のコマの数、画面の絵が変わったか、終わり方、仕上がった絵が見えているか、前の絵が残っているか
  contact.jpg      写しを 4 列に並べた物（多ければ間引く）
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import threading
import time
from pathlib import Path

UNAVAILABLE = "取れない"
PHASE_RE = re.compile(r"工程 (\d+)/(\d+)「([^」]+)」")


# ---------------------------------------------------------------- 版の木を選ぶ
def use_tree(tree: str | None) -> Path:
    """動かす版の木を sys.path の先頭に入れ、読み込み済みの atelier を捨てて、その版の atelier を読むようにする"""
    here = Path(__file__).resolve().parents[2]
    if not tree:
        return here
    root = Path(tree).resolve()
    if not (root / "atelier").is_dir():
        raise SystemExit(f"--tree に atelier がありません: {root}")
    for k in [k for k in sys.modules if k == "atelier" or k.startswith("atelier.")]:
        del sys.modules[k]
    drop = {"", ".", str(here), os.getcwd()}
    sys.path[:] = [str(root)] + [p for p in sys.path if p not in drop and Path(p or ".").resolve() != here]
    return root


# ---------------------------------------------------------------- 記録
class Log:
    def __init__(self, out: Path):
        self.t0 = time.monotonic()
        self.f = open(out / "timeline.jsonl", "w", encoding="utf-8")
        self.lock = threading.Lock()
        self.events: list[dict] = []

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 2)

    def __call__(self, kind: str, **data):
        row = {"t": self.now(), "kind": kind, "thread": "main" if threading.current_thread() is threading.main_thread() else "bg"}
        row.update(data)
        with self.lock:
            self.events.append(row)
            self.f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            self.f.flush()
        if kind not in ("brush_ticks",):
            print("WB " + json.dumps(row, ensure_ascii=False, default=str)[:400], flush=True)


# ---------------------------------------------------------------- 偽の描き手（--fake）
def fake_picture(size, seed: int, base=None):
    """白い紙に人物の形（頭・胴・腕・脚）を描いた絵。種で色を変える。base があれば、その絵に人物を少し重ねる"""
    from PIL import Image, ImageDraw
    w, h = size
    rnd = random.Random(seed)
    col = (rnd.randrange(60, 220), rnd.randrange(40, 200), rnd.randrange(40, 200))
    im = base.convert("RGB").resize((w, h)) if base is not None else Image.new("RGB", (w, h), (246, 244, 238))
    d = ImageDraw.Draw(im)
    lw = max(2, w // 120)
    cx = w // 2 + rnd.randrange(-w // 20, w // 20 + 1)
    d.ellipse((cx - w * 0.09, h * 0.08, cx + w * 0.09, h * 0.22), fill=(250, 220, 200), outline=(30, 30, 30), width=lw)
    d.rectangle((cx - w * 0.12, h * 0.23, cx + w * 0.12, h * 0.55), fill=col, outline=(30, 30, 30), width=lw)
    d.line((cx - w * 0.12, h * 0.26, cx - w * 0.25, h * 0.45), fill=(30, 30, 30), width=lw * 3)
    d.line((cx + w * 0.12, h * 0.26, cx + w * 0.24, h * 0.12), fill=(30, 30, 30), width=lw * 3)
    d.line((cx - w * 0.06, h * 0.55, cx - w * 0.08, h * 0.9), fill=(40, 40, 60), width=lw * 4)
    d.line((cx + w * 0.06, h * 0.55, cx + w * 0.08, h * 0.9), fill=(40, 40, 60), width=lw * 4)
    d.rectangle((cx - w * 0.13, h * 0.24, cx + w * 0.13, h * 0.28), fill=(200, 30, 30))
    return im


def make_fake_painter(Painter, model: str, log: Log):
    """本物の Painter を継いだ遅い偽の描き手。1 回に 2〜5 秒、途中の絵を 12 枚出す。模型は読まない"""
    from PIL import Image

    class SlowPainter(Painter):
        abilities = (True, True)

        def ready(self):
            return True

        def load(self, size=None):
            return None

        def loaded(self):
            return True

        def unload(self):
            return None

        def _slow(self, seed, final, on_step=None, on_preview=None, start=None):
            from atelier.ai.engine import STOP, Stopped
            rnd = random.Random(seed * 31 + len(log.events))
            secs = rnd.uniform(2.0, 5.0)
            n = 12
            noise = Image.effect_noise(final.size, 64).convert("RGB")
            first = start.convert("RGB").resize(final.size) if start is not None else noise
            for i in range(1, n + 1):
                time.sleep(secs / n)
                if STOP.is_set():
                    raise Stopped("止めました")
                if on_step:
                    try:
                        on_step(i, n)
                    except TypeError:
                        on_step(i)
                if on_preview:
                    on_preview(Image.blend(first, final, i / n))
            return final

        def paint(self, prompt, seed, on_step=None, base=None, strength=1.0, size=None, on_preview=None, **kw):
            size = size or (512, 768)
            return self._slow(seed, fake_picture(size, seed, base), on_step, on_preview, base)

        def redraw(self, prompt, seed, image, mask, strength=0.45, on_step=None, **kw):
            from PIL import ImageChops
            src = image.convert("RGB")
            r, g, b = src.split()
            shifted = Image.merge("RGB", (r, g.point(lambda v: max(0, v - 12)), b.point(lambda v: max(0, v - 12))))
            out = src.copy()
            out.paste(ImageChops.offset(shifted, 1, 0), (0, 0), mask.convert("L").resize(src.size))
            return self._slow(seed, out, on_step, kw.get("on_preview"), src)

        def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None, **kw):
            src = image.convert("RGB")
            out = Image.blend(src, fake_picture(src.size, seed, src), 0.25)
            return self._slow(seed, out, on_step, on_preview, src)

    return SlowPainter(model)


def fake_checks(phases, log: Log):
    """偽の検品。頼んだ物・体・骨組みは通し、手の検品は最後まで「指が 6 本」を主役の上の枠で返す（本物に近い、崩れの残る回）"""
    calls = {"hands": 0}

    def request(image, prompt):
        return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

    def body(image, prompt, tags=None):
        return {"readable": True, "bad": [], "avoid": []}

    def points(image):
        w, h = image.size
        return {"readable": True, "points": {"left_eye": (w * 0.47, h * 0.14), "right_eye": (w * 0.53, h * 0.14),
                                             "nose": (w * 0.5, h * 0.17), "left_ear": (w * 0.42, h * 0.15),
                                             "left_shoulder": (w * 0.38, h * 0.25), "right_shoulder": (w * 0.62, h * 0.25)}}

    def pose(image):
        return {"readable": True, "bad": [], "map": image}

    def hands(image, prompt, tags=None):
        calls["hands"] += 1
        w, h = image.size
        box = [int(w * 0.3), int(h * 0.38), int(w * 0.42), int(h * 0.48)]
        return {"readable": True, "bad": ["手 1: 指が 6 本"], "hands": [{"box": box, "bad": ["指が 6 本"], "seen": True}],
                "feet": [], "faces": []}
    got = []
    for name, fn in (("request", request), ("body", body), ("points", points), ("pose", pose), ("hands", hands)):
        if hasattr(phases.Checks, name):
            setattr(phases.Checks, name, staticmethod(fn))
            got.append(name)
    log("fake_checks", replaced=got)


# ---------------------------------------------------------------- 本物の模型の用意（phase_bench と同じ取り方）
def fetch_parts(log: Log):
    from huggingface_hub import snapshot_download
    from atelier.files.paths import HUB
    from atelier.qc import hand_check as handcheck
    from atelier.qc import request_check as requestcheck
    from atelier.ai import two_stage as twostage
    try:
        from atelier.qc import parts as qcparts
    except ImportError:
        qcparts = None
    pose_files = dict(twostage.PARTS)[twostage.POSE]
    fetches = [("pose", lambda: snapshot_download(twostage.POSE, cache_dir=str(HUB), allow_patterns=pose_files)),
               ("tagger", lambda: requestcheck._tagger(True)), ("hands", lambda: handcheck.ensure_models(True)),
               ("feet", lambda: handcheck.ensure_feet_model(True))]
    if qcparts is not None and hasattr(qcparts, "fetch"):
        fetches.append(("parts", lambda: qcparts.fetch(only=["person", "parts"])))
    for name, fetch in fetches:
        t = time.monotonic()
        try:
            fetch()   # 検品の部品を先に取る（取らないと検品できず、崩れ 0 と読み違える）
            log("fetch", part=name, seconds=round(time.monotonic() - t, 1))
        except Exception as e:   # noqa: BLE001
            log("fetch_failed", part=name, error=f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------- 包む
def wrap_window(w, log: Log, state: dict):
    """窓・キャンバス・筆の関数を包んで、呼ばれたことを記録する。無い関数は「取れない」に残す"""
    missing = state["missing"]

    def inst(obj, name, before=None, after=None, label=None):
        # 型の側を包む。インスタンスに素の関数を置くと、信号に繋いだ受け手が窓（QObject）の物でなくなり、
        # 裏の糸から直に呼ばれて画面を触り、落ちた（手元の試しで Segmentation fault）
        cls = type(obj)
        fn = getattr(cls, name, None)
        if fn is None:
            missing.append(f"{cls.__name__}.{name}")
            return

        def wrapped(self, *a, **k):
            if self is obj and before:
                before(*a, **k)
            got = fn(self, *a, **k)
            if self is obj and after:
                after(got, *a, **k)
            return got
        wrapped.__name__ = name
        setattr(cls, name, wrapped)

    def status(msg, *a, **k):
        m = PHASE_RE.search(str(msg))
        if m:
            key = (int(m.group(1)), int(m.group(2)), m.group(3))
            if key != state.get("phase"):
                state["phase"] = key
                state["phase_changed"] = True
                log("phase", no=key[0], need=key[1], name=key[2])
        log("status", msg=str(msg)[:300])
    inst(w, "on_status", before=status)

    def preview(img, *a, **k):
        info = dict(getattr(img, "info", {}) or {})
        tag = {}
        try:
            from atelier.ai.phases import PHASE_TAG, BASE_TAG
            tag = info.get(PHASE_TAG) or {}
            base = BASE_TAG in info
        except ImportError:
            base = False
        state["previews"] += 1
        log("show_preview", n=state["previews"], size=list(getattr(img, "size", [])), phase_tag=tag if tag else None, base=base,
            pro=_pro(w))
    inst(w, "show_preview", before=preview)
    inst(w, "show_phase_work", before=lambda img, tag, *a, **k: log("show_phase_work", tag=tag))
    inst(w, "_reveal_start", after=lambda got, *a, **k: log("reveal_start", before=got is not None))
    inst(w, "_reveal_end", before=lambda *a, **k: log("reveal_end"))
    inst(w, "_stash_base", before=lambda *a, **k: log("base_thumb"))

    def put_before(path, name, *a, **k):
        log("put_result", path=str(path), name=name, args=[str(x) for x in a], kwargs={kk: str(v) for kk, v in k.items()})
    inst(w, "put_result", before=put_before)
    inst(w, "place", before=lambda path, *a, **k: log("place", path=str(path), pro=_pro(w)))
    inst(w, "_put_phases", before=lambda *a, **k: log("put_phases", args=[str(x) for x in a], kwargs={kk: str(v) for kk, v in k.items()}))
    inst(w, "on_one", before=lambda prompt, path, *a, **k: log("on_one", path=str(path),
                                                               last_passed=getattr(getattr(w, "studio", None), "last_passed", UNAVAILABLE),
                                                               phases_undone=_call(w, "_phases_undone")))
    inst(w, "finish", before=lambda *a, **k: log("job_finish"))
    inst(w, "fail", before=lambda msg="", *a, **k: (state.__setitem__("failed", str(msg)), log("job_failed", msg=str(msg)[:500])))
    c = w.canvas

    def overlay(img, *a, **k):
        state["overlays"] += 1
        if state["overlays"] <= 5 or state["overlays"] % 25 == 0 or img is None:
            log("show_overlay", n=state["overlays"], none=img is None)
    inst(c, "show_overlay", before=overlay)
    inst(c, "place_result", before=lambda path, name, *a, **k: log("place_result", path=str(path), name=name,
                                                                    kwargs={kk: str(v) for kk, v in k.items()}))


def wrap_player(log: Log, state: dict):
    try:
        from atelier.paint import brush_reveal as br
    except ImportError:
        state["missing"].append("atelier.paint.brush_reveal")
        return
    P = getattr(br, "Player", None)
    if P is None:
        state["missing"].append("brush_reveal.Player")
        return
    for name in ("show", "finish", "cover", "_tick"):
        fn = getattr(P, name, None)
        if fn is None:
            state["missing"].append(f"Player.{name}")
            continue

        def make(fn, name):
            def wrapped(self, *a, **k):
                if name == "_tick":
                    state["ticks"].append(time.monotonic() - log.t0)
                elif name == "show":
                    keep = k.get("keep", a[2] if len(a) > 2 else False)
                    state["shows"] += 1
                    log("brush_show", n=state["shows"], keep=bool(keep), active_before=_active(self))
                elif name == "finish":
                    if _active(self):
                        log("brush_finish", ticks=len(state["ticks"]))
                elif name == "cover":
                    log("brush_cover")
                return fn(self, *a, **k)
            return wrapped
        setattr(P, name, make(fn, name))


def _active(player) -> bool:
    try:
        return bool(player.active())
    except Exception:   # noqa: BLE001
        return False


def _pro(w):
    fn = getattr(w, "_pro_drawing", None)
    if fn is None:
        return UNAVAILABLE
    try:
        return bool(fn())
    except Exception as e:   # noqa: BLE001
        return f"例外 {type(e).__name__}"


def _call(w, name):
    fn = getattr(w, name, None)
    if fn is None:
        return UNAVAILABLE
    try:
        return fn()
    except Exception as e:   # noqa: BLE001
        return f"例外 {type(e).__name__}: {e}"


# ---------------------------------------------------------------- 画面の写し
def grab_small(w):
    """キャンバスの欄の写しを小さくした絵（画面の絵が変わったかを見る用）"""
    from atelier.app.window.image_convert import qimage_to_pil
    im = qimage_to_pil(w.canvas.grab().toImage()).convert("L")
    im.thumbnail((160, 160))
    return im


def diff(a, b) -> float:
    import numpy as np
    if a is None or b is None or a.size != b.size:
        return 255.0
    return float(np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16)).mean())


def contact_sheet(shots: list[Path], path: Path, cols: int = 4, most: int = 48):
    from PIL import Image, ImageDraw
    if not shots:
        return
    if len(shots) > most:
        step = len(shots) / most
        shots = [shots[int(i * step)] for i in range(most - 1)] + [shots[-1]]
    tw = 420
    tiles = []
    for p in shots:
        im = Image.open(p).convert("RGB")
        im.thumbnail((tw, tw))
        tile = Image.new("RGB", (tw, im.height + 22), (20, 20, 20))
        tile.paste(im, (0, 22))
        ImageDraw.Draw(tile).text((4, 4), p.stem[:60], fill=(255, 255, 0))
        tiles.append(tile)
    th = max(t.height for t in tiles)
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * tw, (i // cols) * th))
    sheet.save(path, quality=85)


# ---------------------------------------------------------------- 流す
def run(out: Path, tree: Path, fake: bool):
    out.mkdir(parents=True, exist_ok=True)
    (out / "shots").mkdir(exist_ok=True)
    log = Log(out)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if fake:
        os.environ.setdefault("ATELIER_HOME", str(out / "home"))
    version = (tree / "VERSION").read_text(encoding="utf-8").strip() if (tree / "VERSION").exists() else UNAVAILABLE
    model = os.environ.get("BENCH_MODEL", "cagliostrolab/animagine-xl-4.0")
    prompt = os.environ.get("BENCH_PROMPT", "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer")
    seed = int(os.environ.get("BENCH_SEED", "7"))
    steps = int(os.environ.get("BENCH_STEPS", "20"))
    size = tuple(int(x) for x in os.environ.get("BENCH_SIZE", "384x576" if fake else "768x1152").split("x"))
    state = {"missing": [], "phase": None, "phase_changed": False, "previews": 0, "overlays": 0, "shows": 0, "ticks": [],
             "failed": None}
    log("start", version=version, tree=str(tree), fake=fake, model=model, prompt=prompt, seed=seed, steps=steps, size=list(size))

    import atelier
    log("atelier_from", path=str(Path(atelier.__file__).resolve().parent))
    from atelier.ai import phases
    from atelier.ai.engine import Painter, Studio
    if fake:
        painter = make_fake_painter(Painter, model, log)
        fake_checks(phases, log)
    else:
        fetch_parts(log)
        painter = Painter(model, steps=steps)
        t = time.monotonic()
        try:
            painter.load(size=size)   # 窓で描くのと同じ描き手を先に読んでおく（模型は 1 回だけ読む）
            log("model_loaded", seconds=round(time.monotonic() - t, 1))
        except Exception as e:   # noqa: BLE001
            log("model_load_failed", error=f"{type(e).__name__}: {e}")
    try:
        from atelier.bench.phase_bench import Words
    except ImportError:
        class Words:   # 頼みは英語のタグで渡すので、訳さずにそのまま描く言葉にする
            untranslated, negative = [], []

            def ready(self):
                return True

            def to_prompt(self, text, tags=True):
                return text

    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([sys.argv[0]])
    try:
        from atelier.app.main_window import dark
        dark(app)
    except Exception:   # noqa: BLE001
        pass
    wrap_player(log, state)
    from atelier.app.main_window import Window
    studio = Studio(Words(), painter, out / "studio")
    w = Window(studio)
    w.settings.set("output_dir", str(out / "pictures"))
    try:
        w.layout_store.setValue("feature_tours", 0)   # 初めての案内は出さない
    except Exception:   # noqa: BLE001
        pass
    if fake:
        w.check_ai = lambda: {"torch": True, "image": True, "words": True, "reason": ""}   # 手元に torch が無いので
    w.resize(1400, 900)
    w.show()
    QTest.qWait(300)
    opened = []

    def close_modal():   # 開いた窓は名前を残して閉じる（開いたままだと誰も答えず止まる）
        for box in (QApplication.activeModalWidget(), QApplication.activePopupWidget()):
            if box is not None:
                opened.append(box.windowTitle() or type(box).__name__)
                log("modal_closed", title=opened[-1])
                box.close()
    closer = QTimer()
    closer.setInterval(200)
    closer.timeout.connect(close_modal)
    closer.start()

    # 前の絵（色の付いた別の絵）をキャンバスに置く
    from PIL import Image, ImageDraw
    prev = Image.new("RGB", size, (40, 90, 160))
    d = ImageDraw.Draw(prev)
    for i in range(0, size[0], max(8, size[0] // 12)):
        d.rectangle((i, 0, i + size[0] // 24, size[1]), fill=(230, 180, 40))
    d.ellipse((size[0] * 0.2, size[1] * 0.3, size[0] * 0.8, size[1] * 0.7), fill=(30, 160, 80))
    prev_path = out / "previous.png"
    prev.save(prev_path)
    w.canvas.replace_with_image(str(prev_path))
    QTest.qWait(200)
    log("previous_placed", layers=len(w.canvas.layers))

    # 描き方を Pro モードにする（設定の画面と同じ値を、同じ関数で）
    from atelier.app.settings import PRECISE
    if hasattr(w, "choose_way"):
        w.choose_way(PRECISE)
        w._pick_way()
    else:
        w.settings.set("draw_way", PRECISE)
        state["missing"].append("Window.choose_way")
    log("way", draw_way=w.settings.get("draw_way"), studio_way=getattr(studio, "way", UNAVAILABLE))
    # 大きさと種（欄に無い大きさは、欄に 1 つ足して選ぶ）
    i = w.size_pick.findData(size)
    if i < 0:
        w.size_pick.addItem(f"台 {size[0]}×{size[1]}", size)
        i = w.size_pick.count() - 1
    w.size_pick.setCurrentIndex(i)
    try:
        w.ai_panel.seed.setValue(seed)
        w.ai_panel.seed_lock.setChecked(True)
    except Exception as e:   # noqa: BLE001
        state["missing"].append(f"種の欄 {e}")
    try:
        w.ai_panel.set_count(1)
    except Exception:   # noqa: BLE001
        pass
    wrap_window(w, log, state)
    w.mode.setCurrentIndex(0)   # 新規
    w.entry.setText(prompt)
    QTest.qWait(100)
    shots: list[Path] = []

    def shot(tag: str):
        name = state["phase"][2] if state["phase"] else "前"
        p = out / "shots" / f"{len(shots):04d}-{int(log.now()):05d}s-{re.sub(r'[^0-9A-Za-z一-龥ぁ-んァ-ヶー]', '_', tag or name)[:20]}.png"
        try:
            w.grab().save(str(p))
            shots.append(p)
        except Exception as e:   # noqa: BLE001
            log("shot_failed", error=str(e))
    shot("押す前")
    log("click")
    QTest.mouseClick(w.button, Qt.LeftButton)   # 描くボタンを押す（利用者と同じ道）
    started = None
    t_click = time.monotonic()
    last_shot = time.monotonic()
    smalls = []   # (t, 小さい写し)
    last_small_t = 0.0
    last_tick_report = time.monotonic()
    ticks_reported = 0
    end_reason = None
    while True:
        QTest.qWait(30)
        now = time.monotonic()
        if started is None and w.thread is not None:
            started = log.now()
            log("job_started")
        if started is None and now - t_click > 300:
            end_reason = "描き始めない（押してから 300 秒、裏の仕事が始まらない）"
            break
        if now - last_small_t >= 1.0:
            last_small_t = now
            try:
                smalls.append((log.now(), grab_small(w)))
            except Exception:   # noqa: BLE001
                pass
        if state["phase_changed"] or now - last_shot >= 20:
            state["phase_changed"] = False
            last_shot = now
            shot(state["phase"][2] if state["phase"] else "")
        if now - last_tick_report >= 5:
            last_tick_report = now
            n = len(state["ticks"])
            if n != ticks_reported:
                log("brush_ticks", total=n, new=n - ticks_reported)
                ticks_reported = n
        if started is not None and w.thread is None and not getattr(w, "bg_pending", 0):
            end_reason = "失敗: " + state["failed"] if state["failed"] else "終わった"
            break
    log("job_ended", reason=end_reason)
    # 筆の見せ方が自分で終わるまで回す（秒で切らない。止まらなければ Actions の上限で止まる）
    player = getattr(w, "_phase_player", None)
    while player is not None and _active(player):
        QTest.qWait(50)
        if time.monotonic() - last_shot >= 20:
            last_shot = time.monotonic()
            shot("筆の残り")
        if time.monotonic() - last_small_t >= 1.0:
            last_small_t = time.monotonic()
            smalls.append((log.now(), grab_small(w)))
    QTest.qWait(300)
    smalls.append((log.now(), grab_small(w)))
    shot("終わり")
    log("brush_ticks", total=len(state["ticks"]), new=len(state["ticks"]) - ticks_reported)

    # ---------------- 終わったあとの画面とレイヤー
    from atelier.app.window.image_convert import qimage_to_pil
    screen = qimage_to_pil(w.canvas.grab().toImage()).convert("RGB")
    screen.save(out / "final.png")
    flat = qimage_to_pil(w.canvas.flatten()).convert("RGB") if w.canvas.layers else None
    if flat is not None:
        flat.save(out / "flatten.png")
    layers = [{"name": getattr(l, "name", UNAVAILABLE), "visible": getattr(l, "visible", UNAVAILABLE),
               "opacity": getattr(l, "opacity", UNAVAILABLE)} for l in w.canvas.layers]
    (out / "layers.json").write_text(json.dumps(layers, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    def small_of(im):
        s = im.convert("L").resize((96, 144))
        return s
    result = w.images[-1] if getattr(w, "images", None) else None
    ov = getattr(w.canvas, "overlay", None)
    overlay_on = bool(ov is not None and ov.isVisible())
    on_screen = qimage_to_pil(ov.pixmap().toImage()).convert("RGB") if overlay_on else flat
    final_visible = UNAVAILABLE
    if result and on_screen is not None:
        final_visible = diff(small_of(Image.open(result)), small_of(on_screen)) < 4.0
    prev_small = small_of(prev)
    prev_layers = []
    for l in w.canvas.layers:
        try:
            im = qimage_to_pil(l.image).convert("RGB")
            if diff(small_of(im), prev_small) < 4.0:
                prev_layers.append({"name": l.name, "visible": bool(l.visible)})
        except Exception:   # noqa: BLE001
            pass
    prev_on_screen = diff(small_of(on_screen), prev_small) < 4.0 if on_screen is not None else UNAVAILABLE

    # ---------------- 工程ごとの数字
    marks = [e for e in log.events if e["kind"] == "phase"]
    t_end = log.now()
    per = []
    for k, e in enumerate(marks):
        t0, t1 = e["t"], (marks[k + 1]["t"] if k + 1 < len(marks) else t_end)
        ticks = sum(1 for x in state["ticks"] if t0 <= x < t1)
        inside = [s for t, s in smalls if t0 <= t < t1]
        changes = sum(1 for a, b in zip(inside, inside[1:]) if diff(a, b) > 0.5)
        per.append({"no": e["no"], "need": e["need"], "name": e["name"], "start": t0, "seconds": round(t1 - t0, 1),
                    "brush_ticks": ticks, "screen_changes": changes, "screen_changed": changes > 0,
                    "previews": sum(1 for x in log.events if x["kind"] == "show_preview" and t0 <= x["t"] < t1),
                    "phase_work": sum(1 for x in log.events if x["kind"] == "show_phase_work" and t0 <= x["t"] < t1)})
    last_phases = getattr(studio, "last_phases", None)
    summary = {
        "version": version, "tree": str(tree), "fake": fake, "model": model, "prompt": prompt, "seed": seed, "size": list(size),
        "end": end_reason, "seconds": t_end, "job_started_at": started,
        "phases": per,
        "drawn_phases": [r.get("phase") for r in last_phases] if last_phases else (UNAVAILABLE if last_phases is None else []),
        "last_passed": getattr(studio, "last_passed", UNAVAILABLE),
        "brush": {"shows": state["shows"], "ticks": len(state["ticks"]), "previews": state["previews"], "overlays": state["overlays"]},
        "placed": [{k: e.get(k) for k in ("t", "kind", "name", "path", "pro", "args", "kwargs") if k in e}
                   for e in log.events if e["kind"] in ("place", "put_result", "place_result", "put_phases")],
        "result": result, "final_visible": final_visible, "overlay_left": overlay_on,
        "previous_layers": prev_layers, "previous_on_screen": prev_on_screen,
        "layers": layers, "modals": opened, "unavailable": sorted(set(state["missing"])),
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    contact_sheet(shots, out / "contact.jpg")
    print("SUMMARY " + json.dumps({k: summary[k] for k in ("version", "end", "seconds", "brush", "final_visible", "previous_on_screen",
                                                          "last_passed", "drawn_phases")}, ensure_ascii=False, default=str), flush=True)
    closer.stop()
    try:
        w.dirty = False
        w.closing_checked = True
        w.close()
    except Exception:   # noqa: BLE001
        pass
    log.f.close()
    return summary


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="本物の窓で Pro モードを 1 枚描かせて記録する")
    ap.add_argument("out")
    ap.add_argument("--tree", default=None, help="動かす版の木（省けば今の木）")
    ap.add_argument("--fake", action="store_true", help="遅くて崩れの残る偽の描き手で流す（手元の試し用）")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    tree = use_tree(a.tree)
    run(out, tree, a.fake)


if __name__ == "__main__":
    main()
