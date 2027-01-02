"""Pro の画質の順: 原画の直しは仕上げの前まで標準の画質で描き、仕上げの始めに 1 度だけ高画質にする。

前はどの直しも 1.5 倍に広げて描き、本物の模型で 1 歩が 7.3 秒から 47 秒になって、直しが描画の時間の 8 割を占めた（B-873）。
"""
import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases, source_polish  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
SKIN = (240, 200, 180)
FACE = {"nose": (128, 90), "left_eye": (148, 75), "right_eye": (108, 75), "left_ear": (165, 80), "right_ear": (91, 80)}
HAND, FACE_BOX, BODY = (190, 60, 230, 100), (90, 40, 166, 140), (128, 300)
FOOT = (100, 272, 156, 328)   # 胴の印を囲む枠。崩れを 1 つずつ見つける検品の回だけ、足として返す
SLOW = (202, 72, 218, 88)     # 少しずつ直る手の、描き直しで変わる所（手の枠の中）
OUTSIDE = (210, 130)          # 手の枠の外に足した物の印。手の囲みを 2 段広げて戻すと消える所に置く
FAINT = [(30, 170 + 20 * k) for k in range(10)]   # 元の絵の薄い点（瞳の点やまつ毛の先の代わり）。平らな背景に置く
DOTS = [(50, 160 + 18 * k) for k in range(12)]    # 描き込みが平らな背景に足した点（汚れ）


def marked(image, at):
    """そこに、広げて描き込んだ印があるか（色みは元の絵に戻るので、明るさの差で見る）"""
    x, y = at
    here, beside = (sum(image.getpixel(p)) for p in ((x, y), (x + 16, y)))
    return abs(here - beside) > 60


def slow_left(image):
    """あと何回、描き直しで軽くなるか。手の中の色（1 回ごとに 8 ずつ暗くなる）で数える"""
    return min(2, max(0, 2 - round((SKIN[0] - image.convert("RGB").getpixel(SLOW[:2])[0]) / 8)))


