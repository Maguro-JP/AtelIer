"""マージの前の見比べ（scripts/no_worse.py）の比べ方を、答えの分かる小さな絵で確かめる。

止める物は「前の版より悪くなった塊」。絵全体の数字が良くなっていても塊を見つけること、同じ絵・線の 1 画素のずれ・影の線の整理では
止めないこと、認める記録が名指しした塊にしか効かないことを見る。工程を流す所は Actions の no-worse の段が本物の絵で通す。"""
import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import no_worse as nw  # noqa: E402

SIZE = (400, 400)
WALL, SHELF, CLOTH, BELT = (225, 215, 200), (120, 80, 50), (150, 150, 158), (225, 60, 55)


def room():
    """壁に、棚の板と、赤い帯の隣の灰の布"""
    im = Image.new("RGB", SIZE, WALL)
    d = ImageDraw.Draw(im)
    d.rectangle((60, 80, 340, 110), fill=SHELF)
    d.rectangle((60, 250, 200, 330), fill=CLOTH)
    d.rectangle((200, 250, 340, 330), fill=BELT)
    return im


def ink(*lines, width=2):
    im = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(im)
    for line in lines:
        d.line(line, fill=(20, 20, 20), width=width)
    return im


TOP, UNDER, LEFT = (60, 80, 340, 80), (60, 110, 340, 110), (60, 250, 60, 330)


def kinds(source, old, new, stage):
    return [b["種類"] for b in nw.compare(source, old, new, stage)[1]]


