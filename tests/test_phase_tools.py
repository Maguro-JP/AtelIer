"""Pro モードの工程ごとの画材（atelier/ai/phases.py）を、偽の描き手で確かめる。

利用者の設計: 頼みに画材の指定が無ければ、構図ラフは鉛筆、アタリは色鉛筆（線とパースを引く）、線画は細いペン、
清書は G ペン（線画のあとの 1 つの工程）、そのあと色。指定があれば、線の工程はその画材で描く。
前は清書が線画の工程の中の後処理で、線画の絵がそのまま G ペンの線になり、「工程 i/N 名前」に清書が出ず、
アタリの絵は窓で色を捨てた鉛筆の線になっていた。ここでは、
- 清書が線画の次の工程として表示・記録に出て、線画は細いペンの言葉、清書は G ペンの言葉で描くこと
- 工程の絵の印（PHASE_TAG）に、窓が描くレイヤー（layer）と筆の画材（tool）が入ること
- アタリのレイヤーに渡す絵が、白い紙の上の色の線（部位の色の線とパースの線）であること
- 清書を足しても、ほかの工程で模型に渡る言葉・種・強さ・歩数が前の版と同じであること（改悪しない）
- 清書の工程が無かった版の途中保存から、工程を名前で合わせて続けられること
を確かめる"""
import os
import pickle
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import atari_guides as ag  # noqa: E402
from atelier.files import pause_keep as pausekeep  # noqa: E402
from atelier.paint import pro_layers  # noqa: E402
from tests.test_phases import Painter, CLEAN_HAND  # noqa: E402
from tests.test_atari_guides import base_figure, labels_of  # noqa: E402


class Rec(Painter):
    """模型の呼び出し（描く・描き重ね・囲みの直し）を、言葉・種・強さ・歩数で記録する偽の描き手"""

    fail_on = None   # 言葉を受けて真を返す関数。真になった描き重ねで 1 度だけ落ちる（一時停止を起こす）

    def __init__(self):
        super().__init__()
        self.rec = []   # 試験の記録（FakePainter の calls とは別に持つ）

    def paint(self, prompt, seed, on_step=None, **kw):
        self.rec.append({"op": "paint", "prompt": prompt, "seed": seed, "steps": self.steps,
                           "base": kw.get("base") is not None, "strength": kw.get("strength")})
        return super().paint(prompt, seed, on_step=on_step, **kw)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        if self.fail_on and self.fail_on(prompt):
            self.fail_on = None
            raise RuntimeError("試験のための打ち切り")
        self.rec.append({"op": "refine", "prompt": prompt, "seed": seed, "steps": self.steps, "strength": strength})
        from PIL import ImageChops
        return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 3 + seed % 5))

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.rec.append({"op": "redraw", "prompt": prompt, "seed": seed, "steps": self.steps, "strength": kw.get("strength")})
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


class Clean:
    """崩れを返さない偽の検品"""

    @staticmethod
    def request(image, prompt):
        return {"readable": True, "missing": [], "extra": [], "read": []}

    @staticmethod
    def body(image, prompt, tags=None):
        return {"readable": True, "bad": []}

    @staticmethod
    def points(image):
        return {"readable": True, "points": {}}

    @staticmethod
    def pose(image):
        return {"readable": True, "bad": [], "map": image}

    @staticmethod
    def hands(image, prompt):
        return dict(CLEAN_HAND)


def run(prompt, painter=None, **kw):
    """偽の描き手で 1 枚描き、(結果, 描き手, 窓に渡った工程の絵, 知らせ) を返す"""
    painter = painter or Rec()
    shown, said = [], []
    with TemporaryDirectory() as d:
        got = phases.draw(painter, prompt, 7, (64, 96), Path(d) / "k", say=said.append, checks=Clean,
                          on_preview=lambda im: shown.append(im) if phases.PHASE_TAG in im.info else None, **kw)
    return got, painter, shown, said


def brief(calls):
    return [(c["op"], c["prompt"], c["seed"], c["steps"], c.get("strength")) for c in calls]


# 前の版（3655d53、清書の工程の無い版）で、同じ頼み・同じ種・同じ偽の検品のときに模型に渡った呼び出し。
# 清書を工程にしても、清書の G ペンの描き重ね 1 回のほかは、これと同じでなければならない
P, R = "1girl, red scarf", phases.ROUGH_WORDS
# アタリの下描きと線画は、模型の歩数を減らさず頼んだ歩数（20）で描く（0.1.322 で質を下げる歩数の減らし 10・16 を外した）
BEFORE_PLAIN = [
    ("paint", P, 7, 20, None),
    ("refine", f"{P}, {R}", 7, 20, 0.45),
    ("refine", f"{P}, {phases.PEN_WORDS}", 7, 20, 0.45),
    ("refine", P, 7, 20, 0.52),
    ("redraw", P, 733, 20, 0.45), ("redraw", P, 1249, 20, 0.5), ("redraw", P, 1765, 20, 0.55),
    ("redraw", P, 795, 20, 0.45), ("redraw", P, 1311, 20, 0.5), ("redraw", P, 1827, 20, 0.55),
]
L = f"{P}, lineart"
BEFORE_LINEART = [
    ("paint", L, 7, 20, None),
    ("refine", f"{L}, {R}", 7, 20, 0.45),
    ("refine", f"{L}, {phases.PEN_WORDS}", 7, 20, 0.45),
    ("refine", f"{L}, {phases.GPEN_WORDS}", 7, 20, 0.35),
]


