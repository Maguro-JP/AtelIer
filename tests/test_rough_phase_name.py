"""Pro モードで最初に描く工程は「ラフ画」。1 回だけ描き、窓で最初に筆で描き込まれる絵になる。

確かめること:
(a) 工程の名前の一覧に、前の呼び名が無く「ラフ画」がある（工程の表示・設定の説明も同じ）
(b) 偽の描き手で 1 枚通すと、進みの知らせ・記録・工程の絵のファイルの名前・レイヤーの名前・進み具合の欄に、
    工程の名前としての前の呼び名が 1 つも出ない。描き直しを思わせる「n 枚目」も出ない
(c) 崩れの多い絵でも、白紙から描く（base の無い paint）のは 1 回だけ
(d) 前の版の形の記録（工程の名前が前の呼び名）を読んで、描き直さずに続きから描ける。絵の横の工程の記録も今の名前で読む
(e) 本物の窓では、最初に筆（Player）で描き込まれる工程の絵がラフ画（色の無い線の絵）で、土台の色の絵・
    模型の拡散の途中の絵・アタリの絵は窓に出ず、ラフ画の次に筆で描かれるのは線画

前の呼び名はこの試験の中だけに書く（前の版の記録の形を作るのと、出ないことを確かめるのに要る）。
"""
import json
import os
import re
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, PngImagePlugin  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep as pausekeep  # noqa: E402
from tests import test_finish_base as fb  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests import test_resume_phase_names as rn  # noqa: E402

OLD = "サムネイル"   # 前の版の工程の呼び名
NEW = "ラフ画"
PROMPT = "1girl, red scarf"
NO_GAP = {"readable": True, "gap": 0.0}


def colored_share(im) -> float:
    """色の付いた画素の割合（RGB の一番大きい値と小さい値の差が 15 以上）"""
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    return float(((a.max(axis=2) - a.min(axis=2)) >= 15).mean())


def dark_share(im) -> float:
    return float((np.asarray(im.convert("L")) < 150).mean())


def paper_share(im) -> float:
    return float((np.asarray(im.convert("L")) >= 235).mean())


def scratch(painter):
    """白紙から描いた回（base の無い paint）"""
    return [x for x in painter.log if x[0] == "paint" and not x[3]]


class NamesTest(unittest.TestCase):
    """(a) 工程の名前"""

    def test_first_drawn_phase_is_called_rough(self):
        self.assertEqual(phases.NAMES[1], NEW)
        self.assertNotIn(OLD, phases.NAMES)
        self.assertNotIn(OLD, phases.LINE_FINISH_NAMES)
        self.assertNotIn(OLD, phases.NO_PREVIEW)
        self.assertFalse([p for p in phases.PHASES if any(OLD in str(x) for x in p)], "工程の説明に前の呼び名が残っている")

    def test_display_and_settings_use_the_name(self):
        from atelier.app import settings
        from atelier.ui import phase_display
        self.assertEqual(phase_display.SHOWN[0], NEW)   # 見せる工程の 1 番目
        self.assertEqual(phase_display.number(2, NEW), 1)
        self.assertNotIn(OLD, phase_display.SHOWN)
        told = [str(x) for f in settings.FIELDS for x in f]
        self.assertFalse([t for t in told if OLD in t], "設定の説明に前の呼び名が残っている")
        self.assertTrue([t for t in told if NEW in t], "設定の説明に工程の名前が無い")


