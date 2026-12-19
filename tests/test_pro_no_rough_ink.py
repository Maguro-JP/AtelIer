"""Pro の線画と清書が、構図ラフとアタリの線を描き込まないかを、本物の窓（offscreen の Window）で最後まで流して数える。

設計: 構図ラフとアタリは目安の線で、線画・清書・その後の工程には描かない。線画は元絵（参照の絵）を trace_lines でなぞり、
清書は線画を G ペンでなぞる。そのあと下塗りから仕上げまで進む。
前は、清書が構図ラフをなぞり続けて終わらず、絵にならなかった（利用者の報告）。

ここでは、偽の模型（いつも同じ人物の色の絵を返す）で Studio の Pro の描く道（_draw_phases）を窓に渡して流す。
構図ラフとアタリには、元絵に線の無い所（空と地面）を走る線をわざと足す。そのうえで次を数える。
- 線画と清書（窓のレイヤーと、描く側が渡した工程の絵）の墨のうち、足した目安の線の上で、元絵に線の無い所にある画素。0 であること
- 下塗りと仕上げまで進むこと、かかった秒が上限の内であること
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402

W, H = 192, 288
INK = 160        # これより暗い画素を墨とみる（tests/test_pro_seisho_content.py と同じ）
CLEAR = 6        # 元絵の線からこの画素より離れた所を「元絵に線の無い所」とみる（私の推測。なぞる道のならしの幅より広い）
WALL = 240       # 偽の模型で最後まで流す秒の上限（手元で 1 回 25 秒ほど。遅い機械の余裕を見た私の推測）

# 元絵に線の無い所（空と地面）を走る、わざと足す目安の線。(線, 鉛筆か色鉛筆)
ROUGH_EXTRA = [[(12, 14), (60, 26)], [(14, 250), (64, 276)]]
ATARI_EXTRA = [[(150, 16), (182, 110)], [(130, 272), (182, 252)]]


def reference() -> Image.Image:
    """人物の形の色の絵（肌・服・髪・目と、地面と空）。tests/test_pro_seisho_content.py の _figure を縮めた形"""
    ref = Image.new("RGB", (W, H), "#cfe3f0")
    d = ImageDraw.Draw(ref)
    d.rectangle([0, 236, W, H], fill="#7a9a5a")
    d.ellipse([72, 30, 120, 80], fill="#f1d2b4", outline="#3a2a20", width=2)
    d.polygon([(68, 38), (124, 38), (128, 70), (112, 46), (80, 46), (64, 72)], fill="#5a3a28")
    d.polygon([(76, 84), (116, 84), (132, 176), (60, 176)], fill="#c84a5a", outline="#3a2020")
    d.line([(76, 90), (52, 150)], fill="#f1d2b4", width=9)
    d.line([(116, 90), (140, 150)], fill="#f1d2b4", width=9)
    d.rectangle([78, 176, 90, 240], fill="#f1d2b4")
    d.rectangle([102, 176, 114, 240], fill="#f1d2b4")
    d.ellipse([84, 50, 90, 56], fill="#202030")
    d.ellipse([102, 50, 108, 56], fill="#202030")
    return ref


TILT = 4.0   # 風景の地平線の傾き（度）。アタリの検品（2 度より大きい）が見つけ、回す直し（5 度まで）で直す


def landscape() -> Image.Image:
    """傾いた地平線の風景（空・丘・地面）。アタリの検品が地平線の傾きを見つけて回す直し（画角）を通す。
    前は、アタリを直した回の場面の線画が、構図ラフとアタリの下描きを測ってなぞった"""
    import math
    dy = round(math.tan(math.radians(TILT)) * W)
    ref = Image.new("RGB", (W, H), "#a0c3dd")
    d = ImageDraw.Draw(ref)
    d.polygon([(0, 150 + dy // 2), (W, 150 - dy // 2), (W, H), (0, H)], fill="#3d6157")
    d.polygon([(0, 215 + dy // 2), (W, 215 - dy // 2), (W, H), (0, H)], fill="#719049")
    return ref


def extra_strokes(lines, tool, color, what="輪郭"):
    from atelier.ai import stroke_shapes as sh
    return [sh.stroke(tool, color, 2.0, pts, what, W, H, low=0.8, high=0.95) for pts in lines]


def guide_mask(lines) -> np.ndarray:
    """足した目安の線の通る所（線の幅に 2 画素の余裕を足した所）"""
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    for pts in lines:
        d.line(pts, fill=255, width=6)
    return np.asarray(im) > 0


def clear_of_reference(ref, turns=(0.0,)) -> np.ndarray:
    """元絵に線の無い所（元絵の線 trace_lines.source から CLEAR 画素より離れた所）。turns の角度に回した元絵の線からも離れた所。
    アタリで地平線を回して直した回は、線画が回した元絵をなぞるので、回した元絵の線も元絵の線に数える"""
    from scipy.ndimage import distance_transform_edt
    from atelier.ai import trace_lines
    clear = np.ones((H, W), bool)
    for angle in turns:
        im = ref.rotate(angle, resample=Image.BICUBIC, fillcolor=ref.getpixel((W // 2, 2))) if angle else ref
        clear &= distance_transform_edt(~trace_lines.source(im)) > CLEAR
    return clear


def ink_of(img) -> np.ndarray:
    a = np.asarray(img.convert("RGBA"))
    lum = a[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    return (a[..., 3] > 0) & (lum < INK)


def unsteady_checks():
    """線画のあとの線の絵（清書）を「頼んだ人物が描かれていない」と読む偽の検品。本物の検品が線の絵を読み違える形"""
    from atelier.ai import phase_tools as pt
    from tests.test_phase_tools import Clean
    line_art: set = set()

    class Unsteady(Clean):
        @staticmethod
        def on_phase(img):
            if (img.info.get(phases.PHASE_TAG) or {}).get("layer") == "線画":
                line_art.add(img.convert("RGB").tobytes())

        @staticmethod
        def request(image, prompt):
            if line_art and pt.line_like(image) and image.convert("RGB").tobytes() not in line_art:
                return {"readable": True, "missing": ["girl"], "extra": [], "read": []}
            return {"readable": True, "missing": [], "extra": [], "read": []}
    return Unsteady


class ProNoRoughInkTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.ref = reference()
        test = self

        class Painter:
            model = "fake"
            stop = False

            def paint(self, *_args, **_kw):
                return test.ref.copy()

        self.painter = Painter()
        self.w = Window(Studio(FakeWords(), self.painter, self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.PRO_TOOL_THREADED = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        q = getattr(self.w, "_pro_tool_queue", None)
        if q is not None:
            q.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def run_pro(self, prompt, checks=None):
        """Studio の Pro の描く道を窓に渡して最後まで流す。返りは (窓に届いた工程の絵, 工程の記録, 秒)。
        WALL 秒を過ぎたら、利用者と同じく「止める」を押して試験を落とす（終わらない回で試験が止まらないように）"""
        from atelier.ai import atari_strokes, rough_strokes, scene_strokes
        from tests.test_phase_tools import Clean
        from tests.test_pro_draw_with_tools import drain
        checks = checks or Clean

        class FakeJob:
            phased = True
        w = self.w
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        w.job = w._worker = FakeJob()
        w.thread = object()
        w.job_kind = "draw"

        real_rough, real_atari = rough_strokes.outline_plan, atari_strokes.strokes
        real_pencil, real_guides = scene_strokes.pencil, scene_strokes.guides

        def pencil_plus(*args, **kwargs):
            return real_pencil(*args, **kwargs) + extra_strokes(ROUGH_EXTRA, "pencil", (70, 70, 70))

        def guides_plus(*args, **kwargs):
            got, horizon = real_guides(*args, **kwargs)
            # 面の境のアタリは、場面の線画の下描きにも敷かれる線（draw_scene_atari）
            return got + extra_strokes(ATARI_EXTRA, "color_pencil", (40, 40, 160), "面の境のアタリ"), horizon

        def rough_plus(base):
            got, info = real_rough(base)
            return got + extra_strokes(ROUGH_EXTRA, "pencil", (70, 70, 70)), info

        def atari_plus(*args, **kwargs):
            got, info = real_atari(*args, **kwargs)
            return got + extra_strokes(ATARI_EXTRA, "color_pencil", (40, 40, 160)), info

        shown = []
        t0 = time.time()

        def preview(img):
            if phases.PHASE_TAG in img.info:
                shown.append(img.copy())
                if getattr(checks, "on_phase", None):
                    checks.on_phase(img)
            w.show_preview(img)
            drain(w)

        def say(_message):
            if time.time() - t0 > WALL:
                self.painter.stop = True   # 利用者が「止める」を押した

        true_draw = phases.draw

        def measured(*args, **kwargs):
            # 偽の模型の絵を読む検品は無いので、崩れを返さない偽の検品で流す
            return true_draw(*args, **kwargs, checks=checks, thinker_model=None)

        with mock.patch.object(rough_strokes, "outline_plan", rough_plus), \
                mock.patch.object(atari_strokes, "strokes", atari_plus), \
                mock.patch.object(scene_strokes, "pencil", pencil_plus), \
                mock.patch.object(scene_strokes, "guides", guides_plus), \
                mock.patch.object(phases, "draw", side_effect=measured):
            try:
                w.studio._draw_phases(prompt, 7, None, (W, H), say, preview, {})
            except Exception as e:   # noqa: BLE001  止めのボタンで止まった（Stopped）ときだけ、終わらなかったとして落とす
                if type(e).__name__ != "Stopped":
                    raise
                self.fail(f"{WALL} 秒で終わらなかった（工程: {[im.info[phases.PHASE_TAG].get('phase') for im in shown][-6:]}）")
        drain(w)
        return shown, w.studio.last_phases, time.time() - t0

    def test_line_art_and_clean_ink_nothing_from_rough_or_atari(self):
        """人物: 線画と清書は、構図ラフとアタリにだけある線（元絵に線の無い所）に墨を 1 画素も置かない。下塗りと仕上げまで進む"""
        self.check_no_guide_ink("a girl standing")

    def test_scene_line_art_and_clean_ink_nothing_from_rough_or_atari(self):
        """風景（アタリを直した回を含む）: 線画と清書は、構図ラフとアタリの線を墨にしない。下塗りと仕上げまで進む"""
        self.ref = landscape()
        rows = self.check_no_guide_ink("landscape, hills", turns=(0.0, TILT, -TILT))
        atari = next(r for r in rows if r["phase"] == "アタリ")
        self.assertIn("回す", [m.get("mend") for m in atari.get("mends", [])], "アタリを直した回を通っていない")

    def test_clean_ends_when_line_pictures_read_unsteadily(self):
        """清書の線の絵を検品が読み違えても（頼んだ人物が描かれていないと読む）、清書を描いては捨てるのを繰り返さず、
        下塗りと仕上げまで進む。前は清書へ戻ってなぞり直すのが終わらず、窓の清書を描き直し続けた"""
        rows = self.check_no_guide_ink("a girl standing", checks=unsteady_checks())
        self.assertIn("清書", [r["phase"] for r in rows])

    def check_no_guide_ink(self, prompt, turns=(0.0,), checks=None):
        shown, rows, seconds = self.run_pro(prompt, checks=checks)
        tags = [im.info[phases.PHASE_TAG] for im in shown]
        layers = [t.get("layer") for t in tags]
        # 目安の線は、確かにラフ画とアタリに描かれている（足した線が届かない試験では、漏れても数えられない）
        clear = clear_of_reference(self.ref, turns)
        rough_only = guide_mask(ROUGH_EXTRA) & clear
        atari_only = guide_mask(ATARI_EXTRA) & clear
        rough_img = next(im for im, t in zip(shown, tags) if t.get("layer") == "構図ラフ")
        atari_img = next(im for im, t in zip(shown, tags) if t.get("layer") == "アタリ")
        self.assertGreater(int((ink_of(rough_img) & rough_only).sum()), 20, "足した構図ラフの線が描かれていない")
        self.assertGreater(int((ink_of(atari_img) & atari_only).sum()), 20, "足したアタリの線が描かれていない")
        guide_only = rough_only | atari_only
        for name in ("線画", "清書"):
            sent = [im for im, t in zip(shown, tags) if t.get("layer") == name]
            self.assertTrue(sent, f"{name} の工程の絵が窓に届いていない: {layers}")
            for im in sent:
                leaked = int((ink_of(im) & guide_only).sum())
                self.assertEqual(leaked, 0, f"{name} の工程の絵に、構図ラフ・アタリの線の墨が {leaked} 画素ある")
            layer = next((l for l in self.w.canvas.layers if l.name.startswith(name)), None)
            self.assertIsNotNone(layer, f"窓に {name} のレイヤーが無い")
            from atelier.app.window.image_convert import qimage_to_pil_rgba
            leaked = int((ink_of(qimage_to_pil_rgba(layer.image)) & guide_only).sum())
            self.assertEqual(leaked, 0, f"窓の {name} のレイヤーに、構図ラフ・アタリの線の墨が {leaked} 画素ある")
        names = [r["phase"] for r in rows]
        self.assertIn("下塗り", names)
        self.assertIn("仕上げ", names)
        self.assertLess(seconds, WALL, f"最後まで {seconds:.0f} 秒かかった")
        return rows


if __name__ == "__main__":
    unittest.main()