class CleanPhaseTest(unittest.TestCase):
    def test_clean_is_the_phase_after_line_art(self):
        """清書は線画の次の 1 つの工程で、工程の表示「工程 i/N「清書／描く」」と記録に出る"""
        i = phases.NAMES.index("線画")
        self.assertEqual(phases.NAMES[i - 1:i + 3], ["描き込みラフ", "線画", "清書", "下塗り"])   # #453: 描き込みラフ → 線画 → 清書
        got, _p, _s, said = run(P)
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        self.assertTrue(any("「清書／描く」" in m for m in said if m.startswith("工程 ")), said[:40])
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertEqual(rows["清書"]["numbers"].get("brush"), "gpen")
        self.assertEqual(rows["線画"]["numbers"].get("brush"), "pen")
        self.assertNotIn("clean_brush", rows["線画"]["numbers"])   # 線画の中ではもう清書しない

    def test_line_art_with_pen_then_clean_with_gpen(self):
        """線画は細いペンの言葉、清書は G ペンの言葉で描き重ねる（G ペンの強弱は清書だけ）"""
        _got, p, _s, _said = run(P)
        refines = [c for c in p.rec if c["op"] == "refine"]
        pen = [c for c in refines if c["prompt"].endswith(phases.PEN_WORDS)]
        gpen = [c for c in refines if c["prompt"].endswith(phases.GPEN_WORDS)]
        self.assertEqual(len(pen), 1, brief(refines))
        self.assertEqual(len(gpen), 1, brief(refines))
        self.assertEqual(gpen[0]["strength"], phases.SHINE)
        self.assertLess(refines.index(pen[0]), refines.index(gpen[0]))

    def test_other_phases_keep_words_seeds_strength_steps(self):
        """清書の G ペンの 1 回のほかは、前の版と同じ言葉・種・強さ・歩数で模型を呼ぶ。
        線画だけの頼みも前の版と全く同じ。構図ラフは模型を呼ばず、土台から読み取って鉛筆の
        ストロークで描くので、ラフの画材の言葉で模型を呼ぶのはアタリの下描きの 1 回だけ
        （昔は構図ラフも土台のすぐあとに描き重ねていた。B-144）"""
        _got, p, _s, _said = run(P)
        calls = brief(p.rec)
        added = [c for c in calls if c not in BEFORE_PLAIN]
        # 清書の G ペンの 1 回と、ディテールの描き足しの 1 回（頼みの言葉だけで描き足す）
        self.assertEqual(added, [("refine", f"{P}, {phases.GPEN_WORDS}", 7, 20, phases.SHINE),
                                 ("refine", P, 7, 20, phases.SHINE)])
        self.assertEqual([c for c in calls if c not in added], BEFORE_PLAIN)
        _got2, p2, _s2, said2 = run(L)
        # 線画だけの頼みは前の版と全く同じ言葉・種・強さ・歩数で模型を呼ぶ。0.1.227 でラフ画が絵の輪郭の鉛筆の線になってから、
        # 線の絵に途切れが残らず、線の途切れの直し（redraw）は呼ばない。途切れの確かめは毎回通り、崩れを見つけていないこと
        # （確かめを飛ばして呼び数が減ったのではないこと）も見る
        self.assertEqual(brief(p2.rec), BEFORE_LINEART)
        self.assertTrue(any("「線の仕上げ／確かめる 線の途切れ」: 崩れは見つかりませんでした" in m for m in said2), said2[-20:])

    def test_line_art_request_keeps_line_finish(self):
        """線画だけの頼みは前のまま、線画の次が線の仕上げで終わり、清書の工程を置かない"""
        got, _p, _s, _said = run(L)
        self.assertEqual([r["phase"] for r in got["phases"]], ["目的", "構図ラフ", "アタリ", "描き込みラフ", "線画", "線の仕上げ"])
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertEqual(rows["線画"]["numbers"].get("clean_brush"), "gpen")   # 線画の中で清書する（前のまま）

    def test_pro_line_art_mentioned_with_requested_coloring_does_not_skip_color(self):
        # A request can specify how to draw the ink without making ink the final output.
        for prompt in ("1girl, black line art, red and blue fill, highlights",
                       "赤いリンゴの線画を引き、赤で下塗りして光とハイライトを足す"):
            with self.subTest(prompt=prompt):
                self.assertFalse(phases.wants_line_art(prompt))
                self.assertTrue(phases.wants_strong_lines(prompt))
                got, _p, _s, _said = run(prompt, prefer_quality=True, only_draw=True)
                names = [step["name"] for step in got["plan"]]
                self.assertIn("清書／描く", names)
                self.assertIn("下塗り／描く", names)
                self.assertIn("影／描く", names)
                self.assertNotIn("線の仕上げ／描く", names)

    def test_line_art_only_does_not_treat_subject_colors_as_coloring(self):
        self.assertTrue(phases.wants_line_art("line art of a red apple"))
        self.assertTrue(phases.wants_line_art("赤いリンゴの線画だけ、下塗りなし"))
        self.assertTrue(phases.wants_line_art("line art only, no color fill"))
        self.assertTrue(phases.wants_line_art("monochrome, highlights"))


