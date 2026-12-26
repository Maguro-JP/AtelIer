"""Exercise the visible Plus selector, worker, saved result and draw replay."""
import json
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from PySide6.QtTest import QTest

from atelier.ai.finishers import KEY
from atelier.ai.plus_pipeline import Defect, Inspection
from atelier.app.settings import PLUS
from atelier.app.window.image_convert import qimage_to_pil
from tests.test_proposals import Flow, choose


class PlusWindowTest(Flow):
    def test_draw_mode_picker_and_settings_use_requested_order(self):
        from atelier.app.settings import AI_MODE, FIELDS, PRECISE, SELECT, SettingsDialog

        picker = self.w.way_pick
        keys = [PRECISE, PLUS, SELECT, AI_MODE]
        self.assertEqual([picker.itemText(i) for i in range(picker.count())],
                         ["Pro モード", "Plus モード", "Select モード", "AI モード"])
        self.assertEqual([picker.itemData(i) for i in range(picker.count())], keys)
        field = next(field for field in FIELDS if field[0] == "draw_way")
        self.assertEqual(field[3].removeprefix("choice:").split(","), keys)
        self.assertEqual(field[4], AI_MODE)
        for key in keys:
            choose(self.w, key)
            self.assertEqual(self.w.settings.get("draw_way"), key)
        choose(self.w, PLUS)
        dialog = SettingsDialog(self.w.settings)
        pick = dialog.inputs["draw_way"][1]
        self.assertNotIn("透過", pick.currentText())   # 元の絵を写しているように読める言葉は出さない
        self.assertNotIn("なぞ", pick.currentText())
        self.assertNotIn("修正", pick.currentText())
        self.assertEqual(dialog.value("draw_way"), PLUS)
        dialog.close()

    def test_plus_selector_saves_generated_guide_and_exposes_trace(self):
        guide=Image.new("RGB",(240,320),"ivory")
        d=ImageDraw.Draw(guide)
        d.rounded_rectangle((30,70,145,222),radius=16,fill=(38,125,127),outline=(22,59,63),width=4)
        d.ellipse((158,170,218,235),fill=(181,63,45),outline=(97,39,43),width=4)
        calls=[]
        def paint(prompt,seed,**kw):
            calls.append(seed)
            return guide.copy()
        self.painter.paint=paint
        self.w.feature_tour=lambda *a:None
        self.w.size_pick.addItem("240×320 test",guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        choose(self.w,PLUS)
        self.assertEqual(self.w.studio.way,"plus")
        self.assertFalse(self.w.proposal_spin.isVisible())
        phases=[]
        status=[]
        on_status=self.w.on_status
        def record_status(message):
            status.append(message)
            on_status(message)
        self.w.on_status=record_status
        draw=self.w.show_phase_work
        def record(image,tag):
            phases.append((tag["layer"],tag.get("plus_trace")))
            return draw(image,tag)
        self.w.show_phase_work=record
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("検品のテスト代替",))):
            self.draw("still life")
        self.assertEqual(len(calls),1)
        self.assertEqual([p[0] for p in phases],["構図ラフ","アタリ","描き込みラフ","線画","清書","塗り","影","明暗","ハイライト","仕上げ"])
        self.assertTrue(all(p[1] for p in phases))
        # 段の名前は、進み具合の欄の見出し「工程 i/N「名前」」で知らせる（見せる名前。内部の「下絵なぞり・」は出さない）
        self.assertTrue(any("「線画」" in msg for msg in status), status)
        self.assertTrue(any("「清書」" in msg for msg in status), status)
        # ラフ画とアタリも Pro と同じく工程として描き、見出しに出す（前は窓に出さず、番号からも外していた）
        self.assertTrue(any("「構図ラフ」" in msg for msg in status), status)
        self.assertTrue(any("「アタリ」" in msg for msg in status), status)
        self.assertFalse([msg for msg in status if "なぞ" in msg], status)
        self.assertEqual(self.w.settings.get("draw_way"),PLUS)
        self.assertTrue(self.w.batch)
        self.w._player().finish()
        QTest.qWait(10)
        with Image.open(self.w.batch[0]) as im:
            meta=json.loads(im.info[KEY])
            self.assertEqual(meta["drawing_route"],"plus")
            self.assertTrue(any(row["phase"].endswith("構図ラフ") for row in meta["phases"]))
            self.assertTrue(any(row["phase"].endswith("アタリ") for row in meta["phases"]))
            self.assertFalse(meta["passed"])
            self.assertEqual(im.convert("RGB").tobytes(),guide.tobytes())
            self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(),guide.tobytes())

    def test_plus_clean_ink_brushes_over_a_faded_line_art(self):
        """清書を筆で描く間、下の線画は、筆の通った所から薄くなる。濃いまま残すと、清書の線と二重線に見えた。描き始めに丸ごと
        薄くすると、描けていた線がまとめて消えて見えた（B-822）"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        guide = Image.new("RGB", (240, 320), "ivory")
        ImageDraw.Draw(guide).rounded_rectangle((30, 70, 200, 260), radius=16, fill=(38, 125, 127),
                                                outline=(22, 59, 63), width=6)
        self.painter.paint = lambda prompt, seed, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("240×320 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count() - 1)
        choose(self.w, PLUS)
        canvas, seen, state = self.w.canvas, [], {}
        draw = self.w.show_phase_work

        def look():
            """(線画が見えている割合の平均, 描けていた線のうち消えて見える画素, 清書の描けた所の線画が薄くなった画素)"""
            if not state.get("on") or not self.w._player().active():
                return
            line = self.w._pro_live().get("線画")
            pen = canvas.layers[-1] if canvas.layers[-1].name.startswith("清書") else None
            now = np.asarray(qimage_to_pil(canvas.flatten()).convert("L")).astype(int)
            right = state.setdefault("right", (state["goal"] < 128) & (now < 128))
            hide = np.zeros(now.shape, int) if line.veil is None else np.asarray(qimage_to_pil_rgba(line.veil))[..., 3]
            drawn = np.zeros(now.shape, bool) if pen is None else np.asarray(qimage_to_pil_rgba(pen.image))[..., 3] > 0
            seen.append((line.opacity * (1 - hide.mean() / 255), int((right & (now >= 170)).sum()), int((drawn & (hide > 0)).sum()),
                         [layer.name for layer in canvas.layers]))

        def record(image, tag):
            state["on"] = False
            if tag.get("layer") == "清書":
                state["goal"] = np.asarray(image.convert("L")).astype(int)
            out = draw(image, tag)
            if tag.get("layer") == "清書" and self.w._player().active():
                state["on"] = True
                look()
            return out
        self.w.show_phase_work = record
        canvas.replay_frame_changed.connect(look)
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("検品のテスト代替",))):
            self.draw("still life")
        self.assertGreater(len(seen), 3, "清書を筆で描く所を通っていない")
        self.assertGreater(int(state["right"].sum()), 500, "清書の始めに、線画の線が見えていない（丸ごと薄くした）")
        self.assertEqual(1.0, seen[0][0], "筆を入れる前に線画を薄くした")
        self.assertEqual(0, max(lost for _a, lost, _b, _n in seen), "描けていた線が、清書の途中で消えて見えた")
        self.assertGreater(max(faded for _a, _l, faded, _n in seen), 500, "清書を筆で描く間、線画が濃いまま")
        for _a, _l, _f, names in seen:
            self.assertLessEqual(names.count("清書"), 1, names)   # 工程のレイヤーと同じ名前を 2 枚並べない
        line = self.w._pro_live().get("線画")
        self.assertIsNone(line.mask, "描いている間だけの薄めが、レイヤーマスクに残った")
        self.assertIsNone(line.veil, "描いている間だけの薄めが残った")
        self.w._player().finish()

    def test_plus_pen_preview_never_displays_old_rough_or_colored_guides(self):
        from atelier.paint.plus_reveal import InkTraceReplay

        w = self.w
        size = (160, 224)
        w.canvas.new_canvas(*size)
        player = w._player()
        guides = ("構図ラフ", "アタリ")
        guide_y = (25, 48)
        snapshots = {}

        def point_rgb(im, y):
            return im.getpixel((80, y))[:3]

        stages = [
            ("構図ラフ", "pencil", 25, (5, 5, 5), False),
            ("アタリ", "color_pencil", 48, (15, 50, 240), False),
            ("線画", "pen", 92, (4, 4, 4), False),
            ("清書", "gpen", 125, (0, 0, 0), False),
            ("線画", "pen", 98, (4, 4, 4), True),
            ("清書", "gpen", 130, (0, 0, 0), True),
        ]
        for name, tool, y, color, retrace in stages:
            with self.subTest(name=name, retrace=retrace):
                frame = Image.new("RGB", size, "white")
                ImageDraw.Draw(frame).line((18, y, 142, y), fill=color, width=7)
                prefix = "修正後なぞり・" if retrace else "下絵なぞり・"
                ops = [{"what": "既存の線画をなぞる", "tool": tool, "color": color, "width": 7,
                        "points": [(18, y, 1.0), (80, y, 1.0), (142, y, 1.0)]}]
                w.show_phase_work(frame, {"phase": prefix + name, "layer": name, "tool": tool,
                                          "plus_trace": True, "plus_follow_ink": name not in guides,
                                          "strokes": ops})
                self.assertEqual(player.tool, tool)
                if name in guides:
                    player.finish()
                    live = w._pro_live()[name]
                    snapshots[name] = live.image.copy()
                    self.assertNotEqual(point_rgb(qimage_to_pil(w.canvas.flatten()), y), (255, 255, 255))
                    continue
                self.assertIsInstance(player._replay, InkTraceReplay)
                for where in ("start", "mid"):
                    self.assertTrue(player.active(), where)
                    self.assertFalse(hasattr(w.canvas, "overlay"), where)   # 途中の絵はキャンバスに重ねない
                    shown = qimage_to_pil(w.canvas.flatten())
                    for sy in guide_y:
                        self.assertEqual(point_rgb(shown, sy), (255, 255, 255), (where, sy))
                    if where == "start":
                        for _ in range(8):
                            player._tick()
                player.finish()
                for g in guides:
                    live = w._pro_live()[g]
                    self.assertFalse(live.visible)
                    self.assertEqual(live.image, snapshots[g], "下層は消さずに保存する")
                flat = qimage_to_pil(w.canvas.flatten())
                self.assertEqual([point_rgb(flat, sy) for sy in guide_y], [(255, 255, 255)] * 2)

    def _start_plus_colored_fixture(self):
        guide = Image.new("RGB", (240, 320), "ivory")
        d = ImageDraw.Draw(guide)
        d.rounded_rectangle((30, 70, 145, 222), 16, fill=(38, 125, 127), outline=(22, 59, 63), width=4)
        d.ellipse((158, 170, 218, 235), fill=(181, 63, 45), outline=(97, 39, 43), width=4)
        self.painter.paint = lambda *a, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("240x320 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count() - 1)
        choose(self.w, PLUS)
        return guide

    def test_plus_underpaint_follows_brush_without_clearing_accepted_ink(self):
        from PIL import ImageChops
        from atelier.paint.plus_reveal import ColorReplay

        # 区切り（_dab）をコマごとに数えるので、_dab が画面の糸で同じコマに呼ばれる _paint で塗る（裏の糸で先に塗る _ahead は
        # _paint と同じコマを出す。tests/test_replay_frame_by_box.py）
        ahead = patch.object(ColorReplay, "AHEAD", False)
        ahead.start()
        self.addCleanup(ahead.stop)
        guide = self._start_plus_colored_fixture()
        # Near-white still must match the saved/reopened PNG exactly.
        guide.paste((254, 254, 254), (4, 5, 22, 35))
        player = self.w._player()
        show = self.w.show_phase_work
        checked = []

        def rgb(qimg):
            return qimage_to_pil(qimg).convert("RGB")

        def watch(image, tag):
            if tag["layer"] != "塗り":
                return show(image, tag)
            before = rgb(self.w.canvas.flatten())
            clean = self.w._pro_live()["清書"]
            accepted = clean.image.copy()
            self.assertIsNotNone(ImageChops.difference(before, Image.new("RGB", before.size, "white")).getbbox())
            show(image, tag)
            self.assertTrue(clean.visible, "清書レイヤーを下塗り開始で隠さない")
            self.assertEqual(clean.image, accepted)
            self.assertFalse(hasattr(self.w.canvas, "overlay"))   # 途中の絵はキャンバスに重ねない
            replay = player._replay
            self.assertIsInstance(replay, ColorReplay)
            # 途中の絵はキャンバスに重ねない（覗く窓は外した）が、筆が通った所の色はキャンバスのレイヤーに
            # 塗られていく。前は筆の間ずっと下塗りの前の絵のままで、描き終わりに塗りが一度に出ていた。
            # 毎コマ、見えているキャンバスが変わるのは筆先の通った所だけで、工程の絵が先に置かれることは無い。
            # 下の線画も、筆が通った所から隠す。筆を入れる前に丸ごと隠すと、描けていた線がまとめて消えて見えた（B-822）
            previous = rgb(self.w.canvas.flatten())
            self.assertEqual(previous.tobytes(), before.tobytes())
            changed = 0
            # 1 コマの間に筆が画素を置いた区切り。0.1.219 から、短い区切り（縁を 1 画素ずつなぞる筆）は続けて置いてから
            # 1 コマにまとめるので、1 コマで変わる所は最後の 1 区切りではなく、そのコマで置いた区切りを合わせた所になる
            placed = []
            dab = replay._dab

            def record_dab(start, end, radius, allow, origin):
                put = dab(start, end, radius, allow, origin)
                if put:
                    placed.append((start, end, radius))
                return put
            replay._dab = record_dab
            with patch.object(player, "_tip", wraps=player._tip) as tip_updates:
                while player.active():
                    placed.clear()
                    player._tick()
                    self.assertFalse(hasattr(self.w.canvas, "overlay"))
                    shown = rgb(self.w.canvas.flatten())
                    if player.active():
                        paints = [l for l in self.w.canvas.layers if l.name.startswith("塗り")]
                        self.assertLessEqual(len(paints), 1, "筆の途中で「塗り」を 2 枚にしない")
                        tip = tip_updates.call_args.args[0]
                        bounds = ImageChops.difference(previous, shown).getbbox()
                        if bounds is not None:
                            self.assertIsNotNone(tip)
                            self.assertTrue(placed, "筆が画素を置いていないコマで絵が変わった")
                            l, t, r, b = bounds
                            # 変わった所は、そのコマで筆が通った区切りの外に出ない
                            self.assertGreaterEqual(l, min(min(s[0], e[0]) - rr for s, e, rr in placed) - 1)
                            self.assertLessEqual(r - 1, max(max(s[0], e[0]) + rr for s, e, rr in placed) + 1)
                            self.assertGreaterEqual(t, min(min(s[1], e[1]) - rr for s, e, rr in placed) - 1)
                            self.assertLessEqual(b - 1, max(max(s[1], e[1]) + rr for s, e, rr in placed) + 1)
                            changed += 1
                    previous = shown
            self.assertGreater(changed, 4, "下塗りが筆で塗られていかない")
            # 塗りの工程は物ごとの固有色だけを塗る（pro_layers の「塗り」は線を除いた手本）。線は下絵として扱い、色で消えてよい
            # （利用者の決めたこと）ので、塗りを終えた所では生成の絵の線までは戻らず、塗りの手本と 1 画素も違わない。
            # 生成の絵と同じになるのは全部の工程を描き終えたときで、下の保存した絵・開き直した絵の比べが見る
            self.assertEqual(rgb(self.w.canvas.flatten()).tobytes(), replay.after.tobytes())
            paints = [l for l in self.w.canvas.layers if l.name.startswith("塗り")]
            self.assertEqual(len(paints), 1, [l.name for l in self.w.canvas.layers])
            checked.append(True)

        self.w.show_phase_work = watch
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("test",))):
            self.draw("still life")
        self.assertEqual(checked, [True], self.said)
        self.assertEqual(len(self.w.batch), 1)
        self.assertEqual(rgb(self.w.canvas.flatten()).tobytes(), guide.tobytes())
        with Image.open(self.w.batch[0]) as saved:
            self.assertEqual(saved.convert("RGB").tobytes(), guide.tobytes())
        self.w.open_path(str(self.w.batch[0]))
        self.assertEqual(rgb(self.w.canvas.flatten()).tobytes(), guide.tobytes())

    def test_plus_waits_for_final_paint_playback_before_finishing(self):
        self._start_plus_colored_fixture()
        paint_ready = []
        finish_state = []
        player = self.w._player()
        show = self.w.show_phase_work
        finish = self.w._finish
        initial = len(self.w.library.items)

        def watch_paint(image, tag):
            show(image, tag)
            if tag["layer"] == "塗り":
                paint_ready.append((player.active(), len(self.w.batch), len(self.w.library.items)))

        def watch_finish():
            finish_state.append((player.active(), len(self.w.batch), len(self.w.library.items)))
            finish()

        self.w.show_phase_work = watch_paint
        self.w._finish = watch_finish
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("検品のテスト代替",))):
            self.draw("still life")
        self.assertEqual(paint_ready, [(True, 0, initial)])
        self.assertEqual(finish_state, [(False, 1, initial + 1)])
        self.assertEqual(len(self.w.batch), 1)

    def test_plus_stop_still_cancels_while_waiting_for_final_paint_playback(self):
        from atelier.ai.engine import STOP
        from atelier.paint.plus_reveal import ColorReplay
        guide = self._start_plus_colored_fixture()
        self.addCleanup(STOP.clear)
        paint_ready = []
        initial = len(self.w.library.items)
        show = self.w.show_phase_work

        def ready_paint(_painter, _prompt, _seed, _size, _keep, *, on_stage, **_kwargs):
            # This test targets cancellation after the worker reaches its
            # final preview. Actual image processing and early pen timing
            # are covered by the other Plus drawing tests.
            on_stage(guide.copy(), {"phase": "仕上げ", "numbers": {"display_layer": "塗り", "tool": "brush"}})
            return {"image": guide, "phases": [], "left": []}

        def watch_paint(image, tag):
            show(image, tag)
            if tag["layer"] == "塗り":
                player = self.w._player()
                paint_ready.append((player.active(), isinstance(player._replay, ColorReplay)))

        self.w.show_phase_work = watch_paint
        with patch("atelier.ai.plus_pipeline.run", side_effect=ready_paint):
            self.start("still life")
            self.until(lambda: bool(paint_ready) or self.w.thread is None)
            self.assertEqual(paint_ready, [(True, True)], self.said)
            self.assertIsNotNone(self.w.thread, "再生終了を待たずに仕事が終わった")
            self.w.stop()
            self.until(lambda: not any(q.isRunning() for q, *_ in getattr(self.w, "_zombies", [])))
        self.assertIsNone(self.w.thread)
        self.assertFalse(self.w._player().active())
        self.assertFalse(self.w.batch)
        self.assertEqual(len(self.w.library.items), initial)

    def _draw_review(self, review):
        guide = Image.new("RGB", (160, 224), "ivory")
        ImageDraw.Draw(guide).rounded_rectangle((32, 48, 125, 173), 18, fill="#346c72")
        self.painter.paint = lambda *a, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("160x224 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        choose(self.w, PLUS)
        with patch("atelier.ai.plus_pipeline.inspect", return_value=review):
            self.draw("still life")
        self.assertEqual(len(self.w.batch), 1)
        with Image.open(self.w.batch[0]) as im:
            meta = json.loads(im.info[KEY])
            self.assertFalse(meta["passed"])
            self.assertFalse(meta["interim"])
            return meta

    def test_saved_plus_unavailable_review_is_not_a_defect_or_incomplete(self):
        note = "指示と生成結果を照合する検品が使えません"
        meta = self._draw_review(Inspection(unknown=(note,)))
        self.assertEqual(meta["plus_review"], {"defects": [], "unknown": [note]})
        self.assertTrue(any("保存しました（品質は未確認）" in msg for msg in self.said), self.said)
        self.assertFalse(any("未完成です" in msg or "残った崩れ: " + note in msg for msg in self.said), self.said)

    def test_saved_plus_reports_actual_defect_separately_from_unknown(self):
        found, unread = "指示の赤いリンゴがありません", "色の判定は未確認"
        meta = self._draw_review(Inspection(defects=(Defect("missing", found),), unknown=(unread,)))
        self.assertEqual(meta["plus_review"], {"defects": [found], "unknown": [unread]})
        # 確かめは裏で行い、段ごとの検品の行は会話に流さない。崩れと読めなかった検品は、描き終わりの 1 行で分けて伝える
        for phase in ("生成した下敷き", "下絵なぞり・線画", "下絵なぞり・清書", "下絵なぞり・塗り", "仕上がりの確認"):
            self.assertFalse(any(msg.startswith(f"「{phase}」") for msg in self.said), self.said)
        status = next(msg for msg in self.said if "保存しました（崩れあり）" in msg)
        self.assertIn("残った崩れ: " + found, status)
        self.assertIn("確認できなかったこと: " + unread, status)

    def test_plus_with_confirmed_defect_is_listed_as_unfinished(self):
        from atelier.files.library import Library

        before = list(self.w.library.items)
        self._draw_review(Inspection(
            defects=(Defect("missing", "指示の赤いリンゴがありません"),),
            unknown=("色の判定は未確認",),
        ))
        path = Path(self.w.batch[0])
        self.assertTrue(path.is_file())
        self.assertIn(str(path), self.w.images)
        # 崩れの確認された絵は、未完成の印付きで同じ一覧に 1 行だけ増え、完成の作品（好み・学習）には入らない
        self.assertEqual([r["path"] for r in self.w.library.unfinished()], [str(path)])
        self.assertEqual(len(self.w.library.items), len(before) + 1)
        self.assertEqual([r["path"] for r in Library(self.w.library.root).unfinished()], [str(path)])
        self.assertNotIn(str(path), [r["path"] for r in self.w.library.works()])
        self.assertTrue(any("未完成の印を付けて" in msg for msg in self.said), self.said)
        with Image.open(path) as saved:
            image = saved.convert("RGB")
            self.assertEqual(image.tobytes(), qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes())
        self.w.open_path(str(path))
        self.assertEqual(image.tobytes(), qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes())
        self.assertTrue(path.is_file())

    def test_plus_batch_marks_known_defects_unfinished(self):
        paths = []
        image = Image.new("RGB", (96, 128), "ivory")
        for seed, defects in ((321, ["頼んだ果物がありません"]), (322, [])):
            paths.append(str(self.w.studio._save(image, seed, dict(
                drawing_route="plus", way="plus", passed=False, interim=False,
                plus_review={"defects": defects, "unknown": ["品質は未確認"]},
            ))))
        self.w._batch_done(dict(done=paths, total=2, failed=[], stopped=False))
        self.assertNotIn(paths[0], [row["path"] for row in self.w.library.works()])
        self.assertIn(paths[0], [row["path"] for row in self.w.library.unfinished()])
        self.assertIn(paths[1], [row["path"] for row in self.w.library.works()])
        self.assertTrue(all(Path(path).is_file() for path in paths))

    def test_unchanged_corrected_ink_still_replays(self):
        """A local edit outside the ink cannot turn the second pass into a still."""
        from atelier.paint.plus_reveal import InkTraceReplay

        ink = Image.new("RGB", (240, 320), "white")
        ImageDraw.Draw(ink).line([(24, 46), (96, 148), (197, 250)], fill="black", width=5)
        ops = [{"tool": "pen", "points": [(24, 46, .5), (96, 148, .55), (197, 250, .4)]}]
        self.w.canvas.new_canvas(240, 320)
        tag = {"phase": "下絵なぞり・線画", "layer": "線画", "tool": "pen",
               "plus_trace": True, "strokes": ops}
        player = self.w._player()
        self.w.show_phase_work(ink, tag)
        player.finish()
        before = qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes()
        with patch.object(player, "show") as show:
            self.w.show_phase_work(ink, dict(tag, phase="修正後なぞり・線画"))
        replay = show.call_args.kwargs["replay"]
        self.assertIsInstance(replay, InkTraceReplay)
        player.finish()
        first = qimage_to_pil(replay.frame()[0]).convert("RGB").tobytes()
        self.assertNotEqual(first, before)
        last = first
        while True:   # 描き終えたら終わる（描き終えた絵を frames コマまで出し続けない。#460）
            try:
                last = qimage_to_pil(replay.frame()[0]).convert("RGB").tobytes()
            except StopIteration:
                break
        self.assertEqual(last, before)
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(), before)
