"""Pro モードで最初に描く工程は「構図ラフ」（前の呼び名は使わない）。

確かめること:
(a) 工程の名前の一覧・工程の説明・見せる工程・設定の説明に前の呼び名が無く、「構図ラフ」がある
(b) 偽の描き手で 1 枚通すと、進みの知らせ・記録・工程の絵のファイルの名前に、工程の名前としての前の呼び名が出ない。
    白紙から描く（base の無い paint）のは 1 回だけ
(c) 前の版の記録（工程の名前が前の呼び名）を読める: 途中保存の記録の読み替え、一時停止の見出し、
    前の版の途中保存からの再開（済んだ工程を描き直さずに続け、記録は今の名前になる）、過程の動画の並び

前の呼び名はこの試験の中だけに書く（前の版の記録の形を作るのと、出ないことを確かめるのに要る）。
"""
import json
import os
import pickle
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

from PIL import Image  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep as pausekeep  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests.test_pause import FailingPainter  # noqa: E402

OLD = "サムネイル"   # 前の版の工程の呼び名
NEW = "構図ラフ"
NO_GAP = {"readable": True, "gap": 0.0}


def scratch(painter):
    """白紙から描いた回（base の無い paint）"""
    return [x for x in painter.log if x[0] == "paint" and not x[3]]


def to_old(node):
    """記録を前の版の形にする（工程の名前・持ち越した崩れの頭・確かめる物の出どころを前の呼び名に戻す）"""
    if isinstance(node, dict):
        return {k: (to_old(v) if k != "words" else v) for k, v in node.items()}
    if isinstance(node, list):
        return [to_old(v) for v in node]
    if isinstance(node, tuple):
        return tuple(to_old(v) for v in node)
    if isinstance(node, str):
        if node == NEW or node == NEW + "の崩れ":
            return OLD + node[len(NEW):]
        if node.startswith(NEW + ": "):
            return OLD + node[len(NEW):]
    return node


class NamesTest(unittest.TestCase):
    """(a) 工程の名前"""

    def test_first_drawn_phase_is_called_rough(self):
        self.assertEqual(phases.NAMES[1], NEW)
        self.assertNotIn(OLD, phases.NAMES)
        self.assertNotIn(OLD, phases.NO_PREVIEW)
        self.assertFalse([p for p in phases.PHASES if any(OLD in str(x) for x in p)], "工程の説明に前の呼び名が残っている")

    def test_display_and_settings_use_the_name(self):
        from atelier.app import settings
        from atelier.ui import phase_display
        self.assertEqual(phase_display.SHOWN[0], NEW)   # 見せる工程の 1 番目
        self.assertEqual(phase_display.number(2, NEW), 1)
        told = [str(x) for f in settings.FIELDS for x in f]
        self.assertFalse([t for t in told if OLD in t], "設定の説明に前の呼び名が残っている")
        self.assertTrue([t for t in told if NEW in t], "設定の説明に工程の名前が無い")


class OnePictureTest(unittest.TestCase):
    """(b) 1 枚通して、知らせ・記録・工程の絵のファイルの名前に前の呼び名が出ない"""

    def test_no_old_name_in_notices_records_and_files(self):
        said = []
        painter = tp.Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP)):
            keep = Path(d) / "k"
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), keep, say=said.append,
                              checks=tp.hand_only_checks(bad_times=0))
            files = sorted(p.name for p in keep.iterdir())
            written = {p.name: p.read_text(encoding="utf-8") for p in keep.glob("*.json")}
        self.assertFalse([m for m in said if OLD in m], "進みの知らせに前の呼び名が出た")
        self.assertTrue([m for m in said if re.match(rf"工程 \d+/\d+「{NEW}／", m)], said[:8])
        self.assertTrue([m for m in said if m.startswith(f"{NEW}を描いています")], said[:8])
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        for key in ("phases", "history", "checklist"):
            self.assertNotIn(OLD, json.dumps(got.get(key), ensure_ascii=False, default=str), key)
        for name, text in written.items():
            self.assertNotIn(OLD, text, name)
        self.assertFalse([f for f in files if OLD in f], files)
        self.assertTrue([f for f in files if f.endswith(f"-02-{NEW}.png")], files)
        self.assertEqual(len(scratch(painter)), 1, painter.log)   # 白紙から描くのは 1 回だけ