class ToolTagTest(unittest.TestCase):
    def tags(self, shown):
        return [(im.info[phases.PHASE_TAG]["phase"], im.info[phases.PHASE_TAG]["layer"], im.info[phases.PHASE_TAG]["tool"])
                for im in shown]

    def test_each_phase_tells_layer_and_tool(self):
        """工程の絵の印に layer と tool が入る。アタリの工程はアタリのレイヤー（色鉛筆）だけに渡し、鉛筆の下描きで構図ラフのレイヤーを描き変えない"""
        _got, _p, shown, _said = run(P)
        tags = self.tags(shown)
        for want in (("構図ラフ", "構図ラフ", "pencil"), ("アタリ", "アタリ", "color_pencil"),
                     ("線画", "線画", "pen"), ("清書", "清書", "gpen"), ("下塗り", "塗り", "brush")):
            self.assertIn(want, tags)
        self.assertNotIn(("アタリ", "構図ラフ", "pencil"), tags)
        layers = [t[1] for t in tags]
        self.assertLess(layers.index("清書"), layers.index("塗り"))
        for im in shown:
            info = im.info[phases.PHASE_TAG]
            # 構図ラフ・アタリ・描き込みラフの絵には、その絵を描いたストロークの並び（strokes）も付く（F97）。ほかの工程には付かない
            # later は、このあと筆が描く線の工程と色の工程の数（裏を待つ間の筆の速さを決める）。色の工程に入ったら線は残っていない
            want_keys = {"phase", "no", "need", "total", "layer", "tool", "later"}
            if info["layer"] in pro_layers.COLOR_KINDS:
                self.assertEqual(info["later"][0], 0, info["phase"])
            if info["layer"] in ("構図ラフ", "アタリ", "描き込みラフ"):
                want_keys.add("strokes")
            self.assertEqual(set(info), want_keys | ({"keep_ink"} if info["layer"] == "塗り" else set()))

    def test_requested_medium_wins_for_line_phases(self):
        """頼みに画材の指定があれば、線の工程の tool はその画材。色の工程は筆のまま"""
        _got, _p, shown, _said = run(f"{P}, 水彩")
        for phase, layer, tool in self.tags(shown):
            if layer in pro_layers.COLOR_KINDS:   # 塗り・影・明暗・ハイライト・仕上げは筆
                self.assertEqual(tool, "brush")
            else:
                self.assertEqual(tool, "watercolor", (phase, layer))

    def test_atari_layer_gets_colored_lines_on_white(self):
        """アタリのレイヤーに渡す絵は、白い紙の上の色の線（色を捨てない）"""
        _got, _p, shown, _said = run(P)
        atari = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] == "アタリ"]
        self.assertEqual(len(atari), 1)
        a = np.asarray(atari[0].convert("RGB"), dtype=np.int16)
        sat = a.max(axis=2) - a.min(axis=2)
        self.assertGreater(int((sat > 60).sum()), 20)   # 色の線がある
        self.assertGreater(float((a.min(axis=2) > 240).mean()), 0.6)   # 地は白い紙

    def test_tool_of_reads_layer_without_tool(self):
        """tool の無い前の版の印でも、工程の名前から画材を決められる（窓が使う tool_of）"""
        self.assertEqual(phases.tool_of("サムネイル"), "pencil")   # 前の名前も読み替える
        self.assertEqual(phases.tool_of("清書"), "gpen")
        self.assertEqual(phases.tool_of("影"), "brush")
        self.assertEqual(phases.tool_of("線画", "watercolor"), "watercolor")
        self.assertEqual(phases.layer_of("清書"), "清書")