class OnePictureTest(unittest.TestCase):
    """(b) 1 枚通して、知らせ・記録・工程の絵のファイルの名前に前の呼び名が出ない"""

    def test_no_old_name_in_notices_records_and_files(self):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP)):
            keep = Path(d) / "k"
            got = phases.draw(tp.Painter(), PROMPT, 5, (64, 96), keep, say=said.append, checks=tp.hand_only_checks(bad_times=0))
            files = sorted(p.name for p in keep.iterdir())
            written = {p.name: p.read_text(encoding="utf-8") for p in keep.glob("*.json")}
        self.assertTrue(got["complete"], got["left"])
        self.assertFalse([m for m in said if OLD in m], "進みの知らせに前の呼び名が出た")
        # 工程の知らせは「工程 i/N「ラフ画／描く」」で始まり、描いたことの知らせもラフ画の名前で出る
        firsts = [m for m in said if re.match(r"工程 \d+/\d+「", m)]
        from atelier.ui.phase_display import relabel
        shown = [m for m in firsts if relabel(m) is not None]
        self.assertTrue(re.match(rf"工程 1/\d+「{NEW}／描く」", shown[0]), shown[:2])
        self.assertTrue([m for m in said if m.startswith(f"{NEW}を描いています")], said[:8])
        self.assertTrue([m for m in said if m.startswith(f"{NEW}を描きました")], said[:12])
        # 描き直しを思わせる数（n 枚目）は出さない。白紙から描くのは 1 回だけなので、数える物が無い
        self.assertFalse([m for m in said if re.search(r"\d+ 枚目", m)], [m for m in said if "枚目" in m])
        # 記録
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        self.assertNotIn(OLD, json.dumps(got["phases"], ensure_ascii=False, default=str))
        self.assertNotIn(OLD, json.dumps(got["history"], ensure_ascii=False, default=str))
        self.assertNotIn(OLD, json.dumps(got["checklist"], ensure_ascii=False, default=str))
        for name, text in written.items():
            self.assertNotIn(OLD, text, name)
        self.assertIn("phases.json", written)
        # 工程の絵のファイルの名前
        self.assertFalse([f for f in files if OLD in f], files)
        self.assertTrue([f for f in files if f.endswith(f"-02-{NEW}.png")], files)


class DrawnOnceTest(unittest.TestCase):
    """(c) 崩れの多い絵でも、白紙から描くのは 1 回だけ（種を替えてラフ画や土台を描き直さない）"""

    def broken_checks(self, painter):
        C = fb.hand_checks(painter, never=True)   # 手は直しても崩れのまま
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": ["hat", "bag"], "extra": ["skirt"],
                                                         "people": ["2"], "body": []})
        C.body = staticmethod(lambda image, prompt, tags=None: {"readable": True, "bad": ["余分な腕"], "avoid": []})
        return C

    def run_draw(self, ask):
        painter = fb.SeedPainter()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP)):
            got = phases.draw(painter, PROMPT, fb.SEED, (64, 96), Path(d) / "k", checks=self.broken_checks(painter),
                              say=said.append, ask=ask)
        return painter, got, said

    def test_stops_and_asks_without_drawing_again(self):
        painter, got, said = self.run_draw(None)
        self.assertEqual([x[1] for x in scratch(painter)], [fb.SEED], painter.log)   # 初めの種で 1 回だけ
        self.assertFalse(got["complete"])
        self.assertFalse([m for m in said if "描き直します" in m or "描き直しています" in m], said)

    def test_going_on_to_the_end_does_not_draw_again(self):
        painter, got, said = self.run_draw(lambda *a: phases.GO_ON)
        self.assertEqual([x[1] for x in scratch(painter)], [fb.SEED], painter.log)
        self.assertEqual(len(got["phases"]), len(phases.PHASES))   # 最後の工程まで進んだ
        self.assertFalse(got["complete"])
        self.assertEqual(len([m for m in said if m.startswith(f"{NEW}を描いています")]), 1, said[:10])


def as_old_names(state):
    """一時停止の記録を、前の版の形（工程の名前が前の呼び名）にする"""
    state["names"] = [OLD if n == NEW else n for n in state["names"]]
    seen = set()
    for row in list(state["final"].values()) + list(state["history"]):
        if id(row) in seen:
            continue
        seen.add(id(row))
        if row.get("phase") == NEW:
            row["phase"] = OLD
    state["remaining"] = dict(state.get("remaining") or {}, 画面の重さ=[f"{OLD}: 重さが片寄っている（試験）"])
    return state


