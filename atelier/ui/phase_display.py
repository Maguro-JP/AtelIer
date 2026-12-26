"""Pro モードの工程を、利用者に見せる番号と名前に直す。

工程の中には何も描かない工程（目的: 頼みの言葉を数えるだけ）がある。そのまま「工程 1「目的」」と出すと、
利用者には何をしているのか分からず、描く工程の番号も 1 つずれて見えた。
描く流れ（atelier/ai/phases.py）は変えずに、見せる側（進みの欄・ポップアップ・会話・レイヤーの名前）でここを通し、
描く工程だけを 1 から数える。N も描く工程の数にする。
"""
from __future__ import annotations

import re

from atelier.ai.phases import BEHIND_NOTE, HIDDEN, NAMES   # 描かない工程（目的・光源）。利用者に見せる番号と名前から外す（描く側と同じ表）

SHOWN = [n for n in NAMES if n not in HIDDEN]
_PHASE = re.compile(r"工程 (\d+)/(\d+)「([^」]+)」")


def hidden(name: str) -> bool:
    """name は工程の名前か、計画の工程の名前（「アタリ／確かめる 骨組みの比」）"""
    return name.split("／")[0] in HIDDEN


def number(i: int, name: str) -> int | None:
    """描く流れの工程の番号 i（1 から）を、見せる番号にする。描かない工程は None"""
    if hidden(name):
        return None
    return max(1, i - sum(1 for n in NAMES[:max(0, i - 1)] if n in HIDDEN))


def total(n: int) -> int:
    """要る工程の数 n を、描く工程の数にする"""
    return max(1, n - len(HIDDEN))


def relabel(msg: str) -> str | None:
    """描かない工程の知らせは None（出さない）。計画（atelier/ai/phase_plan.py）の「工程 i/n」と「要る工程 a→b」は、
    描く流れが描かない工程を外して数えてあるので、番号は直さない（直すと 2 度引いてずれる）"""
    m = _PHASE.search(msg or "")
    if m and hidden(m.group(3)):
        return None
    return msg


# Pro と Plus の確かめ（検品）は裏で行い、進み具合の欄には出さない。利用者に見せるのは、見出しの 1 行
# 「工程 i/N 名前　累計 m 工程」と、直しが要ったときの短い 1 行だけにする。前は確かめる工程ごとに「見る物: 〜」と
# 「〜: 崩れは見つかりませんでした」が詳細の行に流れ、Plus も確かめの段の名前を出して、描く様子より確かめが目立った
CHECK_KINDS = ("確かめる", "確かめ直す")   # 計画（atelier/ai/phase_plan.py の KIND_WORDS）の確かめの工程
FIX_KIND = "直す"
# 確かめの結果や途中を言う文の印。描く工程の中で届いても、詳細の行には出さない
CHECK_WORDS = ("検品", "確かめ", "崩れ", "読めな", "直りませんでした", "直す前の絵", "誤検出", "見る物")
# Plus の段（atelier/ai/plus_pipeline.py の stage の名前）。確かめの段は出さず、直しの段は短い 1 行にする
PLUS_CHECKS = ("指示と崩れの確認", "仕上がりの確認", "局所修正を見送り")
PLUS_FIXES = ("局所修正を採用", "衣服の固有色だけ修正", "確認済みの背景の汚れだけ修正", "果物の強い反射だけ調整",
              "修正後なぞり・補修", "補修")   # 最後の 1 つは見せる名前（atelier/ai/plus_pipeline.py の stage_label）
FIX_LINE = "直しが要りました"
_PAREN = re.compile(r"（[^（）]*）")


def step_kind(label: str) -> str:
    """計画の工程の名前（「線画／確かめる 線の途切れ」）から、工程の種類（「確かめる」）を返す。種類の無い名前は空"""
    rest = label.split("／", 1)[1] if "／" in label else ""
    return rest.split(" ", 1)[0]


def step_item(label: str) -> str:
    """計画の工程の名前の中の項目（「線画／直す 線の途切れ」なら「線の途切れ」）"""
    rest = label.split("／", 1)[1] if "／" in label else ""
    return rest.split(" ", 1)[1] if " " in rest else ""


def quiet(text: str, label: str, header: bool) -> str | None:
    """Pro と Plus で描いている間に、進み具合の欄の詳細の行へ出す文を決める。
    text は見出しの「工程 i/N「名前」」を外した文、label は今の工程の名前（Plus と工程の前は空）、header は工程の頭の知らせか。
    返す値が None なら詳細の行を変えない。空の文なら詳細の行を消す（確かめの間に前の描く文を残さない）"""
    head = (text or "").strip()
    kind = step_kind(label or "")
    name = next((n for n in PLUS_FIXES if head.startswith(n)), None)
    if name is not None:
        from atelier.ai.plus_pipeline import stage_label
        return f"{FIX_LINE}（{stage_label(name)}）"
    if head.startswith(BEHIND_NOTE):
        return text   # 裏の描き直しは 1 段に 1 分以上掛かり、その間は筆が止まる。「直す」工程でも、何回目の何段目かを隠さない（B-563）
    if head.startswith(PLUS_CHECKS):
        return None
    if kind == FIX_KIND:
        return f"{FIX_LINE}（{step_item(label) or head}）" if header else None
    if kind in CHECK_KINDS:
        return "" if header else None
    if header:
        # 描く工程の説明は出す。説明の中の確かめの断り書き（「（形の検品はここまでで済ませる）」など）だけを外す
        return _PAREN.sub(lambda m: "" if any(w in m.group(0) for w in CHECK_WORDS) else m.group(0), text)
    if any(w in head for w in CHECK_WORDS):
        return None
    return text


# 作る側の都合（裏で描き直した、採らなかった、やり直した）を言う文。進み具合の欄・ポップアップ・状態の帯・スマホには出さない。
# 利用者には待たされている言い訳に読める。記録（debug_log）にはそのまま残す
REDO = re.compile(r"裏で|描き直し|描き直せ|直し直し|やり直し|引き直し|合わせ直し|太らせ直し|採りません|採用しません|採らなかった|試した数")
ASKED = ("赤ペン", "利用者が選びました", "頼まれたので")   # 利用者が押して始めた直しは、していることをそのまま出す
# BEHIND_NOTE の後ろの文（atelier/ai/phases.py の tell_steps に渡す文）から、描いている物の名前だけを取る
_WHAT = re.compile(r"(?:「(?P<stage>[^」]+)」の|(?:線画の)?(?:元の絵の)?(?:小さく写った)?(?P<name>.+?)(?: \d+ か所)?(?:の \d+/\d+ 回目|、強さ))")
_STEPS = re.compile(r"（(\d+/\d+)）\s*$")


def plain(text: str, before: str = "") -> str:
    """進み具合の欄に出す文。作る側の都合を言う文は出さず、前の文 before のままにする。
    描いている途中の知らせ（BEHIND_NOTE）は、描いている所と描画の進みだけにする（「手を描いています（3/20）」）"""
    head = (text or "").strip()
    if head.startswith(BEHIND_NOTE):
        what, steps = _WHAT.match(head[len(BEHIND_NOTE):]), _STEPS.search(head)
        name = (what.group("stage") or what.group("name")) if what else ""
        return (f"{name}を描いています" if name else "描いています") + (f"（{steps.group(1)}）" if steps else "")
    if REDO.search(head) and not any(w in head for w in ASKED):
        return before
    return text


def drawn(rows: list[dict]) -> list[dict]:
    """工程ごとの結果から、描かない工程を外す（レイヤーの名前と会話の番号をそろえる）"""
    return [r for r in rows if not hidden(r.get("phase", ""))]