class PhaseNoticeAndLayerTest(unittest.TestCase):
    """描く工程の後の知らせ、清書の工程の絵の残し方、アタリの下描きの渡し先"""

    def test_unchanged_note_only_for_unchanged_phases(self):
        """「描き重ねても絵は変わりませんでした。絵は前のまま…」は、絵の変わらなかった工程にだけ出す。
        前は分岐が崩れて、絵の変わった線画・下塗り・影にも出ていた（線画だけの頼みの線画にも）"""
        for prompt, painter in ((P, None), (P, Painter()), (L, None)):
            got, _p, _s, said = run(prompt, painter=painter)
            idle = {m.split("」")[0].lstrip("「") for m in said if "絵は前のまま、この工程の確かめへ進みます" in m}
            changed = {r["phase"] for r in got["phases"] if r.get("changed")}
            self.assertFalse(idle & changed, (prompt, sorted(idle & changed)))

    def test_clean_phase_is_kept_even_when_lines_do_not_change(self):
        """清書は 1 つの工程として見える（利用者の設計）。G ペンの清書で線画の線がほとんど変わらなかった回も、
        清書の工程の絵を残し（描き終わりの隠しレイヤー「工程 n: 清書」になる）、累計の工程の数に数える"""
        got, _p, shown, _said = run(P, painter=Painter())   # 描き重ねの無い模型: 清書は線に沿って G ペンでなぞり直す（can_line の道）
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertTrue(rows["清書"].get("image"), rows["清書"])
        totals = {im.info[phases.PHASE_TAG]["layer"]: im.info[phases.PHASE_TAG]["total"] for im in shown}
        self.assertGreater(totals["清書"], totals["線画"])

    def test_atari_sketch_does_not_overwrite_rough_layer(self):
        """工程ごとに新しいレイヤーに描く（利用者の設計）。構図ラフのレイヤーには構図ラフの工程の絵だけを渡し、
        アタリの工程の鉛筆の下描き（次の線画の土台）で構図ラフのレイヤーを描き変えない。アタリのレイヤーは色鉛筆の線"""
        for painter in (None, Painter()):
            _got, _p, shown, _said = run(P, painter=painter)
            tags = [im.info[phases.PHASE_TAG] for im in shown]
            self.assertEqual([t["phase"] for t in tags if t["layer"] == "構図ラフ"], ["構図ラフ"])
            atari = [t for t in tags if t["phase"] == "アタリ"]
            self.assertTrue(atari)
            self.assertEqual({(t["layer"], t["tool"]) for t in atari}, {("アタリ", "color_pencil")})


class ProgressToolTest(unittest.TestCase):
    def test_ink_only_publishes_accepted_phase_pictures(self):
        shown = []
        with TemporaryDirectory() as d:
            phases.draw(Painter(), P, 7, (64, 96), Path(d) / "k", checks=Clean, on_preview=shown.append)
        self.assertFalse(any(im.info.get(phases.TOOL_TAG) in ("pen", "gpen") for im in shown))
        tags = [im.info.get(phases.PHASE_TAG, {}) for im in shown]
        self.assertIn(("線画", "pen"), [(t.get("layer"), t.get("tool")) for t in tags])
        self.assertIn(("清書", "gpen"), [(t.get("layer"), t.get("tool")) for t in tags])


class LineArtNoticeTest(unittest.TestCase):
    def test_line_art_request_says_line_art_cleans_in_place(self):
        """線画だけの頼みには清書の工程が無く、線画の工程の中で清書する。線画の説明に「次の清書」を出さない"""
        _got, _p, _s, said = run(L)
        line = [m for m in said if m.startswith("工程 ") and "「線画／" in m]
        self.assertTrue(line, said[:40])
        self.assertFalse([m for m in line if "次の清書" in m], line[:3])
        self.assertTrue([m for m in line if "清書で仕上げる" in m], line[:3])
        _got, _p, _s, said = run(P)   # 清書の工程のある回は今の説明のまま
        self.assertTrue([m for m in said if m.startswith("工程 ") and "「線画／" in m and "次の清書" in m])


