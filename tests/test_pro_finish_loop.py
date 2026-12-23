"""Pro の仕上げが、検品と直しの同じ繰り返しに入らずに完成まで進むことを、窓の経路で確かめる（B-408）。

前は、アタリの検品が鉛筆の頭の輪郭の中の両目を「体から離れている物がある（2 個）」と読み違え、どの工程の手でも消せない崩れとして
最後の検品まで持ち越した。最後の検品は毎回それを出し、仕上げへ戻って「アタリ／直す 最終検品」（アタリのレイヤーの描き直し。
測り直さないので崩れは外れない）と「仕上げ／直す 線の完全性」（数画素の線の戻し）を 1 回の直しとして足し続け、
測った数字が少しでも動くと止まらなかった。
"""
import re
import unittest
from unittest import mock

from PIL import Image, ImageDraw

from tests import test_quiet_check as QC


class DetachedInsideOutlineTest(unittest.TestCase):
    def test_eyes_inside_a_broken_pencil_head_are_not_detached(self):
        """鉛筆の輪郭は薄い所が抜けて数本の塊に分かれる。頭の輪郭の中の目は、輪郭が閉じていなくても体から離れた物にしない。
        輪郭の外に浮いた塊は今まで通り数える"""
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (128, 192), "white")
        d = ImageDraw.Draw(im)
        # 頭と体の輪郭を 1 本の線で引き、左の首の所だけ 4 画素抜く（鉛筆の薄い所が線にならない形）
        outline = [(48, 44), (46, 60), (46, 184), (82, 184), (82, 60), (80, 44), (84, 30), (78, 12), (64, 6),
                   (50, 12), (44, 26), (46, 36)]
        d.line(outline, fill=(60, 60, 60), width=2)
        d.line([64, 50, 64, 176], fill=(60, 60, 60), width=2)            # 中心の線
        d.ellipse([54, 24, 60, 31], outline=(60, 60, 60), width=2)       # 左の目
        d.ellipse([67, 24, 73, 31], outline=(60, 60, 60), width=2)       # 右の目
        self.assertEqual(pt.detached(im)["count"], 0, pt.detached(im))
        d.rectangle([90, 90, 98, 98], fill=(60, 60, 60))                  # 体の右に浮いた塊
        self.assertEqual(pt.detached(im)["count"], 1, pt.detached(im))


HAND_GAP = 4.0   # 手の検品の偽物: 手の囲みの中で、土台との色の差の平均がこれより大きいと崩れとみる（私の推測）


EAR_OUT = 0.36   # 体の点を片耳だけにするときの耳の横の位置。顔の囲みが左へずれ、線が正しく引けた顔でも反転の差が線（FLIP_MOST）を超える


def hand_box(size):
    """偽の手の検品が見る手の囲み（体の明るい側の、線から離れた所）。体の中央の線の上に置くと、線の縁のにじみだけが
    手の色として数えられ、線の位置が 1 画素変わるだけで手が崩れたと読んだ"""
    w, h = size
    return (int(w * 0.54), int(h * 0.42), int(w * 0.62), int(h * 0.56))


def box_gap(image, base, box):
    """囲みの中の、image と土台（base）の色の差の平均。線の絵（紙と線だけ）や大きさの違う絵は比べない（None）"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    if image is None or base is None or pt.line_like(image):
        return None
    if base.size != image.size:
        base = base.resize(image.size)
    x0, y0, x1, y1 = box
    a = np.asarray(image.convert("RGB"), np.int16)[y0:y1, x0:x1]
    b = np.asarray(base, np.int16)[y0:y1, x0:x1]
    paint = pt.luminance(image)[y0:y1, x0:x1] >= 80   # 線（暗い所）は清書の線なので比べない。色の所だけを見る
    if not paint.any():
        return None
    return float(np.abs(a - b).max(axis=2)[paint].mean())


def smear_hand(image, delta=(-70, 50, -70)):
    """手の囲みの色の所に別の色を乗せる（指の所に別の色が乗った手の代わり）。返り値は (絵, 変えた画素の数)"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    arr = np.asarray(image.convert("RGB"), np.int16).copy()
    x0, y0, x1, y1 = hand_box(image.size)
    part = arr[y0:y1, x0:x1]
    paint = pt.luminance(image)[y0:y1, x0:x1] >= 80
    part[paint] = np.clip(part[paint] + delta, 0, 255)
    return Image.fromarray(arr.astype("uint8")), int(paint.sum())


