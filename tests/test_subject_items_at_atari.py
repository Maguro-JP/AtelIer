"""人物以外の題材の検品（atelier/qc/subject_check.py）がアタリで見つけた形・数の崩れを、アタリで直しきるかを、偽の描き手と偽の検品で確かめる。

形・構図・数の崩れはサムネイルとアタリで直しきり、崩れが残れば直しの工程を足して、検品を通るまで描き直す（利用者の設計）。
前は建物の縦線・窓の並び・車輪の数・物の数・調べた項目がアタリの扱う項目に無く、確かめる工程も直す工程も差し込まれないまま
「仕上げで確かめる」と知らせ、仕上げで「直す工程がありません。残った崩れとして出す」になっていた。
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
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.qc import subject_check  # noqa: E402
from tests.test_atari_first import UniquePainter  # noqa: E402
from tests.test_phases import _scene_checks  # noqa: E402

PROMPT = "bicycle"   # 人物の言葉が無く、頼んだ物の検品が人を読まない頼み（人物以外の題材として検品する）

# 題材の検品が返す崩れの文（subject_check と research_check の文の形）と、振り分けられる項目
FLAWS = {
    "建物の縦線": "建物の縦の線が倒れている（6.0 度）",
    "窓の並び": "窓の並びの間隔がばらつく（変動 0.5）",
    "車輪の数": "車輪の数が違う（1 個、頼んだ物は 2 個）",
    "物の数": "物の数が違う（2 個、頼んだ物は 3 個）",
    "調べた項目": "調べた項目: レンズの数が違う（1、調べた数は 2）",
}


def subject_flaws(flaw, bad_times):
    """アタリの検品（頼んだ物の検品の結果 req を渡す呼び方）の最初の bad_times 回だけ、題材の崩れを返す偽の題材の検品。
    仕上げの検品（req を渡さない呼び方）には崩れを返さない（アタリで直しきったかだけを見る）"""
    seen = {"atari": 0}

    def phase_flaws(image, prompt, req=None, research=None):
        clean = {"flaws": [], "regions": [], "numbers": {}, "unreadable": [], "missing_parts": []}
        if req is None:
            return clean
        seen["atari"] += 1
        return {**clean, "flaws": [flaw]} if seen["atari"] <= bad_times else clean
    return phase_flaws, seen


def run(flaw, bad_times=1):
    said = []
    fake, seen = subject_flaws(flaw, bad_times)
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(subject_check, "phase_flaws", fake):
        got = phases.draw(UniquePainter(), PROMPT, 5, (64, 96), Path(d) / "k", say=said.append, checks=_scene_checks())
    return got, said, seen


class SubjectItemsAtAtariTest(unittest.TestCase):
    def test_flaw_strings_go_to_their_items(self):
        """前提: 崩れの文が、その題材の項目に振り分けられる（ほかの項目に入ると、この試験はその項目の直しを見てしまう）"""
        for item, flaw in FLAWS.items():
            self.assertEqual(items.item_of(flaw), item, flaw)

    def test_subject_flaw_found_at_atari_is_mended_at_atari(self):
        """アタリの検品が見つけた題材の形・数の崩れに、アタリで確かめる工程と直し（囲みの直しか、サムネイルと土台からの描き直し）が
        差し込まれ、直ったあとに線画へ進んで完成する。「仕上げで確かめる」「直す工程がありません」で持ち越さない"""
        for item, flaw in FLAWS.items():
            with self.subTest(item=item):
                got, said, seen = run(flaw)
                self.assertGreaterEqual(seen["atari"], 1)   # アタリの検品が題材の検品を呼んでいる
                checks = [s for s in got["plan"] if s["phase"] == 2 and s.get("item") == item and s["kind"] in ("check", "recheck")]
                self.assertTrue(checks, [(s["phase"], s.get("item"), s["kind"]) for s in got["plan"]])
                mended = [m for r in got["history"] if r.get("phase") == "アタリ" for m in r.get("mends", []) if m.get("item") == item]
                redrawn = [g for g in got["redo"] if g["at"] == "アタリ" and g["item"] == item]
                self.assertTrue(mended or redrawn, said[-30:])
                self.assertFalse(any(flaw in m and ("直す工程がありません" in m or "仕上げで確かめる" in m) for m in said), said)
                self.assertFalse([f for f in got["left"] if flaw in f], got["left"])
                self.assertTrue(got["complete"], got["left"])
                # 直しはアタリまで。線画から後の工程でこの項目を直さない
                later = {r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") == item}
                self.assertEqual(later - {"アタリ"}, set())


if __name__ == "__main__":
    unittest.main()