class CompareTest(unittest.TestCase):
    def test_same_pictures_pass(self):
        self.assertEqual(nw.compare(room(), ink(TOP), ink(TOP), "線画"), ({}, []))

    def test_lost_edge_is_found_even_when_more_lines_are_gained(self):
        """板の下の辺が消えたら、別の所の線が増えて、縁に線がある割合が上がっていても止める"""
        numbers, found = nw.compare(room(), ink(UNDER), ink(TOP, LEFT, (200, 250, 200, 330), (340, 250, 340, 330)), "清書")
        before, after = numbers["強い縁に線がある割合"]
        self.assertGreater(after, before)
        self.assertEqual([b["種類"] for b in found], ["線が消えた"])
        x0, y0, x1, y1 = found[0]["場所"]
        self.assertTrue(x0 < 80 and x1 > 320 and 105 < y0 <= y1 < 116, found[0]["場所"])

    def test_lost_line_on_a_faint_edge_is_found(self):
        """本物の書斎の絵の、戸棚の板の下の辺。上の板と色が近く縁が弱いので、縁の下限を上げると見逃す"""
        source = Image.open(ROOT / "tests/fixtures/room-lines/library.jpg").convert("RGB")
        shelf, other = (594, 184, 640, 196), (100, 100, 100, 200)
        old, new = (Image.new("RGB", source.size, "white") for _ in range(2))
        for im, lines in ((old, (shelf, other)), (new, (other,))):
            for line in lines:
                ImageDraw.Draw(im).line(line, fill=(20, 20, 20), width=2)
        found = nw.compare(source, old, new, "清書")[1]
        self.assertEqual([b["種類"] for b in found], ["線が消えた"])
        self.assertTrue(590 < found[0]["場所"][0] < 605 and found[0]["場所"][2] > 630, found[0]["場所"])

    def test_moving_a_line_a_little_is_not_a_loss(self):
        self.assertEqual(kinds(room(), ink(UNDER), ink((60, 111, 340, 111)), "線画"), [])

    def test_dropping_a_line_with_no_edge_under_it_is_not_a_loss_and_adding_one_is_found(self):
        stray = (80, 180, 320, 180)
        self.assertEqual(kinds(room(), ink(TOP, stray), ink(TOP), "清書"), [])
        self.assertEqual(kinds(room(), ink(TOP), ink(TOP, stray), "清書"), ["元の絵に無い線が増えた"])

    def test_many_short_losses_in_one_place_are_found(self):
        """どれも短くて 1 本ずつは見逃す切れ目でも、狭い所に集まっていれば止める"""
        source = Image.new("RGB", SIZE, WALL)
        d = ImageDraw.Draw(source)
        marks = [(100 + 12 * i, 100 + 12 * j) for i in range(4) for j in range(4)]
        for x, y in marks:
            d.rectangle((x, y, x + 6, y + 6), fill=SHELF)
        self.assertEqual(kinds(source, ink(*[(x, y, x + 6, y) for x, y in marks]), ink(TOP), "線画")[:1], ["線がまばらに消えた"])

    def test_cloth_in_the_next_colour_is_found_even_when_the_mean_improves(self):
        """灰の布の一部が隣の帯の赤になったら、壁の色が良くなって平均が下がっていても止める"""
        source, old, new = room(), room(), room()
        for im, wall in ((old, (205, 190, 180)), (new, WALL)):
            px = im.load()
            for y in range(400):
                for x in range(400):
                    if px[x, y] == WALL:
                        px[x, y] = wall
        ImageDraw.Draw(new).rectangle((160, 260, 200, 300), fill=BELT)
        numbers, found = nw.compare(source, old, new, "下塗り")
        before, after = numbers["元の絵との色の差の平均"]
        self.assertLess(after, before)
        self.assertEqual([b["種類"] for b in found], ["色が元の絵から離れた"])
        self.assertGreater(found[0]["後の色"][0], found[0]["前の色"][0] + 50)

    def test_specks_are_found_and_jagged_borders_are_not(self):
        speckled, jagged = room(), room()
        for i in range(8):
            ImageDraw.Draw(speckled).rectangle((100 + 7 * (i % 4), 270 + 9 * (i // 4), 101 + 7 * (i % 4), 271 + 9 * (i // 4)), fill=(20, 20, 20))
            ImageDraw.Draw(jagged).rectangle((60, 252 + 9 * i, 61, 253 + 9 * i), fill=WALL)
        self.assertEqual(kinds(room(), room(), speckled, "影"), ["離れた点が増えた"])
        self.assertEqual(kinds(room(), room(), jagged, "影"), [])


class AcceptTest(unittest.TestCase):
    blob = {"絵": "room", "工程": "下塗り", "種類": "色が元の絵から離れた", "場所": [160, 260, 201, 301], "大きさ": 1600,
            "前の色": [150, 150, 158], "後の色": [225, 60, 55], "続く工程": ["影"]}
    row = {**blob, "理由": "帯の返しの裏地として赤く塗るようにした"}

    def test_only_the_named_blob_is_accepted_and_only_once(self):
        other = {**self.blob, "場所": [60, 80, 101, 121]}
        bad, good, idle = nw.judge([self.blob, dict(self.blob), other], [self.row])
        self.assertEqual((len(bad), len(good), idle), (2, 1, []))
        self.assertEqual(good[0]["理由"], self.row["理由"])

    def test_a_different_blob_at_the_same_place_is_not_accepted(self):
        for change in ({"大きさ": 2000}, {"工程": "影"}, {"種類": "離れた点が増えた"}, {"絵": "hall"}, {"後の色": [60, 60, 225]},
                       {"続く工程": ["影", "仕上げ"]}, {"前の色": self.blob["後の色"]}):   # 最後の 1 つは、マージのあとの次の変更
            with self.subTest(change):
                self.assertFalse(nw.accepts(self.row, {**self.blob, **change}))
        self.assertTrue(nw.accepts(self.row, {**self.blob, "続く工程": []}))

    def test_a_record_without_a_reason_or_a_place_stops(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "accepted.json"
            for change in ({"理由": ""}, {"理由": "変えた"}, {"場所": None}, {"大きさ": 0}):
                path.write_text(json.dumps([{**self.row, **change}]), encoding="utf-8")
                with self.subTest(change), self.assertRaises(SystemExit):
                    nw.read_accepted(path)
            path.write_text(json.dumps([self.row]), encoding="utf-8")
            self.assertEqual(nw.read_accepted(path), [self.row])


class RunTest(unittest.TestCase):
    """流せなかった絵を、悪化 0 件と数えない"""

    def run_main(self, old, new):
        """前の版と今の版の、工程の絵（None なら途中で落ちる）を渡して、終了コードを返す"""
        with TemporaryDirectory() as d:
            sides = []
            for i, pictures in enumerate((old, new)):
                place = Path(d) / str(i)
                place.mkdir()
                for stage, im in (pictures or {}).items():
                    im.save(place / f"{stage}.png")
                sides.append(RuntimeError("途中で落ちた") if pictures is None else (place, 1.0))
            with mock.patch.object(nw, "stages_of", side_effect=sides), mock.patch.object(nw, "tree_of"), \
                    mock.patch.object(nw, "_git", return_value="0" * 40), mock.patch.object(nw, "source_of", return_value=room()), \
                    mock.patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": ""}), redirect_stdout(StringIO()), \
                    mock.patch.object(sys, "argv", ["no_worse.py", "--pictures", "hall", "--report", str(Path(d) / "report")]):
                return nw.main()

    def test_only_a_finished_and_unharmed_picture_passes(self):
        good, bad = {"線画": ink(UNDER)}, {"線画": ink(TOP)}
        for old, new, code in ((good, good, 0), (good, bad, 1), (good, {}, 1), (good, None, 1), ({}, {}, 1), (None, None, 1),
                               (None, good, 0)):   # 最後の 1 つは、落ちる不具合を直した変更
            with self.subTest(old=old, new=new):
                self.assertEqual(self.run_main(old, new), code)


class PictureSetTest(unittest.TestCase):
    def test_pictures_and_records_are_readable(self):
        items = json.loads((nw.SET / "pictures.json").read_text(encoding="utf-8"))
        for name, item in items.items():
            for key in ("file", "fill", "ink"):
                if key in item:
                    self.assertTrue((ROOT / item[key]).is_file(), f"{name} の {key}")
        for f in nw.SET.iterdir():
            self.assertLessEqual(f.stat().st_size, 300_000, f.name)
        nw.read_accepted(nw.SET / "accepted.json")


if __name__ == "__main__":
    unittest.main()
