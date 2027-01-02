"""Pro と Plus の確かめ（検品）は裏で行い、利用者には進み具合の欄の 1 行と、直しが要ったときの短い 1 行だけを見せる。

前は確かめる工程ごとに「見る物: 〜」と「〜: 崩れは見つかりませんでした」が進み具合の欄に流れ、描き終わると工程ごとの検品の
結果が会話に 1 行ずつ（Pro で 10 行、Plus でも段の数だけ）出て、描く様子より確かめが目立った。
偽の模型で Pro と Plus を窓から 1 回ずつ描き、確かめの間にキャンバスの表示とレイヤーが変わらないこと、確かめのための窓や
印が出ないこと、知らせの文が決めた数を超えないことを確かめる。"""
import hashlib
import os
from unittest import mock

from PIL import Image, ImageDraw
from PySide6.QtCore import QObject, Slot
from PySide6.QtWidgets import QApplication, QDialog

from atelier.ai import phases
from atelier.ai.plus_pipeline import Defect, Inspection
from atelier.app.settings import PLUS, PRECISE
from atelier.app.window.image_convert import qimage_to_pil
from atelier.files import pause_keep
from atelier.ui.phase_display import CHECK_KINDS, FIX_LINE, PLUS_CHECKS, step_kind
from tests.test_draw import wait_bg, wait_idle
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose

# 確かめの結果や途中を言う文。進み具合の欄の詳細の行と会話に出してはいけない
CHECK_TEXT = ("見る物", "崩れは見つかりませんでした", "の検品", "この工程では検品していません", "指示と崩れの確認", "仕上がりの確認")
# 描いている間に会話に出してよい文の数。描きます・直しが要った工程・未完成の保存先・描き終わりの結果の 4 つまで
SAID_LIMIT = 4
NOTES_LIMIT = 2   # 「知らせ」のタブに残る通知。描き終わりの 1 件（と筆の失敗の 1 件）まで


class StatusRelay(QObject):
    """窓の知らせ（job.status）を画面のスレッドで受ける口。job.status.connect(w.on_status) は、つないだ時の w.on_status に
    つながる。素の関数（lambda や入れ子の関数）を差すと受け手の QObject が無いので、描く裏のスレッドで直に呼ばれ、
    画面の部品を裏のスレッドから触って、まれに malloc_consolidate で落ちた（B-412）。QObject の口を差せば画面のスレッドへ回る"""

    def __init__(self, receive):
        super().__init__()
        self.receive = receive

    @Slot(str)
    def on_status(self, msg):
        self.receive(msg)


