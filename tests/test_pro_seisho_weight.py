"""清書で見つけた線の強弱の崩れを、清書の中で直しきり、清書の出口に残さないこと。

前は清書の確かめに線の強弱があるのに、清書の検品が測っている項目（covers）に線の強弱が入っていなかった。
確かめ直しで直ったと分かっても持ち越した崩れが外れず、清書の出口で「残った崩れ」になり、そのあと誰も測らないまま
最後の結果から黙って消えた。描き手と検品の流れは本物の Pro の道を通す（偽の描き手の細い線は、清書で線の強弱を求められる）"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atelier.ai import phases
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class BagInThickLines(Clean):
    """線が太った線の絵でだけ、頼みの一部か判断できない物（bag）を読む検品。本物のタガーの読みの揺れと同じ形"""

    @staticmethod
    def request(image, prompt):
        from atelier.ai import phase_tools as pt
        jitter = pt.line_like(image) and pt.outline_strong(image)
        return {"readable": True, "missing": [], "extra": ["bag"] if jitter else [], "read": [], "judged": False}


class BagRead(BagInThickLines):
    """新しく読んだ物を、直しの前後の読み比べに掛ける検品。compared は渡った語、changed は直しが描いたと答える語"""
    compared: list = []
    changed: list = []

    @classmethod
    def things_changed(cls, before, after, words, asked):
        cls.compared.append(list(words))
        return {"readable": True, "changed": [w for w in words if w in cls.changed]}


class MorePeople(BagRead):
    """線が太った絵で、物と一緒に人も増えたと読む検品"""

    @staticmethod
    def request(image, prompt):
        got = BagRead.request(image, prompt)
        return {**got, "people": ["2 人いる"] if got["extra"] else []}


class BagAndHand(BagInThickLines):
    """線が太った絵で、物の読みと一緒に手の崩れも出る検品"""

    @staticmethod
    def hands(image, prompt):
        from atelier.ai import phase_tools as pt
        got = Clean.hands(image, prompt)
        if pt.line_like(image) and pt.outline_strong(image):
            bad = ["右手: 指が 1 本足りない"]
            got.update(bad=bad, hands=[{"side": "right", "bad": bad, "box": (2, 2, image.width - 2, image.height - 2)}])
        return got


class ProSeishoWeightTest(unittest.TestCase):
    def _mended(self, checks):
        """線の太さだけの直しと見分けられない直し（only_thicker が偽）を、本物の Pro の流れに通す"""
        from atelier.ai import phase_tools as pt
        checks.compared = []
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(pt, "only_thicker", lambda *a: False):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=checks, prefer_quality=True, say=log.append, pause_key="weight")
        row = next(r for r in result["phases"] if r["phase"] == "清書")
        steps = [s for s in result["plan"] if s["phase"] == phases.NAMES.index("清書") and s.get("item") == "線の強弱"]
        self.assertTrue(any(s["kind"] == "mend" and s.get("changed") for s in steps), steps)
        return row, [s for s in steps if s.get("reverted")]

    def test_a_thing_the_mend_did_not_draw_does_not_throw_the_mend_away(self):
        """直しが描いていない物の読みが増えただけなら直しを採り、読まれた物は残った崩れに数えたままにする（B-760）"""
        row, reverted = self._mended(BagRead)
        self.assertIn(["bag"], BagRead.compared)
        self.assertFalse(reverted)
        counted = [str(f) for f in list(row.get("after") or []) + list(row.get("deferred") or [])]
        self.assertTrue(any("頼んでいない: bag" in f for f in counted), row)

    def test_a_thing_the_mend_drew_throws_the_mend_away(self):
        """直しが本当に物を描いた・人が増えた・読み比べられない直しは、今までどおり捨てる（B-760）"""
        with patch.object(BagRead, "changed", ["bag"]):
            self.assertTrue(self._mended(BagRead)[1])
        self.assertTrue(self._mended(MorePeople)[1])
        with patch.object(BagRead, "things_changed", lambda *a: {"readable": False, "changed": []}):
            self.assertTrue(self._mended(BagRead)[1])

    def test_things_are_compared_around_the_changed_pixels(self):
        """絵全体の読みの揺れは直しの責任にせず、変わった所の切り抜きでだけ読める物・消えた物は直しの責任にする（B-760）"""
        import numpy as np
        from PIL import Image, ImageDraw
        from atelier.qc import request_check as rc

        class Tagger:
            """赤い所の広さで hat を、絵全体では door の揺れを読む"""
            @staticmethod
            def vocabulary():
                return {"hat", "door"}

            @staticmethod
            def read(path, threshold=0.35):
                a = np.asarray(Image.open(path).convert("RGB")).astype(int)
                red = float(((a[..., 0] > 200) & (a[..., 1] < 80)).mean())
                dark = bool((a.max(-1) < 60).any())
                whole = a.shape[0] >= 600
                return {"hat": min(1.0, red * 12) if not whole else 0.0, "door": (0.41 if dark else 0.29) if whole else 0.05}
        base = Image.new("RGB", (400, 600), "white")
        line, hat = base.copy(), base.copy()
        ImageDraw.Draw(line).line((180, 60, 240, 90), fill="black", width=3)
        ImageDraw.Draw(hat).rectangle((180, 60, 240, 110), fill="red")
        with patch.object(rc, "_tagger", lambda fetch: Tagger), patch.dict("os.environ", {"ATELIER_CHECK": "on"}):
            self.assertEqual(rc.things_changed(base, line, ["door"])["changed"], [])
            self.assertEqual(rc.things_changed(base, hat, ["hat", "door"])["changed"], ["hat"])
            self.assertEqual(rc.things_changed(hat, base, ["red hat"])["changed"], ["red hat"])   # 消した物
            self.assertEqual(rc.things_changed(base, line, ["unknown thing"])["changed"], ["unknown thing"])   # 比べられない語
        two = base.copy()
        ImageDraw.Draw(two).rectangle((10, 10, 40, 40), fill="red")
        ImageDraw.Draw(two).rectangle((350, 550, 380, 580), fill="red")
        self.assertEqual(len(rc.changed_places(base, two)), 2)   # 離れた所は別の切り抜き
        self.assertEqual(rc.changed_places(base, base), [])

    def test_an_asked_thing_that_vanished_and_a_drawn_shape_are_the_mends_work(self):
        """頼んだ物が消えて、崩れには別の弱い語だけが出る直しと、語では読めない形を足した直しを、読みの揺れとして採らない（B-766）"""
        import numpy as np
        from PIL import Image, ImageDraw
        from atelier.qc import request_check as rc

        class Tagger:
            """赤い所があれば scarf、変わった所の切り抜きの青い所で tail を読む。indoors は少しだけ揺れる"""
            @staticmethod
            def vocabulary():
                return {"scarf", "red scarf", "indoors", "tail"}

            @staticmethod
            def read(path, threshold=0.35):
                a = np.asarray(Image.open(path).convert("RGB")).astype(int)
                red = bool(((a[..., 0] > 200) & (a[..., 1] < 80)).any())
                blue = bool(((a[..., 2] > 200) & (a[..., 1] < 80)).any()) and a.shape[0] < 600
                return {"scarf": 0.9 if red else 0.4, "red scarf": 0.9 if red else 0.5, "indoors": 0.3 if red else 0.38,
                        "tail": 0.7 if blue else 0.05}
        plain = Image.new("RGB", (400, 600), "white")
        ImageDraw.Draw(plain).rectangle((100, 200, 300, 500), outline="black", width=3)
        scarf, tail, arm, thick = (plain.copy() for _ in range(4))
        ImageDraw.Draw(scarf).rectangle((180, 60, 200, 70), fill=(255, 0, 0))
        ImageDraw.Draw(tail).rectangle((180, 60, 200, 70), fill=(0, 0, 255))
        ImageDraw.Draw(arm).line((300, 300, 380, 200, 390, 120), fill="black", width=3)
        ImageDraw.Draw(arm).line((300, 330, 390, 220, 398, 120), fill="black", width=3)
        ImageDraw.Draw(thick).rectangle((99, 199, 301, 501), outline="black", width=5)
        with patch.object(rc, "_tagger", lambda fetch: Tagger), patch.dict("os.environ", {"ATELIER_CHECK": "on"}):
            self.assertEqual(rc.things_changed(scarf, plain, ["indoors"])["changed"], [])
            self.assertEqual(rc.things_changed(scarf, plain, ["indoors"], "1girl, red scarf")["changed"], ["red scarf"])
            self.assertEqual(rc.things_changed(plain, scarf, ["indoors"], "1girl, red scarf")["changed"], [])   # 頼んだ物が読めるようになった
            self.assertEqual(rc.things_changed(plain, tail, ["indoors"], "1girl")["changed"], ["tail"])
        self.assertTrue(rc.shape_moved(plain, arm)["changed"])
        self.assertTrue(rc.shape_moved(arm, plain)["changed"])
        self.assertFalse(rc.shape_moved(plain, thick)["changed"])
        self.assertFalse(rc.shape_moved(plain, plain)["changed"])

    @staticmethod
    def _room(width=3):
        """背景（扉・壁・手すり）の線の中に立つ人物と、部位分けで読んだ範囲（縁は線から数画素ずれる）"""
        import numpy as np
        from PIL import Image, ImageDraw
        im, seg = Image.new("RGB", (768, 1152), "white"), Image.new("L", (768, 1152), 0)
        d, s = ImageDraw.Draw(im), ImageDraw.Draw(seg)
        d.rectangle((200, 10, 610, 1050), outline="black", width=3)
        for x in (40, 70, 130, 650, 700):
            d.line((x, 5, x, 1100), fill="black", width=3)
        for y in (500, 900, 1080):
            d.line((0, y, 767, y), fill="black", width=3)
        for box in ((300, 60, 480, 260), (320, 240, 460, 700), (330, 680, 450, 1040)):
            s.ellipse((box[0] + 4, box[1] + 4, box[2] - 4, box[3] - 4), fill=1)
        body = Image.new("L", im.size, 0)
        b = ImageDraw.Draw(body)
        for box in ((300, 60, 480, 260), (320, 240, 460, 700), (330, 680, 450, 1040)):
            b.ellipse(box, fill=255)
        from scipy import ndimage
        m = np.asarray(body) > 0
        a = np.asarray(im).copy()
        a[m] = 255
        a[m & ~ndimage.binary_erosion(m, iterations=width)] = 0
        im = Image.fromarray(a)
        ImageDraw.Draw(im).line((370, 160, 410, 160), fill="black", width=2)   # 顔の中の線
        return im, np.asarray(seg) > 0, m

    def test_line_weight_goes_to_the_outline_of_the_subject(self):
        """背景の線がある絵で、主役の外の輪郭だけを上半身まで太らせ、背景と中の線は変えない。検品も同じ範囲で測る（B-761）"""
        import numpy as np
        from scipy import ndimage
        from atelier.ai import phase_tools as pt
        im, figure, body = self._room()
        out, hit = pt.weight_lines(im, figure=figure)
        self.assertGreater(hit, 0)
        changed = np.abs(np.asarray(im).astype(int) - np.asarray(out).astype(int)).max(-1) > 8
        rim = ndimage.binary_dilation(body, iterations=5) & ~ndimage.binary_erosion(body, iterations=9)
        self.assertGreater(int((changed & rim)[:500].sum()), 500)   # 上半身の輪郭
        self.assertEqual(int((changed & ~rim).sum()), 0)            # 背景の線と、顔の中の線
        self.assertFalse(pt.lines(im, figure=figure)["strong"])
        self.assertTrue(pt.lines(out, figure=figure)["strong"])
        self.assertTrue(pt.outline_strong(out, figure=figure))
        self.assertEqual(pt.weight_lines(out, figure=figure)[1], 0)   # 繰り返しても太り続けない
        self.assertTrue(pt.only_thicker(im, out))

    def test_outline_changes_width_smoothly_along_each_line(self):
        """指の並ぶ手の輪郭で、太い所と細い所が短い間隔で入れ替わらない。指の間の紙は残り、薄い線は真っ黒にならない（B-763）"""
        import numpy as np
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt
        k = 4   # 大きく描いて縮め、本物の線と同じなめらかな縁にする
        path = [(300, 1100), (290, 580)]
        for i in range(5):   # 上へ細くなる指。間は下へ狭まる
            x = 290 + i * 40
            path += [(x + 4, 330), (x + 12, 318), (x + 22, 318), (x + 30, 330), (x + 36, 560)]
        path += [(490, 580), (480, 1100)]
        big = Image.new("L", (768 * k, 1152 * k), 255)
        d = ImageDraw.Draw(big)
        d.line([(x * k, y * k) for x, y in path], fill=0, width=3 * k, joint="curve")
        d.line((300 * k, 1100 * k, 480 * k, 1100 * k), fill=150, width=3 * k)   # 下の縁は薄い線
        im = big.resize((768, 1152), Image.LANCZOS).convert("RGB")
        seg = Image.new("L", im.size, 0)
        # 部位分けの縁は、線から出たり入ったりする
        ImageDraw.Draw(seg).polygon([(x + (3 if n % 2 else -3), y + (2 if n % 3 else -3)) for n, (x, y) in enumerate(path)], fill=1)
        out, hit = pt.weight_lines(im, figure=np.asarray(seg) > 0)
        self.assertGreater(hit, 0)

        def runs(image):
            """指の高さの行ごとの、線の太さ（濃さの合計）の列"""
            v = 1.0 - np.asarray(image.convert("L")).astype(float) / 255.0
            rows = []
            for y in range(345, 460):
                on = np.flatnonzero(np.diff(np.concatenate(([0], (v[y] > 0.3).astype(int), [0]))))
                rows.append([v[y, a:b].sum() for a, b in zip(on[::2], on[1::2])])
            return rows
        before, after = runs(im), runs(out)
        self.assertEqual({len(r) for r in before}, {10})
        self.assertEqual({len(r) for r in after}, {10})   # 線がつながらず、指の間の紙が残る
        wide = np.array(after)
        self.assertGreater(float((wide - np.array(before)).max()), 0.5)       # 太ってはいる
        self.assertLess(float(np.abs(wide[5:] - wide[:-5]).max()), 1.3)       # 5 画素の間で太さが急に変わらない（前は 1.55）

        def turns(width):
            """太い・細いの入れ替わりの回数: 0.5 画素より大きく戻った回数"""
            count, way, far = 0, 0, width[0]
            for w in width:
                if way * (w - far) > 0 or (way == 0 and abs(w - far) > 0.5):
                    way, far = way or (1 if w > far else -1), w
                elif way and way * (far - w) > 0.5:
                    count, way, far = count + 1, -way, w
            return count
        self.assertEqual([turns(line) for line in wide.T], [0] * 10)
        faint = np.asarray(out.convert("L"))[1095:1105, 330:450]
        self.assertGreater(int(faint.min()), 80)

    def test_pro_measures_and_thickens_the_same_subject(self):
        """Pro の流れで、清書の検品と太らせる直しが、土台の部位分けの同じ範囲を使う。人物でない頼みでは渡さない（B-761）"""
        import numpy as np
        from atelier.ai import phase_tools as pt

        def parts(image):
            seg = np.zeros((image.height, image.width), np.uint8)
            seg[20:80, 16:48] = 4
            seg[20:36, 16:48] = 11   # 頭の無い範囲は信用しない（B-765）
            return seg
        from PIL import Image
        whole = parts(Image.new("L", (64, 96))) > 0
        used = {}
        real = {name: getattr(pt, name) for name in ("lines", "weight_lines")}

        def spy(name):
            def call(image, *a, **k):
                if image.size == (64, 96):
                    used.setdefault(name, []).append(k.get("figure"))
                return real[name](image, *a, **k)
            return call
        for prompt, person in (("1girl, red scarf", True), ("red apple", False)):
            used.clear()
            with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), patch.object(pt, "parts", parts), \
                    patch.object(pt, "lines", spy("lines")), patch.object(pt, "weight_lines", spy("weight_lines")):
                pro_stop.draw(Rec(), prompt, 7, (64, 96), Path(d) / "k", checks=Clean, prefer_quality=True, pause_key="figure")
            for name in real:
                given = [f for f in used.get(name, []) if f is not None]
                self.assertEqual(bool(given), person, (prompt, name, len(used.get(name, []))))
                self.assertTrue(all(np.array_equal(f, whole) for f in given))

    def test_a_small_subject_keeps_its_own_line_width(self):
        """部屋の中の小さい人物の輪郭と、階段の線を、絵の大きさで決めた太さにしない（B-764）"""
        import numpy as np
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (1152, 768), "white")
        seg = Image.new("L", im.size, 0)
        d = ImageDraw.Draw(im)
        for i in range(8):   # 階段
            d.line((60 + i * 40, 600 - i * 50, 100 + i * 40, 600 - i * 50, 100 + i * 40, 550 - i * 50), fill="black", width=2)
        for box in ((640, 400, 710, 476), (620, 474, 730, 610), (630, 608, 720, 700)):
            d.ellipse(box, fill="white", outline="black", width=3)
            ImageDraw.Draw(seg).ellipse((box[0] + 1, box[1] + 1, box[2] - 1, box[3] - 1), fill=4)
        figure = np.asarray(seg) > 0
        self.assertIsNotNone(pt.subject_shape(im, figure))
        self.assertTrue(pt.outline_strong(im, figure=figure))   # この大きさの人物には、もう十分太い
        out, _hit = pt.weight_lines(im, figure=figure)
        ink = [(np.asarray(x.convert("L")) < 128) for x in (im, out)]
        self.assertEqual(int((ink[0] ^ ink[1])[:, :560].sum()), 0)          # 階段
        self.assertLess(int(ink[1].sum()), int(ink[0].sum()) * 1.2)        # 塊にならない（前は 1.4 倍）

    def test_a_hole_in_the_parts_is_not_the_outside(self):
        """部位分けの穴と欠けの縁を、主役の外とみて顔の中の線を太らせない。頭の欠けた範囲は信用しない（B-765）"""
        import numpy as np
        from scipy import ndimage
        from atelier.ai import phase_tools as pt
        im, figure, body = self._room()
        for name, box in (("内側の穴", (slice(140, 185), slice(350, 430))), ("縁から続く欠け", (slice(120, 200), slice(290, 420)))):
            broken = figure.copy()
            broken[box] = False
            out, hit = pt.weight_lines(im, figure=broken)
            self.assertGreater(hit, 0, name)
            changed = np.abs(np.asarray(im).astype(int) - np.asarray(out).astype(int)).max(-1) > 8
            inside = ndimage.binary_erosion(body, iterations=9)
            self.assertEqual(int((changed & inside).sum()), 0, name)
            whole = np.asarray(pt.weight_lines(im, figure=figure)[0]).astype(int)
            self.assertLess(int((np.abs(whole - np.asarray(out)).max(-1) > 64).sum()), 20, name)   # 穴の所で太さが変わらない
        labels = np.where(figure, 4, 0)
        head = figure.copy()
        head[260:] = False
        labels[head] = 11
        self.assertTrue(pt.figure_trusted(labels))
        self.assertFalse(pt.figure_trusted(np.where(head, 0, labels)))   # 頭が欠けた
        joints = {str(n): (390, y) for n, y in enumerate((100, 160, 300, 400, 600, 800))}
        self.assertTrue(pt.figure_trusted(np.where(figure, 4, 0), joints))   # 後ろ姿など、頭の部位が無くても点が中にある
        self.assertFalse(pt.figure_trusted(np.where(head, 0, labels), joints))

    def test_the_strong_copy_follows_the_current_picture(self):
        """清書で崩れた囲みを線画の形へ戻すとき、太らせた写しを使うのは、今の絵に強弱が付いているときだけ。
        太らせた絵を採らなかった回では、囲みの中だけ太くなるので線画のまま戻す（B-767）"""
        import numpy as np
        from atelier.ai import phase_tools as pt
        for name, prompt, refused in (("G ペン", "1girl, red scarf", False), ("鉛筆", "1girl, red scarf, pencil sketch", False),
                                      ("採らなかった", "1girl, red scarf", True)):
            mark = (253, 252, 251)   # ゴミとして消されない、紙に近い印
            state = {"clean": False, "refs": [], "strong": set()}

            class HandBrokenBySeisho(Clean):
                @staticmethod
                def hands(image, prompt, _state=state):
                    got = Clean.hands(image, prompt)
                    if _state["clean"] and not _state["refs"]:
                        bad = ["右手: 指が 1 本足りない"]
                        got.update(bad=bad, hands=[{"side": "right", "bad": bad, "box": (8, 8, 40, 40)}])
                    return got

            def hear(message, _state=state):
                _state["clean"] = _state["clean"] or "清書／描く" in message

            def thicker(image, *a, _state=state, _refused=refused, **k):
                out = image.convert("RGB")
                if _refused and not _state["refs"] and not _state["strong"]:
                    _state["strong"].add(b"refused")
                    return image, 0   # 清書の太らせだけが採られなかった
                out.putpixel((20, 20), mark)
                _state["strong"].add(out.tobytes())
                return out, 9

            real = pt.restore_boxes_from_reference

            def restore(image, reference, *a, _state=state, **k):
                if _state["clean"] and k.get("keep_lines") is False:
                    _state["refs"].append([im.convert("RGB").getpixel((20, 20)) == mark for im in (image, reference)])
                return real(image, reference, *a, **k)
            with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                    patch.object(pt, "parts", lambda image: np.full((image.height, image.width), 11, np.uint8)), \
                    patch.object(pt, "subject_shape", lambda image, figure: figure), patch.object(pt, "only_thicker", lambda *a: True), \
                    patch.object(pt, "outline_strong", lambda image, *a, **k: image.convert("RGB").getpixel((20, 20)) == mark), \
                    patch.object(pt, "weight_lines", thicker), patch.object(pt, "restore_boxes_from_reference", restore):
                pro_stop.draw(Rec(), prompt, 7, (64, 96), Path(d) / "k", checks=HandBrokenBySeisho, prefer_quality=True,
                              say=hear, pause_key="copy")
            self.assertTrue(state["refs"], name)   # 線画の形へ戻す道を通っている
            self.assertEqual([now for now, _ref in state["refs"]], [ref for _now, ref in state["refs"]], (name, state["refs"]))
            self.assertEqual(state["refs"][0][1], not refused, name)

    def test_without_a_subject_the_line_weight_is_unchanged(self):
        """主役の範囲が無い絵と、範囲が線と合わない絵は、今までどおり絵全体の外の輪郭で太らせる（B-761）"""
        import numpy as np
        from atelier.ai import phase_tools as pt
        im, _figure, _body = self._room(2)
        plain, hit = pt.weight_lines(im)
        wrong = np.zeros((im.height, im.width), bool)
        wrong[760:1000, 520:590] = True   # 線の無い所を主役と読み違えた範囲
        self.assertIsNone(pt.subject_shape(im, wrong))
        again, hit2 = pt.weight_lines(im, figure=wrong)
        self.assertEqual((hit, plain.tobytes()), (hit2, again.tobytes()))
        self.assertEqual(pt.lines(im), pt.lines(im, figure=wrong))

    def test_reading_jitter_does_not_throw_away_thicker_lines(self):
        """線を太らせただけの直しは、タガーが新しい物を読んでも捨てない。読まれた物は残った崩れのまま数える（B-750）"""
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=BagInThickLines, prefer_quality=True, say=log.append, pause_key="weight")
        row = next(r for r in result["phases"] if r["phase"] == "清書")
        steps = [s for s in result["plan"] if s["phase"] == phases.NAMES.index("清書") and s.get("item") == "線の強弱"]
        self.assertTrue(any(s["kind"] == "mend" and s.get("changed") for s in steps), steps)   # 太らせた回を確かめている
        self.assertFalse([s for s in steps if s.get("reverted")], [m for m in log if "壊れた" in m])
        self.assertFalse([f for f in row.get("after") or [] if "線の強弱" in f], row)
        counted = [str(f) for f in list(row.get("after") or []) + list(row.get("deferred") or [])]
        self.assertTrue(any("頼んでいない: bag" in f for f in counted), row)   # 見つけた物は数えたまま

    def test_the_kept_message_is_only_told_when_the_mend_is_kept(self):
        """「直しは採り」の知らせは、採った直しだけで出す。手も壊れて捨てた直しでは出さない（B-762）"""
        for checks, prompt, kept in ((BagInThickLines, "red apple", True), (BagAndHand, "1girl, red scarf", False)):
            log = []
            with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
                result = pro_stop.draw(Rec(), prompt, 7, (64, 96), Path(d) / "k",
                                       checks=checks, prefer_quality=True, say=log.append, pause_key="note")
            back = [s for s in result["plan"] if s.get("item") == "線の強弱" and s.get("reverted")]
            self.assertEqual(bool(back), not kept, prompt)
            self.assertEqual(any("直しは採り" in m for m in log), kept, prompt)

    def test_joined_or_cut_face_lines_are_not_only_thicker(self):
        """顔の中では、口や鼻の線の端が数画素でもつながる・切れる直しを「太さだけ」と見ない。太らせただけなら見る（B-762）"""
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter
        from atelier.ai import phase_tools as pt

        def mouth(gap):
            im = Image.new("RGB", (768, 1152), "white")
            d = ImageDraw.Draw(im)
            d.ellipse((300, 60, 480, 260), outline="black", width=3)
            d.line((360, 210, 389, 210), fill="black", width=2)
            d.line((390 + gap, 210, 420, 210), fill="black", width=2)
            d.line((390, 170, 386, 185), fill="black", width=2)   # 鼻
            return im
        face = np.zeros((1152, 768), bool)
        face[70:250, 310:470] = True
        whole = mouth(0)
        for gap in (1, 2, 3, 4, 5):
            self.assertFalse(pt.only_thicker(mouth(gap), whole, face), gap)   # つながった
            self.assertFalse(pt.only_thicker(whole, mouth(gap), face), gap)   # 切れた
        self.assertTrue(pt.only_thicker(mouth(2), whole))   # 範囲を渡さなければ、小さいすき間は線の太さと分けられない
        self.assertTrue(pt.only_thicker(mouth(9), mouth(9).filter(ImageFilter.MinFilter(3)), face))

    def test_only_thicker_lines_are_told_from_changed_shapes(self):
        """線の太さだけが変わった絵と、物が増えた・指の間が埋まった・白い所が埋まった・線が消えた絵を分ける（B-750）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt

        def hand(width=3, gap=9, eye=True, bag=False, mouth=True):
            im = Image.new("RGB", (400, 600), "white")
            d = ImageDraw.Draw(im)
            for k in range(4):   # 並んだ指。指と指の間は gap 画素
                x = 60 + k * (30 + gap)
                d.rectangle((x, 60, x + 30, 260), outline="black", width=width)
            d.ellipse((260, 60, 380, 200), outline="black", width=width)
            if eye:
                d.ellipse((300, 110, 312, 122), outline="black", width=3)   # 瞳の中の白い光
            else:
                d.ellipse((300, 110, 312, 122), fill="black")
            if mouth:
                d.line((300, 170, 340, 170), fill="black", width=2)
            if bag:
                d.rectangle((250, 350, 350, 450), outline="black", width=width)
            return im

        def grown(im, r):
            from PIL import ImageFilter
            return im.filter(ImageFilter.MinFilter(2 * r + 1))
        base = hand()
        self.assertTrue(pt.only_thicker(base, grown(base, 1)))
        self.assertTrue(pt.only_thicker(base, base))
        self.assertFalse(pt.only_thicker(base, hand(bag=True)))      # 物が増えた
        self.assertFalse(pt.only_thicker(base, hand(eye=False)))     # 目の中の白がつぶれた
        self.assertFalse(pt.only_thicker(base, hand(mouth=False)))   # 線が消えた
        narrow = hand(gap=3)
        self.assertFalse(pt.only_thicker(narrow, grown(narrow, 1)))  # 指の間が埋まった
        self.assertFalse(pt.only_thicker(base, Image.new("RGB", (400, 600), "gray")))   # 線の絵でない

    def test_line_weight_is_fixed_inside_seisho(self):
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=Clean, prefer_quality=True, say=log.append, pause_key="weight")
        row = next(r for r in result["phases"] if r["phase"] == "清書")
        self.assertTrue(any("線の強弱" in f for f in row.get("found") or []), row)   # 清書で線の強弱を見つける回を確かめている
        self.assertEqual(row.get("after"), [], row)        # 清書の中で直しきった（出口に残った崩れが無い）
        self.assertEqual(row.get("deferred") or [], [], row)   # 後ろの工程へ回していない
        self.assertFalse([m for m in log if "「清書」の検品: 残った崩れ" in m])
        self.assertTrue(result.get("complete"), result.get("left"))

    def test_background_lines_do_not_make_a_thick_outline_thin(self):
        """背景の線がある絵で、太く引いた外の輪郭を「線の強弱が無い」と数えず、細いままの輪郭は無いと数える（B-503）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt

        def scene(width):
            im = Image.new("RGB", (832, 1216), "white")
            d = ImageDraw.Draw(im)
            d.ellipse((300, 80, 520, 330), outline="black", width=width)
            d.rectangle((320, 330, 500, 1100), outline="black", width=width)
            for y in range(280, 1180, 110):   # 人物の左右に続く、床と柵の線
                d.line((0, y, 230, y + 6), fill="black", width=2)
                d.line((590, y + 40, 831, y + 30), fill="black", width=2)
            for x in (20, 60, 100, 700, 760):
                d.line((x, 300, x, 1000), fill="black", width=2)
            return im
        thick, thin = scene(5), scene(2)
        self.assertLess(pt.outline_weight(thick), pt.LINE_WEIGHT_LEAST)   # 割合だけでは、太い輪郭も足りないと出る絵で確かめている
        self.assertTrue(pt.lines(thick)["strong"])
        self.assertTrue(pt.outline_strong(thick))
        self.assertFalse(pt.lines(thin)["strong"])
        self.assertFalse(pt.outline_strong(thin))


if __name__ == "__main__":
    unittest.main()
