"""設計固定試験: 利用者の設計を、壊す変更が入ったら落ちる形で固定する。

この道具の設計は利用者が決めた物で、過去に「直す」変更が設計を壊し続けた
（構図ラフが抽出に置き換わる、線画が img2img の上塗りになる、描いていない工程が
完了になる、等）。ここでは設計の規則を 1 つずつ試験にし、今の実装で落ちる規則は
「今壊れている」ことの証明としてそのまま残す。直す変更は、この試験を通す形で
入れること。試験の側を設計に合わせて緩めてはならない。

規則（対象の経路と、落ちる条件）:
1. 構図ラフの成果はストロークで描いた絵であること。
   対象: phases.draw の構図ラフの描く段（d_thumbs）と、構図ラフの検品が測る絵。
   落ちる条件: 検品が測った絵が、その工程でストローク描画（stroke_render.render）
   した絵と一致しない。または土台からの抽出絵（pt.rough_from）そのものが測られる。
2. 線画は線を描く工程であること。
   対象: 線画の描く段（d_lines）。
   落ちる条件: ペンの言葉で painter.refine（img2img）が呼ばれる。または、線画の
   記録にストロークの証拠（numbers の strokes）が無く、線に沿う paint（base つき）
   も呼ばれていない（= 線を描いた証拠が無い）。
3. 描いていない工程は完了にならないこと。
   対象: 計画の全ての描く段（plan の kind == "draw" の工程）。
   落ちる条件: status が "done" なのに、絵が変わっていない（changed が偽）うえに
   ストロークを描いた証拠も無い。
4. 土台（裏の生成画像）が利用者に見える所へ出ないこと。
   対象: 窓への表示の通り道（on_preview）、工程の絵として保存されるファイル、
   最後の絵、窓のレイヤー構成（results_and_progress.PRO_LAYERS）。
   落ちる条件: 土台と画素が一致する絵が、表示・保存・レイヤーのどれかに出る。
   土台が外へ出る通り道は専用の on_base だけである。
5. 生成（img2img）は土台作り以外で使わないこと。
   対象: 線画・清書・下塗りの描く段の描き手の呼び出し。
   落ちる条件: ペンの言葉・Gペンの言葉での refine、または頼みの言葉そのままでの
   refine / base つき paint（= 下塗りの生成経路）が 1 回でもある。
   土台作りは頼みの言葉そのままでの paint（base なし）1 回だけが正。
6. 工程ごとに描いた物が分かれて残り、検品はその工程の描いた物を測ること。
   対象: 構図ラフの検品が測る絵と、工程の成果として保存される絵の一致。
   それと下塗りの時点でファイルに残るレイヤー（ラフ・線画・清書・下塗り）。
   落ちる条件: 検品が測った絵が、工程の成果として保存された絵と違う。
   またはレイヤーのファイルが無い・線画と清書、下塗りが同じ絵になっている。

実行は偽の描き手（refine は絵をずらして返す模型役）と、全部通す偽の検品で
1 回だけ通し、記録した出来事（描き手の呼び出し・検品に渡った絵・表示に渡った絵・
ストローク描画の返り値）で判定する。重さは小さい絵（64x96）で軽く回る形にしてある。
"""
import os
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

from PIL import Image, ImageChops  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.app.window import results_and_progress  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402
from tests.test_phases import CLEAN_HAND, Painter  # noqa: E402
from tests.test_atari_first import base_checks  # noqa: E402
from tests import pro_stop  # noqa: E402

PROMPT = "1girl, red scarf"
SIZE = (64, 96)
EVENTS = []   # ("say", 文) / ("paint", 言葉, base つきか, 強さ) / ("refine", 言葉, 強さ)
              # / ("request", 絵) / ("stroke", 絵) / ("preview", 絵) / ("base", 絵) の順の記録


def _same(a, b):
    return a is not None and b is not None and a.size == b.size and a.convert("RGB").tobytes() == b.convert("RGB").tobytes()


def _brush_of(prompt):
    """描き手に渡った言葉から、どの工程の画材の言葉かを見分ける"""
    if phases.BRUSH_WORDS["gpen"] in prompt:
        return "gpen"
    if phases.BRUSH_WORDS["pen"] in prompt:
        return "pen"
    if phases.BRUSH_WORDS["pencil"] in prompt:
        return "rough"
    if prompt == PROMPT:
        return "plain"
    return "other"