MARK = (255, 0, 255)


def put_mark(image):
    """絵の左下に赤紫の小さな点を置く（偽の頼んだ物の検品が「物の重複」と読む印）"""
    out = image.convert("RGB").copy()
    w, h = out.size
    ImageDraw.Draw(out).rectangle([int(w * 0.06), int(h * 0.86), int(w * 0.06) + 3, int(h * 0.86) + 3], fill=MARK)
    return out


def has_mark(image):
    import numpy as np
    a = np.asarray(image.convert("RGB"), np.int16)
    return bool((np.abs(a - MARK).max(axis=2) < 30).sum() >= 4)


class ProFinishLoopFlow(QC.QuietCheckFlow):
    test_pro_checks_quietly = None   # 窓の組み立てだけを借りる。静かさの試験は tests/test_quiet_check.py が流す
    test_plus_checks_quietly = None

    def run_pro(self, one_ear=False, fixes=None, lighten=False, hands=None, smear="finish", duplicate=False):
        """smear は手の囲みを崩す所（"finish": 仕上げの手本合わせのあとに 1 度、"flip": 顔の直しのたび、"detail": 細部の筆のたび）。
        duplicate は、"detail" のとき細部の筆の 1 回目に、ほかのときは仕上げの手本合わせのあとに 1 度だけ、物の重複の印を置く"""
        """窓から Pro で描き、届いた知らせの並びを返す。one_ear は体の点を左の耳だけにする（顔の囲みが左へずれ、
        仕上げの「反転して見る」が崩れを出す）。fixes に渡した並びへ、顔の左右の直し（symmetrize_face）の (前, 後, 画素) を足す"""
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases, progress_watch
        from atelier.app.settings import PRECISE
        from atelier.files import pause_keep
        from tests.test_draw import wait_bg, wait_idle
        from tests.test_phase_tools import Clean, Rec
        from tests.test_proposals import choose

        class Readable(Clean):
            """崩れを返さない模型の検品に、体の点を足す（仕上げの検品が読めるように）"""
            @staticmethod
            def points(image):
                w, h = image.size
                got = {"left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15), "nose": (w * 0.5, h * 0.18),
                       "left_ear": (w * 0.4, h * 0.15), "right_ear": (w * 0.6, h * 0.15),
                       "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}
                if one_ear:
                    got.pop("right_ear")
                    got["left_ear"] = (w * EAR_OUT, h * 0.15)
                return {"readable": True, "points": got}

            @staticmethod
            def request(image, prompt):
                """duplicate のときだけ、絵に印（赤紫の点）がある間は「物の重複」を返す（囲めない形・数の崩れの代わり）"""
                got = Clean.request(image, prompt)
                if duplicate and has_mark(image):
                    got = dict(got, duplicates=["red scarf"])
                return got

            @staticmethod
            def hands(image, prompt):
                """hands に渡した並びがあるときだけ、絵で決まる手の検品にする。手の囲みの中が土台（模型の描いた絵）から
                離れていたら「指が 6 本」の崩れを返し、土台に近づけば崩れを返さない（直しの後の絵を本当に測り直す）"""
                if hands is None or not bases:
                    return Clean.hands(image, prompt)
                box = hand_box(image.size)
                far = box_gap(image, bases[-1], box)
                hands.append(("check", far))
                if far is None or far <= HAND_GAP:
                    return Clean.hands(image, prompt)
                return {"readable": True, "bad": ["手 1: 指が 6 本"], "hands": [{"box": list(box), "bad": ["指が 6 本"], "seen": True}],
                        "feet": [], "faces": []}

        bases = []
        paint = Rec.paint

        def painted(painter, *a, **kw):
            out = paint(painter, *a, **kw)
            bases.append(out.convert("RGB"))
            return out

        sym = pt.symmetrize_face

        def watched(image, box, *a, **kw):
            out, n, after = sym(image, box, *a, **kw)
            if smear == "flip" and hands is not None:
                # 顔を直すたびに手の囲みを崩す直しの手（同じ直しで同じ所を崩す道具の代わり）
                out, px = smear_hand(out, (-12, 10, -12))   # 門（admit）が採る程度の小さな崩れ
                hands.append(("smear", px))
            if lighten:
                # 線を薄める直しの手（線を守らない道具の代わり）。顔の囲みの中の、直す前からあった暗い線を明るい灰にする。左右を
                # そろえるために直しが足した線は薄めない（足した線まで消すと、見張りが元の線を戻した顔は、片側の線だけの崩れた顔に戻る）
                import numpy as np
                arr = np.asarray(out).copy()
                x0, y0, x1, y1 = (int(round(v)) for v in box)
                part = arr[y0:y1, x0:x1]
                part[pt.luminance(image)[y0:y1, x0:x1] < 120] = (205, 205, 205)
                out = Image.fromarray(arr)
            if fixes is not None:
                fixes.append((pt.flip_view(image, box).get("asym"), after, n))
            return out, n, after

        w = self.w
        w.size_pick.addItem("finish loop", (128, 192))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PRECISE)
        log = []
        on_status = w.on_status
        relay = QC.StatusRelay(lambda msg: (log.append(msg), on_status(msg)))
        w.on_status = relay.on_status   # 画面のスレッドで受ける（素の lambda は裏のスレッドで呼ばれる）
        w._tool_queue().rate = 50.0
        draw = phases.draw
        from atelier.ai import reference_restore
        toward = reference_restore.toward_reference

        marks = []

        def smeared(raw, img, *a, **kw):
            """仕上げの手本合わせのあとに、手の囲みの色の所を一度だけ崩す（指の所に別の色が乗った手の代わり）"""
            fixed, n = toward(raw, img, *a, **kw)
            if duplicate and smear != "detail" and not marks:
                fixed = put_mark(fixed)
                marks.append(1)
                n += 1
            if hands is None or smear != "finish" or any(h[0] == "smear" for h in hands):
                return fixed, n
            out, px = smear_hand(fixed)
            hands.append(("smear", px))
            return out, n + px

        from atelier.ai import scene_strokes, stroke_shapes
        from atelier.paint import stroke_render
        detail_strokes, render = scene_strokes.detail_strokes, stroke_render.render

        def detail_marks(reference, painting, *a, **kw):
            """細部の筆の候補が無い絵でも、手の囲みの外に短い 1 本を出す（細部の工程が筆を描く回にする）"""
            got = detail_strokes(reference, painting, *a, **kw)
            if got or smear != "detail":
                return got
            w0, h0 = painting.size
            x, y = int(w0 * 0.58), int(h0 * 0.7)
            return [stroke_shapes.stroke("brush", painting.getpixel((x, y)), 2.0, [(x, y), (x + 4, y)], "形に沿う細部", w0, h0,
                                         low=0.65, high=0.96)]

        from atelier.ai import figure_ink
        detail_area = figure_ink.detail_area

        def detail_where(labels):
            """偽の土台には部位分けが無いので、細部の筆を置ける所を絵の全体にする（細部の工程が筆を描く回にする）"""
            got = detail_area(labels)
            if got is not None or smear != "detail" or not bases:
                return got
            import numpy as np
            w0, h0 = bases[-1].size
            return np.ones((h0, w0), bool)

        def detail_render(strokes, size, *a, **kw):
            """細部の筆のたびに、手の囲みを小さく崩す（細部の工程が手を崩す道具の代わり）。duplicate なら 1 回目に印も置く"""
            out = render(strokes, size, *a, **kw)
            if smear != "detail" or hands is None or out is None or not strokes or strokes[0].get("what") != "形に沿う細部":
                return out
            out, px = smear_hand(out, (-12, 10, -12))
            hands.append(("smear", px))
            if duplicate and not marks:
                out = put_mark(out)
                marks.append(1)
            return out

        restore = pt.restore_boxes_from_reference

        def restored(image, reference, boxes):
            out, n = restore(image, reference, boxes)
            if hands is not None and bases:
                box = hand_box(image.size)
                hands.append(("fix", box_gap(image, bases[-1], box), box_gap(out, bases[-1], box), n))
            return out, n

        with mock.patch.object(pause_keep, "ROOT", self.d / "paused"), mock.patch.object(pt, "symmetrize_face", watched), \
                mock.patch.object(Rec, "paint", painted), mock.patch.object(pt, "restore_boxes_from_reference", restored), \
                mock.patch.object(reference_restore, "toward_reference", smeared), \
                mock.patch.object(scene_strokes, "detail_strokes", detail_marks), \
                mock.patch.object(figure_ink, "detail_area", detail_where), \
                mock.patch.object(stroke_render, "render", detail_render), \
                mock.patch.object(phases, "draw", side_effect=lambda *a, **kw: draw(*a, **kw, checks=Readable)):
            self.start("1girl, manga, red scarf")
            watch = progress_watch.StallClock(120.0)
            while w.thread is not None and not watch.stalled():
                wait_idle(self.qapp, w, 1)
            wait_bg(self.qapp, w)
        self.assertIsNone(w.thread, "回の進みが 120 秒止まった")
        return log

    def assert_finished_without_repeating(self, log, allow_redo=False):
        rounds = [m for m in log if "から直しの工程を足して続けます" in m]
        stalled = [m for m in log if "進みが止まったので" in m]
        unfinished = [m for m in log if "途中の絵として保存します" in m]
        self.assertEqual(stalled, [], "最後の検品の崩れが直らず、進みが止まった所で描き終えた")
        self.assertEqual(unfinished, [], "検品を通らないまま途中の絵として描き終えた")
        self.assertIn("描きました", self.said, self.said)
        # 同じ直しを同じ崩れで 2 回出さない（直しが崩れを消せていれば、同じ崩れの直しは 1 回で済む）
        if allow_redo:
            # 見張りが出力を捨てて工程へ戻ったときは、戻った工程で同じ直しをもう 1 回だけ掛けてよい（捨てた出力の直しは残らない）
            cut = max((k for k, m in enumerate(log) if "新しく出たので" in m), default=-1)
            log = log[cut + 1:]
        mends = [re.sub(r"^工程 \d+/\d+", "", m) for m in log if re.match(r"工程 \d+/\d+「[^」]*／直す", m)]
        repeated = sorted({m for m in mends if mends.count(m) > 1})
        self.assertEqual(repeated, [], f"同じ直しを同じ崩れで繰り返した（仕上げへ戻った回 {len(rounds)}）")
        return mends

    def test_pro_finish_reaches_complete_without_repeating(self):
        self.assert_finished_without_repeating(self.run_pro())

    def test_pro_finish_mends_a_lopsided_face_in_one_fix(self):
        """仕上げの「反転して見る」は、顔の囲みの中を道具で直し、1 回の直しで線の下まで下げる（B-412）。
        前は Pro に直す手が無く、残った崩れのまま最後の検品に残り続けた"""
        from atelier.ai import phase_tools as pt
        fixes = []
        log = self.run_pro(one_ear=True, fixes=fixes)
        mends = self.assert_finished_without_repeating(log)
        self.assertTrue(any("反転して見る" in m for m in mends), mends)
        used = [f for f in fixes if f[2]]
        self.assertEqual(len(used), 1, fixes)
        before, after, px = used[0]
        self.assertGreater(before, pt.FLIP_MOST)
        self.assertLessEqual(after, pt.FLIP_MOST * pt.FLIP_TARGET)
        self.assertFalse(any("線画の線が消えたので" in m for m in log), "顔の直しが線を消し、仕上げの出力ごと捨てられた")

    def test_pro_finish_does_not_redo_a_fix_the_line_guard_threw_away(self):
        """出口の線の見張りが仕上げの出力を捨てたら、線の消えた所を直しの側へ渡し、次の直しで同じ所の線を消さない。
        前は仕上げへ戻って同じ直しを同じ所に掛け、同じ線を消して捨てるのを繰り返した（輪）"""
        log = self.run_pro(one_ear=True, fixes=[], lighten=True)
        thrown = [m for m in log if "線画の線が消えたので" in m]
        self.assertLessEqual(len(thrown), 1, thrown)
        self.assert_finished_without_repeating(log)

    def test_pro_finish_mends_a_broken_hand_that_the_check_reports(self):
        """仕上げの検品が手の崩れを出したら、手の囲みの中を手本（土台）へ戻す直しが実際に動き、測り直した検品が崩れを外す。
        直しは 1 回で、囲みの中の土台との差を崩れの境の下まで下げる（B-412 で足した直す手を、検品の出す崩れで動かす）"""
        hands = []
        log = self.run_pro(hands=hands)
        self.assert_finished_without_repeating(log)
        checks = [h[1] for h in hands if h[0] == "check" and h[1] is not None]
        # 仕上げで手を崩した後の直しだけを数える（下塗りの出口の見張りが手の囲みを戻すのは、別の工程の直し）
        smeared_at = next(k for k, h in enumerate(hands) if h[0] == "smear")
        fixes = [h for h in hands[smeared_at:] if h[0] == "fix" and h[3]]
        self.assertTrue(any(g > HAND_GAP for g in checks), f"検品が手の崩れを 1 度も出していない: {checks}")
        self.assertEqual(len(fixes), 1, fixes)
        _fix, before, after, _n = fixes[0]
        self.assertGreater(before, HAND_GAP)
        self.assertLessEqual(after, HAND_GAP)
        self.assertLessEqual(checks[-1], HAND_GAP, f"直したあとの検品にまだ手の崩れが出ている: {checks}")

    def test_pro_finish_does_not_redo_a_fix_that_broke_a_hand(self):
        """直しや工程が手を壊したとき、壊した理由（壊れた手の囲み）を渡し、その囲みだけを前の絵へ戻して採る（B-421）。
        顔を直すたびに手を崩す道具でも、顔の直しは 1 回で済む。前は直しごと捨てて同じ直しを掛け直し、同じ所を同じに壊して捨て、
        直せた顔の崩れまで残して「進みが止まった」で未完成になった"""
        hands, fixes = [], []
        log = self.run_pro(one_ear=True, fixes=fixes, hands=hands, smear="flip")
        self.assertFalse(any("が壊れたので、直す前の絵に戻します" in m for m in log))
        self.assertTrue(any("の囲みだけを、直す前の絵へ戻しました" in m for m in log), log[-20:])
        self.assertFalse(any("形・数の崩れが新しく出たので" in m and "仕上げ" in m for m in log))
        self.assertEqual(len([f for f in fixes if f[2]]), 1, fixes)
        self.assert_finished_without_repeating(log)

    def test_pro_finish_keeps_lines_the_guard_saw_lost_in_a_thrown_output(self):
        """囲めない形・数の崩れ（物の重複）で形・数の見張りが仕上げの出力を捨てたとき、その出力で消えていた線も直しの側へ渡し、
        戻った仕上げの同じ直しでは、その線を残して直す（keep_guarded_lines が窓の経路で働く）。線の見張りはもう捨てない"""
        log = self.run_pro(one_ear=True, fixes=[], lighten=True, duplicate=True)
        self.assertTrue(any("形・数の崩れが新しく出たので" in m for m in log), "物の重複で仕上げが捨てられていない")
        self.assertTrue(any("前の絵の線と形を残します" in m for m in log), "戻った仕上げの直しで、捨てた理由の線が当たっていない")
        self.assertFalse(any("線画の線が消えたので" in m for m in log))
        self.assertFalse(any("線画の線が消えた所" in m for m in log), "線を残さずに直し、出口で戻すことになった")
        self.assert_finished_without_repeating(log, allow_redo=True)

    def test_pro_shape_guard_puts_back_only_the_broken_hand_and_keeps_the_stage(self):
        """細部の筆が手の囲みを小さく崩したとき、出口の形・数の見張りは、捨てる理由（新しく崩れた手の囲み）だけを工程の入り口の絵へ
        戻して測り直し、1 回で通して細部の出力を採る（窓の経路で通す）。前は囲みの縁の 1 画素の輪を半分しか戻さず（差 13.5 → 4.8）、
        細部の出力を捨てて細部へ戻った"""
        hands = []
        log = self.run_pro(hands=hands, smear="detail")
        self.assertTrue(any(h[0] == "smear" for h in hands), "細部の筆が手を崩していない（試験の組み立て）")
        self.assertFalse(any("「細部」で形・数の崩れが新しく出たので" in m for m in log))
        self.assertTrue(any("「細部」で新しく崩れた所" in m and "入り口の絵へ戻しました" in m for m in log), log[-20:])
        self.assert_finished_without_repeating(log)

    def test_pro_redone_stage_keeps_the_hand_box_the_shape_guard_threw_away(self):
        """囲めない崩れ（物の重複）と手の崩れが同じ細部の出力に出て、形・数の見張りが出力を捨てたとき、捨てた手の囲みを覚えて
        戻った細部の筆に当て、同じ囲みを崩さない（窓の経路で通す）。戻った細部の出口では、もう手の囲みを戻さずに通る"""
        hands = []
        log = self.run_pro(hands=hands, smear="detail", duplicate=True)
        thrown = [k for k, m in enumerate(log) if "「細部」で形・数の崩れが新しく出たので" in m]
        self.assertEqual(len(thrown), 1, [log[k] for k in thrown])
        after = log[thrown[0] + 1:]
        self.assertTrue(any("「細部」の出口の見張りが前に捨てた所" in m for m in after), after[:20])
        self.assertFalse(any("「細部」で新しく崩れた所" in m for m in after), "戻った細部の筆に、捨てた囲みが当たっていない")
        self.assert_finished_without_repeating(log, allow_redo=True)


