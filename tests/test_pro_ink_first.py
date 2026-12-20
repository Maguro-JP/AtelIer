"""Pro の描く道が、設計の工程の順（構図ラフ → アタリ → 線画 …）で始まるかを見る。

前は本物の描く道が ink_first で線画から描き始め、構図ラフとアタリを飛ばしていた（設計と逆）。"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

from PIL import Image, ImageDraw
from atelier.ai import phases
from tests.test_phase_tools import Clean
from tests import pro_stop


class InkFirstTest(unittest.TestCase):
    def run_pro(self, request):
        ref = Image.new("RGB", (192, 256), "#a0c3dd")
        d = ImageDraw.Draw(ref)
        d.polygon([(0, 166), (63, 112), (100, 126), (192, 109), (192, 256), (0, 256)], "#3d6157")
        d.polygon([(0, 198), (63, 175), (192, 194), (192, 256), (0, 256)], "#719049")
        d.polygon([(72, 178), (115, 201), (70, 256), (40, 256), (98, 201)], "#edd5ae")
        shown = []

        class Painter:
            made = 0

            def paint(self, *_args, **_kwargs):
                self.made += 1
                return ref.copy()

        painter = Painter()
        with TemporaryDirectory() as folder:
            phases.draw(painter, request, 7, ref.size, Path(folder), checks=Clean,
                                 only_draw=True, prefer_quality=True,
                                 original_request=request,
                                 on_preview=lambda image: shown.append(image.copy()))
            self.assertEqual(painter.made, 1)
            tags = [image.info[phases.PHASE_TAG] for image in shown]
            return [tag["phase"] for tag in tags]

    def test_real_studio_route_starts_at_rough_with_a_pencil(self):
        """本物の描く道（Studio._draw_phases）は、構図ラフ（鉛筆）→ アタリ（色鉛筆）→ 描き込みラフ（鉛筆）→ 線画（細いペン）の順に描く。線画から始めない"""
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from unittest.mock import patch

        ref=Image.new("RGB",(192,256),"#a0c3dd")
        ImageDraw.Draw(ref).polygon([(0,166),(63,112),(100,126),(191,114),
                                     (191,255),(0,255)],"#38664d")
        class Painter:
            model="fake"
            def paint(self, *_args, **_kw):
                return ref.copy()

        true_draw=phases.draw
        tags=[]
        def measured(*args, **kwargs):
            self.assertFalse(kwargs.get("ink_first", False))
            return true_draw(*args, **kwargs, only_draw=True, checks=Clean, thinker_model=None)

        with TemporaryDirectory() as folder, patch.object(phases,"draw",side_effect=measured):
            studio=Studio(FakeWords(),Painter(),Path(folder))
            _,output=studio._draw_phases("landscape, hills, line art only",7,None,ref.size,
                                       lambda _msg:None,
                                       lambda image:tags.append(image.info[phases.PHASE_TAG]), {})
            self.assertTrue(output.is_file())
            got=[(t["phase"],t["tool"]) for t in tags]
            self.assertEqual(got[:4],[("構図ラフ","pencil"),("アタリ","color_pencil"),("描き込みラフ","pencil"),("線画","pen")],got)   # #453: アタリの後に描き込みラフ
            names=[row["phase"] for row in studio.last_phases]
            self.assertIn("構図ラフ",names)
            self.assertIn("アタリ",names)

    def test_default_color_studio_draws_every_phase_from_rough_to_paint(self):
        """色の付く頼みの本物の描く道は、構図ラフとアタリを飛ばさず、下塗りまで描く"""
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from unittest.mock import patch

        ref=Image.new("RGB", (192,256), "#a0c3dd")
        ImageDraw.Draw(ref).polygon([(0,166),(63,112),(100,126),(191,114),
                                     (191,255),(0,255)], "#38664d")
        class Painter:
            model="fake"
            def paint(self, *_args, **_kw):
                return ref.copy()

        def measured(*args, **kwargs):
            # 偽の模型の絵は Pro の検品を通らない。直しの工程を足し始めたら利用者と同じく止める（tests/pro_stop.py）
            return pro_stop.draw(*args, **kwargs, checks=Clean, thinker_model=None)

        tagged=[]
        with TemporaryDirectory() as folder, patch.object(phases,"draw",side_effect=measured):
            studio=Studio(FakeWords(),Painter(),Path(folder))
            _,output=studio._draw_phases("landscape, hills",7,None,ref.size,lambda _msg:None,
                                       lambda image:tagged.append(image.info[phases.PHASE_TAG]), {})
            self.assertTrue(output.is_file())
            self.assertEqual(tagged[0]["phase"],"構図ラフ")
            names=[row["phase"] for row in studio.last_phases]
            self.assertIn("構図ラフ",names)
            self.assertIn("アタリ",names)
            self.assertIn("下塗り",names)

    def test_phases_start_at_rough_and_atari(self):
        """描く側（phases.draw）の既定の工程は、構図ラフとアタリから始まる"""
        self.assertEqual(self.run_pro("landscape, hills, line art only")[:2], ["構図ラフ", "アタリ"])


if __name__ == "__main__":
    unittest.main()