class ReviewFindingsTest(unittest.TestCase):
    """確かめで見つかった、清書が線画と同じ絵になる・色鉛筆の指定が鉛筆になる・アタリの印の累計が 1 つ少ない、の 3 つ"""

    def by_phase(self, shown):
        got = {}
        for im in shown:
            got[im.info[phases.PHASE_TAG]["phase"]] = im
        return got

    def test_clean_differs_from_line_art_without_refine(self):
        """描き重ね（refine）の無い、線に沿って描ける模型でも、清書は G ペンでなぞり直す。前は清書の絵が線画の絵と
        1 画素も違わず、同じ絵を 2 枚のレイヤーに置いていた。清書の線も色の無い線にそろえる"""
        painter = Painter()
        _got, _p, shown, _said = run(P, painter=painter)
        pics = self.by_phase(shown)
        a = np.asarray(pics["線画"].convert("RGB"), np.int16)
        b = np.asarray(pics["清書"].convert("RGB"), np.int16)
        self.assertGreater(int((np.abs(a - b).max(axis=2) > 0).sum()), 0)
        self.assertEqual(int(((b.max(axis=2) - b.min(axis=2)) > 60).sum()), 0)   # 清書は色の無い線
        self.assertEqual([c for c in painter.calls if c[0].endswith(phases.GPEN_WORDS)], [(f"{P}, {phases.GPEN_WORDS}", 7)])   # G ペンでなぞるのは 1 回

    def test_color_pencil_request_is_color_pencil(self):
        """頼みの「色鉛筆」は色鉛筆の指定として読む（前は鉛筆として読み、線の工程の筆が鉛筆になった）。
        模型に渡る言葉は鉛筆の指定のときと同じ（画材の言葉を増やさない）"""
        self.assertEqual(phases.request_medium("色鉛筆で描いた絵"), "color_pencil")
        self.assertEqual(phases.request_medium("1girl, colored pencil"), "color_pencil")
        self.assertEqual(phases.request_medium("鉛筆の画像"), "pencil")
        _got, cp, shown, _said = run(f"{P}, 色鉛筆")
        for im in shown:
            t = im.info[phases.PHASE_TAG]
            self.assertEqual(t["tool"], "brush" if t["layer"] in pro_layers.COLOR_KINDS else "color_pencil", t)
        _got, pp, _s, _said = run(f"{P}, 鉛筆")
        self.assertEqual([c[:1] + (c[1].replace("色鉛筆", "鉛筆"),) + c[2:] for c in brief(cp.rec)], brief(pp.rec))

    def test_accepted_pen_pictures_have_no_color(self):
        """細いペンと G ペンで採用した線画と清書は、紙と線にそろえる。"""
        _got, _painter, shown, _said = run(P)
        ink = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] in ("線画", "清書")]
        self.assertTrue(ink)
        for im in ink:
            a = np.asarray(im.convert("RGB"), np.int16)
            self.assertEqual(int(((a.max(axis=2) - a.min(axis=2)) > 15).sum()), 0)

    def test_atari_tag_counts_its_own_picture(self):
        """アタリの色鉛筆の線の印の total は、アタリの絵を数えたあとの累計（前は構図ラフの累計のまま渡していた）"""
        got, _p, shown, _said = run(L)
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertTrue(rows["アタリ"].get("changed"), rows["アタリ"])
        tags = [im.info[phases.PHASE_TAG] for im in shown]
        rough = max(t["total"] for t in tags if t["phase"] == "構図ラフ")
        atari = [t["total"] for t in tags if t["phase"] == "アタリ"]
        self.assertEqual(atari, [rough + 1])


class PerspectiveTest(unittest.TestCase):
    def test_eye_level_and_ground_from_the_base(self):
        """目の高さの線は顔の目の高さ、足元の線は靴の下の端から引く。背景に直線の無い絵は消失点の線を引かずに訳を残す"""
        base = base_figure()
        guides, info = ag.derived_atari(base, labels=labels_of())
        img, rec = ag.with_perspective(guides, base, info)
        self.assertIn("eye_level", rec["drawn"])
        self.assertIn("ground", rec["drawn"])
        self.assertIn("vanish", rec["unread"])
        face = info["elements"]["face"]["box"]
        self.assertEqual(rec["eye_level"]["row"], face[1] + int((face[3] - face[1]) * 0.45))
        self.assertEqual(rec["ground"]["row"], info["elements"]["shoes"]["box"][3] - 1)
        a = np.asarray(img.convert("RGB"), dtype=np.int16)
        for name in ("eye_level", "ground"):
            row = a[rec[name]["row"]]
            near = np.abs(row - np.array(ag.PERSPECTIVE_COLORS[name])).max(axis=1) <= 2
            self.assertGreater(float(near.mean()), 0.3, name)   # 絵の幅にわたって線がある（主役の線の所は部位の色が勝つことがある）

    def test_cut_feet_leave_no_ground_line(self):
        """足元が絵の外（主役の下の端が絵の下の縁に付いている）なら、足元の線は引かない"""
        base = base_figure().crop((0, 0, 128, 170))
        guides, info = ag.derived_atari(base, labels=labels_of()[:170])
        _img, rec = ag.with_perspective(guides, base, info)
        self.assertNotIn("ground", rec["drawn"])
        self.assertIn("ground", rec["unread"])


    def test_failed_measure_keeps_its_reason(self):
        """地平線や消失点を測る処理が落ちたときは、落ちた訳を記録に残す（線が無いのか、測れなかったのかを見分ける）"""
        from unittest import mock
        from atelier.ai import phase_tools as pt
        base = base_figure()
        guides, info = ag.derived_atari(base, labels=labels_of())

        def boom(_im):
            raise ValueError("試験のための失敗")
        with mock.patch.object(pt, "vanishing", boom), mock.patch.object(pt, "horizon", boom):
            _img, rec = ag.with_perspective(guides, base, info)
            self.assertIn("試験のための失敗", rec["unread"]["vanish"])
            self.assertIn("eye_level", rec["drawn"])   # 顔の目の高さで引けた
            self.assertIn("試験のための失敗", rec["eye_level"].get("horizon_error", ""))
            no_face = dict(info, elements={k: v for k, v in info["elements"].items() if k != "face"})
            _img, rec = ag.with_perspective(guides, base, no_face)
            self.assertIn("試験のための失敗", rec["unread"]["eye_level"])
        _img, rec = ag.with_perspective(guides, base, info)   # 落ちない回は今までの訳のまま
        self.assertEqual(rec["unread"]["vanish"], "背景に測れる斜めの直線が 2 本ありません")