class OldRecordsTest(unittest.TestCase):
    """(c) 前の版の記録を読む"""

    def setUp(self):
        self._d = TemporaryDirectory()
        self.d = Path(self._d.name)
        pausekeep.ROOT = self.d / "paused"

    def tearDown(self):
        pausekeep.ROOT = None
        self._d.cleanup()

    def test_read_old_names_rewrites_only_phase_names(self):
        saved = {"history": [{"phase": OLD, "words": f"{OLD} words", "image": f"/k/001-02-{OLD}.png"}],
                 "final": {1: {"phase": OLD}},
                 "remaining": {"手": [f"{OLD}: 指の数が違います", "アタリ: 手"]},
                 "st": {"checklist": [{"item": "手", "from": OLD}, {"item": "骨組みの比", "from": OLD + "の崩れ"}]}}
        phases.read_old_names(saved)
        self.assertEqual(saved["history"][0]["phase"], NEW)
        self.assertEqual(saved["history"][0]["words"], f"{OLD} words")   # 模型に渡した言葉は変えない
        self.assertEqual(saved["history"][0]["image"], f"/k/001-02-{OLD}.png")   # 絵の場所は変えない
        self.assertEqual(saved["final"][1]["phase"], NEW)
        self.assertEqual(saved["remaining"]["手"], [f"{NEW}: 指の数が違います", "アタリ: 手"])
        self.assertEqual([r["from"] for r in saved["st"]["checklist"]], [NEW, NEW + "の崩れ"])

    def test_old_pause_label_is_shown_with_the_new_name(self):
        k = pausekeep.key("phases", "t", 5)
        pausekeep.save(k, "phases", f"「{OLD}／描く」で一時停止", {"text": "t"}, None)
        self.assertEqual(pausekeep.info(k)["label"], f"「{NEW}／描く」で一時停止")
        k2 = pausekeep.key("draw", f"{OLD} の絵", 5)   # 工程に分けない件の見出しは利用者の言葉なので触らない
        pausekeep.save(k2, "draw", f"「{OLD}」の絵", {"text": "t"}, None)
        self.assertEqual(pausekeep.info(k2)["label"], f"「{OLD}」の絵")

    def test_resume_old_pause_without_redrawing(self):
        """前の版で一時停止した途中保存を、今の版で再開する。済んだ構図ラフを描き直さずに続け、記録は今の名前になる"""
        p = mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP))
        p.start()
        self.addCleanup(p.stop)
        t = mock.patch.object(phases, "THUMB_SHAPE", False)
        t.start()
        self.addCleanup(t.stop)
        from atelier.ai import memory_budget as membudget
        C, _ = tp.checks(False)
        painter = FailingPainter(3, membudget.MemoryDanger("危ない"))
        k = pausekeep.key("phases", "t", 5)
        with self.assertRaises(pausekeep.Paused):
            phases.draw(painter, "1girl", 5, (64, 96), self.d / "k", checks=C, pause_key=k, pause_job={"text": "t"})
        rec = pausekeep.info(k)
        state = pausekeep.state(k)
        self.assertIn(NEW, json.dumps(state.get("history"), ensure_ascii=False, default=str))
        # 前の版の形に書き換える（前の版は工程の名前を前の呼び名で残した）
        old_state = dict(state)
        for key in ("final", "history", "remaining", "passed_over", "phase_left", "st"):
            if key in old_state:
                old_state[key] = to_old(old_state[key])
        self.assertIn(OLD, json.dumps(old_state["history"], ensure_ascii=False, default=str))
        (pausekeep.root() / f"{k}.pickle").write_bytes(pickle.dumps(old_state))
        pausekeep.save(k, rec["kind"], rec["label"].replace(NEW, OLD), rec["job"], old_state)
        scratch_before = len(scratch(painter))
        said = []
        got = phases.draw(painter, "1girl", 5, (64, 96), self.d / "k2", say=said.append, checks=C, pause_key=k, resume=True)
        self.assertIn("一時停止した工程", said[0])
        self.assertEqual(len(scratch(painter)), scratch_before, painter.log)   # 白紙から描き直さない
        self.assertEqual([r["phase"] for r in got["phases"]], phases.NAMES)
        self.assertNotIn(OLD, json.dumps(got["history"], ensure_ascii=False, default=str))
        self.assertNotIn(OLD, json.dumps(got["phases"], ensure_ascii=False, default=str))
        self.assertFalse([m for m in said if OLD in m], said)

    def test_movie_keyframes_read_old_phase_names(self):
        """前の版が残した絵の横の工程の記録も、今の名前の工程として工程の順に並ぶ"""
        from atelier.ai import to_movie
        keep = self.d / "stages"
        keep.mkdir()
        rows = []
        for i, (name, color) in enumerate(((OLD, (200, 30, 30)), ("線画", (20, 20, 20)), ("仕上げ", (30, 160, 60))), 1):
            f = keep / f"{i:03d}-{i + 1:02d}-{name}.png"
            Image.new("RGB", (8, 8), color).save(f)
            rows.append({"phase": name, "image": str(f)})
        pic = self.d / "pic.png"
        Image.new("RGB", (8, 8), (30, 160, 60)).save(pic)
        meta = {"stages": str(keep), "phases": list(reversed(rows))}
        with mock.patch("atelier.ai.finishers.sidecar", lambda _p: meta):
            _meta, picked, _src = to_movie.collect(pic)
        self.assertEqual([n for n, _p in picked], [NEW, "線画", "仕上げ"])


if __name__ == "__main__":
    unittest.main()
