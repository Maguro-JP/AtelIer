"""死んだ直し detail_retry の取り除き。

detail_retry（弱く描き直す）は、純粋な操作の一覧・実行分岐・名前表にはあったが、
この直しを作る場所がコードのどこにも無く、対応する検品も無い、永遠に届かない直しだった。
中身は「ディテールを弱い強さで模型で描き直す」で、これはディテールの工程が模型で
描き重ねていた頃の名残。今のディテールの工程は模型で描き重ねない（頼んでいない質感の
言葉で絵全体を描き重ね、斑点を撒いて絵を汚したため。d_detail の記録どおり）し、
ディテールの検品（m_detail）は質感の量を記録だけにして、薄いからと描き重ねない。
生かすには、絵を汚すと分かって廃止した検品と直しを新しく作ることになるので、取り除いた。

ディテールの検品と直しの組は、detail（増えた汚れを工程の入り口の色に戻す）で揃っている。
そちらは残っていることも確かめる。
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402


class DetailRetryRemovedTest(unittest.TestCase):
    def test_detail_retry_is_not_a_pure_op(self):
        self.assertNotIn("detail_retry", phases.PURE_OPS)

    def test_no_reference_to_detail_retry_remains(self):
        src = (ROOT / "atelier" / "ai" / "phases.py").read_text(encoding="utf-8")
        self.assertNotIn("detail_retry", src)

    def test_detail_mend_for_the_detail_check_survives(self):
        # ディテールの検品（増えた汚れ）に対応する直しは detail（汚れを戻す）。こちらは残す
        self.assertIn("detail", phases.PURE_OPS)


if __name__ == "__main__":
    unittest.main()