class ProgressFileTest(unittest.TestCase):
    def test_window_never_reads_a_half_written_progress(self):
        """窓は「止める」を押した所で progress.json を読み、裏の糸は止められた所で同じファイルを書く。描いている間に別の糸で
        読み続けても、空や途中までの JSON を一度も読まない（前は上書きの途中を読み、止めた所までの絵が置かれない回があった。
        混んだ機械の test_new_draw_blank の止める試験で 3 回に 1 回）。直す前は、この読みで 39279 回のうち 2483 回が途中の中身だった"""
        import json
        import threading
        bad, good = [], [0]
        with TemporaryDirectory() as d:
            keep = Path(d) / "k"
            done = threading.Event()

            def reader():
                f = keep / "progress.json"
                while not done.is_set():
                    if f.exists():
                        try:
                            json.loads(f.read_text(encoding="utf-8"))
                            good[0] += 1
                        except FileNotFoundError:
                            pass
                        except (OSError, ValueError) as e:
                            bad.append(type(e).__name__)
            t = threading.Thread(target=reader)
            t.start()
            try:
                phases.draw(Rec(), P, 7, (64, 96), keep, say=lambda *_a: None, checks=Clean)
            finally:
                done.set()
                t.join()
        self.assertGreater(good[0], 0, "この試験の前提: 描いている間に progress.json を読めていない")
        self.assertEqual(len(bad), 0, f"途中まで書いた progress.json を {len(bad)} 回読んだ（読めた回 {good[0]}）")


