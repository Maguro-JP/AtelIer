"""清書が検品で戻ったとき、崩れに掛かる線だけを消して引き直し、ほかの線はそのまま残すこと（#419）。

前は清書へ戻ると、清書の工程に入る前の写しに戻して、線画の線を全部 G ペンで引き直した。
どの線が崩れだったかが残らず、崩れの無い線まで毎回なぞり直した（鉛筆と消しゴムの決まりに反する）。
ここでは本物の Pro の描く道を通し、1 回目の清書に、線画にも元絵にも無い線（ゴミ）を 1 本混ぜて検品で戻す。
戻った清書が、そのゴミの線だけを消し、ほかのストロークを 1 本も替えずに残すことを見る"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


from atelier.ai import phase_tools, phases, scene_strokes
from atelier.ai.engine import Stopped
from atelier.paint import stroke_render
from tests.test_phase_tools import Clean, Rec
from tests.test_pro_seisho_content import _figure

STRAY = [(8.0, 10.0), (40.0, 14.0), (36.0, 30.0)]   # 空の隅（元絵にも線画にも線の無い所）に混ぜるゴミの線


def _key(stroke):
    # 線は人が描く順（ink_order）で近い方の端から引くので、引き直さずに残した線も向きが逆になることがある。向きは問わない
    pts = tuple(tuple(round(v, 3) for v in p[:2]) for p in stroke["points"])
    return min(pts, pts[::-1])


class ProSeishoRedoTest(unittest.TestCase):
    def test_redo_erases_only_the_flawed_line(self):
        ref = _figure()
        real_ink, real_render, real_like = scene_strokes.ink, stroke_render.render, phase_tools.line_like
        gpen_renders, first = [], {}

        def ink(image, paths, tool, **kw):
            out = real_ink(image, paths, tool, **kw)
            if tool == "gpen" and not first:
                stray = dict(out[0])
                p = stray["points"][0]
                stray["points"] = [(x, y, *p[2:]) for x, y in STRAY]
                out = list(out) + [stray]
                first["stray"] = _key(stray)
            return out

        def render(strokes, size):
            img = real_render(strokes, size)
            if any(s.get("tool") == "gpen" for s in strokes):
                gpen_renders.append((list(strokes), img))
                first.setdefault("bytes", img.tobytes())
            return img

        def is_first(image):
            # 1 回目の清書（ゴミの線を混ぜた絵）。清書の中の直し（線の強弱を付ける等）で画素が変わっても、ゴミの線が残っていれば同じ崩れ
            if image is None or first.get("bytes") is None or image.size != ref.size:
                return False
            gray = image.convert("L")
            return min(gray.getpixel((int(x), int(y))) for x, y in STRAY) < 200   # ゴミの線の頂点（G ペンの線で 163〜249。線の無い紙は 223 以上）

        def line_like(image, *a, **kw):
            # 1 回目の清書の絵だけを「線の絵でない」と読ませ、形・数の門が土台と比べて崩れを見つける道に乗せる
            return False if is_first(image) else real_like(image, *a, **kw)

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": ["girl"] if is_first(image) else [], "extra": [], "read": {}}

        class Painter(Rec):
            def paint(self, *_a, **_kw):
                if self.stop:
                    raise Stopped("試験の止め")
                return ref.copy()

        painter = Painter()
        painter.stop = False
        said = []

        def say(message):
            said.append(message)
            if message.startswith("工程 ") and "「下塗り" in message:
                painter.stop = True   # 清書が通ったら、ここで止める（色の工程はこの試験で見ない）

        with TemporaryDirectory() as d, patch.object(scene_strokes, "ink", side_effect=ink), \
                patch.object(stroke_render, "render", side_effect=render), \
                patch.object(phase_tools, "line_like", side_effect=line_like):
            try:
                phases.draw(painter, "girl, standing", 7, ref.size, Path(d) / "stage", say=say,
                            checks=Checks, prefer_quality=True)
            except Stopped:
                pass

        self.assertIn("stray", first, "清書が G ペンで描かれていない")
        self.assertTrue(any("「清書」へ戻り" in m for m in said), [m for m in said if "清書" in m][-10:])
        self.assertGreaterEqual(len(gpen_renders), 2, "戻った清書が描かれていない")
        before, after = gpen_renders[0][0], gpen_renders[1][0]
        kept_before = [_key(s) for s in before if _key(s) != first["stray"]]
        after_keys = [_key(s) for s in after]
        self.assertNotIn(first["stray"], after_keys, "崩れの線（ゴミ）が消えていない")
        same = sum(1 for k in kept_before if k in set(after_keys))
        print(f"\n清書の戻り: 1 回目 {len(before)} 本、2 回目 {len(after)} 本、そのまま残った線 {same}/{len(kept_before)}")
        self.assertEqual(same, len(kept_before), "崩れの無い線まで引き直した")
        self.assertEqual(len(after), len(kept_before), "崩れの無い所に線を足した・減らした")
        # ゴミの所は白く消えている
        img = gpen_renders[1][1].convert("L")
        self.assertEqual(min(img.getpixel((int(x), int(y))) for x, y in STRAY), 255)


if __name__ == "__main__":
    unittest.main()
