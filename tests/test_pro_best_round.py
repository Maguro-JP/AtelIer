"""Pro の仕上げは、直しで良くなる間は途中で諦めず、悪くなったら一番良かった絵を返す（atelier/ai/phases.py の again）。

無限ループを止める直しが、直せる崩れを残して早く終わったり、良い絵を捨てたりしないことを見る（B-680）。
崩れの重さは仕上げの筆が絵の画素に書き、偽の検品はその絵だけを見て答えるので、返した絵がどの回の物かが分かる"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, ImageDraw

from atelier.ai import finish_recipes, phase_dirt, phases, phase_tools as pt
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec

PLACE = (12, 15, 21, 25)


def written(image):
    """仕上げの筆が絵に書いた崩れの値。書かれていなければ None"""
    image = image.convert("RGB")
    for y in range(PLACE[1], PLACE[3] + 1):
        for x in range(PLACE[0], PLACE[2] + 1):
            r, g, b = image.getpixel((x, y))
            if (r, g) == (124, 17):
                return b
    return None


class ProBestRoundTest(TestCase):
    def finish(self, values, fall_at=None, angles=False, retry=False, words_at=None, broken_disk=False):
        """仕上げの筆の k 回目が values[k] の崩れを書く。fall_at 回目の筆で一度落とし、再開して続ける"""
        said, shown, rounds, strokes, fallen = [], [], [], [0], []
        finishes = [0]
        painter = Rec()
        painter.stop = False

        def say(message):
            said.append(message)
            if "直しの工程を足して続けます" in message:
                rounds.append(message)
                painter.stop = len(rounds) >= 14   # 終わらないときに試験を止めるためだけ

        def gap(image):
            v = 0 if angles else (written(image) or 0) / 100
            return {"readable": True, "gap": v, "max_gap": 0.0}

        def vanishing(image):
            v = written(image) if angles else None
            return {"readable": True, "angle": v / 10 if v else 90.0, "box": None}

        def brush(op, image, _source, **_kw):
            if op.key != "edges":
                return image, [], "not needed"
            if strokes[0] == fall_at and not fallen:
                fallen.append(True)
                raise RuntimeError("試験のための失敗")
            v = values[min(strokes[0], len(values) - 1)]
            strokes[0] += 1
            out = image.copy()
            ImageDraw.Draw(out).rectangle(PLACE, fill=(124, 17, v))
            return out, [object()], None

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(finish_recipes, "render_pass", side_effect=brush), \
                patch.object(pt, "restore_missing_lines", side_effect=lambda _line, after: (after, 0)), \
                patch.object(pt, "lines", side_effect=gap), patch.object(pt, "vanishing", side_effect=vanishing), \
                patch.object(phase_dirt, "admit", side_effect=lambda _before, after, **_: (after, [], {})):
            save = Image.Image.save

            def fail_to_save(image, path, *a, **kw):
                if broken_disk and "一番良い絵" in str(path):
                    raise PermissionError("試験のための失敗")
                return save(image, path, *a, **kw)

            def confirm(_i, name, _image, _row):
                finishes[0] += name == "仕上げ"
                return ("words", "blue hat") if name == "仕上げ" and finishes[0] == words_at else "go"

            def draw(**kw):
                return phases.draw(painter, "red apple, thick outline, oil painting", 7, (64, 96), Path(d) / "work", say=say,
                                   checks=Clean, prefer_quality=True, pause_key="best",
                                   on_preview=lambda im: shown.append(im.copy()),
                                   **({"confirm": confirm} if words_at else {}), **kw)
            try:
                with patch.object(Image.Image, "save", fail_to_save):
                    got = draw()
                if retry:
                    self.assertTrue(got["asked"])
                    got = draw(resume=True, ask=lambda *_a: phases.RETRY_FINAL)
            except pause_keep.Paused:
                self.assertTrue(fallen)
                got = draw(resume=True)
            row = got["phases"][-1]
            recorded = written(Image.open(row["image"])) if row.get("image") else None
        self.assertEqual(bool(fallen), fall_at is not None)
        self.assertEqual(shown[-1].convert("RGB").tobytes(), got["image"].convert("RGB").tobytes(), "窓の絵が返した絵と違う")
        return written(got["image"]), got, recorded

    def test_slowly_getting_better_is_not_given_up(self):
        """1 回りに 0.04 ずつしか縮まない途切れも、検品を通るまで直す"""
        value, got, _recorded = self.finish([95, 91, 87, 83, 79, 74])
        self.assertEqual((value, got["left"]), (74, []))   # 0.74 で検品を通る

    def test_a_round_without_progress_is_not_the_end(self):
        """軽くならない回が続いても、次の回で大きく直る絵を諦めない"""
        value, _got, _recorded = self.finish([95, 94, 96, 40])
        self.assertEqual(value, 40)

    def test_a_worse_round_gives_back_the_best_picture(self):
        """直しを足して悪くなったら、一番良かった絵を返す。窓・記録・残った崩れも、その絵に合わせる"""
        value, got, recorded = self.finish([98, 80, 97, 96, 98, 97, 99])
        self.assertEqual((value, recorded), (80, 80))
        self.assertTrue(any("0.8）" in f for f in got["left"]), got["left"])

    def test_the_best_picture_survives_pause_and_resume(self):
        """途中で止めて再開しても、止める前の一番良かった絵を返す"""
        value, _got, recorded = self.finish([98, 80, 97, 96, 98, 97, 99], fall_at=3)
        self.assertEqual((value, recorded), (80, 80))

    def test_perspective_getting_better_is_not_read_as_worse(self):
        """遠近の角度の差は大きいほど良い。良くなった絵を「重くなった」と読んで、前の絵へ戻さない"""
        value, got, _recorded = self.finish([15, 27, 39, 200], angles=True)
        self.assertEqual((value, got["left"]), (200, []))

    def test_words_added_midway_are_not_lost(self):
        """途中で足した言葉は、良い絵へ戻すときにも消えない。足した言葉を受けていない前の絵とは比べない"""
        _value, got, _recorded = self.finish([80, 95, 99, 97, 96, 98], words_at=3)
        self.assertIn("blue hat", got["request_words"])

    def test_asking_again_starts_counting_again(self):
        """保留のあと利用者がやり直しを選んだら、前の「進まなかった」の数えで諦めない"""
        value, got, _recorded = self.finish([80, 95, 95, 85, 84, 60], retry=True)
        self.assertEqual((value, got["left"]), (60, []))

    def test_a_disk_error_does_not_lose_the_picture(self):
        """良い絵へ戻すときに記録を書けなくても、描いた絵を返す"""
        value, _got, _recorded = self.finish([80, 95, 99, 97], broken_disk=True)
        self.assertEqual(value, 80)

    def test_numbers_that_get_better_weigh_less(self):
        """（）の数が大きいほど良い崩れ、正しい数に近いほど良い崩れは、良くなるほど軽い"""
        for text, worse, better in (("縮めると主役が目立たない（{}）", 2.0, 9.0), ("水に光が無い（明るさの広がり {}）", 3, 15),
                                    ("葉につやが無い（明るさの広がり {}）", 3, 15), ("遠近の収束が無い（線の角度の差 {} 度）", 1.5, 8.0),
                                    ("目の光が無い（{}）", 90, 180), ("骨組みが読めない（体の点 {}/17）", 3, 9),
                                    ("等身が外れている（{}）", 1.1, 1.8), ("等身が外れている（{}）", 13, 10),
                                    ("物の数が違う（{} 個、頼んだ物は 5 個）", 1, 4), ("調べた項目: 弦の数が違う（{}、調べた数は 6）", 2, 5),
                                    ("調べた項目: 縦横の比が違う（{}、調べた比は 2.5）", 1.0, 2.0),
                                    ("ゴミがある（{} 個）", 40, 4), ("地平線が傾いている（{} 度）", 9, 3)):
            with self.subTest(text=text):
                self.assertGreater(phases._severity([text.format(worse)]), phases._severity([text.format(better)]))

    def test_unread_and_more_flaws_always_weigh_more(self):
        """読めない骨組みは、読めた骨の崩れより重い。光の無い目が増えたら、前より明るくても重い"""
        for blind, n in [("骨組みが読めない（顔と両肩の点が読めません。体の点 {}/17）", n) for n in (9, 14, 16)] + \
                [("骨組みが読めない（体の点 {}/17）", n) for n in (0, 8, 9)]:
            self.assertGreater(phases._severity([blind.format(n)]),
                               phases._severity(["骨の長さの比が外れている（left_elbow 2.8）", "骨の長さの比が外れている（right_knee 3.5）"]))
            self.assertTrue(phases._broken_by_mend("手", {"by_item": {"骨組みの比": ["骨の長さの比が外れている（left_elbow 2.8）"]}},
                                                   {"by_item": {"骨組みの比": [blind.format(n)]}}))
        for one, two in ((0, 199), (120, 190), (150, 180)):
            self.assertTrue(phases._broken_by_mend("手", {"by_item": {"目の光": [f"目の光が無い（{one}）"]}},
                                                   {"by_item": {"目の光": [f"目の光が無い（{two}）"] * 2}}))
        ratio = "調べた項目: 縦横の比が違う（{}、調べた比は {}）"
        for before, after, want in (("0.50", "3.00", "1.5"), ("1.20", "1.90", "1.5"), ("0.55", "1.20", "0.75"), ("1.20", "0.50", "1.5")):
            self.assertTrue(phases._broken_by_mend("手", {"by_item": {"調べた項目": [ratio.format(before, want)]}},
                                                   {"by_item": {"調べた項目": [ratio.format(after, want)]}}), (before, after))