class OldRecordTest(rn.KeepDir):
    """(d) 前の版の記録を読む"""

    def pause_at(self, label, key, painter, C):
        said = []
        with self.assertRaises(pausekeep.Paused):
            phases.draw(painter, PROMPT, 5, (64, 96), self.d / "k", say=rn.watcher(self.trip, label, said),
                        checks=C, pause_key=key, pause_job={"text": "t"})
        return said

    def test_old_pause_record_continues_without_drawing_again(self):
        C = tp.hand_only_checks(bad_times=0)
        painter = rn.TripPainter(self.trip)
        key = pausekeep.key("phases", "old-names", 5)
        self.pause_at("線画／描く", key, painter, C)
        rec = pausekeep.info(key)
        state = as_old_names(pausekeep.state(key))
        self.assertIn(OLD, state["names"])
        pausekeep.save(key, rec["kind"], rec["label"], rec["job"], state)
        drawn_before = len(scratch(painter))
        self.assertEqual(drawn_before, 1)
        said = []
        got = phases.draw(painter, PROMPT, 5, (64, 96), self.d / "k2", say=said.append, checks=C, pause_key=key, resume=True)
        self.assertEqual(len(scratch(painter)), drawn_before, "続きからではなく、白紙から描き直した")
        self.assertFalse([m for m in said if "組み直しました" in m], said[:6])   # 工程の並びは今と同じと読む
        first = next(m for m in said if m.startswith("工程 "))
        self.assertIn("「線画／描く」", first)
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        self.assertFalse([m for m in said if OLD in m], [m for m in said if OLD in m])
        self.assertNotIn(OLD, json.dumps(got["phases"], ensure_ascii=False, default=str))
        self.assertNotIn(OLD, json.dumps(got["left"], ensure_ascii=False))
        self.assertTrue(any(f.startswith(f"{NEW}: ") for f in got["left"]), got["left"])   # 持ち越した崩れの頭の工程の名前も読み替える

    def test_old_pause_record_in_the_rough_phase_keeps_the_picture(self):
        """ラフ画の確かめの途中で止めた前の版の記録も、描いたラフ画をそのまま使って続ける"""
        C = tp.hand_only_checks(bad_times=0)
        painter = rn.TripPainter(self.trip)
        key = pausekeep.key("phases", "old-names-rough", 5)
        self.pause_at("アタリ／描く 下描き", key, painter, C)
        rec = pausekeep.info(key)
        pausekeep.save(key, rec["kind"], rec["label"], rec["job"], as_old_names(pausekeep.state(key)))
        said = []
        got = phases.draw(painter, PROMPT, 5, (64, 96), self.d / "k2", say=said.append, checks=C, pause_key=key, resume=True)
        self.assertEqual(len(scratch(painter)), 1, painter.log)
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        self.assertFalse([m for m in said if m.startswith(f"{NEW}を描いています")], said[:8])

    def test_old_pause_label_is_shown_with_the_name(self):
        """一時停止の見出し（「続きから: …」に出る）に残った前の名前も、今の名前で見せる。頼みの言葉が入る見出しは変えない"""
        key = pausekeep.key("phases", "old-label", 5)
        pausekeep.save(key, "phases", f"「{OLD}／確かめる 人数」で一時停止", {"text": "t"}, {"plan": {}})
        self.assertEqual(pausekeep.info(key)["label"], f"「{NEW}／確かめる 人数」で一時停止")
        self.assertEqual([r["label"] for r in pausekeep.listing()], [f"「{NEW}／確かめる 人数」で一時停止"])
        other = pausekeep.key("draw", "old-label", 5)
        pausekeep.save(other, "draw", f"「{OLD}の絵」を描く途中で一時停止（種 5 から）", {"text": "t"})
        self.assertEqual(pausekeep.info(other)["label"], f"「{OLD}の絵」を描く途中で一時停止（種 5 から）")

    def test_old_picture_record_is_read_with_the_name(self):
        """絵の横の工程の記録（前の版が書いた名前）から過程の一式を作ると、ラフ画は今の名前で、工程の順の頭に並ぶ"""
        from atelier.ai import to_movie
        from atelier.ai.finishers import KEY
        keep = self.d / ".stages" / "run-phases"
        keep.mkdir(parents=True)
        rough = Image.new("RGB", (16, 24), "white")
        for x in range(4, 12):
            rough.putpixel((x, 12), (90, 90, 90))
        rough.save(keep / f"001-02-{OLD}.png")
        Image.new("RGB", (16, 24), (30, 200, 30)).save(keep / "002-04-線画.png")
        rows = [{"phase": "線画", "image": str(keep / "002-04-線画.png")},
                {"phase": OLD, "image": str(keep / f"001-02-{OLD}.png")}]
        src = self.d / "20261205-000000-5.png"
        info = PngImagePlugin.PngInfo()
        info.add_itxt(KEY, json.dumps({"text": "赤いマフラーの子", "way": "phases", "stages": str(keep), "phases": rows},
                                      ensure_ascii=False))
        Image.new("RGB", (16, 24), (200, 200, 30)).save(src, pnginfo=info)
        _meta, picked, _src = to_movie.collect(src)
        self.assertEqual([name for name, _p in picked], [NEW, "線画"])
        out = to_movie.export_keyframes(src, self.d / "pkg")
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in manifest["stages"]], [NEW, "線画", "完成"])
        self.assertNotIn(OLD, json.dumps(manifest, ensure_ascii=False))


