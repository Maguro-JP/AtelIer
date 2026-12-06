"""チャットで名前を呼ぶ段取り（参考画像を探す・登録した指示を名前で呼ぶ・お気に入りに残す）が、
言葉の決まり（chat_ops.by_rules）の読みより先に行われることの試験。

決まりは「参考画像を探して」を欄を出す操作に、「「目を大きく」で直して」を呼んだ文そのものでの直しに、
「お気に入りに登録「明るい」: 明るく」を明るさの調整に読む。決まりの読みを先にすると、前の版で動いていた
段取りが黙って別の操作になるので、窓で行ったときに段取りの方が行われることを見る。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402


class NamedPlanFirstTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        from PySide6.QtCore import QSettings
        from tests.test_draw import FakePainter, FakeWords
        from atelier.ai import shortcuts
        from atelier.ai.engine import Studio
        from atelier.ai.references import Favorites
        from atelier.app.main_window import Window

        class NoWords(FakeWords):   # 言葉の模型が無い（決まりだけで読む）環境
            def ready(self):
                return False
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        self.w = Window(Studio(NoWords(), FakePainter(), d))
        # 登録した指示とお気に入りは利用者の設定に書くので、試験は一時の置き場に向ける
        self.w._shortcut_store = shortcuts.Store(QSettings(str(d / "s.ini"), QSettings.IniFormat))
        self.w._favorites = Favorites(QSettings(str(d / "f.ini"), QSettings.IniFormat))
        pic = d / "pic.png"
        Image.new("RGB", (64, 96), (200, 180, 160)).save(pic)
        self.w.canvas.replace_with_image(str(pic), "絵")
        self.w.entry.setText("赤いマフラーの少女")
        self.ops = []
        self.w.run_chat_op = lambda op, text="": self.ops.append(op)   # 決まりで読んだ操作に流れたかを見る

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def _settle(self):
        for _ in range(30):
            self.app.processEvents()
            time.sleep(0.01)

    def test_find_reference_is_not_read_as_show_view(self):
        """「参考画像を探して」で参考画像を探す（前は欄を出す操作になり、探さなかった）"""
        for text in ("参考画像を探して", "参考画像を検索して"):
            with self.subTest(text=text):
                asked = []
                self.w.find_reference = asked.append
                self.ops.clear()
                self.w.chat_send(text)
                self._settle()
                self.assertEqual(asked, ["赤いマフラーの少女"])   # 探す言葉が無ければ、今の描くワードで探す
                self.assertEqual(self.ops, [])

    def test_registered_prompt_called_by_name_uses_its_words(self):
        """登録した指示を名前で呼ぶと、登録した言葉で直す（前は呼んだ文そのもので直した）"""
        self.w.shortcut_store().add("目を大きく", "目を大きく、瞳に光を入れる")
        drawn = []
        self.w._draw_now = drawn.append
        self.w.chat_send("「目を大きく」で直して")
        self._settle()
        self.assertEqual(drawn, ["目を大きく、瞳に光を入れる"])
        self.assertEqual(self.ops, [])
        self.assertEqual(self.w.entry.text(), "赤いマフラーの少女")   # 描くワードの欄は書き換えない

    def test_registered_prompt_without_name_offers_choices(self):
        """「登録した指示で直して」は、どの指示かを候補のボタンで聞く（前は「指示」の「指」を部位と読み、文そのもので直した）"""
        self.w.shortcut_store().add("目を大きく", "目を大きく、瞳に光を入れる")
        self.w.shortcut_store().add("夕焼け", "背景を夕焼けに")
        offered = []
        self.w.offer_choices = lambda question, choices: offered.append((question, [n for n, _t in choices]))
        drawn = []
        self.w._draw_now = drawn.append
        self.w.chat_send("登録した指示で直して")
        self._settle()
        self.assertEqual(offered, [("どの指示を使いますか", ["目を大きく", "夕焼け"])])
        self.assertEqual(drawn, [])
        self.assertEqual(self.ops, [])

    def test_favorite_save_is_not_read_as_adjust(self):
        """「お気に入りに登録「名前」: 言葉」で言葉を残す（前は明るさの調整になり、残さなかった）"""
        n = len(self.w.canvas.layers)
        self.w.chat_send("お気に入りに登録「明るい」: 明るく")
        self._settle()
        self.assertEqual((self.w.favorites().get("明るい") or {}).get("words"), "明るく")
        self.assertEqual(self.ops, [])
        self.assertEqual(len(self.w.canvas.layers), n)   # 絵は変えていない

    def test_plain_operation_still_goes_to_rules(self):
        """名前を呼ばない一言は、今まで通り決まりで読んだ操作になる（段取りに横取りさせない）"""
        self.w.shortcut_store().add("夕焼け", "背景を夕焼けに")
        self.w.chat_send("色を少し暖かく")
        self._settle()
        from atelier.agent.chat_ops import Op
        self.assertEqual(self.ops, [Op("adjust", "warm")])


if __name__ == "__main__":
    unittest.main()
