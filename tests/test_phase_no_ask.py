"""Pro モードの設計の説明が、決めてある「利用者に聞いて止まらない」と合っているかを確かめる。

決まり（docs/knowledge/decisions.md の 2026-11-23 と 2026-12-01 の行、依頼の一覧の F15・F19・F23・F58・F64）:
- 囲めない崩れ・手を替えても直らない崩れは、絵を前のまま残し、残った崩れとして次の工程へ進み、最後に知らせる。聞いて止まらない
- アタリで直りきらない形・構図・数の崩れは、言葉を変えずに種を替えて、サムネイルと土台から描き直す（聞く工程で止める案は採らない）

聞く工程（ask）は 0.1.15 で計画に置かなくなったが、工程の説明（phases.py と phase_plan.py の冒頭、draw の説明、
docs/knowledge/drawing-phases.md の「工程の管理の設計」）には「聞く工程にする」「勝手に構図へ戻らない」が残り、
コードとも決まりとも逆になっていた。次に直す人はこの説明を設計として読み、説明に合わせて聞いて止まる形を戻しかねない。
そこで説明そのものが決まりと合っているかを見る。振る舞い（計画に ask が無い、asked が None）は tests/test_phases.py が見る。

聞く工程の処理（phases.py の kind == "ask"）と直し方を選ぶ窓（ai_results.offer_phase_ways）を残す理由も、説明が事実どおりに書いているかを見る。
残す理由は、設定の「Pro モードで崩れが残ったとき」（phase_way、F23 の設定）が答えを渡す先がこの処理と窓だけだから。
「0.1.11〜0.1.14 で一時停止した回を再開したときに通る道」は理由にならない。その版の計画は 12 の工程の番号で書かれ、
今は 10 の工程で、Plan.load は版を確かめないので、再開は聞く工程に着く前に工程の番号が外れて止まる（0.1.14 で作った一時停止で確かめた）。
この誤った理由が説明に残ると、次に直す人が「古い版のためだけの処理」として、F23 の設定ごと消しかねない。
"""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASES = ROOT / "atelier" / "ai" / "phases.py"
PLAN = ROOT / "atelier" / "ai" / "phase_plan.py"
DESIGN = ROOT / "docs" / "knowledge" / "drawing-phases.md"

# 聞いて止まる形を今の決まりとして書く言い回し。どれか 1 つでも説明に残っていたら、説明が決まりと逆になっている
STOP_AND_ASK = re.compile(
    r"聞く工程にする"                       # 囲めない崩れを聞く工程にする
    r"|聞く工程で利用者に聞く"               # 進まなかった直しのあとに聞く
    r"|勝手に構図へ戻らない"                 # アタリの形の崩れはサムネイルと土台から描き直す決まりと逆
    r"|聞く工程に分け"                       # 計画の工程の種類に聞く工程を数える
    r"|聞いて止まったとき（asked）だけ"      # draw が返るのは聞いて止まったときだけ、という説明
    r"|直しても消えない崩れを利用者に聞く"   # phase_plan の工程の種類の説明
    r"|消えない崩れは止まって聞く"           # drawing-phases.md の守る決まり
    r"|利用者が聞く工程で選んだときだけ")    # drawing-phases.md の守る決まり（構図から描き直す条件）

# 聞く工程の処理を「前の版の一時停止を再開・読み直したときだけの道」と書く言い回し。0.1.11〜0.1.14 の一時停止は
# 今の工程の数では再開できないので、どれも事実と逆になる
OLD_PAUSE_PATH = re.compile(
    r"一時停止[^。]{0,20}(再開|読み直)[^。]{0,30}だけ"   # 「一時停止した回を再開したときだけ計画に残る」など（説明の折り返しをまたいでも拾う）
    r"|前の版の聞く工程")                                     # 「前の版の聞く工程に着いたとき」「前の版の聞く工程への答え」

# 聞く工程の処理と直し方を選ぶ窓が出てくる所（説明と注釈の両方を見るので、ファイルの全文を読む）
ASK_PLACES = (PHASES, PLAN, ROOT / "atelier" / "app" / "window" / "ai_results.py", DESIGN)


def docstrings(path: Path, *functions: str) -> dict[str, str]:
    """モジュールと、名前を挙げた関数の説明文。読み込むと重い部品を取りに行くので、import せずに構文木から読む"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = {f"{path.name} の冒頭": ast.get_docstring(tree) or ""}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            out[f"{path.name} の {node.name}"] = ast.get_docstring(node) or ""
    return out


def design_section() -> str:
    """drawing-phases.md の「工程の管理の設計」の節（phases.py の冒頭がこの節を設計として指している）"""
    text = DESIGN.read_text(encoding="utf-8")
    start = text.index("## 工程の管理の設計")
    end = text.find("\n## ", start + 1)
    return text[start:end if end >= 0 else len(text)]


class PhaseDesignSaysNoAskTest(unittest.TestCase):
    def test_descriptions_do_not_tell_to_stop_and_ask(self):
        texts = {**docstrings(PHASES, "draw"), **docstrings(PLAN), "drawing-phases.md の工程の管理の設計": design_section()}
        self.assertIn("phases.py の draw", texts)   # 名前を替えて読めなくなったのを、通ったと取り違えない
        found = {where: STOP_AND_ASK.findall(text) for where, text in texts.items()}
        print("聞いて止まる形の言い回し:", {k: v for k, v in found.items() if v} or "無し")
        self.assertEqual({k: v for k, v in found.items() if v}, {})

    def test_phase_rules_state_the_decided_way(self):
        """phases.py の設計の決まりに、決まった進め方（残った崩れとして次へ進む・聞いて止まらない・
        形の崩れはサムネイルと土台から描き直す）が書いてある"""
        rules = docstrings(PHASES)["phases.py の冒頭"]
        for words in ("残った崩れとして次の工程へ進", "聞いて止まらない", "redraw_from_thumbs"):
            self.assertTrue(words in rules, f"phases.py の設計の決まりに「{words}」が書いてない")

    def test_ask_is_kept_for_the_setting_not_for_old_pauses(self):
        """聞く工程の処理を残す理由を、説明が事実どおり（F23 の設定 phase_way と窓 offer_phase_ways につながる所）に書き、
        確かめて誤りだった「前の版の一時停止を再開したときだけ通る道」を理由に書いていない"""
        found = {p.name: [m.group(0) for m in OLD_PAUSE_PATH.finditer(p.read_text(encoding="utf-8"))] for p in ASK_PLACES}
        print("前の版の一時停止を理由にする言い回し:", {k: v for k, v in found.items() if v} or "無し")
        self.assertEqual({k: v for k, v in found.items() if v}, {})
        rules = docstrings(PHASES)["phases.py の冒頭"]
        for words in ("phase_way", "offer_phase_ways"):
            self.assertTrue(words in rules, f"phases.py の設計の決まりに、聞く工程の処理を残す理由（{words}）が書いてない")


if __name__ == "__main__":
    unittest.main()
