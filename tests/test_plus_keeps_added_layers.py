"""Plus で描いている間に足したレイヤーが、描き終わりに消えないこと（B-710）。

描き終わりは、前の絵のレイヤーを外して紙と工程のレイヤーだけに並べ替える。描いている間に置いた加工の結果と、利用者が足した
レイヤーまで外し、元に戻すの途中の手もまとめて捨てていたので、どこからも戻せなかった。窓で描き終わりまで流して見る"""
import random
import time
from unittest.mock import patch

from PIL import Image
from PySide6.QtGui import QColor, QPainter
from PySide6.QtTest import QTest

from atelier.ai.plus_pipeline import Inspection
from atelier.app.window.image_convert import qimage_to_pil
from tests import test_plus_replay_failure as replay_tests
from tests.test_proposals import Flow

COLORS = ["清書", "塗り", "影", "明暗", "ハイライト", "仕上げ"]


class PlusKeepsAddedLayersTest(Flow):
    configure = replay_tests.PlusReplayFailure.configure

    def draw_and(self, act, at="影", count=1, sheet=1):
        """sheet 枚目の at の工程の筆が動いている間に act を 1 回だけ行い、描き終わりまで流す。返りは手本の絵"""
        return self.draw_with({(sheet, at): act}, count)

    def draw_with(self, acts, count=1, every=True):
        """acts は（何枚目か、工程）→ その工程の初めの筆が動いている間に 1 回だけ行う操作。描き終わりまで流し、手本の絵を返す。
        every を外すと、操作が加工の結果を待つ間に描き終えた工程は触れなくてよい（1 つは触る）"""
        del self.said[:]
        guide, _calls, stages = self.configure(count)
        w, left, seen = self.w, dict(acts), 0
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.start("minimal subject")
            end = time.time() + 240
            while w.thread is not None and time.time() < end:
                QTest.qWait(5)
                player = getattr(w, "_phase_player", None)
                if (len(stages) > seen and player is not None and player.active()
                        and getattr(w.canvas, "ai_brush_layer", None) is not None):
                    act = left.pop((1 + len(w.batch), stages[-1]), None)
                    seen = len(stages)
                    if act is not None:
                        act()
            self.settle()
        self.assertLess(len(left), 1 if every else len(acts), "筆の途中で触れなかった")
        self.assertFalse([s for s in self.said if "未完了" in s], self.said)
        self.assertEqual(len(w.batch), count, "描いた絵が保存されていない")
        return guide

    def names(self):
        return [layer.name for layer in self.w.canvas.layers]

    def layer(self, name):
        return next(layer for layer in self.w.canvas.layers if layer.name.split("（")[0] == name)   # 仕上げの名前には、確かめの結果の言葉が付く

    def seen(self):
        return qimage_to_pil(self.w.canvas.flatten()).convert("RGB")

    def add_user_layer(self):
        from atelier.paint.canvas import Layer, blank
        canvas = self.w.canvas
        canvas.snapshot_all()
        image = blank(*canvas.size_px())
        q = QPainter(image)
        q.fillRect(4, 4, 20, 20, QColor(10, 200, 30))
        q.end()
        canvas.layers.append(Layer("USER", image))
        canvas.current = len(canvas.layers) - 1
        canvas.rebuild()

    def test_a_removed_background_stays_and_the_stages_show_again(self):
        for at in ("線画", "影"):
            with self.subTest(at):
                guide = self.draw_and(self.w.remove_background, at)
                self.assertEqual(self.names().count("背景を消した絵"), 1, self.names())
                hidden = [name for name in COLORS if not self.layer(name).visible]
                self.assertEqual(hidden, [], "加工が隠した工程のレイヤーが、隠れたまま仕上がった")
                for name in ("構図ラフ", "アタリ", "描き込みラフ", "線画"):   # 工程の決まりで隠す物は、出し直さない
                    self.assertFalse(self.layer(name).visible, name)
                self.assertEqual(self.seen().tobytes(), guide.tobytes(), "見える絵が、保存した絵と違う")
                self.w.canvas.undo()   # 元に戻す 1 回で描く前に戻り、やり直すで加工の結果も戻る
                self.assertNotIn("仕上げ", self.names())
                self.w.canvas.redo()
                self.assertIn("背景を消した絵", self.names())

    def test_a_layer_the_user_hid_stays_hidden(self):
        def act():
            canvas = self.w.canvas
            canvas.set_visible(next(i for i, x in enumerate(canvas.layers) if x.name == "清書"), False, record=True)
            self.w.remove_background()
        self.draw_and(act)
        self.assertFalse(self.layer("清書").visible, "利用者が隠したレイヤーが、また出た")
        self.assertTrue(self.layer("塗り").visible)

    def test_a_layer_the_user_added_stays_with_its_paint(self):
        guide = self.draw_and(self.add_user_layer)
        mine = self.layer("USER")
        self.assertEqual(mine.image.pixelColor(10, 10), QColor(10, 200, 30))
        self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def test_what_was_added_during_the_first_stage_stays(self):
        """描く前の並びを、最初の工程（構図ラフ）の筆を上げてから覚えたので、その間に足した物を前の絵の物として外した"""
        def copy():
            canvas = self.w.canvas
            self.add_user_layer()
            canvas.duplicate_layer()
        for act, names in ((self.add_user_layer, ["USER"]), (self.take_background_out, ["背景を消した絵"]),
                           (copy, ["USER", "USER のコピー"])):
            with self.subTest(names):
                guide = self.draw_and(act, "構図ラフ")
                for name in names:
                    self.assertEqual(self.names().count(name), 1, self.names())
                self.assertFalse({"背景", "レイヤー 1"} & set(self.names()), self.names())
                self.assertOnePerStage()
                self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def test_the_layers_before_the_drawing_are_known_from_the_start(self):
        """生成を待っている間（最初の工程が届く前）に足した物も残す。別の作品に替わったら、その作品の並びを前の絵の物とみる"""
        w = self.w
        w.canvas.new_canvas(64, 64)
        w._pro_reset()
        self.add_user_layer()
        w._pro_put(Image.new("RGB", (64, 64), "white"), "構図ラフ")
        self.assertEqual([layer.name for layer, _under in w._pro_added(w._pro_live())], ["USER"])
        w._pro_reset()
        w.canvas.new_canvas(64, 64)
        w._pro_put(Image.new("RGB", (64, 64), "white"), "構図ラフ")
        self.assertEqual(w._pro_added(w._pro_live()), [])

    def test_the_paper_before_the_drawing_is_still_replaced(self):
        """描く前の白紙のレイヤーは今まで通り外す。描いている間に元に戻す・やり直すをしても、足した物と取り違えない"""
        def act():
            self.add_user_layer()
            self.w.canvas.undo()
            self.w.canvas.redo()
        self.draw_and(act)
        self.assertIn("USER", self.names())
        self.assertFalse({"背景", "レイヤー 1"} & set(self.names()), self.names())

    def test_an_added_layer_follows_the_picture_when_the_canvas_grew(self):
        """止めている間に余白を足して再開した回などで、キャンバスが描き終わりの絵の大きさへ戻るときは、
        足したレイヤーも、絵の同じ所に重なるように合わせる"""
        guide, _calls, _stages = self.configure()
        w, path = self.w, self.d / "描き終わり.png"
        guide.save(path)
        w.canvas.new_canvas(*guide.size)
        w._pro_reset()
        w._pro_put(guide, "塗り")
        self.add_user_layer()
        w.canvas.add_margin(20, 0, 20, 0)
        self.assertTrue(w._put_pro_final(str(path), replace=True, reveal=False, exact_color=True))
        self.assertEqual(w.canvas.size_px(), guide.size)
        mine = self.layer("USER").image
        self.assertEqual((mine.width(), mine.height()), guide.size)
        self.assertEqual(mine.pixelColor(12, 12), QColor(10, 200, 30))
        self.assertEqual(mine.pixelColor(40, 40).alpha(), 0)
        w.canvas.set_visible(w.canvas.layers.index(self.layer("USER")), False)
        self.assertEqual(self.seen().tobytes(), guide.convert("RGB").tobytes(), "上に足したレイヤーの分だけ、下の絵の色がずれた")

    def take_background_out(self):
        """「背景を消す」を使い、結果が置かれるまで待つ（裏の糸で作るので、待たないと元に戻すが結果より先に働く）"""
        was, end = self.names().count("背景を消した絵"), time.time() + 60
        self.w.remove_background()
        while self.names().count("背景を消した絵") == was and time.time() < end:
            QTest.qWait(5)
        self.assertEqual(self.names().count("背景を消した絵"), was + 1, "結果が届かなかった")

    def assertOnePerStage(self):
        kinds = [name.split("（")[0] for name in self.names()]
        for name in ["紙", "構図ラフ", "アタリ", "描き込みラフ", "線画"] + COLORS:
            self.assertLessEqual(kinds.count(name), 1, self.names())

    def test_undoing_an_added_layer_does_not_leave_the_brush_layer(self):
        """筆の途中の仮のレイヤーが元に戻すの控えに入り、戻したときに利用者の物とみて残した。同じ工程が 2 枚並んだ"""
        def act():
            self.w.canvas.add_layer()
            self.w.canvas.undo()
        for at in ("線画", "塗り", "影"):
            with self.subTest(at):
                guide = self.draw_and(act, at)
                self.assertOnePerStage()
                self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def test_a_result_put_back_by_redo_still_shows_the_stages_again(self):
        """元に戻す・やり直すをまたいでも、加工が隠したことを覚えている"""
        def act():
            self.take_background_out()
            self.assertFalse(self.layer("清書").visible)
            for _ in range(2):
                self.w.canvas.undo()
                self.assertTrue(self.layer("清書").visible)
                self.w.canvas.redo()
        guide = self.draw_and(act)
        self.assertEqual(self.names().count("背景を消した絵"), 1, self.names())
        self.assertEqual([name for name in COLORS if not self.layer(name).visible], [])
        self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def test_layers_added_on_the_second_picture_stay(self):
        """描き終わりに 1 枚目の絵へ戻るとき、2 枚目を描いている間に足した物も持っていく"""
        def act():
            self.take_background_out()
            self.add_user_layer()
        guide = self.draw_and(act, count=2, sheet=2)
        self.assertEqual(self.names().count("背景を消した絵"), 1, self.names())
        self.assertEqual(self.layer("USER").image.pixelColor(10, 10), QColor(10, 200, 30))
        self.assertOnePerStage()
        self.assertEqual(self.seen().tobytes(), guide.tobytes())
        self.w.canvas.undo()   # 持ってきた物だけを外す 1 手
        self.assertNotIn("USER", self.names())
        self.assertIn("仕上げ", [name.split("（")[0] for name in self.names()])

    def test_paint_added_on_the_second_picture_stays(self):
        """1 枚目で足したレイヤーに、2 枚目の間に描き足した線。1 枚目の間にレイヤーを隠しても、2 枚目を描く
        （別の作品に替わったとみて、2 枚目が描けずに終わった）"""
        def first():
            self.add_user_layer()
            self.w.canvas.set_visible(self.names().index("構図ラフ"), False, record=True)

        def more():
            canvas = self.w.canvas
            canvas.current = self.names().index("USER")
            canvas.snapshot()
            q = QPainter(canvas.layers[canvas.current].image)
            q.fillRect(30, 4, 20, 20, QColor(200, 10, 30))
            q.end()
            canvas.rebuild()
        guide = self.draw_with({(1, "線画"): first, (2, "塗り"): more}, 2)
        self.assertEqual(self.names().count("USER"), 1, self.names())
        self.assertEqual(self.layer("USER").image.pixelColor(40, 10), QColor(200, 10, 30))
        self.assertEqual(self.layer("USER").image.pixelColor(10, 10), QColor(10, 200, 30))
        self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def paint_on(self, layer, box, color=(200, 10, 30)):
        """利用者がレイヤーを選んで四角を描く（道具と同じ順。選ぶ、控えを積む、選んでいるレイヤーに描く）"""
        canvas = self.w.canvas
        canvas.select(next(i for i, x in enumerate(canvas.layers) if x is layer))
        canvas.snapshot()
        q = QPainter(canvas.layers[canvas.current].image)
        q.fillRect(*box, QColor(*color))
        q.end()
        canvas.rebuild()

    def drawn(self, layer):
        """描いてある画素の数と色"""
        image = layer.image
        got = [image.pixelColor(x, y) for y in range(image.height()) for x in range(image.width()) if image.pixelColor(x, y).alpha()]
        return len(got), {c.getRgb() for c in got}

    def test_what_the_user_drew_on_a_layer_from_before_stays(self):
        """描く前からあるレイヤーに描いた物が、前の絵の物として外された。残すのは描いた分だけで、紙の白は持ってこない"""
        for name, at in (("レイヤー 1", "構図ラフ"), ("背景", "構図ラフ"), ("レイヤー 1", "影")):
            with self.subTest((name, at)):
                guide = self.draw_and(lambda: self.paint_on(self.layer(name), (4, 4, 20, 20)), at)
                self.assertEqual(self.names().count(name), 1, self.names())
                self.assertEqual(self.drawn(self.layer(name)), (400, {(200, 10, 30, 255)}))
                self.assertFalse({"背景", "レイヤー 1"} - {name} & set(self.names()), self.names())
                self.assertOnePerStage()
                self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def test_an_undone_stroke_on_a_layer_from_before_is_not_kept(self):
        def act():
            self.paint_on(self.layer("レイヤー 1"), (4, 4, 20, 20))
            self.w.canvas.undo()
        self.draw_and(act)
        self.assertFalse({"背景", "レイヤー 1"} & set(self.names()), self.names())

    def test_what_the_user_drew_on_the_brush_layer_stays(self):
        """筆の途中の仮のレイヤーは、筆を上げるときに外す。そこを選んで描いた線まで一緒に外れた"""
        def paint():
            self.paint_on(self.w.canvas.ai_brush_layer, (4, 4, 20, 20))

        def stroke():
            canvas = self.w.canvas
            canvas.select(next(i for i, x in enumerate(canvas.layers) if x is canvas.ai_brush_layer))
            canvas.draw_stroke([(10, 10), (60, 10)], color="#c80a1e", size=7)

        for act in (paint, stroke):
            with self.subTest(act.__name__):
                guide = self.draw_and(act)
                stages = {"紙", "構図ラフ", "アタリ", "描き込みラフ", "線画", *COLORS}
                mine = [x for x in self.w.canvas.layers if x.name.split("（")[0] not in stages]
                self.assertEqual(len(mine), 1, self.names())
                self.assertAlmostEqual(mine[0].image.pixelColor(12, 10).red(), 200, delta=2)
                self.assertOnePerStage()
                self.assertEqual(self.seen().tobytes(), guide.tobytes())

    def scramble(self, seed, count):
        """レイヤーの操作を seed の順に行う。返りは（工程 → 操作の表、利用者の物の番号、利用者が隠した物の番号と名前、行った操作の名前）"""
        rng, canvas = random.Random(seed), self.w.canvas
        theirs, hidden, log = set(), set(), []

        def pick():
            canvas.current = rng.randrange(len(canvas.layers))

        def hide():
            layer = canvas.layers[canvas.current]
            if layer is not canvas.ai_brush_layer:
                hidden.update((layer.uid, layer.name.split("（")[0]))
                canvas.set_visible(canvas.current, False, record=True)

        def step(stack, go):   # 絵が丸ごと替わる手は越えない（別の作品に替わったとみて、描くのを止めるのが決まり）
            if stack and (stack[-1][0] != "all" or len(stack[-1]) == 4):
                go()
        steps = {
            "足す": self.add_user_layer, "背景を消す": self.take_background_out,
            "元に戻す": lambda: step(canvas.undo_stack, canvas.undo), "やり直す": lambda: step(canvas.redo_stack, canvas.redo),
            "消す": lambda: (pick(), canvas.delete_layer()), "複製": lambda: (pick(), canvas.duplicate_layer()),
            "並べ替え": lambda: (pick(), canvas.move_layer_to(canvas.current, rng.randrange(len(canvas.layers)))),
            "隠す": lambda: (pick(), hide())}

        def act():
            for name in rng.choices(list(steps), weights=[3, 2, 5, 3, 1, 1, 2, 1], k=rng.randint(2, 5)):
                before = {layer.uid for layer in canvas.layers}
                log.append(name)
                steps[name]()
                made = {"足す": "USER", "背景を消す": "背景を消した絵", "複製": " のコピー"}.get(name)
                if made:   # 結果を待つ間に道具が立てた工程のレイヤーは数えない
                    theirs.update(x.uid for x in canvas.layers if x.uid not in before and x.name.endswith(made))
        kinds = rng.sample(["構図ラフ", "線画", "清書", "塗り", "影", "明暗", "ハイライト"], 3)
        return {(count if i else 1, kind): act for i, kind in enumerate(kinds)}, theirs, hidden, log

    def check_scrambled(self, seed, count=1):
        acts, theirs, hidden, log = self.scramble(seed, count)
        w, end = self.w, {}
        method = "_put_pro_final" if count == 1 else "show_final"   # 描き終わりに並びを替える所（2 枚のときは 1 枚目に戻る所）
        place = getattr(w, method)

        def final(*args, **kwargs):
            end["layers"] = [(x.uid, x.name, x.image.copy()) for x in w.canvas.layers if x.uid in theirs]
            return place(*args, **kwargs)
        setattr(w, method, final)
        try:
            guide = self.draw_with(acts, count, every=False)
        finally:
            delattr(w, method)
        self.assertOnePerStage()
        for uid, name, image in end["layers"]:   # 1 枚目に戻したときは、1 枚目の間に足した物の番号が替わる
            same = [x for x in w.canvas.layers if x.name == name and x.image == image and (x.uid == uid or count > 1)]
            self.assertTrue(same, (name, self.names(), log))
            self.assertTrue(same[0].visible or uid in hidden or " のコピー" in name, (name, log))
        dark = [n for n in COLORS if n in map(lambda x: x.split("（")[0], self.names()) and not self.layer(n).visible]
        self.assertLessEqual(set(dark), hidden, log)
        self.assertEqual(self.seen().tobytes(), guide.tobytes(), (self.names(), log))
        for path in w.batch:
            with Image.open(path) as saved:
                self.assertEqual(saved.convert("RGB").tobytes(), guide.tobytes(), log)

    def test_any_order_of_layer_actions_keeps_the_layers_straight(self):
        """元に戻す・やり直す・消す・並べ替え・複製を、種を固定した順に混ぜて行う"""
        for seed, count in ((0, 1), (1, 1), (2, 1), (3, 2)):
            with self.subTest(seed):
                self.check_scrambled(seed, count)

    def test_two_pictures_finish_with_a_result_placed_on_either(self):
        for sheet in (1, 2):
            with self.subTest(sheet):
                guide = self.draw_and(self.w.remove_background, count=2, sheet=sheet)
                for path in self.w.batch:
                    with Image.open(path) as saved:
                        self.assertEqual(saved.convert("RGB").tobytes(), guide.tobytes())


if __name__ == "__main__":
    import unittest
    unittest.main()
