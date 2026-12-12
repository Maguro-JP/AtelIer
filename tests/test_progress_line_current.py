"""進み具合の欄の 1 行「工程 i/N 名前　累計 m 工程」が、いま描いている工程を指しているか。

偽の模型で Pro と Plus を流し、描く流れが出す知らせをそのまま欄（ActivityPanel.status）へ渡して、工程が切り替わるたびに
欄の 1 行が実際の工程（計画の今の位置・要る工程の数・累計）と一致することを見る。
前は Plus の段の名前を、段の絵の再生を待ち終えてから知らせたので、再生の間は前の段の名前が出ていた。番号と数も出していなかった。
Pro は最後の検品で聞く工程を足したとき、N だけを増やして番号と名前を前の工程のまま残していた"""
import os
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

LINE = re.compile(r"工程 (\d+)/(\d+) (.+?)(?:　累計 (\d+) 工程)?(?:  \d+/\d+)?$")


def shown(panel):
    """欄の 1 行を (i, N, 名前, 累計) に読む。累計が出ていなければ None"""
    m = LINE.match(panel.state.text())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), m.group(3), (int(m.group(4)) if m.group(4) else None)


def new_panel():
    QApplication.instance() or QApplication([])
    from atelier.panels.activity_panel import ActivityPanel
    p = ActivityPanel()
    p.begin("試験", "Pro モード")
    return p


class ProLineTest(unittest.TestCase):
    def test_line_follows_every_step_including_added_fix_steps(self):
        from tests import test_phases as tp
        from atelier.ai import phases, phase_plan, phase_tools as pt
        panel = new_panel()
        plans, checked, bad = [], [], []
        init = phase_plan.Plan.__init__

        def keep_plan(self, *a, **k):
            init(self, *a, **k)
            plans.append(self)

        with TemporaryDirectory() as d, mock.patch.object(phase_plan.Plan, "__init__", keep_plan), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(phases, "THUMB_SHAPE", False):
            keep = Path(d) / "k"

            def say(msg):
                panel.status(msg)
                if not plans:
                    return
                plan = plans[-1]
                cur = plan.current()
                if cur is None or not plan.shown(cur) or cur.get("status") in ("skipped", "dropped"):
                    return
                j, n = plan.number()
                total = sum(1 for f in keep.iterdir() if re.match(r"\d{3}-", f.name)) if keep.exists() else 0
                got = shown(panel)
                checked.append(j)
                want_name = phases.NAMES[cur["phase"]]
                if got is None or got[:2] != (j, n) or got[2].split("／")[0] != want_name \
                        or (got[3] is not None and got[3] != total) or (got[3] is None and total):
                    bad.append((panel.state.text(), (j, n, want_name, total), msg[:50]))

            C, _seen = tp.checks(True)
            got = phases.draw(tp.Painter(), "1girl, red scarf", 5, (64, 96), keep, say=say, checks=C)
        self.assertEqual(bad, [])
        self.assertGreater(got["fixes"], 0)   # 直しの工程を足した回を含む
        self.assertTrue(any(s["kind"] == "mend" and s["no"] for s in got["plan"]))
        self.assertEqual(max(checked), got["need"])   # 最後の工程まで欄が付いてきた
        last = shown(panel)
        self.assertEqual((last[0], last[1], last[3]), (got["need"], got["need"], got["total"]))

    def test_added_review_step_is_shown_as_the_current_step(self):
        """最後の検品で聞く工程を足したら、欄は N だけでなく番号と名前も聞く工程にする"""
        from atelier.ai.phases import count_note
        panel = new_panel()
        panel.status("工程 40/40「仕上げ／確かめる 手」: 見る物: 手")
        panel.status(count_note(40, 40, 52))
        panel.status("工程 41/41「仕上げ／聞く 最終検品」: 最後の検品で崩れが残っています")
        panel.status(count_note(41, 41, 52))
        self.assertEqual(shown(panel), (41, 41, "仕上げ／聞く 最終検品", 52))
        self.assertEqual(panel.bar.value(), 97)   # 帯も今の i/N の頭の値

    def test_count_note_updates_bar_for_new_n(self):
        """直しで N が増えたら、欄の 1 行と一緒に帯と外へ出す割合も今の i/N で出し直す"""
        from atelier.ai.phases import count_note
        panel = new_panel()
        sent = []
        panel.changed.connect(lambda _t, pct: sent.append(pct))
        panel.status("工程 5/10「アタリ／確かめる 手」: 見る物: 手")
        panel.status(count_note(5, 10, 6))
        self.assertEqual(panel.bar.value(), 40)
        panel.status(count_note(5, 20, 6))
        self.assertEqual(shown(panel), (5, 20, "アタリ／確かめる 手", 6))
        self.assertEqual(panel.bar.value(), 20)
        self.assertEqual(sent[-1], 20)