class QuietCheckFlow(Flow):
    painter_class = Rec

    def setUp(self):
        scoped = mock.patch.dict(os.environ, {"ATELIER_CHECK": "off"})
        scoped.start()
        self.addCleanup(scoped.stop)
        super().setUp()
        w = self.w
        w.feature_tour = lambda *_: None
        w.settings.set("result_place", "キャンバスに置く")
        w.settings.set("phase_confirm", False)
        w.pin_action.setChecked(False)

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def snapshot(self):
        """キャンバスの見え方（重ねた絵）と、レイヤーの並び・名前・表示"""
        c = self.w.canvas
        picture = hashlib.sha256(qimage_to_pil(c.flatten()).convert("RGB").tobytes()).hexdigest()
        return picture, [(id(layer), layer.name, layer.visible) for layer in c.layers]

    def dialogs(self):
        return [x for x in QApplication.topLevelWidgets() if isinstance(x, QDialog) and x.isVisible()]

    def watch(self, checking):
        """届いた知らせごとに、確かめの間か（checking(msg) が決める）、キャンバス、窓、赤ペンの印、詳細の行を控える"""
        log = []
        on_status = self.w.on_status

        def record(msg):
            on_status(msg)
            log.append({"msg": msg, "checking": checking(msg), "canvas": self.snapshot(), "dialogs": self.dialogs(),
                        "marks": len(self.w.canvas.redpen.marks), "detail": self.w.activity.detail.text(),
                        "state": self.w.activity.state.text()})
        self.relay = StatusRelay(record)
        self.w.on_status = self.relay.on_status
        return log

    def assert_quiet(self, log, said_before, notes_before):
        checks = [row for row in log if row["checking"]]
        self.assertTrue(checks, "確かめの工程が 1 つも届いていない（試験が確かめの間を見ていない）")
        mend_shown = 0
        for prev, row in zip(log, log[1:]):
            if prev["checking"] and row["checking"]:
                # 筆は計算を止めずに描くので、採った直しは、その確かめ直しの知らせか、すぐ次の「工程の検品」の知らせまでに描き終わる
                recheck = prev if row["msg"].startswith("「") and "」の検品: " in row["msg"] else row
                if prev["canvas"] != row["canvas"] and "／確かめ直す" in recheck["msg"] and "崩れは見つかりませんでした" in recheck["msg"]:
                    # 確かめ直しで採った直しの絵は、採った時点で窓へ渡して筆で描く（phases.py の mend_shown、v0.1.119 からの設計）。
                    # 変わるのは採った直しの絵だけで、確かめの途中の絵や印ではない
                    mend_shown += 1
                    continue
                self.assertEqual(prev["canvas"], row["canvas"], f"確かめの間にキャンバスかレイヤーが変わった: {row['msg']}")
        self.assertLessEqual(mend_shown, sum(1 for row in log if "／直す" in row["msg"] and row["msg"].startswith("工程 ")),
                             "直していないのに確かめ直しの間にキャンバスが変わった")
        for row in log:
            self.assertEqual(row["dialogs"], [], f"確かめの間に窓が出た: {row['msg']}")
            self.assertEqual(row["marks"], 0, f"確かめの印がキャンバスに出た: {row['msg']}")
            self.assertFalse(any(t in row["detail"] for t in CHECK_TEXT), f"確かめの文を詳細の行に出した: {row['detail']}")
        said = self.said[said_before:]
        self.assertLessEqual(len(said), SAID_LIMIT, said)
        self.assertFalse(any(t in msg for msg in said for t in CHECK_TEXT[:4]), said)
        self.assertFalse(any(" 秒: " in msg for msg in said), f"工程ごとの検品の行を会話に流した: {said}")
        self.assertLessEqual(self.w.activity.notes.count() - notes_before, NOTES_LIMIT)
        return said

    def assert_detail_layer_only_adds(self):
        """細部のレイヤーは、細部の工程の絵が下塗りの工程の絵と違う所（と筆の太さの分）と、塗りから抜いた線の所
        （線は細部が描く。undercoat.without_lines）にだけ画素を置く。
        下の「塗り」は固有色だけなので、細部の工程の絵そのものを手本にすると、下塗りの陰影まで細部のレイヤーが塗り直した"""
        import numpy as np
        from scipy import ndimage
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import undercoat
        w = self.w
        src = getattr(w, "_pro_src", None) or {}
        layer = (w._pro_live() or {}).get("細部")
        if layer is None or src.get("細部") is None or src.get("塗り") is None:
            self.fail("Pro の回に細部のレイヤーか、細部・下塗りの工程の絵が無い（試験が細部を見ていない）")
        size = qimage_to_pil_rgba(layer.image).size
        detail = np.asarray(src["細部"].convert("RGB").resize(size), np.int16)
        fill = np.asarray(src["塗り"].convert("RGB").resize(size), np.int16)
        lines = np.abs(undercoat.without_lines(fill.astype(np.uint8)).astype(np.int16) - fill).max(axis=2) > 0
        added = ndimage.binary_dilation((np.abs(detail - fill).max(axis=2) > 2) | lines, iterations=3)
        self.assertLess(float(added.mean()), 0.75, "細部の受け持ちが絵のほとんどで、この試験が何も見ていない")
        painted = np.asarray(qimage_to_pil_rgba(layer.image))[..., 3] > 0
        self.assertEqual(int((painted & ~added).sum()), 0,
                         f"細部の工程が描き足していない所に、細部のレイヤーが画素を置いた（描き足した所 {int(added.sum())} 画素）")

    def test_pro_checks_quietly(self):
        w = self.w
        w.size_pick.addItem("quiet test", (64, 96))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PRECISE)
        current = {"kind": ""}

        def checking(msg):
            import re
            m = re.match(r"工程 \d+/\d+「([^」]+)」", msg)
            if m:
                current["kind"] = step_kind(m.group(1))
            return current["kind"] in CHECK_KINDS

        log = self.watch(checking)
        said_before, notes_before = len(self.said), w.activity.notes.count()
        draw = phases.draw
        # Pro の工程は道具が 1 工程 20 秒ほどの速さで描き、描き手は描き終わるまで待つ（0.1.245、0.1.250）。この試験が見るのは
        # 確かめの間の静かさなので、道具の速さだけを上げ、回の全体の秒では切らずに進みが 120 秒止まったときだけ落とす
        w._tool_queue().rate = 50.0
        # 描き終わりに画素を増やすと、どのレイヤーも 2 倍に広がる。ここで見るのは描いている間の静かさと描いた所なので、増やさない
        from atelier.ai import finer_picture
        with mock.patch.object(pause_keep, "ROOT", self.d / "paused"), \
                mock.patch.object(finer_picture, "finer", lambda _picture, _folder: None), \
                mock.patch.object(phases, "draw", side_effect=lambda *a, **kw: draw(*a, **kw, checks=Clean)):
            # 偽の描き手の絵は人の形ではない（顔・目・体の点が無い）ので、頼みも人物でない物にする。前は「1girl」で頼み、
            # 人物の検品（体の点・顔・目）が偽の絵を読めず「読めるか: 検品できませんでした」が仕上げまで残り、毎回未完成で終わった
            self.start("red bottle, manga")
            from atelier.ai import progress_watch
            watch = progress_watch.StallClock(120.0)
            while w.thread is not None and not watch.stalled():
                wait_idle(self.qapp, w, 1)
            wait_bg(self.qapp, w)
        self.assertIsNone(w.thread, "回の進みが 120 秒止まった")
        self.assertTrue(w.batch, "Pro で 1 枚も描けていない")
        said = self.assert_quiet(log, said_before, notes_before)
        # 崩れを残さずに描き終える（残った崩れとして次の工程へ進む道を通らない）
        msgs = [row["msg"] for row in log]
        self.assertTrue(any("全部の工程が検品を通りました" in m for m in msgs), msgs[-12:])
        self.assertFalse([m for m in msgs if "残った崩れとして次の工程へ進みます" in m or "途中の絵として保存します" in m])
        self.assert_detail_layer_only_adds()
        # 見出しの 1 行（工程 i/N 名前　累計 m 工程）は出し続ける
        self.assertTrue(any(row["state"].startswith("工程 ") and "累計" in row["state"] for row in log))
        # 直しが要った工程は短い 1 行で出す
        mends = [row for row in log if row["msg"].startswith("工程 ") and "／直す" in row["msg"]]
        if mends:
            self.assertTrue(any(row["detail"].startswith(FIX_LINE) for row in log))
            self.assertTrue(any(msg.startswith(FIX_LINE) for msg in said), said)

    def test_plus_checks_quietly(self):
        w = self.w
        guide = Image.new("RGB", (160, 224), "ivory")
        d = ImageDraw.Draw(guide)
        d.rounded_rectangle((32, 48, 125, 173), 18, fill="#346c72", outline="#1d3b3f", width=4)
        self.painter.paint = lambda *a, **kw: guide.copy()
        w.size_pick.addItem("quiet plus", guide.size)
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PLUS)
        self.assertEqual(w.studio.way, "plus")
        current = {"check": False}

        def checking(msg):
            # 0.1.235 から Plus の段の知らせは「工程 i/N「名前」」の見出し。見出しの名前が確かめの段なら、次の見出しまでを確かめの間とみる
            import re
            m = re.match(r"工程 \d+/\d+「([^」]+)」", msg)
            if m:
                current["check"] = m.group(1).startswith(PLUS_CHECKS)
            return current["check"] or msg.startswith(PLUS_CHECKS)

        log = self.watch(checking)
        said_before, notes_before = len(self.said), w.activity.notes.count()
        shown = []
        show = w.show_phase_work
        w.show_phase_work = lambda image, tag: (shown.append(tag.get("layer")), show(image, tag))[1]
        review = Inspection(defects=(Defect("missing", "指示の赤いリンゴがありません"),), unknown=("色の判定は未確認",))
        with mock.patch("atelier.ai.plus_pipeline.inspect", return_value=review):
            self.draw("still life")
        self.assertTrue(w.batch, "Plus で 1 枚も描けていない")
        # 確かめの段の絵はキャンバスへ渡さない（渡るのは筆で描くラフ画・アタリ・線画・清書・塗り・影・明暗・ハイライト・仕上げの段だけ）
        self.assertTrue(set(shown) <= {"構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "塗り", "影", "明暗", "ハイライト", "仕上げ"}, shown)
        said = self.assert_quiet(log, said_before, notes_before)
        # 残った崩れは描き終わりの 1 行で伝える（確かめを隠しても、崩れは隠さない）
        self.assertTrue(any("残った崩れ: 指示の赤いリンゴがありません" in msg for msg in said), said)


if __name__ == "__main__":
    import unittest
    unittest.main()