class OldPauseRecordTest(unittest.TestCase):
    def setUp(self):
        self._d = TemporaryDirectory()
        self.d = Path(self._d.name)
        pausekeep.ROOT = self.d / "paused"

    def tearDown(self):
        pausekeep.ROOT = None
        self._d.cleanup()

    @staticmethod
    def downgrade(k, drop=("清書", "明暗")):
        """今の版の途中保存を、drop の工程が無かった版の形に書き換える。まず Issue #453 の前の 12 の工程（phases.OLD_FULL。
        描き込みラフが無く、ディテールはハイライトの後）の形にし、そこから drop を抜く。既定は清書も明暗も無かった版（10 の工程）。
        明暗だけを落とすと、清書はあって明暗の無かった版（11 の工程）になる"""
        path = pausekeep.ROOT / f"{k}.pickle"
        if not path.exists():
            path = next(pausekeep.ROOT.rglob(f"{k}.pickle"))
        saved = pickle.loads(path.read_bytes())
        OldPauseRecordTest._to_before_453(saved)
        for name in sorted(drop, key=phases.OLD_FULL.index, reverse=True):
            OldPauseRecordTest._drop_phase(saved, phases.OLD_FULL.index(name))
        path.write_bytes(pickle.dumps(saved))
        return saved

    @staticmethod
    def _to_before_453(saved):
        """途中保存を #453 の前の 12 の工程の番号にする（描き込みラフを抜き、細部をハイライトの後のディテールの番号へ移す。
        今の位置より後の残りは、前の版と同じく番号の順に並べる）"""
        OldPauseRecordTest._drop_phase(saved, phases.NAMES.index("描き込みラフ"))
        cur = [n for n in phases.NAMES if n != "描き込みラフ"]
        old_names = [phases.phase_name(n) for n in phases.OLD_FULL]
        to_old = {i: old_names.index(n) for i, n in enumerate(cur)}
        OldPauseRecordTest._move(saved, lambda i: to_old.get(i, i) if isinstance(i, int) else i, None)
        visits = [0] * len(old_names)
        for i, v in enumerate(saved["visits"]):
            visits[to_old[i]] = v
        saved["visits"] = visits
        steps, pos = saved["plan"]["steps"], saved["plan"]["pos"]
        saved["plan"]["steps"] = steps[:pos + 1] + sorted(steps[pos + 1:], key=lambda s: s["phase"])

    @staticmethod
    def _drop_phase(saved, at):
        """途中保存から工程 at を抜き、後の番号を 1 つ前にする"""
        steps = saved["plan"]["steps"]
        saved["plan"]["pos"] = saved["plan"]["pos"] - sum(1 for s in steps[:saved["plan"]["pos"]] if s["phase"] == at)
        saved["plan"]["steps"] = [s for s in steps if s["phase"] != at]
        saved["visits"] = saved["visits"][:at] + saved["visits"][at + 1:]
        OldPauseRecordTest._move(saved, lambda i: i - 1 if isinstance(i, int) and i > at else i, at)

    @staticmethod
    def _move(saved, old, at):
        """途中保存の工程の番号を old(番号) で付け替える。at の工程の鍵は捨てる（None なら捨てない）"""

        def old_key(k_):
            if isinstance(k_, int):
                return old(k_)
            if isinstance(k_, str) and k_.isdigit():
                return str(old(int(k_)))
            if isinstance(k_, str) and ":" in k_:
                h, t = k_.split(":", 1)
                return f"{old(int(h))}:{t}"
            if isinstance(k_, tuple):
                return (old(k_[0]),) + tuple(k_[1:])
            return k_

        for s in saved["plan"]["steps"]:
            s["phase"] = old(s["phase"])
        for key in ("final", "entry", "tries", "phase_left", "mend_before"):
            got = saved.get(key)
            if isinstance(got, dict):
                saved[key] = {old_key(k_): v for k_, v in got.items() if at is None or not (isinstance(k_, int) and k_ == at)
                              and not (isinstance(k_, str) and (k_ == str(at) or k_.startswith(f"{at}:")))}
        if saved.get("moved"):
            saved["moved"] = type(saved["moved"])(old_key(k_) for k_ in saved["moved"])

    def resume_from(self, fail_on, drop=("清書", "明暗")):
        k = pausekeep.key("phases", "old", 7)
        p = Rec()
        p.fail_on = fail_on
        with TemporaryDirectory() as d:
            with self.assertRaises(pausekeep.Paused):
                phases.draw(p, P, 7, (64, 96), Path(d) / "k", checks=Clean, pause_key=k, pause_job={"text": "old"})
            old = self.downgrade(k, drop)
            said = []
            got = phases.draw(p, P, 7, (64, 96), Path(d) / "k2", say=said.append, checks=Clean, pause_key=k, resume=True)
        return got, old, said

    def test_resume_after_line_art_keeps_names(self):
        """線画を描き終えた前の版の記録（下塗りで止まった）から続けても落ちず、工程を名前で合わせる（清書は前の版の線画で済んでいる）"""
        got, old, said = self.resume_from(lambda w: w == P)   # 描き重ねで頼みの訳だけを渡すのは下塗り（線の工程は画材の言葉が付く）
        self.assertEqual(len(old["visits"]), len(phases.OLD_FULL) - 2)
        names = [r["phase"] for r in got["history"]]
        self.assertIn("下塗り", names)
        self.assertEqual(names[-1], "仕上げ")
        self.assertTrue(said[0].startswith("一時停止した工程"), said[:2])
        self.assertTrue(any("「下塗り／描く」" in m for m in said if m.startswith("工程 ")), said[:6])

    def test_resume_before_line_art_adds_clean(self):
        """線画を描く前で止まった前の版の記録は、線画の次に清書の工程を差し込んで続ける"""
        got, _old, said = self.resume_from(lambda w: w.endswith(phases.PEN_WORDS))
        names = [r["phase"] for r in got["history"]]
        self.assertIn("清書", names)
        self.assertLess(names.index("線画"), names.index("清書"))
        self.assertLess(names.index("清書"), names.index("下塗り"))

    def test_resume_without_tone_adds_tone(self):
        """明暗の工程が無かった版（清書はある 11 の工程）の、影を描く前で止まった記録は、影の次に明暗を差し込んで続ける"""
        got, old, _said = self.resume_from(lambda w: w == P, drop=("明暗",))
        self.assertEqual(len(old["visits"]), len(phases.OLD_FULL) - 1)
        names = [r["phase"] for r in got["history"]]
        self.assertIn("明暗", names)
        self.assertLess(names.index("影"), names.index("明暗"))
        self.assertLess(names.index("明暗"), names.index("ハイライト"))
        self.assertEqual(names[-1], "仕上げ")

    def test_line_art_records_are_not_touched(self):
        """線画だけの頼みの前の版の記録（工程 5 つ、phases.OLD_LINE）は、名前で今の 6 つの番号へ移す（#453 で描き込みラフが
        アタリの次に入った）。今の版の記録（工程 6 つ）は読み替えない"""
        names = ["目的", "構図ラフ", "アタリ", "描き込みラフ", "線画", "線の仕上げ"]
        saved = {"plan": {"steps": [{"kind": "draw", "phase": 4, "item": "", "status": "todo"}], "pos": 0}, "visits": [1, 1, 1, 0, 0]}
        phases.read_old_phases(saved, names)
        self.assertEqual(saved["plan"]["steps"][0]["phase"], names.index("線の仕上げ"))
        self.assertEqual(saved["visits"], [1, 1, 1, 0, 0, 0])
        now = {"plan": {"steps": [{"kind": "draw", "phase": 4, "item": "", "status": "todo"}], "pos": 0}, "visits": [0] * 6}
        phases.read_old_phases(now, names)
        self.assertEqual(now["plan"]["steps"][0]["phase"], 4)