class _RecPainter(Painter):
    """呼び出しを全部記録する描き手。refine は模型と同じく、入力と違う絵を返す"""

    def paint(self, prompt, seed, on_step=None, **kw):
        EVENTS.append(("paint", prompt, kw.get("base") is not None, kw.get("strength")))
        return super().paint(prompt, seed, on_step=on_step, **kw)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        EVENTS.append(("refine", prompt, strength))
        return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 3))


    def redraw(self, *args, **kwargs):
        EVENTS.append(("redraw",))
        raise AssertionError("Pro の工程で模型の描き直しが呼ばれました")


class _RecChecks(base_checks(lambda _im: dict(CLEAN_HAND))):
    """検品に渡った絵を全部記録する検品（中身は全部通す偽の検品）"""

    @staticmethod
    def request(image, prompt):
        EVENTS.append(("request", image.copy()))
        return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}


def _segment(events, start_mark, end_marks):
    """知らせ（say）に start_mark を含む所から、次の end_marks のどれかを含む知らせまでの出来事"""
    out, on = [], False
    for ev in events:
        if ev[0] == "say" and start_mark in ev[1]:
            on = True
            continue
        if on and ev[0] == "say" and any(m in ev[1] for m in end_marks):
            break
        if on:
            out.append(ev)
    return out