def run(spoil=None, before_polish=None, stop_at=None, cannot=False):
    """Pro を流す。返すのは（広げる倍率の上限と強さの一覧, 元の絵の一覧, 工程の知らせ, 記録）"""
    calls, bases, said, new, repaired = [], [], [], threading.Event(), threading.Event()

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((70, 30, 186, 150), fill=SKIN, outline=(60, 40, 40), width=3)
            draw.ellipse(HAND, fill=SKIN, outline=(60, 40, 40), width=3)
            draw.rectangle((80, 150, 176, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            if spoil == "jitter":   # 顔が動いたかを画素で確かめられるよう、目を描く
                for x, y in (FACE["left_eye"], FACE["right_eye"]):
                    draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(40, 30, 30))
            for x, y in FAINT if spoil == "darker" else ():
                draw.rectangle((x, y, x + 2, y + 2), fill=(120, 120, 120))
            return img

        def redraw(self, prompt, seed, image, mask, strength=0.45, on_step=None, clean=False, max_scale=None, sharp=False):
            calls.append((max_scale, strength, threading.current_thread().name, sharp))
            if strength != phases.POLISH:
                repaired.set()
                out = image.copy()
                if spoil == "slow" and slow_left(image):   # 描き直すたびに、手の中が少し変わる描き手
                    ImageDraw.Draw(out).rectangle(SLOW, fill=tuple(v - 8 for v in image.convert("RGB").getpixel(SLOW[:2])))
                return out
            if before_polish is not None:
                before_polish(on_step, said)
            out = image.convert("RGB")
            draw = ImageDraw.Draw(out)
            for x, y in ((128, 90), (210, 80), BODY) + ((OUTSIDE,) if spoil == "outside" else ()):   # 顔、手、胴（と、手の枠の外）
                draw.rectangle((x - 9, y - 9, x + 9, y + 9), fill=(120, 130, 240) if y != 300 else (190, 210, 250))
            for x, y in {"darker": FAINT, "dots": DOTS}.get(spoil, ()):   # 元の絵の点を濃くするだけの回と、点を足す回
                draw.rectangle((x, y, x + 2, y + 2), fill=(40, 35, 35))
            new.set()
            done = Image.composite(out, image, mask)
            if spoil == "narrow":   # メモリの予算で、広げる倍率が下がった描き手
                done.scale, done.widened = 1.25, False
            if (spoil or "").startswith("waver"):   # 縮める前の絵も返す描き手
                done.large = done.resize((SIZE[0] * 2, SIZE[1] * 2))
            if spoil == "flat":     # 描いてみたら、広げられずに同じ大きさで描いた描き手
                done.scale, done.widened = 1.0, False
            return done

    class Checks(Clean):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"] if spoil == "request" and new.is_set() else [], "extra": [], "read": []}

        @staticmethod
        def points(image):
            # jitter: 絵のどこかが描き込みで変わると、動いていない顔の目と鼻の点が、目の間の 0.35 倍だけ動いて読まれる検品
            off = 14 if spoil == "jitter" and marked(image, BODY) else 0
            return {"readable": True, "points": {k: (x + off, y - off) if k in ("left_eye", "right_eye", "nose") else (x, y)
                                                 for k, (x, y) in FACE.items()}}

        @staticmethod
        def hands(image, prompt):
            # one_by_one: 描き込みの印が残っている手・顔・足のうち、最初の 1 つだけを崩れと読む検品
            first = next((k for k, at in (("hand", (210, 80)), ("face", (128, 90)), ("foot", BODY)) if marked(image, at)), None) \
                if spoil == "one_by_one" else None
            worse = (["左手: 指が 6 本ある"] if spoil == "hand" and marked(image, (210, 80)) or first == "hand"
                     or spoil == "outside" and (marked(image, (210, 80)) or marked(image, OUTSIDE))   # 枠の外に足された指を数える検品
                     or spoil == "nervous" and marked(image, (128, 90))   # 離れた顔が変わっただけで、手の読みが変わる検品
                     or spoil == "source" and not repaired.is_set() or spoil == "stubborn" else [])
            if spoil == "slow":   # 2 回目までの描き直しで指摘が 1 つずつ減り、あとは何度描いても同じ指摘が残る手
                worse = ["左手: 指が 6 本ある", "左手: 親指が無い", "左手: 爪が無い"][:1 + slow_left(image)]
            if (spoil or "").startswith("waver") and marked(image, (210, 80)):   # 縮めた絵では、描き込んだ手の指を数え切れない検品
                worse = ["指を数えられない（切った線ごとに数が揺れる（3 本と同じ線が 1 本））"]
            if image.size != SIZE and spoil != "stubborn":   # 描いた大きさの絵の読み
                wide = ["指が足りない（3 本。4 本のはず）"] if spoil == "waver_short" else []
                return {**CLEAN_HAND, "readable": True, "bad": wide, "faces": [],
                        "hands": [{"box": tuple(2 * v for v in HAND), "seen": True, "bad": wide}]}
            face, foot = (["顔: 目の形が崩れている"] if first == "face" else []), (["右足: 指が 6 本ある"] if first == "foot" else [])
            return {**CLEAN_HAND, "readable": True, "bad": worse + face + foot, "hands": [{"box": HAND, "seen": True, "bad": worse}],
                    "faces": [{"box": FACE_BOX, "seen": True, "bad": face}],
                    **({"feet": [{"box": FOOT, "seen": True, "bad": foot}]} if spoil == "one_by_one" else {})}

    painter = Painter()
    if cannot or spoil == "cannot":   # メモリの予算で、絵を広げて描けないと見積もる描き手
        painter.redraw_enlarges = lambda size: False

    def say(message):
        said.append(message)
        if stop_at is not None and stop_at in message:
            painter.stop = True

    with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
        out = pro_stop.draw(painter, "1girl, solo, red scarf", 7, SIZE, Path(d) / "s", checks=Checks, prefer_quality=True,
                            say=say, on_base=bases.append)
    return calls, bases, said, out


def polish_of(out):
    return next(row["numbers"]["polish"] for row in out["phases"] if row["phase"] == "仕上げ")


class SourcePolishTest(unittest.TestCase):
    def test_repairs_stay_at_the_standard_size_and_one_pass_is_enlarged_beside_the_later_stages(self):
        def hold(_on_step, said):   # ハイライトまで進むのを待つ。工程が高画質の計算を待っていたら、ここで時間切れになる
            for _ in range(2400):
                if any("ハイライト" in m for m in said):
                    return
                threading.Event().wait(0.05)
            raise AssertionError("高画質の計算が済むまで、前の工程が止まっていた")

        calls, bases, said, out = run("source", before_polish=hold)   # 元の絵の手が崩れていて、直しが 1 回要る
        enlarged = [c for c in calls if c[0] is None]
        self.assertEqual([(c[1], c[3]) for c in enlarged], [(phases.POLISH, True)], calls)   # 線を保つ拡大で、弱く 1 回だけ
        self.assertEqual(enlarged[0][2], "source-polish")
        repairs = [c for c in calls if c not in enlarged]
        self.assertTrue(repairs and all(c[0] == 1.0 and not c[3] for c in repairs), calls)
        for at in ((128, 90), (210, 80), BODY):
            self.assertTrue(marked(bases[-1], at), (at, polish_of(out)))
        self.assertTrue(polish_of(out)["taken"])

    def test_a_hand_the_standard_size_cannot_mend_gets_one_enlarged_try(self):
        """標準の画質で崩れが残った手だけを、1 回だけ広げて描き直す。直った手には掛けない。小さい手は、広げない描き直しを強さを替えて
        繰り返さない（本物の回で 22 回のうち 1 回しか採れなかった）。大きい手は、今まで通り強さを少しずつ上げてから広げる"""
        strength, wide = phases.WIDE_FIX
        for most, plain in ((phases.SMALL_HAND, phases.FIXES[:1]), (1, phases.FIXES)):
            with patch.object(phases, "SMALL_HAND", most):
                calls = run("stubborn")[0]
            self.assertEqual([(1.0, v) for v in plain] + [(wide, strength)], [c[:2] for c in calls][:len(plain) + 1])
            self.assertEqual(1, len([c for c in calls if c[0] == wide]), calls)
        self.assertEqual([], [c for c in run("source")[0] if c[0] == wide])

    def test_a_small_hand_keeps_the_strength_that_works(self):
        """採れた強さは、軽くなるあいだアタリの中で種を替えて続ける。線画の工程に回すと、引き直した線の段差で、良くなった手ごと捨てられた"""
        strength, wide = phases.WIDE_FIX
        calls, _bases, said, _out = run("slow")
        first = phases.FIXES[0]
        told = [s for s in said if s.startswith("アタリ: 元の絵") or "元の絵の手を" in s]
        self.assertEqual([(1.0, first)] * 3 + [(wide, strength)], [c[:2] for c in calls][:4], told)
        self.assertIn("アタリ: 元の絵を 2 か所直しました", said)
        self.assertEqual([], [s for s in said if s.startswith("線画の元の絵の手を")])

    def test_a_machine_that_cannot_enlarge_does_not_draw_the_same_size_twice(self):
        """メモリが足りず広げられない機械では、広げる番を同じ大きさで描かない。小さい手は、初めと一番強い描き直しだけにする"""
        calls = run("stubborn", cannot=True)[0]
        self.assertEqual([(1.0, phases.FIXES[0]), (1.0, phases.FIXES[-1])], [c[:2] for c in calls][:2])
        self.assertEqual([], [c for c in calls if c[0] == phases.WIDE_FIX[1]])

    def test_the_timed_painter_of_the_bench_gets_the_standard_size_too(self):
        """本物の模型の台が包んだ描き手にも、標準の画質の指定が届く（届かないと、アプリと違う時間を測る）"""
        from atelier.bench.continued import Timed

        class Painter:
            def redraw(self, image, on_step=None, max_scale=None):
                return max_scale
        wrapped = phases._Replayed(Timed(Painter()))
        wrapped.draft_scale()
        self.assertEqual(wrapped.redraw("絵"), 1.0)

    def test_the_model_draws_over_the_sharp_enlargement_and_falls_back_without_it(self):
        from atelier.ai.engine import hires_inpaint
        img, mask, seen = Image.new("RGB", (64, 96), (200, 0, 0)), Image.new("L", (64, 96), 255), []

        def run(base, _mask):
            seen.append((base.size, base.getpixel((40, 40))))
            return base
        sharp = hires_inpaint(img, mask, run, 1.5, lambda im, size: Image.new("RGB", size, (0, 200, 0)))
        plain = hires_inpaint(img, mask, run, 1.5, lambda im, size: None)   # 拡大の部品を取れない
        self.assertEqual([((96, 144), (0, 200, 0)), ((96, 144), (200, 0, 0))], seen)
        self.assertEqual([(sharp.scale, sharp.widened), (plain.scale, plain.widened)], [(1.5, True), (1.5, False)])

    def test_the_record_says_how_far_the_pass_was_really_enlarged(self):
        """メモリの予算で倍率が下がった回と、線を保つ拡大を使えなかった回を、描いたあとから見分けられる"""
        log = polish_of(run("narrow")[3])
        self.assertEqual((log.get("scale"), log.get("widened")), ([1.25], [False]), log)
        self.assertNotIn("scale", polish_of(run()[3]))   # 倍率を返さない描き手の回には、作った値を書かない

    def test_a_machine_that_cannot_enlarge_does_not_run_or_take_the_pass(self):
        """絵を広げて描けない機械（メモリの予算で 1.0 倍まで下がる）では、描き込みを始めず、描いてしまった回も採らない。
        本物の模型で同じ大きさのまま描き込むと、絵は細かくならず、目・取っ手・手すりの受けの形が変わった（B-888）"""
        calls, _bases, said, out = run("cannot")
        log = polish_of(out)
        self.assertEqual([c for c in calls if c[1] == phases.POLISH], [], "広げて描けないのに、描き込みを始めた")
        self.assertEqual((log["taken"], log["kept"], log["seconds"]), (False, [phases.POLISH_FLAT], []), log)
        self.assertEqual(len([m for m in said if "広げて描けない" in m]), 1, said)
        _calls, bases, _said, out = run("flat")
        log = polish_of(out)
        self.assertEqual((log["taken"], log["kept"], log.get("scale")), (False, [phases.POLISH_FLAT], [1.0]), log)
        self.assertFalse(any(marked(b, (128, 90)) for b in bases), "広げずに描いた絵を原画にした")

    def test_a_hand_the_enlarged_pass_broke_keeps_its_repaired_shape(self):
        calls, bases, _said, out = run("hand")
        self.assertEqual(len([c for c in calls if c[0] is None]), phases.POLISH_TRIES, "広げて描くのは決めた回数だけ")
        self.assertFalse(marked(bases[-1], (210, 80)), "崩れた手を採った")
        self.assertTrue(marked(bases[-1], (128, 90)), polish_of(out))
        self.assertEqual(bases[-1].getpixel((210, 80)), SKIN, "残すと決めた手を変えた")

    def test_a_hand_is_counted_at_the_size_it_was_drawn(self):
        """縮めた絵で指の数が揺れた高画質の手は、描いた大きさの読みで採否を決める。採った手は、筆で描いたあとも崩れに戻さない（B-905）"""
        _calls, bases, said, out = run("waver")
        self.assertTrue(marked(bases[-1], (210, 80)), polish_of(out))
        self.assertEqual([m for m in said if "数が揺れる" in m], [], "採った手を、あとの検品で崩れに戻した")
        _calls, bases, _said, out = run("waver_short")
        self.assertFalse(marked(bases[-1], (210, 80)), "描いた大きさでも指の足りない手を採った")
        self.assertEqual(bases[-1].getpixel((210, 80)), SKIN)

    def test_every_broken_part_is_put_back_and_read_again_before_deciding(self):
        """崩れた手・顔・足を 1 つずつ見つける検品でも、全部を元の絵に戻して測り直してから採否を決める。前は 3 回で打ち切り、
        3 つ目を戻す前の読みで「崩れた」と決めて、描き込みを丸ごと捨てた（B-888）"""
        _calls, bases, _said, out = run("one_by_one")
        log = polish_of(out)
        self.assertTrue(log["taken"], log)
        self.assertEqual([part[0] for part in log["put_back"]], ["hand", "face", "foot"], log)
        self.assertNotIn("broken", log)
        for at in ((210, 80), (128, 90), BODY):
            self.assertFalse(marked(bases[-1], at), f"崩れと読んだ所 {at} を採った")

    def test_a_part_still_read_broken_after_it_is_put_back_gets_a_wider_ring(self):
        """枠の中を元の絵に戻しても崩れと読まれる手は、囲みを広げて戻す。描き込みが手の枠の外に足した物は、枠の中を戻しただけでは
        消えない。前は、戻した手が崩れと読まれたら、ほかの良くなった所ごと描き込みを捨てた（B-888）"""
        _calls, bases, _said, out = run("outside")
        log = polish_of(out)
        self.assertTrue(log["taken"], log)
        self.assertEqual([(part[0], part[3]) for part in log["put_back"]], [("hand", r) for r in phases.POLISH_REACH], log)
        self.assertFalse(marked(bases[-1], (210, 80)) or marked(bases[-1], OUTSIDE), "崩れと読んだ手か、その外に足された物を採った")
        self.assertTrue(marked(bases[-1], (128, 90)), "良くなった顔まで捨てた")

    def test_a_face_whose_points_wobble_but_whose_pixels_stay_is_not_read_as_moved(self):
        """体の点の読みが揺れただけの顔を「動いた」と数えない。本物の模型の描き込みで、1 画素も動いていない顔の目と鼻の点が
        7〜11 画素動いて読まれた。前は、点が動いた顔を戻しても点の読みは揺れたままで、描き込みを丸ごと捨てた（B-888）"""
        _calls, bases, _said, out = run("jitter")
        log = polish_of(out)
        self.assertTrue(log["taken"], log)
        self.assertNotIn("put_back", log)
        self.assertTrue(marked(bases[-1], (128, 90)) and marked(bases[-1], (210, 80)), "動いていない顔か手を、元の絵に戻した")

    def test_a_shape_that_slid_or_was_redrawn_is_read_as_moved_and_the_same_shape_is_not(self):
        def face(shift=0, eyes=True, noise=0):
            im = Image.new("RGB", (200, 200), SKIN)
            draw = ImageDraw.Draw(im)
            draw.ellipse((30 + shift, 30, 170 + shift, 170), outline=(60, 40, 40), width=3)
            for x in (75, 125) if eyes else ():
                draw.ellipse((x - 8 + shift, 82, x + 8 + shift, 98), fill=(40, 30, 30))
            if not eyes:
                draw.rectangle((60, 60, 140, 140), outline=(40, 30, 30), width=4)
            if noise:
                grain = np.random.default_rng(3).integers(-noise, noise + 1, (200, 200, 3))
                im = Image.fromarray(np.clip(np.asarray(im, int) + grain, 0, 255).astype(np.uint8))
            return im
        box = (20, 20, 180, 180)
        self.assertFalse(source_polish.moved(face(), face(noise=6), box), "同じ形を、動いたと読んだ")
        self.assertFalse(source_polish.moved(face(), face(shift=source_polish.MOVED_MOST), box))
        self.assertTrue(source_polish.moved(face(), face(shift=6), box), "6 画素ずれた形を、同じ所と読んだ")
        self.assertTrue(source_polish.moved(face(), face(eyes=False), box), "別の形に描き替わった絵を、同じ形と読んだ")
        self.assertTrue(source_polish.moved(Image.new("RGB", (200, 200), SKIN), face(), box), "輪郭の無い枠は確かめられない")

    def test_a_part_that_stays_broken_however_wide_it_is_put_back_drops_the_pass_and_says_which(self):
        """囲みを広げきっても崩れと読まれる手があれば、描き込みは採らない。どの手を、何と読んで捨てたかを記録に残す"""
        _calls, bases, _said, out = run("nervous")
        log = polish_of(out)
        self.assertFalse(log["taken"], log)
        self.assertEqual(log["kept"], ["手・足・顔が崩れた"])
        self.assertEqual([part[:3] for part in log["broken"]], [["hand", list(HAND), "左手: 指が 6 本ある"]], log)
        self.assertFalse(any(marked(b, (128, 90)) for b in bases))

    def test_putting_one_part_back_leaves_the_other_kept_edges_where_they_were(self):
        """囲みを 1 つ戻しても、ほかの残す所の縁は広がらない。前は採る所の全体を縁から離し直し、戻すたびに縁が RIM ずつ広がった"""
        take, keep = np.ones((120, 120), bool), np.zeros((120, 120), bool)
        take[:, :30] = False        # 前から残している所
        keep[50:70, 80:100] = True  # 新しく戻す囲み
        got = source_polish.without(take, keep)
        self.assertTrue(got[:, 30:].sum() > 0 and got[:40, 30:36].all(), "前から残している所の縁が広がった")
        self.assertFalse(got[50:70, 80:100].any(), "戻す囲みを採った")
        self.assertFalse(got[60, 80 - source_polish.RIM], "戻した囲みの縁から離していない")
        self.assertTrue(got[60, 80 - source_polish.RIM - 2])
        self.assertIs(source_polish.without(take, np.zeros((120, 120), bool)), take)

    def test_marks_of_the_source_that_only_got_darker_do_not_drop_the_pass_but_added_dots_do(self):
        """元の絵の薄い点が濃くなっただけの描き込みは採り、平らな所に点を足した描き込みは採らない。前は、斑点の数の差で比べ、
        本物の模型の描き込みで、瞳の点やまつ毛の先が濃くなった分を汚れに数えた（上限 8 に対して 6。B-888）"""
        _calls, bases, _said, out = run("darker")
        log = polish_of(out)
        self.assertTrue(log["taken"], log)
        self.assertEqual(log["spots"], 0, log)
        self.assertTrue(all(sum(bases[-1].getpixel((x + 1, y + 1))) < 240 for x, y in FAINT), "濃くなった点を採っていない")
        log = polish_of(run("dots")[3])
        self.assertEqual((log["taken"], log["kept"]), (False, ["汚れが増えた"]), log)
        self.assertGreater(log["spots"], phases.SPECKS_MOST, log)

    def test_nothing_is_taken_when_the_asked_things_are_lost(self):
        _calls, bases, _said, out = run("request")
        self.assertFalse(any(marked(b, (128, 90)) for b in bases))
        self.assertFalse(polish_of(out)["taken"])

    def test_stopping_ends_the_side_pass_too(self):
        def slow(on_step, _said):
            while True:   # 止めると、次の 1 歩で終わる
                threading.Event().wait(0.02)
                on_step(1, 100)

        run(before_polish=slow, stop_at="「下塗り")
        self.assertFalse([t for t in threading.enumerate() if t.name == "source-polish"])

    def test_the_outline_of_a_kept_part_is_not_cut(self):
        """元の絵のまま残す手の輪郭線は、描き込んだ絵の輪郭が 2 画素ずれていても、半分だけ消えない"""
        def hand(shift, inner):
            im = Image.new("RGB", (160, 160), (200, 160, 130))
            box = [50 - shift, 50 - shift, 110 + shift, 110 + shift]
            ImageDraw.Draw(im).ellipse(box, fill=SKIN, outline=(60, 30, 30), width=3)
            if inner:
                ImageDraw.Draw(im).line([65, 80, 95, 80], fill=(60, 30, 30), width=3)
            return im
        old, new = hand(0, True), hand(2, False)
        labels = np.zeros((160, 160), np.int32)
        labels[(np.hypot(*(np.mgrid[:160, :160] - 80)) < 29)] = 1   # 部位分けの境は輪郭線の真ん中
        take, coarser = source_polish.finer_area(old, new, labels)
        self.assertEqual([1], coarser)
        got = np.asarray(source_polish.compose(old, new, take), int)
        rim = np.hypot(*(np.mgrid[:160, :160] - 80)) < 33
        self.assertLessEqual(np.abs(got - np.asarray(old, int))[rim].max(), 8)

    def test_a_part_that_lost_fineness_keeps_the_source(self):
        rng = np.random.default_rng(1)
        a = Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8))
        soft = a.resize((16, 16)).resize((64, 64))
        labels = np.zeros((64, 64), int)
        labels[:, 32:] = 1
        half = Image.fromarray(np.where(labels[..., None] == 1, np.asarray(soft), np.asarray(a)))
        take, coarser = source_polish.finer_area(a, half, labels)
        self.assertEqual(coarser, [1])
        self.assertTrue(np.array_equal(np.asarray(source_polish.compose(a, soft, take))[:, 40:], np.asarray(a)[:, 40:]))


if __name__ == "__main__":
    unittest.main()