class PenResultIsTakenTest(unittest.TestCase):
    """線画の細いペンと清書の G ペンの結果を、門（汚れの物差し）で捨てない（B-145、一覧の 7・8）。
    v0.1.67 は、ペンでなぞった線・線の暗さの戻し・線をそろえる処理・G ペンの描き重ねを、線が薄くならない限りそのまま採っていた。
    v0.1.74 から全部を門に通し、G ペンの線は線画より太るので「線の太り」、線をそろえた黒い線は「縁のギザギザ」で捨てられ、
    清書が線画と同じ絵のまま、線画が灰色の線のままになっていた。門で比べるには 200 画素以上の絵が要るので、大きさは 256x384"""

    SIZE = (256, 384)

    class Pens(Rec):
        """白紙からは線の人の形を描く。線画の言葉（細いペン）は灰色の細い線を、清書の言葉（G ペン）は gpen で線を変える"""

        def __init__(self, gpen):
            super().__init__()
            self.gpen = gpen

        def paint(self, prompt, seed, on_step=None, **kw):
            from tests.test_phase_dirt import line_figure
            self.rec.append({"op": "paint", "prompt": prompt, "seed": seed, "steps": self.steps, "base": False, "strength": None})
            return line_figure(kw.get("size") or PenResultIsTakenTest.SIZE)

        def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
            from PIL import ImageFilter
            from tests.test_phase_dirt import line_figure
            self.rec.append({"op": "refine", "prompt": prompt, "seed": seed, "steps": self.steps, "strength": strength})
            if prompt.endswith(phases.PEN_WORDS):
                return line_figure(image.size, ink=70).filter(ImageFilter.GaussianBlur(0.6))   # 模型が少し薄く描いた細いペンの線
            if prompt.endswith(phases.GPEN_WORDS):
                return self.gpen(image)
            return image.copy()

    def draw(self, gpen):
        """1 枚描き、(工程ごとの絵 {名前: 絵}, 知らせ, 結果) を返す。工程の絵は一時の置き場が消える前に読む"""
        from PIL import Image
        said = []
        with TemporaryDirectory() as d:
            got = phases.draw(self.Pens(gpen), P, 7, self.SIZE, Path(d) / "k", say=said.append, checks=Clean)
            imgs = {r["phase"]: Image.open(r["image"]).convert("RGB") for r in got["phases"] if r.get("image")}
        return imgs, said, got

    @staticmethod
    def dark(img):
        return float((np.asarray(img.convert("L")) < 80).mean())

    def test_gpen_lines_are_taken(self):
        """G ペンの線（線画より太い線）を清書の絵として採り、清書の絵が線画の絵と違う絵になる"""
        from PIL import ImageFilter
        imgs, said, got = self.draw(lambda im: im.filter(ImageFilter.MinFilter(3)))
        self.assertIn("清書", imgs, [r["phase"] for r in got["phases"]])
        self.assertGreater(self.dark(imgs["清書"]), self.dark(imgs["線画"]) * 1.3, "G ペンの太い線が清書に残っていない")
        self.assertEqual([g for g in got["gate"] if "清書" in g["where"]], [], got["gate"])
        self.assertEqual([m for m in said if m.startswith("清書") and "前の絵のまま" in m], [])

    def test_pen_lines_are_inked(self):
        """線画は、線をそろえる処理（ink_levels）で黒くした細いペンの線を採る（灰色の線のまま次へ渡さない）"""
        from PIL import ImageFilter
        imgs, _said, got = self.draw(lambda im: im.filter(ImageFilter.MinFilter(3)))
        self.assertLess(float(np.percentile(np.asarray(imgs["線画"].convert("L")), 0.5)), 40, "線画の線が灰色のまま")
        self.assertEqual([g for g in got["gate"] if "線画" in g["where"]], [], got["gate"])

    def test_thin_gpen_is_dropped_with_reason(self):
        """G ペンの描き重ねで線が薄くなったら採らず、訳（濃い線の割合）を知らせに出して記録にも残す（黙って線画のままにしない）。
        色と明るさの見張り（keep_tone）は線が絵の 2〜3% しかないと線の薄れを見ないので、線の濃さの見張りだけを見るために
        その見張りを素通しにする"""
        from unittest import mock
        from atelier.ai import phase_tools
        with mock.patch.object(phase_tools, "guard", lambda img, ref, mask=None: (img, {"raw_flaws": [], "kept_ref": False})):
            imgs, said, got = self.draw(lambda im: im.point(lambda v: max(v, 100)))   # 線を灰色（明るさ 100）に薄めた G ペン
        notes = [m for m in said if m.startswith("清書: ") and "線が薄くなる" in m]
        self.assertTrue(notes, [m for m in said if m.startswith("清書")])
        self.assertIn("→", notes[0])
        self.assertTrue([g for g in got["gate"] if g["where"] == "清書" and "濃い線" in g["why"][0]], got["gate"])
        self.assertGreaterEqual(self.dark(imgs.get("清書", imgs["線画"])), self.dark(imgs["線画"]) * 0.9)

    def test_faded_gpen_is_dropped_with_reason(self):
        """線がほとんど消える G ペンの描き重ねは、色と明るさの見張りが前の絵に戻し、その訳を知らせに出す"""
        from PIL import ImageFilter
        imgs, said, _got = self.draw(lambda im: im.filter(ImageFilter.MaxFilter(3)))
        self.assertTrue([m for m in said if m.startswith("清書: ") and "前の絵を使います" in m], [m for m in said if m.startswith("清書")])
        self.assertGreaterEqual(self.dark(imgs.get("清書", imgs["線画"])), self.dark(imgs["線画"]) * 0.9)

if __name__ == "__main__":
    unittest.main()