class DesignLockTest(unittest.TestCase):
    """設計の規則 1〜6。setUpClass で 1 回だけ描き、各規則はその記録で判定する"""

    @classmethod
    def setUpClass(cls):
        EVENTS.clear()
        cls._tmp = TemporaryDirectory()
        keep = Path(cls._tmp.name) / "k"
        orig_render = stroke_render.render

        def rec_render(strokes, size, **kw):
            out = orig_render(strokes, size, **kw)
            if out is not None:
                EVENTS.append(("stroke", out.copy()))
            return out

        with mock.patch.object(stroke_render, "render", rec_render):
            cls.got = pro_stop.draw(_RecPainter(), PROMPT, 5, SIZE, keep,
                                  checks=_RecChecks,
                                  say=lambda m: EVENTS.append(("say", m)),
                                  on_preview=lambda im: EVENTS.append(("preview", im.copy())),
                                  on_base=lambda im: EVENTS.append(("base", im.copy())),
                                  prefer_quality=True)
        cls.keep = keep
        cls.base = next((ev[1] for ev in EVENTS if ev[0] == "base"), None)
        cls.rows = {row["phase"]: row for row in cls.got["phases"]}
        # ラフ画の区間（ラフ画の描く段の開始から、アタリの描く段の開始まで）
        cls.rough_seg = _segment(EVENTS, "「構図ラフ／描く」", ["「アタリ／描く」"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # -- 規則 1 -------------------------------------------------------------
    def test_rule1_rough_output_is_the_stroke_picture(self):
        measured = [ev[1] for ev in self.rough_seg if ev[0] == "request"]
        strokes = [ev[1] for ev in self.rough_seg if ev[0] == "stroke"]
        self.assertTrue(measured, "構図ラフの検品が測った絵が記録に無い")
        self.assertTrue(strokes, "構図ラフの区間でストローク描画が 1 回も無い")
        extraction = pt.rough_from(self.base) if self.base is not None else None
        for img in measured:
            self.assertFalse(_same(img, extraction),
                             "規則1: 構図ラフの検品が、土台からの抽出絵そのものを測っている")
            self.assertTrue(any(_same(img, s) for s in strokes),
                            "規則1: 構図ラフの検品が測った絵が、ストロークで描いた絵ではない"
                            "（工程の成果が描いた絵になっていない）")

    # -- 規則 2 -------------------------------------------------------------
    def test_rule2_line_phase_draws_lines(self):
        pen_refines = [ev for ev in EVENTS if ev[0] == "refine" and _brush_of(ev[1]) == "pen"]
        self.assertFalse(pen_refines,
                         "規則2: 線画の描く段が painter.refine（img2img）で線を作っている")
        row = self.rows["線画"]
        strokes = (row.get("numbers") or {}).get("strokes")
        line_paints = [ev for ev in EVENTS if ev[0] == "paint" and _brush_of(ev[1]) == "pen" and ev[2]]
        self.assertTrue(strokes or line_paints,
                        "規則2: 線画に、線を描いた証拠（ストローク、または線に沿う paint）が無い")

    # -- 規則 3 -------------------------------------------------------------
    def test_rule3_no_completion_without_drawing(self):
        bad = []
        for s in self.got["plan"]:
            if s["kind"] != "draw" or s.get("status") != "done":
                continue
            name = phases.NAMES[s["phase"]]
            row = self.rows.get(name) or {}
            numbers = row.get("numbers") or {}
            # アタリの描いた線の数は numbers["atari"]["strokes"]["count"]（アタリは描いた線を返し、st["image"] は描く前の土台に戻す）
            atari = (numbers.get("atari") or {}).get("strokes")
            # 描き込みラフも、描いた鉛筆の線の数を numbers["rough_detail"]["strokes"] に持つ（線画へ渡す絵は変えない。#453）
            evidence = (numbers.get("strokes") or (numbers.get("rough") or {}).get("strokes")
                        or (atari.get("count") if isinstance(atari, dict) else None)
                        or (numbers.get("rough_detail") or {}).get("strokes"))
            if not s.get("changed") and not evidence:
                bad.append(f"{name}（diff={s.get('diff')}）")
        self.assertFalse(bad,
                         "規則3: 描いていないのに完了になっている工程がある: " + "、".join(bad))

    # -- 規則 4 -------------------------------------------------------------
    def test_rule4_base_is_never_shown_or_layered(self):
        self.assertIsNotNone(self.base, "土台が on_base の専用の通り道で渡っていない")
        previews = [ev[1] for ev in EVENTS if ev[0] == "preview"]
        for img in previews:
            self.assertFalse(_same(img, self.base),
                             "規則4: 土台（裏の生成画像）が表示の通り道（on_preview）に出ている")
        self.assertFalse(_same(self.got["image"], self.base),
                         "規則4: 最後の絵が土台そのものになっている")
        for row in self.got["history"]:
            if row.get("image"):
                saved = Image.open(row["image"]).convert("RGB")
                self.assertFalse(_same(saved, self.base),
                                 f"規則4: 土台が工程「{row['phase']}」の絵として保存されている")
        self.assertNotIn("土台", results_and_progress.ResultsAndProgressMixin.PRO_LAYERS,
                         "規則4: 窓のレイヤー構成に土台のレイヤーがある")

    # -- 規則 5 -------------------------------------------------------------
    def test_rule5_generation_only_builds_the_foundation(self):
        calls = [ev for ev in EVENTS if ev[0] in ("paint", "refine", "redraw")]
        self.assertEqual(len(calls), 1, calls)
        method, prompt, has_base, _strength = calls[0]
        self.assertEqual((method, prompt, has_base), ("paint", PROMPT, False))

    # -- 規則 6 -------------------------------------------------------------
    def test_rule6_qc_measures_what_the_phase_drew(self):
        measured = [ev[1] for ev in self.rough_seg if ev[0] == "request"]
        self.assertTrue(measured, "構図ラフの検品が測った絵が記録に無い")
        saved_path = self.rows["構図ラフ"].get("image")
        self.assertTrue(saved_path, "構図ラフの工程の絵が保存されていない")
        saved = Image.open(saved_path).convert("RGB")
        for img in measured:
            self.assertTrue(_same(img, saved),
                            "規則6: 構図ラフの検品が測った絵が、工程の成果として保存された絵と違う"
                            "（検品が、その工程の描いた物ではなく別の絵を測っている）")

    # -- 工程の順（Issue #453） ------------------------------------------------
    def test_issue453_phases_run_and_show_in_the_user_order(self):
        """Pro の工程が、利用者の決めた順（構図ラフ → アタリ → 描き込みラフ → … → 下塗り → 細部 → 影）で描かれ、
        「工程 i/N 名前」の知らせと窓のレイヤーにもその順で出ること。前は構図ラフと描き込みラフが 1 枚のラフ画で、
        ディテールはハイライトの後にあった"""
        said = [ev[1] for ev in EVENTS if ev[0] == "say" and ev[1].startswith("工程 ") and "／描く」" in ev[1]]
        heads = [m.split("「", 1)[1].split("／", 1)[0] for m in said]
        drawn = [n for n in USER_ORDER if n in heads]
        self.assertEqual([h for h in dict.fromkeys(heads) if h in USER_ORDER], drawn)
        for name in ("構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "下塗り", "影", "明暗", "ハイライト"):
            self.assertIn(name, heads, f"「{name}／描く」の知らせがありません")
        self.assertNotIn("光源", heads, "利用者の工程の表に無い光源を見せた")
        shown = [ev[1].info[phases.PHASE_TAG]["phase"] for ev in EVENTS if ev[0] == "preview"]
        order = [n for n in dict.fromkeys(shown) if n in USER_ORDER]
        self.assertEqual(order, [n for n in USER_ORDER if n in order], "窓へ渡した工程の絵の順が利用者の表と違う")
        self.assertLess(order.index("アタリ"), order.index("描き込みラフ"))
        self.assertLess(order.index("描き込みラフ"), order.index("線画"))

    def test_issue453_composition_rough_leaves_details_to_the_drawn_in_rough(self):
        """構図ラフは主役・配置・大きな形だけ（細部と鉛筆の明暗を描かない）、描き込みラフはアタリの後に細部と明暗を鉛筆で描く"""
        tags = [ev[1].info[phases.PHASE_TAG] for ev in EVENTS if ev[0] == "preview"]
        rough = next(t for t in tags if t["phase"] == "構図ラフ")
        drawn_in = next((t for t in tags if t["phase"] == "描き込みラフ"), None)
        self.assertEqual(rough["layer"], "構図ラフ")
        self.assertFalse({line["what"] for line in rough["strokes"]} & set(phases.ROUGH_DETAIL_ONLY),
                         "構図ラフに細部か鉛筆の明暗の線を描いた")
        self.assertIsNotNone(drawn_in, "描き込みラフを窓に渡していない")
        self.assertEqual(drawn_in["layer"], "描き込みラフ")
        self.assertEqual(drawn_in["tool"], "pencil", "描き込みラフは鉛筆だけで描く")
        whats = {line["what"] for line in drawn_in["strokes"]}
        self.assertTrue(whats and whats <= set(phases.ROUGH_DETAIL_ONLY), whats)
        self.assertIn("調子", whats, "描き込みラフに鉛筆の明暗が無い")
        self.assertEqual(self.rows["描き込みラフ"]["numbers"]["rough_detail"]["strokes"], len(drawn_in["strokes"]))

    def test_rule6_phase_layers_are_kept_separately(self):
        files = {p.name: p for p in self.keep.glob("layer-05-*.png")}
        want = {"layer-05-ラフ.png", "layer-05-線画.png", "layer-05-清書.png", "layer-05-下塗り.png"}
        self.assertTrue(want <= set(files),
                        f"規則6: 工程ごとのレイヤーがファイルに残っていない（ある物: {sorted(files)}）")
        line = Image.open(files["layer-05-線画.png"]).convert("RGB")
        clean = Image.open(files["layer-05-清書.png"]).convert("RGB")
        basecoat = Image.open(files["layer-05-下塗り.png"]).convert("RGB")
        self.assertFalse(_same(line, clean), "規則6: 線画と清書のレイヤーが同じ絵になっている")
        self.assertFalse(_same(clean, basecoat), "規則6: 清書と下塗りのレイヤーが同じ絵になっている")


class RoughPictureTest(unittest.TestCase):
    def test_pro_checks_the_visible_rough_before_inspecting_the_foundation(self):
        """窓と同じ Pro 経路。構図ラフの検品に土台の色絵を混ぜない。"""
        events = []
        drawing = False

        class Checks(_RecChecks):
            @staticmethod
            def request(image, prompt):
                events.append(("request" if drawing else "foundation", image.copy()))
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        class EndOfRough(Exception):
            pass

        def say(message):
            nonlocal drawing
            if "「構図ラフ／描く」" in message:
                drawing = True
            if "「アタリ／描く」" in message:
                raise EndOfRough

        with TemporaryDirectory() as tmp, self.assertRaises(EndOfRough):
            phases.draw(_RecPainter(), PROMPT, 5, SIZE, Path(tmp),
                        checks=Checks, prefer_quality=True, say=say,
                        on_preview=lambda im: events.append(("preview", im.copy())))
        shown = next((im for typ, im in events
                      if typ == "preview" and im.info[phases.PHASE_TAG]["phase"] == "構図ラフ"), None)
        self.assertIsNotNone(shown)
        self.assertTrue(shown.info[phases.PHASE_TAG]["strokes"])
        measured = [im for typ, im in events if typ == "request"]
        self.assertTrue(measured)
        self.assertTrue(all(_same(im, shown) for im in measured), "別の絵を構図ラフとして検品した")
        foundation = [im for typ, im in events if typ == "foundation"]
        self.assertEqual(len(foundation), 1)
        self.assertFalse(_same(foundation[0], shown))

    def test_rough_layer_keeps_the_saved_pencil_page_at_the_line_stage(self):
        painter = _RecPainter()
        with TemporaryDirectory() as tmp:
            result = pro_stop.draw(painter, PROMPT, 5, SIZE, Path(tmp), checks=_RecChecks, prefer_quality=True)
            row = next(row for row in result["phases"] if row["phase"] == "構図ラフ")
            with Image.open(row["image"]) as saved, Image.open(Path(tmp) / "layer-03-ラフ.png") as layer:
                self.assertTrue(_same(saved, layer), "線画に進むと別の絵で構図ラフレイヤーを上書きした")


# 利用者の決めた工程の画材の表。この表を変えるのは利用者の指示があったときだけ。
# 変えるときは docs/knowledge/decisions.md に、指示の日付と原文を書いてから変える。
# AI の判断（見た目が良くなる、模型に合う等）で変えてはならない（0.1.293 で線画を勝手に鉛筆にした）。
USER_MEDIA = {"構図ラフ": "pencil", "アタリ": "color_pencil", "描き込みラフ": "pencil", "線画": "pen", "清書": "gpen",
              "下塗り": "brush", "細部": "brush", "影": "brush", "明暗": "brush", "ハイライト": "brush", "仕上げ": "brush"}
# 利用者の決めた工程の順（Issue #453、2026-12-18 12:20 JST 確定）。前の単一の「ラフ画」は構図ラフと描き込みラフに分けた
USER_ORDER = ("構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "下塗り", "細部", "影", "明暗", "ハイライト", "仕上げ")


class PhaseOrderLockTest(unittest.TestCase):
    """工程の名前と順を、設計の表・描く側・見せる側・窓のレイヤーの 4 か所で利用者の表（Issue #453）に固定する"""

    def test_design_table_is_the_user_order(self):
        from atelier.ai import pro_design as d
        self.assertEqual(d.NAMES, USER_ORDER)
        self.assertEqual([p.order for p in d.PHASES], list(range(1, len(USER_ORDER) + 1)))
        self.assertEqual(d.SKETCHES, ("構図ラフ", "アタリ", "描き込みラフ"))

    def test_drawing_side_and_display_follow_the_same_order(self):
        from atelier.ui import phase_display
        self.assertEqual([n for n in phases.NAMES if n not in phases.HIDDEN], list(USER_ORDER))
        self.assertEqual(list(phase_display.SHOWN), list(USER_ORDER))
        self.assertEqual(phases.NAMES[phases.LATE_FROM], "線画")

    def test_old_saved_work_resumes_on_the_same_named_phases(self):
        """#453 の前の 12 の工程で保存した途中の作業は、工程の名前で今の番号へ移して再開する（受け入れ試験 2。番号がずれて別の工程に飛ばない）。
        線画まで描いた所で保存した記録は、次に清書へ進み、細部（前のディテール）は下塗りの後・影の前に回る"""
        old = phases.OLD_FULL
        steps = [{"kind": "draw", "phase": k} for k in range(len(old))] + [{"kind": "finish", "phase": old.index("ディテール")}]
        pos = old.index("線画")
        saved = {"plan": {"steps": steps, "pos": pos}, "visits": [1] * (pos + 1) + [0] * (len(old) - pos - 1),
                 "final": {old.index("ラフ画"): "rough.png", old.index("アタリ"): "atari.png"},
                 "tries": {f"{old.index('ディテール')}:ディテール": 1}}
        got = phases.read_old_phases(saved, list(phases.NAMES))
        names = list(phases.NAMES)
        self.assertEqual(len(got["visits"]), len(names))
        self.assertEqual(got["final"], {names.index("構図ラフ"): "rough.png", names.index("アタリ"): "atari.png"})
        self.assertEqual(got["visits"][names.index("描き込みラフ")], 0, "前の記録に無い描き込みラフを描いたことにした")
        self.assertEqual(got["tries"], {f"{names.index('細部')}:ディテール": 1})
        order = [names[st["phase"]] for st in got["plan"]["steps"]]
        self.assertEqual(order[got["plan"]["pos"]], "線画", "再開する位置が別の工程に飛んだ")
        rest = [n for st, n in zip(got["plan"]["steps"][pos + 1:], order[pos + 1:]) if st["kind"] == "draw"]
        self.assertEqual(rest, ["清書", "下塗り", "光源", "細部", "影", "明暗", "ハイライト", "仕上げ"])
        self.assertEqual(got["plan"]["steps"][-1], {"kind": "finish", "phase": names.index("仕上げ")})

    def _old_saved(self, pos, done):
        old = phases.OLD_FULL
        steps = [{"kind": "draw", "phase": k, "item": "", "status": "done" if k < done else "todo"} for k in range(len(old))]
        return {"plan": {"steps": steps, "pos": pos}, "visits": [1] * done + [0] * (len(old) - done)}

    def test_old_saved_work_before_rough_gets_the_rough_detail_phase(self):
        """#491: 旧版でラフ画を描く前に保留した作業は、今の構図ラフが細部と調子の線を描き込みラフへ回すので、
        描き込みラフの工程をアタリの後に足す（足さないと、旧版で描いていた細部と明暗の線が描かれない）"""
        names = list(phases.NAMES)
        got = phases.read_old_phases(self._old_saved(pos=1, done=1), names)
        draws = [names[s["phase"]] for s in got["plan"]["steps"] if s["kind"] == "draw"]
        self.assertEqual(draws[:5], ["目的", "構図ラフ", "アタリ", "描き込みラフ", "線画"])
        self.assertEqual(got["visits"][names.index("描き込みラフ")], 0)

    def test_old_saved_work_after_rough_does_not_draw_the_detail_twice(self):
        """#491: 旧版のラフ画で細部まで描き終えた作業には、描き込みラフを足さない（二重に描かない）"""
        names = list(phases.NAMES)
        got = phases.read_old_phases(self._old_saved(pos=2, done=2), names)
        draws = [names[s["phase"]] for s in got["plan"]["steps"] if s["kind"] == "draw"]
        self.assertNotIn("描き込みラフ", draws)

    def test_window_layers_follow_the_same_order(self):
        from atelier.paint import pro_layers
        from atelier.ai import pro_design as d
        self.assertEqual([k for k in pro_layers.KINDS if k not in pro_layers.SPLITS.values()], [p.layer for p in d.PHASES])
        self.assertEqual(pro_layers.LINE_KINDS, ("構図ラフ", "アタリ", "描き込みラフ", "線画", "清書"))
        self.assertEqual(pro_layers.PENCIL_KINDS, ("構図ラフ", "描き込みラフ"))
        self.assertEqual(results_and_progress.ResultsAndProgressMixin.PRO_LAYERS[1:], tuple(pro_layers.KINDS))


class PhaseMediumLockTest(unittest.TestCase):
    """工程の画材を、表（pro_design.PHASES）・文書（design-rules.md）・描く側・窓のレイヤーの 4 か所で固定する"""

    def test_table_matches_the_user_decision(self):
        from atelier.ai import pro_design as d
        self.assertEqual({p.name: p.medium for p in d.PHASES}, USER_MEDIA,
                         "利用者の決めた工程の画材と表が違う。利用者の指示なしに変えていないか")

    def test_design_rules_document_states_the_same_media(self):
        text = (ROOT / "docs" / "knowledge" / "design-rules.md").read_text(encoding="utf-8")
        self.assertIn("ラフは鉛筆、線画はペン、清書は Gペンで描く", text)
        doc = __import__("atelier.ai.pro_design", fromlist=["x"]).__doc__
        self.assertIn("構図ラフ（鉛筆）→ アタリ（色鉛筆）→ 描き込みラフ（鉛筆）→ 線画（ペン）→ 清書（G ペン）→ 下塗り → 細部 → 影 → 明暗 → ハイライト → 仕上げ", doc)

    def test_drawing_side_and_window_layers_use_the_same_media(self):
        from atelier.ai import pro_design as d
        from atelier.paint import pro_layers
        for p in d.LINES:
            self.assertEqual(phases.TOOL_OF[p.name], USER_MEDIA[p.name], p.name)
            self.assertEqual(phases.tool_of(p.name), USER_MEDIA[p.name], p.name)
        for kind, tool in pro_layers.TOOL_OF.items():
            name = d.phase(kind).name if d.phase(kind) else kind
            if name in USER_MEDIA:
                self.assertEqual(tool, USER_MEDIA[name], f"窓のレイヤー「{kind}」の画材")
        self.assertEqual(pro_layers.TOOL_OF.get("線画"), "pen")


if __name__ == "__main__":
    unittest.main()