class WindowShowsRoughFirstTest(unittest.TestCase):
    """(e) 本物の窓（offscreen）で Pro モードを 1 枚通す。描く模型と検品だけが偽物"""

    def setUp(self):
        from tests.test_editing import app
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        self.home.start()
        pausekeep.ROOT = self.d / "paused"

    def tearDown(self):
        pausekeep.ROOT = None
        self.home.stop()
        self.tmp.cleanup()

    def draw_in_window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.files.library import Library
        from atelier.paint import brush_reveal
        from tests.test_draw import FakeWords
        painter = tp.FirstPainter()
        s = Studio(FakeWords(), painter, self.d / "out")
        s.way = "phases"
        w = Window(s)
        self.addCleanup(lambda: (setattr(w, "closing_checked", True), setattr(w, "dirty", False), w.close()))
        w.library = Library(self.d / "lib")
        w.library_panel.refresh()
        seen = {"status": [], "state": [], "previews": [], "works": [], "plays": [], "bases": [], "now": "", "work": None}

        real_status = w.on_status

        def on_status(msg):
            m = re.match(r"工程 \d+/\d+「([^」／]+)", str(msg))
            if m:
                seen["now"] = m.group(1)
            real_status(msg)
            seen["status"].append(str(msg))
            seen["state"].append(w.activity.state.text())
        w.on_status = on_status

        real_preview = w.show_preview

        def show_preview(img):
            tag = getattr(img, "info", {}).get(phases.PHASE_TAG)
            seen["previews"].append({"during": seen["now"], "tag": dict(tag) if tag else None,
                                     "base": phases.BASE_TAG in getattr(img, "info", {}), "image": img.copy()})
            real_preview(img)
        w.show_preview = show_preview

        real_work = w.show_phase_work

        def show_phase_work(img, tag):
            seen["works"].append({"phase": tag.get("phase"), "no": tag.get("no"), "need": tag.get("need"), "image": img.copy()})
            seen["work"] = tag.get("phase")
            try:
                real_work(img, tag)
            finally:
                seen["work"] = None
        w.show_phase_work = show_phase_work

        real_base = w._stash_base

        def stash_base(img):
            seen["bases"].append(img.copy())
            real_base(img)
        w._stash_base = stash_base

        real_show = brush_reveal.Player.show

        def show(player, before, after, keep=False, max_seconds=None):
            seen["plays"].append({"phase": seen["work"], "during": seen["now"], "keep": keep,
                                  "before": None if before is None else before.copy(), "after": after.copy()})
            return real_show(player, before, after, keep=keep, max_seconds=max_seconds)

        C = tp.hand_only_checks(bad_times=0)
        with mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}), \
             mock.patch.object(w, "_keep_original", lambda x: x), \
             mock.patch.object(w, "offer_two_stage_parts", lambda: None), \
             mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP)), \
             mock.patch.object(brush_reveal.Player, "show", show), \
             mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
             mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
             mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
             mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
             mock.patch.object(phases.Checks, "hands", staticmethod(C.hands)):
            w._draw_now("赤いマフラーの子")
            t = time.time()
            while w.thread is not None and time.time() - t < 300:
                self.qapp.processEvents()
                time.sleep(0.01)
            self.qapp.processEvents()
        self.assertIsNone(w.thread, "描く処理が終わらない")
        pl = getattr(w, "_phase_player", None)
        if pl is not None:
            pl.finish()
        return w, s, painter, seen

    def test_rough_is_the_first_picture_drawn_with_the_brush(self):
        from atelier.paint.brush_reveal import Plan
        w, s, painter, seen = self.draw_in_window()
        base = painter.first
        self.assertIsNotNone(base)
        self.assertGreater(colored_share(base), 0.1)   # 土台は色の付いた絵（この試験が色で見分けられること）
        works = seen["works"]
        self.assertTrue(works, "工程の絵が 1 枚も窓に届かなかった")
        # 窓に最初に届く工程の絵はラフ画で、色の無い線の絵（土台から抜いた鉛筆のラフそのもの）
        first = works[0]
        self.assertEqual(first["phase"], NEW, [x["phase"] for x in works])
        self.assertLess(colored_share(first["image"]), 0.005)
        self.assertGreater(dark_share(first["image"]) + float((np.asarray(first["image"].convert("L")) < 235).mean()), 0.005)
        self.assertGreater(paper_share(first["image"]), 0.5)
        self.assertEqual(np.asarray(first["image"].convert("RGB")).tolist(),
                         np.asarray(pt.rough_from(base).convert("RGB")).tolist())
        # 筆（Player）が最初に描き込むのもその絵で、白い紙から始まり、描く筆の運びがある
        plays = seen["plays"]
        self.assertTrue(plays)
        self.assertEqual(plays[0]["phase"], NEW, [(p["phase"], p["during"]) for p in plays[:4]])
        self.assertFalse(plays[0]["keep"])   # 工程の絵はレイヤーに置いてから見せる（途中の絵の扱いにしない）
        before, after = plays[0]["before"], plays[0]["after"]
        self.assertTrue(before is None or paper_share(before) > 0.999, "ラフ画を描き込む出発点が白い紙でない")
        self.assertLess(colored_share(after), 0.005)
        self.assertFalse(Plan(before, after).empty(), "ラフ画を描き込む筆の運びが無い")
        # ラフ画の次に筆で描かれる工程の絵は、描けたアタリ（新規レイヤー「アタリ」）、その次が線画。目的の絵は窓に出ない
        order = [x["phase"] for x in works]
        steps = [p for k, p in enumerate(order) if k == 0 or order[k - 1] != p]
        self.assertEqual(steps[:3], [NEW, "アタリ", "線画"], steps)
        self.assertFalse([p for p in order if p == "目的"], order)
        # ラフ画とアタリの間に窓へ届く絵は、ラフ画とアタリの工程の絵だけ（模型の拡散の途中の絵・ガイド・土台は届かない）
        early = [p for p in seen["previews"] if p["during"] in ("目的", NEW, "アタリ")]
        self.assertTrue(early)
        self.assertEqual({(p["tag"] or {}).get("phase") for p in early}, {NEW, "アタリ"}, early)
        self.assertFalse([p for p in seen["previews"] if p["base"]])   # 土台は見せる絵の通り道に流れない
        self.assertEqual(len(seen["bases"]), 1)                        # 土台は専用の渡し口で 1 枚だけ（画面には出さない）
        # 線画が描けるまでに筆が描き込んだ絵は、どれも色の無い絵（色の付いた土台は 1 度も出ない）
        until_line = plays[:next((k for k, p in enumerate(plays) if p["phase"] == "線画"), len(plays))]
        for p in [x for x in until_line if x["during"] in ("目的", NEW, "アタリ")]:
            self.assertLess(colored_share(p["after"]), 0.005, p["during"])
        # 進み具合の欄は「工程 1/N　ラフ画…」と出る
        self.assertTrue([t for t in seen["state"] if re.match(rf"工程 1/\d+　{NEW}", t)], seen["state"][:6])
        self.assertFalse([t for t in seen["state"] + seen["status"] if OLD in t])
        # 描き終えたら、工程の絵は隠したレイヤーに「工程 1: ラフ画」から並ぶ
        names = [l.name for l in w.canvas.layers]
        self.assertFalse([n for n in names if OLD in n], names)
        hidden = [l for l in w.canvas.layers if l.name == f"工程 1: {NEW}"]
        self.assertEqual(len(hidden), 1, names)
        self.assertFalse(hidden[0].visible)
        self.assertEqual([r["phase"] for r in s.last_phases], phases.NAMES)

    def test_stopping_while_the_rough_is_shown_keeps_it(self):
        """ラフ画を見せている間に止めても、ほかの見せる工程の絵と同じ置き方になる:
        描けたラフ画は一番上の「ラフ画」のレイヤーに残り、工程の絵は隠したレイヤーに「工程 1: ラフ画」で置く。色の付いた土台は出ない"""
        import threading
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window import jobs
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.files.library import Library
        from tests.test_draw import FakeWords
        painter = tp.FirstPainter()
        s = Studio(FakeWords(), painter, self.d / "out")
        s.way = "phases"
        w = Window(s)
        self.addCleanup(lambda: (setattr(w, "closing_checked", True), setattr(w, "dirty", False), w.close()))
        w.library = Library(self.d / "lib")
        w.library_panel.refresh()
        said, works = [], []
        real_say = w.say
        w.say = lambda text, *a, **k: (said.append(str(text)), real_say(text, *a, **k))[1]
        real_work = w.show_phase_work
        w.show_phase_work = lambda img, tag: (works.append(tag.get("phase")), real_work(img, tag))[1]
        passed, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        real_preview = jobs.Job._preview

        def _preview(job, img):
            real_preview(job, img)
            if (getattr(img, "info", {}).get(phases.PHASE_TAG) or {}).get("phase") == NEW:
                passed.set()   # ラフ画を窓へ渡した。このあとの検品で裏の糸を待たせる（本物の検品は長く、その間に止められる）

        C = tp.hand_only_checks(bad_times=0)

        def waiting(fn):
            def inner(*a, **k):
                while passed.is_set() and not release.wait(0.02):
                    pass   # 短く刻んで待つ（止めるボタンが裏の糸へ投げる Stopped を受け取れるように）
                return fn(*a, **k)
            return staticmethod(inner)

        with mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}), \
             mock.patch.object(w, "_keep_original", lambda x: x), \
             mock.patch.object(w, "offer_two_stage_parts", lambda: None), \
             mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP)), \
             mock.patch.object(jobs.Job, "_preview", _preview), \
             mock.patch.object(phases.Checks, "request", waiting(C.request)), \
             mock.patch.object(phases.Checks, "body", waiting(C.body)), \
             mock.patch.object(phases.Checks, "points", waiting(C.points)), \
             mock.patch.object(phases.Checks, "pose", waiting(C.pose)), \
             mock.patch.object(phases.Checks, "hands", waiting(C.hands)):
            w._draw_now("赤いマフラーの子")
            t = time.time()
            while not works and time.time() - t < 120:
                self.qapp.processEvents()
                time.sleep(0.01)
            self.assertEqual(works, [NEW])
            self.assertIsNotNone(w.thread, "ラフ画の確かめの途中で止めたいのに、もう描き終わっている")
            w.stop()
            t = time.time()
            while w.thread is not None and time.time() - t < 60:
                self.qapp.processEvents()
                time.sleep(0.01)
            release.set()
            for _ in range(20):
                self.qapp.processEvents()
        self.assertEqual(works, [NEW])   # 止めたあとに、ほかの工程の絵を置いていない
        names = [(l.name, bool(l.visible)) for l in w.canvas.layers]
        self.assertFalse([n for n, _v in names if OLD in n], names)
        work = [l for l in w.canvas.layers if l.name in w.PRO_LAYERS]
        self.assertEqual([l.name for l in work], [NEW], names)   # 止めた所までの Pro のレイヤー（白いだけのキャンバスなので紙は足さない）
        self.assertTrue(work[0].visible)
        self.assertIs(w.canvas.layers[-1], work[0])
        self.assertIn((f"工程 1: {NEW}", False), names)   # 工程の絵は隠したレイヤーに置く
        seen = qimage_to_pil(w.canvas.flatten())
        self.assertLess(colored_share(seen), 0.005, "止めたあとのキャンバスに色の付いた絵が出ている")
        self.assertGreater(float((np.asarray(seen.convert("L")) < 235).mean()), 0.005, "止めたあとのキャンバスにラフ画の線が無い")
        stopped = [m for m in said if m.startswith("止めました（工程 ")]
        self.assertTrue(stopped and f"「{NEW}" in stopped[0], said[-6:])
        self.assertFalse([m for m in said if OLD in m], said)


if __name__ == "__main__":
    unittest.main()