class PlusLineTest(unittest.TestCase):
    def run_plus(self, processing):
        from tests.test_plus_pipeline import Painter
        from atelier.ai import plus_pipeline
        from atelier.ai.plus_pipeline import Defect, HandObservation, Inspection
        panel = new_panel()
        p = Painter()
        seen, bad = [], []
        paint = p.paint

        def painting(*a, **kw):
            seen.append("生成した下敷き")
            got = shown(panel)
            if got is None or got[:3] != (1, got[1], "生成した下敷き") or got[3] != 1:
                bad.append(("描いている間", panel.state.text()))
            return paint(*a, **kw)
        p.paint = painting

        def on_stage(_im, row):
            if row["numbers"].get("display_layer") in ("ラフ画", "アタリ"):
                return
            if row["phase"] != "生成した下敷き":
                seen.append(row["phase"])
            i = len(seen)
            got = shown(panel)
            # 段の絵を窓に渡す（Plus は筆の再生を待つ）前に、欄はもうその段を指している
            if got is None or got[0] != i or got[2] != row["phase"] or got[3] != i or got[1] < i:
                bad.append((row["phase"], panel.state.text()))

        unedited = p.base.getpixel((60, 66))

        def check(im, _prompt):
            if processing and im.getpixel((60, 66)) == unedited:
                return Inspection((Defect("hand", "hand regions", (47, 50, 79, 89)),))
            return Inspection(hands=(HandObservation((47, 50, 79, 89), True),)) if processing \
                else Inspection(unknown=("unverified",))

        def trace(im, _stop):
            yield im, [{"tool": "pen", "what": "test", "points": [(10, 30, .5), (40, 43, .6)]}], "アタリ", "pencil"
            yield im, [{"tool": "pen", "what": "test", "points": [(10, 30, .5), (40, 43, .6)]}], "線画", "pen"
            yield im, [{"tool": "pen", "what": "test", "points": [(12, 30, .5), (44, 43, .6)]}], "清書", "pen"

        run = plus_pipeline.run_processing if processing else plus_pipeline.run
        with TemporaryDirectory() as folder:
            r = run(p, "ink drawing", 1, p.base.size, Path(folder), say=panel.status, on_stage=on_stage,
                    trace=trace, be_inspected=check)
        self.assertEqual(bad, [])
        names = [row["phase"] for row in r["phases"] if row["numbers"].get("display_layer") not in ("ラフ画", "アタリ")]
        self.assertEqual(seen, names)
        last = shown(panel)
        self.assertEqual(last, (len(names), len(names), "仕上がりの確認", len(names)))
        return names

    def test_plus_line_follows_each_stage(self):
        names = self.run_plus(False)
        self.assertEqual(names[0], "生成した下敷き")

    def test_plus_line_counts_added_repair_stages(self):
        """確かめで直す段（局所修正・修正後なぞり）が足された回も、N と累計がその段まで付いてくる"""
        names = self.run_plus(True)
        self.assertIn("局所修正を採用", names)
        self.assertIn("修正後なぞり・補修", names)


if __name__ == "__main__":
    unittest.main()