class FinishToolsTest(unittest.TestCase):
    def lopsided(self):
        im = Image.new("RGB", (128, 192), "white")
        d = ImageDraw.Draw(im)
        d.ellipse([40, 10, 90, 60], fill=(240, 205, 185))
        d.rectangle([44, 14, 64, 56], fill=(120, 90, 80))                # 片側だけ暗い（歪んで見える顔）
        d.ellipse([70, 25, 80, 33], outline=(20, 20, 20), width=2)       # 右の目の線
        return im, (40, 10, 90, 60)

    def test_symmetrize_face_brings_the_whole_box_under_the_line_and_keeps_lines(self):
        import numpy as np
        from atelier.ai import phase_tools as pt
        im, box = self.lopsided()
        self.assertGreater(pt.flip_view(im, box)["asym"], pt.FLIP_MOST)
        out, n, after = pt.symmetrize_face(im, box)
        self.assertLessEqual(after, pt.FLIP_MOST * pt.FLIP_TARGET)
        self.assertEqual(pt.flip_view(out, box)["asym"], after)
        diff = (np.asarray(out) != np.asarray(im)).any(axis=2)
        self.assertEqual(int(diff.sum() - diff[10:60, 40:90].sum()), 0, "囲みの外を変えた")
        lines_lost = (pt.luminance(im) < 80) & ~(pt.luminance(out) < 80)
        self.assertEqual(int(lines_lost.sum()), 0, "顔の線を薄めた")

    def test_restore_from_reference_changes_only_boxes_and_keeps_lines(self):
        import numpy as np
        from atelier.ai import phase_tools as pt
        ref = Image.new("RGB", (96, 96), (200, 180, 160))
        cur = ref.copy()
        d = ImageDraw.Draw(cur)
        d.rectangle([20, 20, 50, 50], fill=(90, 160, 60))                # 崩れた所（手本と違う色）
        d.line([20, 35, 50, 35], fill=(10, 10, 10), width=2)             # 線
        out, n = pt.restore_boxes_from_reference(cur, ref, [(18, 18, 53, 53)])
        a, c = np.asarray(out, np.int16), np.asarray(cur, np.int16)
        self.assertGreater(n, 0)
        inside = np.zeros((96, 96), bool)
        inside[18:53, 18:53] = True
        self.assertEqual(int(((a != c).any(axis=2) & ~inside).sum()), 0, "囲みの外を変えた")
        broken = (np.abs(c - np.asarray(ref, np.int16)).max(axis=2) > 24) & (pt.luminance(cur) >= 80)
        left = broken & (np.abs(a - np.asarray(ref, np.int16)).max(axis=2) > 24)
        self.assertLess(int(left.sum()), int(broken.sum()) * 0.1, "1 回で崩れの画素の 9 割を戻せていない")
        self.assertEqual(int(((pt.luminance(cur) < 80) & ~(pt.luminance(out) < 80)).sum()), 0, "線を薄めた")


    def test_line_lost_marks_only_the_lost_lines_and_keep_lines_puts_them_back(self):
        """出口の線の見張りが捨てた理由（線の消えた所）は、消えた線の芯だけを指す。その所だけを入り口の線へ戻すと、
        線の残る割合は入り口と同じに戻り、ほかの画素（工程が描いた色）は 1 画素も変わらない"""
        import numpy as np
        from atelier.ai import phase_tools as pt
        line = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(line).line([10, 48, 86, 48], fill=(0, 0, 0), width=2)
        ImageDraw.Draw(line).line([48, 10, 48, 86], fill=(0, 0, 0), width=2)
        before = line.copy()
        after = before.copy()
        d = ImageDraw.Draw(after)
        d.rectangle([60, 40, 90, 56], fill=(230, 200, 180))      # 右の横線を色で塗りつぶした（線が消えた）
        d.rectangle([5, 5, 20, 20], fill=(120, 160, 220))        # 線の無い所の色（工程が描いた物）
        lost = pt.line_lost(line, before, after)
        self.assertGreater(int(lost.sum()), 0)
        self.assertFalse(lost[:, :55].any(), "消えていない線まで消えた所にした")
        self.assertLess(pt.line_kept(line, after), pt.line_kept(line, before) - 0.03)
        out, n = pt.keep_lines_at(after, before, lost)
        self.assertGreater(n, 0)
        self.assertGreaterEqual(pt.line_kept(line, out), pt.line_kept(line, before) - 0.03)
        changed = (np.asarray(out) != np.asarray(after)).any(axis=2)
        self.assertFalse((changed & ~pt._dilate(lost, 1)).any(), "消えた線の所の外を変えた")
        self.assertEqual(out.getpixel((10, 10)), (120, 160, 220))


if __name__ == "__main__":
    unittest.main()
