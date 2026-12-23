"""Pro の線画（鉛筆）と清書（G ペン・細いペン）の線の質を、模型が描いた実寸の人物の絵で数字で止める。

合成の図形だけで確かめると、実寸の絵で起きる崩れ（両端まで同じ太さの管のような線、1 つの太さだけの線画、8〜15 画素の切れで
点線に見える縁、紙の目で割れた細い鉛筆の線）が見えなかった。ここでは library の剣士の設定画の横向きの人物（模型の絵、元の大きさ）
を、Pro の線画・清書と同じ順（trace_lines.paths → scene_strokes.ink → アプリの筆）で描いて、

- 手本の線（trace_lines.drawn_truth）との一致（再現率）が下がっていない
- 入り抜き: 開いた線（太さの 4 倍より長い物）のうち、離れた端の筆圧が胴の 0.6 倍より細い線の割合
- 強弱: 線画の線の太さの 90 分位 ÷ 10 分位（外の輪郭が太く、補足の線が細い）
- 途切れ: 離れた端どうしが短い辺の 3% の内で向かい合う所の数
- ノイズ: 描いた絵の中の小さな孤立した墨の塊の数
- 外の輪郭の G ペンの強弱: 外の輪郭の線だけを描いた絵の、線の芯での太さの 90 分位 ÷ 10 分位と、入り抜きのある線の割合

を測る。前（0.1.315）の値は docs/knowledge/tech/2026-12-13-line-appeal.md の表
"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SHEET = ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
SIDE = (960, 220, 1530, 2170)   # 設定画の横向きの人物（元の大きさのまま切り出す）


def taper_share(strokes, ratio=0.6, among=None):
    """離れた端（among、既定は strokes のほかの線から 3 画素より離れた端）を持つ開いた線（太さの 4 倍より長い物）のうち、
    離れた端の筆圧が胴の筆圧の ratio 倍より小さい線の割合。ほかの線につながる端は、細くすると継ぎ目が欠けるので数えない
    （線がつながるほどこの数が下がり、切れた線ほど良く出ていた）"""
    from atelier.ai import stroke_shapes as sh
    from scipy.spatial import cKDTree
    among = strokes if among is None else among
    spots, owner = [], []
    for s in among:
        dense = sh.densify([p[:2] for p in s["points"]], 1.0)
        spots += dense
        owner += [id(s)] * len(dense)
    tree = cKDTree(np.asarray(spots, float))
    got = []
    for s in strokes:
        pts = s["points"]
        if len(pts) < 8 or tuple(pts[0][:2]) == tuple(pts[-1][:2]):
            continue
        if sum(math.dist(a[:2], b[:2]) for a, b in zip(pts, pts[1:])) < 4 * s["width"]:
            continue
        pr = np.array([p[2] for p in pts])
        free = [pr[k] for k in (0, -1) if all(owner[j] == id(s) for j in tree.query_ball_point(pts[k][:2], 3.0))]
        if free:
            got.append(min(free) < ratio * np.median(pr[len(pr) // 3: 2 * len(pr) // 3]))
    return float(np.mean(got)) if got else 0.0


def facing_gaps(strokes, size):
    from atelier.ai import trace_lines
    from scipy.spatial import cKDTree
    ends, tans = [], []
    for s in strokes:
        p = [q[:2] for q in s["points"]]
        if len(p) < 2 or math.dist(p[0], p[-1]) < 1:
            continue
        for at_end in (False, True):
            ends.append(p[-1] if at_end else p[0])
            tans.append(trace_lines._tangent(p, at_end))
    pts = np.asarray(ends)
    n = 0
    for a, b in cKDTree(pts).query_pairs(0.03 * min(size)):
        d = float(np.hypot(*(pts[a] - pts[b])))
        if d < 2.5:
            continue
        v = (pts[b] - pts[a]) / d
        n += min(tans[a][0] * v[0] + tans[a][1] * v[1], -(tans[b][0] * v[0] + tans[b][1] * v[1])) >= 0.9
    return n


def specks(img, size):
    from scipy import ndimage
    lab, _ = ndimage.label(np.asarray(img.convert("L")) < 200, np.ones((3, 3), bool))
    sizes = np.bincount(lab.ravel())[1:]
    return int((sizes < 0.0004 * min(size) ** 2).sum())


class LineAppealOnRealFigure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from atelier.ai import hair_strokes, phase_tools, scene_strokes, trace_lines
        from atelier.paint import stroke_render as sr
        raw = Image.open(SHEET).convert("RGB").crop(SIDE)
        # Pro と同じ: 線画と清書は同じ道（trace_lines.paths）をなぞる
        paths, major = trace_lines.paths(raw)
        hair = hair_strokes.mask(raw, raw.size)
        white = Image.new("RGB", raw.size, "white")
        cls.raw = raw
        cls.line_st = scene_strokes.ink(white, paths, "pencil", major_count=major, hair=hair)
        clean_paths, clean_major = trace_lines.paths(raw)
        cls.clean_st = scene_strokes.ink(white, list(clean_paths) + trace_lines.missed(raw, clean_paths), "gpen",
                                         major_count=clean_major, accepted_pen_grid=True, hair=hair,
                                         light=phase_tools.light(raw), reference=raw)
        cls.line = sr.render(cls.line_st, raw.size)
        cls.clean = sr.render(cls.clean_st, raw.size)
        cls.line_fit = trace_lines.agreement(cls.line, raw)
        cls.clean_fit = trace_lines.agreement(cls.clean, raw)

    def test_follows_the_reference_lines(self):
        # 前: 線画 0.928、清書 0.976
        self.assertGreaterEqual(self.line_fit["recall"], 0.88, self.line_fit)
        self.assertGreaterEqual(self.clean_fit["recall"], 0.95, self.clean_fit)
        self.assertGreaterEqual(self.clean_fit["precision"], 0.93, self.clean_fit)

    def test_free_ends_taper(self):
        # 前: 線画 0.0（鉛筆の端も胴と同じ）、清書 0.198（細いペンの線が全部、筆圧一定の管）。
        # 鉛筆の先は紙の目で点に割れないよう 1.4 画素より細くしないので、胴の 0.7 倍で数える
        self.assertGreaterEqual(taper_share(self.line_st, 0.7), 0.33)
        self.assertGreaterEqual(taper_share(self.clean_st), 0.33)

    def test_line_art_has_weight(self):
        # 前: 線画の太さは全部 1.8 画素（90 分位 ÷ 10 分位 = 1.0）
        w = np.array([s["width"] for s in self.line_st])
        self.assertGreaterEqual(float(np.percentile(w, 90) / np.percentile(w, 10)), 1.5)

    def test_few_breaks_and_specks(self):
        # 前: 途切れ 線画 17・清書 19、小さな墨の塊 線画 78・清書 16
        self.assertLessEqual(facing_gaps(self.line_st, self.raw.size), 12)
        self.assertLessEqual(facing_gaps(self.clean_st, self.raw.size), 12)
        self.assertLessEqual(specks(self.line, self.raw.size), 60)
        self.assertLessEqual(specks(self.clean, self.raw.size), 20)

    def test_outer_gpen_is_not_uniform(self):
        # 外の輪郭の G ペンが一様な太さの重い線にならない（曲がり角と影の側で太く、伸びる所で細く、離れた端は抜く）。
        # 前（0.1.323）: 太さの 90 分位 ÷ 10 分位 1.41、入り抜きのある線 0.434、再現率 0.977
        from scipy.ndimage import distance_transform_edt
        from atelier.paint import stroke_render as sr
        gpen = [s for s in self.clean_st if s["tool"] == "gpen"]
        top = max(s["width"] for s in gpen)
        outer = [s for s in gpen if s["width"] == top]
        ink = np.asarray(sr.render(outer, self.raw.size).convert("L")) < 128
        edt = distance_transform_edt(ink)
        h, w = ink.shape
        th = np.array([2 * edt[min(h - 1, int(round(y))), min(w - 1, int(round(x)))] for s in outer for x, y, _ in s["points"]])
        th = th[th > 0]
        self.assertGreaterEqual(float(np.percentile(th, 90) / np.percentile(th, 10)), 1.9)
        self.assertGreaterEqual(taper_share(outer, among=self.clean_st), 0.55)
        # 再現率は前から下げない。正解の線（trace_lines.drawn_truth）は、前は長い辺 1024 画素に縮めて測り、2 画素の許しが元の絵の
        # 3.8 画素だった（前の線で 0.977）。今は元の大きさで測るので許しが狭い。同じ元の大きさの正解で比べると、前の線は 0.887、
        # 縮めずになぞる今の線は 0.971。Actions の Linux と手元の 0.001 の違い（12 月 13 日の main の実行）の分だけ許す
        self.assertGreaterEqual(self.clean_fit["recall"], 0.97, self.clean_fit)


if __name__ == "__main__":
    unittest.main()
