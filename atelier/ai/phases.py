"""人の描き方の工程に分けて描く（Pro モード）。工程の調べは docs/knowledge/drawing-phases.md。

人は 1 回で描き上げない。目的を決め、構図を線の構図ラフで 1 枚直接描いて決め、アタリで構図を調整しつつ
体の形・顔と手と足・服と髪と持ち物の下描きを済ませ、線を清書し、初めて色を下塗りし、光源を決めて影を 2 段に置き、
光と艶を足し、最後に縮めて見る・反転して見るで崩れを探す。工程ごとに見る物が決まっていて、崩れを見つけたら、
その崩れが決まった工程まで戻って直す。次の工程は、前の工程で決めた物を土台にして壊さずに足す。線画は色を塗る前の工程で、色のついた絵に上から線を引かない。

設計の決まり（工程の管理の設計は docs/knowledge/drawing-phases.md の「工程の管理の設計」）:
- 13 の工程（PHASES。目的と光源は測るだけで見せない。線画だけの頼みは 6）は人の描き方の段。段の中を、描く工程・確かめる工程（項目ごと、atelier/ai/phase_items.py）・
  直す工程（崩れ 1 つにつき 1 つ）・確かめ直す工程（直した項目だけ）・聞く工程に分け、計画（atelier/ai/phase_plan.py）の表に並べる。
  確かめる工程が崩れを見つけたら、直す工程と確かめ直す工程を表に差し込む。表示・一時停止・聞く所・記録は全部この表から出す
- 描く工程は測らない・直さない。測るのは確かめる工程、直すのは直す工程だけ（前は 1 つの工程の中で描く・測る・直すを全部していた）
- 構図（構図ラフ）を選んだあとは、ゼロから描かない。ただし形・構図・数の崩れ（phase_items.SHAPE_ITEMS）は、構図ラフとアタリで直しきる。
  Pro の線画は、線の太さと色のほかはほぼ完成した絵。形・数の崩れは線画でも確かめて直しきり、清書は形を変えない。
  アタリを描き始める前に、確かめる物の一覧（make_checklist）を作る。工程の途中では、土台・構図ラフ・アタリはどれも 1 回だけ描き、
  種を替えた描き直しも、アタリから構図ラフへ戻る描き直しもしない。囲みの直しで直りきらない形の崩れは、残った崩れとして
  知らせて先へ進む。全部の工程が済んでも検品を通っていなければ、その崩れを決めた工程（形・数はアタリ、線は清書、
  手・足・顔などの囲める崩れは仕上げ）から直しの工程を足して続ける（again）。工程の数・直しの回数・時間では打ち切らず、
  検品を通っていない絵で描き終えない。止めるのは利用者の「止める」と、進みの止まり・メモリの見張りだけ。線画から後の工程は形を直さず、
  形・数の崩れや線画の線の消えを新しく出した工程の出力は採らない（shape_guard、line_guard）
- 土台（2026-11-26 の方針）: アタリの頭で、頼みの言葉そのままで一発の絵を描く（生成 AI の一発は、人間で言う 80 点の構図ラフ）。
  工程の仕事は、その 80 点を 100 点へ磨き上げること。土台は検品一式（頼んだ物・手足顔・体・ゴミ）で測って崩れの重さを基準として持ち、
  最後の絵の重さが土台より小さくなければ完成にしない。土台の絵は画面に出さず、工程の絵として保存もしない
  （見せるのは、白い紙から段階の絵が筆で描き上がる今の流れだけ。土台をいきなり完成品として見せることはしない）
- 土台の手・足・顔が崩れていたら、知らせて、構図ラフの確かめからアタリで確かめる物の一覧へ渡す（描き直さない）。
  土台の崩れはアタリの囲みの直しで直しにいき、直りきらなければ残った崩れとして最後に出す
- 色の工程は、線の段階の絵を土台として確かめてから始める。下塗りの直前に線画のゴミを測り、残っていれば塊そのものだけを消してから色を塗る
  （汚れた土台の上に下塗りを始めると、汚れが色に焼き付く）
- 直しは鉛筆と消しゴムと同じ。今の絵をそのまま土台に、崩れの場所（検品の枠、部位分け、人物の形）だけを囲み、その中だけを描き直す
  （redraw。外は Image.composite で 1 画素も変えない）。囲めない崩れは聞く工程にする。勝手に構図へ戻らない
- 直しの回数に上限は置かない（止めるのは利用者だけ）。止めるのは進みが止まったときで、進まなかった直しは 3 つを合わせて数える:
  絵がほとんど変わらない直し（差の平均が DIFF_MIN 未満、空振り）、門や見張りが採らなかった直し、崩れの重さがそれまでの
  一番軽い所より PROGRESS_MIN 以上下がらない直し。これが NO_PROGRESS 回続いたら、その項目の直しをやめて残った崩れにし、次へ進む。
  同じ操作で同じ結果になる直しは繰り返さない。重さは 0 より下がらず、進んだと数えるたびに PROGRESS_MIN ずつ下がるので、直しは必ず終わる
- 模型に渡す言葉は頼みを訳した言葉だけ。ただし線の工程では、ラフ（構図ラフ・アタリ）は鉛筆のラフの言葉（ROUGH_WORDS）、線画はペンの言葉（PEN_WORDS）、清書は G ペンの言葉（GPEN_WORDS）を足す。渡した言葉は「模型に渡す言葉:」の知らせにし、進み具合の欄の詳細にだけ置く
- 工程の始めには必ず「工程 i/N「名前」」の知らせを出す（i と N は計画の中の見せる工程の番号と数）。工程の番号・要る工程の数・累計の工程の数が
  変わるたびに COUNT_NOTE の知らせを出す（直しで計画が伸びたら、その場で N を増やす）。数は進み具合の欄の 1 行にだけ出し、文にはしない
- 前の工程の絵に描き重ねたら、前の絵の色と明るさに合わせる（phase_tools.guard）
- 描く処理・清書・直し・後処理の出力は、全部 1 つの門（draw の中の admit。物差しは atelier/ai/phase_dirt.py）を通してから次へ渡す。
  前の絵より汚れ（斑点、縁のギザギザ、二重の輪郭、色むら、線の太り）が増えた出力は採らず、前の絵のまま進む。止めない・聞かない。
  絵を次へ渡す所（st["image"] への代入）を足すときは、門を通した絵を渡す（tests/test_phase_dirt.py が見る）
- 確かめ（confirm）を渡すと、13 の工程の 1 つが終わるたびに呼び、「進める」「この工程を描き直す」「言葉を足して描き直す」を受ける
- 止める旗が立ったら、工程の区切りで止まる
- 見つけた崩れは黙って捨てない。工程の項目（covers）に無い崩れは「この工程では直さない（〜で直す・確かめる）」として知らせと記録（deferred）に出し、
  読めなかった検品は項目ごとの訳（unread）で記録する。仕上げで見つけた物は残った崩れにする（deferred_of）
- 進まなかった直しの数え（no_progress）は工程と項目の組ごと。工程をまたいで持ち越さない
"""
from __future__ import annotations

import copy
import gc
from hashlib import sha256
import importlib
import inspect
import json
import math
import os
import re
import sys
import threading
import time
from pathlib import Path

from atelier import without_parts
from atelier.figure import part as figure_part
from atelier.ai import pro_design as _design   # 工程・順番・画材・レイヤーの設計の表（ここに書き写さない）
from atelier.ai import edge_level
from atelier.ai import hand_recount
from atelier.ai import source_polish
from atelier.ai import phase_items as _items   # 線画で直す形・数の項目（LINE_SHAPE_ITEMS）を決める表

# 工程の名前、決める物、見る物、判定の数字
HIDDEN = ("目的", "光源")   # 描かない工程。利用者に見せる番号と名前から外す（atelier/ui/phase_display.py と同じ）。
# 光源は光の向きを測るだけで絵を描かず、利用者の決めた工程の表（Issue #453）に無いので見せない
OLD_NAMES = {"サムネイル": "構図ラフ", "ラフ画": "構図ラフ", "ディテール": "細部"}   # 前の名前 → 今の名前。前の版が残した記録（途中保存、絵の横の工程の記録）を読むときに通す
NO_PREVIEW = ("目的",)   # 絵をキャンバスに出さない工程（描いている途中の絵も、描けた工程の絵も出さない）。描けた工程の絵は SHOW_FROM から出す
SHOW_FROM = "構図ラフ"   # 最初に見える絵は構図ラフ。描けたら窓が工程ごとのレイヤー（構図ラフ・アタリ・描き込みラフ・線画・塗り）に筆で描き込んで見せる。
SKETCH_PHASES = _design.SKETCHES   # 設計の表で清書から後に残さない工程（構図ラフ・アタリ・描き込みラフ）。保存する工程の絵が線のレイヤーの線そのもの（鉛筆・色鉛筆のストロークの絵）の工程。止めた回に「最後に描けた絵」として線画などへ写さない
# 描けたアタリの線も「アタリ」のレイヤーに描いて見せる（利用者の決まり、2026-12-05。ラフ画を描いたらアタリは新規レイヤーに描く）。
# 土台（色の付いた一発の絵）、模型の拡散の途中の絵（ラフ画とアタリは模型に途中の絵を渡させない）、色分けのガイド（アタリの display）、
# 骨組みを重ねた確かめの絵は、show_phase には渡さない。どの工程の絵も保存し、描き終えたら隠したレイヤーに置く
# （atelier/app/window/ai_results.py の _put_phases）
# 工程 → 窓が描くレイヤー。設計の表（atelier/ai/pro_design.py）から読む（色の工程も工程ごとに別のレイヤー）。
# 線の仕上げ（線画だけの頼みの最後の線）は、今の窓が線画のレイヤーに描くので、表（清書）とは別にここで決めている
LAYER_OF = {**{p.name: p.layer for p in _design.PHASES},
            **{name: _design.layer_of(name) for name in _design.ALIASES}, "線の仕上げ": "線画"}
# 工程 → 窓の筆の画材（利用者の設計、2026-12-05）。ラフ画は鉛筆、アタリは色鉛筆（線とパースを引く）、
# 線画はペン、清書は G ペン、色の工程は筆。
# 線画だけを描く頼みの「線の仕上げ」は、清書と同じ G ペン。頼みに画材の指定があれば、線の工程（ここに名前のある工程）はその画材にする（tool_of）
TOOL_OF = {**{p.name: p.medium for p in _design.LINES}, "線の仕上げ": _design.medium_of("線の仕上げ")}   # 設計の表から読む
# 直しの種の番号。種は工程の番号から作る（mseed）ので、清書を工程に足して番号がずれても、前からある工程の直しの種は前の版と同じにする
# （同じ頼み・同じ種で模型に渡る種を変えない）。清書は前の版に無い工程なので、前の番号と重ならない 10（私の推測）
SEED_NO = {"目的": 0, "構図ラフ": 1, "アタリ": 2, "線画": 3, "下塗り": 4, "線の仕上げ": 4, "光源": 5, "影": 6, "ハイライト": 7,
           "細部": 8, "仕上げ": 9, "清書": 10, "明暗": 11, "描き込みラフ": 12}   # 明暗も前の版に無い工程なので、前の番号と重ならない 11。
# 構図ラフは前のラフ画、細部は前のディテールの番号のまま。描き込みラフは前の版に無い工程なので 12（私の推測）
ROUGH_WORDS = "rough pencil sketch, light sketchy lines, construction lines, monochrome, greyscale, white background, no color"   # ラフ画の言葉（鉛筆や色鉛筆でさっと描く）。ラフ画・アタリで頼みの訳に足す
PEN_WORDS = "lineart, clean inked lines, monochrome, greyscale, white background, no color"   # 線画の言葉（ペンでなぞって描く）。線画で頼みの訳に足す
DETAIL_WORDS = "detailed texture, fine details, intricate details, delicate details"   # ディテールの言葉（質感の足し方だけ。新しく描く物の言葉は入れない）。ディテールで頼みの訳に足す
MAJOR_INK = 48   # 清書で線画の線をなぞり直すとき、線の真ん中がこれより暗ければ主の輪郭（線画の主の線は 22、補足は 68 の色で引く。間を取った私の推測）
GPEN_WORDS = "clean inked lines drawn with a G-pen, varied line weight, tapered stroke ends, bold outer contours, thin inner lines, monochrome, greyscale, white background, no color"   # 清書の言葉（Gペンで仕上げる）。線の仕上げで頼みの訳に足す
WATERCOLOR_WORDS = "watercolor painting, soft translucent color washes, wet edges, paper texture"   # 画材に水彩の指定があったときだけ使う言葉
# 画材（draw_tools の BRUSHES の名前と、色鉛筆の color_pencil）→ 模型に渡す描き方の言葉。色鉛筆の指定は、前に鉛筆として読んでいた頃と
# 同じ言葉を渡す（模型へ渡す画材の言葉を増やさない）。色鉛筆として読むのは、窓の筆（tool）を色鉛筆にするため
BRUSH_WORDS = {"pencil": ROUGH_WORDS, "color_pencil": ROUGH_WORDS, "pen": PEN_WORDS, "gpen": GPEN_WORDS, "watercolor": WATERCOLOR_WORDS}
MEDIUM_WORDS = (("gpen", ("gペン", "g-pen", "g pen", "gpen")),
                ("color_pencil", ("色鉛筆", "colored pencil", "coloured pencil", "color pencil", "colour pencil")),   # 鉛筆を含むので先に見る
                ("pencil", ("鉛筆", "pencil")),
                ("watercolor", ("水彩", "watercolor")),
                ("pen", ("ペン", "pen")))   # 頼みの言葉の中の画材の指定。Gペンは「ペン」を含むので先に見る
# 窓の筆だけを替える画材の指定（ブラシの欄の足した画材）。模型に渡す言葉と描く側の線の道（request_medium）は変えない
# （改悪しない決まり: 前の版と同じ頼みで模型に渡る言葉を変えない）。「筆ペン」は「ペン」を、「鉛筆（H）」は「鉛筆」を含むので、
# request_medium より先に見る。パステルカラー（淡い色）は色の語で、画材の指定ではない
TOOL_MEDIUM_WORDS = (("brush_pen", ("筆ペン", "墨で", "墨汁", "水墨", "brush pen", "sumi")),
                     ("hard_pencil", ("硬い鉛筆", "硬めの鉛筆", "hの鉛筆", "2hの鉛筆", "4hの鉛筆", "h の鉛筆", "2h の鉛筆",
                                      "hard pencil", "h pencil", "2h pencil", "4h pencil")),
                     ("charcoal", ("木炭", "charcoal")),
                     ("pastel", ("パステル", "pastel")))
NOT_MEDIUM = ("入れ墨", "パステルカラー", "パステル調", "パステルトーン", "pastel color", "pastel colour", "pastel tone", "pastel hair",
              "pastel pink", "pastel blue", "pastel green", "pastel purple", "pastel yellow")
LINE_ART_WORDS = ("線画", "モノクロ", "白黒", "線だけ", "monochrome", "greyscale", "grayscale", "line art", "lineart")   # 線画で終わる頼みの言葉


# Final-output restrictions are stronger than a mention of an ink stage.
_LINE_ONLY = re.compile(r"線画(?:のみ|だけ)|線だけ|白黒|モノクロ|"
                        r"\b(?:monochrome|gr[ae]yscale|black and white|line ?art only|ink only)\b")
_NO_COLOR = re.compile(r"(?:下塗り|着彩|彩色|色塗り|着色)(?:は)?(?:なし|無し|不要)|"
                       r"\b(?:no|without) (?:colou?r(?: fill|ing)?|flat colou?rs?)\b")
_COLOR_WORK = re.compile(r"下塗り|着彩|彩色|色塗り|着色|色を(?:塗|つけ|付)|"
                         r"\b(?:colou?r fill|flat colou?rs?|base colou?rs?|colou?ring|underpaint(?:ing)?)\b|"
                         r"\b(?:red|blue|green|yellow|purple|pink|orange|brown|white|black) fill\b")


# 「白黒の猫」「black and white cat」のように、白黒・モノクロが描く物の 1 つを言うだけの言葉。絵全体の指定（「白黒の絵」「白黒で」
# 「black and white illustration」）とは分け、線画だけの判定から外す。外さないと、頼んだ背景や首輪の色を塗らなかった（#404）
_SUBJECT_MONO = re.compile(r"(?:白黒|モノクロ)の(?!絵|画|イラスト|線画|作品|スケッチ|写真|漫画|マンガ|まんが|世界|トーン|$)|"
                           r"\b(?:black and white|black-and-white|monochrome)\s+(?!(?:drawing|image|illustration|picture|art|artwork|"
                           r"style|sketch|line ?art|lines|photo|photograph|comic|manga|painting|render|rendering|ink|only|tones?)\b)(?=[a-z])")


def _without_subject_mono(text):
    return _SUBJECT_MONO.sub(" ", text)


def wants_line_art(prompt, *, request=None) -> bool:
    """Choose an ink-only output, not a color picture that happens to include ink."""
    p = _without_subject_mono((prompt or "").lower())
    original = _without_subject_mono((request or "").lower())
    if original and (_LINE_ONLY.search(original) or _NO_COLOR.search(original)):
        return True
    if original and _COLOR_WORK.search(original):
        return False
    if _LINE_ONLY.search(p) or _NO_COLOR.search(p):
        return True
    if _COLOR_WORK.search(p):
        return False
    return any(w in p for w in LINE_ART_WORDS)


# 線を残し強める画風の言葉（私の推測）。線は下絵として扱い、色で消えてよい。線を残す・戻す・線の途切れを崩れに数えるのは、
# 漫画やイラストなど線を強調する画風の頼みのときだけ（利用者の決まり）。線画で終わる頼み（LINE_ART_WORDS）も含む
STRONG_LINE_WORDS = ("漫画", "マンガ", "まんが", "コミック", "アニメ塗り", "セル画", "ペン画", "線画", "主線", "イラスト調",
                     "manga", "comic", "anime coloring", "cel shading", "cel-shaded", "ink drawing", "inked",
                     "thick outline", "bold lines", "lineart", "line art")


def wants_strong_lines(prompt) -> bool:
    """線を残し強める画風の頼みか。既定（False）では、色の工程のあとに線を戻さず、線の途切れを崩れに数えない"""
    p = (prompt or "").lower()
    return wants_line_art(prompt) or any(w in p for w in STRONG_LINE_WORDS)


# 画材の語が、描き方の指定か、描く物（小物）かを分ける言葉（#405）。「ペンを持つ少女」「a girl holding a pen」
# 「水彩セット」「a watercolor paint set」は描く物で、工程の画材を変えない。描き方の指定は「鉛筆で」「ペン画」「水彩の風景」
# 「pencil drawing」「drawn in pencil」「1girl, colored pencil」の形
_JA_MEDIUM_AFTER = re.compile(r"(?:で|画|の|風|調|タッチ|っぽ|らし|描|書|仕上|$|[、。,，.\s!！?？)）])")
_EN_STYLE_AFTER = re.compile(r"(?:\s|-)*(?:drawing|sketch|painting|illustration|art|artwork|style|line|lines|linework|lineart|"
                             r"stroke|strokes|rendering|render|study|work|wash|washes|texture|look|technique|shading|hatching|"
                             r"and ink|on paper|portrait|piece|image|picture)\b")
_EN_MEDIUM_BEFORE = re.compile(r"(?:\b(?:drawn|painted|sketched|done|rendered|made|inked|drawing|painting|sketching|draw|paint|sketch)"
                               r"\s+(?:with|in|using)\s+(?:an?\s+|the\s+)?|\bin\s+)$")
_EN_PROP_AFTER = re.compile(r"\s*(?:paint\s+)?(?:set|box|case|holder|kit|palette|tube|paint|pan|tin|pouch|cup|pot|sharpener|cap|stand)s?\b")
_EN_PROP_BEFORE = re.compile(r"\b(?:a|an|the|this|that|her|his|their|my|your|its|our|some|two|three|four|five|several|many|one|"
                             r"holding|holds|hold|held|carrying|carries|carry|grabbing|grabs|gripping|grips|with|using|uses|"
                             r"has|have|having|and|or|of)\s+(?:[a-z-]+\s+)?$")


def _medium_word(low, words) -> bool:
    """頼みの言葉（小文字）に、画材の語が描き方の指定として入っているか（描く物の画材は数えない）"""
    for w in words:
        for m in re.finditer(r"(?<![a-z])" + re.escape(w) + r"(?:s)?(?![a-z])", low):
            before, after = low[:m.start()], low[m.end():]
            if not w.isascii():
                if _JA_MEDIUM_AFTER.match(after):
                    return True
                continue
            if _EN_STYLE_AFTER.match(after) or _EN_MEDIUM_BEFORE.search(before):
                return True
            if _EN_PROP_AFTER.match(after) or _EN_PROP_BEFORE.search(before):
                continue
            return True
    return False


def request_medium(prompt):
    """頼みの言葉に画材の指定があれば、その画材（draw_tools の BRUSHES の名前）。無ければ None。
    「鉛筆の画像」のような指定がある場合だけ、その指定の画材で描く（利用者の指示、2026-11-27）。
    指定は工程の既定の画材（ラフ=鉛筆、線画=ペン、清書=Gペン）より勝つ。描く物として出てくる画材（ペンを持つ人、水彩セット）は指定にしない"""
    low = (prompt or "").lower()
    for kind, words in MEDIUM_WORDS:
        if _medium_word(low, words):
            return kind
    return None


def request_tool_medium(prompt):
    """窓の筆の画材の指定。足した画材（TOOL_MEDIUM_WORDS）があればその名前（tool_ops.BRUSH_OF の鍵）、無ければ request_medium。
    足した画材は窓の筆だけを替え、模型に渡す言葉は前のまま（request_medium の読み）にする"""
    low = (prompt or "").lower()
    for w in NOT_MEDIUM:
        low = low.replace(w, " ")
    for kind, words in TOOL_MEDIUM_WORDS:
        if _medium_word(low, words):
            return kind
    return request_medium(prompt)
BASE_COLOR = 0.6   # 下塗り: 線の絵に初めて色をのせるときの描き重ねの強さ（線を残して色を付ける。私の推測）
BASE_OVER = 0.52   # 下塗り: 土台の色を線の下に敷いた絵に描き重ねる強さ（色と線の位置を残して塗り直す。私の推測。直しの強さの段と重ならない値にして、記録で見分ける）
BASE_GRAIN_MOST = 0.02   # 下塗り: 色の粒（ブツブツ）の割合がこれを超えたら、面の色に寄せて平らにする
THUMB_SHAPE = True   # ラフ画で形・構図・数を全部確かめ、崩れはアタリで確かめる物の一覧へ渡す（描き直さない）。偽の検品の回数で
                     # 組んだ前からの試験（tests/test_phases.py）は、アタリより後の直しだけを見るためにこれを切る。描く処理では切らない
PHASE_TAG = "atelier_phase"   # 工程の絵に付ける印（Image.info）。窓はこの印のある絵を途中の絵ではなく工程の絵として置く
TOOL_TAG = "atelier_tool"     # 模型の拡散の途中の絵（工程の印の無い絵）に付ける、今描いている工程の画材（tool_of の名前）。窓はこの画材の筆で描き込む
BASE_TAG = "atelier_base"     # 土台の絵の印。土台は on_base の専用の渡し口で窓へ渡す（preview には流さない）。この印は、万一 preview に土台が混ざっても窓が出さないための受け止め用に残す

# 工程ごとの（名前、決めること、見る物、判定の数字）。どの題材（風景・無機物・動物・空想・文字・記号・人物）にも通じる言葉で書く。
# 人物や動物の部位（顔・目・手・足・体）は、その題材のときだけ FIGURE_NOTES を足して見せる（phase_texts）。
# 前は人物の描き方で書いてあり、風景や文字の頼みでも工程の説明に「手・足・顔」「目の光」が出ていた
PHASES = [
    ("目的", "何を一番見せるか（主役）", "頼み", "頼みの言葉の数、主役の言葉"),
    ("構図ラフ", "小さな鉛筆ラフで主役・配置・大きな形・画面の重心を決める（細部は描き込まない。形・構図・数の崩れはアタリで確かめる物に入れる。描き直さない）",
     "頼んだ物、頼んでいない物、物の数、主役の形と位置、位置ずれ、画角、画面の重さ",
     "描かれていない物、頼んでいない物、離れた物、地平線の傾き、重さの片寄り（weight_x）"),
    ("アタリ", "構図の調整と下描き（主役と物の形・大きさ・位置を、箱・円柱・球などの形と遠近の線で取る。風景なら地平線と奥行き）",
     "主役の形と位置、頼んだ物", "描かれていない物、地平線の傾き"),
    ("描き込みラフ", "アタリを土台に、題材に要る形と細部を鉛筆だけで描き込み、明暗も鉛筆で示す（構図とアタリの線は変えない）",
     "描き込んだ細部と鉛筆の明暗", "描き込んだ鉛筆の線の数"),
    ("線画", "細いペンで、太さのそろった線画を描く（強弱と仕上げは次の清書。形の検品はここまでで済ませる）", "輪郭の途切れ、線のメリハリ、頼んだ物の形", "外の輪郭の途切れ（gap）、線の明るさの差（contrast）、描かれていない物"),
    ("清書", "G ペンで線に強弱を付け、ゴミを消して線を仕上げる", "輪郭の途切れ、線のメリハリ、ゴミ", "外の輪郭の途切れ（gap）、線の明るさの差（contrast）、ゴミの数"),
    ("下塗り", "面ごとの色", "色の塊、色の数", "色の数（colors）"),
    ("光源", "光の向き 1 つ", "光の来る側", "左右・上下の明るさの差（dx, dy）"),
    ("細部", "下塗りした面に、頼みの言葉だけで質感と小さい印を描き足す（線は前の絵のまま。新しい物も質感の言葉も足さず、前より汚れる描き重ねは採らない）", "増えた斑点・ブツブツ", "工程の入り口から増えた斑点とブツブツの数（new_specks、new_bumps）"),
    ("影", "影 1 段目・2 段目", "影の向きのそろい、影が光より明るくないか", "影の側の暗い画素の割合（shade_share）、影と光の明るさの差"),
    ("明暗", "光の向きに沿って、主役の光の側を少し明るく、影の側を少し暗くする（面の明るさの流れ）", "影が光より明るくないか", "影と光の明るさの差"),
    ("ハイライト", "光と艶（物の艶、水の光、葉のつや）", "水の光、葉のつや", "水の明るさの広がり、葉の明るさの広がり"),
    ("仕上げ", "全体の崩れ", "縮めて見る、反転して見る、主役の形（車はタイヤの丸み、左右対称、遠近の収束）", "縮めた明るさの差、タイヤの丸み、対称、遠近の線の角度"),
]
# 人物（person）と、顔・目・足のある人以外（face: 動物・架空の生き物・人型ロボット）のときだけ足す説明。
# 値は工程の名前 → （決めることに足す言葉、見る物に足す言葉、判定の数字に足す言葉）。空の言葉は足さない
FIGURE_NOTES = {
    "person": {
        "構図ラフ": ("", "人数、体の形（重心と等身、骨組みの比）、手・足・顔の数と位置", "人数、重心（balance）、等身（heads）、骨の長さの比、手・足・顔の崩れの数"),
        "アタリ": ("人物は体・顔・手足", "人数、立てるか・等身・手・足・顔", "重心のずれ（balance）、等身（heads）、人数、骨の長さの比、目の傾き（eye_tilt）、手・指・足・顔の崩れの数"),
        "線画": ("", "", "手・足・顔の崩れの数"),
        "ハイライト": ("目の光", "目の中の光", "両目の一番明るい画素（eye_max）"),
        "細部": ("顔の枠も前の絵のまま", "", ""),
        "描き込みラフ": ("人物は髪・顔・服・手", "", ""),
        "仕上げ": ("", "顔の左右", "手・足・顔・体の崩れの数、顔の反転の差（asym）"),
    },
    "face": {
        "構図ラフ": ("", "顔・足の数と位置", "足・顔の崩れの数"),
        "アタリ": ("生き物は体・顔・足", "顔・足", "足・顔の崩れの数"),
        "線画": ("", "", "足・顔の崩れの数"),
        "ハイライト": ("目の光", "目の中の光", "両目の一番明るい画素（eye_max）"),
        "仕上げ": ("", "顔の左右", "足・顔の崩れの数、顔の反転の差（asym）"),
    },
}


def phase_texts(kind: str) -> list:
    """題材の種類（subject_kind の person・face・object）に合わせた工程の説明。物・風景・文字などは PHASES のまま"""
    notes = FIGURE_NOTES.get(kind) or {}
    out = []
    for name, *texts in PHASES:
        add = notes.get(name)
        if add:
            texts = [f"{t}、{a}" if a else t for t, a in zip(texts, add)]
        out.append((name, *texts))
    return out


NAMES = [p[0] for p in PHASES]
# ラフ画は土台（頼みの言葉そのままの 1 枚。工程の数は減らさない）から抜くので、ラフ画だけの大きさ・工程の数の割合は持たない。
# 前はラフを半分の工程の数で別に描き、土台もアタリの頭で描いていた（ゼロから 2 枚）。今はゼロから描くのは土台の 1 枚だけで、序盤は前より短い
# 描く工程の数（ステップ数）は、土台・アタリ・線画・直しのどれも設定のまま描く。時間を理由に減らさない（質が先。
# 前は土台を 20、アタリを 0.5 倍、線画を 0.8 倍に減らしていた）
LINE_STRENGTH = 0.6   # 下描き: アタリの線に沿う強さ（T2I-Adapter の効き。0.8 では霞みと枠が出た）
LINE_INK_KEEP = 0.6   # 線画: ペンなぞりのあと、濃い線の割合が土台のこの割合を切ったら線の暗さを戻す（私の推測）
REFINE = 0.45         # 下描き: アタリの絵に描き重ねる強さ（色と明るさを残す）
REPAINT = 0.35        # 服・髪・持ち物: 描かれていない物を足すときの描き直しの強さ（形は残す）
FIX = 0.55            # 顔・手・足の直し: 崩れた枠の中だけを描き直す強さ（1 回目）
WIDE_FIX = (0.6, 1.5)   # 標準の画質の直し（FIXES）で直らなかった手だけに掛ける、（強さ, 絵を広げる倍率）。広げない手は指が数画素の幅しか無く、
                      # 本物の模型で 12 枚描くと、指先がにじむ・手が消えるなどで崩れた。広げると指の線が分かれた。時間が掛かるので最後の 1 回だけ
FIXES = (0.45, 0.5, 0.55, 0.6)   # 直しの強さは少しずつだけ上げる。同じ強さでは崩れた指の形をなぞって同じ崩れが残った（昔の記録）が、
                      # 一気に強くすると囲みの中を丸ごと描き直す形になり、変化が大きくて崩れる。小さい変化を繰り返すと
                      # 崩れずに整っていく（利用者の指摘: 一気に消して一気に描くと崩れやすい）
SMALL_HAND = 192      # 標準の画質の元の絵で、崩れた手の枠の長い辺がこれ以下なら、広げずに描くのは初めの強さの 1 回だけにして、次は広げて描く（WIDE_FIX）。
                      # 本物の模型の 7 回の記録で、広げない 2〜4 回目の描き直しは 22 回のうち 1 回しか採れなかった。測った手は 151〜172。境目は私の推測
HAND_GAIN = 0.45       # 手の描き直しを採るのに要る、元の手との見比べの点（Checks.hand_change）。本物の模型の回の 30 組で、読める手を溶かした直しは
#                        0.44 以下に集まり、指の間の欠けを直した手は 0.48 以上だった（溶けた手 10 組のうち 2 組は 0.85 以上で、まだ通る）
LIFT = 0.3            # 小さい顔の描き込み: 顔と髪の囲みの中を、頼みの言葉で描き直す強さ。本物の模型の 3 枚で、0.3 は同じ顔のまま瞳とまぶたが整い、
                      # 0.4 は 1 枚で目と鼻が両目の間の 0.28 動き、0.5 は顔の向きがずれた
POLISH = 0.2          # 仕上げの前の高画質の描き込みの強さ。線を保つ拡大で広げてから掛ける。本物の模型で、普通の引き伸ばしに 0.3〜0.5 で掛けた 9 枚は
                      # 顔と髪が元の絵よりぼけて採れず、線を保つ拡大に 0.2 は指・目・輪郭が整った。0.3 は顔つきが変わり、親指が短くなった
LIFT_LEAST = 256      # 小さい顔の描き込み: 短い辺がこれより小さい絵には掛けない（模型の升目が 32 個に満たず、描き込む細部が入らない。私の推測）
LIFT_EYES = 80.0      # 小さい顔とみる両目の間（画素）。測ったのは 50〜56。大きい顔は模型が細部まで描けているので触らない（私の推測）
LIFT_TRIES = 3        # 小さい顔の描き込みで、種を替えて試す回数。悪い所は採否で捨て、だめなら元の顔のまま（私の推測）
POLISH_REACH = (0.6, 0.9, 1.35)   # 高画質の描き込みで崩れた手・足・顔を元の絵に戻す囲みの半径（枠の長い辺に掛ける）。戻しても崩れと読まれたら次の値に広げる。初めの値は直しの囲みと同じ。広げ方は私の推測
POLISH_FLAT = "広げて描けない"   # 高画質の描き込みをしない・採らない訳。メモリの予算で、絵を広げずに同じ大きさで描くことになる機械。本物の模型で同じ大きさのまま描き込むと、絵は細かくならず、目・取っ手・手すりの受けの形が変わった（B-888）
POLISH_TRIES = 1      # 仕上げの前の高画質の描き込みの回数。種を替えて 3 回描いた本物の模型の回は、約 38 分かけて絵が見て分かるほど変わらなかった
TOUCHED = 0.1         # 直しの確かめ: 手・足・顔の枠のうち、描き直した所がこの割合より少なければ、その手・足・顔は触っていないとみる（私の推測）
FACE_MOVED = 0.25     # 小さい顔の描き込み: 目と鼻が、両目の間のこの割合より動いた絵は採らない（同じ顔のままの 3 枚は 0.21 まで、別の顔は 0.35）
SHINE = 0.35          # 目の光の直し: 目の囲みの中だけを描き直す強さ
DETAIL_LEAST = 0.03   # ディテール: 主役の内側の質感の密度がこれ未満なら、ディテールが薄い（私の推測）
SPECKS_MOST = 8       # ディテール: 描き重ねで増えた新しい暗い塊（ゴミの線・点）がこれを超えたら採用しない
FLAT_KEEP = 0.35      # 直し: 囲みの中の質感（明るさのばらつき）が直す前のこれ未満になったら、塗りつぶしとみて採用しない
FORM_CRUSH = 0.5      # 完成の判定: 最後の絵の質感の密度と鋭さが、両方とも土台のこれ未満なら、形が潰れたとみる
TONE_CRUSH = 0.85     # ディテール: 描き重ねでコントラストが元のこの割合を切ったら、影や濃い細部が潰れたとみて採用しない（私の推測）
DETAIL_CRUSH = 0.7    # ディテール: 描き重ねで質感の密度が元のこの割合を切ったら、細部が潰れたとみて採用しない（私の推測）
COLORS_MOST = 14      # 下塗り: 人物の 2% 以上を占める色がこれより多ければ、色が散っている（私の推測）
COVERAGE_MORE = 0.02  # 下塗り: 紙の色のままの割合が、土台よりこれだけ増えたら塗り残し（土台と比べられないときだけ使う。比べられるときは、土台でも白い所を白く描いた物として初めから外す。私の推測）
COVERAGE_MOST = 0.10  # 下塗り: 主役の輪郭の内側で紙の色のままの割合がこれを超えたら、塗り残し（私の推測）
LINE_FAT_MOST = 0.5    # 下塗り: 描き重ねで線のすぐ外側に増えた暗い画素が、線の画素のこの割合を超えたら、線が太ったとみる（私の推測）
LINE_KEPT_DROP = 0.03  # 線画から後の工程の出口: 清書の線が残る割合（pt.line_kept）が入り口の絵よりこれだけ下がったら、その工程の出力を採らない（私の推測）
LINE_LOSS_MOST = 0.02  # 色・仕上げの工程の出口: 清書の線のうち、合成で暗く残っていない割合がこれを超えたら埋もれ（私の推測）
PEN_SKIP = ("hard", "width")   # 門で比べない項目: 鉛筆のラフをペンでなぞる所。ペンの線は鉛筆より縁が締まり、太くなるのが正しい
LINE_SKIP = ("hard",)          # 門で比べない項目: 色の絵に清書の線を戻す・乗せる所。色の面に黒い線が乗ると、縁の明るさの段は必ず大きくなる（線を強調する画風の頼みのときだけ通る所）
DIFF_MIN = 0.5       # 前の絵との画素の差の平均（0〜255）がこれ未満なら「変わらなかった」として数えない（私の推測）
MEND = (0.45, 0.5, 0.55, 0.6, 0.65, 0.7)   # 囲みの直しの強さ。上げる幅は小さくする（FIXES と同じ理由。一気に変えない）
GROW = 12            # 囲みを広げる画素の数（1 段ごと）。直しの縁で切れた線や接合部は、広げた囲みで
                      # 描き直して初めてつながる（囲みの中だけでは、縁の切り口が残る）。変化を小さくするのは
                      # 強さの上げ幅と「1 枠ずつ」で行う（利用者の指摘: 一気に消して一気に描くと崩れる）
RESTART, GO_ON, REDPEN = "restart", "go", "redpen"   # REDPEN の答えは ("redpen", 囲みの白黒の絵の道)
RETRY_FINAL = "retry_final"   # 最終検品から前の工程へ戻って描き直す答え。回数で打ち切らない
NO_PROGRESS = 3      # 替える手の数。進まなかった直し（絵が変わらなかった空振り、門や見張りが採らなかった直し、崩れの重さが
                     # 一番軽い所から下がらない直し）がこの回数続いたら、手を替え尽くしたとして残った崩れにする。空振りを別枠
                     # （前の IDLE_MOST = 6）で数えると、強さの段を全部試し、絵の変わらない 1 回 11〜13 分の直しが 6 回続いた。
                     # 進んでいる間は回数で切らない（私の推測の値）。
                     # 数えは工程ごと（工程と項目の組）。前はアタリで数えた 3 回が仕上げに持ち越され、仕上げの直しを
                     # 1 度も試さないまま「3 回続けて手を替えても変わりませんでした」と出ていた
MENDS = NO_PROGRESS  # 前の名前。今は回数の上限ではなく、続けて進まなかった直しの数を指す
PROGRESS_MIN = 0.5   # 崩れの重さ（_severity）がこれ以上下がった直しだけを「進んだ」と数える。わずかな揺れで回り続けない
# 直しの回数は精度のために削らない（利用者の指摘: 問題は回数ではなく速度）。
# 序盤で時間をかけないのは、回数ではなく 1 回の直しを速くすることで守る
FIX_WORDS = {"hand": "correct hand, five fingers, anatomically correct fingers",
             "foot": "correct foot, five toes, anatomically correct toes",
             "face": "correct face, anatomically correct face",
             "tire": "correct round tire, circular wheel, round tire",
             "perspective": "correct perspective, converging lines, vanishing point on horizon"}   # 枠の種類ごとの、直す内容の言葉
WHOLE_READ_ITEMS = ("人数", "頼んだ物", "物の重複", "架空の物")   # 絵全体を読むタガー・検出器が答える、物の有無と数の項目
COMPOSITION_ITEMS = ("頼んだ物", "架空の物", "位置ずれ")
# 絵全体の形・数・骨組みの項目。ラフ画とアタリで決め、線画から後（LATE_FROM 番目の工程から）は直さない（確かめて知らせるだけ）。
# 手・足・顔は囲みの中だけを直す小さな直しなので後の工程でも直すが、囲みが無いときに形全体を描き直す直しはしない
FORM_ITEMS = ("人数", "重心と等身", "骨組みの比", "画角")
PEN_LEFT = "赤ペンで囲んだ所は、強さと種を替えて描き直しても、外の線とつながる形になりませんでした。残った崩れとして数えます。囲みを広げると直せることがあります"
JOIN_STRENGTH = 0.5   # 直した所と外の線がつながらない所だけを描き足す強さ（私の推測）
SEAMS_KEPT = 12       # 縁を確かめ続ける、前の直しの数
REJOIN_TRIES = 3      # 前の直しの縁の食い違いを、1 つの工程の中で手を替えて直す回数
LATE_FROM = 4   # 線画の番号（目的 0、構図ラフ 1、アタリ 2、描き込みラフ 3、線画 4）
# Pro の線画で確かめて直しきる形・数の項目。位置ずれ（体から離れた物）と画角（地平線）は画素から測る物差しで、線だけの絵では
# 服のしわや背景の線を離れた物・地平線と数える（m_thumbs の注と同じ）。この 2 つは色の絵のアタリで直しきり、線画では直さない
LINE_SHAPE_ITEMS = tuple(it for it in _items.SHAPE_ITEMS if it not in ("位置ずれ", "画角"))
# 模型で描き直さない直し（純粋な操作）。直す工程には、必ず対応する検品がある
PURE_OPS = ("rotate", "thicken", "erase", "shine", "catchlight", "mirror", "detail", "erase_detached",
            "blotch", "cover", "posterize", "fill_text", "eye_color", "streak", "prominence", "saturate", "see_through", "restore_perspective", "hand_ghost", "join_lines", "level_lines", "rejoin",
            "flip_face", "region_reference")
# 見つけて知らせるだけの崩れ（atelier/qc/picture_flaws.py）。直す手がまだ無い、または直すと絵を崩す物は、直しを差し込まずに
# 残った崩れとして最後に出す（完成にしない）。
# 左右で違う目の色は瞳の色合いをそろえ、端の縦の筋は筋の所だけ横にならす。透けた脚は脚と背景の境に輪郭を戻す。
# どれも純粋な操作で直す（直す手が出来た物から、ここを外して直しに回す）
# 説明の付かない物は、腕と胴の間の背景のような描けている所も拾う検品で、体の検品（sanity）はもう崩れの言葉を
# 出さず、ラフ画とアタリが件数を記録して知らせるだけにしている（工程の項目にも入れない）。ここに残すのは、
# この言葉がどこから届いても直さないため。枠を四角ごと周りの色で埋めると抱えた持ち物や腕の縁まで消え、
# 項目の無い崩れは模型の描き直しに落ちる（間違えた線だけを消し、広く消さない）
REPORT_ONLY = {"説明の付かない物": "説明の付かない領域を直す手はまだありません。知らせて残します（誤検出率を測る段階）"}


@figure_part("phases.fix_words")
def fix_words(regions, asked=""):
    """枠の種類（hand/foot/face）から、直す内容の言葉を作る。直す言葉が無い種類は入れない。
    顔の枠だけは、頼みの言葉（asked）をそのまま渡す。「正しい顔」とだけ渡すと、模型は髪も目の色も表情も知らずに別の顔を描き、
    茶色の瞳が水色の平らな丸に、口と眉も別の形になった（本物の模型、強さ 0.4。頼みの言葉なら同じ強さで顔が保たれ、
    瞳の形が整った。B-506）。手と足は、頼みの文を渡すと囲みの中で場面を描こうとするので、今までどおり直す内容だけを渡す"""
    if asked and regions and all(t == "face" for _b, t in regions):
        return asked
    seen = []
    for _b, t in regions or []:
        w = FIX_WORDS.get(t)
        if w and w not in seen:
            seen.append(w)
    return ", ".join(seen)
COMPLEMENT_NOTE = "AI の補完の指示: "   # 思考の模型が足した言葉。利用者の頼みの言葉とは別に、詳細にだけ出す
AHEAD = ("アタリ", "描き込みラフ", "線画", "清書")   # 原画の直しが済む前に、筆が先へ進める工程（このあとにトーンが続く）
COLOURS = ("下塗り", "細部", "影", "明暗", "ハイライト")   # 直しが済んでから始まる工程
QUEUE_MOST = 6   # 窓の筆へ渡して、描き終わりをまだ確かめていない絵の数の上限。着いたら裏が待つ（私の推測）
BEHIND_NOTE = "裏で描き直しています: "   # 筆が止まっている間も、裏の模型がどの部位の何回目・何段目かを見せる知らせ。欄と状態の帯がこの頭で見分ける
COUNT_NOTE = "工程の数: "   # 進み具合の欄の 1 行「工程 i/N 名前　累計 m 工程」の数だけを渡す知らせ。欄が読んで行を書き換え、文としては出さない


def count_note(i: int, n: int, total: int) -> str:
    """今の工程の番号 i、今わかっている要る工程の数 n、直しを含めてここまでに描いた工程の数 total を、欄へ渡す知らせにする"""
    return f"{COUNT_NOTE}{i}/{n}、累計 {total}"


WORDS_NOTE = "模型に渡す言葉: "   # この頭の知らせは会話に出さず、進み具合の欄の詳細にだけ置く（atelier/panels/activity_panel.py）
GO, REDO, WORDS = "go", "redo", "words"   # 工程の確かめの答え


class Checks:
    """工程ごとの検品。試験はこの組を偽物に差し替える"""

    @staticmethod
    def request(image, prompt):
        from atelier.qc import request_check as requestcheck
        return requestcheck.check(image, prompt)

    @staticmethod
    def body(image, prompt, tags=None):
        from atelier.person import sanity
        return sanity.check(image, prompt, tags=tags)

    @staticmethod
    def points(image):
        """体の 17 点（VitPose）。同じ絵は 1 回だけ推論する（twostage._vitpose が置いておく）"""
        from atelier.ai import two_stage as twostage
        return {"readable": True, "points": twostage.keypoints(image)}

    @staticmethod
    def things(image):
        """絵の中の物の種類と枠"""
        from atelier.person import sanity
        return {"readable": True, "things": sanity.find_things(image.convert("RGB") if image.mode != "RGB" else image)}

    @staticmethod
    def finger_points(image):
        """読めた手ごとの関節 21 点（絵の座標）"""
        from atelier.person import hand_check
        return {"readable": True, "hands": hand_check.finger_points(image.convert("RGB"))}

    @staticmethod
    def hand_change(before, after, boxes):
        """同じ所の手の描き直しが、枠ごとにどれだけ良いか。1 より大きければはっきり良く、-1 より小さければはっきり悪い。比べられない手は None。
        拡張に手の判定が無い（前の版の拡張、拡張なし）・判定の模型が無いときは readable が偽"""
        try:
            judge = importlib.import_module("atelier.person.hand_judge")
        except ImportError:
            return {"readable": False, "reason": "CharacterDesigner の拡張に、手の見比べの部品がありません"}
        gains = judge.compare(before, after, boxes)
        if gains is None:
            return {"readable": False, "gains": [], "reason": "手の見比べの模型か、それを読む部品がありません"}
        return {"readable": True, "gains": gains}

    @staticmethod
    def points_lacking(image, kp) -> str:
        """体の点が足りないときの崩れの文（足りていれば空）。要る点の数は絵で決める。主役が絵の下の縁で切れている絵
        （上半身の絵など）は、腰から下・手が絵に無いので、顔と両肩だけを要る点にする。前は 17 点のうち 10 点を必ず要るとし、
        上半身の絵（顔と肩の 7 点）を「骨組みが読めない」にして、アタリの工程で絵に無い物を描き直させていた"""
        try:
            from atelier.ai import phase_tools as pt
            m = pt.subject_mask(image)
            cut = bool(m.any() and m[-1].any())
        except Exception:   # noqa: BLE001  主役の形が取れなければ、前と同じ 10 点で見る
            cut = False
        if not cut:
            return f"骨組みが読めない（体の点 {len(kp)}/17）" if len(kp) < 10 else ""
        face = any(k in kp for k in ("nose", "left_eye", "right_eye"))
        if face and "left_shoulder" in kp and "right_shoulder" in kp:
            return ""
        return f"骨組みが読めない（顔と両肩の点が読めません。体の点 {len(kp)}/17）"

    @staticmethod
    def pose(image):
        """骨組みを読み、骨の比を測る。map は骨組みを重ねた絵（工程の絵に残す）"""
        try:
            from atelier.person import sanity
            from atelier.ai import two_stage as twostage
            kp = twostage.keypoints(image)
            skel, _n = twostage.pose_map(image)
        except Exception as e:   # noqa: BLE001  骨組みの部品が無い。見ていない物を通ったことにしない
            return {"readable": False, "bad": [], "reason": f"骨組みを読めません（{e}）"}
        bad = []
        lack = Checks.points_lacking(image, kp)
        if lack:
            bad.append(lack)
        for chain in sanity.ARM_CHAINS + sanity.LEG_CHAINS:
            r = sanity.bone_ratio(kp, chain)
            if sanity.bone_off(r):
                bad.append(f"骨の長さの比が外れている（{chain[1]} {r}）")
        from PIL import Image
        over = Image.blend(image.convert("RGB"), skel.convert("RGB").resize(image.size), 0.45)
        return {"readable": True, "bad": bad, "map": over, "points": len(kp)}

    @staticmethod
    def hands(image, prompt, tags=None):
        from atelier.person import hand_check as handcheck
        return handcheck.check(image, asked=prompt, tags=tags)


SAME_CHECKS = ("request", "body", "points", "pose", "hands", "things")   # 同じ絵なら結果を使い回す検品（模型を使う重い検品）
SAME_KEEP = 12   # 使い回すために覚えておく結果の数。絵を持つので、多すぎるとメモリを使う（832x1216 の絵 1 枚で約 3 MB。私の推測の値）


def _copy_result(got):
    """検品の結果の写し。入れ物の形（辞書・リスト・組・集合）だけをたどって全部写し、中身の物（絵など）はそのまま渡す。
    浅い写し（dict(...)）では入れ子のリスト・辞書が元の結果と共有され、呼び出し側が返り値の入れ子を書き換えると、
    使い回しに覚えた結果まで汚れて、同じ絵の次の読みが変わってしまった（バグ捜し 2026-12-03 の項目4）"""
    if isinstance(got, dict):
        return {k: _copy_result(v) for k, v in got.items()}
    if isinstance(got, list):
        return [_copy_result(v) for v in got]
    if isinstance(got, tuple):
        return tuple(_copy_result(v) for v in got)
    if isinstance(got, (set, frozenset)):
        return type(got)(_copy_result(v) for v in got)
    return got


class _Safe:
    """検品の 1 つが例外を出したら（部品が無い・試験の偽物に無い検品も）、その検品を「読めなかった」にして次へ進む"""

    def __init__(self, inner):
        self.inner = inner
        self.failures = []   # (検品の名前, 読めなかった理由)。部品が無い・例外で落ちた検品だけを記録する
        self.seen = []       # 同じ絵（同じ物）を同じ検品で測った結果。新しい順に SAME_KEEP 件まで
        self.kept = None     # SAME_KEEP を超えても結果を捨てない絵（土台）。後の工程の出口の見張りがもう一度測る

    def keep_image(self, image):
        """土台の絵の結果は SAME_KEEP の数から外して持ち続ける（None で持つのをやめる）。土台は形の見張り（下塗りの出口）が
        アタリ・線画・清書のあとでもう一度測る絵で、清書を工程に足して途中で測る絵が増えると、件数で押し出されて同じ絵を読み直した。
        持つのは崩れの無かった土台の 1 枚だけ（土台を描き直したら入れ替え、下塗りの出口で土台と比べ終えたら放す）なので、メモリは絵 1 枚分しか増えない"""
        self.kept = image

    def __getattr__(self, name):
        fn = getattr(self.inner, name, None)

        def call(*a, **k):
            if fn is None:
                reason = f"検品 {name} がありません"
                self.failures.append((name, reason))
                return {"readable": False, "bad": [], "reason": reason}
            key = None
            if name in SAME_CHECKS and a:
                # 同じ絵を同じ検品で 2 度測らない（ラフ画の体の形と土台の体の形、アタリと形の見張り、仕上げと最後の比較が、
                # 同じ絵で姿勢・体・手・頼んだ物の模型を読み直していた。1 枚の描画で姿勢 9 回のうち 4 回が同じ絵の読み直し）。
                # 絵は物（id）で見分け、絵を持っておくので、別の絵が同じ id を使い回すことは無い
                key = (name, id(a[0]), repr(a[1:]), repr(sorted(k.items())))
                for k_, img_, got_ in self.seen:
                    if k_ == key and img_ is a[0]:
                        return _copy_result(got_)
            try:
                got = fn(*a, **k)
            except Exception as e:   # noqa: BLE001  見ていない物を通ったことにしない（readable を False にする）
                if type(e).__name__ == "Stopped":
                    raise
                reason = f"検品できませんでした（{type(e).__name__}: {e}）"
                self.failures.append((name, reason))
                return {"readable": False, "bad": [], "reason": reason}   # 例外の結果は覚えない（測るたびに理由を残す）
            if key is not None and not (isinstance(got, dict) and got.get("readable") is False):
                # 読めなかった結果は覚えない。読めない検品を、同じ絵の読み直しで読めたことにも、読めないままにも決めつけない
                self.seen.insert(0, (key, a[0], _copy_result(got)))
                self.seen[SAME_KEEP:] = [s for s in self.seen[SAME_KEEP:] if self.kept is not None and s[1] is self.kept]
            return got
        return call


def abilities(painter) -> tuple[bool, bool]:
    """(線に沿って描けるか, 枠の中だけ直せるか)。偽の模型は abilities を持てる"""
    own = getattr(painter, "abilities", None)
    if own is not None:
        return tuple(own)
    from atelier.models.catalog import family, image_model
    f = family(image_model(getattr(painter, "model", "")).family)
    return bool(f.sketch), bool(f.inpaint)


UNPASTED = "atelier_unpasted"   # 控えた絵の info に入れる、模型が元の絵に重ねる前の絵（engine の unpasted）の名前


class _FirstCall(BaseException):
    """先に始める描き直しを探す間、模型を呼ぶ手前で打ち切る印（途中の except Exception に捕まらない）"""


class _Replayed:
    """描き手を包み、今の工程の中で模型が描いた絵を控える（made）。止めて続けた回は、工程を入り口からやり直すので、控えた絵（ready）を
    同じ頼み（言葉・種・土台・囲み・強さ）に返し、模型には描かせない。前は、アタリの中の手の直し（1 か所 4 段）の途中で止まると、
    済んだ段を全部描き直した。続きでない回は控えるだけで、呼び出しはそのまま描き手に渡る"""

    def __init__(self, painter, ready=()):
        self.__dict__.update(_painter=painter, made=[], ready=list(ready), turn=threading.RLock(), scale_cap=None,
                             aside=None, meanwhile=None, probing=False, early=None)

    def foresee(self, work):
        """work の中で初めに模型へ頼む 1 回を見つけ、別の糸で先に描き始める。work は、その 1 回の手前で打ち切る"""
        self.__dict__["probing"] = True
        try:
            work()
            return
        except _FirstCall as e:
            name, call, args, kw, key = e.args
        finally:
            self.__dict__["probing"] = False
        self.__dict__["early"] = key
        self._aside(call, args, kw)

    def _aside(self, call, args, kw):
        def run(on_step):
            with self.turn:
                return call(*args, **{**kw, "on_step": on_step})
        self.aside.on_step = None
        self.aside.start(run)

    def _with_front(self, name, call, args, kw, key):
        """模型の 1 回を別の糸で動かし、その間に、筆の先の仕事（meanwhile）を進める。返す絵は、そのまま呼んだときと同じ"""
        work = self.meanwhile(args) if self.meanwhile is not None and name == "redraw" else None
        if self.early is not None and self.early != key:
            self.aside.drop()   # 先に始めた描き直しと違う頼みになった
        started = self.early == key
        self.__dict__["early"] = None
        if not started:
            if work is None:
                with self.turn:
                    return call(*args, **kw)
            self._aside(call, args, kw)
        self.aside.on_step = kw.get("on_step")
        while not self.aside.ready(0.0 if work else 0.1):
            if work:
                work.pop(0)()
        return self.aside.result()

    def draft_scale(self):
        """囲みの描き直しを標準の画質（広げない）で描く。広げるのは仕上げの前の 1 度だけ（source_polish）。
        1.5 倍に広げると、本物の模型で 1 歩が 7.3 秒から 47 秒になり、アタリの直しだけで 83 分かかった"""
        redraw = getattr(self._painter, "redraw", None)
        if redraw is not None and "max_scale" in inspect.signature(redraw).parameters:   # 広げる倍率を持たない描き手には渡さない
            self.__dict__["scale_cap"] = 1.0

    def polish(self, *args, **kw):
        """原画の高画質の描き込み。広げて描く。工程の計算の控え（made）には入れない。模型は 1 つなので、ほかの描く計算と順番に使う"""
        redraw = self._painter.redraw
        if "sharp" in kw and "sharp" not in inspect.signature(redraw).parameters:   # 広げ方を選べない描き手には渡さない
            kw.pop("sharp")
        with self.turn:
            return redraw(*args, **kw)

    def __getattr__(self, name):
        got = getattr(self._painter, name)
        return self._kept(name, got) if name in ("paint", "refine", "redraw") else got

    def __setattr__(self, name, value):
        setattr(self._painter, name, value)

    def _key(self, name, args, kw):
        def plain(v):
            if hasattr(v, "tobytes"):   # 絵と配列は中身で見分ける
                return (getattr(v, "mode", ""), getattr(v, "size", None), sha256(v.tobytes()).hexdigest())
            return repr(v)
        return (name, repr(getattr(self._painter, "steps", None)), tuple(plain(v) for v in args),
                tuple((k, plain(v)) for k, v in sorted(kw.items()) if k not in ("on_step", "on_preview")))

    def _kept(self, name, call):
        def run(*args, **kw):
            from atelier.ai.engine import StopAndKeep
            if name == "redraw" and self.scale_cap is not None:
                kw.setdefault("max_scale", self.scale_cap)
            key = self._key(name, args, kw)
            at = next((k for k, (known, _im) in enumerate(self.ready) if known == key), None)
            if at is not None:
                out = self.ready.pop(at)[1]
                bare = out.info.pop(UNPASTED, None) if hasattr(out, "info") else None
                if bare is not None:
                    out.unpasted = bare
            else:
                if self.probing:
                    raise _FirstCall(name, call, args, kw, key)
                if getattr(self._painter, "stop_and_keep", False) is True:
                    raise StopAndKeep("途中を残して止めました")
                if self.aside is None:
                    with self.turn:
                        out = call(*args, **kw)
                else:
                    out = self._with_front(name, call, args, kw, key)
            if hasattr(out, "tobytes"):
                kept = out.copy()
                bare = getattr(out, "unpasted", None)
                if bare is not None:
                    # 絵に付けた属性は、copy でも保存（pickle）でも落ちる。落ちると、止めて続けた回だけ、直した所を外の線とつなぐ段
                    # （edge_joins）が重ねたあとの絵を見て、つなぎを確かめずに通した。info は copy と保存で残るので、控えには info で持つ
                    kept.info[UNPASTED] = bare.copy()
                self.made.append((key, kept))
            return out
        return run


def release() -> float:
    """工程の区切りでメモリを返し、今の常駐の大きさ（MB）を返す"""
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None:
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:   # noqa: BLE001
            pass
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    try:
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:   # noqa: BLE001
        return 0.0


def _off_count(text: str):
    """指・足の本数を言う崩れの、正しい本数からのずれ。本数の崩れでなければ None。
    前は本数をそのまま重さに足したので、指の足りない手（親指の外に 3 本）と、5 本に直ったが切り口の 1 つで数が揺れた手（4 本）が
    同じ重さになり、アタリが直った手を「軽くならなかった」と捨てた（本物の模型、強さ 0.6。B-507）。
    本数を読めない手・足は、少なくとも 1 本ずれているとみる（指の足りない手を、つぶれて読めない手に替えない）"""
    m = re.search(r"(\d+) 本[。、に] ?(\d+) 本のはず", text)
    if m:
        return float(abs(int(m[1]) - int(m[2])))
    if not re.search(r"指を数え(られない|きれない)", text):
        return None
    m = re.search(r"(\d+) 本(と同じ線|しか見えない|にしか見えない)", text)
    return float(abs(int(m[1]) - 4)) if m else 1.0


def _shortfall(text: str):
    """（）の数が大きいほど悪いのではない崩れの、正しい値からのずれ。当たらなければ None。
    前は数をそのまま重さに足したので、主役の目立ちや遠近が良くなった絵、数が正しい数に近づいた絵を「重くなった」と読み、
    直した絵を捨てて前の絵へ戻した（B-680 の確かめで見つけた）。数を書く崩れを足すときは、向きを見てここに足す"""
    from atelier.ai import phase_tools as pt
    least = (("縮めると主役が目立たない（", pt.SHRINK_CONTRAST, 1.0), ("水に光が無い（", pt.WATER_LIGHT_LEAST, 1.0),
             ("葉につやが無い（", pt.LEAF_GLOSS_LEAST, 1.0), ("遠近の収束が無い（", pt.VANISH_ANGLE_LEAST, 1.0))
    m = re.search(r"骨組みが読めない（体の点 (\d+)/17", text)
    if m:   # 読めない骨組みどうしは、読めた点が増えるほど軽い。読めた骨の崩れよりは、いつも重い
        return UNREAD_HAND + max(0.0, 17 - float(m[1]))
    if text.startswith("骨組みが読めない（顔と両肩"):
        # 要る点（顔・両肩）が欠けた絵は、ほかの点が何個あっても骨組みを確かめられない。読めた骨のどの崩れよりも重くする
        # （点の数で測ると、16 点読めて顔の読めない絵が、骨の比の 1 件より軽くなり、読めない絵を採った）
        return UNREAD_HAND
    m = re.search(r"目の光が無い（(\d+(?:\.\d+)?)", text)
    if m:
        # 明るさの差（0〜200）は 5 までに縮め、1 つごとに 6 を足す。光の無い目が増えたら、明るさに関わらず必ず重くなる
        return 6.0 + max(0.0, pt.CATCHLIGHT - float(m[1])) * 0.025
    for word, want, scale in least:
        m = re.search(re.escape(word) + r"[^0-9）-]*(-?\d+(?:\.\d+)?)", text)
        if m:
            return max(0.0, want - float(m[1])) * scale
    m = re.search(r"等身が外れている（(\d+(?:\.\d+)?)", text)
    if m:
        return max(pt.HEADS[0] - float(m[1]), float(m[1]) - pt.HEADS[1], 0.0)
    m = re.search(r"([数比])が違う（(\d+(?:\.\d+)?)[^、）]*、[^0-9）]*(\d+(?:\.\d+)?)", text)
    if m is None:
        return None
    gap = abs(float(m[2]) - float(m[3]))
    # 比のずれは 0.2〜1.5 ほどの小さい数なので、正しい比に対する割合の 10 倍にする（そのままでは、悪くなっても見張りの幅 0.5 に収まる）
    return gap / max(float(m[3]), 1e-6) * 10 if m[1] == "比" else gap


MENDED_INK = 48      # 線画の画素の明るさがこれより変わったら、直した所とみる（紙のわずかな濁りは数えない。私の推測）
MENDED_AROUND = 4    # 直した所の周りの、道を差し替える広さ（画素。線の太さの半分より広い。私の推測）
UNREAD_HAND = 20.0   # 形の読めない手の重さ。読めた手に付く指摘の合計（本物の絵で 1〜11）より重くする（私の推測）


def _severity(flaws) -> float:
    """崩れの重さ。文の数に、（）の中の数（1 以上）を足したもの。
    「体から離れている物がある（124 個）」「ゴミがある（2349 個）」のように数が文に埋まっている崩れは、
    文の数だけでは増えたことが分からない（いつも 1 本のまま数が増える）。
    1 未満の数（線の鋭さの倍率など）は小さいほど悪いことがあるので数えない。
    指・足の本数は、数の大きさではなく正しい本数からのずれを足す（_off_count）。
    形の読めない手は、測れた手のどれよりも重くする。前は「手の形が読めない」の 1 件（重さ 1）で、読めた手は細かい指摘を足して重さ 9〜11 に
    なったので、手を指の塊に崩した描き直しを「軽くなった」と採り、自然な手に直った描き直しを捨てた（本物の模型の絵。B-517）"""
    total = float(len(flaws))
    for f in flaws:
        if "手の形が読めない" in str(f):
            total += UNREAD_HAND
        off = _off_count(str(f))
        if off is not None:
            total += off
            continue
        short = _shortfall(str(f))
        if short is not None:
            total += short
            continue
        for n in re.findall(r"（[^）]*?(\d+(?:\.\d+)?)", str(f)):
            if float(n) >= 1:
                total += float(n)
    return total


def _broken_by_mend(item, before, after) -> list:
    """責任の判定: 直した項目のほかで、直す前より崩れが重くなった項目の名前。
    直す前の検品でその項目が読めなかった（unread に訳がある）ときは、前の重さが分からないので、この直しの責任にしない。
    前は、直す前の絵で部位分けが無く透けを測れず（崩れ 0 件）、直した後の絵で測れて透けが出ると、瞳の色をそろえるだけの
    直しでも「透けが壊れた」と数えて戻し、直しが進まなかった（帳簿 B-179）。後の絵で見つかった崩れは消さずに残る"""
    beforeby = before.get("by_item") or {}
    unread = before.get("unread") or {}
    afterby = after.get("by_item") or {}
    # 外すのは、前に崩れが 1 つも読めなかった項目だけ。一部だけ読めた項目（片目の瞳が見つからず、もう片目の
    # 「目の光が無い」は出ている、など）は前の重さが読めているので、今まで通り比べる
    return [k for k, fl in afterby.items()
            if k != item and (k not in unread or beforeby.get(k))
            and _severity(fl) > _severity(beforeby.get(k, [])) + 0.5]


def _found_after_unread(item, before, after) -> list:
    """直す前の検品で読めず（unread に訳があり、崩れも無い）、直した後の絵で測れて崩れが出た項目の名前（直した項目は除く）。
    _broken_by_mend はこれを直しの責任にしないので、呼び出し側はこの崩れを消さずに、確かめて直す工程に回す"""
    beforeby = before.get("by_item") or {}
    unread = before.get("unread") or {}
    return [k for k, fl in (after.get("by_item") or {}).items()
            if k != item and fl and k in unread and not beforeby.get(k)]


def _compare_severity(flaws) -> float:
    """土台（最初の一発の絵）と最後の絵を比べるための重さ。
    ゴミの文だけは、埋まった個数を数えず 1 件として数える。ゴミの検品は線の欠片まで
    数えるので（良い線画でも 758 個）、個数で比べると、色の一発絵と線から仕上げた絵では
    物差しが違い、絵の良し悪しではなくゴミの数だけで「良くなっていない」が決まってしまう。
    それ以外の崩れは _severity と同じ物差しにする（戻しの判定とそろえる）"""
    total = 0.0
    for f in flaws:
        total += 1.0 if str(f).startswith("ゴミがある") else _severity([f])
    return total


def _round_weight(flaws) -> float:
    """仕上げを 1 回り足す前後で比べる、残った崩れ全部の重さ。_severity は 1 未満の数を数えないので、線の途切れ（0〜1。小さいほど良い）は
    10 倍して足し、0.05 縮むと PROGRESS_MIN だけ軽くなるようにする。測るたびの揺れ（0.278 と 0.281 など）は進みに数えない"""
    return sum(_severity([f]) + 10 * sum(float(x) for x in re.findall(r"0\.\d+", str(f)) if "途切れ" in str(f)) for f in flaws)


PART_TRIES = len(FIXES) + NO_PROGRESS   # 1 つの手・足・顔を、1 枚の絵の全部の工程で描き直す回数。アタリの強さの段と、後の工程の 1 回分


def _same_place(a, b) -> bool:
    """2 つの枠が同じ手・足・顔を指すか（片方の枠の真ん中が、もう片方の枠の中にある）"""
    def inside(p, q):
        return q[0] <= (p[0] + p[2]) / 2 <= q[2] and q[1] <= (p[1] + p[3]) / 2 <= q[3]
    return inside(a, b) or inside(b, a)


COLOR_TOOLS = ("posterize", "blotch", "cover", "prominence", "saturate")   # 形を変えずに色だけをならす・足す直しの道具
LOST_PART = "元の絵にあった形が見つからない"   # 塗り以降の絵で、元の絵で見つかっていた手・足・顔が見つからなくなった（B-837）


def _nearest_box(parts, box):
    """囲み box に真ん中が一番近い手・足・顔の枠。重なって写ったもう片方の手を、同じ手と数えないために 1 つだけを選ぶ"""
    def away(b):
        return math.hypot(b[0] + b[2] - box[0] - box[2], b[1] + b[3] - box[1] - box[3])
    boxes = [tuple(p["box"]) for p in parts or [] if p.get("box")]
    return min(boxes, key=away) if boxes else None


def _mask(size, regions, reach=0.6):
    from PIL import Image, ImageDraw
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for (x0, y0, x1, y1), _kind in regions:
        cx, cy, rr = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) * reach
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=255)
    return mask


def broken_parts(before, after, mask=None) -> list:
    """直す前より崩れた手・足・顔の枠と種類（hand / foot / face）。1 つずつ同じ所どうしで比べる。
    合計の重さで比べると、直った手の陰で、正しかった手が崩れた絵を採る。崩れの無かった所が見つからなくなったときも、崩れたと数える。
    mask は描き直した囲み。枠の中をほとんど描き直していない所は比べない（同じ画素の手でも、周りが変わると検品の読みが揺れ、
    本物の模型の絵で、触っていない手の指摘が 1 つ増えた）"""
    out = []
    for key, kind in (("hands", "hand"), ("feet", "foot"), ("faces", "face")):
        now = [h for h in after.get(key) or [] if h.get("box")]
        for h in before.get(key) or []:
            if not h.get("box") or not h.get("seen", True):
                continue
            box = tuple(h["box"])
            if mask is not None and _share(mask.crop(tuple(int(v) for v in box))) < TOUCHED:
                continue
            same = [n for n in now if _same_place(box, tuple(n["box"]))]
            if (same and min(_severity(n.get("bad") or []) for n in same) > _severity(h.get("bad") or [])) or (not same and not h.get("bad")):
                out.append((box, kind))
    return out


def keep_base_color(base, drawn):
    """描き込んだ絵の形を残し、色を元の絵に戻す。弱い描き込みでも、本物の模型は黒髪を赤く、肌を黄色く、茶色の瞳を灰紫に変えた。
    色みは細かい所まで、明るさは大きなむらだけを合わせる（明るさまで細かく合わせると、動いた髪の束の影が元の所に残った）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a, b = (np.asarray(im.convert("RGB"), np.float32) for im in (base, drawn))
    gap, side = a - b, min(base.size)
    light = gap @ np.array([0.299, 0.587, 0.114], np.float32)
    hue = np.stack([ndimage.gaussian_filter(gap[..., c] - light, side / 208) for c in range(3)], axis=2)
    out = b + hue + ndimage.gaussian_filter(light, side / 35)[..., None]
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8))


def _same_face(before, after) -> bool:
    """描き直しの前と後の体の点で、目と鼻が同じ所にあるか。前の目が読めない絵（後ろ向き・動物）は比べる物が無いので真"""
    if not all(k in before for k in ("left_eye", "right_eye")):
        return True
    most = FACE_MOVED * max(8.0, math.dist(before["left_eye"][:2], before["right_eye"][:2]))
    return all(k in after and math.dist(before[k][:2], after[k][:2]) <= most for k in ("left_eye", "right_eye", "nose") if k in before)


def _parts_missing(res) -> bool:
    """検品が部品（模型・ライブラリ）を持たずに読めなかったか。手の検品・頼んだ物の検品は部品が無いとき例外を出さず、
    readable を偽にして訳（「検品の部品がありません」）を返す。例外で落ちた検品（_Safe.failures）と同じく、絵を替えても
    読めるようにはならないので、描き直しの理由にしない。前は例外だけを故障と数え、返された訳を絵の崩れにして、
    土台と構図ラフを見張りが止めるまで描き直していた。「目の点がありません」のような絵の中身の訳は含めない"""
    if not isinstance(res, dict) or res.get("readable"):
        return False
    why = str(res.get("reason") or "")
    return bool(res.get("missing_part")) or "部品がありません" in why or "模型がありません" in why


def _people(req: dict) -> list[str]:
    if not req.get("readable"):
        return []
    return [f"人数が違う: {p}" for p in req.get("people", [])] + list(req.get("body", []))


# タグの模型が絵から読めない動きの言葉（私の推測の一覧）。「描かれていない」とも「描けた」とも扱わない。
# 体の点で測れる動き（手首が肩より上）は測り、測れない動きは「この検品は読めていません（動きの言葉）」として出す
MOTION_WORDS = {"waving": "raised_hand", "wave": "raised_hand", "waving arm": "raised_hand", "raised hand": "raised_hand",
                "raised hands": "raised_hand", "hand up": "raised_hand", "arms up": "raised_hand", "hands up": "raised_hand",
                "running": None, "walking": None, "jumping": None, "dancing": None, "clapping": None, "pointing": None,
                "stretching": None, "spinning": None, "kicking": None, "punching": None, "throwing": None}


def motion_check(word, points, *, image=None) -> bool | None:
    """静止画で動きそのものではなく、手を上げた姿勢を測る。"""
    word = str(word).strip().lower().replace("_", " ")
    if MOTION_WORDS.get(word) != "raised_hand" or not points:
        return None
    # 左右を混ぜず、手首と同じ側の肩を比べる。
    paired = [(points[s+"_wrist"][1], points[s+"_shoulder"][1]) for s in ("left", "right")
              if s+"_wrist" in points and s+"_shoulder" in points]
    if any(wrist < shoulder for wrist, shoulder in paired):
        return True
    if image is not None and word in ("waving", "wave", "waving arm"):
        # 肩より手首が少し低くても、上に開いた手のひらを実測できれば手を振る姿勢。
        from atelier.person import hand_check
        if hand_check.raised_palm(image, points):
            return True
    return False if len(paired) == 2 else None


# 色の言葉。色の無い線の絵（ラフ画・アタリ）では、色の付いた物の言葉（red scarf）を色抜き（scarf）で確かめる
COLOR_WORDS = ("red", "blue", "green", "yellow", "orange", "purple", "pink", "brown", "black", "white", "grey", "gray",
               "blonde", "silver", "gold", "golden", "aqua", "cyan", "beige", "navy")


def _missing(req: dict, lineart: bool = False) -> list[str]:
    """頼んだのに描かれていない物。lineart は色の無い線の絵のとき。線の絵から色は読めないので、色の言葉を除いた物
    （red scarf なら scarf）が読めていれば描けているとする。前は線の絵で赤いマフラーを「描かれていない」と言い続け、
    アタリを 2 回描き直しても直らず、色の付いた最後の絵にマフラーがあっても残った崩れとして出ていた"""
    if not req.get("readable"):
        return []
    read = req.get("read") or {}
    out = []
    for m in req.get("missing", []):
        first, _, rest = str(m).partition(" ")
        if lineart and rest and first in COLOR_WORDS and read.get(rest, 0.0) >= 0.2:
            continue
        out.append(f"描かれていない: {m}")
    return out


def _extra(req: dict) -> list[str]:
    """絵を落とす理由にする頼んでいない物。読めた語と頼みの語の突き合わせで残った物は全部数える。
    頼みの一部かを判断できなかった物（judged が False）も、種を替えても描かれ続けた物も、通したことにしない
    （判断できなかった・消せなかったことは、合格ではなく崩れのまま残す。先へ進めるのは見張りが
    一番崩れの少ない土台で進める役目で、数え落としで進めるのではない）"""
    if not req.get("readable"):
        return []
    return [f"頼んでいない: {e}" for e in req.get("extra", [])]


def _duplicates(req: dict) -> list[str]:
    """同じ物が頼んだ数より多く描かれた物（物の重複）。頼んでいない物とは別に数える。
    頼みの一部かを判断できなかった物も、突き合わせのまま数える（_extra と同じ決まり）"""
    if not req.get("readable"):
        return []
    return [f"物の重複: {e}" for e in req.get("duplicates", [])]


def _fictional(req: dict) -> list[str]:
    """タガーが知らない頼んだ物（架空の生き物・架空の道具など）のうち、検出器が探して見つからなかった物。
    語彙に無い語は missing にも extra にも入らないので、ここで数えなければ描けたことになっていた。
    確かめられなかった物（unknown_unverified）は崩れに数えない代わりに、検品の知らせに残る"""
    if not req.get("readable"):
        return []
    return [f"架空の物が描かれていない: {e}" for e in req.get("fictional", [])]


def _inventory(req: dict) -> list[str]:
    """全量棚卸しで見つけた、見張り表に無い頼んでいない物（椅子・木・動物など）。
    直しは _extra と同じ経路（描かない物に足し、アタリで囲んで消して描き直す。項目も「頼んだ物」）なので、
    崩れの言葉も _extra と同じ「頼んでいない: 」にする。結果の欄は request_check 側で分けてある"""
    if not req.get("readable"):
        return []
    return [f"頼んでいない: {e}" for e in req.get("inventory", [])]


PERSON_WORDS = ("1girl", "1boy", "girl", "boy", "woman", "man", "person", "people", "character", "portrait",
                "child", "baby", "lady", "figure", "女の子", "男の子", "女性", "男性", "キャラクター", "人物", "少女", "少年")
# 頼みの言葉に人物を表す言葉（英語の訳・日本語とも）
FRAMING_WORDS = ("portrait",)   # 人物の言葉のうち、構図の言葉でもある物（動物の portrait もある）
ANIMAL_WORDS = ("dog", "cat", "bird", "horse", "animal", "fox", "wolf", "bear", "rabbit", "deer", "lion", "tiger",
                "elephant", "monkey", "mouse", "fish", "owl", "snake", "frog", "pig", "cow", "sheep", "goat",
                "chicken", "duck", "penguin", "dolphin", "whale", "shark", "octopus", "spider", "butterfly", "bee",
                "犬", "猫", "鳥", "馬", "動物", "狐", "狼", "熊", "兎", "鹿", "ライオン", "虎", "象", "猿",
                "魚", "フクロウ", "蛇", "蛙", "豚", "牛", "羊", "山羊", "鶏", "鴨", "ペンギン", "イルカ", "鯨", "鮫", "蜘蛛", "蝶", "蜂")
# 頼みの言葉に動物を表す言葉
CREATURE_WORDS = ("dragon", "creature", "monster", "demon", "angel", "elf", "fairy", "alien", "orc", "goblin",
                  "troll", "vampire", "zombie", "ghost", "spirit", "centaur", "mermaid", "harpy", "arachne",
                  "竜", "ドラゴン", "モンスター", "悪魔", "天使", "エルフ", "妖精", "宇宙人", "オーク", "ゴブリン",
                  "吸血鬼", "ゾンビ", "幽霊", "人魚", "ハーピー", "アラクネ", "生き物", "妖怪", "ケンタウロス")
# 頼みの言葉に架空の生き物を表す言葉（顔・目・足がある）
HUMANOID_WORDS = ("humanoid", "android", "人型", "アンドロイド", "cyborg", "サイボーグ")
# 頼みの言葉に人型を表す言葉（人型ロボットは顔・目・手足がある）
NON_HUMANOID_WORDS = ("box", "箱", "car", "車", "machine", "機械", "tank", "戦車", "vehicle", "乗り物",
                      "airplane", "飛行機", "ship", "船", "truck", "トラック", "train", "電車", "building", "建物", "house", "家")
# 頼みの言葉に人型でない物を表す言葉（箱型の機械・車など。顔・目・足は無い）
ROBOT_WORDS = ("robot", "ロボット", "mecha", "メカ")
# 頼みの言葉にロボットを表す言葉（人型か箱型か分からなければ、人型とみなす）
LOCATION_WORDS = ("beach", "mountain", "lake", "river", "forest", "sky", "night", "sunset", "sunrise", "city",
                  "street", "room", "indoors", "outdoors", "garden", "park", "snow", "desert", "ocean", "sea",
                  "clouds", "stars", "moon", "rain", "winter", "summer", "school", "cafe", "kitchen", "bedroom",
                  "station", "airport", "bridge", "tower", "castle", "village", "town", "countryside", "field",
                  "meadow", "cliff", "cave", "island", "waterfall", "volcano", "space", "underwater",
                  "海辺", "山", "湖", "川", "森", "空", "夜", "夕日", "朝日", "街", "道", "部屋", "室内", "屋外",
                  "庭", "公園", "雪", "砂漠", "海", "雲", "星", "月", "雨", "冬", "夏", "学校", "カフェ", "台所",
                  "寝室", "駅", "空港", "橋", "塔", "城", "村", "町", "田舎", "野原", "崖", "洞窟", "島", "滝", "火山", "宇宙", "水中")
# 頼みの言葉に場所・背景を表す言葉（タガーが読む場所のタグ）
WATER_WORDS = ("lake", "river", "sea", "ocean", "waterfall", "pond", "water", "stream", "beach",
               "湖", "川", "海", "滝", "池", "水", "水辺", "渓流", "波")
# 頼みの言葉に水を表す言葉（水の光の検品を回す）
LEAF_WORDS = ("tree", "forest", "leaves", "leaf", "plant", "plants", "foliage", "garden",
              "木", "森", "葉", "植物", "林", "庭", "草", "花")
# 頼みの言葉に葉・木を表す言葉（葉のつやの検品を回す）
CAR_WORDS = ("car", "vehicle", "truck", "bus", "automobile", "sedan", "taxi", "wheel", "tire",
             "車", "自動車", "トラック", "バス", "タクシー", "乗り物", "タイヤ")
# 頼みの言葉に車・乗り物を表す言葉（タイヤ・対称の検品を回す）
FRONT_WORDS = ("front", "front view", "facing", "正面", "正面から", "前から")
# 頼みの言葉に正面を表す言葉（左右対称の検品を回す）
ROTATE_MOST = 5.0   # 画角の直し: 地平線の傾きがこれ（度）を超えたら、回して直さない（大きく回すと絵が歪むので、回さずに残った崩れにする。私の推測）


def _has_word(low, words) -> bool:
    """頼みの言葉（小文字）に、単語が入っているか。英字の続きでは数えない（'humanoid' の中の 'man' は数えない）。
    複数形の s は数える（'dogs' の 'dog' は数える）。数字の前は数える（'1girl' の 'girl' は数える）。
    日本語は英字ではないので、そのまま数える"""
    import re
    return any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?:s)?(?![a-z])", low) for w in words)


def _explicit_scene(prompt):
    from atelier.ai.scene_still_forms import supports
    from atelier.qc import subject_check

    if supports(prompt):
        return True
    kind = subject_check.kind(prompt)
    if kind == "background":
        return True
    actors = PERSON_WORDS + ANIMAL_WORDS + CREATURE_WORDS + HUMANOID_WORDS + ROBOT_WORDS
    return kind == "landscape" and not _has_word(str(prompt).lower(), actors)


def subject_kind(prompt, req=None) -> str:
    """描く物の種類。「person」（人）、「face」（顔・目・足がある人以外：動物・人型ロボット・架空の生き物）、
    「object」（物・風景・人型でないロボット）。顔・目・足があるかどうかで分ける。
    頼みの言葉に人物の言葉があれば人、動物・生き物・人型の言葉があれば顔のある物、人型でない物の言葉があれば物。
    ロボットは人型か箱型か分からなければ人型とみなす（箱型は「箱」などの言葉で物になる）。
    タガーが読めて、人物・動物・生き物を見つけなければ物。決め手が無ければ曖昧なので人として扱う（検品を全部回す側に倒す）"""
    from atelier.qc import subject_check

    if subject_check.kind(prompt) == "background":
        return "object"
    low = str(prompt).lower()
    # portrait は寄りの構図の言葉で、動物にも使う。人の言葉として先に見ると、犬の portrait を人として扱い、
    # 人の手の検品（動物に人の手は無い）が読めない絵として描き直させる。描く物の言葉が無いときだけ人の印にする
    if _has_word(low, tuple(w for w in PERSON_WORDS if w not in FRAMING_WORDS)):
        return "person"
    if _has_word(low, ANIMAL_WORDS + CREATURE_WORDS + HUMANOID_WORDS):
        return "face"
    if _has_word(low, NON_HUMANOID_WORDS):
        return "object"
    if _has_word(low, ROBOT_WORDS):
        return "face"
    if _has_word(low, FRAMING_WORDS):
        return "person"
    if req is not None and req.get("readable"):
        if req.get("people"):
            return "person"
        read = req.get("read", {}) or {}
        tags = " ".join(k.lower() for k, v in read.items() if v >= 0.3)
        if _has_word(tags, PERSON_WORDS):
            return "person"
        if _has_word(tags, ANIMAL_WORDS + CREATURE_WORDS + HUMANOID_WORDS + ROBOT_WORDS):
            return "face"
        return "object"
    # 文字・ロゴ・模様の頼み（subject_check の text・pattern。人物・生き物の言葉が無い）は物として扱う。前は決め手が無いとして人物にし、
    # 「CAFE」のロゴに人物の骨組み・手・足・顔の確かめを並べていた。ほかの題材の語（建物・風景など）は、
    # 人物の言葉の無い人物の頼み（騎士と城など）を物にしてしまうので、ここでは見ない
    if subject_check.kind(prompt) in ("text", "pattern"):
        return "object"
    return "object" if _explicit_scene(prompt) else "person"


def _background_flaws(prompt, req) -> list[str]:
    """背景の検品: 頼んだ場所・背景と、タガーが読んだ背景が合っているか。
    頼んだ場所が読めず、代わりに別の場所が高く読めたら、背景が違う。頼んだ場所が読めないだけなら、頼んだ物の検品が見る"""
    if not req.get("readable"):
        return []
    import re
    read = req.get("read", {}) or {}
    asked = [t.strip().lower() for t in str(prompt).split(",") if t.strip()]

    def place(t):
        # 場所の語は語の頭から当てる。部分一致では knight の中の night を場所と読んだ（snowing・cityscape は今まで通り当てる）
        return any(re.search(r"(?<![a-z])" + re.escape(w), t) for w in LOCATION_WORDS)
    wanted = [t for t in asked if place(t)]
    if not wanted:
        return []
    out = []
    for loc in wanted:
        if read.get(loc, 0.0) >= 0.2:
            continue   # 頼んだ場所が読めている
        # 頼んだ別の場所（城を頼んで読めた雪）は「代わりに描かれた別の場所」ではない
        others = [t for t, v in read.items()
                  if v >= 0.5 and place(t.lower()) and t.lower() not in asked]
        if others:
            out.append(f"背景が違う: {loc} を頼んだのに {others[0]} が描かれている")
    return out


def _face_bad(res: dict) -> list[str]:
    """手・顔・足の検品（hand_check）の崩れのうち、顔・目・足の物だけを返す。人の手の指の崩れは、動物・人型ロボット・
    架空の生き物には要らないので外す。手の崩れは「手」で始まり、足は「足」、顔は「顔」、脚の本数は「脚」で始まる"""
    return [f for f in res.get("bad", []) if not str(f).startswith("手")]


def _inside(tried, img, mask):
    """直した絵を、囲みの中だけ採り、外は元の絵の画素のまま返す（外は 1 画素も変えない）"""
    from PIL import Image
    if tried is None:
        return img
    if tried.size != img.size:
        tried = tried.resize(img.size)
    return Image.composite(tried.convert(img.mode), img, mask.convert("L"))


def diff(a, b, mask=None) -> dict:
    """2 枚の絵の画素の差。mean は全体の平均（0〜255）、outside は囲みの外の差の最大、inside は囲みの中の平均"""
    import numpy as np
    if a is None or b is None:
        return {"mean": None, "outside": None, "inside": None}
    x = np.asarray(a.convert("RGB").resize(b.size), dtype=np.int16)
    y = np.asarray(b.convert("RGB"), dtype=np.int16)
    d = np.abs(x - y).max(axis=2)
    out = {"mean": round(float(d.mean()), 3), "outside": None, "inside": None}
    if mask is not None:
        m = np.asarray(mask.convert("L").resize(b.size)) > 0
        out["outside"] = int(d[~m].max()) if (~m).any() else 0
        out["inside"] = round(float(d[m].mean()), 3) if m.any() else 0.0
    return out


GROW_MOST = 0.5   # 広げた囲みが絵のこの割合を超えたら、広げ方を半分にする（私の推測）


def _share(mask) -> float:
    import numpy as np
    return float((np.asarray(mask.convert("L")) > 0).mean())


def _grow(mask, r):
    """MaxFilter(2r+1) と画素まで同じ。PIL の MaxFilter は r の 2 乗で遅く、囲みを広げる段が上がるたびに 1 回 0.6〜4.6 秒かかった"""
    from atelier.ai.morphology import grow_image
    return mask if r <= 0 else grow_image(mask, 2 * r + 1)


DRAWS = (1, 2, 3, 4, 5, 6, 8, 9, 10, 11)   # 描く工程のある工程（構図ラフ、アタリ、描き込みラフ、線画、清書、下塗り、細部、影、明暗、ハイライト。線画だけの頼みは 5 が線の仕上げ）。
# 仕上げ（12）は頼みに網点・トーンがあるときだけ描く（draw の draws）。ほかは測るだけで、描く工程を表に置かない
FINISH_DRAW = 12   # 仕上げの番号。頼みの網点を、影の側に入れる（影の工程より後。前は細部の前身のディテールで入れていた）
ROUGH_DETAIL_ONLY = ("細部", "調子")   # 鉛筆のスケッチの線（rough_strokes.pencil_plan）のうち、構図ラフに描かず描き込みラフで描く線


def layer_file_no(i: int) -> int:
    """工程 i の線のレイヤーを残すファイルの名前の番号（layer-NN-名前.png）。描き込みラフ（3）を足す前の番号のままにする
    （アタリ 03、線画 04、清書 05）。番号がずれると、前の版の作業の置き場を読む所と過程の動画が別のファイルを拾う"""
    return i + 1 if i < 3 else i


def phase_name(name: str) -> str:
    """記録に残っている工程の名前を、今の名前で返す（前の名前の記録を読むための読み替え）"""
    return OLD_NAMES.get(name, name)


TONE_WORDS = ("網点", "トーン", "screentone", "halftone")


def tone_onto(img, prompt: str, lit: dict, face=None):
    """頼みに網点・トーンがあれば、影の側に網点の柄を道具で入れる（漫画のトーン）。頼みに無い柄は入れない。
    光の向きが読めなければ入れない。返すのは (絵, 入れたか)。入れたかは絵が変わったかで決める。前は線と顔を守る
    見張り（keep_clean）が柄を全部戻して元の絵のままでも「入れた」とし、後の検品を省いた（#406）"""
    from atelier.ai import draw_tools as dt
    from atelier.ai import phase_tools as pt
    if not any(w in prompt for w in TONE_WORDS):
        return img, False
    mask = pt.shadow_side_mask(img, lit) if (lit or {}).get("readable") else None
    if mask is None:
        return img, False
    out = pt.keep_clean(img, dt.pattern_fill(img, mask, kind="halftone", fg=(40, 40, 40), scale=10), face)
    if out is None or out.size != img.size or out.convert("RGB").tobytes() == img.convert("RGB").tobytes():
        return img, False
    return out, True


def layer_of(phase: str) -> str:
    """工程の絵を、窓のどのレイヤー（設計の表の工程のレイヤー）に描くか（atelier/paint/pro_layers.py が読む）"""
    return LAYER_OF.get(phase_name(phase), "塗り")


def tool_of(phase: str, medium=None) -> str:
    """工程の絵を、窓がどの画材の筆で描いて見せるか。線の工程（TOOL_OF にある工程）は、頼みに画材の指定（request_medium）があれば
    その画材、無ければ工程の画材。色の工程は筆（brush）"""
    name = phase_name(phase)
    if name in TOOL_OF:
        return medium or TOOL_OF[name]
    return "brush"


# 前の版の工程の並び。途中保存は工程を番号で持つので、名前で合わせ直すのに使う。
# OLD_FULL は Issue #453 の前（ラフ画 1 枚、ディテールがハイライトの後）の 12 の工程。OLD_LINE は線画だけの頼みの 5 つ
OLD_FULL = ["目的", "ラフ画", "アタリ", "線画", "清書", "下塗り", "光源", "影", "明暗", "ハイライト", "ディテール", "仕上げ"]
OLD_LINE = ["目的", "ラフ画", "アタリ", "線画", "線の仕上げ"]


def read_old_phases(saved: dict, names: list) -> dict:
    """前の版の途中保存を、今の工程の番号に読み替える（その場で直す）。途中保存は工程を番号で持つ（計画の表の "phase"、
    記録・入り口の絵・直しの数えの鍵）。番号がずれたまま別の工程として続けない（Issue #453 の受け入れ試験 2）。
    1. 清書の工程が無かった版（線画の工程の中で清書していた版）は、清書を線画の次に足した。前の版の線画から後は 1 つずつずれる。
       線画をまだ描いていない記録には、線画の後に清書の工程を差し込む（線画はもう清書しないので、差し込まないと清書されない）。
       線画を描き終えた記録は、前の版の線画が清書まで済ませているので、清書の工程は足さない。
       明暗（影の次の工程）も同じ形で後から足したので、明暗の無い版の記録は、影の後の番号を 1 つずつずらす。
       見分けは工程の数（visits の長さ）。足した順（清書、明暗）の後ろから、足りない数だけを差し込む。
    2. Issue #453 の前の 12 の工程（OLD_FULL）と線画だけの 5 つ（OLD_LINE）は、名前で今の番号へ移す（ラフ画 → 構図ラフ、
       ディテール → 細部）。描き込みラフは、前の版のラフ画を描いていない記録にだけアタリの後へ差し込む（#491）。細部はハイライトの後から下塗りの後へ
       移ったので、まだ描いていない細部の工程は、今の工程より後の残りの中で、番号の順に並べ直す。
       前の版でディテールに付けていた仕上げの手法の工程は、仕上げへ移す"""
    if not isinstance(saved, dict) or "plan" not in saved or not isinstance(saved.get("visits"), list):
        return saved
    line_art = "線の仕上げ" in names
    old = OLD_LINE if line_art else OLD_FULL
    if len(saved["visits"]) == len(names):
        return saved
    if not line_art and len(saved["visits"]) < len(OLD_FULL):
        added = ["清書", "明暗"]
        missing = len(OLD_FULL) - len(saved["visits"])
        if missing > len(added):
            return saved
        for name in added[len(added) - missing:]:
            _insert_old_phase(saved, OLD_FULL, name, items=PHASE_ITEMS_OF(name))
    if len(saved["visits"]) != len(old):
        return saved
    to_new = {k: names.index(phase_name(name)) for k, name in enumerate(old) if phase_name(name) in names}
    _renumber(saved, lambda k: to_new.get(k, k), len(names), [to_new.get(k) for k in range(len(old))])
    steps = saved["plan"]["steps"]
    if "描き込みラフ" in names and "構図ラフ" in names:
        # 今の構図ラフは細部と調子の線（ROUGH_DETAIL_ONLY）を描き込みラフへ回す。旧版のラフ画をまだ描いていない記録は、
        # 描き込みラフの工程が無いと、旧版のラフ画が描いていた細部と明暗の線を描かずに進む（#491）。
        # ラフ画を描き終えた記録は細部まで描いてあるので足さない（二重に描かない）
        rough, after = names.index("構図ラフ"), names.index("アタリ")
        if any(s_.get("phase") == rough and s_.get("kind") == "draw" and s_.get("status") == "todo" for s_ in steps):
            from atelier.ai.phase_plan import phase_steps
            at = names.index("描き込みラフ")
            last = max((k for k, s_ in enumerate(steps) if s_.get("phase") in (rough, after)), default=len(steps) - 1)
            steps[last + 1:last + 1] = phase_steps(at, True, PHASE_ITEMS_OF("描き込みラフ"))
    if "細部" in names:
        for s_ in steps:
            if s_.get("kind") == "finish" and s_.get("phase") == names.index("細部"):
                s_["phase"] = names.index("仕上げ")
    pos = int(saved["plan"].get("pos", 0))
    if 0 <= pos < len(steps):
        cur = steps[pos].get("phase") or 0
        rest = sorted(steps[pos + 1:], key=lambda s_: max(s_.get("phase") or 0, cur))   # sorted は並びを崩さない（同じ番号の中の順は前のまま）
        saved["plan"]["steps"] = steps[:pos + 1] + rest
    return saved


def PHASE_ITEMS_OF(name: str) -> list:   # noqa: N802  表の読み出し（前の版の記録に差し込む工程の、今の確かめる項目）
    from atelier.ai.phase_items import PHASE_ITEMS
    return list(PHASE_ITEMS[NAMES.index(name)])


def _renumber(saved: dict, new, size: int, placed: list) -> None:
    """途中保存の工程の番号を new(番号) で付け替える。visits は size の長さにし、placed[前の番号] の所へ前の数を移す"""
    def new_key(k):
        if isinstance(k, int):
            return new(k)
        if isinstance(k, str) and k.isdigit():
            return str(new(int(k)))
        if isinstance(k, str) and ":" in k and k.split(":", 1)[0].isdigit():   # 工程と項目の組（"4:色の差"）
            head, tail = k.split(":", 1)
            return f"{new(int(head))}:{tail}"
        if isinstance(k, tuple) and k and isinstance(k[0], int):   # 直す前の記録の鍵（工程, 項目）
            return (new(k[0]),) + tuple(k[1:])
        return k

    for s_ in (saved["plan"] or {}).get("steps") or []:
        if isinstance(s_.get("phase"), int):
            s_["phase"] = new(s_["phase"])
    visits = [0] * size
    for k, v in enumerate(saved["visits"]):
        if k < len(placed) and placed[k] is not None:
            visits[placed[k]] = v
    saved["visits"] = visits
    for key in ("final", "entry", "tries", "phase_left", "mend_before"):
        got = saved.get(key)
        if isinstance(got, dict):
            saved[key] = {new_key(k): v for k, v in got.items()}
    if saved.get("moved"):
        saved["moved"] = type(saved["moved"])(new_key(k) for k in saved["moved"])
    if isinstance(saved.get("asked"), dict) and isinstance(saved["asked"].get("index"), int):
        saved["asked"]["index"] = new(saved["asked"]["index"])


def _insert_old_phase(saved: dict, names: list, name: str, items=None) -> None:
    """read_old_phases の 1 工程分。name の工程が無かった記録の番号をずらし、前の工程を描いていなければ name の工程を差し込む。
    names は差し込んだ後の並び（前の版の並び）。items は差し込む工程の確かめる項目"""
    at = names.index(name)
    steps = list((saved["plan"] or {}).get("steps") or [])
    saved["plan"]["steps"] = steps
    _renumber(saved, lambda i: i + 1 if isinstance(i, int) and i >= at else i, len(saved["visits"]) + 1,
              [k if k < at else k + 1 for k in range(len(saved["visits"]))])
    steps = saved["plan"]["steps"]
    before = at - 1   # 清書なら線画、明暗なら影
    before_todo = any(s_.get("phase") == before and s_.get("kind") == "draw" and s_.get("status") == "todo" for s_ in steps)
    if before_todo:
        from atelier.ai.phase_plan import phase_steps
        last = max(k for k, s_ in enumerate(steps) if s_.get("phase") == before)
        steps[last + 1:last + 1] = phase_steps(at, True, items)
    saved["plan"]["steps"] = steps


def read_old_label(text: str) -> str:
    """一時停止の見出し（「工程／…」で一時停止）に残っている工程の前の名前を、今の名前で返す"""
    for old, new in OLD_NAMES.items():   # 前の名前の読み替え
        text = text.replace(f"「{old}」", f"「{new}」").replace(f"「{old}／", f"「{new}／")
    return text


def read_old_names(saved: dict) -> dict:
    """前の版の途中保存に残っている工程の前の名前を、今の名前に読み替える（その場で直す。同じ記録を指す所を別の物にしない）。
    計画の表は工程を番号で持つので、読み替えなくても続きから描けるが、記録の工程の名前が前の名前のまま残ると、
    描き終わりの工程の記録・隠したレイヤーの名前・過程の動画の並びに前の名前が混ざり、名前で工程を探す所（to_movie など）が外れた。
    直すのは、記録の工程の名前（"phase"）、「工程: 崩れ」の形で持ち越した崩れの頭、アタリで確かめる物の出どころ（"from"）だけ。
    模型に渡した言葉（"words"）と絵の場所（ファイルの名前）は変えない"""
    def carried(text):
        for old, new in OLD_NAMES.items():   # 前の名前の読み替え
            if text.startswith(old + ": "):
                return new + text[len(old):]
        return text

    def source(text):
        for old, new in OLD_NAMES.items():   # 前の名前の読み替え
            if text in (old, old + "の崩れ"):
                return new + text[len(old):]
        return text

    def walk(node):
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if k == "words":
                    continue
                if isinstance(v, str):
                    if k == "phase":
                        node[k] = phase_name(v)
                    elif k == "from":
                        node[k] = source(v)
                else:
                    walk(v)
        elif isinstance(node, list):
            for k, v in enumerate(node):
                if isinstance(v, str):
                    node[k] = carried(v)
                else:
                    walk(v)

    for key in ("final", "history", "remaining", "passed_over", "phase_left", "asked", "st"):
        walk(saved.get(key))
    return saved


@source_polish.joined
def draw(painter, prompt: str, seed: int, size, keep: Path, say=lambda m: None, on_step=None, checks=Checks, on_preview=None,
         confirm=None, pause_key: str | None = None, pause_job: dict | None = None, ask=None, answer=None,
         resume: bool = False, on_base=None, only_draw: bool = False, thinker_model="auto", prefer_quality: bool = False, original_request=None, ink_first: bool = False,
         guide_base=None, guide_strength: float = 1.0, reference=None, ref_scale: float = 0.6, keep_record: bool = False,
         behind=None) -> dict:
    """計画（atelier/ai/phase_plan.py の工程の並び）に沿って 1 枚を描く。返り値は {"image": 最後の絵, "phases": 工程ごとの最後の記録,
    "history": 全部の記録, "plan": 工程の並び, "left": [], "checked": True, "complete": True, "backs": 戻った回数,
    "total": 累計の工程の数, "need": 要る工程の数}。
    返るのは全部の工程が検品を通ったときか、利用者に聞いて止まったとき（asked）だけ。止めるのは利用者の「止める」（Stopped）だけ。
    confirm(i, 名前, 絵, 記録) は工程（13 の工程の 1 つ）の最後に呼び、"go"・"redo"・("words", 足す言葉の訳) を返す。
    behind は原画の高画質の計算を横で動かす部品（source_polish.joined が渡す。呼ぶ側は渡さない）。
    keep_record は、描き終えても一時停止の記録を消さない回（窓から再開した回。窓が絵を受け取ってから消す）。
    pause_key があれば、打ち切られたとき・聞いて止まったときに、計画と位置と土台を atelier/files/pause_keep.py に残す。
    guide_base（利用者のラフ）と reference（利用者の参考画像）は手本で、画面に出さない土台を描くときだけ模型に渡す。
    完成の絵としてキャンバスに出さず、土台から先は参考の無いときと同じ工程で描く（#400）。
    続きから描くのは resume=True のときだけ（窓の「再開」と、聞いて止まった工程への答え）。
    resume でない呼び直しは新しい描画で、残っていた途中は引き継がず白い紙から描く
    （同じ頼み・種の新しい描画が、前の絵の上に描き始める事故があった。利用者の報告、2026-11-27）。
    only_draw=True は測る台（phase_bench の draws）だけが使う。確かめる工程を計画に置かず（光源の測りだけは残す）、描く工程だけを 1 回ずつ流す
    （描く工程が絵を壊していないかを、検品と直しの繰り返し無しで速く見る）"""
    from PIL import Image
    from atelier.ai.engine import StopAndKeep, Stopped, emphasize
    from atelier.person import hand_check as handcheck
    from atelier.ai import phase_tools as pt
    from atelier.ai import phase_dirt as pd
    from atelier.ai import phase_items as items
    from atelier.ai import atari_guides as ag
    from atelier.ai import edge_joins, line_steps, mend_joins, mend_target
    from atelier.ai.phase_plan import Plan, step
    from atelier.files import pause_keep as pausekeep
    from atelier.ai import thinker
    think_model = thinker_model   # 思考の模型。"auto" は言葉の模型があれば使い、None は決まった手順だけ
    keep.mkdir(parents=True, exist_ok=True)
    can_line, can_fix = abilities(painter)
    can_refine = hasattr(painter, "refine")
    painter = _Replayed(painter)
    # 窓の筆と描き手（裏）が別々に進む回か。受け取りの口（Job._preview）が、絵を受け取ってすぐ返り、wait_only の印で筆の描き終わりを待てる
    apart = prefer_quality and not only_draw and bool(getattr(on_preview, "apart", False))
    if apart:
        painter.__dict__["aside"] = behind.aside
    hushed, loud = [False], say

    def say(m):   # noqa: F811  先回りの計算の知らせは、利用者に出さない
        if not hushed[0]:
            loud(m)
    if prefer_quality:
        painter.draft_scale()
    checks = _Safe(checks)
    from atelier import figure
    if figure.summary() and not resume:   # 再開は、どの工程から続けるかを先に知らせる
        say(figure.summary())
    motion_told: set = set()
    _plain_request = checks.request

    def _request_with_motion(image, prompt_):
        """頼んだ物の検品から、動きの言葉を「描かれていない」の外に出し、体の点で測る。測れない物は利用者に 1 度だけ知らせる
        （タグの模型は動きを読めず、手を振る絵でも「描かれていない: waving」と崩れにした。precise-real run 46222795049）"""
        req = _plain_request(image, prompt_)
        if not isinstance(req, dict) or not req.get("readable"):
            return req
        miss = list(req.get("missing", []))
        motions = [m for m in miss if str(m).strip().lower().replace("_", " ") in MOTION_WORDS]
        if not motions:
            return req
        req = dict(req)
        req["missing"] = [m for m in miss if m not in motions]
        pts = {}
        try:
            got = checks.points(image)
            pts = dict(got.get("points") or {}) if got.get("readable") else {}
        except Exception:   # noqa: BLE001
            pts = {}
        for m in motions:
            ok = motion_check(m, pts, image=image)
            if ok is False:
                req["missing"].append(m)   # 体の点で測って、描けていない
            elif ok is None and m not in motion_told:
                motion_told.add(m)
                say(f"この検品は読めていません（動きの言葉: {m}。絵から動きを読む検品がありません）")
        return req
    checks.request = _request_with_motion
    # 線画の頼みなら、工程は線画までの 4 つ＋「線の仕上げ」。色の工程は置かず、
    # その分の手間を線の質上げに回す。指定が無ければ通常の 12 工程（清書と明暗を含む）
    line_art = wants_line_art(prompt, request=original_request)
    strong_lines = line_art or wants_strong_lines(prompt) or wants_strong_lines(original_request)   # 線を強調する画風のときだけ、色の工程のあとで線を守る
    names = list(NAMES)
    # 工程の説明は題材に合わせる（人物の部位の言葉は人物・生き物の頼みのときだけ）。頼みから決めるので、決め手が無ければ
    # subject_kind の決まりどおり人物の説明になる（今までと同じ）
    phase_info = phase_texts(subject_kind(prompt))
    scene_tools = prefer_quality and _explicit_scene(prompt) and not line_art
    if prefer_quality and not line_art:
        at_detail = names.index("細部")
        phase_info[at_detail] = ("細部", "見本を見て、下塗りした面の内側に形に沿う細部を筆で足す", *phase_info[at_detail][2:])
    items_by_phase = None
    if line_art:
        names = NAMES[:5] + ["線の仕上げ"]
        # 線画だけの頼みには清書の工程が無く、線画の工程の中で清書する。線画の説明は清書の工程を足す前の文のまま。
        # 構図ラフ → アタリ → 描き込みラフ → 線画の順は、色まで描く頼みと同じ（Issue #453 の Pro・Plus 共通の線の工程）
        phase_info = list(phase_info[:4]) + [("線画", "ペンで線画を描き、清書で仕上げる（形の検品はここまでで済ませる）") + tuple(phase_info[4][2:])] + [("線の仕上げ", "線の質（清書の続き。色には進まない）",
                                          "線の途切れ、線の強弱、ゴミ、頼んだ物" + ("、手・足・顔" if subject_kind(prompt) == "person" else ""),
                                          "外の輪郭の途切れ（gap）、線の明るさの差（contrast）、ゴミの数")]
        items_by_phase = {5: ["ゴミ", "線の強弱", "線の途切れ"]}   # 線の仕上げは線の質を上げる工程なので、線の強弱も扱う（通常の線画では扱わない）。線の途切れはここでも最後に見る
    figure_kind = subject_kind(prompt)
    if figure_kind != "person" and not only_draw:
        # 人物の写らない頼みでは、計画に初めから人物の部位の確かめ（手・足・顔・等身など）を並べない。動物や架空の生き物（face）は
        # 顔・目・足だけを残す。並べていない項目の崩れが出たら、今までどおりその工程の確かめの最後に足す（phase_items.PHASE_ITEMS）
        drop = items.FIGURE_ITEMS[figure_kind]
        base_items = {i: [it for it in items.PHASE_ITEMS[i] if it not in drop] for i in range(min(len(names), len(items.PHASE_ITEMS)))}
        items_by_phase = {**base_items, **(items_by_phase or {})}
    pro_cleanup_follows = prefer_quality and not line_art   # Pro で線画の後に清書が来る（線画で終わる頼みは線画が仕上げの線）
    if pro_cleanup_follows:
        # Pro の線画は細いペンでなぞるまで。ゴミを消す・線の途切れをつなぐ直しは清書の役目なので、線画では確かめて直さない
        # （清書が同じ項目を清書した線で確かめて直す）。前は線画でも同じ直しを掛け、線画で清書していた（利用者の指摘）。
        # ただし形・数（items.SHAPE_ITEMS。手・足・顔の指の数も）は線画で確かめて直しきる。線画は清書の前段階で、線の太さと色の
        # ほかはほぼ完成した絵（利用者の設計）。清書は線の太さ・色・きれいさだけを変え、形を直さない。前は線画では測るだけで、
        # 6 本指の手を清書で描き直していた
        drop = items.FIGURE_ITEMS.get(subject_kind(prompt), ())
        items_by_phase = {**(items_by_phase or {}), names.index("線画"): [it for it in LINE_SHAPE_ITEMS if it not in drop]}
    if only_draw:
        # 光源だけは測る（画素を数えるだけで模型を使わない）。光の向きが決まらないと、影の工程が何も描かない
        items_by_phase = {i: (["光の向き"] if names[i] == "光源" else []) for i in range(len(names))}
    from atelier.ai import finish_recipes
    recipe_words = f"{original_request or ''}, {prompt}"
    profile, recipe = finish_recipes.select(recipe_words, line_only=line_art) if prefer_quality else ("neutral", ())
    custom_finish = profile in ("oil", "watercolor", "gouache", "cel") and not line_art
    # These operations are real plan steps so Stop/resume and replanning use
    # the same cursor. Final QC already has its own stage after these passes.
    extra_by_phase = {NAMES.index("仕上げ"): [(op.key, op.label) for op in recipe if op.key not in ("review", "garment")]} if custom_finish else {}
    reserve_paper = custom_finish and any(op.key == "reserve" for op in recipe)
    w, h = (size or (832, 1216))
    n = len(phase_info)
    st = {"image": None, "ink_first": bool(ink_first and prefer_quality), "prompt": prompt, "thumb": None, "points": {}, "light": {}, "height": 0, "seed": seed,
          "layers": {}}   # レイヤー: 線画・清書・下塗りを別々に残す。表示と検品は合成した st["image"] で行う
    memo = {"measured": {}, "check": False, "shape_unsure": []}   # 測った結果を使い回す（同じ絵を 2 度測らない）
    tones = []
    # 工程ごとの道具（画材）。指定が無ければ、見ただけで工程が分かるようにラフ=鉛筆、
    # 線画=ペン、清書=Gペン。頼みに画材の指定があれば、線の工程は全部その画材で描く
    medium = request_medium(prompt)
    # In Pro, the colored pencil is a construction guide, not the pen
    # for line art or cleanup. Keep media-specific routes such as watercolor.
    stage_medium = None if prefer_quality and medium == "color_pencil" else medium
    rough_brush = stage_medium or "pencil"
    # 線画はペンで描く（利用者の設計、2026-12-05）。模型に渡す線画の言葉はペンの言葉（pen_words）
    pen_brush = stage_medium or "pen"
    pen_words = BRUSH_WORDS[stage_medium] if stage_medium else PEN_WORDS
    clean_brush = stage_medium or "gpen"
    # 窓の筆の画材。足した画材（木炭・パステル・筆ペン・硬い鉛筆）の指定は、窓が線の工程を描く筆だけを替える
    tool_medium = request_tool_medium(prompt)
    tool_medium = stage_medium if tool_medium == medium else tool_medium
    # 足した画材（木炭・パステルなど）の指定は、窓の筆だけでなく、検品する絵と工程の PNG に描く線（ストローク）も同じ画材で描く
    # （ラフ画・線画・清書・線の仕上げ。アタリは利用者の決めた画材の表どおり色鉛筆のままにし、持ち替えない）。
    # 線の形（強弱・影の斜線）は工程の画材（pen_brush など）で決め、描く筆だけを替える（窓の show_phase と同じ持ち替え）。
    # 模型に渡す言葉は変えない。前は窓の筆だけが木炭で、検品と PNG はペンの線だった（#422）
    added_medium = tool_medium if tool_medium != stage_medium else None

    def in_medium(strokes_):
        return [dict(line, tool=added_medium) for line in strokes_] if added_medium and strokes_ else strokes_

    def tell(words):
        say(f"{WORDS_NOTE}{words}")

    def rough_prompt():
        """構図ラフを描く言葉（頼みの訳に、ラフの画材の言葉を足した物）。構図ラフ・アタリで使う"""
        return f"{st['prompt']}, {BRUSH_WORDS[rough_brush]}"

    def pen_prompt():
        """線画を描く言葉（頼みの訳に、線画の画材の言葉を足した物）。線画で使う"""
        return f"{st['prompt']}, {pen_words}"

    def gpen_prompt():
        """清書を描く言葉（頼みの訳に、清書の画材の言葉を足した物）。清書と線の仕上げで使う"""
        return f"{st['prompt']}, {BRUSH_WORDS[clean_brush]}"

    def line_words(i):
        """線の工程の、線の描き方だけの言葉（頼みの訳は入れない）。その工程の画材の言葉"""
        if names[i] == "清書":
            return BRUSH_WORDS[clean_brush]
        return BRUSH_WORDS[rough_brush] if i <= 3 else pen_words if i == LATE_FROM else ""

    def phase_prompt(i):
        """工程 i で直すときに模型に渡す言葉。ラフの工程（構図ラフ・アタリ・描き込みラフ）は鉛筆のラフの言葉、線画はペンの言葉、清書は G ペンの言葉、
        色の工程（下塗りから）は頼みの訳だけ"""
        if i <= 3:
            return rough_prompt()
        if i == LATE_FROM:
            return pen_prompt()
        if names[i] == "清書":
            return gpen_prompt()
        return st["prompt"]

    def _kind():
        """描く物の種類。m_atari が頼みの言葉とタガーの結果で決めて st に置く。決まっていなければ人として扱う"""
        return st.get("kind", "person")

    def _is_person():
        """人かどうか"""
        return _kind() == "person"

    def _has_face():
        """顔・目・足があるかどうか（人・動物・人型ロボット・架空の生き物）。物・風景・人型でないロボットは偽"""
        return _kind() in ("person", "face")

    def keep_tone(img, ref, where, mask=None):
        """描き重ねた絵を、前の工程の絵の色と明るさに合わせる（霞み・枠・色褪せを次の工程へ持ち越さない）"""
        if img is None or ref is None:
            return img
        try:
            out, rec = pt.guard(img, ref, mask)
        except Exception as e:   # noqa: BLE001  色・明るさの保全を検証できない候補は採用しない
            say(f"{where}: 色と明るさを検証できなかったため、修正前の絵に戻します（{type(e).__name__}: {e}）")
            return ref
        rec["where"] = where
        tones.append(rec)
        if rec["raw_flaws"]:
            say(f"{where}: 描き重ねで " + "、".join(rec["raw_flaws"]) + (" ので、前の絵を使います" if rec["kept_ref"] else " のを、色合わせで直しました"))
        return out

    gate_log = []   # 門が採らなかった出力の記録（どこで、何が増えたか）。phases.json の "gate" に残す
    checklist_log = []   # アタリを描き始める前に作った、アタリで確かめる物の一覧（描き直すたびに 1 つ）。phases.json の "checklist" に残す
    dirt_memo = {}  # 測った汚れの使い回し（同じ絵は、次の処理の前の絵としてもう一度比べられる）

    def admit(before, after, where, ref=None, skip=()):
        """門: 描く処理・清書・直し・後処理の出力は、全部ここを通してから次へ渡す（atelier/ai/phase_dirt.py）。
        前の絵より汚れ（斑点、縁のギザギザ、二重の輪郭、色むら、線の太り）が増えた出力は採らず、前の絵を返して 1 行知らせる。
        止めない・聞かない（前の絵のまま進むだけ）。どの処理も前より汚い絵を渡さなければ、工程が進むほど奇麗になるだけになる。
        ref は比べる相手を替えるとき（線の絵に初めて色を塗る下塗りは、描き重ねの土台にした色の絵と比べる）、
        skip は比べない項目（鉛筆のラフをペンでなぞる所は、縁が締まり線が太るのが正しいので、その 2 つは比べない）"""
        out, why, _numbers = pd.admit(before, after, ref=ref, skip=skip, memo=dirt_memo)
        if why:
            gate_log.append({"where": where, "why": list(why)})
            say(f"{where}: 前の絵より汚れが増えるので（{'、'.join(why[:3])}）、前の絵のまま進みます")
        return out

    def measure_base(img, full=True):
        """1 枚の絵を、土台と比べるための検品一式で測る。bench の final_check と同じ組（頼んだ物・手足顔・体）に、
        画素の物差し（ゴミ）を足す。返すのは {"flaws", "severity", "kind"}。頼んだ物の検品が読めなければ None
        （比べられない物を比べたことにしない）。物・風景では手足顔・体を見る模型は使わない（工程の検品と同じ分け方）。
        full=False は候補のふるい用: 一番重い体の検品（部位分け・人数の模型）だけを省き、アタリの物差し
        （頼んだ物・手足顔・ゴミ）で測る。体の検品には、頼んだ物の検品が読んだタグを使い回す
        （同じ絵のタグを 2 度読まない）"""
        seen = memo.get("base_parts")   # 土台を描いたときの確かめ（base_parts）が同じ絵で読んだ結果。同じ絵を 2 度読まない
        seen = seen if seen is not None and seen[0] is img and seen[1] == st["prompt"] else None
        req = seen[2] if seen is not None else checks.request(img, st["prompt"])
        if not req.get("readable"):
            return None
        flaws = _people(req) + _missing(req) + _extra(req) + _duplicates(req) + _fictional(req) + _inventory(req)
        kind = subject_kind(st["prompt"], req)
        st["base_tags"] = req.get("read")   # 土台の絵（色）で読んだタグ。線の工程の手・足の検品でも使う（線の絵からは靴を読めない）
        if kind == "person":
            res = seen[3] if seen is not None and seen[3] is not None else hands_of(img, req.get("read"))
            if res.get("readable"):
                flaws += list(res.get("bad", []))
            if full:
                # 体の検品の使い回しは _Safe のキャッシュ（SAME_CHECKS に body を含む）が担う。同じ絵は 2 度読まない
                bd = checks.body(img, st["prompt"], tags=req.get("read"))
                if bd.get("readable"):
                    flaws += list(bd.get("bad", []))
        elif kind == "face":
            res = seen[3] if seen is not None and seen[3] is not None else hands_of(img, req.get("read"))
            if res.get("readable"):
                flaws += _face_bad(res)
        d = pt.dust(img)
        if d.get("readable") and d["count"]:
            flaws.append(f"ゴミがある（{d['count']} 個）")
        return {"flaws": flaws, "severity": _compare_severity(flaws), "kind": kind}

    def base_parts(img):
        """土台の、後の工程では直せない崩れ（手の指・足の指・顔）。返すのは (崩れ, 検品が壊れていて読めなかった訳か None)。
        下塗りは線画ではなく土台の色の絵に描き重ねて作るので、土台の手の指が初めから 4 本だと、線画でいくら直しても色の絵には
        伝わらない（本物の回: 線画は両手 5 本、下塗りで右手が 4 本。囲みの直しは 3 回空振りして未完成で終わった）。
        検品が動いて読めなかった手・足・顔は崩れとして扱う。部品が無い・例外で落ちた検品は絵を替えても読めないので、訳を返す。
        人数・頼んだ物・位置ずれ・地平線・体の形はここでは見ない。構図ラフの検品（F64）が見て、直らなければアタリへ持ち越す。
        0.1.78〜0.1.93 は土台でもこれらを見て、どれか 1 つで土台を描き直し続け、構図ラフの段から先へ進まなかった（改悪を戻した）"""
        saved = memo.get("rough_reference")
        req = (saved[2] if saved is not None and saved[0] is img and saved[1] == st["prompt"]
               else checks.request(img, st["prompt"]))
        kind = subject_kind(st["prompt"], req if req.get("readable") else None)
        memo["base_parts"] = (img, st["prompt"], req, None)
        if kind not in ("person", "face"):
            return [], None   # 物・風景は手・足・顔を見ない（工程の検品と同じ分け方）
        before = len(checks.failures)
        res = hands_of(img, req.get("read") if req.get("readable") else None)
        memo["base_parts"] = (img, st["prompt"], req, res)
        if not res.get("readable"):
            broken = checks.failures[before:]
            if broken:
                return [], "、".join(r for _n, r in broken)
            if _parts_missing(res):
                return [], str(res.get("reason"))
            return [items.UNREADABLE + "（手・足・顔）"], None
        return (list(res.get("bad", [])) if kind == "person" else _face_bad(res)), None

    def tell_base(raw):
        """土台の手・足・顔・頼んだ物の崩れを知らせる。描き直さない（土台は 1 回だけ描く）。
        種を替えて描き直す輪は、崩れの減らない頼みで土台と構図ラフを 5〜6 回描き、1 枚を 42 分から 208〜284 分に延ばした
        （docs/knowledge/tech/pro-time-restore.md）。崩れは構図ラフの確かめからアタリで確かめる物の一覧へ渡り、
        アタリの囲みの直しで直しにいく。直りきらなければ残った崩れとして最後に出す（黙って通さない）"""
        flaws, broken = base_parts(raw)
        if broken:
            say(f"土台の手・足・顔を検品できませんでした（{broken}）。この土台で進みます")
        elif flaws:
            say(f"土台に崩れがあります（{'、'.join(flaws[:3])}）。土台は描き直さず、アタリで直します。"
                "直りきらなければ残った崩れとして最後に出します")

    def draw_foundation(seed):
        accepted = st.get("pro_foundation") if prefer_quality else None
        if accepted is not None:
            return accepted[1]
        guide = {}
        if guide_base is not None:
            guide.update(base=guide_base, strength=guide_strength)
        if reference is not None:
            guide.update(reference=reference, ref_scale=ref_scale)
        image = painter.paint(st["prompt"], seed, size=(w, h), **guide)
        tell(st["prompt"])
        if prefer_quality:
            st["pro_foundation"] = (seed, image)
        return image

    def paint_base():
        """土台: 頼みの言葉そのままで一発で描いた絵（人間で言う 80 点の構図ラフ）。工程はこの絵を 100 点へ磨き上げる。
        土台の絵は内側の基準だけに使い、画面に出さない・工程の絵として保存しない（見せるのは白い紙から描き上がる工程の絵だけ）。
        検品一式で測って、崩れの重さを st["base"] に残す。返すのは模型に渡した言葉"""
        stop()
        words = []
        img = st.pop("base_raw", None)   # ラフ画の工程で描いた土台があれば、それを測るだけ（同じ絵を 2 度描かない）
        if img is None:
            if not (prefer_quality and st.get("pro_foundation")):
                words.append(st["prompt"])
            img = draw_foundation(st.get("seed_pick", st["seed"]))
        got = measure_base(img)
        if hasattr(checks, "keep_image"):
            # 下塗りの出口の形の見張りが、この土台をもう一度測る（同じ絵を 2 度読まない）。持つのは崩れの無かった土台だけ。
            # 崩れのある土台の計測は直しの起点なので、使い回さずに測り直す（アタリの確かめの base_parts の使い回しと同じ絞り）
            checks.keep_image(img if got is not None and not got["flaws"] else None)
        st["base"] = {"image": img, "flaws": [] if got is None else got["flaws"],
                      "severity": None if got is None else got["severity"], "kind": None if got is None else got["kind"]}
        if on_base is not None and not hushed[0]:
            # 土台の絵は画面に出さないのが決まり。preview（見せる絵の通り道）には流さず、
            # デバッグモードで「何を直そうとしているのか」を薄く重ねて見るためだけに、
            # 専用の渡し口（on_base）で窓へ渡す。前は印を付けて preview に流していたが、
            # 受け側が印を見落とすと土台がそのまま画面とタイムラプスに出た（0.1.28）。
            # 通り道自体を分ければ、見落としでは出ない
            on_base(img.copy())
        if got is None:
            say("土台の絵を検品できませんでした（良くなったかを比べる基準は無しで進めます）")
        else:
            say(f"土台の絵の崩れの重さは {got['severity']} です（最後の絵の重さがこれより小さいことが、仕上がりの条件です）")
        return words

    def stop():
        if getattr(painter, "stop", False) is True:
            raise Stopped("止めました")
        if getattr(painter, "stop_and_keep", False) is True:
            raise StopAndKeep("途中を残して止めました")

    def _painter_steps():
        """今の描く工程の数（偽の模型など持たない物は None）。同じ計算かどうかの見分けに使う"""
        s0 = getattr(painter, "steps", None)
        return s0 if isinstance(s0, int) else None

    def hands_of(img, tags=None):
        """手・足・顔の検品。読んだタグ（靴を履いているか）を渡す。タグを渡さないと、靴の先を足の指として数え、
        崩れの無い絵でも「指が足りない」になった（検証 46162261285 の 1 回描き）。タグを受けない検品（試験の偽物）には渡さない"""
        import inspect
        inner = getattr(getattr(checks, "inner", checks), "hands", None)   # 例外を読めないにする包み（_Safe）の中の検品
        try:
            takes = inner is not None and "tags" in inspect.signature(inner).parameters
        except (TypeError, ValueError):
            takes = False
        img = without_tone(img)
        got = checks.hands(img, st["prompt"], tags=tags) if takes and tags is not None else checks.hands(img, st["prompt"])
        return through_base(img, got)

    def tone_dots(img):
        """頼みの網点のうち、今の絵に残っている点の画素（真偽の配列）。無ければ None。あとの筆や直しで変わった点は、
        網点を入れる前の絵より、入れた絵に近いときだけ点と数える"""
        toned, split = st.get("toned"), (st.get("splits") or {}).get("仕上げ")
        if toned is None or split is None or img is None or not (img.size == toned.size == split[1].size):
            return None
        import numpy
        now, dots, under = (numpy.asarray(im.convert("RGB"), numpy.int16) for im in (img, toned, split[1]))
        left = split[0] & (numpy.abs(now - dots).max(axis=2) < numpy.abs(now - under).max(axis=2))
        return left if left.any() else None

    def without_tone(img):
        """手・足・顔と絵の面の崩れを読むための、頼みの網点の点を除いた絵。点の乗った手は、指が欠けた・手の色が違うと読まれ、
        手の囲みの網点だけが元の絵の色で四角く塗りつぶされた。点の並びは崩れた文字とも読まれ、背景の色で埋められた（B-842）。網点が無ければ img そのもの"""
        got = memo.get("without_tone")
        if got is not None and got[0] is img and got[1] is st.get("toned"):
            return got[2]
        dots = tone_dots(img)
        if dots is None:
            return img
        import numpy
        plain = numpy.array(img.convert("RGB"))
        plain[dots] = numpy.asarray(st["splits"]["仕上げ"][1].convert("RGB"))[dots]
        out = Image.fromarray(plain, "RGB")
        memo["without_tone"] = (img, st.get("toned"), out)
        return out

    def over_base():
        """塗り以降（下塗りから仕上げ）で、比べる元の絵がある Pro の回か。この間は、前の工程の絵や線だけの絵へ戻さず、手・足・顔・体を
        模型で描き直さない。崩れは元の絵の色で上から塗り重ねて直す（keep_base_shape）。形の直しは、塗る前の元の絵で終えている。
        元の絵の無い回は偽で、前の動きのまま"""
        ref = shade_reference()
        return ref is not None and not line_art and not only_draw and "下塗り" in (st.get("layers") or {})

    def taken_away(img, box):
        """アタリで消した物の所か（囲みの半分以上）。消した手・足は、見つからなくて正しい"""
        removed = st.get("removed")
        return removed is not None and _share(removed.convert("L").resize(img.size).crop(tuple(int(v) for v in box))) >= 0.5

    def base_hands():
        """元の絵の手・足・顔の読み。元の絵が替わるまで使い回す"""
        raw = shade_reference()
        got = memo.get("base_hands")
        if got is None or got[0] is not raw:
            read, counted = hands_of(raw, st.get("base_tags")), polished.get("counted") or []
            if counted:   # 高画質の絵が手本になった。描いた大きさで数えられた手のうち、あとから変わっていない手を、数えられたとする
                from atelier.ai import base_paint
                on = polished.get("counted_on")
                read = hand_recount.settled(read, [b for b in counted if on is not None and on.size == raw.size
                                                   and base_paint.same_place(raw, on, [round(v) for v in b])])
            got = memo["base_hands"] = (raw, read)
        return got[1]

    def through_base(img, hr):
        """塗り以降の絵の手・足・顔の読み hr のうち、元の絵とほぼ同じ画素の所は、元の絵の読みにそろえる。指の数の読みは、同じ手でも
        周りの数画素の差で揺れ、元の絵と同じになった手を「新しい崩れ」と読んで、崩れていた前の絵へ戻していた（B-831）。
        元の絵と違う所は、読んだとおりに返す。元の絵で見つかっていたのに見つからなくなった所は、崩れ（LOST_PART）として足す"""
        ref = shade_reference()
        if ref is None or img is None or img is ref or not over_base() or ref.size != img.size:
            return hr
        from atelier.ai import base_paint
        was = base_hands()
        if not was.get("readable"):
            return hr
        out, took, finishing = dict(hr), False, plan.done() or names[plan.current()["phase"]] == "仕上げ"
        for key in ("hands", "feet", "faces"):
            now = list(hr.get(key) or [])
            for part in was.get(key) or []:
                if not part.get("box") or not part.get("seen", True):
                    continue
                same = [p for p in now if p.get("box") and _same_place(tuple(p["box"]), tuple(part["box"]))]
                if not base_paint.same_place(img, ref, part["box"]):
                    if not same and not taken_away(img, part["box"]):
                        # 元の絵で見つかっていた所が、違う絵になって見つからない。直ったのではなく読めなくなった物なので、崩れとして残す（B-837）
                        # 塗る前から崩れていた所は、仕上げの前の平らな塗りでは元の崩れのまま数え、塗り重ねる理由にはしない（形は変わらない）
                        took, had = True, list(part.get("bad") or [])
                        lost = [("顔: " if key == "faces" else "") + LOST_PART] if finishing or not had else []
                        now.append({**part, "bad": had + lost})
                    continue
                if len(same) == 1 and (same[0].get("bad") or []) == (part.get("bad") or []):
                    continue
                took = True
                at = now.index(same[0]) if same else len(now)
                now = [p for p in now if not any(p is q for q in same)]
                now.insert(at, part)
            out[key] = now
        if not took:
            return hr
        names_of = (("hands", "手 "), ("feet", "足 "))
        rest = [f for f in hr.get("bad", []) if not str(f).startswith(("手 ", "足 ", "顔"))]
        out["bad"] = [f"{head}{k}: {f}" for key, head in names_of for k, p in enumerate(out[key], 1) for f in p.get("bad") or []] \
            + rest + [f for p in out["faces"] for f in p.get("bad") or []]
        out["readable"] = True
        gate_log.append({"where": "手・足・顔の読み", "why": [f for f in hr.get("bad", []) if f not in out["bad"]][:5], "same_as_base": True})
        return out

    def stage_aim():
        """今の工程の行き先の絵。下塗りからハイライトまでは元の絵を分けた絵、仕上げは元の絵そのもの。元の絵の色をそのまま
        下塗りへ塗り重ねると、影と照りまで塗りのレイヤーに入り、影の工程に描く物が残らなかった（B-853）"""
        ref = shade_reference()
        name = names[plan.current()["phase"]] if not plan.done() else names[n - 1]
        if ref is None or name not in ("下塗り", "細部", "影", "明暗", "ハイライト"):
            return ref
        from atelier.paint import undercoat
        return undercoat.stages(ref)[0][name]

    def keep_base_shape(img):
        """塗り以降の絵で、工程の計算で消えた形（指、目、小物。base_paint.lost_places）と、元の絵には無い（元の絵より重い）
        手・足・顔の崩れの囲みを、元の絵の色で細かく塗り重ねて直す。返すのは (絵, 塗り重ねた画素の数)。消えた形は検品の読みを待たずに
        色の差で見つける（B-833）。手・足・顔の囲みの外まで見るのは、元の絵の色を写すだけの下塗りで、細部から後は描き足した筆を消さない。
        影・明暗・ハイライトの計算が囲みの外で潰した所は、筆を足す前に、計算のすぐ後で直す（shade_from_reference。B-836）。
        塗り残し（紙のままの所）は、塗り残しの検品の直しに任せる。仕上げは画風の筆が元の絵に無い色を置くので、色の差では決めず、検品が読んだ崩れだけを直す。
        元の絵にもある崩れは、塗り重ねても同じ形にしかならないので触らない。アタリで消した物、直しや赤ペンで変えた所、清書の線は残す。
        計算なので、同じ絵に 2 度掛けても変わらない"""
        ref = shade_reference()
        if img is None or not over_base() or ref.size != img.size:
            return img, 0
        figure = _is_person() or _has_face()
        was = base_hands() if figure else {}
        i, found = plan.current()["phase"] if not plan.done() else n - 1, 0
        if names[i] != "仕上げ":
            import numpy as np
            from atelier.ai import base_paint
            hold, ink = kept_pixels(img)
            bare = pt.coverage_mask(img, ref)[0] if names[i] == "下塗り" else None
            skip = np.zeros((img.height, img.width), bool)
            for m in (hold, ink, None if bare is None else np.asarray(bare.convert("L")) > 0):
                if m is not None:
                    skip |= m
            parts = [p["box"] for key in ("hands", "feet", "faces") for p in was.get(key) or [] if p.get("box")]
            area = base_paint.lost_places(img, stage_aim(), parts, skip, everywhere=names[i] == "下塗り")
            if area is not None:
                img, found = paint_over(img, None, area)
        if not figure or not was.get("readable"):
            return img, found
        now = hands_of(img, st.get("base_tags"))
        boxes = [b for b, _k in broken_parts(was, now)]
        for key in ("hands", "feet", "faces"):
            for part in now.get(key) or []:
                if not part.get("bad") or not part.get("box"):
                    continue
                box = tuple(part["box"])
                same = [p for p in was.get(key) or [] if p.get("box") and _same_place(box, tuple(p["box"]))]
                if not same or any(b == tuple(p["box"]) for p in same for b in boxes):
                    boxes.append(box)   # 元の絵には無い所の手、または崩れた手の今の囲み
        if boxes:
            img, px = paint_over(img, boxes, mended="mended_shape")   # 色をならす道具の跡を守ると、崩れた手が半分だけ残る
            found += px
        return img, found

    def kept_pixels(img, mended="mended", before=None):
        """塗り重ねで変えない画素（直し・赤ペンで変えた所、アタリで消した物）と、線を強調する画風の清書の線の画素。無ければ None。
        mended は守る直しの跡の名前（note_mend）。"mended" は全部、"mended_shape" は色をならす道具の跡を除いた物、None は守らない。
        before（計算の前の絵）があれば、そこでもう元の絵の色になっている画素は守らない（直しは残っていないので、守ると潰れだけが残る。B-841）"""
        from numpy import asarray
        removed, hold = st.get("removed"), st.get(mended, st.get("mended")) if mended else None
        hold = hold if hold is not None and hold.shape == (img.height, img.width) else None
        if hold is not None and before is not None:
            from atelier.ai import base_paint
            hold = hold & base_paint.differs(before, shade_reference())
        if removed is not None and removed.getextrema()[1] != 0:
            gone = asarray(removed.convert("L").resize(img.size)) > 0
            hold = gone if hold is None else hold | gone
        line = (st.get("layers") or {}).get("清書")
        return hold, pt.line_pixels(line) if strong_lines and line is not None and line.size == img.size else None

    def mend_crushed(before, img, what, toward=False):
        """仕上げの計算 what（before から img を作った物）が潰した形だけを、元の絵の色で塗り重ねる。返すのは直した絵。潰した所が無ければ img そのもの。
        画風の筆は元の絵に無い色を置くので、元の絵との色の差では決めない。元の絵へ寄せるだけの計算（toward）は、遠ざかった所が壊れた所。
        筆と網点は、元の絵にある線と縁が消えた所が壊れた所（base_paint.crushed）。検品が読めたかには頼らない（B-837）"""
        ref = shade_reference()
        if before is None or img is None or img is before or not over_base() or not (before.size == img.size == ref.size):
            return img
        from atelier.ai import base_paint
        area = (base_paint.pushed_away if toward else base_paint.crushed)(before, img, ref)
        if area is None:
            note_crushed("仕上げ", what, None, img)
            return img
        out, px = paint_over(img, None, area, within=base_paint.touched(before, img), mended="mended_shape", before=before)
        note_crushed("仕上げ", what, (base_paint.pushed_away if toward else base_paint.crushed)(before, out, ref), out)
        if px:
            gate_log.append({"where": f"「仕上げ」の計算（{what}）", "why": [], "painted": px})
            say(f"「仕上げ」の計算（{what}）でつぶれた所を、元の絵の色で塗り重ねました（{px} 画素）")
        return out

    def note_crushed(stage, what, area, img):
        """塗り重ねたあとも、直しの跡（赤ペンなど）を守るために潰れたまま残った所を、残った崩れに出す。黙って残さない（B-841）。
        area は塗り重ねたあとの絵で探し直した潰れた所。無ければ、工程の入り口へ戻ってやり直した絵に、前の回の行を残さない"""
        key = f"{stage}／つぶれた所（{what}）"
        hold = None if area is None else kept_pixels(img, "mended_shape")[0]
        left = 0 if hold is None else int((area & hold).sum())
        if not left:
            if key not in (st.get("crushed_left") or {}):   # 前の回の潰れは、同じ計算をもう一度掛けた絵にはまだ残っていることがある
                remaining.pop(key, None)
            return
        st["crushed_left"] = {**(st.get("crushed_left") or {}), key: area & hold}   # 途中保存から続けた直しでも外せるよう、絵と一緒に持つ
        flaw = f"「{stage}」の計算（{what}）でつぶれた所が残っている（直した所を守るため、塗り重ねていない。{left} 画素）"
        remaining[key] = [f"{stage}: {flaw}"]
        say(flaw)

    def settle_crushed(moved):
        """潰れたまま残った所（note_crushed）が、あとの直し（赤ペンなど）で全部描き直されたら、残った崩れから外す"""
        left = {}
        for key, area in (st.get("crushed_left") or {}).items():
            area = area & ~moved if area.shape == moved.shape else area
            if area.any():
                left[key] = area
            else:
                remaining.pop(key, None)
        st["crushed_left"] = left

    def paint_over(img, boxes, area=None, within=None, mended="mended", before=None):
        """元の絵の色で塗り重ねる（base_paint.repaint）。下塗りのレイヤーにも同じ所を塗る。boxes も area も None なら、
        絵の全体から崩れた所を拾う"""
        from atelier.ai import base_paint
        ref, (hold, ink) = stage_aim(), kept_pixels(img, mended, before)
        dots = tone_dots(img) if area is None else None   # 囲みや絵の全体を塗るときは、頼みの網点を消さない（B-842）
        if dots is not None:
            # 点の下の絵も同じ所を塗り直す。壊れたまま持つと、点を除いて読むたびに、直した手が壊れて見える
            moved, under = st["splits"]["仕上げ"]
            st["splits"] = {**st["splits"], "仕上げ": (moved, base_paint.repaint(under, ref, boxes, hold, ink, fine=True)[0])}
            memo.pop("without_tone", None)
            hold = dots if hold is None else hold | dots
        i = plan.current()["phase"] if not plan.done() else n - 1
        out, px = base_paint.repaint(img, ref, boxes, hold, ink, area, fine=names[i] in ("明暗", "ハイライト", "仕上げ"), within=within)
        if px and names[i] == "下塗り":
            st["layers"] = {**st["layers"], "下塗り": base_paint.repaint(st["layers"]["下塗り"], ref, boxes, hold, None, area)[0]}
            st["layers"]["下塗り"].save(keep / f"layer-{4 + 1:02d}-下塗り.png")
        return out, px

    def points(img):
        got = checks.points(img)
        return dict(got.get("points") or {}) if got.get("readable") else {}

    def base_points(raw):
        """土台の体の 17 点を読む所を 1 か所にする。構図ラフの確かめ（m_thumbs）、アタリで確かめる物の一覧、
        構図ラフとアタリのストロークが、同じ土台の同じ結果を使い回す（模型を呼ぶ回数を増やさない）"""
        got = memo.get("base_points")
        if got is not None and got[0] is raw:
            return dict(got[1])
        res = checks.points(raw)
        pts = dict(res.get("points") or {}) if res.get("readable") else {}
        memo["base_points"] = (raw, pts)
        if not res.get("readable") and res.get("reason"):
            # 読めなかった訳（模型が無い・例外で止まった）。ラフ画とアタリの目印の unread に残す（points() は訳を捨てる）
            memo["base_points_why"] = (raw, str(res["reason"]))
        return dict(pts)

    def base_eyes(raw):
        """土台の両目の形（瞳の楕円・まぶた）。体の点の模型は、傾いた顔や前髪の掛かった顔で目を 1 つ分外すので、絵の中の瞳を
        測って決める（eye_fit）。人物でない絵と、測れない絵では None。同じ土台では 1 回だけ測る（線画と清書が同じ目を使う）"""
        got = memo.get("base_eyes")
        if got is not None and got[0] is raw:
            return got[1]
        from atelier.person import eye_fit
        eyes = eye_fit.measure(raw, base_points(raw)) if prefer_quality and _is_person() else None
        memo["base_eyes"] = (raw, eyes)
        return eyes

    def irises_at(size):
        """土台で測った両目の瞳の楕円（中心と半径、左から）を、size の絵の座標で返す。測れない絵では空"""
        raw = (st.get("base") or {}).get("image")
        sx, sy = (size[0] / raw.width, size[1] / raw.height) if raw is not None else (1.0, 1.0)
        return [tuple(float(v) * k for v, k in zip(e["iris"], (sx, sy, sx, sy))) for e in (base_eyes(raw) if raw is not None else None) or []]

    def eyes_in_place(pts, size=None):
        """体の点 pts の両目を、土台で測った瞳の真ん中に置き直した写し（size はその絵の大きさ）。測れない絵ではそのまま。
        顔のずれを見る確かめ（直す前と後の点を比べる所）には使わない"""
        raw = (st.get("base") or {}).get("image")
        eyes = base_eyes(raw) if raw is not None and pts and "left_eye" in pts and "right_eye" in pts else None
        if not eyes:
            return pts
        w, h = size or raw.size
        ends = [iris[:2] for iris in irises_at((w, h))]
        names = sorted(("left_eye", "right_eye"), key=lambda k: pts[k][0])
        return {**pts, **{name: (*at, *pts[name][2:]) for name, at in zip(names, ends)}}

    def draws_people(raw):
        """アタリに人物の骨組み（頭の丸と十字・中心線・肩と腰・関節の印）を引く絵か。頼みとタガーの読み（土台の確かめが読んだ物）で
        人と決まったときだけ。頼みの言葉だけで決めると、決め手の無い頼み（城の風景）が人物に倒れ、顔の肌の見当から塔に
        頭の丸と十字・中心線を引き、絵の物と対応しない丸と線になった（前は「物でない」で決め、動物の額にも引いた）"""
        bp_ = memo.get("base_parts")
        req_ = bp_[2] if bp_ is not None and raw is not None and bp_[0] is raw and isinstance(bp_[2], dict) and bp_[2].get("readable") else None
        return subject_kind(st["prompt"], req_) == "person"

    def stroke_frame(raw):
        """構図ラフとアタリのストロークの目印（body_frame.measure）。体の点は base_points で読む（構図ラフの確かめや一覧が同じ土台で
        読んでいればその結果を使い回し、読んでいなければここで 1 回だけ読む）。前は読んだ結果だけを使い、測る台（only_draw）と
        構図ラフの形を見ない道では体の点を 1 度も読まず、本物の模型の回の構図ラフとアタリが必ず主役の塊の目印になった。
        手・足の枠は土台の確かめ（base_parts）が読んだ結果だけを使い、ここでは手の検品を呼ばない（無ければ関節の向きの先に置く）。
        同じ土台では 1 回だけ測る。ただし塊の目印は持ち越さない（あとから体の点か手の枠が読めた土台では測り直す）"""
        from atelier.person import body_frame
        bp_ = memo.get("base_parts")
        hands = bp_[3] if bp_ is not None and bp_[0] is raw and isinstance(bp_[3], dict) else None
        req_ = bp_[2] if bp_ is not None and bp_[0] is raw and isinstance(bp_[2], dict) and bp_[2].get("readable") else None
        seen_pts = memo.get("base_points")
        why = None   # 体の点を読めなかった訳。目印の unread に残す（say だけでは記録から追えない）
        if seen_pts is not None and seen_pts[0] is raw:
            pts = dict(seen_pts[1])
        elif subject_kind(st["prompt"], req_) != "person":
            pts = {}   # 人物の写らない絵（物・風景・動物など）は人物の骨組みを作らない。人の体の点の模型を呼ばない（動物に人の骨組みを当てない）
        else:
            try:
                pts = base_points(raw)
            except Exception as e:   # noqa: BLE001  体の点が読めなくても塊の目印で続ける（読めなかった点の名前は目印の unread に残る）。
                # 例外の訳は知らせる（黙って塊の目印にすると、本物の回で人物の骨組みにならなかった訳が記録から追えない）
                why = f"{type(e).__name__}: {e}"
                say(f"土台の体の点を読めませんでした（{why}）。アタリは主役の塊の目印で描きます")
                memo["base_points_said"] = raw
                pts = {}
                # 同じ土台で読み直さない（アタリと記録の目印で 2 度、同じ例外で模型を呼び、同じ知らせを出さない）
                memo["base_points"], memo["base_points_why"] = (raw, {}), (raw, why)
        why_ = memo.get("base_points_why")
        if why_ is not None and why_[0] is raw:
            why = why_[1]
        got = memo.get("base_frame")
        if got is not None and got[0] is raw:
            fr0, pts0, hands0 = got[1], got[2], got[3]
            if fr0 is None or fr0.get("kind") != "mass" or (pts == pts0 and (hands is None or hands0 is not None)):
                return fr0
        try:
            fr = body_frame.measure(raw, points=pts, hands=hands)
            if (isinstance(fr, dict) and fr.get("kind") == "mass" and subject_kind(st["prompt"], req_) == "person"
                    and pt.parts(raw) is None):
                # 体の点の模型も部位分けの模型も無い人物の絵: 顔の肌と主役の形から点の見当を取り、頭の丸・胴・手足の骨組みで描く。
                # 塊の目印のままだと、ラフ画とアタリが人物の外形の袋 1 つと中心線だけになった。部位分けが読めれば、
                # ラフ画とアタリは部位の塊から測るので（見当より確か）、見当は使わない。部位分けはこのあとラフ画が同じ土台で読む
                from atelier.person import figure_guess
                try:
                    guess = {**figure_guess.points(raw), **pts}
                except Exception as e:   # noqa: BLE001  見当が取れなければ塊の目印のまま（訳は残す）
                    guess = {}
                    fr["unread"] = list(fr.get("unread") or []) + [f"体の点の見当（{type(e).__name__}）"]
                if guess:
                    got_ = body_frame.measure(raw, points=guess, hands=hands)
                    if got_.get("kind") == "figure":
                        got_.setdefault("measured", {})["points"] = "guess"
                        got_["unread"] = list(got_.get("unread") or []) + ["体の点（模型で読めず、顔の肌と主役の形からの見当）"]
                        fr = got_
            if why is not None and isinstance(fr, dict) and fr.get("kind") == "mass":
                fr["unread"] = list(fr.get("unread") or []) + [f"体の点を読めなかった訳（{why}）"]
                if memo.get("base_points_said") is not raw:
                    # 読めなかった訳は 1 度だけ知らせる。前はラフ画がここを先に通って知らせていた。ラフ画が体の点を
                    # 使わなくなり、測る台の道では訳が記録の外へ出なくなった
                    memo["base_points_said"] = raw
                    say(f"土台の体の点を読めませんでした（{why}）。アタリは主役の塊の目印で描きます")
        except Exception as e:   # noqa: BLE001  目印が測れなくても工程は続ける（ラフ画とアタリの線を描かない）。訳は知らせる
            say(f"構図ラフとアタリの目印を測れませんでした（{type(e).__name__}: {e}）")
            fr = None
        memo["base_frame"] = (raw, fr, pts, hands)
        return fr

    def phase_note(what):
        """進みの欄の工程の行を、今していることに合わせる（模型が土台を描いている間に「構図ラフ／描く」と出さない）。
        窓は「工程 i/N「名前」」の知らせで工程の行を書き換えるので、同じ番号のまま中身だけを替えて知らせる"""
        try:
            j, nn = plan.number()
            cur = plan.current()
            head = names[cur["phase"]] if cur else names[0]
        except Exception:   # noqa: BLE001  計画の前（描き始める前）は知らせない
            return
        if not j:   # 今の工程が数から外れた（飛ばした）とき、「工程 0/N」を出さない。欄は前に知らせた番号のまま
            return
        say(f"工程 {j}/{nn}「{head}／{what}」")

    def pencil_picture(strokes_, size, over=None):
        """ストロークをアプリの筆の部品で 1 本ずつ順に描いた絵（白い紙の上。over があればその絵の上）。描けなければ None"""
        from atelier.paint import stroke_render
        try:
            return stroke_render.render(strokes_, size) if over is None else stroke_render.render(strokes_, size, paper=over.convert("RGB"))
        except Exception as e:   # noqa: BLE001  描けなくても工程は続ける。訳は知らせる
            say(f"ストロークを筆で描けませんでした（{type(e).__name__}: {e}）")
            return None

    # 描く工程。どれも {"image", "words", "note", "numbers"} を返し、測ることも直すこともしない
    def scene_identity(image):
        # Content rather than object identity: pause/resume reconstructs
        # PIL images even when the drawing has not changed.
        return image.mode, image.size, sha256(image.tobytes()).hexdigest(), st["prompt"]

    def saved_scene_plan(kind, image):
        plan = st.get(kind)
        if plan is None or plan[0] != scene_identity(image):
            return None
        return [list(path) for path in plan[1]], *plan[2:]

    def save_scene_plan(kind, image, paths, *rest):
        # A fresh immutable plan is safe in the shallow snapshots used for
        # retry/pause. Never edit old accepted paths or reuse a changed image.
        st[kind] = (scene_identity(image), tuple(tuple(tuple(pt) for pt in path) for path in paths), *rest)

    def d_thumbs(v):
        # ラフ画は「何を何処に描くか」を描く工程。頼みの言葉そのままで土台を 1 枚描き（生成はこの 1 回だけ。画面には出さない）、
        # その絵から何が描かれているかを読み取り、構図を鉛筆のストロークで描いた絵が、この工程の成果になる。
        # 検品が測るのも、アタリが描き重ねるのも、その描いた絵。土台から機械で抜いた絵（pt.rough_from）は成果にも検品の
        # 対象にもしない（前の作りは、抜いた絵とその描き重ねを成果にして、ストロークの絵を表示だけに分けていた。利用者の指摘で改めた）。
        # 前は「鉛筆のラフ」の言葉を足して別の絵を白紙から描かせ、その線に色を描き重ねていた。白い紙の線からの描き重ねは
        # 紙の白を動かせず、最後まで灰色の紙に破線の絵になった（検証 46089737769）。土台と別の構図になるので、土台の色も使えなかった。
        s = st["seed"] + v * 1000
        words = []
        stop()
        accepted = st.get("pro_foundation") if prefer_quality else None
        if accepted is None:
            words.append(st["prompt"])
        else:
            s = accepted[0]
        t_base = time.perf_counter()   # ラフ画の秒の内訳（土台を描く・測る・目印・ストローク）。1 工程の秒だけでは、どこが遅いかが記録から分からなかった
        raw = draw_foundation(s)
        stop()
        if not only_draw and prefer_quality and THUMB_SHAPE:
            # Read the hidden reference during preparation, not as the rough result.
            memo["rough_reference"] = (raw, st["prompt"], checks.request(raw, st["prompt"]))
        phase_note("描く")
        t_checks = time.perf_counter()
        before_failures = len(checks.failures)   # このラフ画を測る間に、部品が無い・例外で読めなかった検品
        # ラフ画の中で模型が生成するのは土台の 1 回だけ（人の工程と同じ: 思い浮かべた絵が土台で、あとは描いて形にする）。
        # 前は土台から抜いた絵に模型がラフの画材で描き重ね、その絵を成果にしていた（v0.1.25〜の作り。守りが採らなかった回は
        # st["rough_rejected"] に残し、アタリの下描きで同じ描き重ねを省いていた）。生成の繰り返しになるうえ、成果が
        # 「描いた絵」にならないのでやめた。アタリの下描き（draft_from）は、この工程の成果（st["thumb"]、ストロークで描いた絵）に描き重ねる
        scene = _explicit_scene(st["prompt"])

        def rough_medium(strokes):
            if added_medium:
                return in_medium(strokes)
            if not prefer_quality or rough_brush == "pencil":
                return strokes
            return [dict(stroke, tool=rough_brush) for stroke in strokes]

        scene_list = []
        if scene:
            from atelier.ai import scene_strokes

            precise = still_forms(raw)
            paths, masses, ground_count = precise[:3] if precise else scene_strokes.composition(raw)
            scene_list = rough_medium(scene_strokes.pencil(raw, paths, ground_count))
            if not scene_list:
                raise RuntimeError("構図ラフに描ける構図の境界を測れませんでした")
            rough = pencil_picture(scene_list, raw.size)
            if rough is None:
                raise RuntimeError("構図ラフを鉛筆で描けませんでした")
            save_scene_plan("scene_layout", raw, paths, tuple(tuple(m) for m in masses), ground_count)
            img = rough
        else:
            img = None   # 成果は下で作るストロークの絵。ここではまだ無い
        def measure_rough(image):
            out = image if image.size == (w, h) else image.resize((w, h))
            req, wt = checks.request(out, st["prompt"]), pt.thumb_weight(out)
            if not only_draw and not prefer_quality and THUMB_SHAPE:
                # Inspect the drawn rough first; then cache source tags so
                # later stages do not repeat the same body inspection.
                memo["rough_reference"] = (raw, st["prompt"], checks.request(raw, st["prompt"]))
            got_m = m_thumbs(out, req)
            broken = checks.failures[before_failures:] + list(got_m.get("hopeless") or [])
            flaws = got_m["flaws"]
            rows = [{"seed": s, **wt, "flaws": len(flaws), "score": [len(flaws), wt["weight_x"]]}]
            say(f"構図ラフを直接描きました（{visits[1] + 1} 枚目、種 {s}、崩れ {len(flaws)}）")
            memo["measured"][1] = (out, st["prompt"], {"flaws": flaws, "numbers": {"thumbs": rows, "picked": s, **got_m["numbers"]},
                                                       "readable": got_m["readable"],
                                                       **({"unreadable": broken} if broken and not got_m["readable"] else {})})
            return out, rows

        st["base_raw"], st["base"] = raw, None
        st["rough_detail"] = []   # 描き込みラフで描く線。下の鉛筆のスケッチを作れたときだけ入る（前の回の線を使い回さない）
        if scene:
            out, rows = measure_rough(img)
            st["thumb"], st["seed_pick"] = out, s
            # 場面の構図ラフは色の塊と形の線で描き、細部と明暗（ROUGH_DETAIL_ONLY）は描かない。その線をここで鉛筆のスケッチから取り、
            # アタリの後の描き込みラフで描く（Issue #453）。前は場面では取らず、描き込みラフが 0 本のまま前の工程の絵が出た（Issue #488）
            from atelier.ai import rough_strokes
            try:
                sketch, _ = rough_strokes.pencil_plan(raw, figure=False, **({"tidy": False} if prefer_quality else {}))
            except Exception as e:   # noqa: BLE001  線が取れなくても工程は続ける（描き込みラフは描けなかったと記録する）。訳は知らせる
                say(f"描き込みラフの線を作れませんでした（{type(e).__name__}: {e}）")
                sketch = []
            st["rough_detail"] = rough_medium([line for line in sketch if line.get("what") in ROUGH_DETAIL_ONLY])
            if not only_draw and not prefer_quality:
                tell_base(raw)
        # ラフ画: 土台の骨組みと大きな形から、鉛筆のストロークを大きい形から 1 本ずつ描いた絵（F97）が、この工程の成果。
        # 検品が測る絵・アタリの下描きの入力（out、st["thumb"]）も、この描いた絵にする（見せる絵と内側の絵に分けない）
        # 比べる所: ラフ画の記録の numbers["rough"]。drawn はストロークで描いた絵が成果になったか（adopted は同義。
        # 描けなければ例外で止まるので、採らなかった回は無い）
        rough_pic, rough_list = None, []
        rough_rec = {"drawn": False, "adopted": False}
        phase_note("鉛筆の線を決める")
        t_frame = time.perf_counter()
        t_strokes = t_frame
        if scene:
            rough_pic, rough_list = out, scene_list
            rough_rec.update(drawn=True, adopted=True, strokes=len(rough_list), frame="scene", source="observed_still_life" if memo.get("still_forms") else "color_regions",
                             drawn_parts=list(dict.fromkeys(line["what"] for line in rough_list)), pencil=True)
        else:
            from atelier.ai import rough_strokes
            # ラフ画は絵の設計図。線の元は描き終わりの絵（土台）の輪郭で、体の点や部位の塊は読まない（模型を呼ばない）。
            # 前は体の点と塊から台形・筒・弧の「人形」と中心の線・動きの線を描き、目印を測るのと線を作るのに数秒、
            # 窓で描き終えるのに 10〜30 秒かかったうえ、絵の設計図として読めなかった（docs/knowledge/tech/rough-outline.md）
            try:
                # ラフ画は鉛筆の絵（形の線に軽い探りの線を重ね、顔・髪・服の中の線と、主役の上だけの黒鉛の濃淡まで描く）。
                # 斜線は余白に引かず、筆圧を鉛筆の軽さに抑える（rough_strokes.pencil_plan の注）
                # 人物の写らない絵では目・眉・鼻・口の印を探さない。人物の絵は前と同じ呼び方（試験の差し替えも前の形で受ける）。
                # Pro のラフ画は線をならさない（荒い鉛筆の線のまま。線画は元絵をなぞり、ラフ画の絵を模型に渡さない）
                rough_kw = ({} if subject_kind(st["prompt"]) == "person" else {"figure": False}) | ({"tidy": False} if prefer_quality else {})
                rough_list, rough_info = rough_strokes.pencil_plan(raw, **rough_kw)
            except Exception as e:   # noqa: BLE001  線が作れなくても工程は続ける（色の塊からの線に切り替える）。訳は知らせる
                say(f"構図ラフの線を作れませんでした（{type(e).__name__}: {e}）")
                rough_list, rough_info = [], {"source": None, "drawn": [], "unread": {"all": f"{type(e).__name__}: {e}"}}
            # 構図ラフは主役・配置・大きな形だけを描く（Issue #453）。細部の線と鉛筆の明暗（ROUGH_DETAIL_ONLY）は、
            # アタリの後の描き込みラフで描く。前は 1 枚のラフ画に全部を描き、アタリの前に細部まで描き込んでいた
            st["rough_detail"] = rough_medium([line for line in rough_list if line.get("what") in ROUGH_DETAIL_ONLY])
            composition = [line for line in rough_list if line.get("what") not in ROUGH_DETAIL_ONLY]
            if composition:
                rough_list = composition
            else:
                st["rough_detail"] = []
            if rough_list:
                phase_note("鉛筆で描く")
                say(f"構図ラフを描いています（鉛筆で {len(rough_list)} 本）")
                rough_list = rough_medium(rough_list)
                rough_pic = pencil_picture(rough_list, raw.size)
                if rough_pic is not None and rough_pic.size != (w, h):
                    rough_pic = rough_pic.resize((w, h))
            rough_rec.update({"strokes": len(rough_list), "detail_strokes": len(st.get("rough_detail") or ()), "frame": "outline", "unread": [],
                              "source": rough_info["source"], "drawn_parts": rough_info["drawn"], "not_drawn": rough_info["unread"],
                              "covered": rough_info.get("covered"), "pencil": rough_pic is not None})
        if not scene:
            if rough_pic is None or rough_pic.convert("L").getextrema()[0] == 255:
                from atelier.ai import scene_strokes

                paths, _, ground_count = scene_strokes.composition(raw)
                rough_list = rough_medium(scene_strokes.pencil(raw, paths, ground_count))
                rough_pic = pencil_picture(rough_list, raw.size)
                if rough_pic is None or rough_pic.convert("L").getextrema()[0] == 255:
                    raise RuntimeError("構図ラフを鉛筆で描ける構図が読み取れませんでした")
                rough_pic = rough_pic.resize((w, h))
                rough_rec.update(strokes=len(rough_list), frame="mass", source="color_regions", pencil=True,
                                 drawn_parts=list(dict.fromkeys(line["what"] for line in rough_list)))
            # 止められたときに窓へ渡す「止めた所までの絵」は、この描いた絵にする（前の版は、描き重ねの前に抜いた絵を置いていた）
            try:
                under = keep / "stop-under-rough.png"
                rough_pic.save(under)
                stop_under[0] = str(under)
                progress("drawing")
            except OSError:
                pass
        t_end = time.perf_counter()
        checks_after_drawing = 0.0
        if not scene:
            before_failures = len(checks.failures)   # 測る間に読めなかった検品だけを、このラフ画の「読めなかった」にする（線作りの分は入れない）
            out, rows = measure_rough(rough_pic)
            checks_after_drawing = time.perf_counter() - t_end
            st["thumb"], st["seed_pick"] = shape_rough(rough_list, out), s
            rough_pic = out
            rough_rec.update(drawn=True, adopted=True)
            if not only_draw and not prefer_quality:
                tell_base(raw)
        seconds = {"base": round(t_checks - t_base, 1), "checks": round(t_frame - t_checks + checks_after_drawing, 1),
                   "frame": round(t_strokes - t_frame, 1), "strokes": round(t_end - t_strokes, 1)}
        got_d = {"image": out, "words": words, "numbers": {"thumbs": rows, "picked": s, "brush": rough_brush, "rough_seconds": seconds,
                                                           "rough": rough_rec}}
        if rough_pic is not None:
            got_d.update({"display": rough_pic, "shown": rough_pic, "strokes": rough_list})
        return got_d

    ROUGH_PENCIL_ONLY = ("当たり", "探り", "細部", "背景", "調子")   # ラフ画のレイヤーにだけ置くスケッチの線（rough_strokes.pencil_plan）

    def shape_rough(strokes, shown):
        """あとの工程（アタリの下描き・線画の下敷き）へ渡す構図ラフの絵。中心の線などの目安の線（stroke_shapes.is_guide）は
        構図ラフのレイヤーの中にだけ置き、ここでは描かない。描けなければ見せた絵のまま"""
        from atelier.ai import stroke_shapes
        # スケッチの当たり・探りの重ね線・細部・背景の物・調子の斜線もここでは描かない。アタリの下描きと線画の下敷きに要るのは形の線（輪郭）で、
        # 斜線の面を線と取り違えさせない。渡すと、アタリの直しで引き直した線が直した下描きに付いて動かなくなった
        body = [line for line in stroke_shapes.shape_only(strokes) if line.get("what") not in ROUGH_PENCIL_ONLY]
        if not body or len(body) == len(strokes or ()):
            return shown
        pic = pencil_picture(body, shown.size)
        return shown if pic is None or pic.convert("L").getextrema()[0] == 255 else pic

    def mend_atari_guide():
        """Repair a measured gap before its outlines and colors are traced."""
        from atelier.person import hand_tools

        base = st.get("base") or {}
        raw = base.get("image")
        if raw is None or base.get("kind") != "person":
            return 0
        tags = st.get("base_tags")
        cached = memo.get("base_parts")
        report = (cached[3] if cached is not None and cached[0] is raw
                  and cached[1] == st["prompt"] and cached[3] is not None else hands_of(raw, tags))

        def admit(before, candidate):
            kept, rejected, _ = pd.admit(before, candidate, ref=before)
            return kept is candidate and not rejected

        repaired, checked, count = hand_tools.repair_guide_ghosts(
            raw, report, lambda img: hands_of(img, tags), admit)
        if count:
            # Keep the original quality baseline and single generated source.
            # The corrected working guide supplies both ink and base colors.
            st["base"] = {**base, "image": repaired}
            request = checks.request(repaired, st["prompt"])
            memo["base_parts"] = (repaired, st["prompt"], request, checked)
            say(f"アタリの基準で指の間の薄い跡を {count} か所補修し、同じ手を検品しました")
        return count

    ATARI_MISSING = "アタリ／色鉛筆の線"   # 色鉛筆のアタリの線を作れなかった回の、残った崩れの項目（#402）

    def measure_atari(raw):
        """元の絵 raw から測ったアタリの線と内訳。作れなければ ([], None)。拡散の模型は使わない"""
        from atelier.ai import atari_strokes
        frame = stroke_frame(raw)
        if frame is None:
            return [], None
        try:
            # 部位分けはラフ画と同じ物（同じ土台なので part_labels が覚えた結果を使い回し、模型は呼び直さない）。
            # 体の点が無い回は、部位の塊から測った骨組みを引く（渡さないと主役の箱だけになった）
            people = draws_people(raw)
            return atari_strokes.strokes(raw, frame, labels=pt.parts(raw), person=people,
                                         **({"hands": finger_bones(raw)} if people else {}))
        except Exception as e:   # noqa: BLE001  線が作れなくても、アタリの工程は下描きで続ける。訳は残す
            say(f"アタリの線を作れませんでした（{type(e).__name__}: {e}）")
            return [], None

    def atari_told(lines, rec):
        # 並べるのは、絵の中に在るのに測れなかった物だけ（絵に無い物は引く物にも数えない。atari_strokes の冒頭）
        return (f"アタリを色鉛筆で引いています（{len(lines)} 本: {'・'.join(rec['drawn'][:8])}"
                + (f"。在るのに測れなかった物: {'・'.join(rec['unread'])}" if rec["unread"] else "") + "）")

    def follow_atari(first=False, show=True):
        """画面のアタリの線を、今の元の絵に合わせる。返すのは (線, 内訳, 直し)。
        直しは {"gone": 消えた線, "new": 新しく引く線} で、線が変わらなければ None。
        元の絵が前に測った時と同じなら、測り直さず線を 1 本も変えない。直した所があれば、そこに掛かって形の変わった線だけを替える
        （atari_follow.merge）。渡す絵には go_on の印を付け、窓は筆が引き終わるのを待たせずに返すので、裏の直しは筆の間も進む。
        止めて続けた回は、控えた絵（painter.ready）で直しをたどり直す間は線を動かさない（止める前の線が、一度前の形へ戻って見える）"""
        from atelier.ai import atari_follow
        raw = (st.get("base") or {}).get("image")
        if raw is None or (atari_live.get("lines") and painter.ready and show and not first):
            return atari_live.get("lines") or [], atari_live.get("rec"), None
        was, lines, rec, mend = atari_live.get("raw"), atari_live.get("lines") or [], atari_live.get("rec"), None
        going_on = first and bool(lines) and bool(painter.ready)
        if not lines or not going_on and (was.size != raw.size or was.tobytes() != raw.tobytes()):
            known = memo.get("base_parts")
            if (st["base"].get("kind") == "person") and (known is None or known[0] is not raw):
                # 手・足の枠と頼んだ物を先に読む（読む前に測ると、骨組みの目印に手の枠が入らず、直しの無い絵でも後で線がずれる）
                memo["base_parts"] = (raw, st["prompt"], checks.request(raw, st["prompt"]), hands_of(raw, st.get("base_tags")))
            now, now_rec = measure_atari(raw)
            if not now:
                return lines, rec, None   # 測り直せない回は、前の線のまま進む
            if lines:
                now, gone, fresh = atari_follow.merge(lines, now, atari_follow.changed(was, raw))
                mend = {"gone": gone, "new": fresh} if gone or fresh else None
                now_rec = {**now_rec, "count": len(now), "drawn": list(dict.fromkeys(line["what"] for line in now))}
            lines, rec = now, now_rec
            atari_live.update(raw=raw, lines=lines, rec=rec)
        if not show or not (first or mend):
            return lines, rec, mend
        guides = pencil_picture(lines, raw.size)
        if guides is not None:
            say(atari_told(lines, rec) if first else f"アタリの線を、直した所だけ引き直しています（{max(len(mend['gone']), len(mend['new']))} 本）")
            size = (st.get("thumb") or raw).size
            if guides.size != size:
                guides = guides.resize(size)
            st["layers"] = {**st["layers"], "アタリ": guides}
            keep_atari_strokes(guides, lines)
            show_phase(guides, names.index("アタリ"), layer="アタリ", strokes=lines, pending_save=True, go_on=True, line_mend=mend)
        return lines, rec, mend

    def d_atari(v):
        # アタリは構図の調整と下描きを 1 つの工程にする。ラフ画（線のラフ）を土台に、体の形・顔と手と足・服と髪と持ち物の
        # 下描きを描き重ねる。線の工程なので色は付けない。返す前に st["image"] を描く前の土台に戻す（描く工程の前後比較が働くように）
        words = []
        if st.get("base") is None:   # 土台（80 点の一発の絵）は、描く作業の始まりであるアタリの頭で描く。描き直しで土台が無くなっていたら、ここで描き直す
            words += paint_base()
        base = st["image"]
        s = st.get("seed_pick", st["seed"])
        if _explicit_scene(st["prompt"]):
            return draw_scene_atari(base, words)
        tool_atari = prefer_quality
        retry = st.pop("atari_retry", False) and base is not None
        hand_repairs = mend_atari_guide() if tool_atari and not only_draw and not retry else 0
        base_repairs = 0
        if tool_atari and not only_draw and not retry:
            # 今の元の絵から測った線を先に画面へ渡し、筆が引いている間に、裏で元の絵を直す。直した所の線は follow_atari が引き直す。
            # 前は裏の直しが全部済むまで 1 本も引かず、手 1 か所と顔で画面の筆が 2 時間近く止まった（B-563）
            follow_atari(first=True)
            for settle in SETTLES:
                base_repairs += settle()
        got = st.get("thumb")   # 一時停止をまたいでも、選んだ構図から描き重ねる。
        if retry:
            say("今のアタリを土台に描き直します")
            img = base
        elif got is not None:   # 同じ種・同じ大きさ・同じ工程の数で描いたラフ画があれば、それがそのままアタリ（描き直さない）
            say(f"構図ラフ（種 {s}）の構図に合わせてアタリを引きます")
            img = got
        elif tool_atari:
            img = base
        else:
            tell(rough_prompt())
            words.append(rough_prompt())
            img = painter.paint(rough_prompt(), s, on_step=on_step, size=(w, h))   # アタリも模型の拡散の途中の絵は窓へ渡さない（描けた線は show_phase で渡す）
        if tool_atari and (img is None or img.convert("L").getextrema()[0] == 255):
            raise RuntimeError("アタリを引くための構図ラフがありません")
        # アタリのガイドは、土台の絵（完成形）そのものから起こす。土台と別の絵を描くと最初から
        # 構図がずれ、候補を何枚選んでも共通のずれは直せない（利用者の指摘）。部位ごとに色分けした
        # ガイドをアタリのレイヤーとして残し、工程の絵では下描きの下に敷いて見せ、候補選びでは
        # 土台との構図の一致を物差しにする。ガイドの色を下描きの絵そのものに混ぜない: 混ぜると
        # 色の画素が線画の線・ゴミの出どころ・離れた物の数えに伝わり、絵を壊す（線のレイヤーと
        # 表示用の合成を分ける、この工程の既存の分離と同じ）
        # アタリの色鉛筆の線は、土台の体の点から作った骨組みの線と、土台を測ったパースの線（F97）。部位の輪郭の色分けの絵
        # （derived_atari の絵）はレイヤーに出さず、内訳（部位分けの道と部位）だけを記録に残す
        guides, ginfo, persp, atari_list, atari_rec, atari_mend = None, None, None, [], None, None
        base_img = (st.get("base") or {}).get("image")
        if base_img is not None:
            try:
                ginfo = ag.atari_info(base_img)   # 内訳だけ（部位の輪郭の色分けの絵はレイヤーに出さないので描かない）
            except Exception:   # noqa: BLE001  部位分けが取れなくても、アタリの工程は土台とラフで続ける
                ginfo = None
            drawn_first = tool_atari and not only_draw and not retry and bool(atari_live.get("lines"))
            atari_list, atari_rec, atari_mend = follow_atari(show=False) if drawn_first else (*measure_atari(base_img), None)
            memo["atari_parts"] = bool(atari_rec and (atari_rec.get("skeleton") or {}).get("source") == "parts")   # 土台で部位の骨組みを引いたか（直しのあとの引き直しで見る）
            if atari_list:
                persp = atari_rec["perspective"]
                if not drawn_first:
                    say(atari_told(atari_list, atari_rec))
                guides = pencil_picture(atari_list, base_img.size)
                if guides is not None:
                    if guides.size != img.size:
                        guides = guides.resize(img.size)
                    st["layers"]["アタリ"] = guides
                    keep_atari_strokes(guides, atari_list)
                    if drawn_first or "アタリ" not in shown_layers:   # 先に渡した線と同じ画素なら show_phase が渡さない
                        show_phase(guides, 2, layer="アタリ", strokes=atari_list, pending_save=True, line_mend=atari_mend)
        st["atari_mended"] = retry and st.get("atari_mended", False)
        if not retry:
            st.pop("removed", None)   # 描き直したアタリには、前のアタリで消した物の囲みは当てはまらない
        if tool_atari:
            # アタリは測って計算した線だけを足すので、測れる物が無い絵（人物でなく、足元も地平線も消失点も測れない）では線が無い。
            # 当て推量の線で埋めず、止めもせず、ラフ画のまま次へ進む（前は主役の輪郭を必ず引いていたので、ここで止めていた）
            if guides is None or guides.convert("L").getextrema()[0] == 255:
                # 線が作れない回（測れる物が無い・線を作る処理の例外）は、アタリの工程を済んだことにしない（#402）。
                # ラフ画やほかのレイヤーで埋めず、アタリのレイヤーは空のまま残った崩れとして数え、完成にしない。
                # 最終検品がアタリのレイヤーだけを描き直し（mend_layer）、色鉛筆の線が作れたときだけレイヤーに載せる
                say("アタリの色鉛筆の線を作れませんでした。アタリの工程は未完了として数え、構図ラフのまま次へ進みます")
                remaining[ATARI_MISSING] = ["アタリ: 色鉛筆のアタリの線を作れなかった（アタリのレイヤーが空）"]
            else:
                remaining.pop(ATARI_MISSING, None)
            # 線画の下敷きへ渡すのは形の線だけ（中心線・軸・印・パースの線はアタリのレイヤーの中だけに置く）
            from atelier.ai import stroke_shapes
            shape_lines = stroke_shapes.shape_only(atari_list) if guides is not None else []
            shape_guides = pencil_picture(shape_lines, base_img.size) if shape_lines else None
            if shape_guides is not None and shape_guides.size != img.size:
                shape_guides = shape_guides.resize(img.size)
            if shape_guides is None and base_img is not None:
                # 形の線が無い回（アタリが頭の丸を引けなかった回）も、下描きはラフから作り直した新しい絵にする。ラフの絵そのものを
                # 下描きにすると、直しの回のアタリが前と同じ絵の検品の結果を使い回し、同じ崩れで直しの工程を足し続けた
                from PIL import Image as _Image
                shape_guides = _Image.new("L", img.size, 255)
            img = ag.corroborated_draft(img, shape_guides, base_img) if shape_guides is not None else img
        else:
            if guides is None:
                say("色鉛筆で引けるアタリを決められませんでした。画面には構図ラフを残します")
            d = draft_from(img, v)
            img = d["image"]
            words += d["words"]
            if st["prompt"] != prompt:
                w2 = d_wear(img, v)
                img = w2["image"]
                words += w2["words"]
        # 見せ方: アタリはラフの上に描く物。ラフを薄く下に敷いた合成を表示に使うと、
        # 筆の見せ方でラフの線が消えず、新しい線だけが足されていく。敷かないと、
        # ずれた線が二重に見えてチラつき、後から元の線を消す汚い見え方になる
        # 保存するアタリの工程の絵は、色鉛筆のストロークを筆の部品で描いた絵そのもの（F97。下描きに線を重ねた合成にしない）。
        # 色鉛筆の線が作れなかった回だけ、前と同じく下描きにラフを薄く敷いた合成を保存する
        display = None
        rough = st["layers"].get("ラフ")
        if guides is not None and guides.size == img.size:
            display = guides
        elif rough is not None and rough.size == img.size:
            display = pt.underlay(img, rough)
        numbers = {"brush": rough_brush}
        if hand_repairs:
            numbers["guide_hand_repairs"] = hand_repairs
        if base_repairs:
            numbers["base_repairs"] = base_repairs
        if ginfo is not None:
            numbers["atari"] = {"source": ginfo["source"], "elements": sorted(ginfo["elements"]),
                                **({"unread": ginfo["unread"]} if ginfo.get("unread") else {})}
            if persp is not None:
                numbers["atari"]["perspective"] = persp   # 引いたパースの線と、測れずに引かなかった線の訳
        if atari_rec is not None:
            numbers.setdefault("atari", {})["strokes"] = {"count": atari_rec["count"], "drawn": atari_rec["drawn"],
                                                          "unread": atari_rec["unread"], "assumed": atari_rec["assumed"],
                                                          "frame": (stroke_frame(base_img) or {}).get("kind"),
                                                          "pencil": guides is not None}   # 見せる絵が色鉛筆のストロークの絵か
        # 鉛筆の下描き（img）は次の線画の土台。アタリのレイヤーには、色鉛筆の線（lines）とそのストロークを別に渡す
        # 出口の門の比べる相手（gate_ref）は土台にする。下描きは土台の内容を描いた絵で、入り口の
        # ラフ（疎なストローク）と比べると、土台にもともとある印や形まで「増えた汚れ」に数えて
        # 下描きを採らなくなる。ただし門が採らないときの戻り先は入り口の絵（ラフ）のままにする
        # （gate_base に土台を渡すと、門に落ちた回に土台そのものが工程の絵になってしまう）
        return {"image": img, "display": display, "words": words, "numbers": numbers, "lines": guides,
                "gate": not tool_atari,
                **({"gate_ref": base_img} if base_img is not None else {}),
                **({"strokes": atari_list} if guides is not None else {})}

    def still_forms(raw):
        if not prefer_quality:
            return None
        from atelier.ai import scene_still_forms

        if not scene_still_forms.supports(st["prompt"]) or min(raw.size) < 192:
            return None
        saved = memo.get("still_forms")
        if saved is None or saved[0] is not raw:
            result = scene_still_forms.composition(raw, st["prompt"])
            if result is None:
                raise RuntimeError("構図ラフ: 参照からマグの縁・取っ手・リンゴを区別できないため止めました")
            memo["still_forms"] = (raw, result)
            return result
        return saved[1]

    def draw_scene_atari(rough, words):
        from atelier.ai import scene_strokes

        raw = st["base"]["image"]
        layout = saved_scene_plan("scene_layout", raw)
        precise = still_forms(raw)
        paths, masses, ground_count = (precise[:3] if precise else
            layout if layout is not None else scene_strokes.composition(raw))
        strokes, horizon = scene_strokes.guides(raw, paths, masses, ground_count)
        guides = pencil_picture(strokes, raw.size) if strokes else None
        if guides is None or rough.convert("L").getextrema()[0] == 255 or guides.convert("L").getextrema()[0] == 255:
            raise RuntimeError("構図ラフを受けてアタリを引けませんでした")
        if guides.size != rough.size:
            guides = guides.resize(rough.size)
        st["layers"]["アタリ"] = guides
        keep_atari_strokes(guides, strokes)
        # The pen traces the checked contours. Center ticks and horizon marks
        # stay on the colored-pencil layer.
        contours = [line for line in strokes if line["what"] == "面の境のアタリ"]
        tracing = pencil_picture(contours, raw.size) if contours else None
        if tracing is None:
            raise RuntimeError("線画に渡せるアタリの輪郭がありません")
        draft = pt.underlay(rough, tracing.convert("L").convert("RGB"), strength=0.72)
        if "アタリ" not in shown_layers:
            show_phase(guides, 2, layer="アタリ", strokes=strokes, pending_save=True)
        st["atari_mended"] = False
        st.pop("removed", None)
        names_drawn = list(dict.fromkeys(line["what"] for line in strokes))
        numbers = {"brush": "color_pencil", "atari": {
            "perspective": {"horizon": horizon},
            "strokes": {"count": len(strokes), "drawn": names_drawn, "frame": "scene", "pencil": True}}}
        return {"image": draft, "display": guides, "lines": guides, "strokes": strokes,
                "words": words, "numbers": numbers, "gate": False}

    def draft_from(img, v):
        words, note = [], ""
        s = st["seed"] + v * 1000
        base = img
        # 色合わせ（keep_tone）と汚れの門（admit）の比べる相手は、色の絵である土台にする。
        # 下描きは土台の構図を色で描く絵で、線のラフ（白い紙に鉛筆の線）に色を合わせると、絵全体が
        # 褪せて主役と物の境が読めなくなり、アタリの検品が人数や頼んだ物を見落とす。また汚れを
        # 疎なラフと比べると、土台にもともとある印（雪の点・模様）まで「増えた汚れ」に数えて
        # 下描きを採らなくなる（どちらも、ラフ画の成果がストロークの絵になってから起きた）。
        # 土台が無い・大きさが違うときは、今までどおり入り口の絵に合わせる
        tone_ref = (st.get("base") or {}).get("image")
        if tone_ref is None or tone_ref.size != img.size:
            tone_ref = base

        def tone_draft(raw):
            """下描きの色合わせ。守り（pt.guard）が直しきれないときは、比べた相手の絵そのものを
            返す作りで、相手が土台だと土台そのものが下描きになってしまう（土台は工程の絵に
            ならない決まり）。その回は描き重ねた絵のまま進める（汚れは続く門が土台と比べて見る）"""
            if raw is None:
                return raw
            mark = len(tones)
            out = keep_tone(raw, tone_ref, "下描き")
            if tone_ref is not base and len(tones) > mark and tones[-1].get("kept_ref"):
                say("下描き: 色合わせで直しきれなかったので、描き重ねた絵のまま進みます")
                return raw
            return out
        # ラフ画の描き重ねを守りが採らなかった回は、今の絵がその抜いたラフで、言葉・種・速さも同じなら同じ計算になる。
        # 同じ結果（採らない）になるので模型を呼ばず、抜いたラフのまま候補選びへ進む
        same = st.get("rough_rejected")
        repeat = same is not None and base is st.get("thumb") and same == (s, rough_prompt(), _painter_steps())
        if repeat and (can_refine or can_line):
            say("構図ラフで採らなかった描き重ねと同じになるので、もう一度は描かずに、抜いたラフから下描きを選びます")
        if can_refine:   # 描き重ね（絵から絵）を先にする。線に沿って白紙から描き直すと、霞み・枠・色褪せと服の変わりが出た
            if not repeat:
                say("アタリの絵に描き重ねて、顔・手・足を描き込んでいます")
                tell(rough_prompt())
                words.append(rough_prompt())
                img = admit(base, tone_draft(painter.refine(rough_prompt(), s, img, strength=REFINE, on_step=on_step)), "下描き", ref=tone_ref)   # アタリの拡散の途中の絵は窓へ渡さない（描けた線は show_phase で渡す）
            if v == 0 and img is not None:
                # 最初のアタリは、複数枚描いて一番良い物を採る。枚数を惜しむ話ではない:
                # 裏で何枚描いても良いから、一番崩れの少ないアタリで工程を終わらせる
                # （悪いアタリを検品と直しで何度もいじるより速く、見栄えも良い。利用者の指示）
                # 候補の順位付けはふるい（full=False）で測る。検品一式は一番重い体の検品
                # （部位分け・人数の模型）まで入っていて、候補 4 枚に全部回すと、それだけで
                # アタリの大半を食う。ラフの順位付けはアタリの物差し（頼んだ物・手足顔・ゴミ）
                # で足り、採った 1 枚は直後の工程の確かめ（m_atari）が一式で測る
                first = measure_base(img, full=False)
                if first is not None:
                    # 崩れの重さが同じなら、土台（完成形）と構図が合っている方を採る。重さだけでは
                    # 全候補に共通する構図のずれを見分けられない（アタリは土台から起こすのが決まり）
                    base_img = (st.get("base") or {}).get("image")
                    base_mask = None
                    if base_img is not None:
                        try:
                            base_mask = pt.subject_mask(base_img)   # 土台の主役マスクは候補の数だけ作り直さず、1 回だけ作って使い回す
                        except Exception:   # noqa: BLE001  形が読めなければ、重なりはその都度測る（align が従来どおり測る）
                            base_mask = None

                    def align(cand):
                        if base_img is None or cand is None:
                            return 0.0
                        try:
                            return ag.mask_overlap(cand, base_img, base_mask)
                        except Exception:   # noqa: BLE001  形が読めなければ、重さだけで選ぶ
                            return 0.0

                    best, best_sev, best_al, drawn = img, first["severity"], align(img), 1
                    for extra in (500, 501, 502):   # 合わせて最大 4 枚。崩れの無い物が描けたら、そこで止める
                        if best_sev <= 0:
                            break
                        alt = admit(base, tone_draft(painter.refine(rough_prompt(), s + extra, base, strength=REFINE, on_step=on_step)), "下描き", ref=tone_ref)
                        drawn += 1
                        if alt is None or alt.size != img.size:
                            continue
                        got = measure_base(alt, full=False)
                        if got is not None and (got["severity"] < best_sev
                                                or (got["severity"] == best_sev and align(alt) > best_al)):
                            best, best_sev, best_al = alt, got["severity"], align(alt)
                    if drawn > 1:
                        say(f"アタリを {drawn} 枚描いて、一番崩れの少ない物を選びました（崩れの重さ {best_sev}）")
                        img = best
        elif can_line:
            if not repeat:
                say("アタリの線に沿って、顔・手・足を描き込んでいます")
                tell(rough_prompt())
                words.append(rough_prompt())
                img = admit(base, tone_draft(painter.paint(rough_prompt(), s, on_step=on_step, base=img, strength=LINE_STRENGTH, size=(w, h))), "下描き", ref=tone_ref)
        else:
            note = "この模型は描き重ねられないので、アタリの絵のまま顔・手・足を確かめます"
        return {"image": img, "words": words, "note": note}

    def d_wear(img, v):
        """アタリの中で呼ぶ。利用者が言葉を足したときだけ、足した言葉を服・髪・持ち物の所だけに描く"""
        words = []
        if not can_fix:
            return {"image": img, "words": words, "note": "この模型は囲みの中だけを直せないので、足した言葉を描けません"}
        req = checks.request(img, st["prompt"])
        missing = list(req.get("missing", [])) if req.get("readable") else []
        words2 = emphasize(rough_prompt(), missing) if missing else rough_prompt()
        say("足した言葉を、服・髪・持ち物の所だけに描き足しています")
        tell(words2)
        words.append(words2)
        protect = [b for b in [pt.face_box(st.get("points") or {})] if b]
        mask, by_parts = pt.wear_mask(img, protect)
        for turn, strength in enumerate((REPAINT, *(x for x in MEND if x > REPAINT))[:len(FIXES)]):   # つながらなければ、種と強さを替える
            tried = redraw_joined(words2, st["seed"] + 131 + v * 1000 + 17 * turn, img, mask, strength, None, "足した言葉の描き足し", clean=False,
                                  tone=lambda out: keep_tone(out, img, "服・髪・持ち物", mask))
            if tried is not None:
                break
        tried = img if tried is None else admit(img, tried, "服・髪・持ち物")
        return {"image": tried, "words": words, "numbers": {"by_parts": by_parts}}

    def clean_lines(img, kind="gpen", base=None):
        """清書の実務: ゴミを塊そのものだけ消す。線の強弱は Gペンの画材（kind）のときだけ付ける
        （入り抜きと強弱は Gペンの線の質そのもの。鉛筆など他の画材の指定があるときは、
        その画材の線の質感のままにして強弱付けをしない）。
        base（土台・ラフ）を渡すと、出どころの規則で土台に最初からあった印
        （星・汗マーク・模様）は消さない。消すのは土台になかった新しい塊だけ。
        返すのは (絵, 太らせた画素の数, 消す前のゴミの数。読めなければ None)"""
        enough = kind == "gpen" and pt.outline_strong(img)
        # 線の強弱は、外の輪郭の強弱が足りないときだけ足す。足りている線に掛けると、奇麗な線を太らせて縁を荒らした
        # （本物の線画で、縁の硬さ 0.365 → 0.463、太さ 3.18 → 4.97。docs/knowledge/line-keep.md）
        out, hit = pt.weight_lines(img) if kind == "gpen" and not enough else (img, 0)
        if out is not img:
            # 線の強弱で汚れが増える絵（線が太って潰れる、縁が荒れる）には掛けない
            out = admit(img, out, "清書（線の強弱）")
            hit = hit if out is not img else 0
        d = pt.dust(out, base=base)
        cleaned = out
        if d.get("readable") and d["count"]:
            mask = pt.dust_mask(out, base=base)
            if mask is not None and mask.getextrema()[1] != 0:
                cleaned = admit(out, pt.erase_fill(out, mask), "清書（ゴミ消し）")
        return cleaned, hit, (d.get("count") if d.get("readable") else None)

    def gpen_pass(v, where, start):
        """G ペンの描き重ね（弱い強さで線をなぞり直す）と清書（clean_lines）。清書の工程と、線画の頼みの線の仕上げが使う。
        線が薄くなる描き重ねは採らず、元の線のまま清書だけする。返すのは (絵, 言葉, 太らせた画素の数, ゴミの数)"""
        img = st["image"]
        entry_img = img   # 出どころの基準（この工程に入ったときの絵）
        words = []
        clean_phase = where == "清書"
        raw = None
        if can_refine:
            say(start)
            tell(gpen_prompt())
            words.append(gpen_prompt())
            raw = keep_tone(painter.refine(gpen_prompt(), st["seed"] + v * 1000, img, strength=SHINE, on_step=on_step), img, where)
        elif can_line and clean_phase:
            # 描き重ね（refine）の無い模型でも、線に沿って描ける模型なら G ペンでなぞり直す（線画の工程の can_line と同じ道）。
            # 前はここで何も描かず、清書の工程の絵が線画の絵と 1 画素も違わなかった。線画だけの頼みの線の仕上げは前のまま
            say(start)
            tell(gpen_prompt())
            words.append(gpen_prompt())
            raw = keep_tone(painter.paint(gpen_prompt(), st["seed"] + v * 1000, on_step=on_step, base=img, strength=SHINE,
                                          size=(w, h)), img, where)
        if raw is not None:
            ink_before, ink_after = pt.ink_share(img), pt.ink_share(raw)
            if ink_before > 0 and ink_after < ink_before * LINE_INK_KEEP:
                gate_log.append({"where": where, "why": [f"濃い線 {ink_before:.1%} → {ink_after:.1%}"]})
                if clean_phase:
                    # 清書は 1 つの工程として見える（利用者の設計）。なぞり直した線を捨てず、線画の工程と同じく土台の線の暗さを戻す。
                    # 門の外: 線画の工程の線の暗さの戻し（over_lines）と同じく、v0.1.67 のまま採る（B-145）
                    say(f"{where}: G ペンで描き直すと線が薄くなるので（濃い線 {ink_before:.1%} → {ink_after:.1%}）、線画の線の暗さを戻します")
                    img = pt.over_lines(raw, img)   # 門の外（理由は 2 行上。B-145）
                else:
                    say(f"{where}: G ペンの描き重ねで線が薄くなるので（濃い線 {ink_before:.1%} → {ink_after:.1%}）、元の線のまま清書だけします")
            else:
                # 門の外: G ペンの線は線画の細いペンより太く、縁が締まるのが正しい。汚れの門は「線の太り」「縁のギザギザ」で
                # G ペンの線を毎回捨て、清書が線画と同じ絵のままになった（B-145）。v0.1.67 と同じく、線が薄くならない限り採る。
                # 線が消える出力は工程の出口の線の守り（line_guard）が採らない。ゴミは続く clean_lines が消す
                img = raw
            if clean_phase and clean_brush in ("pen", "gpen"):
                img = pt.ink_levels(img)   # 門の外: 線画の工程と同じく、G ペンの線も色の無い黒い線にそろえる（B-145 の線画と同じ扱い）
        say("清書しています（線の強弱を付け、ゴミを消す）")
        # 出どころの基準は、この工程に入ったときの絵（なぞる前の絵）。前はラフのレイヤーを基準にしていたが、
        # ラフ画がストロークで描いた絵になってから、土台の小さい印（雪の点・汗・細い線）はラフに写らない。
        # ラフを基準にすると、下描きと線画まで残った印を、清書が「なぞる途中で出た新しいゴミ」として
        # 消してしまう。清書が消すのは、この工程のなぞりで出た点だけにする（場面の絵と同じ基準）
        base = entry_img
        cleaned, hit, dust_count = clean_lines(img, clean_brush, base=base)
        return cleaned, words, hit, dust_count

    def cleanup_ink_source():
        # The last preview/current canvas can be a guide or a composite when
        # restoring a checkpoint. Only the line phase owns cleanup input.
        layers = st["layers"]
        line = layers.get("線画")
        if line is None:
            raise RuntimeError("清書に使う線画がありません。線画の工程からやり直してください")
        drafted = (entry.get(names.index("線画")) or {}).get("image") if "線画" in names else None
        for draft in (layers.get("ラフ"), layers.get("アタリ"), drafted):
            if (draft is not None and line.size == draft.size and line.mode == draft.mode
                    and line.tobytes() == draft.tobytes()):
                raise RuntimeError("清書に使う線画がラフまたはアタリと同じです。線画の工程からやり直してください")
        return line

    def guide_pictures():
        """構図ラフとアタリの絵（目安の線）。線画・清書のなぞる元に入れてはいけない物の一覧（ink_source.check に渡す）。
        描き込みラフも入れる（前の版では 1 枚のラフ画の中にあった細部と明暗の鉛筆の線。同じく目安の線として見る）。
        線画の入り口の下描きは入れない（線画から描き始める回は、入り口の絵が元絵そのものになり、元絵を目安の線と取り違える）"""
        layers = st.get("layers") or {}
        raw = (st.get("base") or {}).get("image")
        return [g for g in (layers.get("ラフ"), layers.get("アタリ"), layers.get("描き込みラフ"), st.get("rough_paper"), st.get("thumb"))
                if g is not None and g is not raw]

    def ink_reference():
        """線画がなぞる元絵（土台）。アタリで地平線を回して直した回は、元絵を同じ角度に回す（構図ラフ・アタリの絵はなぞらない）"""
        raw = st["base"]["image"]
        angle = st.get("horizon_rotation")
        if angle:
            raw = raw.rotate(angle, resample=Image.BICUBIC, fillcolor=pt.paper_color(raw))
        return raw

    def ink_guard(source, what, *, reference=None, allowed=None):
        """なぞる元（source）に構図ラフ・アタリの線が入っていれば例外（ink_source.GuideInkLeak）。元絵そのものか線画のレイヤーだけを通す"""
        from atelier.ai import ink_source
        if reference is None and allowed is None:
            reference = (st.get("base") or {}).get("image")
        return ink_source.check(source, guides=guide_pictures(), what=what, reference=reference, allowed=allowed)

    def join_allowed(i, img):
        """線の途切れの直し（join_lines）が線を引いてよい所。Pro の清書（線の仕上げ）は線画の線の近く、線画は元絵の線の近くだけ。
        元絵にも線画にも無い線を清書に足さない（清書は線画をなぞる工程）。Pro でなければ今までどおり制限しない"""
        if not prefer_quality:
            return None
        import numpy
        from PIL import Image as _Image
        from scipy.ndimage import distance_transform_edt
        from atelier.ai import ink_source
        if names[i] == "線画":
            if not st.get("base"):
                return numpy.zeros((img.height, img.width), bool)
            src = ink_source.reference_lines(ink_reference())
        else:
            line = (st.get("layers") or {}).get("線画")
            if line is None:
                return numpy.zeros((img.height, img.width), bool)
            src = ink_source.ink(line)
        if src.shape != (img.height, img.width):
            src = numpy.asarray(_Image.fromarray(src).resize(img.size, _Image.Resampling.NEAREST))
        return distance_transform_edt(~src) <= ink_source.CLEAR if src.any() else src

    def line_layer_lines(line):
        """清書の元の線: 線画のレイヤーの墨（清書が線画にある線だけをなぞったかを数える物差し）"""
        from atelier.ai import ink_source
        return ink_source.ink(line)

    def scene_ink_paths(raw, size):
        """場面の線画の道と主の線の数: 元絵（raw）の線だけから測り、size の大きさにそろえる（構図ラフ・アタリは読まない）。
        前は構図ラフと同じ、256 画素に縮めた絵の大きな色の塊の境目（scene_strokes.composition。多くて 24 本）をなぞったので、
        家具の輪郭が数画素ずれて角が落ち、引き出し・枕・布のひだ・小物は 1 本も引かれなかった（B-543）。
        人物の線画と同じに、元の大きさの絵の線を 1 本ずつなぞる（trace_lines）"""
        from atelier.ai import scene_joins, scene_strokes, trace_lines
        precise = still_forms(raw)
        if precise:
            paths, major = precise[3], len(precise[0])
        else:
            saved = memo.get("scene_ink_paths")
            if saved is None or saved[0] is not raw:   # 線画と、清書の見張りの元の線で、同じ道を 2 回測らない
                paths, major = trace_lines.paths(raw, figure=False, scene=True)
                paths = paths + trace_lines.missed(raw, paths, scene=True)   # 道が落とした短い線（取っ手、小物の口）も線画で引き終える
                layout = saved_scene_plan("scene_layout", raw)
                structure = layout[0] if layout is not None else scene_strokes.composition(raw)[0]
                # かすんだ遠い山のような薄い境目は、大きな色の塊の境目に沿う所だけを足す（元の絵の画素の上でなぞる）
                faint = scene_strokes.faint_borders(raw, paths, scene_strokes.composition(raw, detail=True)[0])
                paths, major = faint + paths, len(faint) + major
                # 縁の弱い所で切れた角と輪郭を元の絵の縁に沿ってつなぐ（B-550）
                paths = scene_joins.join(raw, paths)
                if paths:
                    paths, major = scene_strokes.main_first(paths, major, structure, raw.size)
                else:   # 線の無いぼけた絵は、色の塊の境目だけが元の絵の形を伝える
                    paths, major = scene_strokes.composition(raw, detail=True)[0], len(structure)
                saved = memo["scene_ink_paths"] = (raw, paths, major)
            paths, major = saved[1:]
        if tuple(size) != raw.size:
            sx, sy = size[0] / raw.width, size[1] / raw.height
            paths = [[(x * sx, y * sy) for x, y in path] for path in paths]
        return paths, major

    def scene_lines(reference, paths, size):
        """場面の線画の元の線: 元絵の線（trace_lines）と、元絵から測った線画の道（paths）を size の大きさで合わせた物。
        paths はこの工程で元絵（reference）だけから測った道で、構図ラフ・アタリの絵は読んでいない"""
        import numpy
        from PIL import Image as _Image, ImageDraw as _Draw
        from atelier.ai import ink_source
        truth = ink_source.reference_lines(reference)
        if truth.shape != (size[1], size[0]):
            truth = numpy.asarray(_Image.fromarray(truth).resize(size, _Image.Resampling.NEAREST))
        sheet = _Image.new("L", size, 0)
        pen = _Draw.Draw(sheet)
        for path in paths:
            if len(path) >= 2:
                pen.line([(float(x), float(y)) for x, y, *_ in path], fill=255, width=1)
        return truth | (numpy.asarray(sheet) > 0)

    def cleanup_flaws(rejected, line, reference, contours=None):
        """検品で捨てた清書の線（rejected）の崩れの場所: 線画（line）にも元絵（reference）にも無い線（ゴミ・はみ出し）と、
        清書が落とした線画の線。崩れに掛かる線だけを消して引き直すのに使う（#419）。見つからなければ None。
        落とした線は、線画の影の斜線を足す前の線（contours）で数える（清書は影の斜線をなぞらないので、落としたと数えない）"""
        import numpy
        from PIL import Image as _Image
        from scipy.ndimage import binary_dilation, distance_transform_edt
        from atelier.ai import ink_source
        if rejected is None or line is None or rejected.size != line.size:
            return None
        got = ink_source.ink(rejected)
        src = ink_source.ink(line)
        outline = ink_source.ink(contours) if contours is not None and contours.size == line.size else src
        allowed = src | reference_lines_at(reference, rejected.size) if reference is not None else src
        near_allowed = distance_transform_edt(~allowed) <= ink_source.CLEAR if allowed.any() else allowed
        near_got = distance_transform_edt(~got) <= ink_source.CLEAR if got.any() else got
        flaw = (got & ~near_allowed) | (outline & ~near_got)
        if not flaw.any():
            return None
        flaw = binary_dilation(flaw, iterations=2)
        return _Image.fromarray(flaw.astype(numpy.uint8) * 255, "L")

    def on_flaw(stroke, flaw):
        """ストロークの道が崩れの場所（cleanup_flaws の絵）を通るか。点の間も 1 画素ずつ見る"""
        import math
        pts = [p[:2] for p in stroke.get("points") or ()]
        w, h = flaw.size
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] or pts):
            n = max(1, int(math.dist((x0, y0), (x1, y1))))
            for k in range(n + 1):
                x, y = round(x0 + (x1 - x0) * k / n), round(y0 + (y1 - y0) * k / n)
                if 0 <= x < w and 0 <= y < h and flaw.getpixel((x, y)):
                    return True
        return False

    def redo_cleanup(fresh, numbers):
        """清書へ戻った回の線: 捨てた清書の線のうち崩れに掛からない線はそのまま残し、崩れに掛かる線だけを消して、
        その所だけ引き直した線（fresh のうち崩れに掛かる物）を足す（鉛筆と消しゴムと同じ。#419）。
        前は戻ると全部の線を引き直し、崩れの無い線までなぞり直した。崩れの場所が分からない回は fresh をそのまま返す"""
        redo = st.get("cleanup_redo") or {}
        old, flaw = redo.get("strokes"), redo.get("flaw")
        if not old or flaw is None:
            return fresh
        kept = [s for s in old if not on_flaw(s, flaw)]
        added = [s for s in fresh if on_flaw(s, flaw)]
        numbers.update({"redo_kept": len(kept), "redo_erased": len(old) - len(kept), "redo_drawn": len(added)})
        say(f"清書: 崩れに掛かる線 {len(old) - len(kept)} 本だけを消して {len(added)} 本を引き直し、ほかの {len(kept)} 本はそのまま残します")
        return kept + added

    def retrace_ink(cleanup, ink_retry, traced=False):
        """清書は線画の線を 1 本残らず G ペンでなぞる。線画の道がそのまま残っていれば（traced: 線画を描いた道を採ったまま、
        直しで絵が変わっていない）、その道を 1 本ずつそのまま引く。線画の墨を測り直して短い線と長い線の近くを走る線を落とすと、
        顔の縁と髪の縁のように並んで走る線が清書から消えた（線画の墨をなぞった割合 0.889）。
        線画の道が無い・直しで絵が変わった回だけ、線画のインクから線を測り直す（古い道で直した所を戻さない）。
        検品で清書に戻ったときもなぞり直す"""
        return bool(ink_retry) or (cleanup and not traced and not st.get("ink_first"))

    def keep_weights(paths, ink):
        """なぞり直した線を、線画で主の輪郭（濃い線）だった物から先に並べ、その数を返す（ink の線の濃さで分ける）。
        線画のインクから測り直すと、どの線も線画の上に乗るので全部が主の輪郭になり、内側の細い線（形の補足）が無くなって
        清書の線の強弱が消えた。線画の細い線は薄い灰色で引いてあるので、線の真ん中の暗さで主か補足かを決め直す"""
        import numpy
        gray = numpy.asarray(ink.convert("L"))
        h_, w_ = gray.shape
        major, minor = [], []
        for path in paths:
            xs = numpy.clip(numpy.rint([x for x, _ in path]).astype(int), 0, w_ - 1)
            ys = numpy.clip(numpy.rint([y for _, y in path]).astype(int), 0, h_ - 1)
            (major if float(numpy.median(gray[ys, xs])) <= MAJOR_INK else minor).append(path)
        return major + minor, len(major)

    def mended_layout(draft, layout=None):
        """線画を引いたあとに一部だけ直した線画の、清書の道。直していない所は線画の道のまま、直した所だけを絵の墨からなぞる。
        前は手の囲み 1 つを直しただけでも絵の全部をなぞり直し、直していない顔の目・口・前髪の線が落ちた（B-518）。
        線画の道が無い・半分より多くが変わった絵は None（全部をなぞる）。
        layout は (道, 主の線の数, 引いたままの線画)。渡さなければ人物の線画の道"""
        layout = layout or st.get("figure_ink_layout")
        if layout is None or layout[2].size != draft.size:
            return None
        import numpy
        from PIL import Image as _Image
        from scipy.ndimage import binary_dilation
        from atelier.ai import figure_ink, ink_splice
        now, was = (numpy.asarray(im.convert("L")).astype(numpy.int16) for im in (draft, layout[2]))
        changed = numpy.abs(now - was) > MENDED_INK
        around = binary_dilation(changed, iterations=MENDED_AROUND)
        if around.mean() > 0.5:
            return None
        # 影の斜線は輪郭の線ではない。直していない所は、斜線を足す前の線からなぞる
        plain = (st.get("figure_ink_shadow") or {}).get("contours") or layout[2]
        hatch = binary_dilation(hatch_at(draft.size), iterations=2)   # 斜線のにじみまで外す（切れ端が点になって残る）
        taken = around & ~(hatch & ~binary_dilation(changed, iterations=1))
        source = _Image.composite(draft.convert("L"), plain.convert("L"), _Image.fromarray(taken)).convert("RGB")
        fresh, major = keep_weights(figure_ink.every_line(source), source)
        return ink_splice.splice(layout[0], layout[1], fresh, major, around)

    def missed_lines(reference, paths, size):
        """足す線: 元絵の人の線のうち、paths（size の大きさの道）から離れた所（trace_lines.missed）を size の大きさにした物
        （兜の格子、鍔、輪郭の切れ目のような短い線）"""
        from atelier.ai import trace_lines
        sx, sy = reference.width / size[0], reference.height / size[1]
        found = trace_lines.missed(reference, [[(p[0] * sx, p[1] * sy) for p in path] for path in paths])
        return [[(p[0] / sx, p[1] / sy) for p in path] for path in found]

    def reference_lines_at(reference, size):
        """元絵の線（ink_source.reference_lines）を size の大きさにそろえた物"""
        import numpy
        from PIL import Image as _Image
        from atelier.ai import ink_source
        truth = ink_source.reference_lines(reference)
        if truth.shape != (size[1], size[0]):
            truth = numpy.asarray(_Image.fromarray(truth).resize(tuple(size), _Image.Resampling.NEAREST))
        return truth

    def ink_shadow_marks(image):
        """線だけの線画 image に足す影・明暗のペンの斜線（ink_shadow.plan_any、「線で入れる影」）の並び。元絵の暗い面から測り、image の線を避ける。
        ペンの線画のときだけ描き、頼みが影を断ったとき（「影なし」「ハッチングなし」）は描かない（空を返す）。
        並びは面ごとに粗く置いてから間を埋める順（ink_shadow._core_out）のまま。近い線から引く順（human_order）に並べ直すと、隣の行へ
        1 本ずつ進むプリンターの動きに戻る"""
        from atelier.ai import ink_shadow
        raw = (st.get("base") or {}).get("image")
        if raw is None or pen_brush not in ("pen", "gpen") or ink_shadow.declined(f"{original_request or ''}, {st['prompt']}"):
            return []
        ref = raw.resize(image.size) if raw.size != image.size else raw
        return in_medium(ink_shadow.plan_any(ref, image, pt.parts(raw))) or []

    def lay_ink_shadow(i, row, last=False):
        """線の工程 i の締めに、影の斜線を 1 回だけ引く。引くのは、輪郭・目鼻・髪・服・背景の線を全部引き終え、形の検品と直しも
        済んだ絵の上。前は線と一緒に部位ごとに引き、全体の形が決まる前に影が入った（B-720）。斜線は今の絵の線（直した後の線）を避けて引き、
        先に引いた線の画素は変えない。窓へは斜線だけを新しく引く絵として渡す（印の added）。
        途中で止まっても斜線の覚え（st）は引き終えてから書くので、再開した回は抜けず、書いたあとの再開は 2 重に引かない。
        last は線画で終わる頼みの、線の仕上げの後（引いたかは呼ぶ側が工程の記録で見る）"""
        plain = st.get("image")
        if plain is None or (st.get("ink_shadow_hatch") is not None and not last):
            return   # 引き終えている（出口をやり直す回と、線と一緒に斜線を引いていた版の途中保存）
        stop()
        marks = ink_shadow_marks(plain)
        shaded = pencil_picture(marks, plain.size, over=plain) if marks else None
        if shaded is None:
            return
        say(f"「{names[i]}」: 線を全部引き終えたので、最後に影の斜線を {len(marks)} 本引きます")
        path = save_img(shaded, i, f"{names[i]}-影の斜線", strokes=marks, added=plain)

        def with_marks(img):
            return shaded if img.tobytes() == plain.tobytes() else pencil_picture(marks, img.size, over=img) or img

        # 足した斜線の画素を覚える。斜線は元絵の暗い面から測った線画の線で、清書の土台の見張り（ink_guard）が元の線に数える。
        # 数えないと、斜線が描き込みラフの調子の線と重なる所を「ラフ画・アタリにだけある線」と読み、風景の清書が止まった（B-417。
        # 256×320 の風景で 47 画素）
        from atelier.ai import ink_source
        hatch = ink_source.ink(shaded) & ~ink_source.ink(plain, shaded.size)
        st["ink_shadow_hatch"] = Image.fromarray(hatch.astype("uint8") * 255, "L")
        st["figure_ink_shadow"] = {"contours": plain, "line": shaded}   # 清書は斜線をなぞらず、斜線を足す前の線（contours）からなぞる
        # 引いた道の組と、なぞったままの線（手を土台で測る物差し）も、斜線の入った線画と比べられるようにそろえる。そろえないと、
        # 斜線を「線画を引いたあとに直した所」と読み、清書が斜線をなぞる
        layout, trace, scene_plan = st.get("figure_ink_layout"), st.get("line_trace"), st.get("scene_pen_layout")
        if layout is not None and layout[2].size == plain.size:
            st["figure_ink_layout"] = (*layout[:2], with_marks(layout[2]))
        if trace is not None and trace.size == plain.size:
            st["line_trace"] = with_marks(trace)
        if scene_plan is not None and scene_plan[0] == scene_identity(plain):
            st["scene_pen_layout"] = (scene_identity(shaded), *scene_plan[1:])
        st["image"] = shaded   # 門の外: 今の絵の上に測った斜線を足すだけで、先の線の画素は変えない
        numbers_ = row["numbers"]
        numbers_.update({"strokes": numbers_.get("strokes", 0) + len(marks), "shadow_strokes": len(marks)})
        row.update({"image": path, "changed": True})

    def lay_last_ink_shadow():
        """線画だけを描く頼み（線の仕上げで終わる）の影の斜線。線の仕上げと最後の検品・直しが全部済んでから、仕上げた線の上に引く。
        引く前の線で判定した結果をそのまま返す（斜線を線の途切れやゴミと読まない）。直し方を聞いて止まる回は、まだ線を直すので引かない"""
        row = final.get(n - 1)
        if not (prefer_quality and line_art) or asked or st.get("image") is None or row is None or row["numbers"].get("shadow_strokes"):
            return False
        if judged.get("image") is not st["image"]:
            judged.update(v=judge(), image=st["image"])
        if needs_review(judged["v"]):
            return False
        try:
            lay_ink_shadow(n - 1, row, last=True)
            if row["numbers"].get("shadow_strokes"):
                judged["image"] = st["image"]
                st["layers"] = {**st["layers"], "清書": st["image"]}
                st["image"].save(keep / f"layer-{layer_file_no(n - 1):02d}-清書.png")
        except OSError as e:   # 記録を書けないだけで、仕上げた線画を失わない
            say(f"影の斜線の絵を保存できませんでした（{type(e).__name__}: {e}）")
        return False

    def bare_line(line):
        """線画のレイヤー line から影の斜線を除いた、輪郭の線だけの絵。斜線の無い線画・前の版の途中保存は None"""
        got = st.get("figure_ink_shadow") or {}
        drawn = got.get("line")
        if drawn is None or drawn.size != line.size or drawn.tobytes() != line.tobytes():
            return None
        return got["contours"]

    def hatch_at(size):
        """線画が足した影の斜線の画素（bool の配列、size の大きさ）。斜線が無ければ全部偽"""
        import numpy
        h = st.get("ink_shadow_hatch")
        if h is None:
            return numpy.zeros((size[1], size[0]), bool)
        if h.size != tuple(size):
            h = h.resize(tuple(size), Image.Resampling.NEAREST)
        return numpy.asarray(h) > 0

    def human_order(strokes_, size, ref):
        """線画・清書のストロークを人が描く順にする（ink_order.order。部位ごとに顔・髪・胴・腕・脚、部位の中は今のペン先に
        近い線から）。前は道の順（主の輪郭を絵全体で先に、補足をあと）のまま引き、線が絵のあちこちから現れた（B-361）。
        部位分けは読んだ物だけを使い（parts_known。模型は呼ばない）、無ければ線の密集した所ごとに描き終える"""
        from atelier.ai import ink_order
        return ink_order.order(strokes_, size, pt.parts_known(ref) if ref is not None else None)

    def ink_scene(tool, *, cleanup=False):
        from atelier.ai import figure_ink, scene_strokes

        # なぞる元は、線画なら元絵だけ、清書なら線画のレイヤーだけ（ラフ画とアタリは目安の線で、なぞらない）。
        # 線画の紙は白い紙にし、今の絵（ラフ画とアタリから作った下描き）の画素は使わない（大きさだけをそろえる）
        if cleanup:
            canvas = cleanup_ink_source()
            contour_ink = bare_line(canvas) or canvas   # なぞり直す元は、影の斜線を足す前の線（斜線を清書の線として拾わない）
            # 場面の線画は元絵の色の塊の境目もなぞるので、清書の元（線画のレイヤー）もその境目を元の線として比べる
            # 線画が元絵の暗い面に足した影の斜線（hatch_at）も、線画の線として元の線に数える
            ink_guard(canvas, "清書", allowed=scene_lines(ink_reference(), scene_ink_paths(ink_reference(), canvas.size)[0], canvas.size)
                      | hatch_at(canvas.size))
        else:
            size = st["image"].size if st.get("image") is not None else st["base"]["image"].size
            canvas = Image.new("RGB", size, "white")
        if cleanup:
            accepted = saved_scene_plan("scene_pen_layout", canvas)
            if accepted is None and st.get("scene_pen_layout") and st.get("scene_pen_image") is not None:
                # 線を 1 か所つないだだけでも道の全部を捨てると、触っていない細い線（ろうそく）まで引き直しで消えた
                accepted = mended_layout(contour_ink, (*st["scene_pen_layout"][1:3], st["scene_pen_image"]))
            if accepted is not None:
                paths, major = accepted
            else:
                # A pixel-changing correction (or a legacy pause without
                # paths) must not receive the earlier, now obsolete contour.
                paths, major = figure_ink.paths(contour_ink, contour_ink)
        else:
            # 前はアタリを直した回（atari_mended）に、ここで今の絵（ラフ画とアタリの下描き）を測ってなぞり、
            # ラフ画とアタリの線が線画に入った。直した回も元絵からなぞる（地平線を回した直しは元絵を回して写す）
            raw = traced_from = ink_reference()
            ink_guard(raw, "線画", reference=raw)
            paths, major = scene_ink_paths(raw, canvas.size)
        ink_retry = st.get("phase_recovery", {}).get("清書", 0) if cleanup else 0
        if retrace_ink(cleanup, ink_retry, traced=cleanup and accepted is not None):
            # 検品で戻った回だけ短い線を捨てる（崩れに掛かる線だけが引き直した線に替わる）。ほかは線画の線を 1 本も捨てない（B-518）
            traced = figure_ink.paths(contour_ink, contour_ink, ink_only=True, trim_short=True)[0] if ink_retry else figure_ink.every_line(contour_ink)
            paths, major = keep_weights(traced, contour_ink)
        grid = bool(prefer_quality and st.get("ink_first") and cleanup and accepted is not None and not ink_retry)
        if cleanup:
            paths = list(paths) + missed_lines(ink_reference(), paths, canvas.size)   # 線画の道が落とした短い線も清書で引く
        strokes = scene_strokes.ink(canvas, paths, tool, major_count=major, accepted_pen_grid=True) if grid else \
            scene_strokes.ink(canvas, paths, tool, major_count=major)
        strokes = in_medium(strokes)
        redone = {}
        if cleanup:
            strokes = redo_cleanup(strokes, redone) if ink_retry else strokes
        strokes = human_order(strokes, canvas.size, ink_reference())
        if cleanup:
            st["cleanup_strokes"] = strokes   # 検品で戻ったとき、崩れに掛からない線を残すために持つ（#419）。描いた順と向きのまま持つ
        image = pencil_picture(strokes, canvas.size)
        if image is None or image.convert("L").getextrema()[0] == 255:
            raise RuntimeError("構図からペンで描ける線がありません")
        # 描いた線も見る（なぞる元を選び直しても、別の道から目安の線が入り込んだら止める）
        if cleanup:
            # 清書は線画の道が落とした元絵の線も引くので、元絵の線と色の塊の境目も元の線に数える
            ink_guard(image, "清書の線", allowed=line_layer_lines(canvas) | scene_lines(ink_reference(), paths, canvas.size))
        else:
            # 場面の線画の道は元絵の色の塊の境目（scene_strokes.composition / still_forms）から作るので、元の線には
            # trace_lines の線に加えてその境目も入れる。trace_lines だけを元の線にすると、同じ元絵から作った場面のラフ画と
            # 線画が重なる所（細い道の内と外の輪郭）を「ラフ画にだけある線」と読み違え、線画が描けずに止まった
            ink_guard(image, "線画の線", allowed=scene_lines(traced_from, paths, canvas.size))
        numbers = {"brush": tool, "strokes": len(strokes), **redone}
        if not cleanup:
            # 線画の影・明暗のペンの斜線は、ここでは引かない。線の検品と直しが済んだ工程の出口で最後に引く（lay_ink_shadow）。
            # 0.1.270 で斜線そのものを外したら、線画から影・明暗の線が消えた（デグレ）。清書は線画の道（影の線を含まない）からなぞる
            for key in ("ink_shadow_hatch", "figure_ink_shadow"):
                st.pop(key, None)
            save_scene_plan("scene_pen_layout", image, paths, major)
            st["scene_pen_image"] = image.copy()   # 線画へ人が描き足しても、引いたままの線と比べられるように写しで持つ
        return {"image": image, "shown": image, "strokes": strokes, "gate": False, "numbers": numbers}

    def ink_figure(tool, *, cleanup=False):
        from atelier.ai import figure_ink, scene_strokes

        raw = st["base"]["image"]
        # なぞる元は、線画なら元絵だけ、清書なら線画のレイヤーだけ。線画の紙は白い紙にし、今の絵（ラフ画とアタリから作った
        # 下描き）の画素は使わない（大きさだけをそろえる）
        if cleanup:
            draft = cleanup_ink_source()
            if st.get("ink_shadow_hatch") is not None:
                # 線画が足した影の斜線も元の線に数える（ink_scene と同じ。B-417）
                ink_guard(draft, "清書", allowed=reference_lines_at(raw, draft.size) | hatch_at(draft.size))
            else:
                ink_guard(draft, "清書")
        else:
            ink_guard(raw, "線画", reference=raw)
            draft = Image.new("RGB", st["image"].size if st.get("image") is not None else raw.size, "white")
        direct = not cleanup and st.get("ink_first")
        if direct:
            draft = Image.new("RGB", raw.size, "white")
        ink_layout = st.get("figure_ink_layout")
        same_ink = (cleanup and ink_layout is not None and draft.size == ink_layout[2].size
                    and draft.tobytes() == ink_layout[2].tobytes())
        if direct:
            from atelier.ai import direct_ink
            actors = PERSON_WORDS + ANIMAL_WORDS + CREATURE_WORDS + HUMANOID_WORDS
            paths, major = direct_ink.paths(raw, figure=_has_word(st["prompt"].lower(), actors))
        elif not cleanup:
            # 線画は描き終わりの参照の絵の輪郭と中の線（顔・目・口・髪の束・服のしわ・手指）を 1 本ずつなぞる（trace_lines）。
            # 前はアタリの近くに乗る長い線だけを残したので、中の線と体の下半分が消え、絵の形を写さなかった（facebox-fox で再現率 0.436）
            from atelier.ai import trace_lines
            # 顔の目・眉の線は人物の絵のときだけ。人物の絵は前と同じ呼び方（試験の差し替えも前の形で受ける）。
            # 線画は線の太さと色以外ほぼ完成した絵。切れた線をつなぐのも線画で終え、清書は同じ道の太さと色だけを変える
            trace_kw = {} if subject_kind(st["prompt"]) == "person" else {"figure": False}
            if not trace_kw:
                pt.parts(raw)   # なぞる前に部位を読んでおく（髪のつやと、部位の境を、線の元で見分ける。直した土台では、まだ読んでいない）
            paths, major = trace_lines.paths(raw, **trace_kw)
            if prefer_quality and not trace_kw:
                # 小さく写った目と口は、体の点で囲みを決め、その中だけを大きくしてなぞる
                paths, major = trace_lines.closer(raw, paths, major, trace_lines.closer_boxes(eyes_in_place(base_points(raw)), raw.size))
            if draft.size != raw.size:
                sx, sy = draft.width / raw.width, draft.height / raw.height
                # 道の種類（顔の線の印 trace_lines.MarkPath）は大きさを変えても残す（印が落ちると顔の線が補足の灰で引かれた）
                paths = [type(path)((x * sx, y * sy) for x, y in path) for path in paths]
        elif same_ink:
            paths, major = ink_layout[:2]
        else:
            paths, major = mended_layout(draft) or (None, 0)
        # 線画の道が全部残っているか、直した所だけを差し替えた道。どちらも、足りない線の足し直しはしない（線画で終えている）
        laid = same_ink or (cleanup and paths is not None and ink_layout is not None and not direct)
        bare = bare_line(draft) if cleanup else None   # 影の斜線を足す前の線。前の版の途中保存では None
        if paths is None:
            paths, major = figure_ink.paths(bare or draft, bare or draft)
        ink_retry = st.get("phase_recovery", {}).get("清書", 0) if cleanup else 0
        if retrace_ink(cleanup, ink_retry, traced=laid):
            # なぞり直す元は、線画の影の斜線を足す前の線（影の斜線を清書の線として拾わない）
            shadow = st.get("figure_ink_shadow") if same_ink else None
            contour_ink = bare or (shadow["contours"] if shadow else draft)
            traced = figure_ink.paths(contour_ink, contour_ink, ink_only=True, trim_short=True)[0] if ink_retry else figure_ink.every_line(contour_ink)
            paths, major = keep_weights(traced, contour_ink)
        # 髪の線は根元から毛先へ払い、毛先を尖らせる。髪の形は元絵から測る（部位分けを読んだ絵ならその髪、無ければ色から。
        # 読めなければ None で、前と同じ引き方）
        from atelier.person import hair_strokes
        figure = subject_kind(st["prompt"]) == "person"   # 髪と目の引き方は人物の部品。人物の写らない絵では呼ばず、輪郭のなぞりだけで引く
        hair = hair_strokes.mask(raw, draft.size, labels=pt.parts_known(raw)) if figure else None
        grid = bool(prefer_quality and st.get("ink_first") and same_ink and not ink_retry)
        if prefer_quality and not direct and not (cleanup and laid):
            # 道が落とした短い線も線画で引き終える（清書は同じ道の太さと色だけを変える。線画の後に筆が入った絵だけ、清書でも補う）
            paths = list(paths) + missed_lines(raw, paths, draft.size)
        # 目は元絵から位置と形を測り、上まぶたを太く・まつ毛を束で・下まぶたを細く、まぶたの向きに沿って引く（eye_strokes。
        # 目が読めなければ None で、前と同じなぞり方）
        from atelier.person import eye_strokes
        eyes = eye_strokes.find(raw, labels=pt.parts_known(raw)) if figure else None
        if eyes is None and figure and prefer_quality:
            # 髪の束が目に触れた絵は、目が肌の穴にならず読めない。体の点の目の場所で、瞳の丸とまぶたの弧を測る（B-498）
            eyes = base_eyes(raw)
        if figure and prefer_quality and not direct and not (cleanup and laid):
            # 前髪は、額の肌との境を毛先まで 1 続きの線で引く（なぞりは髪の中のむらを短く拾い、毛先の形を落とす。B-500）
            from atelier.person import bangs_lines
            paths, major = bangs_lines.place(raw, paths, major, eyes_in_place(base_points(raw)), eyes, draft.size)
            # ぼけた背景の色の移り変わりをなぞった、形にならない輪と切れ端は引かない（B-501）
            from atelier.ai import focus_lines
            paths, major = focus_lines.sharp(raw, paths, major, draft.size)
        layout = (paths, major)
        # 小さく写った顔の周りは、線の太さを顔の大きさに合わせる（紙の大きさだけで決めると、瞳と前髪が線で埋まる。B-544）
        from atelier.ai import trace_lines as _trace
        close = _trace.close_up(eyes_in_place(base_points(raw)), eyes, raw.size, draft.size) if figure and prefer_quality else None
        eyes = eye_strokes.scale(eyes, raw.size, draft.size)
        # 清書の外の輪郭は、元絵の光の向きと縁に落ちた影から、影の側を太く引く（scene_strokes._outer_weight）
        # Pro で清書が後に来る線画は太さのそろった線（強弱は清書）。線画で終わる頼みと Plus は前のまま
        shade = dict(light=pt.light(raw), reference=raw) if cleanup else ({"even": True} if pro_cleanup_follows else {})
        if close is not None:
            shade["close"] = close
        strokes = scene_strokes.ink(draft, paths, tool, major_count=major, accepted_pen_grid=True, hair=hair, eyes=eyes, **shade) if grid else \
            scene_strokes.ink(draft, paths, tool, major_count=major, hair=hair, eyes=eyes, **shade)
        strokes = in_medium(strokes)
        # 同じ物の中の色の境（服の柄・色の切り替え・影の境）の線は輪郭ではないので、短い物は引かず、長い物は細く薄く引く（border_lines）。
        # 線画は線を切らずに 1 本ごとに決める（清書は線画の線を 1 本ずつなぞるので、線画の線の端を変えない）。清書は色の境を走る所を
        # 切り分けるが、線画で濃く引いた所は薄くしない（清書が線画の線を落としたと読まれ、崩れとして清書へ戻らないように）
        from atelier.ai import border_lines
        redone = {}
        keep = None
        if cleanup:
            from scipy.ndimage import binary_dilation
            from atelier.ai import ink_source
            shadow = st.get("figure_ink_shadow") if same_ink else None
            keep = binary_dilation(ink_source.ink(bare or (shadow["contours"] if shadow else draft), draft.size), iterations=2)
        strokes = border_lines.soften(raw, strokes, draft.size, redone, split=cleanup, keep=keep)
        strokes = scene_strokes.fit_close(strokes, close, tool if cleanup else None)
        if cleanup:
            strokes = redo_cleanup(strokes, redone) if ink_retry else strokes
        strokes = human_order(strokes, draft.size, raw)
        if cleanup:
            st["cleanup_strokes"] = strokes   # 検品で戻ったとき、崩れに掛からない線を残すために持つ（#419）。描いた順と向きのまま持つ
        image = pencil_picture(strokes, draft.size)
        if image is None or image.convert("L").getextrema()[0] == 255:
            raise RuntimeError("元の絵からペンで描ける線がありません")
        # 描いた線も見る（なぞる元を選び直しても、別の道から目安の線が入り込んだら止める）
        if cleanup:
            # 清書は線画の線に加えて、線画で引かなかった髪の 1 本 1 本と線画の道が落とした元絵の線を引く。元絵の線も元の線に数える
            ink_guard(image, "清書の線", allowed=line_layer_lines(draft) | reference_lines_at(raw, draft.size))
        else:
            ink_guard(image, "線画の線", reference=raw)
        numbers = {"brush": tool, "strokes": len(strokes), **redone}
        if not cleanup:
            # 影・明暗のペンの斜線は、線の検品と直しが済んだ工程の出口で最後に引く（ink_scene と同じ。lay_ink_shadow）
            for key in ("ink_shadow_hatch", "figure_ink_shadow"):
                st.pop(key, None)
            st["figure_ink_layout"] = (*layout, image.copy())   # 人が描き足しても比べられるように写しで持つ。 清書は、線画で引いた道の全部を同じ形でなぞる
        return {"image": image, "shown": image, "strokes": strokes, "gate": False, "numbers": numbers}

    def d_line_finish(v):
        """線の仕上げ: 線画の頼みのときだけ置く工程。色の工程の代わりに、線の質を上げる
        （弱い描き重ねで線を整え直し、清書をもう一度かける）。線が薄くなる描き重ねは
        採用しない。線画はスタートラインだが、線画の頼みではここが完成の質を決める"""
        if prefer_quality and st.get("base"):
            return ink_scene(clean_brush, cleanup=True) if _explicit_scene(st["prompt"]) else ink_figure(clean_brush, cleanup=True)
        if st["image"] is None:
            return {"image": None}
        cleaned, words, hit, dust_count = gpen_pass(v, "線の仕上げ", "線の仕上げをしています（色には進まず、線の質を上げます）")
        return {"image": cleaned, "words": words, "gate": False,   # 出口の汚れの門に掛けない（d_clean と同じ。G ペンの線の太りを捨てない）
                "numbers": {"pixels": hit, "dust": dust_count, "brush": clean_brush}}

    def d_clean(v):
        """清書: 線画（細いペンの線）を G ペン（頼みに画材の指定があればその画材）でなぞり直し、線の強弱を付けてゴミを消す。
        前は線画の工程の中の後処理で、線画の絵がそのまま G ペンの線になり、工程の表示にも清書が出なかった。
        線画の頼みの線の仕上げと同じ処理（gpen_pass）を使う。返す絵は清書の線（色の工程はこの線を使う）"""
        if prefer_quality:
            # Pro の清書は線画のレイヤーだけをなぞる（今の絵を G ペンで描き重ねる下の道は使わない）。影の線を描き直す土台が無ければ描く
            words = [] if st.get("base") else paint_base()
            got = ink_scene(clean_brush, cleanup=True) if _explicit_scene(st["prompt"]) else ink_figure(clean_brush, cleanup=True)
            got["words"] = words
            return got
        if st["image"] is None:
            return {"image": None}
        cleaned, words, hit, dust_count = gpen_pass(v, "清書", "清書しています（G ペンで線に強弱を付けています）")
        # 清書の工程の絵は清書の線そのもの。ラフ画とアタリは線画までの物で、清書から後の絵（表示用の合成も）には敷かない。
        # 前は薄くしたラフを下に敷いた合成を清書の工程の絵にしていて、ラフとアタリの線（中心線も）が清書の絵に残って見えた
        display = None
        # 出口の汚れの門に掛けない（"gate": False）。G ペンの線は線画より太るのが正しく、門は清書の線を線画に戻した（B-145）。
        # 線の強弱とゴミ消しは clean_lines の中で門を通し、線が消える出力は出口の line_guard が採らない
        return {"image": cleaned, "display": display, "words": words, "gate": False,
                "numbers": {"pixels": hit, "dust": dust_count, "brush": clean_brush}}

    def d_lines(v):
        """線画: ラフを細いペンでなぞって線にし、線の太さをそろえて終える。G ペンの強弱とゴミ消しは次の清書の工程で行う。
        線画だけを描く頼み（線の仕上げで終わる回）は前のまま、なぞったあとここで清書する（線の強弱を付け、ゴミを消す）。
        前は太らせる加工だけで、線を描く工程になっていなかった（利用者の指摘）"""
        img, words = st["image"], []
        scene = _explicit_scene(st["prompt"])
        if prefer_quality and not st.get("base"):
            # Pro の線画は元絵（土台）だけをなぞる。土台が無い回（途中から続けた回など）は、ラフ画とアタリの下描きを
            # ペンでなぞり直す下の道へ落とさず、土台を描いてから元絵をなぞる（下の道はラフ画とアタリの線を線画に入れた）
            words += paint_base()
        raw = (st.get("base") or {}).get("image")
        if prefer_quality:
            result = ink_scene(pen_brush) if scene else ink_figure(pen_brush)
            result["words"] = words
            st["line_trace"] = result["image"]   # 土台をなぞったままの線。直しの線が土台から離れたかを比べる（hands_through_base）
            return result
        if scene and img is not None and raw is not None:
            from atelier.ai import scene_strokes

            # Preserve a horizon correction already accepted on the draft.
            if st.get("horizon_rotation"):
                raw = raw.rotate(st["horizon_rotation"], resample=Image.BICUBIC, fillcolor=pt.paper_color(raw))
            img = scene_strokes.pen_reference(raw, img)
        base_line = img   # ペンでなぞる前の線。なぞった絵の線が薄れたら、暗さをここから戻す
        s = st["seed"] + v * 1000
        if can_refine:
            say("ペンで線画を描いています")
            tell(pen_prompt())
            words.append(pen_prompt())
            img = keep_tone(painter.refine(pen_prompt(), s, img, strength=REFINE, on_step=on_step), img, "線画")   # 門の外: 下の線の濃さの見張りで見る（B-145）
        elif can_line:
            say("ペンで線画を描いています")
            tell(pen_prompt())
            words.append(pen_prompt())
            img = keep_tone(painter.paint(pen_prompt(), s, on_step=on_step, base=img, strength=LINE_STRENGTH, size=(w, h)), img, "線画")   # 門の外: 下の線の濃さの見張りで見る（B-145）
        else:
            say("この模型は描き重ねられないので、ラフのまま線を確かめます")
        if base_line is not None and img is not None:
            # 線の濃さの見張り。色と明るさの見張り（keep_tone）は暗い所の下位 5% を見るので、
            # 細い線が薄くなる崩れを見逃す。濃い線の割合が土台の 6 割を切ったら、土台の線の
            # 暗さを乗せて戻す（線の無い所は変えない。線が土台に無い絵では何もしない）
            ink_before, ink_after = pt.ink_share(base_line), pt.ink_share(img)
            if ink_before > 0 and ink_after < ink_before * LINE_INK_KEEP:
                say(f"ペン入れで線が薄くなったので（濃い線 {ink_before:.1%} → {ink_after:.1%}）、土台の線の暗さを戻します")
                img = pt.over_lines(img, base_line)   # 門の外: 薄くなった線を戻す処理で、戻した線を捨てると薄い線のまま進む（v0.1.67 のまま採る）
        if img is not None and pen_brush in ("pen", "gpen"):
            img = pt.ink_levels(img)   # 門の外: 黒い線にそろえると縁の段と線の間の隙間の値は必ず上がり、門が灰色の線のまま進めた（本物の回 14 回のうち 9 回。B-145）。ペンの線にそろえる（紙は白、線は黒、色の面は紙に戻す）。線のレイヤーは色の上に乗せるので、薄い線・灰色の紙・色の面を残さない
        if line_art:
            # 線画だけを描く頼み: 清書の工程は置かず、ここで清書する（線の強弱を付け、残ったゴミを塊そのものだけ消して、線を仕上げる）。
            # 出どころの基準はなぞる前のラフ（base_line）。ラフにあった印は消さない
            say("清書しています（線の強弱を付け、ゴミを消す）")
            cleaned, hit, dust_count = clean_lines(img, clean_brush, base=base_line)
        else:
            cleaned, hit, dust_count = img, 0, None   # 清書は次の工程（d_clean）。線画は細いペンの線のまま渡す
        # 表示用の合成: ラフのレイヤーがあれば、薄くして線の下に敷く。返す絵（検品と
        # 次の工程の土台）は線のレイヤーそのもの。工程の絵だけが合成になる。
        # 下に敷くラフは、ゴミだけ消した写しを使う。清書まで終わった工程の絵に
        # ラフのゴミの影が写ると、消えていないように見える（ラフのレイヤー自体は残す）
        display = None
        rough = st["layers"].get("ラフ")
        if not scene and rough is not None and rough.size == cleaned.size:
            under = rough
            rmask = pt.dust_mask(rough)
            if rmask is not None and rmask.getextrema()[1] != 0:
                under = pt.erase_fill(rough, rmask)   # 門の外: 見せるための下敷きだけに使う（次の工程へは渡さない）
            display = pt.underlay(cleaned, under)
        numbers = {"pixels": hit, "dust": dust_count, "brush": pen_brush}
        if line_art:
            numbers["clean_brush"] = clean_brush
        # 工程の出口の汚れの門に掛けない（"gate": False）。ペンの線は鉛筆のラフより縁が締まり、線の間が詰まる。
        # 線画は線の濃さの見張り（LINE_INK_KEEP）で、線が消える出力は清書から後の出口の線の守り（line_guard）で見る（v0.1.67 の形）
        return {"image": cleaned, "display": display, "words": words, "numbers": numbers, "gate": False}

    def d_base(v):
        """下塗り。線の工程までは色を付けないので、ここで初めて色をのせる。
        色は「下塗り」レイヤーに置き、清書は別に保存する。線を強調する画風では、清書の線を色の上に残す。
        keep_tone は掛けない。pt.guard は色を土台（線の絵）に合わせて戻すので、せっかくのせた色が消える。
        途中の絵（on_preview）は渡さない。色をのせた絵がそのまま工程の絵になるので、途中の絵と工程の絵が同じになり、同じ絵を続けて出すことになる"""
        img, words = st["image"], []
        s = st["seed"] + v * 1000
        color = None
        if prefer_quality:
            st.pop("mended_shape", None)
            st.pop("crushed_left", None)
            st.pop("mended", None)   # 線の工程の直しの跡。色はここで元の絵から塗り始めるので、塗り重ねと手本合わせから守る所ではない
        # 線画の紙が灰色だと、描き重ねは灰色の絵から始まって色がほとんど乗らず、
        # 線画らしいかの判定も外れて線レイヤーを乗せられなかった（検証 46030668432）。
        # 紙を白に戻した線画を、描き重ねの土台と乗せる線の両方に使う。模型に渡す言葉は変えない
        base_in = pt.whiten_paper(img)
        if not pt.line_like(base_in):
            base_in = img
        # 白い紙の線画からの描き重ねは、紙の白をほとんど動かせず、色が乗らない（検証 46089737769 で
        # 彩度 6.4・紙の明るさ 170 のまま。強さ 0.6 でも同じ）。土台（頼みの言葉そのままの絵）の色を
        # 線の下に敷き、その上に描き重ねる。色の位置は土台、線の位置は清書で、同じ絵から出ている
        over_base, under = False, base_in
        reference = None
        if prefer_quality:
            # Pro の下塗りは筆で色を置く工程で、模型に描かせない。色の元は、もう出来ている参照の絵（土台。土台の記録が
            # 無い回は、描き終わっている土台の絵）だけ。前は土台の記録が無い回に下の描き重ね（img2img）へ落ちて、
            # 下塗りで画像生成を呼んでいた
            reference = (st.get("base") or {}).get("image")
            if reference is None:
                reference = (st.get("pro_foundation") or (None, None))[1]
        color_regions = None
        if reference is not None:
            from atelier.ai import scene_strokes

            figure = not _explicit_scene(st["prompt"])
            parts = pt.parts(reference) if figure else None
            say("下塗りを一つの面ずつ塗っています")
            color, color_regions = scene_strokes.flat_color(reference, img.size, stop=stop, parts=parts, figure=figure)
        elif prefer_quality:
            return {"image": img, "words": words,
                    "note": "色の元にする参照の絵が無いので、清書の線のまま色を確かめます（下塗りでは画像生成をしません）"}
        elif can_refine:
            strength = BASE_COLOR
            base_img = (st.get("base") or {}).get("image")
            if base_img is not None and base_img.size == img.size:
                # 清書の線は土台の色に乗算しない。清書は土台から抜いた線なので、髪の筋の塊・掌の粒・背景の破線を含み、
                # 乗算して描き重ねると黒い太線と粒が色の絵に焼き付いた（検証 46133315625 の下塗り。1 回描きには無い）。
                # 線は土台の絵が初めから持っている。清書は線のレイヤーとして残し、色の絵には重ねない
                under = base_img
                strength, over_base = BASE_OVER, True
            say("線画に、初めて色を下塗りしています")
            tell(st["prompt"])
            words.append(st["prompt"])
            color = painter.refine(st["prompt"], s, under, strength=strength, on_step=on_step)
            if over_base and color is not None:
                # 色の絵に描き重ねた下塗りが、描き重ねる前の色の絵より汚ければ、描き重ねる前の色の絵をそのまま下塗りにする
                color = admit(under, color, "下塗り")
        elif can_line:
            say("線画に、初めて色を下塗りしています")
            tell(st["prompt"])
            words.append(st["prompt"])
            color = painter.paint(st["prompt"], s, on_step=on_step, base=base_in, strength=BASE_COLOR, size=(w, h))
        if color is None:
            return {"image": img, "words": words, "note": "この模型は描き重ねられないので、線画のまま色を確かめます"}
        # 色をのせたはずが粒（ブツブツ）だらけのときだけ、面の色に寄せて平らにする（きれいな色は触らない）。
        # 土台に描き重ねた下塗りは、土台が初めから持っている粒（質感）を汚れに数えない。この塗りで増えた粒だけを消す
        # （土台の質感まで平らにすると、塗った絵を汚して塗り直すのと同じになる）
        grain_from = max(BASE_GRAIN_MOST, pt.grain(under)) if over_base else BASE_GRAIN_MOST
        if pt.grain(color) > grain_from:
            flat = pt.flatten_base(color)
            # 平らにすると 1〜2 画素の線まで面の色に寄って消える。下塗りは色の絵の線をそのまま使うので、
            # 線の画素は元の色の絵のままにする（粒だけを平らにする）
            import numpy as np
            from PIL import Image as _Image
            ca, fa = np.asarray(color.convert("RGB")), np.asarray(flat.convert("RGB")).copy()
            lc, lf = np.asarray(pt.luminance(color)), np.asarray(pt.luminance(flat))
            dark = (lc < 80) | (lf < 80)   # 線を消す向きも、線を太らせる向きも止める
            # 線の芯（80 未満）だけを残すと、芯の間の少し明るい画素（にじみ、80〜120 ほど）が平らにされて線が途切れ、
            # 途切れた欠片が主役から離れたゴミになった（清書でゴミを消した線画が、下塗りでゴミを持った）。
            # 芯に接する画素で、元の色の絵のほうが暗い所（線のにじみ）も線として元のままにする
            grown = dark.copy()
            grown[1:] |= dark[:-1]
            grown[:-1] |= dark[1:]
            grown[:, 1:] |= dark[:, :-1]
            grown[:, :-1] |= dark[:, 1:]
            dark |= grown & (lc < lf)
            fa[dark] = ca[dark]
            flat = _Image.fromarray(fa)
            if pt.grain(flat) < pt.grain(color):
                say("下塗りの色に粒が出たので、面の色に寄せて平らにします（下塗りはベタ塗り）")
                color = admit(color, flat, "下塗り（粒を平らにする）")
        removed = st.get("removed")
        if removed is not None and removed.size == color.size and removed.getextrema()[1] != 0:
            # アタリで消した物（余分な人、重なった物）を、下塗りが土台の色から塗り戻さない。土台は直す前の構図のままなので、
            # 消した囲みの中は囲みの外の色を流し込んで消す。アタリのレイヤーの画素は使わない（色鉛筆の線と中心線が塗りに写る）
            say("アタリで消した物は、下塗りで塗り戻しません")
            color = pt.erase_fill(color, removed)   # 門の外: アタリで消すと決めた物の消し。門で汚れと比べて戻すと、消した人を塗り戻す
        # 清書から後は線画（清書）だけを下敷きにし、ラフ画とアタリのレイヤーは参照も合成もしない。
        # 前はアタリのレイヤーが線の絵と読めないとき、その画素を下塗りの色の絵へ合成していて、
        # アタリの色鉛筆の線（中心線も）が塗りと仕上がりに残った
        line = pt.whiten_paper(st["layers"].get("清書") or img)
        numbers = {"color_regions": color_regions} if color_regions is not None else {}
        if over_base and color.size == line.size:
            # 色の絵が線画の線を埋めた所だけ、線画の線を塗りの上に戻す。前は色の絵の線をそのまま使い、
            # 線画の線のうち暗いまま残ったのは 42%（検証 run46155 の下塗り）で、線画が崩れた。
            # 色の絵の線を全部消して清書の線を乗せ直すと、線の周りの色まで埋めて顔と輪郭を潰した（検証 46127844791）ので、
            # 線が残っている所は色の絵のまま触らない
            numbers.update({"line_lost_color": round(pt.line_loss(line, color), 3)})
            out = admit(color, pt.restore_lost_lines(color, line), "下塗り（線を戻す）", skip=LINE_SKIP) if strong_lines and pt.line_like(line) else color
            numbers.update({"line_lost": round(pt.line_loss(line, out), 3)})
            st["layers"]["下塗り"] = color
            for lname, limg in st["layers"].items():
                limg.save(keep / f"layer-{4 + 1:02d}-{lname}.png")
            return {"image": out, "words": words, "gate_base": color,
                    "numbers": {"layers": list(st["layers"]), **numbers}}
        if strong_lines and pt.line_like(line):
            # 色の絵が自分で描いた線は消してから乗せる。乗算の合成は色の暗さを消せず、
            # 色の線が残ると清書の線と合わさった太さになって、下塗りで線が太く壊れる。
            # 線は清書レイヤーだけが持ち、下塗りレイヤーは色だけにする
            if color_regions is None:
                color = pt.strip_own_lines(color, line)
            out = admit(color, pt.over_lines(color, line), "下塗り（線を乗せる）", skip=LINE_SKIP)
        else:
            if strong_lines:
                say("線の土台が線画らしくないため、色の絵をそのまま使います（線レイヤーは残してあります）")
            out = color
        st["layers"]["下塗り"] = color
        for lname, limg in st["layers"].items():   # レイヤーはファイルにも残す（表示には出さない。あとで線画が残っているか確かめられる）
            limg.save(keep / f"layer-{4 + 1:02d}-{lname}.png")
        return {"image": out, "words": words, "gate_base": color,
                "numbers": {"layers": list(st["layers"]), **numbers}}

    def lit_or_assumed():
        """影・明暗・ハイライトに使う光の向き。光源の工程で読めなければ左上からの光とする（私の推測）。
        前は光が読めないと影を置かず、影のレイヤーが空のまま終わった"""
        from atelier.ai import light_steps
        lit = st.get("light") or {}
        if not lit.get("readable"):
            lit = light_steps.light_or_assumed(lit)
            if not st.get("light_assumed_told"):
                st["light_assumed_told"] = True
                say("光の向きが読めなかったので、左上からの光として影・明暗・ハイライトを描きます")
        return lit

    def shade_reference():
        """Pro の影・明暗・ハイライトの手本: 下塗りが色を取った参照の絵（土台。無ければ描き終わっている土台の絵）。
        前は手本を見ずに、人物の左右と斜めの勾配で明るさを変えていて、塗るたびに絵が手本から遠ざかった。Pro でなければ None"""
        if not prefer_quality:
            return None
        ref = (st.get("base") or {}).get("image")
        return ref if ref is not None else (st.get("pro_foundation") or (None, None))[1]

    def shade_from_reference(img, kind, skip=()):
        """手本の絵を分けた kind（細部・影・明暗・ハイライト）を描く。返すのは (絵, 変えた画素の数)。
        アタリで消した物の囲みには、手本の色を写さない（下塗りと同じく、消した物を塗り戻さない）"""
        from numpy import asarray
        from atelier.ai import base_paint, light_steps
        ref = shade_reference()
        removed = st.get("removed")
        hold = None
        if removed is not None and removed.getextrema()[1] != 0:
            hold = asarray(removed.convert("L").resize(img.size)) > 0
        # 線を強調する画風で守るのは清書の線の芯だけ（暗い面の縁の塗りのはみ出しを守らない。B-436）
        ink = (st.get("layers") or {}).get("清書") if strong_lines else None

        def lay(im, k):
            # 線を強調しない画風では、線は色で消えてよい
            laid, px = light_steps.from_reference(im, ref, k, hold, keep_lines=strong_lines, ink=ink)
            if not over_base() or ref.size != laid.size:
                return laid, px, 0
            # 手本へ寄せるだけの計算が手本から遠ざけた所は、その場で塗り重ねて直す。手・足・顔の囲みの外（小物、囲みを取れない顔）は
            # 検品も工程の出口も見ないので、潰れた物が知らせも無く仕上がりまで残った（B-836）
            # この工程の行き先（元の絵を分けた絵）のとおりに塗れた所は、壊れた所ではない（残りは後の工程が重ねる）
            from atelier.paint import undercoat
            area = base_paint.pushed_away(im, laid, undercoat.stages(ref)[0][k])
            if area is not None:
                area = base_paint.pushed_away(im, laid, ref)
            laid, back = paint_over(laid, None, area, mended="mended_shape", before=im) if area is not None else (laid, 0)
            if k == kind == "ハイライト":   # 影と明暗で残った所は、次の計算が元の絵の色へ寄せる
                note_crushed(kind, "手本から遠ざかった所", base_paint.pushed_away(im, laid, ref), laid)
            return (im, 0, back) if back and laid.tobytes() == im.convert("RGB").tobytes() else (laid, px, back)

        out, hit, back = lay(img, kind)
        if back:
            gate_log.append({"where": f"「{kind}」の計算（手本から遠ざかった所）", "why": [], "painted": back})
            say(f"「{kind}」の計算でつぶれた所を、元の絵の色で塗り重ねました（{back} 画素）")
        ref_at = ref.convert("RGB").resize(img.size) if ref.size != img.size else ref.convert("RGB")
        out_try = out
        out, why, _numbers = pd.admit_toward(img, out, ref_at, skip=skip, memo=dirt_memo)
        order = ("細部", "影", "明暗", "ハイライト")
        later = order[order.index(kind) + 1:]
        if why and later:
            # 細部・影・明暗・ハイライトは、全部で手本の絵になる。途中の 1 つだけを掛けた絵には、まだ寄せていない所との境が斑点や
            # 二重の輪郭に見えることがあり、風景（空と草のグラデーション）では影と明暗を門が見送って、平らな塗りのまま描き終えた
            # （B-419。256×320 の風景で、描き終わりの手本と 24 より違う画素 14,617）。残りの工程まで掛けた絵が門を通るなら採る
            rest = out_try
            for k in later:
                rest, _hit, _back = lay(rest, k)
            _, why_end, _ = pd.admit_toward(img, rest, ref_at, skip=skip, memo=dirt_memo)
            if not why_end:
                out, why = out_try, []
        if why:
            gate_log.append({"where": kind, "why": list(why)})
            say(f"{kind}: 前の絵と手本のどちらよりも汚れが増えるので（{'、'.join(why[:3])}）、前の絵のまま進みます")
        return out, (0 if out is img else hit)

    def pay_light_owed(img, kind):
        """陰と光でしか読めない頼んだ物（下塗りの出口が求めずに預けた物。light_owed）を、それを描く工程（影・明暗・ハイライト）の
        出口で求める。まだ読めない物があれば、この工程の筆（手本の明るさへ寄せる）をもう一度掛け、読めるか、寄せる所が無くなるまで
        続ける（回数では切らない。手本へ寄せるだけなので、寄せる所は必ず尽きる）。最後の工程でも読めない物は、その工程の残った崩れにする。
        返すのは (絵, 足して寄せた画素の数)"""
        owed = memo.get("light_owed") or []
        if not owed or img is None or shade_reference() is None:
            return img, 0

        def unread(im):
            req = checks.request(im, st["prompt"])
            if not req.get("readable"):
                return list(owed)   # 読めない絵は、読めたことにしない
            miss = set(_missing(req))
            return [f for f in owed if f in miss]

        left, more = unread(img), 0
        skip = LINE_SKIP if kind == "ハイライト" else ()
        while left:
            out, hit = shade_from_reference(img, kind, skip=skip)
            if not hit or out is img:
                break
            img, more = out, more + hit
            left = unread(img)
        memo["light_owed"] = left
        done = [f for f in owed if f not in left]
        if done:
            say(f"{kind}: 陰と光で読める頼んだ物が読めるようになりました（{'、'.join(f.split(': ', 1)[-1] for f in done[:4])}）")
        last = [k for k in ("影", "明暗", "ハイライト") if k in names]
        if left and last and kind == last[-1]:
            remaining.setdefault("頼んだ物", [])
            for f in left:
                if f"{kind}: {f}" not in remaining["頼んだ物"]:
                    remaining["頼んだ物"].append(f"{kind}: {f}")
            say(f"{kind}: 手本の明るさへ寄せきっても、陰と光で読める頼んだ物が読めません（{'、'.join(left[:4])}）。残った崩れにします")
        return img, more

    def face_keep(img):
        fb = pt.face_box(st.get("points") or {})
        if not fb:
            return None
        from numpy import zeros
        keep_m = zeros((img.height, img.width), bool)
        x0, y0, x1, y1 = (int(max(0, c)) for c in fb)
        keep_m[y0:y1, x0:x1] = True
        return keep_m

    def light_subject(img):
        seg = pt.parts(img)
        return (seg > 0) if seg is not None and (seg > 0).sum() >= 50 else None

    def d_tone(_v):
        """明暗: 影のあとに、光の向きに沿って主役の光の側を少し明るく、影の側を少し暗くする（窓は「明暗」のレイヤーに筆で描く）"""
        from atelier.ai import light_steps
        img = st["image"]
        if img is None:
            return {"image": None}
        if shade_reference() is not None:
            say("明暗を、手本の明るさの流れに沿って描いています")
            out, hit = shade_from_reference(img, "明暗")
            out, more = pay_light_owed(out, "明暗")
            hit += more
            return {"image": out, "numbers": {"pixels": hit}, "gate": False,
                    "idle": None if hit else "手本と明るさの違う所が無かったので、明暗は描いていません"}
        say("明暗を、光の向きに沿って描いています")
        out, hit = light_steps.tone(img, lit_or_assumed(), light_subject(img), face_keep(img))
        out = admit(img, out, "明暗")
        if out is img:
            hit = 0
        return {"image": out, "numbers": {"pixels": hit}, "gate": False,
                "idle": None if hit else "主役の形が読めなかったので、明暗は描いていません"}

    def d_shine(_v):
        """ハイライト: 主役の光の側の明るい面だけを光らせる（窓は「ハイライト」のレイヤーに筆で描く）。
        風景の頼みは d_scene_shine（塗った面の内側に筆のストロークで光を描く）"""
        from atelier.ai import light_steps
        img = st["image"]
        if img is None:
            return {"image": None}
        if shade_reference() is not None:
            say("ハイライトを、手本の明るい所に描いています")
            # 明るい光の印は、周りとの明るさの段を必ず作る（下と同じく縁の段は比べない）
            out, hit = shade_from_reference(img, "ハイライト", skip=LINE_SKIP)
            out, more = pay_light_owed(out, "ハイライト")
            hit += more
            return {"image": out, "numbers": {"highlights": hit}, "gate": False,
                    "idle": None if hit else "手本に、今の絵より明るい所がありませんでした"}
        say("ハイライトを、光の側の明るい面に描いています")
        out, hit = light_steps.highlight(img, lit_or_assumed(), light_subject(img), face_keep(img))
        # 明るい光の印は、周りとの明るさの段を必ず作る（d_scene_shine と同じく縁の段は比べない）
        out = admit(img, out, "ハイライト", skip=LINE_SKIP)
        if out is img:
            hit = 0
        return {"image": out, "numbers": {"highlights": hit}, "gate": False,
                "idle": None if hit else "光らせる明るい面が見つかりませんでした"}

    def d_shadow(v):
        img, lit = st["image"], lit_or_assumed()
        if img is not None and shade_reference() is not None:
            say("影を、手本の暗い所の形に沿って置いています")
            out, hit = shade_from_reference(img, "影")
            out, more = pay_light_owed(out, "影")
            hit += more
            st["splits"] = {k: v for k, v in (st.get("splits") or {}).items() if k != "影"}   # 前の回の落ち影を使い回さない
            if hit:
                # 主役の外に落ちた影（落ち影）は、立体の陰とは別の「落ち影」のレイヤーに置く（show_phase。#407）
                from atelier.ai import light_steps
                cast = light_steps.cast_part(img, out, light_subject(img))
                if cast is not None:
                    st["splits"] = {**(st.get("splits") or {}), "影": (cast, img)}
            # 門は shade_from_reference の中で、前の絵と手本の両方と比べて通した。工程の出口の門で前の絵とだけ比べると、
            # 手本が初めから持つ縁を汚れと数えて影を捨てた（swordswoman 570×700 で二重の輪郭 0.086 → 0.118 として見送った）
            return {"image": out, "numbers": {"pixels": hit}, "gate": False,
                    "idle": None if hit else "手本に、今の絵より暗い所がありませんでした"}
        keep_m = None
        fb = pt.face_box(st.get("points") or {})
        if fb:
            import numpy as np
            keep_m = np.zeros((img.height, img.width), bool)
            x0, y0, x1, y1 = (int(max(0, c)) for c in fb)
            keep_m[y0:y1, x0:x1] = True   # 顔に濃い影を足さない
        say("影の 2 段目を、光源と反対の側の暗い所だけに置いています")
        seg = pt.parts(img)   # 人物の形が読めれば、影は人物の中だけに置く（背景に影の段を付けない）
        subject = (seg > 0) if seg is not None and (seg > 0).sum() >= 50 else None
        out, hit = pt.shade_second(img, lit, keep_m, subject)
        out = admit(img, out, "影")
        if out is img:
            hit = 0
        idle = None
        if not hit:
            # 影を置けなかった訳。影は光の向きと主役の形の両方が読めたときだけ置く（読めない形に置くと背景に影の段が付いた）
            idle = ("光の向きが読めなかったので、影の 2 段目は置いていません" if not lit.get("readable")
                    else "主役の形（部位分け）が読めなかったので、影の 2 段目は置いていません" if subject is None
                    else "影の側に、一段暗くする所がありませんでした")
        return {"image": out, "numbers": {"pixels": hit}, "idle": idle}

    def d_scene_shine(_v):
        from atelier.ai import scene_strokes
        from atelier.paint import stroke_render

        img = st["image"]
        raw = (st.get("base") or {}).get("image")
        if img is None or raw is None:
            return {"image": img}
        layout = saved_scene_plan("scene_layout", raw)
        _, masses, _ = layout if layout is not None else scene_strokes.composition(raw)
        strokes = scene_strokes.highlights(raw, img, masses)   # 光の筆は、手本を写す前の塗りの面で選ぶ（写したあとでは差が消えて筆が出ない）
        lit_px = 0
        if shade_reference() is not None:
            # Pro の風景も、手本の明るい所の形をまず写す（d_shine と同じ）。前は塗った面の内側に描き足す光の筆だけで、空の雲や
            # 光の当たる面のグラデーションが戻らず、平らな塗りの段のまま描き終えた（B-419）
            img, lit_px = shade_from_reference(img, "ハイライト", skip=LINE_SKIP)
        if not strokes:
            return {"image": img, "numbers": {"highlights": lit_px}, "gate": False,
                    "idle": None if lit_px else "塗った面の内側に描き足す光が見つかりませんでした"}
        out = stroke_render.render(strokes, img.size, paper=img)
        # A measured bright ink mark intentionally creates a local contrast edge.
        out = admit(img, out, "ハイライト", skip=LINE_SKIP)
        return {"image": out, "shown": out, "strokes": strokes if out is not img else [],
                "numbers": {"highlights": len(strokes) if out is not img else 0}, "gate": False}

    def tone_pattern(img):
        """頼みに網点・トーンがあれば、影の側に網点の柄を道具で入れる（tone_onto）。Pro では入れた画素と入れる前の絵を
        覚え、窓はトーンを仕上げとは別の「トーン」のレイヤーに置く（show_phase。#406）。返すのは (絵, 入れたか)"""
        out, toned = tone_onto(img, st["prompt"], st.get("light") or {}, pt.face_box(st.get("points") or {}))
        st["splits"] = {k: v for k, v in (st.get("splits") or {}).items() if k != "仕上げ"}   # 前の回のトーンを使い回さない
        st.pop("toned", None)
        if toned:
            say("頼みの網点を、影の側に道具で入れています")
            if prefer_quality:
                import numpy
                moved = (numpy.asarray(out.convert("RGB")) != numpy.asarray(img.convert("RGB"))).any(axis=2)
                st["splits"] = {**(st.get("splits") or {}), "仕上げ": (moved, img)}
                st["toned"] = out
        return out, toned

    def detail_pass(img, seed):
        """ディテールの描き重ね。返すのは (採った絵か None, 採らなかった訳)。
        模型に渡すのは頼みの言葉だけ（phase_prompt。前は頼んでいない質感の言葉 DETAIL_WORDS を足して描き重ね、斑点を撒いた）。
        色と明るさの見張り（keep_tone）、潰れの見張り、増えた斑点・ブツブツの見張りを描き重ねそのもので測り（守ったあとの絵で
        測ると潰れた影を見逃す）、通った物も線（暗い画素と外の 1 画素）と顔の枠は前の工程の絵のままにして、最後に門（admit）を通す。
        汚さないために描くことをやめると、工程として数えるのに絵が変わらない空の工程になるので、汚さずに足した物だけを採る形にする"""
        if not can_refine:
            return None, "この模型は絵に描き重ねられないので、この工程で足す物はありません"
        say("細部を描き足しています（頼みの言葉だけで、線と顔の枠は前の絵のまま）")
        tell(phase_prompt(names.index("細部")))
        out = painter.refine(phase_prompt(names.index("細部")), seed, img, strength=SHINE, on_step=on_step)
        if out is None or out.size != img.size:
            return None, "模型が描き重ねた絵を返さなかったので、この工程で足す物はありません"
        n_tones = len(tones)
        out = keep_tone(out, img, "細部")
        if out is img or (len(tones) > n_tones and tones[-1].get("kept_ref")):
            # 色合わせでも霞み・枠・色褪せが残り、見張りが前の絵に戻した。描き足した物は残っていないので、採らなかったと知らせる
            return None, "描き足すと色と明るさが前の絵から崩れるので、描き足した絵は採りません"
        # Restore only pixels belonging to new isolated marks before judging
        # the candidate as a whole. The surrounding texture can still pass.
        cleaned = pt.restore_new_marks(img, out)
        removed_marks = cleaned is not out
        out = cleaned
        tb, ta = pt.tone(img), pt.tone(out)
        if ta["contrast"] < tb["contrast"] * TONE_CRUSH or ta["dark"] > tb["dark"] + 25:
            return None, "描き足すと影や濃い細部が潰れるので、描き足した絵は採りません"
        db, da = pt.detail_density(img), pt.detail_density(out)
        if (db.get("readable") and da.get("readable")
                and (da["density"] < db["density"] * DETAIL_CRUSH or da["sharp"] < db["sharp"] * DETAIL_CRUSH)):
            return None, "描き足すと質感が潰れる（ぼやける）ので、描き足した絵は採りません"
        if pt.new_specks(img, out) > SPECKS_MOST or pt.new_bumps(img, out) > SPECKS_MOST:
            return None, "描き足すと斑点やブツブツが増えて前の絵より汚れるので、描き足した絵は採りません"
        out = pt.keep_clean(img, out, pt.face_box(st.get("points") or {}))
        if removed_marks and (diff(img, out)["mean"] or 0) < DIFF_MIN:
            return None, "新しい斑点やブツブツを除くと有効な描き足しが残らないので採りません"
        out = admit(img, out, "細部")
        if out is img:
            return None, "描き足すと前の絵より汚れるので、描き足した絵は採りません"
        return out, ""

    def note_mend(before, after, op=None):
        """直し（検品の直し・赤ペン）が変えた画素を覚える。仕上げの手本合わせは、この画素を手本に戻さない。
        手本そのものの崩れ（透けた指など）を後の工程で直したとき、手本に寄せるとその崩れが戻り、直しと手本合わせが
        交互に同じ所を書き換えて工程が終わらなかった。
        色をならす道具（COLOR_TOOLS）の跡は、形の直しの跡（mended_shape）に入れない。絵の広い範囲に及ぶので、計算が潰した所を
        塗り重ねるときにも守ると、潰れた所が半分しか戻らなかった（B-841）"""
        import numpy
        if before is None or after is None or before.size != after.size:
            return
        moved = (numpy.asarray(before.convert("RGB")) != numpy.asarray(after.convert("RGB"))).any(axis=2)
        settle_crushed(moved)
        old = st.get("mended")
        kept = st.get("mended_shape", old)   # 跡を分けていない版の途中保存は、全部を形の直しとみる
        kept = kept if kept is not None and kept.shape == moved.shape else numpy.zeros_like(moved)
        st["mended_shape"] = kept if op in COLOR_TOOLS else kept | moved
        st["mended"] = moved if old is None or old.shape != moved.shape else (old | moved)   # 新しい配列（dict(st) の控えを書き換えない）

    def pen_area(before, after, marked):
        """赤ペンの直しが変えた所を含む囲み（囲みの外の続きを合わせた所も、あとの工程が元に戻さないように）"""
        import numpy
        from PIL import ImageChops
        moved = (numpy.asarray(before.convert("RGB")) != numpy.asarray(after.convert("RGB"))).any(axis=2)
        return ImageChops.lighter(marked.convert("L"), Image.fromarray((moved * 255).astype(numpy.uint8), "L"))

    def note_pen(before, after, marked, i, name):
        """赤ペンの直しを、この先の工程が元にする絵の全部にも入れる（redpen_local.carry。B-839）。塗り以降の計算は絵の全体を元の絵へ寄せ、
        やり直しは工程の入り口の控えから始まり、線の見張りは清書のレイヤーと比べるので、今の絵だけを直すと、直す前の物が戻る。
        直した所を計算から外すだけにしないのは、影と明暗がそこだけ乗らず、平らな跡が残るため。
        検品が見つけた崩れの自動の直しは、前のまま（note_mend だけ）。
        i は直した工程。白い紙の線の絵と色の付いた絵は地の色が違うので、直した絵と違う種類の絵には carry_source で入れる
        （線の絵の白を色の絵へ、肌や服の色を線の絵へ置かない）。
        name は直した崩れ。塗り残しは、元の絵には色があるのに今の絵だけが紙の色の所（coverage_mask）なので、元の絵と線の絵には入れない。
        塗りのレイヤーと控えには、同じ塗り残しのある画素だけに入れる（carry_fill）"""
        from atelier.ai import redpen_local
        note_mend(before, after)
        colors = NAMES.index("下塗り")

        def fix(im, line=False):
            if name == "塗り残し":
                return im if line else redpen_local.carry_fill(im, before, after, marked)
            if line == (i < colors):
                return redpen_local.carry(im, before, after, marked)
            return redpen_local.carry_source(im, before, after, marked, sheet=(255, 255, 255) if line else None)

        def fix_source(im):
            return im if name == "塗り残し" else fix(im)

        def fix_state(state, at, picture=True):
            base = state.get("base")
            if base and base.get("image") is not None:
                state["base"] = {**base, "image": fix_source(base["image"])}
            if state.get("pro_foundation"):
                state["pro_foundation"] = (state["pro_foundation"][0], fix_source(state["pro_foundation"][1]))
            if state.get("base_raw") is not None:
                state["base_raw"] = fix_source(state["base_raw"])
            for key in ("detail_entry", *(("image",) if picture else ())):
                if state.get(key) is not None:   # 下塗りの入り口の絵までは線の絵
                    state[key] = fix(state[key], line=at <= colors and key == "image")
            if state.get("layers"):   # 新しい dict にする: 直す前の控えと同じ dict を指すことがある
                state["layers"] = {k: fix(im, line=k != "下塗り") if k in ("線画", "清書", "下塗り") else im
                                   for k, im in state["layers"].items()}
            if state.get("splits"):   # 分けたレイヤー（落ち影・トーン）の下に見せる、足す前の絵
                state["splits"] = {k: (m, fix(im)) for k, (m, im) in state["splits"].items()}

        fix_state(st, i, picture=False)
        for at, held in (*entry.items(), *([(len(NAMES), round_best["st"])] if round_best else [])):   # round_best は描き終えた回の絵
            fix_state(held, at)
        for k, (res, held) in list(mend_before.items()):
            held = dict(held)
            fix_state(held, k[0])
            mend_before[k] = (res, held)
        for lay in ("線画", "清書", "下塗り"):   # 作業の置き場のレイヤーのファイルも、直したレイヤーにそろえる
            for path in keep.glob(f"layer-*-{lay}.png") if st["layers"].get(lay) is not None else ():
                st["layers"][lay].save(path)
        gone = redpen_local.moved(before, after)
        for lost in (memo.get("guard_lost") or {}).values():   # 出口の見張りが残すと覚えた線から、消した物を外す
            if lost.shape == gone.shape:
                lost &= ~gone

    def detail_keep(img):
        """仕上げの手本合わせが手本に戻さない画素。直しで変えた所（note_mend）と、線を強調する画風では清書の線
        （線の見張り line_guard が守る線。手本に寄せると清書の線が手本の線の位置へ消え、見張りが仕上げを捨てて工程が終わらなかった）"""
        import numpy
        keep = st.get("mended")
        keep = keep if keep is not None and keep.shape == (img.height, img.width) else None
        line = (st.get("layers") or {}).get("清書")
        if strong_lines and line is not None:
            from scipy import ndimage
            if line.size != img.size:
                line = line.convert("RGB").resize(img.size)
            ink = ndimage.binary_dilation(pt.line_pixels(line), iterations=pt.LINE_KEPT_NEAR + 1)
            keep = ink if keep is None else (keep | ink)
        return None if keep is None else numpy.asarray(keep, dtype=bool)

    def d_detail(v):
        """細部: 下塗りした面に、頼みの言葉だけで質感と小さい印を描き足す（Issue #453 の順で、下塗りのすぐ後・影の前）。
        線と顔の枠は前の絵のまま残し、前より汚れる描き重ねは採らない（細部と仕上げで絵を汚さない。汚さなければ工程が進むほど奇麗になる）。
        手本に寄せて崩れた目・指・縁を戻す所と、頼みの網点は仕上げ（d_finish）で行う。前はこの工程の前身のディテールが
        ハイライトの後にあり、戻しと網点も一緒に受け持っていた"""
        img = st["image"]
        if img is None:
            return {"image": img}
        if prefer_quality:
            from atelier.ai import figure_ink, scene_strokes
            from atelier.paint import stroke_render

            raw = (st.get("base") or {}).get("image")
            strokes, entry_img, thin = [], img, 0
            if shade_reference() is not None:
                # 線・毛束・折り目のような細い形を、ここで描き切る（前は仕上げが絵の全体を元の絵に寄せて、はじめて出ていた）
                img, thin = shade_from_reference(img, "細部", skip=LINE_SKIP)
            labels = pt.parts(raw) if raw is not None else None
            if raw is not None:
                allowed = None if scene_tools else figure_ink.detail_area(labels)
                if scene_tools or allowed is not None:
                    strokes = scene_strokes.detail_strokes(raw, img, allowed=allowed)
            retry = st.get("phase_recovery", {}).get("細部", 0)
            if retry and strokes:
                # Keep only the better-supported marks on a retry. A second
                # method also requires a continuous path, not isolated dots.
                strokes = strokes[:max(1, len(strokes) // (2 if retry == 1 else 4))]
                if retry > 1:
                    strokes = [line for line in strokes if len(line.get("points", ())) >= 3]
            out = img
            while strokes:
                stop()
                candidate = stroke_render.render(strokes, img.size, paper=img)
                if (candidate is not None
                        and pt.new_specks(img, candidate) <= SPECKS_MOST
                        and pt.new_bumps(img, candidate) <= SPECKS_MOST):
                    out = admit(img, candidate, "細部")
                    if out is not img:
                        break
                # Candidate marks are ordered by support in the reference.
                # Retry with fewer strokes before committing any of them.
                strokes = strokes[:len(strokes) // 2]
            drawn = out is not img
            st["detail_entry"] = entry_img   # 汚れの見張りの基準は、この工程の入り口の絵
            return {"image": out, "shown": out, "strokes": strokes if drawn else [],
                    "numbers": {"detail_strokes": len(strokes) if drawn else 0, "pixels": thin}, "gate": False,
                    "idle": None if drawn or thin else "形に沿って描き足せる細部が見つかりませんでした"}
        out, why = detail_pass(img, st["seed"] + v * 1000)
        drawn = out is not None
        if not drawn:
            out = img
        # 汚れの見張りの基準。描き足した分は detail_pass の中で入り口の絵と比べたので、入り口の絵にする
        st["detail_entry"] = img
        return {"image": out, "words": [phase_prompt(names.index("細部"))] if can_refine else [],   # 採らなかった回も、模型に渡した言葉は残す
                "numbers": {"detail": pt.detail_density(out).get("density")},
                "idle": None if drawn else f"{why}（汚れが増えていないかを次の確かめで見ます）"}

    def d_finish(_v):
        """仕上げ: 影・明暗・ハイライトまで描いた絵に、最後の手を入れる。Pro では、前の工程で手本（土台の絵）から崩れた目・指・縁を
        手本に寄せて戻す。頼みに網点・トーンがあれば、影の側に網点の柄を道具で入れる（tone_pattern。窓は「トーン」のレイヤーに分ける）。
        どちらも前の版ではハイライトの後のディテールの工程がしていた。細部を下塗りの後へ移したので、影より後の物をここに置いた"""
        img = st["image"]
        if img is None:
            return {"image": img}
        if st.get("finish_done"):
            # 検品を通るまで仕上げの工程を足して回すとき、手本合わせと網点を同じ絵に重ねて掛けない（網点が二重になり、毎回の
            # 小さな戻しで仕上げのレイヤーが「（直し）」として増えた）。直しで仕上げの入り口へ戻ったときは、入り口の写しに
            # この印が無いので、もう一度掛ける
            return {"image": img, "gate": False, "idle": "手本合わせと頼みの網点は、この絵にはもう入れてあります"}
        st["finish_done"] = True
        polish_finish()
        restored = 0
        raw = (st.get("base") or {}).get("image") if prefer_quality else None
        if raw is not None:
            from atelier.ai import reference_restore
            # 色の工程で消えた目・指・縁を、手本に寄せて戻す。戻した細部は手本の物なので、汚れは手本と比べる
            # （前の絵と比べると、手本の瞳の光やまつ毛の隙間を斑点・二重の輪郭と数えて戻した細部を全部捨てた）
            labels = pt.parts(raw)
            fixed, restored = reference_restore.toward_reference(raw, img, labels=labels, keep=detail_keep(img))
            if restored:
                fixed = mend_crushed(img, fixed, "手本合わせ", toward=True)
                guide = raw if raw.size == img.size else raw.convert("RGB").resize(img.size, Image.Resampling.LANCZOS)
                kept = admit(img, fixed, "仕上げの手本合わせ", ref=guide)
                if kept is img:
                    restored = 0
                else:
                    say(f"前の工程で手本から崩れた目・指・縁を、手本に寄せて戻しました（{restored} 画素）")
                    img = kept
        out, toned = tone_pattern(img)
        if toned:
            out = mend_crushed(img, out, "網点")
        else:
            out = img   # 何も足さなかった回は前の絵そのものを返す（工程の出口は、入り口の絵と同じ物なら窓へ渡し直さない）
        # 頼みの網点は利用者が頼んだ柄。点の柄は物差しでは斑点に見えるので、工程の出口の門では比べない
        return {"image": out, "shown": out, "numbers": {"restored_px": restored, "tone": bool(toned),
                                                        **({"polish": {**polished["log"], "tries": polished["tries"]}} if polished else {})},
                "gate": False,
                "idle": None if (restored or toned) else "手本から崩れた所も、頼みの網点を入れる影の側も見つかりませんでした"}

    def d_rough_detail(_v):
        """描き込みラフ: アタリを土台に、題材に要る形と細部（髪・顔・服・手など）を鉛筆だけで描き込み、明暗も鉛筆の濃淡で示す
        （Issue #453）。線は構図ラフを作ったときの鉛筆のスケッチ（rough_strokes.pencil_plan）のうち、構図ラフに描かなかった
        細部と調子の線（ROUGH_DETAIL_ONLY。d_thumbs が st["rough_detail"] に残す）。模型は呼ばない。
        この工程のレイヤー（描き込みラフ）には描き込んだ線だけを置き、次の線画へ渡す絵（今の絵。アタリの下描き）には重ねない。
        細部と調子の線は前の版でもラフ画のレイヤーにだけ置き、アタリの下描きと線画の下敷きには渡さなかった（ROUGH_PENCIL_ONLY。
        渡すと、調子の斜線を線と取り違え、AI モードでは色の絵に鉛筆の跡が残った）。
        描き込む線が無い絵（色の塊から構図を取った場面など）では、絵を変えずに訳を返す"""
        img = st.get("image")
        lines = list(st.get("rough_detail") or [])
        if img is None:
            return {"image": img}
        if not lines:
            return {"image": img, "numbers": {"rough_detail": {"strokes": 0}},
                    "idle": "構図ラフの鉛筆のスケッチに、描き込む細部と明暗の線がありませんでした"}
        raw = st.get("base_raw")
        size = raw.size if raw is not None else img.size
        phase_note("鉛筆で描き込む")
        say(f"描き込みラフを描いています（鉛筆で {len(lines)} 本）")
        pic = pencil_picture(lines, size)
        if pic is None or pic.convert("L").getextrema()[0] == 255:
            return {"image": img, "numbers": {"rough_detail": {"strokes": 0}},
                    "idle": "描き込みラフの鉛筆の線を筆で描けませんでした"}
        if pic.size != img.size:
            pic = pic.resize(img.size)
        # 工程のレイヤー（線画・清書のなぞる元の見張りが目安の線として見る。再開でレイヤーを戻す）。dict は置き換える
        # （中を書き換えると、同じ dict を指す工程の入り口の控えまで変わる。アタリと同じ）
        st["layers"] = {**st["layers"], "描き込みラフ": pic}
        from collections import Counter
        return {"image": img, "display": pic, "shown": pic, "strokes": lines, "gate": False,
                "numbers": {"rough_detail": {"strokes": len(lines),
                                             "parts": dict(Counter(str(line.get("what")) for line in lines))}}}

    def draws(i):
        if names[i] == "仕上げ":
            # 精度優先は手本へ寄せる戻しをするので描く（前の版のディテールが毎回していた）。AI モードは頼みの網点を入れるときだけ描く
            return i == FINISH_DRAW and (prefer_quality or any(w in st["prompt"] for w in TONE_WORDS))
        return i in DRAWS and not (st.get("ink_first") and i in (1, 2, 3))   # 5 は清書（線画だけの頼みは線の仕上げ）で、どちらも描く工程

    # 影（9）・明暗（10）・ハイライト（11）は、どの頼みでも描く工程（窓はそれぞれ別のレイヤーに筆で描く）。
    # 順は利用者の決めた表（Issue #453）: 構図ラフ → アタリ → 描き込みラフ → 線画 → 清書 → 下塗り →（光源は測るだけ）→ 細部 → 影 → 明暗 → ハイライト → 仕上げ
    drawer = {1: d_thumbs, 2: d_atari, 3: d_rough_detail, 4: d_lines, 5: d_clean, 6: d_base, 8: d_detail, 9: d_shadow, 10: d_tone,
              11: d_scene_shine if scene_tools else d_shine, FINISH_DRAW: d_finish}
    if line_art:
        drawer = {1: d_thumbs, 2: d_atari, 3: d_rough_detail, 4: d_lines, 5: d_line_finish}   # 清書と色の工程の代わりに線の仕上げ
    LAYER_MEND_STAGES = (2, LATE_FROM, LATE_FROM + 1)   # アタリ・線画・清書（線画だけの頼みは線の仕上げ）。最終検品の欠陥をレイヤーで直す工程

    # 測る。どれも {"flaws", "numbers", "readable", "regions", "eyes", "missing", "show", "note"} を返す。描かない
    def m_purpose(img):
        tags = [t.strip() for t in st["prompt"].split(",") if t.strip()]
        return {"flaws": [] if tags else ["頼みが空です"], "numbers": {"words": len(tags), "main": tags[0] if tags else ""}, "readable": True}

    def _say_inventory(inv_names):
        """棚卸しで見つけた頼んでいない物を、構図ラフの段階で件数と名前を知らせる。
        崩れには数えず、描き直しもしない（判定と直しはアタリ）。見つけた物を黙って通さないための知らせ"""
        if inv_names:
            say(f"構図ラフ: 棚卸しで頼んでいない物が {len(inv_names)} 件あります（{'、'.join(inv_names[:5])}）。"
                "この段階では数えて知らせるだけで描き直さず、判定と直しはアタリで行います")

    def _say_unexplained(at, regions):
        """説明の付かない領域を、件数で知らせる。崩れには数えず、描き直しも、枠を埋める直しもしない。
        腕と胴の間の背景のような描けている所も拾う検品で、崩れにすると正しい絵を描き直させ、
        埋めると抱えた持ち物や腕の縁まで消した。黙って捨てずに、利用者が確かめられるよう知らせる"""
        if regions:
            say(f"{at}: 説明の付かない領域が {len(regions)} か所あります。腕と胴の間の背景も拾う検品なので、"
                "崩れには数えず、描き直しも直しもしません（記録に残します）")

    def m_thumbs(img, req=None):
        """構図ラフの確かめ。形・構図・数を全部ここで見る（人数、頼んだ物、頼んでいない物、重心と等身、骨組みの比、
        手・足・顔の数と位置、位置ずれ、画角、画面の重さ）。前は人数・頼んだ物・画面の重さだけを見て、明らかに間違った
        構図ラフが通り、間違いがアタリから後へ積もった。構図ラフの絵（土台から抜いた鉛筆のラフ）は小さく粗く、
        手の指や体の点は線の絵から読めないので、同じ構図の土台（色の絵）で測る。土台で読めなかった項目は
        numbers["unread"] に名前を残し、アタリで必ず測る。構図ラフの段階では残った崩れにしない
        （0.1.105 で残った崩れにする形にしたら、土台で読めない項目があるたびに流れが止まり、
        アタリまで進まなくなった。利用者の指示で戻した。判定と直しはアタリ以降の適所で効かせる）。
        全量棚卸し（頼んでいない物の棚卸し）も同じ扱いで、構図ラフでは数えて numbers に残し、
        件数と名前を知らせ文でも言うだけにし、崩れとして数えるのはアタリからにする
        （0.1.97 で土台・構図ラフにも効かせた分を戻した）"""
        req = checks.request(img, st["prompt"]) if req is None else req
        wt = pt.thumb_weight(img)
        flaws = _people(req) + _missing(req, lineart=True) + _extra(req) + _duplicates(req) + _fictional(req) + (["画面の重さが片寄っている"] if wt["weight_x"] > pt.WEIGHT_MOST else [])
        numbers_inv = len(_inventory(req))   # 棚卸しはラフ画では数えるだけ（崩れにするのはアタリから）
        inv_names = list(req.get("inventory") or []) if req.get("readable") else []
        numbers = dict(wt)
        readable = bool(req.get("readable"))
        # 部品が無くて読めない頼んだ物の検品は、描き直しても読めない。d_thumbs が例外の故障と同じ「描き直しても読めない」訳に入れる
        hopeless = [("request", str(req.get("reason")))] if _parts_missing(req) else []
        raw = st.get("base_raw")
        if only_draw or raw is None or not THUMB_SHAPE:
            numbers["inventory"] = numbers_inv   # 形を見ない経路でも、数えた件数は記録に残す（捨てない）
            _say_inventory(inv_names)
            return {"flaws": flaws, "numbers": numbers, "readable": readable, "hopeless": hopeless}
        unread = []
        bp = memo.get("base_parts")
        # 土台は骨組みや色を読むための参考。そこに物が写っていても、
        # ラフのストロークから消えた物を「描けた」に戻さない。
        saved = memo.get("rough_reference")
        reqb = saved[2] if saved is not None and saved[0] is raw and saved[1] == st["prompt"] else {}
        kind = subject_kind(st["prompt"], reqb if reqb.get("readable") else req)
        if not readable:
            unread.append("頼んだ物")
        if kind != "object" or not _explicit_scene(st["prompt"]):
            det = pt.detached(raw)   # 線だけのラフでは服のしわ・背景の線を離れた物と数えた
            if det.get("readable") and det["count"]:
                flaws.append(f"体から離れている物がある（{det['count']} 個）")
        hz = pt.horizon(raw)
        if hz.get("readable") and abs(hz["tilt"]) > pt.HORIZON_TILT_MOST:
            flaws.append(f"地平線が傾いている（{hz['tilt']} 度）")
        if kind in ("person", "face"):
            res = bp[3] if bp is not None and bp[0] is raw and bp[3] is not None else hands_of(raw, reqb.get("read"))
            if res.get("readable"):
                flaws += list(res.get("bad", [])) if kind == "person" else _face_bad(res)
                numbers.update({"hands": len(res.get("hands") or []), "feet": len(res.get("feet") or []), "faces": len(res.get("faces") or [])})
            else:
                unread.append("手・足・顔")
        if kind == "person":
            pts = base_points(raw)
            bal = pt.balance(raw)
            if bal.get("readable") and bal["balance"] > pt.BALANCE_MOST:
                flaws.append(f"重心が足の上に無い（{bal['balance']}）")
            full = "left_ankle" in pts and "right_ankle" in pts
            hd = pt.heads(pts, bal.get("height", 0)) if bal.get("readable") and full else None
            if hd is not None and not (pt.HEADS[0] <= hd <= pt.HEADS[1]):
                flaws.append(f"等身が外れている（{hd}）")
            pz, bd = checks.pose(raw), checks.body(raw, st["prompt"], tags=reqb.get("read"))
            flaws += (list(pz.get("bad", [])) if pz.get("readable") else []) + (list(bd.get("bad", [])) if bd.get("readable") else [])
            if not pz.get("readable"):
                unread.append("骨組みの比")
            if not bd.get("readable"):
                unread.append("体の形")
            else:
                # 説明の付かない領域は、棚卸しと同じくラフ画では数えて知らせるだけ（描き直さない）
                unx = (bd.get("unexplained") or {}).get("regions") or []
                numbers["unexplained"] = len(unx)
                _say_unexplained("構図ラフ", unx)
            numbers.update({"points": len(pts), "heads": hd})
        numbers["unread"] = unread
        numbers["inventory"] = numbers_inv   # 棚卸しで見つけた頼んでいない物の数（ラフ画では数えるだけ）
        _say_inventory(inv_names)
        return {"flaws": flaws, "numbers": numbers, "readable": readable, "hopeless": hopeless}

    told_missing: set = set()

    def _subject_unreadable(sc) -> bool:
        """題材の検品で、絵から読めなかった物を工程の読めなかった検品（checks.failures）に理由つきで足す。
        工程はそれを崩れとして直して確かめ直す（読めない絵は崩れとして扱う）。
        部品が無くて読めていない検品は絵の崩れではないので、工程を止めず、利用者に 1 度だけ知らせる"""
        for r in sc.get("missing_parts", []):
            if r not in told_missing:
                told_missing.add(r)
                say(f"この検品は部品が無くて読めていません（{r}）")
        got = [("subject", f"絵から読めません（{r}）") for r in sc.get("unreadable", [])]
        checks.failures.extend(got)
        return bool(got)

    def m_atari(img):
        # アタリの確かめは、旧「アタリ」「体の形」「顔・手・足の下描き」「服・髪・持ち物」を 1 つにした物。
        # 頼んだ物があるかの確かめ（request）は 1 回だけ呼び、結果を使い回す
        req = checks.request(img, st["prompt"])
        st["kind"] = subject_kind(st["prompt"], req)
        flaws = _people(req) + _missing(req, lineart=True) + _extra(req) + _duplicates(req) + _fictional(req) + _inventory(req)
        numbers = {"missing": len(_missing(req, lineart=True)), "extra": len(_extra(req)),
                   "duplicates": len(_duplicates(req)), "fictional": len(_fictional(req)), "inventory": len(_inventory(req))}
        if not prefer_quality and st["prompt"] != prompt and not can_fix:
            flaws.append("追加指示を反映できません（この模型は描き直し不可）")
        # どの種類でも見る物：地平線の傾き（画角）、背景、体から離れた物（位置ずれ）
        regions = []
        tilt_h = None
        hz = pt.horizon(img)
        if hz.get("readable") and abs(hz["tilt"]) > pt.HORIZON_TILT_MOST:
            flaws.append(f"地平線が傾いている（{hz['tilt']} 度）")
            tilt_h = hz["tilt"]
            numbers["horizon_tilt"] = hz["tilt"]
        flaws += _background_flaws(st["prompt"], req)
        if st["kind"] != "person":   # 人物以外の題材の検品（建物の縦線・窓・消失点、空と地面、車輪・足・物の数、文字、模様）
            from atelier.qc import subject_check
            sc = subject_check.phase_flaws(img, st["prompt"], req)
            flaws += sc["flaws"]
            regions += sc.get("regions", [])
            numbers.update(sc["numbers"])
            sc_unread = _subject_unreadable(sc)
        else:
            sc_unread = False
        if _kind() != "object" or not _explicit_scene(st["prompt"]):
            det = pt.detached(img)
            if det.get("readable") and det["count"]:
                flaws.append(f"体から離れている物がある（{det['count']} 個）")
                regions += [(b, "part") for b in det["boxes"]]
                numbers["detached"] = det["count"]
        if _kind() == "object":
            # 物・風景・人型でないロボットは、頼んだ物と画面の重さ（構図）だけを確かめる。顔・目・足を見る模型は使わない
            wt = pt.thumb_weight(img)
            numbers["weight_x"] = wt["weight_x"]
            if wt["weight_x"] > pt.WEIGHT_MOST:
                flaws.append("画面の重さが片寄っている")
            return {"flaws": flaws, "regions": regions, "numbers": numbers,
                    "missing": list(req.get("missing", [])) if req.get("readable") else [],
                    "fictional": list(req.get("fictional", [])) if req.get("readable") else [],
                    "tilt": tilt_h, "readable": bool(req.get("readable")) and not sc_unread}
        # 顔・目・足がある物（人・動物・人型ロボット・架空の生き物）は、重心と顔・目・足を見る
        pc = checks.points(img)
        pts = dict(pc.get("points") or {}) if pc.get("readable") else {}
        bal = pt.balance(img)
        if bal.get("readable") and bal["balance"] > pt.BALANCE_MOST:
            flaws.append(f"重心が足の上に無い（{bal['balance']}）")
        # 手・足の指は、色の無い線の絵では読めない（手の模型が手を見つけず、見つけても「手の色」で崩れにする。
        # 検証 46162261285 のラフで手 2 つとも読めない、線画で手の色の崩れ 4 件）。アタリが土台（色の絵）と同じ構図の
        # 間（アタリの直しで動かす・描き直す前）は、同じ構図の土台の色の絵で指を測る。アタリを動かした・描き直した後は、アタリそのもので測る
        # （読めない物は崩れのまま。崩れが無いとは扱わない）
        base_img = (st.get("base") or {}).get("image")
        same = base_img is not None and base_img.size == img.size and not st.get("atari_mended")
        bp = memo.get("base_parts") if same else None
        if bp is not None and bp[0] is base_img and bp[1] == st["prompt"] and bp[3] is not None \
                and bp[3].get("readable") and not bp[3].get("bad"):
            res = bp[3]   # 土台と同じ構図で、土台の計測（base_parts）に崩れが無かったときだけ、その結果を使い回す（同じ絵・同じ頼みを 2 度読まない。measure_base と同じ使い回しの型）。
            # 崩れのある計測は直しの起点なので使い回さず、従来どおり測り直す（直しが採用されれば atari_mended が立ち、以後はアタリその物を測る）
        else:
            res = hands_of(base_img if same else img, st.get("base_tags") if same else req.get("read"))
        faces = res.get("faces") or []
        if faces and faces[0].get("box"):
            st["face_box"] = faces[0]["box"]
        tilt = pt.eye_tilt(pts)
        if _is_person():
            # 人のときだけ、等身・骨組みの比・体の検品と、手の指・服の検品を使う
            # 等身は全身が写っているときだけ測れる。足首の点が無い構図（上半身だけなど）では
            # 人物の高さそのものが写っていないので、比を出しても意味が無く、直しでも直らない
            full = "left_ankle" in pts and "right_ankle" in pts
            hd = pt.heads(pts, bal.get("height", 0)) if bal.get("readable") and full else None
            if hd is not None and not (pt.HEADS[0] <= hd <= pt.HEADS[1]):
                flaws.append(f"等身が外れている（{hd}）")
            pz, bd = checks.pose(img), checks.body(img, st["prompt"], tags=req.get("read"))   # タグは頼んだ物の検品が読んだ物を使い回す（同じ絵を 2 度読まない）
            flaws += (list(pz.get("bad", [])) if pz.get("readable") else []) + (list(bd.get("bad", [])) if bd.get("readable") else [])
            flaws += list(res.get("bad", []))
            regions += list(handcheck.bad_regions(res))
            if bd.get("readable"):
                # 説明の付かない領域は件数を記録して知らせるだけにする。枠は直しに渡さない（崩れに数えない訳は _say_unexplained）
                unx = (bd.get("unexplained") or {}).get("regions") or []
                numbers["unexplained"] = len(unx)
                _say_unexplained("アタリ", unx)
            numbers.update({"heads": hd, "points": len(pts)})
            if not bd.get("readable") and bd.get("reason"):
                numbers["body_reason"] = bd["reason"]   # 体の検品が読めなかった訳（「検品できませんでした」だけでは原因を追えなかった）
            show = pz.get("map")
            note = "" if pz.get("readable") else pz.get("reason", "骨組みを読めませんでした")
            readable = bool(req.get("readable")) and bool(bal.get("readable")) and bool(pz.get("readable")) and bool(bd.get("readable")) and bool(res.get("readable")) and bool(pc.get("readable"))
        else:
            # 動物・人型ロボット・架空の生き物は、顔・目・足だけを見る。人の手の指・服・等身・骨組みの比は使わない
            # 顔・足の模型が読めたかどうかで、読めたことにする（手の模型は人専用で、動物には手が無いので読めなくて当たり前）
            face_ok = bool(res.get("readable")) or bool(faces) or bool(res.get("feet")) or bool((res.get("face") or {}).get("readable"))
            flaws += _face_bad(res)
            regions += [(b, k) for b, k in handcheck.bad_regions(res) if k in ("foot", "face")]
            numbers.update({"points": len(pts)})
            show = None
            note = ""
            readable = bool(req.get("readable")) and bool(bal.get("readable")) and face_ok
        if tilt is not None and tilt > pt.EYE_TILT:
            flaws.append(f"左右の目の高さがずれている（{tilt}）")
            if pt.face_box(pts):
                regions.append((pt.face_box(pts), "face"))
        st["points"], st["height"] = pts, bal.get("height", 0)
        numbers.update({"balance": bal.get("balance"), "eye_tilt": tilt, "bad": len(res.get("bad", []))})
        return {"flaws": flaws, "regions": regions, "numbers": numbers, "show": show,
                "missing": list(req.get("missing", [])) if req.get("readable") else [],
                "fictional": list(req.get("fictional", [])) if req.get("readable") else [],
                "note": note, "tilt": tilt_h, "readable": readable and not sc_unread}

    def remember_removed(item, mask):
        """アタリで消す直し（人数・物の重複）の囲みを覚える。土台の絵は直す前のままなので、下塗りがこの囲みの中を
        土台の色から塗り戻さないようにする"""
        if item not in ("人数", "物の重複") or mask is None:
            return
        from PIL import ImageChops
        mk = mask.convert("L")
        prev = st.get("removed")
        st["removed"] = mk if prev is None or prev.size != mk.size else ImageChops.lighter(prev, mk)

    def dust_origin(i):
        """ゴミの出どころの規則で「初めからあった印」とみなす絵。線画まではラフ（ラフにあった印はゴミに数えない）、
        清書から後は線画。清書から後もラフを基準にすると、構図ラフとアタリから写った線（中心線も）が
        「初めからあった印」として消されずに残った"""
        layers = st["layers"]
        if i > LATE_FROM and layers.get("線画") is not None:
            return layers["線画"]
        return None if i > LATE_FROM else layers.get("ラフ")

    def m_lines(img, i=LATE_FROM):
        m = pt.lines(img)
        flaws = []
        regions = []
        if m.get("readable"):
            if m["gap"] > pt.LINE_GAP_MOST:
                flaws.append(f"外の輪郭が途切れている（{m['gap']}）")
            if m.get("max_gap", 0) > pt.LINE_MAX_GAP_MOST:
                flaws.append(f"線が途中でずれている（途切れが {m['max_gap']}）")
            if m.get("weight") is not None and m["weight"] < pt.LINE_WEIGHT_LEAST and not m.get("strong"):
                flaws.append("線の強弱が無い（外の輪郭が細く薄い）")
        if prefer_quality and pt.line_like(img):
            # 前の工程や前の直しが残した段差。輪郭の途切れ（上の 2 つ）は絵全体の割合なので、一か所の食い違いが埋もれる。
            # つなげると確かめた物だけを崩れに数え、つなげない物は数だけを残す
            m["steps"] = line_steps.mend(img)[1]
            m["steps_left"] = len(line_steps.find(img)) - m["steps"]
            if m["steps"]:
                flaws.append(f"線に段差がある（{m['steps']} か所）")
        d = pt.dust(img, base=dust_origin(i))   # 出どころの規則: ラフ（清書から後は線画）にあった印はゴミに数えない（清書の消し方と物差しをそろえる）
        if d.get("readable") and d["count"]:
            flaws.append(f"ゴミがある（{d['count']} 個）")
            regions += [(b, "dust") for b in d["boxes"]]
        # パーツの検品は清書（この工程）までに済ませる（利用者の設計、2026-11-26）。
        # 線だけを測ると、アタリから持ち越した手・顔・頼んだ物の崩れが、測ってもいないのに
        # 「この工程の確かめで消えた」として外れてしまう。体の検品も同じ絵で測る
        body = m_atari(img)
        numbers = dict(body.get("numbers") or {})
        numbers.update(m)
        unread = {}
        if not m.get("readable"):
            unread["線の途切れ"] = "線の輪郭を読めません"
        if not d.get("readable"):
            unread["ゴミ"] = "ゴミを数えられません"
        if not body.get("readable"):
            # 体・手・足・顔の検品（アタリの検品一式）が読めなかった。線画の項目ではないので線画の確かめは読めたことにするが、
            # 読めなかったことは記録と知らせに出す（読めないのに「崩れなし」と出さない）。仕上げでもう一度測る
            unread["体・手・足・顔"] = body.get("note") or numbers.get("body_reason") or "体の検品が読めません"
        return {"flaws": flaws + list(body["flaws"]), "regions": regions + list(body.get("regions") or []),
                "numbers": numbers, "missing": body.get("missing", []), "show": body.get("show"),
                "note": body.get("note", ""), "tilt": body.get("tilt"), "unread": unread,
                "readable": bool(m.get("readable"))}

    def coat_colors(img):
        """人物（紙でない所）の 2% 以上を占める色の数（濃さのわずかに違う同じ色は 1 色。pt.color_count）。紙でない所が少なければ None"""
        return pt.color_count(img.convert("RGB"))

    def coat_blotches(img):
        eyes = pt.eye_boxes_on(img, st.get("points") or {}, person=_is_person())
        base_img = (st.get("base") or {}).get("image")
        if base_img is None or base_img is img or base_img.size != img.size:
            return pt.blotch_mask(img, protect_boxes=eyes)
        got = memo.get("coat_known")   # 土台の斑点は、同じ土台と同じ目の囲みでは 1 回だけ測る
        if got is None or got[0] is not base_img or got[1] != eyes:
            got = memo["coat_known"] = (base_img, eyes, pt.blotch_mask(base_img, protect_boxes=eyes)[0])
        return pt.new_blotch_mask(img, base_img, eyes, known=(got[2],))

    def mend_coat_blotches(img):
        """下塗りの斑点のうち、土台には無かった物だけを埋めた絵と、その囲み。土台が初めから持っている斑点は
        検品でも崩れに数えない（coat_base の分は差し引く）ので、直しでも消さない。
        土台と重なる斑点を消すと、土台の質感まで消して絵を変える。
        埋める色は土台の同じ所に近い色を選ぶ（暗い面の斑点を明るい面の色で埋めない。B-424）"""
        base_img = (st.get("base") or {}).get("image")
        eyes = pt.eye_boxes_on(img, st.get("points") or {}, person=_is_person())
        return pt.mend_blotches(img, base_img, protect_boxes=eyes, stop=stop)

    def coat_base():
        """土台の絵の、色の数・斑点の数・紙の色のままの割合。下塗りは土台の色から描き重ねた絵なので、
        土台が初めから持っている分は崩れに数えない。色の数 14・斑点 0・塗り残し 1 割の境は、白い紙の線画に
        色を置くベタ塗りの物差しで、影まで塗った絵（土台と同じ描き方の絵）では初めから超える
        （検証 46127844791 の 1 回描きの絵で、色 24・斑点 23。境を超えたとして色を寄せる直しを掛けると、
        絵が段の付いた塗りに変わり、壁に輪が出た）。同じ土台は 1 回だけ測る"""
        base_img = (st.get("base") or {}).get("image")
        if base_img is None:
            return {"colors": 0, "blotches": 0, "uncolored": 0.0}
        got = memo.get("coat_base")
        if got is None or got[0] is not base_img:
            got = (base_img, {"colors": coat_colors(base_img) or 0, "blotches": coat_blotches(base_img)[1],
                              "uncolored": pt.coverage_mask(base_img)[1]})
            memo["coat_base"] = got
        return got[1]

    def m_base(img):
        import numpy as np
        colors = coat_colors(img)
        if colors is None:
            return {"flaws": [], "readable": False, "numbers": {}}
        ref = coat_base()
        colored = pt.colored_share(img)
        mono = any(w in st["prompt"].lower() for w in ("monochrome", "greyscale", "grayscale", "lineart", "白黒", "モノクロ"))
        p = pt.parts(img)
        many = colors > max(COLORS_MOST, ref["colors"])
        if many and (off := pt.off_base_share(img, (st.get("base") or {}).get("image"))) is not None:
            many = off >= pt.COLOR_KIND_SHARE   # 土台のとおりの色なら、数え方の揺れで数が増えても散っていない
        flaws = [f"色が散っている（{colors} 色）"] if many else []
        regions = []
        b = pt.bleed(img, stage_aim())
        unread = {} if b.get("readable") else {"色のにじみ": "主役の形が読めず、にじみを測れません"}
        if b.get("readable") and b["share"] > pt.BLEED_MOST:
            flaws.append(f"色が紙にはみ出している（にじみ {b['share']}）")
            regions += [(box, "bleed") for box in b["boxes"]]
        numbers = {"colors": colors, "parts": None if p is None else int(len(set(np.unique(p).tolist()) - {0}))}
        if colored is not None:
            numbers["colored"] = colored
            if not mono and colored < pt.COLOR_SHARE_LEAST:
                # 色の数だけでは、灰色の濃淡も「色」として数えてしまい、色が付いていない絵が通る
                # （検証 #44 の最終絵: 色の数は 20 でも、色の付いた所は主役の 0.07 だけだった）
                flaws.append(f"色が付いていない（主役のうち色の付いた所 {colored}）")
        _bm, blotches = coat_blotches(img)
        if ref["colors"] or ref["blotches"] or ref["uncolored"]:
            numbers["base"] = dict(ref)   # 土台が初めから持っている分（この分は崩れに数えない）
        here = (st.get("base") or {}).get("image")
        if blotches > (0 if here is not None and here.size == img.size else ref["blotches"]):   # 土台があれば、数は新しい斑点だけ
            flaws.append(f"色に斑点がある（{blotches} 個）")   # 粒の物差し（grain）では塊の斑点は測れない。平らにした絵と比べて測る
            numbers["blotches"] = blotches
        base_img = (st.get("base") or {}).get("image")
        _cm, uncolored = pt.coverage_mask(img, base_img)   # 土台でも白い所は白く描いた物（塗り残しにしない）
        # 土台と比べられるときは、白く描いた物を初めから外して測るので、土台の紙の色の割合（白い服の分）を足した境は要らない。
        # 足したままだと、白い服の多い絵ほど本当の塗り残しを見逃す
        limit = COVERAGE_MOST if base_img is not None and base_img.size == img.size else max(COVERAGE_MOST, ref["uncolored"] + COVERAGE_MORE)
        if uncolored > limit:
            flaws.append(f"塗り残しがある（主役の {uncolored} が紙の色のまま）")
            numbers["uncolored"] = uncolored
            ys, xs = np.nonzero(np.asarray(_cm.convert("L")) > 0)
            if len(xs):
                regions.append(((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), "cover"))
        return {"flaws": flaws, "regions": regions, "readable": True, "numbers": numbers, "unread": unread}

    def m_light(img):
        lit = pt.light(img)
        st["light"] = lit
        flat = lit.get("readable") and abs(lit["dx"]) < 2 and abs(lit["dy"]) < 2
        if lit.get("readable"):
            say(f"光源を{lit['side']}{'上' if lit['dy'] < 0 else '下'}に決めました")
        return {"flaws": ["光の向きが決まらない（明るさが平たい）"] if flat else [], "numbers": lit, "readable": bool(lit.get("readable"))}

    def m_shadow(img):
        sh = pt.shadows(img, st.get("light") or {})
        # 暗い画素の左右比率は線画・髪・服の色にも左右されるため、影側が光側より明るいかだけを主に見る
        # （shade_share は濃い細部を影と混同して誤検出するので、矛盾の検品には使わない）
        flaws = [f"影が光より明るい（{sh['shade_minus_lit']}）"] if sh.get("readable") and sh["shade_minus_lit"] > 0 else []
        return {"flaws": flaws, "numbers": sh, "readable": bool(sh.get("readable"))}

    def m_tone(img):
        """明暗の工程の数字（影の側と光の側の明るさの差）。崩れには数えない"""
        sh = pt.shadows(img, st.get("light") or {})
        return {"flaws": [], "numbers": sh, "readable": True}

    def m_shine(img):
        # 水の光と葉のつやは、顔の有無に関わらず、頼みに水・葉の言葉があれば見る（風景の光・艶の検品）
        flaws, numbers, eyes = [], {"eye_max": []}, []
        unread = {}
        low = st["prompt"].lower()
        if _has_word(low, WATER_WORDS):
            wl = pt.water_light(img)
            if wl.get("readable"):
                numbers["water_spread"] = wl["spread"]
                if wl["spread"] < pt.WATER_LIGHT_LEAST:
                    flaws.append(f"水に光が無い（明るさの広がり {wl['spread']}）")
            else:
                unread["水の光"] = "頼みに水があるのに、絵の中に水の所を見つけられません"
        if _has_word(low, LEAF_WORDS):
            lg = pt.leaf_gloss(img)
            if lg.get("readable"):
                numbers["leaf_spread"] = lg["spread"]
                if lg["spread"] < pt.LEAF_GLOSS_LEAST:
                    flaws.append(f"葉につやが無い（明るさの広がり {lg['spread']}）")
            else:
                unread["葉のつや"] = "頼みに葉があるのに、絵の中に葉の所を見つけられません"
        if not _has_face():
            # 顔・目・足の無い物・風景は目の光の確かめを飛ばす（目は無い）
            return {"flaws": flaws, "numbers": numbers, "readable": True, "unread": unread}
        pts = points(img)   # 目の光は今の絵から読んだ座標だけで確かめる（古い目の位置で通さない）
        cl = pt.catchlights(img, pts, person=_is_person(), irises=irises_at(img.size))
        if cl.get("readable"):
            found = cl.get("found") or [False] * len(cl.get("boxes", []))
            flaws += [f"目の光が無い（{x}）" for x, f in zip(cl.get("eye_max", []), found) if f and x < pt.CATCHLIGHT]
            if any(found) and not all(found):
                # 片目だけ瞳を見つけられない目は、囲みの中の肌（明るさ 230 前後）を目の光と読んで通していた（本物の絵で片目 234）。
                # 読めない目を「光がある」にしない。両目とも瞳が無い絵（閉じた目・後ろ姿）は、光を置く瞳が無いので崩れにしない
                unread["目の光"] = f"瞳を見つけられない目があります（{sum(1 for f in found if not f)} つ）"
            # 絵の中の瞳が見つかった目は "eye"、体の点の当たりのままの囲みは "eye_guess"（前髪や眉に掛かっていることがある。
            # 光を置く直しは、当たりの囲みでは縁に触れない瞳らしい塊があるときだけ置く）
            eyes = [(b, "eye" if f else "eye_guess") for b, f in zip(cl.get("boxes", []), found)]
            numbers["eye_max"] = cl.get("eye_max")
            return {"flaws": flaws, "eyes": eyes, "numbers": numbers, "readable": True, "unread": unread}
        if _is_person():
            # 人の目は体の点で読めなければ、目の光は検品できない
            return {"flaws": flaws, "numbers": numbers, "readable": False, "unread": unread}
        # 動物・人型ロボット・架空の生き物は、人の体の点では目を読めない。アタリで読んだ顔の枠の上の半分（目の所）で、
        # 一番明るい画素を見る。顔の枠も無ければ、目の光の確かめは飛ばす（顔の検品が目を読んでいる）
        fb = st.get("face_box")
        if not fb:
            return {"flaws": flaws, "numbers": numbers, "readable": True, "unread": unread}
        lum = pt.luminance(img)
        x0, y0, x1, y1 = (int(v) for v in fb)
        eye_y1 = (y0 + y1) // 2   # 顔の上の半分が目の所
        part = lum[max(0, y0):max(0, eye_y1), max(0, x0):max(0, x1)]
        best = int(part.max()) if part.size else 0
        eye_box = (x0, y0, x1, eye_y1)
        if best < pt.CATCHLIGHT:
            flaws.append(f"目の光が無い（{best}）")
        eyes = [(eye_box, "face_top")]   # 目そのものの囲みではない。光の点は目の大きさの塊にだけ置く
        numbers["eye_max"] = [best]
        return {"flaws": flaws, "eyes": eyes, "numbers": numbers, "readable": True, "unread": unread}

    def m_rough_detail(img):
        """描き込みラフの検品: 鉛筆で描き込んだ線の数を記録するだけ（形・数はアタリで直しきり、線の途切れとゴミは線画と清書が見る）。
        崩れの項目を持たないので、計画に確かめる工程は並ばない（phase_items.PHASE_ITEMS の 3 番目が空）"""
        return {"flaws": [], "numbers": {"rough_detail_strokes": len(st.get("rough_detail") or ())}, "readable": img is not None}

    def m_detail(img):
        """ディテールの検品: 量と、影の締まりだけを見る。他の工程の検品一式は背負わない
        （線画がアタリの検品を背負って直しが膨らんだ事故の再発防止）。ゴミは数えるだけ
        （消すのは清書だけ。ディテール追加の後に消すと、足した表現まで消える）"""
        flaws, numbers = [], {}
        unread = {}
        dd = pt.detail_density(img)
        if dd.get("readable"):
            numbers["detail"] = dd["density"]   # 質感の量は記録だけ。薄いからと描き重ねると、絵を汚した
        entry = st.get("detail_entry")
        if entry is not None and entry.size == img.size:
            ns, nb = pt.new_specks(entry, img), pt.new_bumps(entry, img)
            numbers.update({"new_specks": ns, "new_bumps": nb})
            if ns > SPECKS_MOST or nb > SPECKS_MOST:
                flaws.append(f"ディテールで汚れが増えた（斑点 {ns}、ブツブツ {nb}）")
        else:
            # 比べる入り口の絵が無いと、増えた汚れは測れない。測れないのに「崩れなし」と出さない
            unread["ディテール"] = "ディテールの工程の入り口の絵が無く、増えた汚れを比べられません"
        sh = pt.shadows(img, st.get("light") or {})
        if sh.get("readable"):
            numbers["shade_minus_lit"] = sh["shade_minus_lit"]   # 影の向きと締まりは影の工程で直す。ここで描き直すと絵を汚した
        d = pt.dust(img)
        if d.get("readable"):
            numbers["dust"] = d["count"]
        # 読めたかは、この工程の項目（増えた汚れ）を測れたかで決める。質感の量・影・ゴミは記録だけの数字
        return {"flaws": flaws, "numbers": numbers, "readable": "ディテール" not in unread, "unread": unread}

    def surface_flaws(img, pts=None):
        """絵の面の崩れ（atelier/qc/picture_flaws.py）: 頼んでいない崩れた文字、画面の端の縦の筋、透けた脚、左右で違う目の色。
        前は物差しが無く、崩れのある絵が仕上げを「崩れは見つかりませんでした」で通っていた。
        線の絵（色の無い絵）では測らない。読めない物は unread に訳を入れて返す（読めないのに崩れが無いとは言わない）。
        測る物が絵に無い物（脚の写らない絵の透け、閉じた目・後ろ姿の目の色）と、部位分けの部品が無くて測れない物は、
        unread ではなく unmeasured に入れる。絵から読めなかったのではないので、残った崩れにすると、上半身の絵や目を閉じた絵が
        いつまでも完成にならない（目の光の検品も、両目とも瞳の無い絵は崩れにしない）。部品が無い検品は絵の崩れではないので、
        知らせだけ出す（題材の検品と同じ）"""
        from atelier.qc import picture_flaws as pf
        flaws, regions, numbers, unread, unmeasured = [], [], {}, {}, {}
        if pt.line_like(img):
            return flaws, regions, numbers, unread, unmeasured
        img = without_tone(img)
        if not pf.wants_text(st["prompt"]):
            tx = pf.stray_text(img)
            if tx.get("readable") and tx["boxes"]:
                flaws.append(f"署名のような崩れた文字がある（{len(tx['boxes'])} 行）")
                regions += [(b, "text") for b in tx["boxes"]]
                numbers["text_rows"] = len(tx["boxes"])
        sk = pf.edge_streaks(img, (st.get("base") or {}).get("image"))
        if sk.get("readable"):
            numbers["edge_streak"] = sk["share"]
            if sk["boxes"]:
                flaws.append(f"画面の端に縦の筋がある（{len(sk['boxes'])} か所、筋の割合 {sk['share']}）")
                regions += [(b, "streak") for b in sk["boxes"]]
        if _is_person():
            se = pf.see_through(img, pt.parts(img))
            if se.get("readable"):
                numbers["see_through"] = se["run"]
                if se["bad"]:
                    flaws.append(f"透けている所がある（脚の輪郭が背景に溶けている。縦 {se['run']} 画素）")
                    if se.get("box"):
                        regions.append((se["box"], "see_through"))
            else:
                (unmeasured if se.get("absent") or _parts_missing(se) else unread)["透け"] = se.get("reason", "透けを測れません")
            ec = pf.eye_colors(img, eyes_in_place(pts or {}, img.size), person=_is_person())
            if ec.get("readable"):
                numbers["eye_color_diff"] = ec["diff"]
                # 左右で違う目の色（heterochromia）を頼んだ絵では、色の違いは頼んだ通り
                if ec["bad"] and "heterochromia" not in st["prompt"].lower():
                    flaws.append(f"左右の目の色が違う（差 {ec['diff']}）")
                    regions += [(b, "eye_color") for b in ec.get("boxes", [])]
            else:
                (unmeasured if ec.get("absent") else unread)["目の色"] = ec.get("reason", "目の色を測れません")
        return flaws, regions, numbers, unread, unmeasured

    def m_finish(img):
        # 頼んだ物も仕上げで測る（仕上げは最後の検品。途中の工程や仕上げの直しで頼んだ物が
        # 消えても、ここで測らなければ「崩れは見つかりませんでした」のまま完成にできた）。
        # 測るのは頼んだ物の検品 1 回だけ。直しはしない（形・数はラフ画とアタリで
        # 直しきる決まり。後の工程で形を描き直すと色の絵を崩した）。見つけたら残った崩れにする
        req = checks.request(img, st["prompt"])
        miss, extra, dup, fict, inv = _missing(req), _extra(req), _duplicates(req), _fictional(req), _inventory(req)
        req_flaws = miss + extra + dup + fict + inv
        req_numbers = {"missing": len(miss), "extra": len(extra), "duplicates": len(dup),
                       "fictional": len(fict), "inventory": len(inv)}
        req_unread = {} if req.get("readable") else {"頼んだ物": req.get("reason", "頼んだ物の検品が読めません")}
        if req.get("readable") and req.get("unknown_unverified"):
            # タガーの知らない頼んだ物を、検出器が無くて確かめられなかった。崩れとは数えないが、描けたことにもしない。
            # 読めなかった項目として残し、利用者に知らせて完成にしない（前は誰も読まず、黙って完成になっていた）
            req_unread["架空の物"] = ("タガーが知らない物（" + "、".join(req["unknown_unverified"])
                                     + "）は、検出器が無く確かめられていません")
        req_missing = list(req.get("missing", [])) if req.get("readable") else []
        req_fictional = list(req.get("fictional", [])) if req.get("readable") else []
        sv = pt.shrink_view(img)
        flaws = []
        numbers = {"shrink": sv.get("contrast"), "asym": None}
        d = pt.dust(img)   # 仕上げではゴミを数えるだけ（消すのは清書だけ。都度のゴミ消しが線やディテールを壊す）
        numbers["dust"] = d["count"] if d.get("readable") else None
        regions = []
        if not _has_face():
            # 顔・目・足の無い物・風景は、手・足・顔・体の崩れの確かめを飛ばす。縮めて見るだけ
            if sv.get("readable") and sv["contrast"] < pt.SHRINK_CONTRAST:
                flaws.append(f"縮めると主役が目立たない（{sv['contrast']}）")
            # 車・物の検品（タイヤの丸み・左右対称・遠近の収束）。車の言葉があればタイヤと対称、遠近は線があれば見る
            low = st["prompt"].lower()
            unmeasured = {}
            if _has_word(low, CAR_WORDS):
                from atelier.machine import wheels
                tr = wheels.check(pt.luminance(img), front=_has_word(low, FRONT_WORDS))
                if tr["readable"]:
                    numbers["tire_round"] = tr["worst"]
                    flaws += [said for said, _box in tr["flaws"]]
                    regions += [(box, "tire") for _said, box in tr["flaws"]]
                else:   # 部品が無い・車輪が絵に見つからない。絵の崩れではないので、見ていないことだけを知らせる
                    unmeasured["タイヤの丸み"] = tr.get("reason") or "絵に車輪が見つかりません"
                sy = pt.mirror_symmetry(img)
                if sy.get("readable"):
                    numbers["sym_iou"] = sy["iou"]
                    if _has_word(low, FRONT_WORDS) and sy["iou"] < pt.SYMMETRY_IOU_LEAST:
                        flaws.append(f"左右対称でない（鏡像の重なり {sy['iou']}）")
            vn = pt.vanishing(img)
            if vn.get("readable"):
                numbers["vanish_angle"] = vn["angle"]
                if vn["angle"] < pt.VANISH_ANGLE_LEAST:
                    flaws.append(f"遠近の収束が無い（線の角度の差 {vn['angle']} 度）")
                    if vn.get("box"):
                        regions.append((vn["box"], "perspective"))
            from atelier.qc import subject_check
            sc = subject_check.phase_flaws(img, st["prompt"])
            flaws += sc["flaws"]
            regions += sc.get("regions", [])
            numbers.update(sc["numbers"])
            sf, sr, sn, su, sq = surface_flaws(img)
            flaws += sf
            regions += sr
            numbers.update(sn)
            flaws += req_flaws
            numbers.update(req_numbers)
            # 全画面の風景・物は紙の縁が無く、縮めて見るが読めない。ゴミ・タイヤ・対称・遠近の検品が回っていれば、仕上げは読める。
            # 題材の検品が絵から読めない・部品が無いときだけ読めないにする（理由は checks.failures に入り、工程が扱いを分ける）
            return {"flaws": flaws, "regions": regions, "numbers": numbers, "missing": req_missing, "fictional": req_fictional,
                    "readable": not _subject_unreadable(sc) and bool(req.get("readable")), "unread": {**su, **req_unread},
                    "unmeasured": {**unmeasured, **sq}}
        res = hands_of(img, st.get("base_tags"))
        body = checks.body(img, st["prompt"], tags=st.get("base_tags")) if _is_person() else {"readable": True, "bad": []}
        if not body.get("readable") and body.get("reason"):
            numbers["body_reason"] = body["reason"]   # 体の検品が読めなかった訳を残す（「検品できませんでした」だけでは原因を追えなかった）
        pz = checks.pose(img) if _is_person() else {"readable": True, "bad": []}   # 仕上げの項目にある骨組みの比も、実際に測る（測らずに通さない）
        pts = points(img)
        face = pt.face_box(pts) or st.get("face_box")
        fv = pt.flip_view(img, face) if face else {"readable": False}
        if _is_person():
            flaws += list(res.get("bad", [])) + (list(body.get("bad", [])) if body.get("readable") else []) + (list(pz.get("bad", [])) if pz.get("readable") else [])
            regions += list(handcheck.bad_regions(res))
        else:
            # 動物・人型ロボット・架空の生き物は、顔・目・足だけを見る。人の手の指・体は使わない
            flaws += _face_bad(res)
            regions += [(b, k) for b, k in handcheck.bad_regions(res) if k in ("foot", "face")]
        flaws += req_flaws
        numbers.update(req_numbers)
        if sv.get("readable") and sv["contrast"] < pt.SHRINK_CONTRAST:
            flaws.append(f"縮めると主役が目立たない（{sv['contrast']}）")
        if fv.get("readable") and fv["asym"] > pt.FLIP_MOST:
            flaws.append(f"反転すると顔が片側に歪んで見える（{fv['asym']}）")
        numbers["asym"] = fv.get("asym")
        sf, sr, sn, su, sq = surface_flaws(img, pts)
        flaws += sf
        regions += sr
        numbers.update(sn)
        if _is_person():
            return {"flaws": flaws, "regions": regions, "numbers": numbers, "unread": {**su, **req_unread}, "unmeasured": sq,
                    "missing": req_missing, "fictional": req_fictional,
                    "ghost_hands": [{"box": h["box"], "angle": h["angle"],
                                     "only": all("指の間に薄い指" in f for f in h.get("bad", ()))} for h in res.get("hands", ())
                                    if h.get("box") and h.get("angle") is not None and not h.get("unreadable")
                                    and any("指の間に薄い指" in f for f in h.get("bad", ()))],
                    "face_box": face,
                    "readable": bool(res.get("readable")) and bool(body.get("readable")) and bool(pz.get("readable")) and bool(pts)
                    and bool(sv.get("readable")) and bool(fv.get("readable")) and bool(req.get("readable"))}
        # 動物・人型ロボット・架空の生き物は、顔・足の模型が読めたかどうかで、読めたことにする。人の体の点は要らない
        face_ok = bool(res.get("readable")) or bool(res.get("faces")) or bool(res.get("feet")) or bool((res.get("face") or {}).get("readable"))
        return {"flaws": flaws, "regions": regions, "numbers": numbers, "unread": {**su, **req_unread}, "unmeasured": sq,
                "missing": req_missing, "fictional": req_fictional, "face_box": face,
                "readable": bool(sv.get("readable")) and face_ok and bool(req.get("readable"))}

    # 清書（4）は線画と同じ物差し（m_lines）で測り、線画と同じ項目を扱う（線画だけの頼みの線の仕上げと同じ。新しい検品は足さない）
    def m_clean(img):
        return m_lines(img, LATE_FROM + 1)   # 清書（線の仕上げ）のゴミは、線画を出どころの基準にして数える

    measurer = [m_purpose, m_thumbs, m_atari, m_rough_detail, m_lines, m_clean, m_base, m_light, m_detail, m_shadow, m_tone, m_shine,
                m_finish]
    # 工程ごとの検品が実際に測っている項目。測っていない項目の崩れを、その工程の確かめで
    # 「消えた」ことにしない（持ち越した崩れが黙って外れる事故の再発防止）
    atari_covers = ["人数", "頼んだ物", "物の重複", "架空の物", "画角", "背景", "位置ずれ", "画面の重さ", "重心と等身", "骨組みの比", "手", "足", "顔"]
    covers = [["頼み"],
              ["人数", "頼んだ物", "物の重複", "架空の物", "画面の重さ", "重心と等身", "骨組みの比", "手", "足", "顔", "位置ずれ", "画角"],
              atari_covers,
              [],   # 描き込みラフ: アタリで決めた形と数の上に鉛筆で描き込むだけ。形・数の確かめはアタリまで、線の確かめは線画と清書
              # 線画が扱うのは、線の事だけ（途切れとゴミ）。構図の項目（背景・位置ずれ・
              # 等身・骨組み・画面の重さ・人数）はアタリの仕事、パーツ（手・足・顔・頼んだ物）の
              # 直しはアタリと仕上げの仕事。線画はただのスタートラインで、ここで完成にしようと
              # しない（利用者の指摘）。測ること自体は状態の把握に使うが、直すのは適所でだけにする。
              # 例外は画角: 線画の検品（m_lines）も地平線の傾きを測っていて、大きく傾いた物は回して
              # 直せないので、queue_fix がラフ画と土台からの描き直し（適所）へ送る。扱う項目に
              # 入っていないと、見つけた傾きに確かめる工程すら作られず、黙って捨てられていた
              ["線の途切れ", "ゴミ", "画角"],
              # 清書: 線画と同じ項目に、清書が付ける線の強弱を足す（phase_items の清書と同じ）。前は清書の確かめに線の強弱があるのに
              # 測っている項目に入れず、確かめ直しで直ったと分かっても持ち越した崩れが外れず、出口で「残った崩れ」になってから黙って消えた
              ["線の途切れ", "ゴミ", "画角", "線の強弱"],
              ["色の差", "色のにじみ", "斑点", "塗り残し", "色の薄さ"],
              ["光の向き"],
              ["ディテール", "影の締まり"],   # 細部（項目の名前は前のディテールのまま。phase_items の項目と同じ名前）
              ["影"],
              [],   # 明暗: 測るのは明るさの差だけで、崩れには数えない（影の向きは影の工程で確かめる）
              ["目の光", "水の光", "葉のつや"],
              # 仕上げは、形・数の項目（人数・骨組みの比など）は直さない（新しく出た物は工程の出口の
              # shape_guard で、崩した工程の出力を採らない形で扱う）。ただしパーツ（手・足・顔）は
              # 囲みの中だけを直す小さな直しなので、仕上げでも直す（利用者の規則: パーツの直しは
              # アタリと仕上げでやる）。m_finish は手・足・顔を実際に測って枠も返している。
              # 頼んだ物・物の重複・架空の物も仕上げで測る（m_finish が頼んだ物の検品を呼ぶ。
              # 最後の検品で測らなければ、途中で消えた頼んだ物に誰も気付かない）。直しはしない
              # （形・数はアタリまで）ので、見つけたら残った崩れにして完成にしない
              ["反転して見る", "縮めて見る", "タイヤの丸み", "左右対称", "遠近の収束", "文字", "端の筋", "透け", "目の色", "手", "足", "顔",
               "頼んだ物", "物の重複", "架空の物"]]
    if line_art:
        # 線の仕上げ（工程 5）は、線画と同じ物差しで測り、線画の項目に線の強弱を足して扱う
        measurer = measurer[:5] + [m_clean]
        covers = covers[:5] + [covers[LATE_FROM] + ["線の強弱"]]
    elif prefer_quality:
        # Pro の線画で見つけた途切れとゴミは、清書で直す・確かめる物として知らせる（線画では直さない）
        covers[LATE_FROM] = [it for it in covers[LATE_FROM] if it not in ("線の途切れ", "ゴミ")]
        # 形・数は線画で確かめて直しきる（m_lines は体の検品 m_atari で形・数を測っている）。清書は形を直さない
        covers[LATE_FROM] = list(dict.fromkeys([*covers[LATE_FROM], *LINE_SHAPE_ITEMS, "線の段差"]))
        covers[LATE_FROM + 1] = [*covers[LATE_FROM + 1], "線の段差"]
    assert len(measurer) == n and len(covers) == n
    PARTS = ("手", "足", "顔")
    if prefer_quality and not only_draw and not line_art:
        # Pro の色の工程（下塗りから仕上げの前まで）でも手・足・顔を測り、崩れはその工程の中で囲みだけを描き直して直す
        # （工程の手本を裏で直し、直した手本を窓の筆に渡す。筆は変わった所だけを塗り直す）。前はパーツをアタリと仕上げでしか
        # 直さず、仕上げの直しは囲みを土台へ戻すだけで、土台からある 6 本指の手が清書から仕上げまで通った（B-456）。
        # 線画・清書も同じにし、線の絵そのものの手の指を数える。線の検品（m_lines）の体の検品は、アタリを動かす前なら土台の
        # 色の絵の手を測るので、線の絵の囲みを描き直しても確かめ直しが変わらず、直しが進まないまま残った崩れになる。そこで線の工程は
        # 体の検品の手・足・顔の崩れと枠を、線の絵を測った物に置き換える（数えられない手は「手の形が読めない」の崩れのまま）
        def with_parts(m, own=False):
            def run(img):
                res = m(img)
                if not _is_person() or img is None:
                    return res
                from atelier.person import hand_check as handcheck
                hr = without_look_alikes(img, hands_of(img, st.get("base_tags")))
                if own:
                    hr = hands_through_base(img, hr)
                res = dict(res)
                if hr.get("on_base"):
                    res["on_base"] = hr["on_base"]
                flaws = list(res.get("flaws") or [])
                regions = list(res.get("regions") or [])
                if own:
                    flaws = [f for f in flaws if items.item_of(f) not in PARTS]
                    regions = [r for r in regions if r[1] not in ("hand", "foot", "face")]
                res["flaws"] = list(dict.fromkeys(flaws + [f for f in hr.get("bad", []) if items.item_of(f) in PARTS]))
                res["regions"] = regions + list(handcheck.bad_regions(hr))
                if not hr.get("readable"):
                    unread = dict(res.get("unread") or {})
                    unread.setdefault("手", hr.get("reason") or "手を読めませんでした")
                    res["unread"] = unread
                return res
            return run
        for j in range(LATE_FROM, n - 1):
            measurer[j] = with_parts(measurer[j], own=j < names.index("下塗り"))
            covers[j] = list(dict.fromkeys([*covers[j], *PARTS]))

        def with_seams(m):
            """前の直しの囲みの縁に、線の食い違いが残っていないかも測る。直したときに確かめても、線を引き直す工程や塗りの工程が
            別の形で続けると食い違いが出る。工程ごとの検品は絵全体の数なので、一か所の食い違いが埋もれた"""
            def run(img):
                res = m(img)
                spots = [p for _seam, found in seam_slips(img) for p in found]
                if spots:
                    res = {**res, "flaws": [*(res.get("flaws") or []), f"直しの縁で線がずれている（{len(spots)} か所）"]}
                if img is st.get("image"):   # 試しの絵（採るかを比べている途中の物）は覚えない
                    keep_good(img)
                return res
            return run
        for j in range(LATE_FROM, n):
            measurer[j] = with_seams(measurer[j])
            covers[j] = [*covers[j], "直しの縁"]

    def measure(i, fresh=False):
        """工程 i の見る物を今の絵で測る。同じ絵・同じ言葉なら測り直さない（確かめる工程が項目ごとに同じ結果を読む）"""
        img = st.get("image")
        got = memo["measured"].get(i)
        if not fresh and got is not None and got[0] is img and got[1] == st["prompt"] and "by_item" in got[2]:
            return got[2]
        # ラフ画は選ぶときに測った結果を使う（同じ絵を 2 度測らない）
        if got is not None and got[0] is img and got[1] == st["prompt"] and not fresh:
            res = got[2]
        else:
            before_failures = len(checks.failures)
            res = measurer[i](img)
            # この計測の間に部品不足・例外で読めなかった検品（理由つき）。検品が動いて
            # 「読めない」と返した物はここには入らない（そちらは絵を直せば読めることがある）
            new_failures = checks.failures[before_failures:] + list(res.get("hopeless") or [])   # 部品が無いと返した検品（m_thumbs）も
            if new_failures and not res.get("readable"):
                res["unreadable"] = new_failures
        flaws = list(res.get("flaws", []))
        if not res.get("readable") and items.UNREADABLE not in flaws:
            flaws.append(items.UNREADABLE)   # 読めない絵は崩れとして扱う
        res["flaws"] = flaws
        res["by_item"] = items.split(flaws)
        res["covers"] = covers[i]   # この工程の検品が実際に測っている項目
        res["unread"] = dict(res.get("unread") or {})   # 項目ごとの「読めなかった」訳。読めない項目を「崩れなし」にしない
        memo["measured"][i] = (img, st["prompt"], res)
        return res

    # 計画と記録
    saved = pausekeep.state(pause_key) if (pause_key and resume) else None
    if pause_key and resume and not (isinstance(saved, dict) and "plan" in saved):
        raise pausekeep.Paused("途中保存の工程が読めないため、再開できません。途中保存を残しました", pause_key)
    mend_before: dict = {}
    moved: set = set()   # 前の確かめから後に、絵を変えた直しのあった工程と項目の組。空振りだけの間は進みを比べない
    if saved and "plan" in saved:   # 一時停止した工程から続ける。済んだ工程の絵と記録はそのまま使う
        read_old_names(saved)   # 前の名前（OLD_NAMES）で残した途中保存も、今の名前の工程として続ける
        read_old_phases(saved, names)   # 清書の工程が無かった版の途中保存も、工程を名前で合わせて続ける
        plan = Plan.load(names, HIDDEN, saved["plan"])
        final, history, entry, visits = saved["final"], saved["history"], saved["entry"], saved["visits"]
        backs, total, fixes = saved["backs"], saved["total"], saved["fixes"]
        tries, passed_over, phase_left = saved["tries"], saved["passed_over"], saved["phase_left"]
        remaining = dict(saved.get("remaining") or {})
        mend_before.update(saved.get("mend_before") or {})
        moved.update(saved.get("moved") or ())
        st.clear()
        st.update(saved["st"])
        if guide_base is None and reference is None and saved.get("guide"):
            # 手本のラフ・参考画像。土台を描く前に止まった回が、手本を渡さずに別の絵の土台を描いた
            guide_base, guide_strength, reference, ref_scale = saved["guide"]
        if saved.get("asked") and answer is not None:   # 止めて聞いた工程に、窓で選んだ答えを渡す（一度だけ）
            given = [answer]
            ask = lambda *_a: given.pop() if given else None   # noqa: E731
        j, nn = plan.number()
        at_step = plan.current()   # 最後の検品の途中で残した件は、残りの工程が無い
        say(f"一時停止した工程 {j}/{nn}「{plan.label(at_step) if at_step else '最終検品'}」から続けます")
        painter.ready.extend(saved.get("drawn") or ())
    else:
        saved = None
        plan = Plan.initial(names, draws, HIDDEN, items_by_phase=items_by_phase, extra_by_phase=extra_by_phase)
        final, history, entry, visits = {}, [], {}, [0] * n
        backs, total, fixes = 0, 0, 0
        tries: dict = {}          # (工程, 項目) ごとの、直しの強さの段（手を替えた回数）
        passed_over: list = []    # 利用者が「このまま進む」を選んだ崩れ
        remaining: dict = {}      # 直らずに次の工程へ持ち越した崩れ（項目ごと）。あとの確かめで消えたら外す
        phase_left: dict = {}     # 工程ごとの、項目ごとの残った崩れ
    if st.get("ink_first"):
        # Keep the established IDs and skip both phases rather than
        # misreporting them as completed or inserting them again on retry.
        items_by_phase = {**(items_by_phase or {}), 1: [], 2: [], 3: []}
        covers[LATE_FROM] = list(dict.fromkeys([*covers[LATE_FROM], *covers[2]]))
        if saved is None:
            plan.steps = [step_ for step_ in plan.steps if step_["phase"] not in (1, 2, 3)]
    asked = None
    resumed = saved is not None and not saved.get("between")   # 途中で止めた工程の続きか（工程の区切りで止めた回は、次の工程に新しく入る）
    # 部品不足・例外で読めなかった検品の理由のうち、直しを 1 度試した物。同じ理由で
    # 読めないままなら、それ以上は絵を直さない（検品の故障は絵を直しても直らない）
    unreadable_hopeless: set = set()
    # 工程と項目の組（tkey）ごとに、絵を変えたのに崩れの重さが下がらなかった直しの回数。重さが下がれば数え直す。
    # 工程をまたいで持ち越さない（工程に入るたびに phase_row が、その工程の分を消す）
    no_progress: dict = {}
    best: dict = {}   # 工程と項目の組ごとの、それまでで一番軽い崩れの重さ（進んだかどうかを比べる相手）
    # アタリで実際に直しをかけた構成の項目。アタリで手を尽くした構成を、線画以降で
    # 振り直すと清書した線まで壊れ、崩れの顔ぶれが変わり続けて直しが終わらない
    # （検証 #27 の監査）。アタリで直していない（初めて見つかった）欠けはこの限りではない
    composition_mended: set = set()
    part_tried: list = []   # 手・足・顔を描き直した所と回数（[種類, 絵の大きさに対する割合の枠, 回数, 元の絵で採らなかった強さ]）。アタリから仕上げまで通して数える
    atari_live: dict = {}   # 画面へ渡したアタリの線（raw: 測った元の絵、lines、rec）。止めて続けた回も、この線から続ける
    judged_hands: list = []   # 判定（Checks.hand_change）がはっきり良いと言って採った手の、絵の大きさに対する割合の枠
    round_low: list = []        # 仕上げの直しを足すと決めた回ごとの、残った崩れの重さの基準（_round_weight）。PROGRESS_MIN 以上軽くなった回だけ下げる
    round_seen: set = set()     # その回までに残っていた崩れ（測った数字を含む文）の組。同じ組がまた出たら、次の回も同じになる
    cleared: dict = {}          # 直したあとに崩れが消えた（読めなくなった回も含む）数え（工程と項目の組ごと）。消えては戻る検品の揺れで、直しを終わりなく足さない
    round_open = [None]         # again が重さを足したあと、直しの工程をまだ足し終えていない（この間に止めたら、足した重さを取り消す）
    round_best: dict = {}       # 一番軽かった回の絵と残った崩れ。直しを足して重くなったら、この絵に戻して終える
    polished: dict = {}   # 原画の高画質の計算。src: 始めたときの原画、best: 採った所まで、left: 種を替えて描き直す囲み、tries、done、log
    stage_made: dict = {}   # 線の工程（アタリ・線画・清書）を描いたときに模型が返した絵。最後の検品のあとの描き直し（mend_layer）が使う
    if saved:   # 直しの数えも続ける。空から数え直すと、手を尽くした崩れをもう一度始めの強さから描き直した
        counts = saved.get("counts") or {}
        stage_made.update(saved.get("stage_made") or {})
        no_progress.update(counts.get("no_progress") or {})
        best.update(counts.get("best") or {})
        composition_mended.update(counts.get("composition_mended") or ())
        unreadable_hopeless.update(counts.get("unreadable_hopeless") or ())
        part_tried.extend(counts.get("part_tried") or ())
        judged_hands.extend(counts.get("judged_hands") or ())
        atari_live.update(saved.get("atari_live") or {})
        round_low.extend(counts.get("round_low") or ())
        round_seen.update(counts.get("round_seen") or ())
        cleared.update(counts.get("cleared") or {})
        round_best.update(saved.get("round_best") or {})
        polished.update(saved.get("polished") or {})

    def counts_now():
        """直しの数えの控え。工程の途中で止めたら、工程に入ったときの数えを残す（続きはその工程を入り口からやり直す）"""
        return copy.deepcopy({"no_progress": no_progress, "best": best, "composition_mended": composition_mended,
                              "unreadable_hopeless": unreadable_hopeless, "part_tried": part_tried,
                              "judged_hands": judged_hands, "round_low": round_low,
                              "round_seen": round_seen, "cleared": cleared})

    def tkey(i, item):
        return f"{i}:{item}"

    def progress(state, left=()):
        """止めたときに窓が読む今の状態。裏の糸が止められて返りが無くても、ここから止めた所までの絵と崩れを出す"""
        rows = [final[k] for k in sorted(final, key=int) if final.get(k) is not None]
        cur = plan.current()
        j, nn = plan.number()
        # 書きかけの中身を窓に読ませない。窓は「止める」を押した所でこのファイルを読み、裏の糸は止められた所で
        # progress("stopped") を書く。そのまま上書きすると、窓が空や途中までの JSON を読んで止めた所までの絵を置けなかった
        # （混んだ機械で 3 回に 1 回。偽の描き手の 1 回の描画で、読み 39279 回のうち 2483 回が途中の中身だった）。
        # 別の名前に書き終えてから置き換える（os.replace は同じ置き場の中で一度に置き換わる）
        f, tmp = keep / "progress.json", keep / "progress.json.tmp"
        try:
            tmp.write_text(json.dumps(
                {"state": state, "phase": names[cur["phase"]] if cur else names[-1], "step": plan.label(cur) if cur else "",
                 "no": j, "total": total, "need": nn, "left": list(left),
                 "images": [r["image"] for r in rows if r.get("image")], "names": [r["phase"] for r in rows if r.get("image")],
                 "image": next((r["image"] for r in reversed(history) if r.get("image")), None) or stop_under[0],
                 # キャンバスの見えている絵にそろえてよい最後の絵。ラフ画とアタリの絵は線のレイヤーの線そのもの（鉛筆と色鉛筆の
                 # ストローク）なので入れない。入れると、アタリで止めた回に色鉛筆の線が「線画」のレイヤーに写り、ラフ画とアタリが隠れた
                 "canvas_image": next((r["image"] for r in reversed(history)
                                       if r.get("image") and r.get("phase") not in SKETCH_PHASES), None)},
                ensure_ascii=False, default=str), encoding="utf-8")
            os.replace(tmp, f)   # Windows で窓が読んでいる最中なら PermissionError（OSError）になり、前の読める中身が残る
        except OSError:
            pass

    # 工程の絵がまだ 1 枚も無いうちに止めたとき、止めた所までの絵として窓に渡すラフ画（d_thumbs がストロークで描いた絵を書く）。
    # ラフ画の線作りと検品を待つ間に止めると、止めた所までの絵が無くなり、隠したレイヤーも置かれなかった
    stop_under = [None]
    brush_left = [False]   # 筆を待たない絵（go_on）を渡したあと、まだ筆の描き終わりを待っていない
    shown_last = [None]   # 前に窓へ渡した絵の (レイヤー, 大きさ, 形式, 画素)。変わらなかった直しの絵を続けて渡さない
    shown_layers = set()   # この回で絵を渡したレイヤー。描く工程で絵がほとんど変わらなくても、その工程のレイヤーは 1 度立てる
    mend_shown: set = set()   # 確かめ直しで採った直しの絵を窓へ渡した工程。出口で戻したときに戻した絵を渡すのに使う

    def own_layer(i):
        """工程 i の絵を引数の layer なしで渡したときに置かれるレイヤー"""
        return layer_of(names[i])

    def line_kept_at_exit(i):
        """今の絵が、工程の出口の線の見張り（line_guard）を通るか。比べられないときは通るとする（見張りも何もしない）"""
        got = line_drop(i)
        return got is None or got[1] >= got[0] - LINE_KEPT_DROP

    toned: list = []      # この回でトーンを貼らせたか
    ahead: dict = {}      # 裏が原画を直している間に、筆へ先に渡した工程の絵（レイヤー → (絵の見分け, 絵)）
    foreseeing = [False]  # 筆の先の仕事をしているか
    atari_key = [None]    # 最後に渡したアタリの線の見分け
    unseen: list = []     # 筆が描き終えたとまだ確かめていない絵。止めたら途中保存に残し、続きの初めにもう一度渡す
    brush_waits: list = []   # 裏が筆を待った所と秒（phases.json の "brush_waits"）

    def await_brush():
        """渡した絵を、窓の筆が全部描き終わるまで待つ。検品と工程の出口の前に呼ぶ（工程の検品は、描き終わった絵に行う）"""
        if not apart or not unseen:
            return
        from PIL import Image
        t0, last = time.time(), unseen[-1]
        done = Image.new("RGB", last["image"].size, "white")
        done.info[PHASE_TAG] = {"phase": names[last["phase"]], "layer": shown_last[0][0], "draw_on_layer": True, "wait_only": True}
        on_preview(done)
        unseen.clear()
        brush_left[0] = False
        brush_waits.append({"phase": names[last["phase"]], "seconds": round(time.time() - t0, 2)})

    def only_adds(was, now):
        """今の絵 now が、先に渡した絵 was の線を 1 本も消さず、線を足すだけか（窓の筆が、引いた線を残して続きを引ける）"""
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.stroke_marks import dilate
        return was.size == now.size and not (target_ink(was) & ~dilate(target_ink(now), 1)).any()

    def still_to_draw(i, lay=None):
        """このあと筆が描く工程の数（原画の直しが済む前に進める物、済んでから始まる物）。もう見せた工程は数えない"""
        from atelier.paint import tone_layer
        lines = sum(n in AHEAD and n != lay and n not in shown_layers for n in names[i:])
        tone = apart and "清書" in names and not toned and lay != tone_layer.UNDER_LINES   # トーンを貼る回だけ（lay_tone と同じ条件）
        return lines + int(tone), sum(n in COLOURS for n in names[i + 1:])

    def show_phase(img, i, layer=None, strokes=None, *, pending_save=False, back=False, split_next=False, go_on=False, line_mend=None, added=None):
        """構図ラフ・アタリ・線画から先の工程の絵を窓に渡す。印の layer は、窓が描くレイヤー（構図ラフ・アタリ・線画・清書・塗り）、
        tool は窓の筆の画材（tool_of）。渡すのは工程の絵そのもの（線画は薄いラフを敷く前の線）で、土台・拡散の途中の絵は渡さない。
        アタリのレイヤーには色鉛筆の線（layer="アタリ" で d_atari の lines）だけを渡し、アタリの工程の鉛筆の下描き
        （次の線画の土台。アタリの直しの絵も）は渡さない。前は下描きを構図ラフのレイヤーへ渡し、窓が同じ種類の絵として
        構図ラフのレイヤーの中身を替えたので、構図ラフの工程の絵がレイヤーに残らなかった（工程ごとに新しいレイヤーに描く設計に反した）。
        色鉛筆の線が作れなかった回（土台が無い）だけは、下描きをアタリのレイヤーに渡す（アタリのレイヤーを空にしない）。
        前に渡した絵と画素が同じ絵（絵の変わらなかった直し）は渡さない。同じ絵を筆で描き直して見せない"""
        if names[i] == "アタリ" and (layer != "アタリ" or not strokes):
            return  # 内部で使う鉛筆の下描きをアタリの色鉛筆の線として渡さない
        if layer == "アタリ" and shown_layers.intersection(("線画", "清書", "塗り")) and not (line_mend and "線画" in ahead and "清書" not in ahead):
            return  # 先の工程が見えている間は、構図の補助線を描き直さない（線画を先に引き始めた回の、直した所の線だけは替える）
        if "清書" in ahead and names[i] in ("構図ラフ", "描き込みラフ") and not foreseeing[0]:
            return  # 清書を先に引いた回は、もう隠れている下描きを描き直さない
        if on_preview is not None and i >= names.index(SHOW_FROM) and names[i] not in NO_PREVIEW:   # 見せる工程の絵だけを、描けたら筆で見せる
            try:
                lay = layer or own_layer(i)
                # 同じ画素でもレイヤーが違えば渡す（清書が線画とほぼ同じ線でも、清書のレイヤーは立てる）
                key = (lay, img.size, img.mode, img.tobytes())
                went = ahead.pop(lay, None) if not foreseeing[0] else None
                if went is not None and went[0] == key or apart and lay == "アタリ" and atari_key[0] == key:
                    return   # 筆の先の仕事で渡してある絵と、あとの工程を先に渡したあとの、同じアタリの線
                if key == shown_last[0]:
                    if go_on or apart or not brush_left[0]:
                        return
                    # 筆を待たずに渡した絵のまま工程が終わった。描き直させずに、筆が引き終わるのだけを待つ
                    # （待たないと、線を引いている途中で次の確かめる工程へ進む）
                    done = img.copy()
                    done.info[PHASE_TAG] = {"phase": names[i], "layer": lay, "draw_on_layer": True, "wait_only": True}
                    brush_left[0] = False
                    on_preview(done)
                    return
                split = (st.get("splits") or {}).get(lay) if layer is None else None
                if split is not None and split[0].shape == (img.height, img.width):
                    # 工程の絵から分けたレイヤーの分（落ち影・トーン）を外した絵を工程のレイヤーに渡し、続けて工程の絵そのものを
                    # 分けたレイヤーに渡す。分けたレイヤーは工程のレイヤーの上にあり、手本との違いの所だけを持つ
                    from atelier.paint import pro_layers as _pl
                    show_phase(_pl.split_off(img, split[0], split[1]), i, layer=lay, strokes=strokes, pending_save=pending_save, back=back, split_next=True)
                    show_phase(img, i, layer=_pl.SPLITS[lay], pending_save=pending_save, back=back)
                    shown_last[0] = key   # 同じ工程の絵がもう一度来ても、分けた 2 枚を描き直さない
                    return
                if went is not None and added is None and strokes and only_adds(went[1], img):
                    added = went[1]   # 先に引いた線はそのまま残し、控えていた所の線だけを足す
                if len(unseen) >= QUEUE_MOST:
                    await_brush()   # 筆の順番待ちを溜めすぎない。描く物は捨てず、筆が追い付くまで裏が待つ
                shown = img.copy()
                j, nn = plan.number()
                # アタリは足した画材（木炭など）の指定があっても色鉛筆のまま（利用者の決めた画材の表）。足した画材は持ち替えない
                atari = phase_name(names[i]) == "アタリ"
                tool = tool_of(names[i], stage_medium if atari else tool_medium)
                if lay == "構図ラフ":
                    tool = tool_of("構図ラフ", tool_medium)
                if prefer_quality and strokes and all(line["tool"] == strokes[0]["tool"] for line in strokes):
                    tool = strokes[0]["tool"]
                if tool_medium != stage_medium and phase_name(names[i]) in TOOL_OF and not atari:
                    # 足した画材の指定: 線の工程は全部その画材で描く（描く側が持ち替えた細いペンなども、頼んだ画材にする）
                    tool = tool_medium
                    strokes = [dict(line, tool=tool_medium) for line in strokes] if strokes else strokes
                shown.info[PHASE_TAG] = {"phase": names[i], "no": j, "need": nn, "total": total + int(pending_save), "layer": lay, "tool": tool,
                                         **({"draw_on_layer": True} if prefer_quality else {}),
                                         "later": still_to_draw(i, lay),   # このあと筆が描く線の工程と色の工程の数（筆の速さを決める）
                                         **({"keep_ink": strong_lines} if lay == "塗り" else {}),
                                         # 見張りが捨てた工程の出力の代わりの、工程の入り口の絵。窓は描いた所を塗り戻さず、次に届く絵と
                                         # 違う所だけを上から塗る（B-532）
                                         **({"back": True} if back else {}),
                                         # 分けたレイヤー（落ち影・トーン）の絵が、この絵に続けて届く
                                         **({"split": True} if split_next else {}),
                                         # 窓は筆が引き終わるのを待たせない（描く側は裏で次を考え続ける）
                                         **({"go_on": True} if go_on else {}),
                                         # 前に渡したアタリの線から消えた線と、新しく引く線（窓はこの線だけを直す）
                                         **({"line_mend": line_mend} if line_mend else {}),
                                         # 前に渡した絵（added）は引いたままにし、strokes の線だけを足す（線画の締めの影の斜線）
                                         **({"added": added} if added is not None else {}),
                                         # あとに清書が来る線画: 窓は初めの描き込みだけで終え、描き足しの回は清書に任せる（draft_line_job）
                                         **({"draft_line": True} if pro_cleanup_follows and names[i] == "線画" else {}),
                                         **({"strokes": list(strokes)} if strokes else {})}   # この絵を描いたストロークの並び（ラフ画・アタリ）
                if apart:
                    shown.info[PHASE_TAG]["go_on"] = True
                    unseen.append({"at": plan.pos, "phase": i, "ahead": foreseeing[0], "image": img,
                                   "kw": dict(layer=layer, strokes=strokes, pending_save=pending_save, back=back, split_next=split_next,
                                              line_mend=line_mend, added=added)})
                on_preview(shown)
                brush_left[0] = go_on or apart
                if foreseeing[0]:
                    ahead[lay] = (key, img)
                if lay == "アタリ":
                    atari_key[0] = key
                shown_last[0] = key
                shown_layers.add(lay)
            except (Stopped, pausekeep.PhaseInstallFailed):
                raise
            except Exception as e:   # noqa: BLE001  見せるだけ。描く流れは止めないが、黙って捨てない
                say(f"「{names[i]}」の絵を窓に渡せませんでした（{type(e).__name__}: {e}）。描くのは続けます")

    def atari_strokes_of(pic):
        """アタリのレイヤーの絵 pic を描いたストロークの並び（窓へ渡し直すときに筆で描くため）。知らない絵なら None"""
        got = memo.get("atari_strokes", {}).get(id(pic))
        return got[1] if got is not None and got[0] is pic else None

    def keep_atari_strokes(pic, lines):
        memo.setdefault("atari_strokes", {})[id(pic)] = (pic, list(lines or []))

    def kept_of(i, img):
        """直しの回に保存する工程の絵。どの工程も直した結果の絵そのもの（記録の直しの絵）。アタリの直しの回は、前は色鉛筆の線の絵に
        替えて保存し、直しが絵をどう動かしたか（直しの本題が残り、散らかした斑点が戻ったか）が記録から見えなくなった。
        利用者に見せるアタリの絵（色鉛筆の線）は、直しが下描きを動かした回に atari_lines_after_mend が引き直して別に持つ"""
        if names[i] == "アタリ":
            atari_lines_after_mend(img)
        return img

    def lines_in_mask(lines, mask):
        """赤ペンの囲み（mask）の中だけを新しい線に替えたアタリの線。囲みに掛からない前の線は、そのまま残す（#423）"""
        old = atari_strokes_of(st["layers"]["アタリ"])
        if mask is None or old is None:
            return lines
        import numpy
        inside = numpy.asarray(mask.convert("L")) > 0
        hgt, wid = inside.shape

        def touches(line):
            return any(0 <= int(x) < wid and 0 <= int(y) < hgt and inside[int(y), int(x)] for x, y, *_p in line["points"])

        return [line for line in old if not touches(line)] + [line for line in lines if touches(line)]

    def atari_lines_after_mend(img, mask=None):
        """アタリの直しが鉛筆の下描きを動かしたあと、アタリの色鉛筆の線（st["layers"]["アタリ"]）を直したあとの下描きから引き直し、
        窓のアタリのレイヤーへ渡す。線を土台から引いたままにすると、直しで動いた下描きと線が食い違う。
        体の点は直したあとの下描きで読む（同じ絵の確かめが読めば _Safe の使い回しで模型は 1 回）。手・足の枠は読まない
        （関節の向きの先に置く）。土台では人物の骨組みだったのに、下描きから体の点が読めず塊の目印になるときは、
        見せられない箱だけの線に替えず、前の線のまま進み、訳を知らせる。返すのは記録（引き直さなかったときは None）。
        mask（赤ペンの囲み）があれば、囲みに掛かる線だけを引き直し、ほかの線は前のまま残す"""
        if st.get("layers", {}).get("アタリ") is None or img is None:
            return None
        from atelier.ai import atari_strokes
        from atelier.person import body_frame
        i_atari = names.index("アタリ")
        if _explicit_scene(st["prompt"]):
            from atelier.ai import scene_strokes

            try:
                paths, masses, ground_count = scene_strokes.composition(img)
                lines, _horizon = scene_strokes.guides(img, paths, masses, ground_count)
                lines = lines_in_mask(lines, mask)
                pic = pencil_picture(lines, img.size) if lines else None
            except Exception as e:   # noqa: BLE001
                say(f"直したアタリの構図を測り直せませんでした（{type(e).__name__}: {e}）")
                return None
            if pic is None:
                say("直したアタリの構図を測り直せなかったため、前の色鉛筆の線を残します")
                return None
            st["layers"] = {**st["layers"], "アタリ": pic}
            keep_atari_strokes(pic, lines)
            show_phase(pic, i_atari, layer="アタリ", strokes=lines)
            return {"frame": "scene", "count": len(lines), "drawn": list(dict.fromkeys(line["what"] for line in lines))}
        got = memo.get("base_frame")
        was = got[1] if got is not None else None
        person = was is not None and was.get("kind") == "figure"
        upper = was is not None and bool(was.get("points"))   # 土台が上半身の絵（頭と肩の点だけ読めた）
        try:
            # 土台が塊の目印だった（人物でない頼み・体の点が読めない）ときは体の点を読まない（模型を呼ぶ回数を増やさない）
            fr = body_frame.measure(img, points=points(img) if person or upper else {})
            # 部位分けは、直したあとの下描きを検品などがもう読んでいればその結果だけを使う（読ませるために模型を呼ばない）
            labels = pt.parts_known(img) if fr.get("kind") != "figure" else None
            if fr.get("kind") != "figure" and labels is None and memo.get("atari_parts"):
                say("直したアタリの下描きの部位分けが無いので、色鉛筆の線は前の部位の骨組みのまま進みます")
                return None
            lines, rec = atari_strokes.strokes(img, fr, labels=labels, person=draws_people((st.get("base") or {}).get("image")))
        except Exception as e:   # noqa: BLE001  線が引けなくても直しの流れは続ける（前の線のまま）。訳は知らせる
            say(f"直したアタリの色鉛筆の線を引き直せませんでした（{type(e).__name__}: {e}）。前の線のまま進みます")
            return None
        if fr.get("kind") != "figure" and person:
            say("直したアタリの下描きから体の点を読めなかったので、色鉛筆の線は前の骨組みのまま進みます")
            return None
        lines = lines_in_mask(lines, mask)
        pic = pencil_picture(lines, img.size) if lines else None
        if pic is None:
            return None
        st["layers"] = {**st["layers"], "アタリ": pic}   # dict を置き換える: 直す前の控え（mend_before の dict(st)・entry）は同じ dict を指すので、中を書き換えると控えも変わる
        keep_atari_strokes(pic, lines)
        show_phase(pic, i_atari, layer="アタリ", strokes=lines)
        return {"frame": fr.get("kind"), "count": rec["count"], "drawn": rec["drawn"]}

    def save_img(img, i, name_tail, shown=None, publish=True, strokes=None, back=False, added=None):
        """工程の絵を保存する。線画は保存用の薄いラフを敷く前の絵（shown）を窓に渡し、直しは確かめ直してから渡す。
        構図ラフはストロークで描いた絵を保存し、同じ絵とストロークを窓に渡す"""
        nonlocal total
        total += 1
        path = keep / f"{total:03d}-{i + 1:02d}-{name_tail}.png"   # 累計の順の名前。絵が変わった工程だけ保存する
        img.save(path)
        if publish:
            show_phase(shown if shown is not None else img, i, strokes=strokes, back=back, added=added)
        try:
            tell_count()   # 工程の途中の直しで描いた絵も、その場で累計に足して欄へ出す
        except Stopped:
            # 窓の知らせは止める旗を見る。保存した絵の道を返す前に止めると、保存した絵が記録から漏れるので、ここでは止めない
            # （旗は立ったままなので、次の区切りで止まる）
            pass
        return str(path)

    def keep_pause(why_label, extra=None):
        pausekeep.save(pause_key, "phases", why_label, pause_job,
                       {"unseen": [u for u in unseen if not u["ahead"]], "plan": plan.state(), "st": entry_step, "final": final, "history": history, "entry": entry, "visits": visits,
                        "backs": backs, "total": total, "fixes": fixes, "tries": tries, "passed_over": passed_over, "remaining": remaining,
                        "phase_left": phase_left, "mend_before": mend_before, "moved": moved,
                        "need": plan.need(), "drawn": [*painter.made, *painter.ready], "stage_made": stage_made, "counts": counts_now(),
                         "atari_live": dict(atari_live), "guide": (guide_base, guide_strength, reference, ref_scale),
                         "round_best": dict(round_best), "polished": dict(polished), **(extra or {})})

    def phase_row(i):
        """今の工程（13 の工程の 1 つ）の記録。工程に入るたびに 1 つ作り、その中の確かめ・直しの結果を積む"""
        row = final.get(i)
        if row is None or row.get("visit") != visits[i] or row.get("closed"):
            row = {"phase": names[i], "decides": phase_info[i][1], "checks": phase_info[i][2], "numbers_of": phase_info[i][3],
                   "image": None, "found": [], "fixed": False, "after": [], "words": [], "numbers": {}, "readable": True,
                   "seconds": 0.0, "mem_mb": 0.0, "visit": visits[i], "total": total, "need": plan.need(), "diff": None,
                   "changed": False, "mends": [], "steps": [], "recheck": False}
            final[i] = row
            history.append(row)
            phase_left[str(i)] = {}
            for counts in (no_progress, best, cleared):   # 直しの数えは工程ごと。前の工程（同じ工程の前の回も）の数えを持ち込まない
                for key in [x for x in counts if x.startswith(f"{i}:")]:
                    counts.pop(key, None)
            moved.difference_update({x for x in moved if x.startswith(f"{i}:")})
        return row

    def close_rows(start):
        """工程 start から後の記録を閉じる（前の工程から描き直すとき）。閉じた工程は次に入ったときに新しい回の記録になり
        （phase_row）、入り口の絵（entry）と直しの数え（no_progress・best）もそこで新しくなる。
        描き直す工程の記録だけを閉じると、間の工程は前の回の記録に積み足され、形と線の見張りが描き直す前の入り口の絵へ戻していた"""
        for k_ in range(start, n):
            row_k = final.get(k_)
            if row_k is not None:
                row_k["closed"] = True

    def mend_mask(img, how):
        """直す工程の囲み（L の絵）。囲めなければ None"""
        import numpy as np
        kind = how.get("mask")
        mask = None
        if kind == "regions" and how.get("regions"):
            regs = [(tuple(b), t) for b, t in how["regions"]]
            # 検品の枠が主役の絵に全く重なっていない物は直さない。背景の何も無い所を
            # 「崩れた手」と読んだ枠を囲んで消して描き直すと、直しがそこに手を描いて
            # しまう（関係ない所に手足が量産される）。主役の範囲が絵の大半を覆って
            # いて切り分けられないときは、今までどおり直す（判断できない物を止めない）
            subj = _person(img)
            if subj is not None and subj.mean() <= GROW_MOST:
                kept = []
                for b, t in regs:
                    x0, y0, x1, y1 = (int(c) for c in b)
                    if subj[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].any():
                        kept.append((b, t))
                    else:
                        say(f"検品の枠 {list(b)} は主役の絵に重なっていないので、誤検出として直しません")
                if not kept:
                    return None
                regs = kept
            mask = _mask(img.size, regs)
        elif kind == "eyes" and how.get("regions"):
            mask = _mask(img.size, [(tuple(b), t) for b, t in how["regions"]])
        elif kind == "boxes" and how.get("regions"):
            # 枠をそのまま四角で囲む（離れた物の枠。_mask の円は長い辺で広がりすぎる）
            mask = _box_mask(img.size, [tuple(b) for b, _t in how["regions"]])
        elif kind == "background":
            # 背景（人物の外）。人物の範囲の反対。広すぎれば、後の割合の確かめで囲めないことになる
            import numpy as np
            m = pt.silhouette(img)
            mask = Image.fromarray(((~m) * 255).astype("uint8"))
        elif kind == "shadow_side":
            # 影の側（光源と反対の側）の人物の範囲
            mask = pt.shadow_side_mask(img, st.get("light") or {})
        elif kind == "wear":
            fb = pt.face_box(st.get("points") or {})
            mask, _ = pt.wear_mask(img, [fb] if fb else [])
        elif kind == "pen":
            try:
                pen_ = Image.open(str(how["pen"]))
                mask = pen_.convert("L").resize(img.size)
                mask.ring = pen_.info.get("target") != "1"     # 画面で対象の形を選び終えていなければ、囲みから選ぶ
            except OSError:
                mask = None
        else:
            words = " ".join(str(x) for x in how.get("flaws", []))
            fb = pt.face_box(st.get("points") or {})
            if any(k in words for k in ("描かれていない", "頼んでいない")):
                mask, _ = pt.wear_mask(img, [fb] if fb else [])
            elif fb and any(k in words for k in ("目", "顔")):
                mask = _mask(img.size, [(fb, "face")])
            elif "人数" in words:
                mask = extra_people_mask(img)   # 余分な人の枠だけ（本人は囲まない）
            elif items.UNREADABLE in words or "検品できません" in words:
                mask = unreadable_mask(img, how)   # 読めなかった部位の枠（手なら手、体なら体）
            elif any(k in words for k in ("腕", "脚", "頭", "骨", "重心", "等身", "体", "輪郭", "線", "色", "影", "光", "主役",
                                          "手", "指", "足")):
                seg = pt.parts(img)   # 部位分けがあれば人の所だけ。無ければ紙でない所
                m = (seg > 0) if seg is not None else pt.silhouette(img)
                # 人の形が絵の半分を超えたら、背景まで人と読んでいる。広く直すと物が変わるので、ここでは囲まない（残った崩れにする）
                if m.sum() >= 50 and m.mean() <= GROW_MOST:
                    mask = Image.fromarray((m * 255).astype("uint8"))
        if mask is None or np.asarray(mask.convert("L")).max() == 0:
            return None
        if _share(mask) > GROW_MOST:   # 絵の半分を超える囲みは絵全体の描き直しと同じ。直さずに残った崩れにする
            return None
        return mask

    def mend_target_of(img, how, m):
        """枠や丸で囲んだ直し（手・足・顔・目・離れた物）の、対象の形。ほかの直し（服の範囲、影の側、背景）は、囲みがもう物の形なので None"""
        if how.get("mask") not in ("regions", "eyes", "boxes") or not how.get("regions"):
            return None
        names_ = {"hand": "手", "foot": "足", "face": "顔", "eye": "目", "eyes": "目"}
        out = Image.new("L", img.size, 0)
        from PIL import ImageChops
        for b, kind in how["regions"]:
            ring_ = _box_mask(img.size, [tuple(b)]) if how["mask"] == "boxes" else _mask(img.size, [(tuple(b), kind)])
            out = ImageChops.lighter(out, aimed(img, [ring_], names_.get(kind, ""))[0])
        return ImageChops.multiply(out, m) if out.getbbox() else None

    def _person(img):
        import numpy as np
        seg = pt.parts(img)
        return (seg > 0) if seg is not None else np.asarray(pt.subject_mask(img), bool)   # 白い物（白い服・白い手袋）も主役の一部

    def _box_mask(size, boxes):
        """枠をそのまま四角で囲む（_mask の円は長い辺で広がり、縦長の体の枠では絵の全体を覆った）"""
        if not boxes:
            return None
        from PIL import ImageDraw
        m = Image.new("L", size, 0)
        d = ImageDraw.Draw(m)
        for b in boxes:
            x0, y0, x1, y1 = (int(c) for c in b)
            d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=255)
        return m

    def extra_people_mask(img):
        """人の塊のうち、一番大きい塊（本人）を除いた塊の枠。塊が 1 つなら囲めない（None）"""
        import numpy as np
        from scipy import ndimage
        m = _person(img)
        if m.mean() > GROW_MOST:   # 背景まで人と読んでいる。塊を分けられない
            return None
        lab, n = ndimage.label(m)
        if n < 2:
            return None
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        big = int(np.argmax(sizes)) + 1
        small = max(50, int(m.size * 0.002))   # 塵は人として数えない
        boxes = []
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            if k != big and sl is not None and sizes[k - 1] >= small:
                boxes.append((sl[1].start, sl[0].start, sl[1].stop, sl[0].stop))
        return _box_mask(img.size, boxes)

    def unreadable_mask(img, how):
        """読めなかった部位の枠。手・足・顔の枠が検品から出ていればそれ、無ければ体（人の形の外枠）"""
        import numpy as np
        regs = [tuple(b) for b, _t in (how.get("regions") or [])]
        if regs:
            return _box_mask(img.size, regs)
        m = _person(img)
        if not m.any() or m.mean() > GROW_MOST:
            return None
        ys, xs = np.nonzero(m)
        return _box_mask(img.size, [(xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)])

    def mends_for(i, item, flaws, res, k):
        """崩れを直す工程を作る。手・足・顔は検品の枠ごと（枠と崩れの数が合わなければ枠をまとめて 1 つ）、頼んだ物は服・髪・持ち物の所、
        目の光は目の囲みで 1 つ、ゴミ・にじみは紙の色で消し、位置ずれは離れた物の枠、画角は回し、背景は背景の所、線の強弱は太らせ、
        影は影の側、ほかは崩れ 1 つにつき 1 つ。直す工程には、必ず対応する検品がある（検品の無い直しは入れない）"""
        if i >= LATE_FROM and (item in FORM_ITEMS or (item in items.REGION_ITEMS and not res.get("regions"))):
            # 形・数・骨組みはラフ画とアタリで決める。線画から後で形を描き直すと、出来た線と塗りを崩した
            # （仕上げの「骨組みの比」の直しが、絵の形を描き替えた）。後の工程では確かめて知らせるだけにする
            return []
        if prefer_quality and names[i] == "仕上げ" and item == "反転して見る" and res.get("face_box"):
            # 反転すると片側に歪んで見える顔は、顔の囲みの中だけを道具で直す（模型で描き直さない）。手本（土台の絵）の顔の方が
            # そろっていれば手本へ戻し、それでも線を越えれば反転した顔との平均へ線の下まで寄せる。前は Pro に直す手が無く、
            # 最後の検品に残り続けて仕上げへ戻る輪の元になった（B-412）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "flip_face", "regions": [[list(res["face_box"]), "face"]]})]
        if prefer_quality and names[i] == "仕上げ" and item in ("手", "足", "顔"):
            # 仕上げで直すのは、指の間の薄い描き跡だけ（その所を背景色で直す。hand_ghost）。元の絵に無い形の崩れは、描いた直後と
            # 工程の出口で塗り重ねて直してある（keep_base_shape）。元の絵にもある崩れは、塗る前に試し終えているので残った崩れにする
            ghost_flaws = [f for f in flaws if "指の間に薄い指" in f] if item == "手" else []
            out = [step("mend", i, item, flaws=ghost_flaws, k=k,
                        how={"op": "hand_ghost", "regions": [[h["box"], "hand"]], "angle": h["angle"]})
                   for h in res.get("ghost_hands", ())] if ghost_flaws else []
            return out
        if prefer_quality and not line_art and names[i] == "清書" and item in items.REGION_ITEMS:
            # 清書は形を直さない（線の太さ・色・きれいさだけを変える）。清書で崩れた手・足・顔は、囲みの中を線画（形を直しきった絵）の
            # 画素へ戻す。同じ入力から同じ絵しか出ないので 1 段だけ。線画から持ち越した崩れは戻しても消えず、残った崩れになる
            kind = {"手": "hand", "足": "foot", "顔": "face"}[item]
            regs = [[list(b), t] for b, t in (res.get("regions") or []) if t == kind]
            drawn = (st.get("layers") or {}).get("線画")
            if drawn is not None and any(items.item_of(f) == item for f in parts_of(drawn)):
                return []   # 線画で直しきれずに持ち越した崩れ。線画へ戻しても消えないので、清書の線を崩さずに残った崩れにする
            if regs and k == 0 and drawn is not None:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "region_reference", "regions": regs, "ref": "line"})]
            return []
        if item in items.REGION_ITEMS and res.get("regions"):
            # 枠は項目の種類で絞る。絞らないと手の直しに足の枠まで入り、同じ枠を
            # 項目ごとに直すことになって世代が倍になる（検証 #44: 手・足それぞれ同じ 4 枠）。
            # その種類の枠が無ければ regs が空になり、下の汎用の直しに落ちる（直し自体は消えない）
            kind = {"手": "hand", "足": "foot", "顔": "face"}[item]
            regs = [[list(b), t] for b, t in res["regions"] if t == kind]
            if regs:
                # 枠ごとに 1 つずつ直す。全部の枠を一度に消して描くと変化が大きくて崩れる。
                # 1 枠ずつ小さく消して描いてを繰り返すと、変化が小さいので崩れずに整っていく（利用者の指摘）
                if len(regs) == len(flaws):
                    return [step("mend", i, item, flaws=[f], k=k, how={"mask": "regions", "regions": [r]}) for f, r in zip(flaws, regs)]
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "regions", "regions": [r]}) for r in regs]
        if item == "頼んだ物" and i == 2:
            if any(f.startswith("頼んでいない: ") for f in flaws):
                req = checks.request(st["image"], st["prompt"])
                unsure = unjudged_of(req)
                flaws = [f for f in flaws if f not in unsure]
            if not flaws:
                return []
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "wear", "missing": list(res.get("missing", []))})]
        if item == "架空の物" and i == 2:
            # 描かれていない架空の物は、頼んだ物と同じく言葉を頭に置くアタリ全体の描き直しで直す
            # （COMPOSITION_ITEMS に入っているので、実行側で全体の描き直しになる）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "wear", "missing": list(res.get("fictional", []))})]
        if item == "物の重複" and i == 2:
            # 重なった物は持ち物・服の所にある。頼んだ物の直しと同じく、その所を囲んで消してから描き直す
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "wear", "missing": []})]
        if item == "目の光" and res.get("eyes"):
            # 目の光は瞳の上に小さな白い点を置く（純粋な操作）。模型で目を描き直すと、直すたびに強さと囲みが上がって顔が崩れた
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "catchlight", "regions": [[list(b), t] for b, t in res["eyes"]]})]
        if item == "端の筋":
            # 端の縦の筋は、筋の区画の中だけを横にならす（純粋な操作）。模型で背景を描き直すと仕上げの絵を崩した
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "streak"]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "streak", "regions": regs})]
        if item == "目の色":
            # 左右の目の色は、違う方の瞳の画素だけを、もう片方の色合いに寄せる（純粋な操作）。模型で目を描き直すと顔が崩れた
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "eye_color"]
            if len(regs) == 2:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "eye_color", "regions": regs})]
        if item == "透け":
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "see_through"]
            if regs and strong_lines:
                # 線を強調する画風: 脚と背景の境に滑らかな輪郭線を戻す（純粋な操作）。模型で脚を描き直すと仕上げの絵の形を崩す
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "see_through", "regions": regs})]
            if regs:
                # 線を強調しない画風では、線は下絵で、色で消えてよい（利用者の決まり）。輪郭線を描き足さず、
                # 透けた所の囲みの中だけを描き直して脚を塗り直す。前は塗りの絵にも黒い線を描き足して絵を壊した（帳簿 B-147）
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "boxes", "regions": regs})]
        if item in ("ゴミ", "色のにじみ"):
            # ゴミ・にじみは、検品の枠の中を紙の色で消す（模型で描き直さない）
            kind = "dust" if item == "ゴミ" else "bleed"
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == kind]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "regions", "regions": regs, "op": "erase", "what": kind})]
        if item == "位置ずれ":
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "part"]
            if i == 3 and k == 0:
                # 線画の最初の一手だけ: 部位とは言えない小さい離れた欠片は、模型で
                # 描き直さず消して扱う。消せる欠片が無ければ、直しの側で囲みの
                # 描き直しに切り替わる（regions を一緒に渡すのは、そのため）
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "erase_detached", "regions": regs})]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "boxes", "regions": regs})]
        if item == "画角":
            tilt = res.get("tilt")
            if tilt is not None and abs(tilt) <= ROTATE_MOST:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "rotate", "angle": tilt})]
            return []   # 大きく傾いている。回して直さない（queue_fix がラフ画と土台からの描き直しへ送る）
        if item == "背景":
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "background"})]
        if item == "斑点":
            # 斑点は、平らにした絵と比べて見つけた塊を、周りの色で埋めて消す（純粋な操作）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "blotch"})]
        if item == "塗り残し":
            if k == 0 and not prefer_quality:
                regs = [[list(b), t] for b, t in res.get("regions", []) if t == "cover"]
                if regs:
                    return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "boxes", "regions": regs})]
            # 描き直しで直らなければ、輪郭の内側の紙のままの所を周りの色で埋める（純粋な操作）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "cover"})]
        if item == "色の薄さ":
            if k == 0:
                # まず彩度を上げる（純粋な操作）。色相の無い灰色には効かないので、足りなければ
                # 次の手で服・髪・持ち物の所を頼みの言葉で描き直す
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "saturate"})]
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "wear"})]
        if item == "縮めて見る":
            if scene_tools:
                # A corner-colored mask can cover a whole painted landscape.
                # Keep the failure visible until there is a measured local repair.
                return []
            if k == 0:
                # 主役を際立たせる（純粋な操作）。模型の全体描き直しは #44 で 2 回とも差 0.0 だった
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "prominence"})]
            # 純粋な操作で足りなければ、下の汎用の描き直しに落とす
        if item == "色の差":
            if k == 0:
                # 近い色を寄せて色数を減らす（純粋な操作）。描き直しだけだと、色数が
                # 変わるたびに責任の判定で戻され、直し切れずに未完成で終わっていた
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "posterize"})]
        if item == "線の強弱":
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "thicken"})]
        if item == "直しの縁":
            # 食い違った線の続きを囲みの外へたどり、そのまわりだけを描き足してつなぐ。回ごとに種と強さを替える
            return [] if k >= REJOIN_TRIES else [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "rejoin"})]
        if item == "線の段差":
            # 食い違った線の両側を真ん中へ寄せる（純粋な操作）。数えるのは、つなげると分かっている段差だけなので 1 段で済む
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "level_lines"})]
        if item == "線の途切れ" and prefer_quality and k == 0 and names[i] in ("線画", "清書", "線の仕上げ"):
            # 外の輪郭の線の無い所にだけ線を引いて閉じる（純粋な操作）。前は Pro に直す手が無く、清書で残った途切れが
            # 最後の検品で崩れとして出続け、仕上げ（清書のレイヤーに触らない）の直しが足され続けた。
            # 同じ入力から同じ絵しか出ないので 1 段だけ。Pro でない描き方は今までどおり下の汎用の直し（模型の描き直し）で直す
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "join_lines"})]
        if item == "文字":
            found = [[list(b), t] for b, t in res.get("regions", []) if t == "text"]
            regs = [r for r in found if pt.on_plain_ground(st["image"], r[0])]
            if len(regs) < len(found):
                # 棚の食器や髪の艶の並びも、文字の行と同じ形に読める。物や模様の上を周りの色で埋めると、元の絵で描けていた物が
                # 縞になって消えた（B-834）。埋めても跡の残らない平らな地の上だけを消し、ほかは触らず、残った崩れとして知らせる
                say(f"文字のように見える所のうち {len(found) - len(regs)} か所は、物や模様の上にあるので消しません（埋めると描けている物が消えます）")
            if found and not regs:
                return []
            if regs:
                # 頼んでいない文字は、囲んだ所を周りの背景で埋めて消す（模型で描き直さない。描き直すと別の文字が出る）
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "fill_text", "regions": regs})]
        if item == "ディテール":
            # 増えた汚れを工程の入り口の色に戻す（純粋な操作）。新しい物は描かない
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "detail"})]
        if item == "影の締まり":
            # 影の側だけを描き直す（影の工程と同じ直し）。前は質感の言葉を足して絵全体を描き重ね、絵を汚した
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "shadow_side"})]
        if item == "影":
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "shadow_side"})]
        if item == "水の光":
            # 水に光の筋を付ける（模型で描き直さない、純粋な操作）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "shine", "shine": "water"})]
        if item == "葉のつや":
            # 葉につやの点を付ける（模型で描き直さない、純粋な操作）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "shine", "shine": "leaf"})]
        if item == "タイヤの丸み":
            # 丸くないタイヤの枠を消してから、丸いタイヤの言葉で描き直す
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "tire"]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "regions", "regions": regs})]
        if item == "左右対称":
            # 左右のタイヤがそろっていない：小さいタイヤの枠を描き直す。車体が対称でない：鏡写しで直す
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "tire"]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "regions", "regions": regs})]
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "mirror"})]
        if item == "遠近の収束":
            if scene_tools and k > 0:
                # The previous painted states are the same after a rollback.
                return []
            # 収束しない線の所を消してから、遠近の言葉で描き直す
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "perspective"]
            if regs:
                how = {"op": "restore_perspective", "regions": regs} if scene_tools else {"mask": "regions", "regions": regs}
                return [step("mend", i, item, flaws=list(flaws), k=k, how=how)]
        regs = [[list(b), tt] for b, tt in (res.get("regions") or [])]
        return [step("mend", i, item, flaws=[f], k=k, how={"mask": "shape", "flaws": [f], **({"regions": regs} if regs else {})})
                for f in flaws]

    said_no = [0]   # 窓に最後に知らせた今の工程の番号（「工程 i/N」と COUNT_NOTE）
    told = [None]   # 窓に最後に知らせた (今の工程の番号, 要る工程の数, 累計)。同じ数を 2 度知らせない

    def tell_count():
        """進み具合の欄の 1 行の数（今の工程 i、要る工程の数 N、累計 m）を、変わったときだけ知らせる"""
        key = (said_no[0], plan.need(), total)
        if key[0] and key != told[0]:
            told[0] = key
            say(count_note(*key))

    def grew(old):
        """要る工程の数が変わったら、その場で欄の数（COUNT_NOTE）を知らせ直す。今の工程が飛ばされて数から外れ、前に知らせた番号が
        要る工程の数を超えたときは、今の工程の番号も直して知らせる。N だけを直すと、窓の見出しは前に知らせた番号のまま
        「工程 55/54」と出た。超えないときは番号を直さない（見出しの番号が 1 つ戻って見えるのを避ける。
        次の工程の知らせが飛ばした工程と同じ番号で続く）"""
        new = plan.need()
        cur = plan.current()
        now = plan.reached() if cur is not None and plan.shown(cur) else 0
        if now and said_no[0] > new:
            said_no[0] = now
        tell_count()   # old と同じ数なら知らせない（tell_count が前に知らせた数と比べる）

    def make_checklist(row):
        """アタリを描き始める前に、アタリで確かめる物の一覧を作る（atelier/ai/phase_items.py の checklist）。
        頼みの言葉と、構図ラフの絵の検品の結果（構図ラフの崩れ、土台で読めた手・足・顔の数と位置、体の点）から作り、
        知らせに 1 行で出し、工程の記録（phases.json の "checklist"）に残す。一覧の項目でアタリの計画に無い物は、アタリの確かめに足す。
        検品の模型は増やさない（土台の手・足・顔は構図ラフの工程で読んだ結果を使い回す。体の点だけは土台で 1 度読む）"""
        thumb = memo["measured"].get(1)
        thumb_flaws = list(thumb[2].get("flaws", [])) if thumb else []
        raw = st.get("base_raw")
        if raw is None:
            raw = (st.get("base") or {}).get("image")
        bp = memo.get("base_parts")
        same = bp is not None and raw is not None and bp[0] is raw
        req = bp[2] if same and isinstance(bp[2], dict) and bp[2].get("readable") else None
        if req is not None:
            # 土台で見つけた形や題材の問題もアタリに渡す。ただし
            # ラフ画自身の検品を土台の結果で置き換えない。
            foundation_flaws = _people(req) + _missing(req) + _extra(req) + _duplicates(req) + _fictional(req)
            thumb_flaws = list(dict.fromkeys(thumb_flaws + foundation_flaws))
        kind = subject_kind(st["prompt"], req)
        pts = {}
        if raw is not None and kind != "object":
            try:
                pts = base_points(raw)
            except Exception:   # noqa: BLE001  体の点が読めなくても一覧は作る（読めなかった物は数えない）
                pts = {}
        rows = items.checklist(st["prompt"], kind, thumb_flaws, bp[3] if same else None, pts)
        st["checklist"] = rows
        row["checklist"] = rows
        checklist_log.append({"visit": visits[1], "rows": rows})
        say(items.checklist_line(rows))
        planned = {x.get("item") for x in plan.steps[plan.pos:plan.end_of_phase(2)] if x["phase"] == 2 and x["kind"] == "check"}
        more = []
        for r in rows:
            if r["item"] not in planned and r["item"] not in more and r["item"] in atari_covers:
                more.append(r["item"])
        if more:
            old = plan.need()
            plan.insert([step("check", 2, it, visit=visits[2]) for it in more], plan.end_of_phase(2))
            grew(old)

    def without_look_alikes(img, hr):
        """読めない「手」のうち、手ではない物を外す（B-516）。手の模型は、線の絵ではマフラーの房や髪の束も手と見て「手の形が読めない」と
        返す。それを崩れとして描き直すと、正しく描けていた房が指の形に変わった。元の色の絵のその場所に手が見つからず、体の点で読めた手首からも
        離れていれば、手ではない。手首が読めない絵と、手首に近い所は、読めない手のまま残す（消えた手を見落とさないように）"""
        raw = (st.get("base") or {}).get("image")
        blind = [h for h in hr.get("hands") or [] if h.get("bad") and (h.get("unreadable") or h.get("missed"))]
        if raw is None or not blind or pt.line_like(raw):
            return hr
        sx, sy = img.width / raw.width, img.height / raw.height
        wrists = [(p[0] * sx, p[1] * sy) for name, p in base_points(raw).items() if name.endswith("_wrist")]
        if not wrists:
            return hr
        got = memo.get("base_hands")
        if got is None or got[0] is not raw:
            got = memo["base_hands"] = (raw, hands_of(raw, st.get("base_tags")))
        if not got[1].get("readable"):
            return hr
        real = [((b["box"][0] + b["box"][2]) / 2 * sx, (b["box"][1] + b["box"][3]) / 2 * sy) for b in got[1].get("hands") or [] if b.get("box")]

        def look_alike(h):
            x0, y0, x1, y1 = h["box"]
            w, t = x1 - x0, y1 - y0
            return not any(x0 - w <= x <= x1 + w and y0 - t <= y <= y1 + t for x, y in wrists + real)   # 手の大きさ 1 つ分の内
        gone = [h for h in blind if h.get("box") and look_alike(h)]
        if not gone:
            return hr
        hands = [h for h in hr["hands"] if not any(h is g for g in gone)]
        bad = [f"手 {k}: {x}" for k, h in enumerate(hands, 1) for x in h.get("bad") or []]
        return {**hr, "readable": True, "hands": hands,
                "bad": bad + [f for f in hr.get("bad", []) if not str(f).startswith("手 ")]}

    def hands_through_base(img, hr):
        """線の絵で読めない手を、その線をなぞった元の色の絵（土台）の同じ手で測り直す（B-456）。
        手の模型は写真と色の絵を読む物で、5 本指が正しく描けた線の手も「手の形が読めない」と返す。それを崩れとして描き直すと、
        描けていた手を崩した（hires-bench の線画の直し 4 回目）。線が土台の線のままの手だけを土台で測る。線が土台から離れた手と、
        読めたうえで崩れている手は、線の絵の結果のまま。土台の手が崩れていれば on_base に枠を入れ、土台の側で直す"""
        raw, trace = (st.get("base") or {}).get("image"), st.get("line_trace")
        blind = [h for h in hr.get("hands") or [] if h.get("bad") and (h.get("unreadable") or h.get("missed"))]
        if raw is None or trace is None or not blind or trace.size != img.size or pt.line_like(raw):
            return hr
        got = memo.get("base_hands")
        if got is None or got[0] is not raw:
            got = memo["base_hands"] = (raw, hands_of(raw, st.get("base_tags")))
        sx, sy = img.width / raw.width, img.height / raw.height
        hands, on_base = [], []
        for h in hr["hands"]:
            if any(h is b for b in blind) and pt.follows_lines(img, trace, h["box"]):
                x0, y0, x1, y1 = h["box"]
                same = []
                for b in got[1].get("hands") or []:
                    box = [round(b["box"][0] * sx), round(b["box"][1] * sy), round(b["box"][2] * sx), round(b["box"][3] * sy)]
                    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                    if x0 <= cx <= x1 and y0 <= cy <= y1:
                        same.append({**b, "box": box})
                if same:   # 土台でも手が見つからない所は、読めないまま崩れに残す
                    hands += [b for b in same if not any(b["box"] == o["box"] for o in hands)]
                    on_base += [b["box"] for b in same if b.get("bad")]
                    continue
            hands.append(h)
        bad = [f"手 {k}: {x}" for k, h in enumerate(hands, 1) for x in h.get("bad") or []]
        return {**hr, "readable": True, "hands": hands, "on_base": on_base,
                "bad": bad + [f for f in hr.get("bad", []) if not str(f).startswith("手 ")]}

    def tell_steps(what):
        """裏の描き直しの、1 段ごとの知らせ（painter の on_step）。1 段目が済むまで何分も掛かるので、始めにも 1 回言う"""
        say(BEHIND_NOTE + what)

        def told(i, n):
            if on_step is not None:
                on_step(i, n)
            say(f"{BEHIND_NOTE}{what}（{i}/{n}）")
        return told

    def tried_strengths(size, box, kind) -> set:
        """この手・足・顔を元の絵で描き直して採らなかった強さ。同じ所を同じ強さで描き直しても、同じ指摘で捨てるだけだった（B-564）"""
        share = [box[0] / size[0], box[1] / size[1], box[2] / size[0], box[3] / size[1]]
        return {v for t in part_tried if t[0] == kind and len(t) > 3 and _same_place(t[1], share) for v in t[3]}

    def forget_strengths(size, regions):
        """直しを採った所は、絵が変わったので、どの強さももう一度試せる（回数の数えは残す）"""
        for box, kind in regions:
            share = [box[0] / size[0], box[1] / size[1], box[2] / size[0], box[3] / size[1]]
            for t in part_tried:
                if t[0] == kind and len(t) > 3 and _same_place(t[1], share):
                    t[3].clear()

    def note_part_try(size, regions, strength=None, counted=True):
        """描き直した所を数える。strength は元の絵を描き直した強さ（色の工程の絵の描き直しでは渡さない）。
        counted=False は、強さだけを控えて回数に入れない（広げた直しの 1 回で、後の工程の直しの回数を減らさない）"""
        for box, kind in regions:
            share = [box[0] / size[0], box[1] / size[1], box[2] / size[0], box[3] / size[1]]
            same = next((t for t in part_tried if t[0] == kind and _same_place(t[1], share)), None)
            if same is None:
                part_tried.append(same := [kind, share, 0, []])
            same[2] += int(counted)
            if len(same) < 4:
                same.append([])   # 前の版の途中保存は強さを持たない
            if strength is not None and strength not in same[3]:
                same[3].append(strength)

    def part_worn_out(size, box, kind):
        """この手・足・顔は、もう全部の強さで描き直したか。色の工程は元の絵を写して塗るので、元の絵で直らなかった手は、どの工程にも
        同じ形で出てくる。工程ごとに数え直すと、同じ手を下塗りから細部まで 3 回ずつ描き直し、筆が止まったまま進まなかった（B-511）"""
        share = [box[0] / size[0], box[1] / size[1], box[2] / size[0], box[3] / size[1]]
        return any(t[0] == kind and t[2] >= PART_TRIES and _same_place(t[1], share) for t in part_tried)

    def note_seam(seam, good):
        """つないで返した直しの縁と、つないで確かめた絵 good を覚える。あとの工程の検品（with_seams）が、その縁に食い違いが出ていないかを
        確かめる。1 枚の絵だけでは、1 本だけの食い違いを絵の形と区別できないので、確かめたときの形と比べる"""
        from PIL import ImageChops
        seam, good = seam.convert("L"), good.convert("RGB")

        def meets(old):   # 後の直しが前の縁にかかった所では、後の直しの形が正しい
            return old.size == seam.size and ImageChops.multiply(old, seam).getbbox() is not None
        st["seams"] = [*((s, good if meets(s) else g) for s, g in st.get("seams") or [] if s.size != seam.size or s.tobytes() != seam.tobytes()),
                       (seam, good)][-SEAMS_KEPT:]

    def keep_good(img):
        """食い違いの無かった絵を、縁の正しい形として覚える。線の絵から色の絵へ描き方が変わったあとも、同じ描き方の絵と比べられる"""
        slipped, new = [seam for seam, _spots in seam_slips(img)], img.convert("RGB")
        st["seams"] = [(s, g if any(s is x for x in slipped) else new) for s, g in st.get("seams") or []]
        for s, g in st["seams"]:
            key = seam_key(img, s, g) if g is new else None
            if key is not None:   # 自分と比べても食い違いは出ないので、測り直さない
                memo["seam_slips"][key] = (g, [])

    def seam_key(img, seam, good):
        """縁のまわりが変わっていない絵は測り直さないための名札。縁が無ければ None"""
        box = seam.resize(img.size).getbbox()
        if box is None:
            return None
        near = img.crop((max(0, box[0] - 64), max(0, box[1] - 64), min(img.width, box[2] + 64), min(img.height, box[3] + 64)))
        return img.size, img.mode, seam.tobytes(), near.tobytes(), id(good)

    def seam_slips(img):
        """前の直しの縁ごとの、線の食い違い [(縁の囲み, [(x, y)])]。食い違いのある縁だけ"""
        if img is None:
            return []
        seen, now, found = memo.get("seam_slips") or {}, {}, []
        for seam, good in st.get("seams") or ():
            key = seam_key(img, seam, good)
            if key is None:
                continue
            now[key] = seen[key] if key in seen else (good, mend_joins.slips(img, seam, good))   # good を持っておく（id を使い回させない）
            if now[key][1]:
                found.append((seam, now[key][1]))
        memo["seam_slips"] = now
        return found

    def rejoin_mask(img, k):
        """食い違いの残った直しの縁から、線の続きをたどった囲み。無ければ None"""
        from PIL import ImageChops
        out = Image.new("L", img.size, 0)
        for seam, spots in seam_slips(img):
            out = ImageChops.lighter(out, edge_joins.onward(img, seam.resize(img.size), spots, k))
        return out if out.getbbox() else None

    def joined(cur, tried, mask, name, whole=False):
        """囲みの中だけを差し替える直しを、外の続きとつなぐ（atelier/ai/edge_joins.py）。返すのは connect の辞書か、つながらなければ None。
        つながらない直しを絵に入れると、線と塗りが囲みの縁で分断されたまま、あとの工程が全部それをなぞる"""
        if tried is None:
            return None
        got = edge_joins.connect(cur, edge_joins.raw(tried), mask, whole=whole)
        if got["left"]:
            say(f"{name}は、直した所と外の線が {got['left']} か所つながらないので、絵に入れません")
            return None
        note_seam(got["seam"], got["image"])
        return got

    def aimed(img, rings, note, pen=False):
        """直す所の枠や丸 rings（L の絵の並び）ごとに、対象の形を選ぶ（mend_target）。返すのは (選んだ形を合わせた囲み, 選べなかった数)。
        枠や丸の中を全部描き直すと、手の隣の服や背景まで描き替わり、丸の縁で絵が切れた。同じ絵の同じ囲みは選び直さない。
        pen（利用者の赤ペン）でない囲みは、検品が見つけた崩れの場所。物の形がはっきり選べなければ、囲みそのものを直す所にする"""
        from PIL import ImageChops
        out, lost, plain = Image.new("L", img.size, 0), 0, []
        for ring_ in rings:
            key = (sha256(img.tobytes() + ring_.tobytes()).hexdigest(), note)
            seen = memo.setdefault("aimed", {})
            if key not in seen:
                if len(seen) > 24:
                    seen.clear()
                seen[key] = mend_target.choose(img, ring_, note)
            got = seen[key]
            if got is None or (not pen and got.plain):
                lost += 1
                if not pen:
                    out = ImageChops.lighter(out, ring_.convert("L"))
            else:
                out = ImageChops.lighter(out, got.mask)
                plain.append(got.plain)
        out.plain = bool(plain) and all(plain)   # 物の輪郭を持たない面だけ（切り抜かない）
        return out, lost

    def pieces_of(mask):
        """離れた囲みを 1 つずつに分ける"""
        import numpy as np
        from scipy import ndimage
        lab, count = ndimage.label(np.asarray(mask.convert("L")) > 127)
        return [Image.fromarray(((lab == k) * 255).astype(np.uint8), "L") for k in range(1, count + 1)]

    def redraw_joined(words, seed, cur, mask, strength, on_step, name, clean=True, tone=None, first=None, still=False, target=None, strict=False,
                      extend=True, drew=None, once=False):
        """囲みの中を描き直し、外の続きとつないだ絵を返す。つながらない所は、そこだけを描き足してからもう一度つなぐ。
        それでも残った食い違いは、縁を覚えて（note_seam）線画からの検品で見つけて直す。直しを捨てると、崩れた手や顔がそのまま残るため。
        strict（赤ペンの直し）のときだけは None を返し、呼ぶ側が強さと種を替えて描き直す。
        target は、mask の中から選んだ対象の形。渡すと、mask は模型に描かせてよい所になり、直すのは対象と、新しく出来た形だけになる。
        tone は描いた絵の色を合わせる関数、first はほかの囲みとまとめて描き直し済みの絵、still は囲みの外を 1 画素も変えないとき。
        drew（辞書）には、囲みを描いた絵（"first"）と、外の線へ描き足すために模型を呼んだ回数（"more"）を入れる。
        once は、描き足しても切れが減らなければ、そこで描き足しを終えるとき（あとの工程が線の上でつなぎ直す、裏の直し）。
        extend が偽のときは、外の線へ描き足さない。模型が囲みの縁をぼかして元の絵に重ねた絵（first）を、そのままつなぐだけにする"""
        def draw(image, where, turn):
            stop()
            if turn == 0 and first is not None:
                out = first
            else:
                # 模型に渡すのは、直す囲みそのもの。つなぎしろを取って広げると、同じ種でも別の手が描かれ、指の欠けた手になった。つなぐのは描けたあとの縁だけ
                out = painter.redraw(words, seed + 100 * turn, image, mask if turn == 0 and not aim else where,
                                     strength=strength if turn == 0 else JOIN_STRENGTH, clean=clean, on_step=on_step)
                if drew is not None and turn and out is not None:
                    drew["more"] = drew.get("more", 0) + 1
            stop()
            if out is None:
                return image
            if drew is not None and not turn:
                drew["first"] = out
            out = edge_joins.raw(out)
            out = out if out.size == image.size else out.resize(image.size)
            return tone(out) if tone else out
        if min(cur.size) < mend_joins.SIDE_LEAST:   # 線 1 本が数画素の小さい絵では、対象の新しい形と地を見分けられず、直した所をほとんど戻してしまう
            target = None
        aim = {} if target is None or not target.getbbox() else dict(room=mask, fit=lambda out, may: mend_target.fit(cur, out, target, may))
        if not extend and first is not None and not aim:
            plain = first.copy()   # copy は、重ねる前の絵（unpasted）を持たない。縁は模型がぼかして重ねた形のまま
            plain = plain if plain.size == cur.size else plain.resize(cur.size)
            got = edge_joins.connect(cur, tone(plain) if tone else plain, mask, still=still)
        else:
            got = edge_joins.settle(cur, target if aim else mask, draw, say=lambda t: say(f"{name}: {t}"), still=still,
                                    **({"worse": 1} if once else {}), **aim)
        if got["left"] and strict:
            say(f"{name}は、直した所と外の線が {got['left']} か所つながらないので、手を替えます")
            return None
        if got["left"]:
            say(f"{name}と外の線の食い違いが {got['left']} か所残りました。線画の検品で続けてつなぎます")
        note_seam(got["seam"], got["image"])
        return got["image"]

    def pen_over(cur, tried):
        """線画の囲みの中を模型で描き直した絵 tried の、変わった所だけを線画のペンで引き直す。引ける線が無ければ tried のまま返す。
        変わった所には線 1 本ぶんの余白（MENDED_ROOM）を足す。変わった画素だけに入れると、新しい線の縁が古い白で欠けてぎざぎざになった。
        太さは線画と同じ決め方にする（薄い線は細く、小さい顔の周りも細く）。同じ太さで引くと、小さい瞳の中が線で埋まった"""
        import numpy
        from PIL import Image as _Image
        from atelier.ai import figure_ink, scene_strokes, trace_lines
        from scipy import ndimage
        if tried.size != cur.size or min(cur.size) < mend_joins.SIDE_LEAST:   # 線 1 本が数画素の小さい絵では、線をたどれない
            return tried
        moved = (numpy.asarray(tried.convert("RGB")) != numpy.asarray(cur.convert("RGB"))).any(axis=2)
        paths = figure_ink.mended_paths(tried) if moved.any() else []
        if not paths:
            return tried
        paper = _Image.new("RGB", cur.size, "white")
        paths, major = figure_ink.by_weight(tried, paths)
        raw = (st.get("base") or {}).get("image")
        close = trace_lines.close_up(eyes_in_place(base_points(raw)), None, raw.size, cur.size) if raw is not None else None
        strokes = scene_strokes.fit_close(scene_strokes.ink(paper, paths, pen_brush, major_count=major, even=True), close)
        drawn = pencil_picture(strokes, cur.size)
        moved = ndimage.binary_dilation(moved, iterations=figure_ink.MENDED_ROOM)
        return tried if drawn is None else _Image.composite(drawn.convert("RGB"), cur.convert("RGB"), _Image.fromarray(moved))

    def pen_mend(cur, marked, i, defects, what="赤ペンで囲んだ所", first=0):
        """赤ペンで囲んだ所を、崩れの種類によらず直す。返すのは (直した絵, 直した物の名前か None, 変えた所の囲み)。
        まずゴミと塗り残しだけを道具で直し（redpen_local.repair）、それで直らない線の切れ・手・形は、囲みの中を模型で描き直して
        外の続きとつなぐ。前は道具で直せない物を囲んでも何も変わらず、「元の絵を残します」で終わった。
        線の工程では色の元の絵を直してから線を引き直す（線の絵を直に描かせると、線でない塗りの塊が混じる）。
        強さと種を替え、つながった物だけを返す。what は知らせに出す所の名前、first は前の回までに試した種の数（同じ種を繰り返さない）"""
        from atelier.ai import redpen_local
        fixed, name = redpen_local.repair(cur, marked, reference=(st.get("base") or {}).get("image"), defects=defects)
        if name or not can_fix or not hasattr(painter, "redraw") or cur is None or marked is None or not marked.getbbox():
            return fixed, name, marked
        base = (st.get("base") or {}).get("image")
        lines = pt.line_like(cur) and i >= LATE_FROM and base is not None and st.get("line_trace") is not None
        circle, target, loose = marked, None, False     # loose は、面の一部だけの直し。縁に色の境が残っても捨てない
        if getattr(marked, "ring", False):   # 利用者の囲みは目印。直すのは、囲みの中から選んだ対象の形
            kinds = {items.item_of(str(d)) for d in defects}
            target, lost = aimed(cur, pieces_of(marked), " ".join(map(str, defects)) if len(kinds) == 1 else "", pen=True)
            if lost:
                say(f"赤ペンの囲み {lost} か所は、中から直す物を選べませんでした。直す物に合わせて囲み直してください")
            if not target.getbbox():
                return cur, None, marked
            say(f"囲みの中から直す物を選びました（{target.histogram()[255]:,} 画素）")
        elif getattr(marked, "ring", None) is False:   # 画面で選び終えた形
            target = marked
        if target is not None:
            marked = target
            if getattr(target, "plain", False):
                circle, target, loose = target, None, True
            else:
                circle = mend_target.room(target, circle)

        def fitted(m, size):
            return m if m is None or m.size == size else m.resize(size, Image.Resampling.NEAREST)
        words = phase_prompt(i)
        for turn, strength in enumerate(FIXES, 1):
            stop()
            say(f"{what}を描き直しています（{turn}/{len(FIXES)} 回目、強さ {strength}）")
            tell(words)
            told, seed = tell_steps(f"{what}の {turn}/{len(FIXES)} 回目、強さ {strength}"), st["seed"] + 877 * (turn + first)
            if lines:
                wide = fitted(circle, base.size)
                better = redraw_joined(st["prompt"], seed, base, wide, strength, told, f"{what}の直し", target=fitted(target, base.size), strict=not loose)
                if better is None or (diff(base, better, wide)["inside"] or 0) < DIFF_MIN:
                    continue
                if target is not None:   # 形が変わって対象の外へ出来た線も、引き直す
                    from PIL import ImageChops
                    new = ImageChops.difference(base.convert("L"), better.convert("L")).point(lambda v: 255 if v > 24 else 0)
                    marked = ImageChops.lighter(target, fitted(new, cur.size))
                out, area = reink(better, cur, marked, f"{what}の直しの線")
            else:
                out, area = redraw_joined(words, seed, cur, circle, strength, told, f"{what}の直し", clean=False, target=target, strict=not loose), circle
            if out is not None and (lines or (diff(cur, out, marked)["inside"] or 0) >= DIFF_MIN):
                return out, "囲んだ所の描き直し", area
        return cur, None, marked

    def redraw_on_base(raw, spots, words, seed, strength, on_step, name, drawn=None, first=None):
        """土台（元の色の絵）の、同じ種類の囲み spots（枠と hand / foot / face の組）の中だけを裏で描き直す。
        直した所を測り、崩れが軽くなり、ほかの手・足・顔が重くならず、汚れも増えないときだけ返す。だめなら None（元の絵のまま）。
        手は、指の点の測りだけで決めない。指の点は、軽く曲げた手や奥へ向いた手を読み違え、自然な手に直った描き直しも捨てた。
        元の手と見比べた判定（Checks.hand_change）がはっきり良ければ、指の点で軽くならなくても採り、はっきり悪ければ、軽くなっても採らない。
        軽くなった手も、見比べの点が HAND_GAIN に届かなければ採らず、元の手を残す。
        判定で採った手を後の段で替えるのは、判定がもう一度はっきり良いと言うときだけにする（指の点の読み違いで、良い手を失わない）。
        first は 1 つも直していない元の絵。前の強さの段で、指の点が軽いだけの崩れた手を採っていると、次の段の良い手との差が小さくなって
        選べない。元の手よりはっきり良く、今の手よりも良ければ、その段の手を選ぶ（強さの段の中で一番良い手が残る）。
        アタリの直しと、線画の工程で見つけた手の直しが、同じ基準で採る。drawn は、ほかの囲みとまとめて描き直し済みの絵。
        外の線へ描き足してつないだ絵が採れなかったときは、描き足す前の絵（模型が囲みの縁をぼかして重ねた絵）でも同じ基準で確かめる。
        描き足しは模型をもう一度呼んで囲みのまわりを描くので、直った手を、検品が崩れと読む形に変えることがある。本物の回では、描き足した手が
        「軽くならなかった」で落ち、残りの強さの段も全部落ちて、手は崩れたままだった。描き足す前の絵は、同じ検品を 2 か所とも通った（B-889）"""
        mask = _mask(raw.size, spots)
        keys = {"hand": "hands", "foot": "feet", "face": "faces"}

        def flaws_at(res):
            """囲みの中の崩れ。何も見つからなければ None（消えた手を直ったと数えない）"""
            found = [h for (x0, y0, x1, y1), kind in spots for h in res.get(keys[kind]) or [] if h.get("box")
                     and x0 <= (h["box"][0] + h["box"][2]) / 2 <= x1 and y0 <= (h["box"][1] + h["box"][3]) / 2 <= y1]
            return [x for h in found for x in h.get("bad") or []] if found else None

        tags = st.get("base_tags")
        old = hands_of(raw, tags)
        before = flaws_at(old)
        shares = [[b[0] / raw.width, b[1] / raw.height, b[2] / raw.width, b[3] / raw.height] for b, _kind in spots]
        judged = any(_same_place(s, b) for s in shares for b in judged_hands)

        def weigh(fixed):
            """描き直した絵 fixed を採るか。採るなら、元の手と見比べた判定で選んだか（真偽）。採らないなら None"""
            new = hands_of(fixed, tags)
            after = flaws_at(new)
            lighter = after is not None and before is not None and _severity(after) < _severity(before)
            gains = hand_change(raw, fixed, spots) if after is not None and before is not None else []
            if any(g is not None and g < -1 for g in gains):
                say(f"裏で描き直した{name}は、元の{name}より形が悪いので採りません")
                return None
            chosen = bool(gains) and all(g is not None and g > 1 for g in gains)
            if not chosen and not judged and first is not None and first is not raw and gains and all(g is not None and g > 0 for g in gains):
                whole = hand_change(first, fixed, spots)
                chosen = bool(whole) and all(g is not None and g > 1 for g in whole)
            if not chosen and (judged or not lighter):
                weights = "" if before is None else f"（崩れの重さ {_severity(before):g} → {'読めない' if after is None else format(_severity(after), 'g')}）"
                say(f"裏で描き直した{name}は、崩れが軽くならなかったので採りません{weights}")
                return None
            if not chosen and any(g is not None and g < HAND_GAIN for g in gains):
                # 指の点が軽くなっただけでは採らない。小さい手では、読める元の手を、溶けた指に替えても崩れなしと読む
                whole = hand_change(first, fixed, spots) if first is not None and first is not raw and min(g for g in gains if g is not None) > -HAND_GAIN / 2 else []
                if not whole or any(g is not None and g < HAND_GAIN for g in whole):
                    say(f"裏で描き直した{name}は、元の{name}より良くなったと言えないので採りません")
                    return None
            if any(kind == "hand" for _box, kind in spots) and hand_lost_skin(raw, fixed, spots):
                say(f"裏で描き直した{name}は、頼んでいない手袋のように肌の色が消えたので採りません")
                return None
            # 判定で良くなった手そのものは、指の点の重さでもう一度落とさない。ほかの手・足・顔は、今まで通り 1 つも悪くさせない
            better = [_nearest_box(old.get("hands"), box) for box, _kind in spots] if chosen else []
            if any(kind != "hand" or box not in better for box, kind in broken_parts(old, new, mask)):
                say(f"裏で描き直した{name}は、正しかったほかの所を崩したので採りません")
                return None
            if pd.spots_added(raw, fixed) > SPECKS_MOST or admit(raw, fixed, f"「{name}」の土台の直し") is raw:
                return None
            return chosen

        # 手・足・顔の形には切り抜かない。模型は袖口や襟も手や顔とそろえて描くので、手だけを切り抜くと、元の袖口と合わずに欠片が残った
        drew = {}
        fixed = redraw_joined(words, seed, raw, mask, strength, on_step, f"裏で描き直した{name}", first=drawn, drew=drew, once=True)
        if fixed is None:
            return None
        chosen = weigh(fixed)
        if chosen is None and drew.get("more") and drew.get("first") is not None:
            say(f"裏で描き直した{name}を、外の線へ描き足す前の形でも確かめます")
            fixed = redraw_joined(words, seed, raw, mask, strength, on_step, f"裏で描き直した{name}", first=drew["first"], extend=False)
            chosen = None if fixed is None else weigh(fixed)
        if chosen is None:
            return None
        if chosen:
            judged_hands.extend(shares)
        return fixed

    def hand_lost_skin(raw, fixed, spots) -> bool:
        """手の描き直しで、肌の手が手袋などの別の色に変わったか（ai/hand_color.py）。指の点を読む部品が無ければ、比べずに偽"""
        from atelier.ai import hand_color
        old, new = finger_bones(raw), finger_bones(fixed)
        return any(hand_color.skin_lost(raw, fixed, old, new, box, st["prompt"]) for box, kind in spots if kind == "hand")

    hand_change_told = []

    def hand_change(raw, fixed, spots) -> list:
        """手の囲みごとの判定（Checks.hand_change）。手でない・判定が無い・検品の側が判定を持たないときは空。
        判定が使えないときは、指の点の測りだけで採ることを 1 枚の絵で 1 回知らせる（黙って粗い採り方に戻さない）"""
        if any(kind != "hand" for _box, kind in spots) or getattr(getattr(checks, "inner", checks), "hand_change", None) is None:
            return []
        got = checks.hand_change(raw, fixed, [box for box, _kind in spots])
        if not got.get("readable"):
            if not hand_change_told:
                hand_change_told.append(True)
                say(f"描き直した手を元の手と見比べられないので、指の点の測りだけで採るかを決めます（{got.get('reason') or '訳は分かりません'}）")
            return []
        return list(got.get("gains") or [])

    def redraw_limb(raw, limb, words, seed, strength, told, mask):
        """骨の長さが食い違う腕か脚 limb（limb_check.broken の 1 つ）を、土台の、その骨に沿った帯 mask の中だけ裏で描き直す。
        体の点を読み直し、骨の比が合い、ほかの腕・脚・手が悪くならないときだけ返す"""
        from atelier.person import limb_check
        fixed = redraw_joined(words, seed, raw, mask, strength, told, f"裏で描き直した{limb['name']}", target=aimed(raw, [mask], limb["name"])[0])
        if fixed is None:
            return None
        now = points(fixed)
        if not limb_check.settled(limb, points(raw), now):
            say(f"裏で描き直した{limb['name']}は、骨の長さがまだ合わないので採りません")
            return None
        tags = st.get("base_tags")
        if broken_parts(hands_of(raw, tags), hands_of(fixed, tags), mask) \
                or pd.spots_added(raw, fixed) > SPECKS_MOST or admit(raw, fixed, f"「{limb['name']}」の土台の直し") is raw:
            return None
        return fixed

    def settle_limbs():
        """アタリの仕事: 元の絵の腕・脚の骨の長さの食い違い（前腕が上腕の 2 倍より長い、3 本目の腕をまたいだ骨）を、裏で直す。
        前は食い違いを数えるだけで「直す手がありません」と残し、その骨のまま線画へ進んだ。返すのは採った直しの数"""
        from atelier.person import limb_check
        base = st.get("base") or {}
        if base.get("kind") != "person" or base.get("image") is None or not hasattr(painter, "redraw") or not can_fix \
                or not re.search(r"\b(?:1girl|1boy|1other|solo)\b", st["prompt"]):
            return 0   # 2 人より多い絵では、体の点が別の人の腕をまたいで読まれるので、骨の比で直さない
        took, given_up, tried = 0, set(), 0
        while True:
            stop()
            raw = st["base"]["image"]
            limb = next((b for b in limb_check.broken(base_points(raw)) if b["name"] not in given_up), None)
            if limb is None:
                return took
            fixed = None
            ways, count = other_ways(limb_check.mask(raw.size, limb))
            for strength, area, turn in ways:
                tried += 1
                say(f"アタリ: 元の絵の{limb['name']}（{limb['why']}）を裏で描き直しています（強さ {strength}）")
                tell(limb["words"])
                fixed = redraw_limb(raw, limb, limb["words"], st["seed"] + 911 * tried, strength,
                                    tell_steps(f"元の絵の{limb['name']}の {turn}/{count} 回目、強さ {strength}"), area)
                stop()
                if fixed is not None:
                    break
            if fixed is None:
                given_up.add(limb["name"])
                say(f"アタリ: 元の絵の{limb['name']}は、強さを替えても骨の長さが合いませんでした。残った崩れとして数えます")
                unsettled(limb["name"], f"{limb['name']}の{limb['why']}")
                continue
            unsettled(limb["name"], None)
            took += 1
            put_base(fixed)
            follow_atari()

    def other_ways(mask):
        """土台の 1 か所を直す手の並び（強さ, 描かせる囲み, 何回目か）。強さを 1 段ずつ上げ、それでも合わなければ、囲みを広げて描き直す。
        前は強さを替え切った所で「元の絵のまま進みます」と言い、崩れた絵を次の工程へ渡した"""
        ways = [(strength, mask) for strength in FIXES] if _share(mask) <= GROW_MOST else []
        for strength in FIXES[1::2]:
            wide = edge_joins.grown(mask, max(8, round(max(mask.size) / 40)))
            if _share(mask) <= GROW_MOST and _share(wide) <= GROW_MOST:
                ways.append((strength, wide))
        return [(strength, area, k) for k, (strength, area) in enumerate(ways, 1)], len(ways)

    def unsettled(name, why):
        """土台で直しきれなかった崩れ。why が None なら直った。残った物は最後の検品の「残っている崩れ」に必ず数え、完成として渡さない"""
        base = st.get("base") or {}
        kept = {k: v for k, v in (base.get("unsettled") or {}).items() if k != name}
        if why:
            kept[name] = why
        st["base"] = {**base, "unsettled": kept}

    def settle_background():
        """アタリの仕事: 床の線と、壁や天井の線の集まる高さが食い違う背景を、裏で元の絵で直す（vanish_point.contradiction）。
        人物は 1 画素も変えない。食い違いが消え、手・足・顔が重くならないときだけ採る。返すのは採った直しの数"""
        import numpy as np
        from PIL import Image
        from atelier.ai import object_scale, vanish_point
        base = st.get("base") or {}
        raw = base.get("image")
        if raw is None or not hasattr(painter, "redraw") or not can_fix \
                or any(word in st["prompt"].lower() for word in vanish_point.SLOPES):
            return 0
        person = base.get("kind") == "person"
        pts = base_points(raw) if person else {}
        scale = object_scale.metre(pts) if pts else None
        labels = pt.parts(raw) if person else None
        if person and (scale is None or labels is None):
            return 0   # 人物の範囲が読めなければ、背景だけを直せない
        head = 0.24 * scale if scale else None   # 頭の高さは 24 センチとみる（eye_row と同じ）
        wrong = vanish_point.contradiction(raw, pts or None, head)
        if wrong is None:
            return 0
        upper, lower = wrong["rows"]
        behind = np.asarray(labels) == 0 if person else np.ones((raw.height, raw.width), bool)
        if wrong["side"] == "lower":
            behind[:min(upper, lower)] = False
        else:
            behind[max(upper, lower):] = False
        mask = Image.fromarray(behind.astype(np.uint8) * 255)
        where = "床" if wrong["side"] == "lower" else "壁と天井"
        words, tags = "background, consistent one-point perspective, straight lines, same vanishing point", st.get("base_tags")
        under, gap = raw, abs(upper - lower)     # under は、まだ合わないが元より合っている直し。次の手の下絵にする（絵には入れない）
        for tried, strength in enumerate((*FIXES, *FIXES[1::2]), 1):
            stop()
            say(f"アタリ: 背景の遠近が合っていません（上の線は {upper} 行目、床の線は {lower} 行目へ集まる）。元の絵の{where}を裏で描き直しています（強さ {strength}）")
            tell(words)
            fixed = redraw_joined(words, st["seed"] + 733 * tried, under, mask, strength,
                                  tell_steps(f"元の絵の{where}の {tried}/{len(FIXES) + len(FIXES[1::2])} 回目、強さ {strength}"), f"裏で描き直した{where}", still=True)
            if fixed is None:
                continue
            still_off = vanish_point.contradiction(fixed, pts or None, head)
            unharmed = _severity(hands_of(fixed, tags).get("bad", [])) <= _severity(hands_of(raw, tags).get("bad", [])) \
                and pd.spots_added(raw, fixed) <= SPECKS_MOST and admit(raw, fixed, "「背景の遠近」の土台の直し") is not raw
            if unharmed and still_off is None and vanish_point.measure(fixed, pts or None, head) is not None:
                put_base(fixed)
                unsettled("背景の遠近", None)
                follow_atari()
                return 1
            if unharmed and still_off is not None and abs(still_off["rows"][0] - still_off["rows"][1]) < gap:
                under, gap = fixed, abs(still_off["rows"][0] - still_off["rows"][1])
                say("裏で描き直した背景は、遠近が前より合ってきました。まだ合わないので、続けて描き直します")
            else:
                say("裏で描き直した背景は、遠近がまだ合わないか、ほかの所が崩れたので採りません")
        say("アタリ: 背景の遠近は、手を替えて描き直しても合いませんでした。残った崩れとして数えます")
        unsettled("背景の遠近", "背景の遠近が合っていない（床の線と、壁や天井の線の集まる高さが違う）")
        return 0

    def eye_row(raw, pts):
        """目の高さの行。奥へ向かう線の消失点か、人物の腰より上の地平線（atari_strokes.perspective と同じ見方）。測れなければ None"""
        from atelier.ai import object_scale, vanish_point
        scale = object_scale.metre(pts)
        found = vanish_point.measure(raw, pts, 0.24 * scale) if scale else None   # 頭の高さは 24 センチとみる（私の推測）
        if found is not None:
            return found["point"][1]
        got = pt.horizon(raw)
        hips = [pts[k][1] for k in ("left_hip", "right_hip") if k in pts]
        return got["row"] if got.get("readable") and hips and got["row"] < min(hips) else None

    def settle_things():
        """アタリの仕事: 人物と比べて、物の大きさが本物とあり得ないほど違う所を、裏で元の絵で直す。返すのは採った直しの数。
        本物の大きさは object_scale の表。直した絵で同じ物が見つかり、大きさが合い、手の崩れが増えないときだけ採る"""
        from atelier.ai import object_scale
        base = st.get("base") or {}
        if base.get("kind") != "person" or base.get("image") is None or not hasattr(painter, "redraw") or not can_fix \
                or not re.search(r"\b(?:1girl|1boy|1other|solo)\b", st["prompt"]):
            return 0   # 2 人より多い絵では、体の点がどの人の物か決まらず、奥行きの物差しにならない
        took, given_up, tried, tags = 0, [], 0, st.get("base_tags")

        def off(img):
            got = checks.things(img)
            if not got.get("readable") or "things" not in got:
                return None, []
            pts = points(img) if img is not st["base"]["image"] else base_points(img)
            return got["things"], object_scale.disagreements(got["things"], pts, st["prompt"], eye_row(img, pts))

        while True:
            stop()
            raw = st["base"]["image"]
            _all, wrong = off(raw)
            thing = next((t for t in wrong if not any(t["label"] == g["label"] and _same_place(t["box"], g["box"]) for g in given_up)), None)
            if thing is None:
                return took
            words, mask = f"normal-sized {thing['label']}, realistic scale", object_scale.mask(raw.size, thing)
            fixed = None
            ways, count = other_ways(mask)
            under, gap = raw, abs(math.log(max(thing["ratio"], 1e-3)))     # まだ合わないが元より合っている直しは、次の手の下絵にする
            for strength, area, turn in ways:
                tried += 1
                say(f"アタリ: {thing['why']}。元の絵の{thing['name']}を裏で描き直しています（強さ {strength}）")
                tell(words)
                new = redraw_joined(words, st["seed"] + 577 * tried, under, area, strength,
                                    tell_steps(f"元の絵の{thing['name']}の {turn}/{count} 回目、強さ {strength}"),
                                    f"裏で描き直した{thing['name']}", target=aimed(raw, [mask], "")[0])
                if new is None:
                    continue
                found, still = off(new)
                there = [b for label, b in found or [] if label == thing["label"] and _same_place(b, mask.getbbox())]
                same = [t for t in still if t["label"] == thing["label"] and _same_place(t["box"], mask.getbbox())]
                unharmed = bool(there) and _severity(hands_of(new, tags).get("bad", [])) <= _severity(hands_of(raw, tags).get("bad", [])) \
                        and pd.spots_added(raw, new) <= SPECKS_MOST and admit(raw, new, f"「{thing['name']}」の土台の直し") is not raw
                if unharmed and not same:
                    fixed = new
                    break
                left_gap = max((abs(math.log(max(t["ratio"], 1e-3))) for t in same), default=math.inf)
                if unharmed and left_gap < gap:
                    under, gap = new, left_gap
                    say(f"裏で描き直した{thing['name']}は、大きさが前より合ってきました。まだ合わないので、続けて描き直します")
                    continue
                say(f"裏で描き直した{thing['name']}は、大きさがまだ合わないか、ほかの所が崩れたので採りません")
            if fixed is None:
                given_up.append(thing)
                say(f"アタリ: {thing['why']}。手を替えて描き直しても合いませんでした。残った崩れとして数えます")
                unsettled(thing["name"], thing["why"])
                continue
            unsettled(thing["name"], None)
            took += 1
            put_base(fixed)
            follow_atari()

    def put_base(fixed):
        """直した土台を、これから先の全部の工程（線・色・後の描き直し）の元にする"""
        st["base"] = {**st["base"], "image": fixed}
        if st.get("pro_foundation"):
            st["pro_foundation"] = (st["pro_foundation"][0], fixed)

    def finger_bones(raw):
        """元の絵の手ごとの関節 21 点。手の模型が動かない所では空（指の骨を引かないだけで、アタリは続ける）"""
        if not hasattr(checks, "finger_points"):
            return []
        try:
            got = checks.finger_points(raw)
            return got["hands"] if got.get("readable") and "hands" in got else []
        except Exception as e:   # noqa: BLE001  手の模型の故障でアタリ全体を止めない。訳は知らせる
            say(f"指の骨を測れませんでした（{type(e).__name__}: {e}）")
            return []

    BASE_PARTS = {"hand": "手", "foot": "足", "face": "顔"}

    def settle_base():
        """アタリの仕事の 1 つ目: 裏で、元の絵の手・足・顔の崩れを直しきる。返すのは採った直しの数。
        前は崩れを知らせるだけで、アタリは崩れた絵の上に目安の線を引き、線画に入ってから同じ手を直した。線になった手は検品が
        読めず、線の上の描き直しは指のある手を指の無い塊に変えた。色の絵の間なら、測れて、模型も手の形を描ける。
        同じ種類の崩れ（手、足、顔）は、全部を 1 回の描き直しにまとめ、良くなった所だけを 1 か所ずつ採る。残った所だけを次の強さで描き直す。
        絵を広げて描く直しは、囲みの大きさに関わらず 1 回で一発の絵の約 2.6 枚分の時間が掛かる。1 か所ずつ 4 段の強さを順に試すと、
        手と足が 4 か所崩れた絵で 16 回になり、アタリから先へ進まなかった（B-510）。種類ごとに強さの段の数で必ず終わる"""
        from atelier.person import hand_check as handcheck

        base = st.get("base") or {}
        if base.get("kind") not in ("person", "face") or base.get("image") is None or not hasattr(painter, "redraw") or not can_fix:
            return 0
        took, tried, first = 0, 0, base["image"]
        if not base.get("parts_tried"):   # 元の絵が新しくなったときだけ、数え直す（同じ元の絵でアタリへ戻った回は、試した強さを覚えておく）
            part_tried.clear()
            judged_hands.clear()
            st["base"] = {**base, "parts_tried": True}
        for kind in ("hand", "foot", "face") if base["kind"] == "person" else ("face",):
            name = BASE_PARTS[kind]
            ways = [(v, None, v) for v in FIXES]   # （強さ, 広げる倍率, 試した印）
            skip, is_small = (), lambda b: max(b[2] - b[0], b[3] - b[1]) <= SMALL_HAND   # 小さい手には試さない強さ
            if kind == "hand" and painter.scale_cap is not None:   # 標準の画質で直す回だけ。ほかの回は、初めから広げて描いている
                enlarges = getattr(painter, "redraw_enlarges", None)
                if enlarges is None or enlarges(st["base"]["image"].size):
                    ways.append((*WIDE_FIX, f"{WIDE_FIX[0]}x{WIDE_FIX[1]}"))
                    skip = FIXES[1:]
                else:   # メモリが足りず広げられない機械では、広げた番も同じ大きさで描くだけになる。同じ強さを 2 回描かず、一番強い 1 回を残す
                    skip = FIXES[1:-1]
                if min(st["base"]["image"].size) < mend_joins.SIDE_LEAST:   # 線 1 本が数画素の小さい絵では、大きさで手を見分けられない
                    skip = ()
            queue, turn = [*ways, (None, None, None)], 0
            while queue:
                strength, wide, mark = queue.pop(0)
                stop()
                raw = st["base"]["image"]
                res = hands_of(raw, st.get("base_tags"))
                spots = [(tuple(b), k) for b, k in handcheck.bad_regions(res) if k == kind] if res.get("readable") else []
                if not spots:
                    break
                if strength is None:
                    say(f"アタリ: 元の絵の{name}は、強さを替えて描き直しても {len(spots)} か所残りました。残った崩れとして数えます")
                    break
                if mark in skip:
                    # 小さい手を広げずに描くと、指が模型の升目に入りきらず、強さを替えても指は分かれない。広げて描く番まで飛ばす。
                    # 試した数には入れる（線画からあとの工程で、飛ばした強さを 1 つずつ試し直さない）
                    small = [(b, k) for b, k in spots if is_small(b)]
                    note_part_try(raw.size, [x for x in small if mark not in tried_strengths(raw.size, *x)], mark)
                spots = [(b, k) for b, k in spots if mark not in tried_strengths(raw.size, b, k)]
                if not spots:
                    continue
                tried, turn = tried + 1, turn + 1
                most = turn + len([way for way in queue if way[0] is not None and not (way[2] in skip and all(is_small(b) for b, _k in spots))])
                words = fix_words(spots, st["prompt"])
                say(f"アタリ: 元の絵の{name} {len(spots)} か所をまとめて裏で描き直しています（{turn}/{most} 回目、強さ {strength}{'、絵を広げて' if wide else ''}）")
                tell(words)
                seed = st["seed"] + 733 * tried
                drawn = painter.redraw(words, seed, raw, _mask(raw.size, spots), strength=strength, clean=True,
                                       on_step=tell_steps(f"元の絵の{name} {len(spots)} か所の {turn}/{most} 回目、強さ {strength}"),
                                       **({"max_scale": wide} if wide else {}))
                stop()
                note_part_try(raw.size, spots, mark, counted=not wide)
                better = False
                for spot in spots:
                    fixed = redraw_on_base(st["base"]["image"], [spot], words, seed, strength, on_step, name, drawn=drawn, first=first)
                    if fixed is not None:
                        took, better = took + 1, True
                        put_base(fixed)
                        forget_strengths(raw.size, [spot])
                if better and skip and not wide and any(is_small(b) for b, _k in spots):
                    # 弱い強さで軽くなった小さい手は、同じ強さを種だけ替えて続ける。強くすると指の形ごと変わってほとんど採れなかったが、同じ強さの 2 回目は
                    # 崩れが軽くなった（本物の模型の記録にある 4 回の全部）。前は 2 回目が線画の工程に回り、引き直した線の段差で絵ごと捨てていた。
                    # 採るたびに崩れが軽くなる（か、見比べてはっきり良い）ときだけ続くので、採れなくなった所で終わる
                    queue.insert(0, (strength, wide, mark))
                follow_atari()   # 採った手の線だけを、次の強さを試す前に画面で直す
        if took:
            raw = st["base"]["image"]
            request = checks.request(raw, st["prompt"])
            memo["base_parts"] = (raw, st["prompt"], request, hands_of(raw, st.get("base_tags")))
            if on_base is not None:
                on_base(raw.copy())
            say(f"アタリ: 元の絵を {took} か所直しました")
        return took

    def level_edges(img):
        """物と背景の境の、画素の段（ぎざぎざ）をならした絵。手と顔は 1 画素も変えない。手と顔を読めない絵は触らない"""
        parts = hands_of(img, st.get("base_tags"))
        if not parts.get("readable"):
            return img
        keep = [tuple(p["box"]) for key in ("hands", "faces") for p in parts.get(key) or [] if p.get("box")]
        face = pt.face_box(points(img))
        return edge_level.level(img, [*keep, *([tuple(face)] if face is not None else [])])[0]

    def settle_edges():
        """下塗りの前に、元の絵の縁のぎざぎざをならす。塗りと仕上げは元の絵の縁の色を手本にするので、残った段は完成の絵にそのまま
        出た（B-897）。線画と清書の線は、ならす前の絵から起こす。アタリでならすと、物の中の短い線が 1 本消えた（見比べの騎士の絵）"""
        base = st.get("base") or {}
        raw = base.get("image")
        if base.get("kind") not in ("person", "face") or raw is None or base.get("edges_level") or min(raw.size) < LIFT_LEAST:
            return
        st["base"] = {**base, "edges_level": True}   # 1 枚の元の絵に 1 回だけ（止めて続けたときも重ねて掛けない）
        new = level_edges(raw)
        if new is not raw:
            put_base(new)
            if polished.get("src") is raw:   # 横で進めている高画質の計算には、形の直しが入ったと数えさせない（その絵は polish_finish でならす）
                polished["src"] = new
            if on_base is not None:
                on_base(new.copy())

    def settle_face():
        """アタリの仕事: 全身の絵のように小さく写った顔の、溶けた瞳・二重のまぶた・途切れた髪を、裏で描き直す。返すのは採った数。
        小さい顔は模型の升目に目が入りきらず、検品が崩れと読まなくても形が決まっていない。前の Pro はそのまま写したので、うまく写せても
        一発の絵（Plus）と同じ止まりだった（F183）。絵を広げて顔の囲みの中だけを弱く描き直し、色は元の絵に戻す（keep_base_color）。
        囲みの外は 1 画素も変えない。体・服・背景まで描き込むと、折り目やしわが 5〜14% 薄くなり、正しかった所が悪くなった"""
        from PIL import ImageChops
        base = st.get("base") or {}
        raw = base.get("image")
        if polishes():
            return 0   # 仕上げのある頼みでは、形を直しきった原画の全体を、仕上げの前に 1 度だけ描き込む（polish_take）
        if base.get("kind") not in ("person", "face") or raw is None or base.get("face_drawn") or min(raw.size) < LIFT_LEAST or not hasattr(painter, "redraw") or not can_fix \
                or not re.search(r"\b(?:1girl|1boy|1other|solo)\b", st["prompt"]):
            return 0   # 2 人より多い絵では、体の点がどの人の物か決まらない
        before = base_points(raw)
        box = pt.face_box(before)
        if box is None or not all(k in before for k in ("left_eye", "right_eye")) \
                or math.dist(before["left_eye"][:2], before["right_eye"][:2]) > LIFT_EYES:
            return 0
        st["base"] = {**base, "face_drawn": True}   # 1 枚の元の絵に 1 回だけ（止めて続けたときも重ねて掛けない）
        tags, old_parts, old_request = st.get("base_tags"), hands_of(raw, st.get("base_tags")), checks.request(raw, st["prompt"])
        hands = [(tuple(h["box"]), "hand") for h in old_parts.get("hands") or [] if h.get("box") and h.get("seen", True)]
        mask = ImageChops.subtract(_mask(raw.size, [(box, "face")]), _mask(raw.size, hands))   # 顔の脇の手は、形を直し終えた物なので触らない
        for k in range(LIFT_TRIES):
            say("アタリ: 小さく写った顔と髪を裏で描き込んでいます")
            tell(st["prompt"])
            drawn = painter.polish(st["prompt"], st["seed"] + 389 + 101 * k, raw, mask, strength=LIFT, clean=True,
                                   on_step=tell_steps(f"小さく写った顔と髪の {k + 1}/{LIFT_TRIES} 回目、強さ {LIFT}"))
            stop()
            new = _inside(keep_base_color(raw, drawn.resize(raw.size) if drawn.size != raw.size else drawn), raw, mask)
            parts, request = hands_of(new, tags), checks.request(new, st["prompt"])
            worse = []
            if not request.get("readable") or set(_missing(request)) - set(_missing(old_request)) \
                    or _severity(_people(request) + _extra(request)) > _severity(_people(old_request) + _extra(old_request)):
                worse.append("頼んだ物")
            # 人物の拡張が無く、元の絵の手・足・顔も読めないときは、比べる物が無いだけで、悪くなったのではない。前はここで必ず捨て、
            # 描き直しに 3 回分の時間を使って、Plus と同じ顔のまま仕上げた（B-545）。頼んだ物・顔の位置・汚れは、拡張が無くても比べる
            blind = not old_parts.get("readable") and without_parts.CD in str(old_parts.get("reason") or "")
            if not blind and (not parts.get("readable") or broken_parts(old_parts, parts, mask)):
                worse.append("手・足・顔")
            if not _same_face(before, points(new)):
                worse.append("顔の位置")
            if pd.spots_added(raw, new) > SPECKS_MOST or admit(raw, new, "小さい顔の描き込み") is raw:
                worse.append("汚れ")
            if worse:
                say(f"裏で描き込んだ顔は、{'・'.join(worse)}が元の絵より悪くなったので採りません")
                continue
            put_base(new)
            memo["base_parts"] = (new, st["prompt"], request, parts)
            if on_base is not None:
                on_base(new.copy())
            say("アタリ: 小さく写った顔と髪を、裏で元の絵より良く描き込みました")
            follow_atari()
            return 1
        return 0

    # 大きい所（背景、腕・脚、物）から細かい所（手・足・顔）へ進み、最後に小さい顔を描き込む
    SETTLES = (settle_background, settle_limbs, settle_things, settle_base, settle_face)

    def polishes() -> bool:
        """この頼みは、仕上げの前に原画を高画質にするか"""
        return (prefer_quality and not line_art and not only_draw and "仕上げ" in names and can_fix and hasattr(painter, "redraw"))

    def polish_paint():
        """原画を広げて描き込む計算を、横で始める。1 回目は絵の全体、2 回目からは採れなかった顔・手・足の囲みの中だけ"""
        from PIL import Image
        img, k = polished["best"], polished["tries"]
        mask = Image.new("L", img.size, 255) if polished["left"] is None else _mask(img.size, polished["left"])
        words, at = st["prompt"], polished["seed"] + 389 + 101 * k
        behind.start(lambda on_step: painter.polish(words, at, img, mask, strength=POLISH, clean=True, on_step=on_step, sharp=True))

    def polish_start():
        """形を直しきった原画の高画質の計算を始める。線画の出口を出た所（清書の始め）で呼ぶので、清書からハイライトまでを
        描いている間に済む"""
        raw = (st.get("base") or {}).get("image")
        if polished or raw is None or not polishes() or min(raw.size) < LIFT_LEAST:
            return
        polished.update(src=raw, best=raw, left=None, tries=0, done=False, seed=st["seed"],
                        log={"seconds": [], "waited": 0.0, "kept": [], "taken": False})
        enlarges = getattr(painter, "redraw_enlarges", None)   # 広げて描けるかを見積もれる描き手にだけ、始める前に聞く
        try:
            flat = enlarges is not None and not enlarges(raw.size)
        except Exception:   # noqa: BLE001  見積もれなかった回は、今までどおり描いてから、実際に広げた倍率で決める
            flat = False
        if flat:
            polish_flat()
            return
        polish_paint()

    def polish_flat():
        """絵を広げて描けない機械では、高画質の描き込みをしない・採らない。同じ大きさで描き込んでも絵は細かくならず、
        小さな形（目、取っ手）だけが変わる。計算を待つ時間も無くなる"""
        polished["log"]["kept"].append(POLISH_FLAT)
        polished["done"] = True
        say("メモリが足りず、絵を広げて描けないので、高画質の描き込みはせずに、標準の画質のまま仕上げます")

    def polish_poll(wait=False):
        """高画質の計算が済んでいれば検品して採り、採れなかった顔・手・足は種を替えて次の計算を始める。wait なら全部済むまで待つ"""
        if polished and not polished["done"] and behind.thread is None:
            polish_paint()   # 止めて続けた回
        while polished and not polished["done"]:
            t0 = time.time()
            if not behind.ready(0.2 if wait else 0.0):
                stop()
                if not wait:
                    return
                polished["log"]["waited"] = round(polished["log"]["waited"] + time.time() - t0, 1)
                continue
            stop()
            polished["tries"] += 1
            polished["log"]["seconds"].append(behind.seconds)
            if behind.error is not None:
                e = behind.error
                if isinstance(e, Stopped):
                    raise e
                say(f"元の絵を高画質にできませんでした（{type(e).__name__}: {e}）。標準の画質のまま仕上げます")
                polished["log"]["error"] = f"{type(e).__name__}: {e}"
                polished["done"] = True
                return
            for key in ("scale", "widened"):   # 実際に広げた倍率と、線を保つ拡大を使えたか（描き手が絵に付けて返したときだけ）
                if getattr(behind.image, key, None) is not None:
                    polished["log"].setdefault(key, []).append(getattr(behind.image, key))
            if (getattr(behind.image, "scale", None) or 2.0) <= 1.0:   # 描いてみたら広げられなかった回（始めたあとで空きが減った）
                polish_flat()
                return
            if getattr(behind.image, "large", None) is not None:   # 縮める前の絵を残す。描き終えた絵の画素を増やすときに使う
                from atelier.ai import finer_picture
                was = polished["best"].size
                finer_picture.keep(keep, behind.image.large, was, None if polished["left"] is None else _mask(was, polished["left"]))
            polish_take(behind.image)
            if polished["left"] and polished["tries"] < POLISH_TRIES:
                polish_paint()
            else:
                polished["done"] = True

    def polish_take(drawn):
        """高画質の絵を元の絵と比べ、良くなった所だけを polished["best"] に採る。形が変わった・崩れた顔・手・足は、標準の画質で
        直しきった形のまま残し、left に入れて描き直しに回す。細かさの落ちた部位（折り目やしわが薄くなった服など）も元のまま残す"""
        import numpy as np
        old, first = polished["best"], polished["left"] is None
        area = None if first else _mask(old.size, polished["left"])
        new = keep_base_color(old, drawn.resize(old.size) if drawn.size != old.size else drawn)
        if area is not None:
            new = _inside(new, old, area)
        tags, log = st.get("base_tags"), polished["log"]
        was, was_request, was_points = hands_of(old, tags), checks.request(old, st["prompt"]), points(old)
        solo = bool(re.search(r"\b(?:1girl|1boy|1other|solo)\b", st["prompt"]))
        large, counted = getattr(drawn, "large", None), None   # 縮める前の絵と、その大きさで崩れの無かった手の囲み

        def worse_parts(pic):
            """元の絵より崩れた手・足・顔の（囲み, 種類, 訳）。読めなければ None"""
            nonlocal counted
            now = hands_of(pic, tags)
            if large is not None and hand_recount.wavering(now):
                if counted is None:
                    counted = hand_recount.clean_boxes(hands_of(large, tags), large.width / old.width)
                now = hand_recount.settled(now, counted)
            blind = not was.get("readable") and without_parts.CD in str(was.get("reason") or "")   # 人物の拡張が無く、比べる物が無い
            if not blind and was.get("readable") and not now.get("readable"):
                return None

            def told(box, kind):
                same = [n for n in now.get({"hand": "hands", "foot": "feet", "face": "faces"}[kind]) or []
                        if n.get("box") and _same_place(box, tuple(n["box"]))]
                return "、".join(dict.fromkeys(str(f) for n in same for f in n.get("bad") or [])) or "見つからなくなった"

            bad = [] if blind else [(box, kind, told(box, kind)) for box, kind in broken_parts(was, now, area)]
            for h in was.get("hands") or []:
                box = tuple(h["box"]) if h.get("box") else None
                if box is None or not h.get("seen", True) or any(b == box and k == "hand" for b, k, _w in bad):
                    continue
                low = [g for g in hand_change(old, pic, [(box, "hand")]) if g is not None and g < -1]
                if low:
                    bad.append((box, "hand", f"元の手と見比べて、はっきり悪い（{min(low):.2f}）"))
            face = pt.face_box(was_points)
            # 体の点が動いたと読んだ顔は、画素でも確かめる。点の読みは同じ顔でも揺れ、動いていない顔を「動いた」と読んだ（B-888）
            if solo and face is not None and not any(k == "face" for _b, k, _w in bad) and not _same_face(was_points, points(pic)) \
                    and source_polish.moved(old, pic, face):
                bad.append((tuple(face), "face", "目と鼻の位置が動いた"))
            return bad

        def asked_for(pic):
            now = checks.request(pic, st["prompt"])
            return not was_request.get("readable") or (
                now.get("readable") and not set(_missing(now)) - set(_missing(was_request))
                and _severity(_people(now) + _extra(now)) <= _severity(_people(was_request) + _extra(was_request)))

        if first:
            take, coarser = source_polish.finer_area(old, new, pt.parts(old))
            log["coarser"] = coarser   # 細かさが落ちたので元の絵のまま残した部位の番号
        else:
            take = np.asarray(area) > 0
        seen = 1 + sum(len(was.get(key) or []) for key in ("hands", "feet", "faces"))   # 手・足・顔と、体の点から取る顔の枠

        def put_back_worse(take):
            """take の所だけ描き込んだ絵から、崩れた手・足・顔の囲みを元の絵に戻す。返すのは (採る所, 絵, 残った崩れ, 戻した囲み, 記録)"""
            reach, put_back = {}, []
            # 崩れた囲みを元の絵に戻すたびに、組み直して測り直す。前は 3 回で打ち切り、3 回目に戻した囲みを組み直さないまま、
            # 戻す前の読みで「崩れた」と決めて、描き込みを丸ごと捨てた（B-888）。戻しても崩れと読まれる所は、囲みを広げて戻す
            # （描き込みが枠の外に足した物と、まわりの絵が変わって揺れた読みは、枠の中を戻しただけでは消えない）。
            # 1 回ごとに、どれかの囲みが 1 段広がるので、囲みの数に広げる段の数を掛けた回数より多くは回らない
            for _again in range(seen * len(POLISH_REACH) + 1):
                pic = source_polish.compose(old, new, take)
                bad = worse_parts(pic)
                if not bad or not take.any():
                    break
                wider = [b for b in bad if reach.get(b[:2], -1) + 1 < len(POLISH_REACH)]
                if not wider:
                    break
                keep = np.zeros(take.shape, bool)
                for box, kind, told in wider:
                    reach[(box, kind)] = reach.get((box, kind), -1) + 1
                    put_back.append([kind, [int(v) for v in box], told, POLISH_REACH[reach[(box, kind)]]])
                    keep |= np.asarray(_mask(old.size, [(box, kind)], POLISH_REACH[reach[(box, kind)]])) > 0
                take = source_polish.without(take, keep)
            return take, pic, bad, reach, put_back

        def dirty(pic):
            """描き込みで汚れが増えたか。返すのは (増えたか, 斑点, 1 画素の線)"""
            spots, thin = pd.loose_spots_added(old, pic), pd.thin_added(old, pic)
            return (spots > SPECKS_MOST or thin > pd.ALLOW["thin"][0]
                    or admit(old, pic, "高画質の描き込み", skip=("thin",)) is old), spots, thin

        # 画素を増やすとき（finer_picture.py）に、縮める前の絵を使ってよい所。元の大きさで細かさを比べると、縁のぎざぎざも
        # 細かさに数えて、くっきりした絵を捨てた。増やすときは、崩れと汚れの検品に通った所を全部使う
        broad, whole, torn, _reach, _log = put_back_worse(np.ones(take.shape, bool) if area is None else np.asarray(area) > 0)
        if torn is None or torn or not asked_for(whole) or dirty(whole)[0]:
            broad = np.zeros(take.shape, bool)
        if area is not None and polished.get("broad") is not None:
            broad = np.where(np.asarray(area) > 0, broad, polished["broad"])
        polished["broad"] = broad
        take, pic, bad, reach, put_back = put_back_worse(take)
        left = list(reach)
        if put_back:
            log.setdefault("put_back", []).extend(put_back)   # 元の絵のまま残した手・足・顔と、崩れと読んだ訳、戻した囲みの半径
        if bad:
            log["broken"] = [[kind, [int(v) for v in box], told] for box, kind, told in bad]   # 戻しても崩れと読んだ所（捨てた訳）
        why = ("手・足・顔を読めない" if bad is None else "手・足・顔が崩れた" if bad else "" if take.any() else "細かくならない")
        if not why and not asked_for(pic):
            why = "頼んだ物が変わった"
        if not why:
            # 斑点と 1 画素の線は、元の絵に線や点の無かった所に出た分だけを数える。線を保って広げると元の絵の線が細くくっきりし、
            # 絵の全体で数えると、汚れの無い絵が上限のすぐ手前まで増えた（斑点 6／8、1 画素の線 806／865。B-888）。
            # 数は、採らなかった回にどれで落ちたかを後から読めるように残す
            foul, log["spots"], log["thin"] = dirty(pic)
            if foul:
                why = "汚れが増えた"
        if why:
            log["kept"].append(why)
        else:
            polished["best"], log["taken"] = pic, True
            whole_hand = [b for b in counted or [] if take[round(b[1]):round(b[3]), round(b[0]):round(b[2])].mean() > 0.9]
            polished["counted"] = (polished.get("counted") or []) + whole_hand
            log["counted_large"] = [[round(v) for v in b] for b in polished["counted"]]
        from atelier.ai import finer_picture
        finer_picture.keep_reference(keep, level_edges(polished["best"]), broad)
        log["finer"] = round(float(broad.mean()), 3)   # 縮める前の絵を使ってよい所の割合
        # 囲みで残した所だけを種を替えて描き直す。絵の全体を採れなかった回は、顔と手だけを描き込む
        everyone = [(tuple(p["box"]), kind) for key, kind in (("faces", "face"), ("hands", "hand")) for p in was.get(key) or []
                    if p.get("box") and p.get("seen", True)]
        polished["left"] = left if not why else (left or everyone if first else polished["left"])

    def polish_finish():
        """仕上げの始めに、検品の済んだ高画質の原画を手本にする。計算が残っていれば待つ。
        計算を始めたあとに原画を直していたら（赤ペンなど）、直した所は直した絵のまま残す"""
        import numpy as np
        polish_poll(wait=True)
        if not polished or not polished["log"]["taken"]:
            return
        now, src, fine = st["base"]["image"], polished["src"], polished["best"]
        if now is fine:
            return
        if now is not src and now.tobytes() != src.tobytes():
            if now.size != src.size:
                return
            moved = (np.asarray(now.convert("RGB")) != np.asarray(src.convert("RGB"))).any(axis=2)
            fine = source_polish.compose(fine, now, moved)
            polished["counted"] = [b for b in polished.get("counted") or []
                                   if not moved[round(b[1]):round(b[3]), round(b[0]):round(b[2])].any()]
        fine = level_edges(fine)   # 広げて描き込むと、縁の段がくっきり戻る
        polished["counted_on"] = fine
        put_base(fine)
        if on_base is not None:
            on_base(fine.copy())

    def mend_hand_on_base(i, item, boxes, words, seed, strength, on_step):
        """線画の手の崩れが、なぞった元の土台にあるとき、土台の手の囲みだけを裏で描き直し、線画を引き直す。
        線だけを直すと、清書と塗りの元になる土台に崩れが残り、色の工程でまた同じ手を直した。
        直した手は土台で測り、崩れが軽くなったときだけ採る。返すのは (引き直した線画か None, 線画の囲み)"""
        raw, cur = st["base"]["image"], st["image"]
        sx, sy = raw.width / cur.width, raw.height / cur.height
        spots = [((round(b[0] * sx), round(b[1] * sy), round(b[2] * sx), round(b[3] * sy)), "hand") for b in boxes]
        line_mask = _mask(cur.size, [(tuple(b), "hand") for b in boxes])
        note_part_try(raw.size, spots, strength)
        fixed = redraw_on_base(raw, spots, words, seed, strength, on_step, item)
        if fixed is None:
            return None, line_mask
        forget_strengths(raw.size, spots)
        # 直しで崩れが増えたら、責任の判定が土台ごとここへ戻す
        mend_before.setdefault((i, item), (measure(i), dict(st)))
        return reink(fixed, cur, line_mask, f"引き直した{item}")

    def reink(fixed, cur, line_mask, name):
        """直した土台 fixed から線画を引き直し、今の線画 cur の line_mask のまわりだけを引き直した線にする。
        返すのは (線画, 引き直した線にした所の囲み)。つながらなければ何も変えずに (None, line_mask)"""
        kept, trace = dict(st), st["line_trace"]
        untouched = cur.tobytes() == trace.tobytes()
        put_base(fixed)
        try:
            line = (ink_scene if _explicit_scene(st["prompt"]) else ink_figure)(pen_brush)["image"]
        except Exception:
            st.clear()
            st.update(kept)
            raise
        # 引き直すと、囲みの外の線も数画素ずれる。外は今の線のまま（ほかの直しも残る）、手のまわりだけを引き直した線にする。
        # 囲みの縁でそのまま切り替えると、腕と袖の線がどれも縁で段になったので、2 枚の線が重なる所を通るように切り替える
        got = joined(cur, line, line_mask, name, whole=True)
        part = line_mask if got is None else got["seam"]
        tried = None if got is None else got["image"]
        if got is None:   # ほかに直した所の無い線画なら、引き直した線画をそのまま使う（つなぎ目が無い）
            if not untouched:
                st.clear()
                st.update(kept)
                return None, line_mask
            part = Image.new("L", cur.size, 255)
            tried = line
        tried = tried.convert(cur.mode)
        line_mask = part
        st["line_trace"] = _inside(line, trace, line_mask)
        before, after = kept.get("figure_ink_layout"), st.get("figure_ink_layout")
        if before and after and before[2].size == after[2].size == line_mask.size:
            # 道の組も、絵と同じく手の囲みの中だけを差し替える（前に別の所を直した線画でも、清書が道をそのまま使える。B-518）
            from atelier.ai import ink_splice
            import numpy
            st["figure_ink_layout"] = (*ink_splice.splice(*before[:2], *after[:2], numpy.asarray(line_mask.convert("L")) > 0),
                                       _inside(after[2], before[2], line_mask))
            shades = [(got.get("figure_ink_shadow") or {}).get("contours") or got["figure_ink_layout"][2] for got in (kept, st)]
            if st.get("figure_ink_shadow") or kept.get("figure_ink_shadow"):
                st["figure_ink_shadow"] = {"contours": _inside(shades[1], shades[0], line_mask)}
        if kept.get("ink_shadow_hatch") is not None:   # 線と一緒に斜線を引いていた版の途中保存。今の線画に斜線が入っているので覚えを残す
            st["ink_shadow_hatch"] = kept["ink_shadow_hatch"]
        if untouched:
            # 清書が引き直した線の道をそのまま使えるように、道の組の絵を採った線画にそろえる
            if st.get("figure_ink_layout"):
                st["figure_ink_layout"] = (*st["figure_ink_layout"][:2], tried)
            if st.get("scene_pen_layout"):
                st["scene_pen_layout"] = (scene_identity(tried), *st["scene_pen_layout"][1:])
        return tried, line_mask

    def part_inherited(i, item):
        """色の工程で見つけた手・足・顔の崩れが、工程の比べる相手（出口の形・数の見張り shape_guard と同じ: 線の絵に初めて
        色を付けた工程は土台、ほかは工程の入り口の絵）に既にあったか。既にあった崩れ（土台からある 6 本指。B-456）は出口の見張りが
        「新しく出た」と見ないので、工程の中で囲みを模型で描き直す。この工程が新しく崩した物は、出口の見張りが囲みを入り口の絵へ
        戻すか工程を塗り直して直す。新しい崩れを模型で描き直すと、入り口の絵に戻せば消える崩れの上に描き重ね、崩れの消えない
        描き直しを同じ囲みに 3 回掛けてから、出口の見張りが結局その工程を捨てた（tests/test_pro_finish_loop.py）。
        比べる相手が無い・読めないときは、新しいとは言えないので、既にあったとして工程の中で直す"""
        ent = (entry.get(i) or {}).get("image")
        cur = st.get("image")
        if ent is None or cur is None:
            return True
        ref = ent
        if pt.line_like(ent) and not pt.line_like(cur):
            ref = (st.get("base") or {}).get("image")
        if ref is None or pt.line_like(ref):
            return True
        got = memo.get("part_ref")
        if got is not None and got[0] is ref and got[1] == st["prompt"]:
            hr = got[2]
        else:
            hr = hands_of(ref, st.get("base_tags"))
            memo["part_ref"] = (ref, st["prompt"], hr)
        if not hr.get("readable") and not hr.get("bad"):
            return True
        return any(items.item_of(f) == item for f in hr.get("bad", []))

    def line_shape(i, item):
        """Pro の線画で、形・数の項目（items.SHAPE_ITEMS）を直す所か。線画は清書の前段階で、線の太さと色のほかはほぼ完成した絵
        （利用者の設計）。形・数・崩れ（指の本数、手足、顔、持ち物、体の比）は線画で直しきり、清書では形を直さない"""
        return (prefer_quality and not line_art and not only_draw and 0 <= i < n and names[i] == "線画"
                and item in LINE_SHAPE_ITEMS)

    def model_parts_at(i):
        """手・足・顔の囲みを模型で描き直してよい工程か（Pro）。線画と色の工程（下塗りから仕上げの前まで）。清書は線の太さ・色・
        きれいさだけを変える工程なので描き直さず、崩れた囲みを線画の形へ戻す（mends_for の region_reference の ref="line"）。
        元の絵がある回の塗り以降も描き直さない（over_base）"""
        if not prefer_quality or line_art or not 0 <= i < n - 1:
            return False
        return names[i] == "線画" or ("下塗り" in names and i >= names.index("下塗り") and not over_base())

    def queue_fix(i, item, flaws, res, k, why=None):
        """崩れを囲みの中だけで直す工程と、その項目の確かめ直しを差し込む。囲めない・手を替え尽くした崩れは、
        絵を前のまま残し、「残った崩れ」として次の工程へ進む（利用者に聞いて止まらない。絵の全体も描き直さない）。
        前の工程へ戻って描き直すこともしない（アタリの形・数の項目も、直りきらなければ残った崩れにする）。
        戻る描き直しは、崩れの減らない頼みで構図ラフとアタリの間を行き来し、1 枚の時間を何倍にも延ばした"""
        old = plan.need()
        if why is None and not can_fix and not prefer_quality:
            why = "この模型は囲みの中だけを直せません"
        if why is None and item in composition_mended and i > 2:
            # アタリで手を尽くした構成は、線画以降では振り直さない（監査の結論）
            why = "構成の直しはアタリで終えているので、ここでは描き直しません"
        if why is None and no_progress.get(tkey(i, item), 0) >= NO_PROGRESS:
            why = f"この工程で {NO_PROGRESS} 回続けて手を替えても、崩れの重さが変わりませんでした"
        if why is None and cleared.get(tkey(i, item), 0) >= NO_PROGRESS:
            why = f"直して消えた、または読めなくなったあとに、同じ崩れが {NO_PROGRESS} 回戻りました"
        if why is None and item in REPORT_ONLY:
            why = REPORT_ONLY[item]
        part_box = (prefer_quality and item in items.REGION_ITEMS and item in covers[i] and names[i] != "仕上げ"
                    and i >= LATE_FROM
                    and any(t == {"手": "hand", "足": "foot", "顔": "face"}[item] for _b, t in (res.get("regions") or [])))
        painted = over_base() and i > LATE_FROM + 1
        own_parts = part_box and not painted and part_inherited(i, item)
        shape_here = line_shape(i, item)
        if i >= 3 and item in items.SHAPE_ITEMS and not only_draw and not own_parts and not shape_here \
                and not (names[i] == "仕上げ" and item in items.REGION_ITEMS):
            # 線画から後の工程では形・数の項目を直さない（アタリで直しにいっている。後の工程で新しく出た形の崩れは、
            # 工程の出口の shape_guard がその工程の出力を採らない形で扱う）。直そうとすると色の絵の上で空振りして絵を崩した。
            # ただしパーツ（手・足・顔）は別。囲みの中だけを直す小さな直しなので、仕上げでも直す
            # （利用者の規則: パーツの直しはアタリと仕上げでやる）。仕上げの直しにも門・責任の判定・
            # 進まなかった直しの数えが効くので、空振りすれば戻して残った崩れにする（無制限には繰り返さない）。
            # 黙って捨てない。見つけた崩れは知らせ、残った崩れとして最後に出す（完成にしない）
            # 前に色の工程のパーツの直し（own_parts）で差し込んだ直しと確かめ直しが残っていれば外す。囲めなかった直し（主役に
            # 重ならない枠）のあとで確かめ直しだけが残ると、確かめ直す→直しを差し込む→囲めない、を止まらずに繰り返した
            for x in list(plan.steps[plan.pos + 1:]):
                if x["phase"] == i and x.get("item") == item and x["kind"] in ("mend", "recheck") and x["status"] == "todo":
                    plan.steps.remove(x)
            remaining[item] = [f"{names[i]}: {f}" for f in flaws]
            if painted:
                # 元の絵にもある崩れ（塗る前に試し終えた物）と、塗り重ねても残った崩れ。残った崩れとして 1 回だけ数え、工程ごとに知らせ直さない
                tell_left(names[i], item, flaws)
                grew(old)
                return
            where = ("この工程で新しく崩れた所なので、工程の出口の見張りが入り口の絵へ戻すか塗り直す"
                     if part_box else "形・数は構図ラフとアタリで直す。線画から後は確かめるだけ")
            say(f"「{names[i]}」の「{item}」はこの工程では直しません（{where}）。"
                "残った崩れとして最後に出します: " + "、".join(flaws[:3]))
            grew(old)
            return
        if why is None and shape_here and not hasattr(painter, "redraw"):
            # 囲みの中を描き直せない描き手（偽の模型など）は、ほかの工程と同じく直さずに残った崩れにする（落とさない）
            why = "この模型は囲みの中だけを直せません"
        new = mends_for(i, item, flaws, res, k) if why is None else []
        if shape_here:
            # 線画の形・数の崩れは、崩れた囲みだけを模型で描き直す（囲みの外は 1 画素も変えない）。絵全体を回す・描き直す手は使わない
            new = [candidate for candidate in new if candidate["how"].get("op") is None
                   and candidate["how"].get("mask") in ("regions", "boxes")]
            on_base = [list(b) for b in res.get("on_base") or ()]
            for candidate in new:
                if item == "手" and all(list(b) in on_base for b, _t in candidate["how"].get("regions") or [[None, None]]):
                    left_to_try = [(b, t) for b, t in candidate["how"]["regions"]
                                   if set(FIXES) - tried_strengths(st["image"].size, b, "hand")]
                    if not left_to_try:
                        candidate["how"] = None
                        continue
                    candidate["how"].update(on="base", regions=left_to_try)
            if why is None and new and not any(candidate["how"] for candidate in new):
                why = "元の絵の同じ所を、アタリからここまでに全部の強さで描き直して、どれも採れませんでした"
            new = [candidate for candidate in new if candidate["how"]]
        elif prefer_quality:
            # 色の工程のパーツの崩れは、その囲みだけを模型で描き直す（how の mask が regions。囲みの外は 1 画素も変えない。B-456）。
            # 清書は模型で描き直さない（形は線画で直しきる。清書の直しは線画の形へ戻す region_reference だけ）
            had = bool(new)
            new = [candidate for candidate in new if candidate["how"].get("op") in PURE_OPS
                   or (own_parts and candidate["how"].get("mask") == "regions" and model_parts_at(i)
                       and not all(part_worn_out(st["image"].size, b, t) for b, t in candidate["how"]["regions"]))]
            if why is None and had and not new and own_parts and model_parts_at(i):
                why = f"同じ所を、ここまでの工程で {PART_TRIES} 回、強さを替えて描き直しています"
        if why is None and not new:
            # 直す手が無い（大きく傾いた画角など）。確かめ直しだけを差し込むと、絵が変わらないまま確かめ直しを繰り返す。残った崩れにする
            why = "この崩れを直す手がありません"
        if why is None:
            if i == 2 and item in ("頼んだ物", "人数"):
                composition_mended.add(item)
            at = plan.last_pending(("mend",), i, item)
            at = plan.pos + 1 if at is None else at + 1
            plan.insert(new + ([] if plan.pending("recheck", i, item) else [step("recheck", i, item)]), at)
        else:
            for x in list(plan.steps[plan.pos + 1:]):
                if x["phase"] == i and x.get("item") == item and x["kind"] in ("mend", "recheck") and x["status"] == "todo":
                    plan.steps.remove(x)
            remaining[item] = [f"{names[i]}: {f}" for f in flaws]
            tries.pop(tkey(i, item), None)
            if painted and item in items.REGION_ITEMS:
                tell_left(names[i], item, flaws)
            else:
                say(f"「{names[i]}」の「{item}」は直りませんでした（{why}）。絵は前のまま残し、残った崩れとして次の工程へ進みます: "
                    + "、".join(flaws[:3]))
        grew(old)

    def tell_left(stage, item, flaws):
        """塗り以降で直さずに残す崩れを、項目ごとに 1 回だけ知らせる（同じ手を、工程ごとに新しい崩れのように言わない）"""
        told = memo.setdefault("left_told", set())
        fresh = [f for f in flaws if (item, re.sub(r"[\d.]+", "", str(f))) not in told]
        told.update((item, re.sub(r"[\d.]+", "", str(f))) for f in flaws)
        if fresh:
            say(f"「{stage}」の「{item}」は、塗り重ねでは直らない崩れです。形は描き直さず、残った崩れとして最後に出します: " + "、".join(fresh[:3]))

    def next_hand(i, item, s, how, k, pure):
        """絵が変わらなかった直し（空振り）と、門や見張りが採らなかった直しのあと、次の手を差し込む。どちらも
        進まなかった直し（no_progress）に数える（0.1.67 と同じ数え方）。空振りを別枠で数えると、強さの段を全部試し、
        絵の変わらない直しが 6 回続いた。模型の描き直しは、強さ・種・囲みが k で変わるので同じ囲みを次の段で描き直す。
        模型を使わない直し（純粋な操作）は同じ入力から同じ絵しか出ないので、同じ操作を繰り返さず、
        mends_for の次の段にある別の直し方へ進む。別の直し方が無ければ替える手は尽きている。
        門に採られなかった直しは、ここでは差し込まない（待っている確かめ直しが次の段を差し込む）。
        no_progress が NO_PROGRESS に届いたら差し込まない。確かめ直しで同じ崩れが残れば、queue_fix が残った崩れにする（無限に回らない）"""
        kk = tkey(i, item)
        no_progress[kk] = no_progress.get(kk, 0) + 1
        nk = max(k + 1, tries.get(kk, 0) + 1)
        tries[kk] = nk
        if s.get("rejected") or no_progress[kk] >= NO_PROGRESS:
            return
        old = plan.need()
        flaws = list(s.get("flaws", []))
        if pure:
            # 純粋な操作の次の手も純粋な操作だけにする。模型の描き直しへ移ると、色の差のように描き直すたびに
            # 崩れが増える項目を壊す（tests/test_phases.py の ColoringDefectsTest が守る）
            res = memo["measured"].get(i)
            alt = [x for x in mends_for(i, item, flaws, res[2] if res else {}, nk)
                   if (x.get("how") or {}).get("op") in PURE_OPS and (x.get("how") or {}).get("op") != how.get("op")]
            if not alt:
                no_progress[kk] = NO_PROGRESS   # 別の直し方が無い。同じ操作は同じ絵しか出さないので、これ以上は試さない
                say(f"「{item}」は、この直し方では絵が変わらず、ほかの直し方もありません")
                return
            plan.insert(alt[:1])
        else:
            plan.insert([step("mend", i, item, flaws=flaws, k=nk, how=how)])
        grew(old)

    def line_integrity(i, row):
        """色・仕上げの工程の出口で、清書の線が埋もれていないか確かめる（利用者の指摘、
        2026-11-27: 先の工程に行ったら壊れてても修正に戻らない）。工程は自分の範囲しか
        直さないので、後の工程が清書の線を埋めても、最終検品まで誰も気づかなかった。
        埋もれていたら清書のレイヤーから戻し、戻し切れなければ残った崩れとして数える
        （黙って完成にしない）。清書のレイヤー自体は書き換えない"""
        line = (st.get("layers") or {}).get("清書")
        img = st.get("image")
        if line is None or img is None or line.size != img.size:
            return
        if not strong_lines:
            return   # 線は下絵。色で消えてよい。清書の線を戻すと、位置の合わない粒と太線を焼き付けた（検証 46133315625）
        # 比べるのは線らしい画素だけ（pt.line_pixels: 線でない暗い塊は、後の直しで
        # 正しく消える物なので参照にしない）。仕上げや艶の描き重ねで線の縁が明るく
        # なったり、回す直しで線が数画素ずれたりするのは、埋もれではない
        core_l = pt.line_pixels(line)
        total = int(core_l.sum())
        if not total:
            return
        r = max(2, round(min(img.size) / 32))   # この近さに暗い画素があれば、線はそこにある

        def missing(im):
            # Pro の色の工程は、清書の線を重ねた見え方で見る（seen_lines。線の切れ端を色の絵へ焼き付けない。B-430）
            present = pt._dilate(pt.luminance(seen_lines(i, im, line, every=True)) < 80, r)
            return float((core_l & ~present).sum()) / total

        if missing(img) <= LINE_LOSS_MOST:
            return
        restored, _n = pt.restore_missing_lines(line, img)
        restored = admit(img, restored, f"「{names[i]}」の出口（線を戻す）", skip=LINE_SKIP)
        if restored is not img and missing(restored) < missing(img):
            st["image"] = restored   # 門を通した絵（上の admit）
            img = restored
            if row.get("image"):
                row["image"] = save_img(img, i, names[i])
            say(f"「{names[i]}」で埋もれた清書の線を、清書のレイヤーから戻しました")
        if missing(img) > LINE_LOSS_MOST:
            msg = f"清書の線が埋もれている（{names[i]}の出口で {missing(img):.0%}）"
            phase_left.setdefault(str(i), {})["線の完全性"] = [msg]
            remaining["線の完全性"] = [f"{names[i]}: {msg}"]

    def shape_of(img):
        """形・数の項目（items.SHAPE_ITEMS）の崩れ。線画から後の工程の出口で、工程の入り口の絵と比べるのに使う。
        頼んだ物・人数（頼んだ物の検品）と、色の絵なら手・足・顔（手の検品）で測る。線の絵の手・足の指は読めないので測らない
        （m_atari の説明と同じ）。読めなければ None（比べられない物を比べたことにしない）。同じ絵は 1 回だけ測る"""
        got = memo.get("shape")
        if got is not None and got[0] is img and got[1] == st["prompt"]:
            return got[2]
        lineish = pt.line_like(img)
        req = checks.request(img, st["prompt"])
        out = None
        if req.get("readable"):
            fl = _people(req) + _missing(req, lineart=lineish) + _extra(req) + _duplicates(req) + _fictional(req) + _inventory(req)
            ok = True
            if _has_face() and not lineish:
                bp = memo.get("base_parts")
                if bp is not None and bp[0] is img and bp[1] == st["prompt"] and bp[3] is not None \
                        and bp[3].get("readable") and not bp[3].get("bad"):
                    res = bp[3]   # 土台そのもので、土台の計測（base_parts）に崩れが無かったときだけ、その結果を使い回す（同じ絵を 2 度読まない。m_atari と同じ絞り）
                else:
                    res = hands_of(img, st.get("base_tags"))
                if res.get("bad"):
                    # 見つけた手・足が読めない（指がくっついた等）ときは、検品全体の readable が
                    # False でも崩れは数える。読めないことを理由に比べる物から外すと、その工程が
                    # 手を崩しても見張りが働かず、崩した出力が通った（検証 #44 の手の落ち方）
                    fl += list(res.get("bad", [])) if _is_person() else _face_bad(res)
                elif not res.get("readable"):
                    ok = False   # 何も見つからず、何も読めなかった。比べたことにしない
                if _is_person():
                    # 骨の比も比べる物に入れる。仕上げで測るだけでは、途中の工程が肘を崩しても
                    # （検証 #44 の left_elbow 0.25）どの工程の出口でも拾えなかった
                    pz = checks.pose(img)
                    if pz.get("readable"):
                        fl += list(pz.get("bad", []))
            out = [f for f in fl if items.item_of(f) in items.SHAPE_ITEMS] if ok else None
            unsure = unjudged_of(req)
            if out is not None:
                # 入り口と出口の 2 枚を比べるので、新しい 2 枚だけを持つ（工程ごとの絵を溜めない）
                memo["shape_unsure"] = [e for e in memo["shape_unsure"] if e[0] is not img][-1:] + [(img, [f for f in out if f in unsure])]
        memo["shape"] = (img, st["prompt"], out)
        return out

    def unjudged_of(req):
        """頼んでいない物のうち、頼みの一部かを思考の模型が判断できなかった物（request_check の judged・inv_judged が False）。
        判断できた物の言葉と同じ文は外す（判断できた方を正にする）。崩れとしては数える物で、工程の出力を捨てる理由にだけしない"""
        sure, unsure = set(), set()
        for got, judged in ((_extra(req), req.get("judged", True)), (_inventory(req), req.get("inv_judged", True))):
            (unsure if judged is False else sure).update(got)
        return unsure - sure

    def unsure_in(img, flaws):
        """shape_of が測った img の崩れのうち、判断できなかった頼んでいない物"""
        got = next((e[1] for e in memo["shape_unsure"] if e[0] is img), [])
        return [f for f in flaws if f in got]

    def light_owed(i, ref):
        """下塗りの出口で求めない頼んだ物: 手本（土台）では読めるのに、影と光を除いた手本（scene_strokes.unshaded）では読めない語。
        下塗りは陰を面ごとの 1 色にまとめる工程なので、陰と光でしか読めない語（眼鏡の光、赤い目、尖った耳など）は描けない。
        前はそれを下塗りに求め、どう塗り直しても同じ崩れが出て段が尽き、保留（0.1.384〜）や読み違いの扱い（0.1.433）になった。
        預けた語は影・明暗・ハイライトの出口で求める（pay_light_owed）。手本からだけ決めるので、崩れた下塗りを見逃さない"""
        if not prefer_quality or names[i] != "下塗り" or ref is None:
            return []
        got = memo.get("light_owed_of")
        if got is not None and got[0] is ref and got[1] == st["prompt"]:
            return got[2]
        from atelier.ai import scene_strokes
        figure = not _explicit_scene(st["prompt"])
        owed = []
        try:
            flat = scene_strokes.unshaded(ref, ref.size, stop=stop, parts=pt.parts(ref) if figure else None, figure=figure)
        except Exception as e:   # noqa: BLE001  物差しが作れなければ、前と同じく全部の語を下塗りに求める（緩めない）
            gate_log.append({"where": "下塗りの出口（陰と光の語）", "why": [f"影と光を除いた手本を作れません（{e}）"]})
            flat = None
        if flat is not None:
            base_req, flat_req = checks.request(ref, st["prompt"]), checks.request(flat, st["prompt"])
            if base_req.get("readable") and flat_req.get("readable"):
                had = set(_missing(base_req))
                owed = [f for f in _missing(flat_req) if f not in had]
        memo["light_owed_of"] = (ref, st["prompt"], owed)
        memo["light_owed"] = list(owed)
        if owed:
            say("陰と光でしか読めない頼んだ物（" + "、".join(f.split(": ", 1)[-1] for f in owed[:4])
                + "）は、下塗りでは求めず、影・明暗・ハイライトで確かめます")
        return owed

    def line_shape_exit(i):
        """Pro の線画の出口の見張り。線画は線の太さと色のほかはほぼ完成した絵なので、形・数の崩れ（手・足・顔の指の数、
        数えられない手も）が残ったまま清書へ進ませない。今の線画を測り直し、まだ手を替えられる崩れがあれば線画の直しと
        確かめ直しを足して True を返す（清書へ進まない）。止めるのは進みが無いとき（NO_PROGRESS）と直す手が無いときだけで、
        そのときは queue_fix が残った崩れにする。回数や秒では切らない。線画の確かめが既に同じ崩れで手を尽くした項目は、
        同じ知らせを繰り返さない"""
        if not (prefer_quality and not line_art and not only_draw and names[i] == "線画") or st.get("image") is None:
            return False
        res = measure(i, fresh=True)
        decided = phase_left.setdefault(str(i), {})
        added = False
        for item in LINE_SHAPE_ITEMS:
            flaws = [f for f in res["by_item"].get(item, []) if f != items.UNREADABLE]
            if not flaws or decided.get(item) == flaws or plan.pending("mend", i, item) or plan.pending("recheck", i, item):
                continue
            decided[item] = flaws
            before = len(plan.steps)
            k = tries.get(tkey(i, item), -1) + 1
            tries[tkey(i, item)] = k
            queue_fix(i, item, flaws, res, k)
            if len(plan.steps) > before:
                added = True
                say(f"「線画」の出口で形の崩れが残っています（{item}: {'、'.join(flaws[:3])}）。清書へ進まず、線画で直します")
        return added

    def parts_of(img):
        """線の絵でも数える手・足・顔の崩れ（線画・清書の検品 with_parts と同じ物差し）。人物でなければ顔・目・足だけ"""
        res = hands_through_base(img, without_look_alikes(img, hands_of(img, st.get("base_tags"))))
        bad = list(res.get("bad", [])) if _is_person() else _face_bad(res)
        return [f for f in bad if items.item_of(f) in items.REGION_ITEMS]

    def clean_shape_exit(i, row):
        """Pro の清書の出口で、清書が線画の形を変えていないかを見る。清書は線の太さ・色・きれいさだけを変える工程なので、
        線画（工程の入り口の絵）に無かった手・足・顔の崩れが出ていたら、清書が崩した物。崩れた囲みの中を線画の画素へ戻し
        （囲みの外の清書の線はそのまま）、それでも消えなければ清書の絵を線画の形（線画の絵）へ戻す。清書を描き直す輪にはしない
        （同じ線画から同じ清書を描いては捨てる輪で、清書が終わらなかった）"""
        if not (prefer_quality and not line_art and not only_draw and names[i] == "清書"):
            return
        ent = (entry.get(i) or {}).get("image")
        cur = st.get("image")
        if ent is None or cur is None or cur is ent or cur.size != ent.size:
            return
        before = items.split(parts_of(ent))

        def new_in(img):
            return [f for it, fl in items.split(parts_of(img)).items()
                    if _severity(fl) > _severity(before.get(it, ())) + 0.5 for f in fl]

        new = new_in(cur)
        if not new:
            return
        boxes = new_region_boxes(cur, new)
        mended, back_px = pt.restore_boxes_from_reference(cur, ent, boxes, keep_lines=False) if boxes else (cur, 0)
        if back_px and not new_in(mended):
            mended = admit(cur, mended, "「清書」の出口（線画の形へ戻す）")   # 門: 汚れが増える戻しは採らず、下の入り口の絵へ戻す
        if back_px and mended is not cur and not new_in(mended):
            st["image"] = mended   # 門を通した絵（上の admit）
            row["shape_mended"] = back_px
            gate_log.append({"where": "「清書」の出口（線画との形の差）", "why": new[:5], "mended": back_px})
            say(f"「清書」で線画と形がずれた所（{'、'.join(new[:3])}）の囲みを、線画の形へ戻しました（{back_px} 画素）")
        else:
            st["image"] = ent   # 門: 清書が形を崩した出力は採らず、門を通った入り口の絵（線画）へ戻す
            row["line_shape_back"] = list(new)   # shape_back にしない（清書の直し方の段で描き直す輪に入れない）
            gate_log.append({"where": "「清書」の出口（線画との形の差）", "why": new[:5], "line_shape": True})
            say(f"「清書」で線画と形がずれ、囲みを戻しても消えなかったので（{'、'.join(new[:3])}）、清書の絵を線画の形へ戻しました")
        # 囲みを線画の形へ戻した絵には、この崩れはもう無い。残った崩れの記録からも外す。外さないと、確かめる工程で直しを門が
        # 採らなかった回に、消えた崩れを最後の検品まで持ち越し、直しの工程を足し続けた
        still = parts_of(st["image"])   # 線画にも元からある崩れは、戻しても残るので外さない
        for f in new:
            if f in still:
                continue
            it = items.item_of(f)
            for kept, text in ((remaining, f"{names[i]}: {f}"), (phase_left.get(str(i), {}), f)):
                if text in (kept.get(it) or ()):
                    kept[it] = [x for x in kept[it] if x != text]
                    if not kept[it] and kept is remaining:
                        remaining.pop(it)
        if row.get("image"):
            row["image"] = save_img(st["image"], i, names[i])

    def worse_shape(before, after):
        """形・数の崩れ after のうち、before に無いか、before より重くなった物"""
        def groups(flaws):
            grouped = {}
            for item, found in items.split(flaws).items():
                if item == "頼んだ物":
                    for flaw in found:
                        grouped.setdefault((item, flaw), []).append(flaw)
                else:
                    grouped[(item, "")] = found
            return grouped

        had = groups(before)
        return [flaw for key, found in groups(after).items()
                if _severity(found) > _severity(had.get(key, ())) + 0.5 for flaw in found]

    def paint_shape(i, row):
        """Pro の塗り以降の出口。形・数を元の絵と比べ、元の絵に無い崩れだけを、元の絵の色で上から塗り重ねて直す（1 回の計算）。
        工程の出力は捨てず、前の絵にも線だけの絵にも戻さない。前は工程の入り口の絵と比べ、崩れていた手が元の絵の手に直った明暗を
        「新しい崩れ」として捨て、崩れた手へ戻していた（B-831）。塗り重ねても残る崩れは、残った崩れとして数える"""
        ref, cur = shade_reference(), st.get("image")
        if cur is None or ref.size != cur.size:
            return
        img, px = keep_base_shape(cur)
        was, now = shape_of(ref), shape_of(img)
        if hasattr(checks, "keep_image"):
            checks.keep_image(None)   # 元の絵の結果は memo（base_hands）が持つ
        owed = light_owed(i, ref)

        def hard(im, flaws):
            unsure = unsure_in(im, flaws)
            return [f for f in flaws if f not in unsure and f not in owed]

        new = worse_shape(was, hard(img, now)) if was is not None and now is not None else []
        if any(items.item_of(f) not in items.REGION_ITEMS for f in new):
            # 物・人数・骨組みは囲めない。元の絵とはっきり違う所を絵の全体から拾って塗り重ね、崩れが減るときだけ採る
            tried, more = paint_over(img, None)
            got = shape_of(tried) if more else None
            left = worse_shape(was, hard(tried, got)) if got is not None else new
            if _severity(left) < _severity(new):
                img, px, now, new = tried, px + more, got, left
        if img is not cur:
            st["image"] = img   # 門の外: 元の絵の色を、元の絵と違う所にだけ置く
            row["shape_painted"] = row.get("shape_painted", 0) + px
            gate_log.append({"where": f"「{names[i]}」の出口（形・数）", "why": new[:5], "painted": px})
            say(f"「{names[i]}」で形がつぶれた所を、元の絵の色で塗り重ねました（{px} 画素）")
            if row.get("image"):
                row["image"] = save_img(img, i, names[i])
        if now is None:
            return
        # 残った崩れは、今の絵の読みに合わせて項目ごとに 1 回だけ数える。後の工程で読めた物は外す（工程ごとに積まない）
        # 元の絵にもある崩れ（描かれていない物など）も数える。外すのは、ここで必ず測れている項目だけ（測っていない物を直ったことにしない）
        still = items.split([f for f in now if f not in owed])
        for it in items.SHAPE_ITEMS:
            mine = [f for f in remaining.get(it, ()) if f.partition(": ")[0] in names[LATE_FROM + 2:]]
            others = [f for f in remaining.get(it, ()) if f not in mine]
            if still.get(it):
                remaining[it] = others + [f"{names[i]}: {f}" for f in still[it]]
                tell_left(names[i], it, still[it])
            elif mine and it in items.REGION_ITEMS + ("人数", "頼んだ物", "物の重複", "架空の物"):
                remaining[it] = others
                if not others:
                    remaining.pop(it)

    def shape_guard(i, row):
        """線画から後の工程の出口で、形・数の崩れが新しく出ていないかを見る。形・数は構図ラフとアタリで直しきっているので、
        新しく出たのはこの工程が崩した物。その工程の出力を採らずに、工程の入り口の絵で進む（門 admit と同じ考え。止めない・聞かない）。
        線の絵に初めて色を付けた工程（下塗り）は、線の絵とは比べられないので、同じ構図の色の絵（土台）と比べ、
        崩したときは土台へ戻す。読めない絵どうしは比べない。Pro の塗り以降（元の絵がある回）は戻さずに塗り重ねる（paint_shape）"""
        if only_draw or i < LATE_FROM:
            return
        if i > LATE_FROM + 1 and over_base():
            paint_shape(i, row)
            return
        ent = (entry.get(i) or {}).get("image")
        cur = st.get("image")
        if ent is None or cur is None or cur is ent or cur.size != ent.size:
            return
        ref = ent
        if pt.line_like(ent) and not pt.line_like(cur):
            ref = (st.get("base") or {}).get("image")
            if ref is None or ref.size != cur.size:
                return
        before_f = shape_of(ref)
        if ref is not ent and hasattr(checks, "keep_image"):
            checks.keep_image(None)   # 土台と比べるのはここ（線の絵に初めて色を付けた工程の出口）まで。土台の結果を持ち続けるのをやめる
        after_f = shape_of(cur)
        if before_f is None or after_f is None:
            return
        # 出力を捨てる理由にするのは、形・数そのものの崩れ（人数、手・足・顔、骨組み、物の数と重複、描かれていない物）と、
        # 思考の模型が頼みの一部ではないと判断できた頼んでいない物だけ。判断できなかった頼んでいない物（線の絵と色の絵で
        # タグの読みが揺れた顔や服の語: closed mouth、long sleeves）で工程の絵を丸ごと捨てると、線画が出ず下塗りが
        # 土台に戻った（precise-real run 47510255575、B-148）。判断できなかった物は捨てずに、残った崩れとして数える（2026-12-02）
        unsure_after = unsure_in(cur, after_f)
        hard_before = [f for f in before_f if f not in unsure_in(ref, before_f)]
        hard_after = [f for f in after_f if f not in unsure_after]

        def new_in(after_list):
            return worse_shape(hard_before, after_list)

        new = new_in(hard_after)
        if new and not (prefer_quality and names[i] in ("線画", "清書", "線の仕上げ") and ref is ent):
            # 捨てる前に、捨てる理由（新しく崩れた手・足・顔の囲み）だけを工程の入り口の絵へ戻して測り直す（線の見張りと同じ考え）。
            # 囲みの外は 1 画素も変えず、線は薄めない（restore_boxes_from_reference）。同じ基準で新しい崩れが消えれば採る。
            # 前は理由を捨てて入り口へ戻るだけで、戻った工程が同じ直しで同じ所を崩し、見張りがまた捨てる輪になった
            boxes = new_region_boxes(cur, new)
            # 線の絵に初めて色を付けた工程（下塗り）は、比べる相手が土台で、入り口の絵（清書）には色が無い。土台の画素を下塗りに貼ると
            # 面の 1 色の塗りに陰が混じるので、ここでは戻さない
            if boxes and ref is ent:
                mended, back_px = pt.restore_boxes_from_reference(cur, ref, boxes)
                if back_px:
                    again = shape_of(mended)
                    if again is not None:
                        unsure_m = unsure_in(mended, again)
                        hard_m = [f for f in again if f not in unsure_m]
                        if not new_in(hard_m):
                            gate_log.append({"where": f"「{names[i]}」の出口（形・数）", "why": new[:5], "mended": back_px})
                            st["image"] = mended   # 門の外: 囲みの中を門を通った入り口の絵の画素へ戻すだけ。外は門を通った出力のまま
                            row["shape_mended"] = back_px
                            say(f"「{names[i]}」で新しく崩れた所（{'、'.join(new[:3])}）の囲みを、工程の入り口の絵へ戻しました（{back_px} 画素）")
                            if row.get("image"):
                                row["image"] = save_img(mended, i, names[i])
                            return
            if ref is ent:
                note_shape_lost(i, boxes, new)
                note_line_lost(i, ref)   # 捨てる出力で消えていた線も、戻った工程の直しで残す（線の見張りはこの出力を見ないので、ここで覚える）
        if not new:
            kept = [f for f in unsure_after if f not in before_f]
            if kept:
                row["shape_kept"] = kept
                for f in kept:
                    it = items.item_of(f)
                    remaining.setdefault(it, [])
                    if f"{names[i]}: {f}" not in remaining[it]:
                        remaining[it].append(f"{names[i]}: {f}")
                say(f"「{names[i]}」で頼みの一部か判断できなかった物が新しく読めました（{'、'.join(kept[:3])}）。"
                    "工程の出力は採り、残った崩れとして数えます")
            return
        if prefer_quality and names[i] in ("線画", "清書", "線の仕上げ") and ref is ent:
            # Pro の線画の入り口の絵は、ラフ画とアタリから作った鉛筆の下描き。ここへ戻すと線画のレイヤーが下描きの写しになり、
            # 清書はその線画（ラフ画とアタリの写し）をなぞった。ペンの線は採る。形・数は後の工程の出口と最後の検品が測り直す
            # （ここで残った崩れに積むと、線画の線の読みの揺れが直す手の無い崩れとして残り、描き直しが終わらなかった）。
            # 清書（線の仕上げ）は線画を G ペンでなぞるだけなので、形・数を変えない。線の絵の読みの揺れで清書を捨てて清書へ戻ると、
            # 同じ線画から同じ清書を描いては捨てるのを繰り返し、清書が終わらず下塗りへ進まなかった
            row["shape_kept"] = list(new)
            gate_log.append({"where": f"「{names[i]}」の出口（形・数）", "why": new[:5], "kept": True})
            say(f"「{names[i]}」で形・数の崩れが新しく読めました（{'、'.join(new[:3])}）。構図ラフとアタリの下描きには戻さず、"
                "ペンの線を採って進みます。形・数は後の工程と最後の検品で測り直します")
            return
        gate_log.append({"where": f"「{names[i]}」の出口（形・数）", "why": new[:5]})
        previous = ref
        say(f"「{names[i]}」で形・数の崩れが新しく出たので（{'、'.join(new[:3])}）、この工程の出力を採らず、前の絵で進みます")
        st["image"] = previous   # 門: この工程が崩した出力は採用せず、検品前の絵へ戻す
        row["shape_back"] = new
        if row.get("image"):
            row["image"] = save_img(previous, i, f"{names[i]}-前の絵", back=True)

    def line_drop(i):
        """線の見張り（line_guard）が比べる (入り口の線の残り, 今の線の残り, 戻す先の絵)。比べられなければ None。
        絵は変えない。仕上げの直しを窓に渡す前に、出口の線の見張りが捨てる絵かどうかを見るのにも使う"""
        if only_draw or i < LATE_FROM + 1 or (i >= LATE_FROM + 2 and not strong_lines):
            return None
        line = (st.get("layers") or {}).get("清書")
        ent = (entry.get(i) or {}).get("image")
        cur = st.get("image")
        if line is None or ent is None or cur is None or cur is ent or cur.size != ent.size or line.size != cur.size:
            return None
        ref = ent
        if pt.line_like(ent) and not pt.line_like(cur):
            ref = (st.get("base") or {}).get("image")
            if ref is None or ref.size != cur.size:
                return None
        for gone in st.get("text_erased") or []:
            # 頼んでいない文字を背景で埋めた所は、線画の線として比べない（消したのは崩れで、線を壊したのではない）
            if gone.size == line.size:
                line = Image.composite(Image.new(line.mode, line.size, pt.paper_color(line) if line.mode == "RGB" else 255),
                                       line, gone.convert("L"))
        return pt.line_kept(line, seen_lines(i, ref, line)), pt.line_kept(line, seen_lines(i, cur, line)), ref

    def seen_lines(i, img, line, every=False):
        """線の見張りが比べる、工程 i の絵の見え方。Pro の下塗りは線の下も面の色で塗る工程で、清書の線は清書のレイヤーが持ち、
        線を強調する画風では窓の「線の重ね」が線を絵の一番上に見せるので、色の絵に清書の線を重ねた見え方で比べる。
        色の絵だけで比べると、下塗りが線の下を塗るたびに「線が消えた」と読み、消えたと読んだ所だけ清書の線を色の絵へ戻した
        （keep_lines_at、線の完全性の restore_missing_lines）。戻るのは線の切れ端で、窓の塗りがそれを不透明な暗い色で塗り、
        黒い斑点と短い黒い筋が仕上げまで残った（B-430）。下塗りから後の工程（影から仕上げ）は線の暗さを残して描くので、
        そこで直しが線を薄めたら前の絵の線へ戻す（前のまま）。
        every は、下塗りから後の全部の色の工程で重ねた見え方にする（線の完全性。下塗りで戻さなかった線を、影から後の
        出口で清書の途切れた線分として色の絵へ戻すと、同じ切れ端が 1 工程あとに出た）"""
        if not prefer_quality or img is None or pt.line_like(img):
            return img
        first = names.index("下塗り") if "下塗り" in names else None
        if first is None or (i < first if every else i != first):
            return img
        return pt.over_lines(img, line)

    def note_line_lost(i, ref):
        """線の見張りが工程 i の出力を捨てた理由（線の消えた所）を、工程 i の直しの側へ渡す（keep_guarded_lines）。
        前は理由を捨てて工程の入り口へ戻るだけだったので、戻った工程は同じ直しを同じ所に掛けて同じ線を消し、
        見張りがまた捨てる輪になった（仕上げの無限ループの元）。捨てるたびに消えた所を足していくので、守る所は減らない"""
        line = (st.get("layers") or {}).get("清書")
        cur = st.get("image")
        if line is None or cur is None or ref is None:
            return 0
        lost = pt.line_lost(line, seen_lines(i, ref, line), seen_lines(i, cur, line))
        for gone in st.get("text_erased") or []:
            # 頼んでいない文字を消した所は線として守らない（line_drop と同じ）
            if gone.size == cur.size:
                from numpy import asarray
                lost &= ~(asarray(gone.convert("L")) > 0)
        had = memo.setdefault("guard_lost", {}).get(i)
        if had is not None and had.shape == lost.shape:
            lost = lost | had
        memo["guard_lost"][i] = lost
        return int(lost.sum())

    def new_region_boxes(img, new):
        """形・数の見張りが新しく見つけた崩れのうち、手・足・顔の崩れの囲み（手の検品の box）。囲めない崩れ（人数・物の数）は入れない"""
        if not any(items.item_of(f) in items.REGION_ITEMS for f in new):
            return []
        res = hands_of(img, st.get("base_tags"))
        boxes = []
        for kind in ("hands", "feet", "faces"):
            for r in res.get(kind) or []:
                if r.get("bad") and r.get("box"):
                    boxes.append(tuple(int(round(v)) for v in r["box"]))
        return boxes

    def note_shape_lost(i, boxes, new):
        """形・数の見張りが工程 i の出力を捨てた理由（新しく崩れた手・足・顔の囲みと、崩れの文）を、工程 i の直しの側へ渡す。
        戻った工程の描く・手法の筆・道具の直しの出力では、その囲みの中を工程の入り口の絵のままにする（keep_guarded_lines）"""
        got = memo.setdefault("guard_shape", {}).setdefault(i, {"boxes": [], "flaws": []})
        got["boxes"] += [b for b in boxes if b not in got["boxes"]]
        got["flaws"] += [f for f in new if f not in got["flaws"]]

    def broken_by_mend(item, before, res, tell=True):
        """直しを捨てる理由になる、直しで壊れた項目（_broken_by_mend）。線の絵で、直しが変えたのが線の太さだけなら、物の有無・数の項目
        （WHOLE_READ_ITEMS）は外す。線を太らせても物は増えないので、増えたのは絵全体を読むタガーの読みの揺れ。前はそれを直しの責任に
        して太らせた線を毎回捨て、清書の線の強弱が最後まで崩れとして残った（B-750）。外すのは捨てる理由からだけで、読まれた物は
        検品の結果に残り、残った崩れとして数える。手・足・顔などの項目と、形を変えた直しは、今までどおり捨てる"""
        worse = _broken_by_mend(item, before[0], res)
        read = [k for k in worse if k in WHOLE_READ_ITEMS]
        if not read or not pt.only_thicker((before[1] or {}).get("image"), st.get("image")):
            return worse
        if tell:
            say(f"「{item}」の直しのあとで「{'、'.join(read)}」の読みが増えましたが、変わったのは線の太さだけで、物の形と数は変わっていません。"
                "直しは採り、読まれた物は残った崩れとして数えます")
        return [k for k in worse if k not in read]

    def mend_side_repair(i, item, before, others_worse):
        """直しが別の項目（手・足・顔）を壊したとき、捨てる前に、壊した理由（壊れた手・足・顔の囲み）だけを直す前の絵へ戻して
        測り直す。壊した分が消えれば、戻した絵と測り直した結果を返す（直しは採る）。消えなければ None で、前と同じく直す前へ戻す。
        前は直しごと捨てて同じ直しを掛け直し、同じ所を同じに壊して捨てるのを繰り返し、直せた崩れまで残った崩れになった"""
        kinds = {"手": "hands", "足": "feet", "顔": "faces"}
        want = [kinds[k] for k in others_worse if k in kinds]
        if len(want) != len(others_worse):
            return None   # 囲めない項目も壊した。戻すだけでは確かめられないので、前と同じく捨てる
        cur = st.get("image")
        pre = (before[1] or {}).get("image")
        if cur is None or pre is None or pre.size != cur.size:
            return None
        res_h = hands_of(cur, st.get("base_tags"))
        boxes = [tuple(int(round(v)) for v in r["box"]) for kind in want for r in res_h.get(kind) or []
                 if r.get("bad") and r.get("box")]
        if not boxes:
            return None
        mended, back_px = pt.restore_boxes_from_reference(cur, pre, boxes)
        if not back_px:
            return None
        from PIL import ImageChops
        if ImageChops.difference(mended.convert("RGB"), pre.convert("RGB")).getbbox() is None:
            # 壊れた囲みが直しの変えた所を全部覆い、戻すと直しが 1 画素も残らない。それを「採った」とすると、直していない絵を
            # 直した絵として確かめ直しへ渡す（直しの取り消しが記録に残らない）。前と同じく直す前へ戻す
            return None
        st["image"] = mended   # 門の外: 囲みの中は門を通った直す前の絵（pre）の画素を写すだけで新しい色を作らず、外は直しの出力のまま
        again = measure(i, fresh=True)
        if broken_by_mend(item, before, again, tell=False):
            st["image"] = cur   # 門の外: 戻した絵を採らず、直しの出力へ戻す
            measure(i, fresh=True)
            return None
        say(f"「{item}」の直しで壊れた「{'、'.join(others_worse)}」の囲みだけを、直す前の絵へ戻しました（{back_px} 画素）")
        return again

    def keep_guarded_lines(i, before, img):
        """工程 i の出口の見張りが前に捨てた理由を、新しい絵に当てる。線の見張りが捨てた所（note_line_lost）では、線を before より
        薄くしない。形・数の見張りが捨てた手・足・顔の囲み（note_shape_lost）は、工程の入り口の絵へ戻す（その工程では、そこを同じに崩さない）。
        返り値は (絵, 戻した画素の数)。見張りが捨てていない工程と、捨てた所の無い絵は、そのまま返す"""
        if img is None or before is None or img is before:
            return img, 0
        total = 0
        lost = (memo.get("guard_lost") or {}).get(i)
        if lost is not None:
            img, n_lines = pt.keep_lines_at(img, before, lost)
            total += n_lines
        shape = (memo.get("guard_shape") or {}).get(i)
        ent = (entry.get(i) or {}).get("image")
        if shape and shape["boxes"] and ent is not None and ent.size == img.size:
            img, n_box = pt.restore_boxes_from_reference(img, ent, shape["boxes"])
            total += n_box
        if total:
            say(f"「{names[i]}」の出口の見張りが前に捨てた所（{total} 画素）は、同じに崩さないよう前の絵の線と形を残します")
        return img, total

    def line_guard(i, row):
        """奇麗な線を後の工程で壊さない。線画から後の工程の出口で、清書のレイヤーの線が絵の中に残っている割合（pt.line_kept）を
        工程の入り口の絵と比べ、LINE_KEPT_DROP より下がっていたら、その工程の出力を採らずに入り口の絵で進む（門と同じ考え）。
        線の絵に初めて色を付けた下塗りは、同じ構図の色の絵（土台）と比べる。線を残せなければ従来の経路では土台へ戻し、
        元の絵がある Pro の塗り以降では、消えた線だけを戻した絵で進む。線の所は線画の線を正とし、色の側が線を消す・ぼかす・ずらす出力を採らない"""
        got = line_drop(i)
        if got is None:
            return
        before_k, after_k, ref = got
        row.setdefault("numbers", {})["line_kept"] = round(after_k, 3)
        if after_k >= before_k - LINE_KEPT_DROP:
            return
        gate_log.append({"where": f"「{names[i]}」の出口（線）", "why": [f"線画の線が残る割合 {before_k:.3f} → {after_k:.3f}"]})
        lost_px = note_line_lost(i, ref)
        gate_log[-1]["lost"] = lost_px
        ent = (entry.get(i) or {}).get("image")
        cur = st["image"]
        mended, back_px = keep_guarded_lines(i, ent, cur)
        if back_px:
            # 捨てる前に、捨てる理由（線の消えた所）だけを工程の入り口の線へ戻して測り直す。戻すのは消えた線の芯とその 1 画素の内で、
            # 暗い方を採るだけなので、この工程が描いた色や直しはそのまま残る。見張りの基準は同じ（LINE_KEPT_DROP）で、
            # 通らなければ前と同じく出力を捨てる。前は理由を捨てて入り口へ戻るだけで、戻った工程が同じ直しで同じ線を消し、輪になった
            st["image"] = mended   # 門の外: 消えた線の芯と縁を入り口の線の暗い方へ戻すだけで、新しい色を作らない
            again_k = line_drop(i)
            if again_k is not None and again_k[1] >= again_k[0] - LINE_KEPT_DROP:
                gate_log[-1]["mended"] = {"px": back_px, "line_kept": round(again_k[1], 3)}
                row["numbers"]["line_kept"] = round(again_k[1], 3)
                row["line_mended"] = back_px
                say(f"「{names[i]}」で線画の線が消えた所（{back_px} 画素）を、工程の入り口の線へ戻しました"
                    f"（残る割合 {before_k:.0%} → {after_k:.0%} → {again_k[1]:.0%}）")
                if row.get("image"):
                    row["image"] = save_img(mended, i, names[i])
                return
            if not (i > LATE_FROM + 1 and over_base()):
                st["image"] = cur   # 門の外: 戻した絵が見張りを通らないので、線を戻す前の出力へ戻す（このあと前と同じく捨てる）
        if i > LATE_FROM + 1 and over_base():
            # 塗り以降は、線を戻した絵のまま進む。前の絵や線だけの絵へは戻さない。まだ足りない線は、清書の線の完全性（line_integrity）が
            # 清書のレイヤーから戻し、戻しきれなければ残った崩れとして数える
            say(f"「{names[i]}」で薄くなった線画の線を戻しました（{back_px} 画素。残る割合 {before_k:.0%} → {after_k:.0%}）")
            if back_px and row.get("image"):
                row["image"] = save_img(st["image"], i, names[i])
            return
        previous = ref
        say(f"「{names[i]}」で線画の線が消えたので（残る割合 {before_k:.0%} → {after_k:.0%}）、この工程の出力を採らず、前の絵で進みます"
            + (f"。次の直しでは、消えた {lost_px} 画素の線を残します" if lost_px else ""))
        st["image"] = previous   # 門: この工程が崩した出力は採用せず、検品前の絵へ戻す
        row["line_back"] = [round(before_k, 3), round(after_k, 3)]
        if row.get("image"):
            row["image"] = save_img(previous, i, f"{names[i]}-前の絵", back=True)

    def where_fixed(i, item):
        """この工程で直さない崩れを、どこで直す・確かめるか（知らせの言葉）"""
        if i <= 1:
            return "アタリで確かめて直す"
        if item in items.REGION_ITEMS:
            return "パーツはアタリと仕上げで直す。線画から後は確かめるだけ" + ("" if i >= n - 1 else "で、仕上げで直す")
        if item in items.SHAPE_ITEMS:
            return "形・数は構図ラフとアタリで直す。線画から後は確かめるだけ" + ("" if i >= n - 1 else "で、仕上げでも確かめる")
        later = [names[j] for j in range(i + 1, n) if item in covers[j]]
        if later:
            return "「" + "」「".join(later) + "」で直す・確かめる"
        return "直す工程がありません。残った崩れとして出す" if i >= n - 1 else "仕上げで確かめる"

    def deferred_of(i, row):
        """工程 i の検品が見つけたのに、この工程の項目（covers）ではないので直さない崩れと、読めなかった検品。
        前は covers に無い項目の崩れを黙って捨て、構図ラフからアタリへ渡した崩れも消して「崩れは見つかりませんでした」と
        出していた。ここで「この工程では直さない（〜で直す・確かめる）」の形にして知らせと記録に出す。
        最後の工程（仕上げ）で見つけた物は、後で直す工程が無いので、残った崩れにする（完成にしない）"""
        got = memo["measured"].get(i)
        res = got[2] if got else {}
        own = set(phase_left.get(str(i), {}))
        found = [(items.item_of(f), f) for f in row.get("listed", [])]
        for it, fl in (res.get("by_item") or {}).items():
            if it in covers[i] or it in own or it in (items.OTHER, items.READABLE):
                continue
            found += [(it, f) for f in fl]
        deferred, seen = [], set()
        for it, f in found:
            if f in seen:
                continue
            seen.add(f)
            deferred.append(f"{f}（この工程では直さない: {where_fixed(i, it)}）")
            if i >= n - 1 and i > 1:
                remaining.setdefault(it, [])
                if f"{names[i]}: {f}" not in remaining[it]:
                    remaining[it].append(f"{names[i]}: {f}")
        # 読めなかった検品。この工程の確かめる工程で読めないと記録した項目（phase_left に訳がある）は、そちらで出している。
        # 同じ項目に崩れも出た回は phase_left に崩れしか無いので、読めなかった訳をここで出す（仕上げの架空の物で、描かれていない
        # 物と、検出器が無くて確かめられなかった物が並ぶと、確かめられなかった物が知らせに出なかった）
        unread = [f"{it}（{why}）" for it, why in (res.get("unread") or {}).items()
                  if it not in own or not any(why in f for f in phase_left[str(i)][it])]
        # 測る物が絵に無い・部品が無くて測らなかった検品は、残った崩れにはしないが、前と同じく知らせに出す
        unread += [f"{it}（{why}）" for it, why in (res.get("unmeasured") or {}).items()]
        return deferred, unread

    RECOVERY_METHODS = {
        "清書": ("採用済みの線画の輪郭を追い直す", "短い枝線を抑えて輪郭を引き直す"),
        "細部": ("描き足す線を絞って進める", "形に沿う加筆に限定してやり直す"),
        "仕上げ": ("描き足す線を絞って進める", "形に沿う加筆に限定してやり直す"),   # 仕上げの手法の筆（前の版はディテールの工程で掛けていた）
    }

    def hold_phase(i, why, flaws):
        """工程 i が検品を通らないまま、次の工程へ進めないときの保留（#451、#458、#453 の設計）。
        回数や秒では切らず、進みが止まったときだけ呼ぶ。通らなかった絵と崩れは progress と工程の記録に残し（隠さない）、
        作業は工程 i に入る前の土台（前の工程までの絵とレイヤー）へ戻して、再開で工程 i を描く所から続ける。
        前は残った崩れを付けて先へ進み、人の欠けたアタリを線画でなぞり、通らない下塗りの上に影と明暗を描いた"""
        label = names[i]
        flaws = [str(f) for f in flaws if f]
        remaining[f"{label}／保留"] = [f"{label}: {f}" for f in flaws]
        message = f"「{label}」で{why}。先の工程へは進まずに保留として保存します。「再開」で「{label}」から続けます"
        say(message + (": " + "、".join(flaws[:3]) if flaws else ""))
        progress("paused", flaws)   # 通らなかった絵（記録の最後の絵）と崩れを、窓が読めるように先に書く
        snapshot = entry.get(i)
        if snapshot is not None:
            st.clear()
            st.update(snapshot)
            st["layers"] = dict(snapshot["layers"])
            close_rows(i)
            visits[i] += 1   # 再開で同じ種から同じ絵を描かない
            old = plan.need()
            plan.restart(i, draws, items_by_phase, extra_by_phase)
            plan.advance()   # 今の工程（済んだ）の次、工程 i の初めの工程から再開する
            grew(old)
        if pause_key:
            checkpoint = dict(st)
            checkpoint["layers"] = dict(st.get("layers") or {})
            keep_pause(f"「{label}」が検品を通らないため保留", {"st": checkpoint})
        raise pausekeep.Paused(message, pause_key)

    def recover_phase(failed_at, target, row, rejected=None, failures=()):
        """Return to the accepted input of the stage that owns the fix, then recheck.
        清書へ戻るときは、出力（rejected）と崩れ（failures）が前の戻りと同じなら、進みが止まったとみて戻らない（False）。
        回数では切らない。同じ入力から同じ絵を描いて同じ理由で捨てるのを繰り返すと、清書が終わらず下塗りへ進まなかった"""
        nonlocal backs
        stage = names[target]
        choices = RECOVERY_METHODS[stage]
        used = dict(st.get("phase_recovery", {}))
        attempt = used.get(stage, 0)
        failure_stage = names[failed_at]
        failure_key = f"{failure_stage}／やり直し"
        snapshot = entry.get(target)
        if snapshot is not None and rejected is not None and stage == "清書":
            # 清書は線画を決まった道でなぞり直すだけで、種も模型も使わない。同じ線画から同じ清書が出たら、何度戻っても同じになる。
            # 同じ直し方で同じ絵と同じ崩れが出たら、進みが止まったとみる（回数や秒では切らない）。ディテールは戻るたびに種が替わるので
            # ここでは見ない（tests/test_pro_stage_recovery.py）
            import hashlib
            seen = memo.setdefault("recovery_seen", {}).setdefault(stage, set())
            key = (hashlib.md5(rejected.tobytes()).hexdigest(), rejected.size, tuple(sorted(str(f) for f in failures)))
            no_progress = key in seen
            # 清書も、引き直すたびに数画素だけ違う線になると上の「同じ絵」に当たらない。引き直し方（2 回目から先は同じ）が同じで、
            # 線の残りが前より良くならなければ、進みが止まったとみる（B-680）
            nums = [f for f in failures if isinstance(f, (int, float))]
            weight = (nums[0] - nums[1]) * 10 if len(nums) == 2 == len(failures) else _round_weight(failures)
            best = memo.setdefault("recovery_best", {}).setdefault(stage, {})
            redo_way = min(attempt, 2)
            if redo_way in best and weight > best[redo_way] - PROGRESS_MIN:
                no_progress = True
            best[redo_way] = min(weight, best.get(redo_way, weight))
            if no_progress:
                flaw = f"「{failure_stage}」の崩れが「{stage}」の直しでも減りません（どの直し方でも同じ崩れ）"
                remaining[failure_key] = [flaw]
                row["recovery_stalled"] = True
                say(f"「{stage}」へ戻って直しても、前と同じ絵と同じ崩れになりました。進みが止まったので、残った崩れとして数えて先へ進みます")
                return False
            seen.add(key)
        if snapshot is not None and rejected is not None and stage in ("細部", "仕上げ"):
            # 細部と仕上げの筆は、控えめにする段（finish_recipes の conservative。2 から先は同じ）が同じなら、同じ絵から同じ筆を描く。
            # その段で前より軽くならない崩れは、何度戻っても同じ。前はここに止める条件が無く、見張りが捨てるたびに仕上げの初めへ戻り、
            # 同じ筆と同じ直しを終わりなく繰り返した（B-680）。絵はもう工程の入り口（崩れの出る前）に戻してあるので、
            # 崩れた出力だけを捨て、その絵で先へ進む
            import hashlib
            how = min(attempt, 2)
            nums = [f for f in failures if isinstance(f, (int, float))]
            weight = (nums[0] - nums[1]) * 10 if len(nums) == 2 == len(failures) else _round_weight(failures)
            low = memo.setdefault("recovery_low", {}).setdefault(stage, {"seen": set(), "idle": 0})
            key = (hashlib.md5(rejected.tobytes()).hexdigest(), tuple(sorted(str(f) for f in failures)), how)
            low["idle"] = low["idle"] + 1 if how in low and weight > low[how] - PROGRESS_MIN else 0
            if key in low["seen"] or low["idle"] >= NO_PROGRESS:
                # 描いた物を捨てたことを黙って「完成」にしない。残った崩れとして出す
                flaw = f"「{failure_stage}」で描いた物が入っていません（どの直し方でも同じ所が崩れるので使いませんでした）"
                remaining[failure_key] = [flaw]
                row["recovery_stalled"] = True
                gate_log.append({"where": f"「{stage}」の出口", "why": [str(f) for f in failures][:5], "stalled": True})
                say(f"「{stage}」をどの直し方で描き直しても同じ崩れが出るので、崩れた出力は使わず、「{stage}」に入る前の絵で先へ進みます")
                return False
            low["seen"].add(key)
            low[how] = min(weight, low.get(how, weight))
        if snapshot is not None:
            # 直し方の数で打ち切らない。用意した直し方を使い切ったら初めの直し方に戻り、崩れが軽くなる間は続ける
            method = choices[attempt % len(choices)]
            used[stage] = attempt + 1
            say(f"「{failure_stage}」の検品で崩れを見つけたので「{stage}」へ戻り、{method}")
            row["recovery"] = {"target": stage, "attempt": attempt + 1, "method": method}
            redo = None
            if stage == "清書" and st.get("cleanup_strokes"):
                # 捨てた清書の線と崩れの場所を、工程の入り口の写しへ戻した後にも残す。戻った清書は崩れに掛かる線だけを
                # 消して引き直す（#419）。前は写しへ戻すだけで、どの線が崩れだったかが残らず、全部の線を引き直した
                reference = ink_reference() if (st.get("base") or {}).get("image") is not None else None
                shadow = snapshot.get("figure_ink_shadow") or {}
                flaw = cleanup_flaws(rejected, snapshot["layers"].get("線画"), reference, shadow.get("contours"))
                redo = {"strokes": list(st["cleanup_strokes"]), "flaw": flaw} if flaw is not None else None
            st.clear()
            st.update(snapshot)
            st["layers"] = dict(snapshot["layers"])
            st["phase_recovery"] = used
            # 捨てた回の絵で見つけた崩れ（この工程の「残った崩れ」）は、描き直す絵の崩れではない。描き直した絵を測り直すので消す。
            # 前は捨てた下塗り（読めない 1 色の絵）の「検品できませんでした」が残り、直しきった下塗りのあとも仕上げまで持ち越した
            for item_key in [k for k, fl in remaining.items()
                             if fl and all(str(f).startswith(f"{stage}: ") for f in fl)]:
                remaining.pop(item_key, None)
            phase_left.get(str(target), {}).clear()
            if stage == "清書" and redo is not None:
                st["cleanup_redo"] = redo
            close_rows(target)
            visits[target] += 1
            backs += 1
            old = plan.need()
            plan.restart(target, draws, items_by_phase, extra_by_phase)
            grew(old)
            return True
        flaw = f"「{failure_stage}」の崩れが「{stage}」の修正でも残っています"
        remaining[failure_key] = [flaw]
        if not row.get("recovery_offered"):
            row["recovery_offered"] = True
            old = plan.need()
            why = "戻るための工程記録がありません"
            plan.insert([step("ask", failed_at, failure_stage, flaws=[flaw], why=why)])
            grew(old)
            return True
        return False

    def finish_phase(i, row):
        """工程（13 の工程の 1 つ）の最後の工程が済んだ。記録をまとめ、確かめ（confirm）を受ける。描き直しを頼まれたら True"""
        nonlocal backs
        if line_shape_exit(i):
            return True   # 形の崩れが残っている。清書へ進まず、線画の直しを足した（計画は今の位置のあとに積んである）
        clean_shape_exit(i, row)
        checked_image = st.get("image")
        shape_guard(i, row)
        line_guard(i, row)
        if i > LATE_FROM:   # 清書（線画の頼みは線の仕上げ）・下塗り・光源・細部・影・艶・仕上げ: 清書の線を埋めうる工程の出口で確かめる
            line_integrity(i, row)
        failures = row.get("shape_back") or row.get("line_back")
        if prefer_quality and not only_draw and failures:
            # A rejected finishing output must restart at the owning paint
            # stage rather than pretending that its rejected changes finished.
            # 仕上げの崩れは仕上げの工程（手法の筆と手本合わせ）から直す。前の版は仕上げの手法をディテールで掛けていたのでそこへ戻ったが、
            # #453 で細部は影の前へ移ったので、細部へ戻ると影・明暗・ハイライトまで描き直すことになる
            source = i
            if names[source] in RECOVERY_METHODS and recover_phase(i, source, row, rejected=checked_image, failures=failures):
                return True
        elif prefer_quality:
            remaining.pop(f"{names[i]}／やり直し", None)
        if pro_cleanup_follows and i == LATE_FROM:
            lay_ink_shadow(i, row)   # 線画の締め。形の確かめと直しが済み、線が決まったあと（線画で終わる頼みは lay_last_ink_shadow）
        if prefer_quality and i in (LATE_FROM, LATE_FROM + 1) and st.get("image") is not None:
            # Each ink stage owns its checked result, even if the run is
            # paused here or the request ends before the color stage.
            ink_layer = "線画" if i == LATE_FROM else "清書"
            st["layers"][ink_layer] = st["image"]
            st["image"].save(keep / f"layer-{layer_file_no(i):02d}-{ink_layer}.png")
        if not only_draw and i == n - 1 and st.get("image") is not checked_image:
            # 巻き戻した後は、実際に渡す絵の崩れを記録する。
            res = measure(i)
            row["readable"] = bool(res.get("readable"))
            row["numbers"].update(res.get("numbers") or {})
            left_by_item = phase_left.setdefault(str(i), {})
            for item in (*covers[i], items.OTHER, items.READABLE):
                flaws = res["by_item"].get(item, [])
                unread = res["unread"].get(item)
                if not flaws and unread:
                    flaws = [f"検品できませんでした（{item}: {unread}）"]
                if flaws:
                    left_by_item[item] = flaws
                    remaining[item] = [f"{names[i]}: {flaw}" for flaw in flaws]
                elif res.get("readable") and item in left_by_item:
                    left_by_item.pop(item)
                    remaining.pop(item, None)
        # 仕上げは、個々の直しを確かめた後に工程全体でも線と形を守れたか見る。出口の見張りが通した絵（戻したなら戻した絵）を渡す。
        # 確かめ直しで採った直しを渡していた工程は、出口で戻したときも窓が戻した絵になるよう、読めたかによらず渡す
        # （show_phase は前に渡した絵と画素が同じなら渡さない）
        shown_mends = i in mend_shown
        mend_shown.discard(i)
        if i == n - 1 and st.get("image") is not None and (
                shown_mends or (row.get("readable") and st.get("image") is not (entry.get(i) or {}).get("image"))):
            show_phase(st["image"], i)
        left = [f for fl in phase_left.get(str(i), {}).values() for f in fl]
        row["after"] = list(left)
        row["fixed"] = bool(row["mends"]) or row["fixed"]
        row["mem_mb"] = release()
        row["total"], row["need"] = total, plan.need()
        row["tone"] = pt.tone(st["image"]) if st.get("image") is not None else None
        row["tone_guard"] = [t for t in tones if t.get("phase") == names[i]]
        deferred, unread = deferred_of(i, row)
        row["deferred"], row["unread"] = deferred, unread
        if not left and not deferred and not unread:
            summary = "崩れは見つかりませんでした"
        else:
            summary = "残った崩れ " + "、".join(left[:4]) if left else "この工程で直す崩れは残っていません"
            if deferred:
                summary += "。この工程では直さない崩れ " + "、".join(deferred[:4])
            if unread:
                summary += "。読めなかった検品 " + "、".join(unread[:3])
        say(f"「{names[i]}」の検品: " + summary)
        progress("drawing", left)
        if prefer_quality and names[i] == "アタリ":
            # 人数の崩れ（頼んだ人がそろっていない）は、線画から後の工程では直せない（形・数はアタリまでで直す）。
            # 直しきれずに残ったら線画へ進まない（#458）。利用者が「このまま進む」を選んだ崩れは phase_left から外れている。
            # 頼んだ物の「描かれていない」は関門にしない。アタリは色鉛筆の線だけなので、色や柄の物（赤いマフラーなど）は
            # タグの模型が線から読めず、ほぼ毎回「描かれていない」と出る（線画・塗りの確かめで見る）
            people = [f for f in phase_left.get(str(i), {}).get("人数", []) if not str(f).startswith("検品できませんでした")]
            if people:
                hold_phase(i, "頼んだ人数がそろわないまま直せませんでした", people)
        if confirm is None:
            return False
        ans = confirm(i, names[i], st.get("image"), row)
        kind = ans[0] if isinstance(ans, (tuple, list)) else ans
        if kind not in (REDO, WORDS):
            return False
        if prefer_quality and kind == WORDS:
            if isinstance(ans, (tuple, list)) and len(ans) > 1 and str(ans[1]).strip():
                add = str(ans[1]).strip()
                st["prompt"] = f"{st['prompt']}, {add}"
                st["added_during_pro"] = [*st.get("added_during_pro", []), add]
                say(f"追加指示を記録しました: {add}")
            return False
        backs += 1   # 利用者が頼んだ描き直しだけは、この工程の土台から描く
        added = False
        if kind == WORDS and isinstance(ans, (tuple, list)) and len(ans) > 1 and str(ans[1]).strip():
            add = str(ans[1]).strip()
            entry[i]["prompt"] = f"{entry[i]['prompt']}, {add}"
            say(f"言葉を足しました: {add}")
            added = True
        target = (LATE_FROM if st.get("ink_first") else 2) if added and i >= 2 else i
        if target != i:
            entry[target] = dict(entry.get(target) or entry[i])
            entry[target]["prompt"] = entry[i]["prompt"]
            entry[target]["image"] = st["image"]   # 戻っても、今の絵を土台にする（前の工程の絵に巻き戻さない）
        say(f"描き直しを頼まれたので「{names[target]}」から順に進めます")
        row["closed"] = True
        close_rows(target)
        # アタリ自身の描き直しは、直し済みの現在の絵を土台にして差分だけを出す。
        atari = {key: st.get(key) for key in ("image", "base", "atari_mended")} if i == target == 2 else {}
        pro_state = {key: st[key] for key in ("prompt", "pro_foundation", "added_during_pro") if key in st} if prefer_quality else {}
        st.clear()
        st.update(entry[target])
        st.update(pro_state)
        if atari:
            st.update(atari, atari_retry=True)
        visits[target] += 1
        old = plan.need()
        # 積み直しも初めの計画と同じ項目の差し替えで並べる。渡さないと、線画の頼みの「線の仕上げ」に色の項目が並び、
        # 測る台（only_draw）の描き直しに確かめる工程が戻った
        plan.restart(target, draws, items_by_phase, extra_by_phase)
        grew(old)
        return True

    def judge():
        """最後の検品（完成の判定）。全部の工程が済んだ所で呼ぶ。続けるか（again）と、返す結果の両方がこれを使う"""
        # 最終チェック（仕上げの後、完成の前）: 清書より後の直しで消えた線が無いかを見る。
        # 線は清書のレイヤーに残っているので、途切れた線分（残っている線に両端がつながる物）
        # だけをレイヤーから戻せる。戻した上で線の途切れとゴミを数え直し、途切れが残れば
        # 完成にせず、残った崩れとして出す
        final_check = {"flaws": [], "restored": 0, "dust": None}
        if st.get("image") is not None and _is_person():
            # 左右の目の色の違い。直す手はまだ無いが、気付いて残った崩れとして出す（描き直しには回さない）
            # 崩れとして出すのは仕上げの検品（surface_flaws、atelier/qc/picture_flaws.py の eye_colors）。そちらは目の点が瞳に
            # 乗っていない絵を読めないとして外す（前は点が肌に乗った絵の差 218〜223 を目の色の違いと読み違えた）。ここは数字を残す
            from atelier.qc import picture_flaws as pf
            if only_draw:
                # 測る台（only_draw）は描く工程だけを流す。体の点の模型は土台 1 枚につき 1 回（ラフ画とアタリの目印）だけ呼び、
                # 最後の絵では読まない（前は検品の無い読み手で「読めない」になり、模型を呼ばなかった。数字は測る台では使わない）
                ec = {"readable": False, "reason": "測る台では最後の目の色を読みません"}
            else:
                try:
                    ec = pf.eye_colors(st["image"], eyes_in_place(points(st["image"]), st["image"].size), person=_is_person())
                except Exception:   # noqa: BLE001
                    ec = {"readable": False}
            final_check["eye_colors"] = ec
        line_layer = st["layers"].get("清書")
        if (st.get("image") is not None and line_layer is not None and line_layer.size == st["image"].size
                and strong_lines):
            # 線は下絵として扱い、色で消えてよい。線を戻して途切れを数えるのは、線を強調する画風の頼みのときだけ
            # Reopening the waiting screen or choosing to keep the draft must
            # not paint over the exact image already shown and checkpointed.
            if not (st.get("final_review_dismissed") or st.get("final_local_only")) and not (asked and asked.get("terminal_review")):
                # Pro は清書の線を清書のレイヤー（線を強調する画風では窓の「線の重ね」）が見せるので、線を重ねた見え方で
                # 途切れを探し、見え方でも途切れている所だけを色の絵へ戻す。色の絵だけで探すと、下塗りが線の下を塗った所を
                # 全部「消えた線」と読み、清書の線の切れ端を仕上げの上に戻して、黒い斑点と短い黒い筋になった（B-430）
                view = seen_lines(n - 1, st["image"], line_layer, every=True)
                fixed, n_px = pt.restore_missing_lines(line_layer, view)
                if view is not st["image"] and n_px:
                    from numpy import asarray, uint8, where
                    cur_a, view_a, got_a = (asarray(x.convert("RGB")) for x in (st["image"], view, fixed))
                    put = (got_a != view_a).any(axis=2)
                    n_px = int(put.sum())
                    fixed = Image.fromarray(where(put[..., None], got_a, cur_a).astype(uint8))
                fixed = admit(st["image"], fixed, "最終チェック（線を戻す）", skip=LINE_SKIP)
                if n_px and fixed is not st["image"]:
                    late_fix_step(n - 1, "線の完全性", [f"直しで消えた線（{n_px} 画素）"])
                    say(f"最終チェック: 直しで消えた線（{n_px} 画素）を、清書のレイヤーから戻しました")
                    st["image"] = fixed   # 門を通した絵（上の admit）
                    final_check["restored"] = n_px
                    # 戻した線は最後の工程の絵として窓へ渡し、窓のレイヤーに出す（B-389）。前は控えと未完成の PNG にだけ入り、
                    # キャンバスに出ないまま、ライブラリーの絵がキャンバスの合成で書き直されて控えと食い違った。
                    # 戻すのをやめる案は取らない（途切れを直せる回まで、直しの工程に回すことになり、完成の判定が変わる）
                    show_phase(st["image"], n - 1)
            lm = pt.lines(seen_lines(n - 1, st["image"], line_layer, every=True))
            if lm.get("readable"):
                if lm["gap"] > pt.LINE_GAP_MOST:
                    final_check["flaws"].append(f"外の輪郭が途切れている（{lm['gap']}）")
                if lm.get("max_gap", 0) > pt.LINE_MAX_GAP_MOST:
                    final_check["flaws"].append(f"線が途中でずれている（途切れが {lm['max_gap']}）")
        if st.get("image") is not None:
            dd = pt.dust(st["image"])
            if dd.get("readable"):
                final_check["dust"] = dd["count"]
        # 磨き上げの最低条件: 最後の絵の崩れの重さが、土台（80 点の一発の絵）より小さくなければ完成にしない。
        # 土台も最後も崩れが無ければ（比べる検品で 0 同士なら）悪くなってはいないので、そのまま完成にする
        base_rec = st.get("base") or {}
        base_sev = base_rec.get("severity")
        final_sev = None
        if base_sev is not None and st.get("image") is not None:
            got_f = measure_base(st["image"])
            final_sev = None if got_f is None else got_f["severity"]
        comparison_unreadable = base_rec.get("image") is not None and (base_sev is None or final_sev is None)
        if comparison_unreadable:
            say("土台と最後の絵を検品で比較できなかったため、完成にはしません")
        not_better = None
        if base_sev is not None and final_sev is not None and final_sev >= base_sev and (base_sev > 0 or final_sev > 0):
            not_better = f"最初の絵より良くなっていない（崩れの重さ {base_sev} → {final_sev}）"
            say(f"最後の絵の崩れの重さは {final_sev} で、土台の {base_sev} より小さくなっていません")
        if not_better is None and base_rec.get("image") is not None and st.get("image") is not None:
            # 形の見張り: 崩れの数が減っていても、塗りつぶされて原型が無くなっていたら
            # 良くなったことにはならない（利用者の指摘: 殆ど塗りつぶされて原型が無くなった。
            # でも判定は良くなってるの？）。数だけでなく、形が残っているかも見る
            db, da = pt.detail_density(base_rec["image"]), pt.detail_density(st["image"])
            # 潰れたと言えるのは、密度と鋭さの両方が半分以下になったときだけ（片方だけの
            # 低下は、柔らかい画風や単純な色面でも起きる。両方いっぺんに無くなるのが
            # 「塗りつぶされて原型が無い」状態）
            if (db.get("readable") and da.get("readable")
                    and da["sharp"] < db["sharp"] * FORM_CRUSH and da["density"] < db["density"] * FORM_CRUSH):
                not_better = "最初の絵より形が潰れている（塗りつぶされて原型が残っていない）"
                say("最後の絵は最初の絵より形が潰れています（塗りつぶされて原型が残っていない）。崩れの数が減っても、完成にはしません")
        for why in (base_rec.get("unsettled") or {}).values():   # 土台で直しきれなかった崩れ。仕上げからは直せないので、続けて直す崩れには入れない
            if why not in passed_over:
                passed_over.append(why)
        unresolved = (list(asked["left"]) if asked else []) + passed_over + [f for fl in remaining.values() for f in fl] + ([not_better] if not_better else [])
        unresolved += [f for f in final_check["flaws"] if f not in unresolved]
        if st.get("added_during_pro"):
            req = checks.request(st["image"], st["prompt"]) if st.get("image") is not None and not only_draw else {}

            def normalize_tag(tag):
                return " ".join(str(tag).lower().replace("_", " ").split())

            verified = {normalize_tag(tag) for tag in (*((req.get("read") or {}).keys()), *(req.get("unknown_drawn") or ()))}
            unknown = {normalize_tag(tag) for key in ("missing", "fictional", "unknown_unverified") for tag in (req.get(key) or ())}
            for text in st["added_during_pro"]:
                tags = {normalize_tag(tag) for tag in text.split(",") if tag.strip()}
                if not req.get("readable") or not tags or not tags <= verified - unknown:
                    unresolved.append(f"追加指示の反映を確認できていない: {text}")
        if comparison_unreadable:
            unresolved.append("土台と最後の絵を検品で比較できなかった")
        layer_flaw_stages = layer_flaws_of() if prefer_quality and not only_draw else []
        layer_flaws = [f for _k, f in layer_flaw_stages]
        unresolved += [f for f in layer_flaws if f not in unresolved]
        complete = not unresolved
        return {"final_check": final_check, "base_rec": base_rec, "base_sev": base_sev, "final_sev": final_sev,
                "comparison_unreadable": comparison_unreadable, "unresolved": unresolved, "complete": complete,
                "layer_flaws": layer_flaws, "layer_flaws_at": {f: k for k, f in layer_flaw_stages}}

    def layer_flaws_of():
        """Pro で工程ごとに置く線のレイヤー（アタリ・線画・清書）が、最後の絵と組になっているか（#457）。返すのは (工程, 崩れ) の並び。
        合成した最後の絵だけを見ると、レイヤーが無い・大きさが違う回も完成になった。描かない工程（線から描く頼みの構図ラフとアタリ）の
        レイヤーは求めない。線画だけの頼みの「線の仕上げ」は清書のレイヤーに置く"""
        img = st.get("image")
        out = []
        for k in LAYER_MEND_STAGES:
            if k >= n or not draws(k):
                continue
            lay = "清書" if k == LATE_FROM + 1 else names[k]
            pic = (st.get("layers") or {}).get(lay)
            if img is None:
                out.append((k, f"{lay}のレイヤーを最後の絵と確かめられなかった"))
            elif pic is None:
                out.append((k, f"{lay}のレイヤーが無い"))
            elif pic.size != img.size:
                out.append((k, f"{lay}のレイヤーの大きさが最後の絵と違う（{pic.size[0]}×{pic.size[1]} と {img.size[0]}×{img.size[1]}）"))
        return out

    def needs_review(v):
        """最後の検品の結果 v で、直し方を聞く工程を足して保留にするか"""
        def without_stage(flaw):
            leading, sep, tail = flaw.partition(": ")
            return tail if sep and leading in names else flaw

        return (not v["complete"] and prefer_quality and pause_key and not only_draw and not asked and plan.done()
                and not st.get("final_review_dismissed") and st.get("image") is not None
                and (v["final_check"]["flaws"] or v["comparison_unreadable"] or v.get("layer_flaws")
                     or any(items.item_of(without_stage(f)) in items.REGION_ITEMS for f in v["unresolved"])))

    judged: dict = {}         # again が完成と判定した結果。返すときに同じ絵を測り直さない（知らせも 2 度出さない）
    last_round: list = [None]   # 前の回に仕上げで直しを足したときの絵。絵が変わらないまま同じ直しを足し続けない

    owners_of_layers: list = []   # again_from が欠陥の持ち主と決めた工程（決めかねて構図の工程に回した物は入れない）

    def again_from(v):
        """検品を通らなかった崩れを、どの工程から直し直すか。仕上げの囲みの直しで直せる崩れだけなら仕上げ（n - 1）。
        形・数・構図の崩れ、線の途切れ、土台より良くなっていない絵は、それを決めた工程まで戻って描き直す"""
        first = min((k for k in entry if k >= 2), default=n - 1)
        own = [f for f in v["unresolved"] if f not in passed_over]
        by_item = {it: fl for it, fl in remaining.items() if any(f in own for f in fl)}
        loose = [f for f in own if not any(f in fl for fl in remaining.values())]
        targets = []
        owners_of_layers.clear()   # 欠陥の持ち主がはっきりしている線の工程（mend_layer でレイヤーだけを描き直す）
        for it in by_item:
            stage, sep, _rest = it.partition("／")
            if over_base() and it in items.SHAPE_ITEMS:
                targets.append(n - 1)   # 形・数は塗る前に試し終えている。塗り終えた後で、アタリや線画のレイヤーを模型で描き直さない
            elif sep and stage in names:
                targets.append(names.index(stage))
                owners_of_layers.append(names.index(stage))
            elif it == "線の完全性":
                targets.append(names.index("清書") if "清書" in names else first)
                owners_of_layers.append(targets[-1])
            elif (it in covers[n - 1] and it not in REPORT_ONLY and it not in composition_mended
                    and (it in items.REGION_ITEMS or it not in items.SHAPE_ITEMS)):
                targets.append(n - 1)
            else:
                owners = [j for j in range(first, n) if it in covers[j]]
                targets.append(min(owners) if owners else first)
                if owners:
                    owners_of_layers.append(min(owners))
        for f in loose:
            if f in (v.get("layer_flaws_at") or {}):
                targets.append(v["layer_flaws_at"][f])
                owners_of_layers.append(targets[-1])
            elif f in v["final_check"]["flaws"]:
                targets.append(names.index("清書") if "清書" in names else first)
                owners_of_layers.append(targets[-1])
            else:   # 土台より良くなっていない、比べられなかった、足した言葉が確かめられない: 構図の工程から描き直す
                targets.append(first)
        target = min(targets) if targets else n - 1
        if target == n - 1 and last_round[0] is not None and st.get("image") is not None \
                and last_round[0].tobytes() == st["image"].tobytes():
            # 前の回に仕上げで足した直しで、絵が 1 画素も変わらなかった。同じ直しを足し続けず、決めた工程から描き直す
            owners = [j for it in by_item for j in range(first, n - 1) if it in covers[j]]
            target = min(owners) if owners else first
        return target

    # LAYER_MEND_STAGES は draw の前の方（layer_flaws_of より先）で決める

    def late_fix_step(k, item, flaws):
        """最後の検品のあとで絵を変える直し（最終チェックの線の戻し、レイヤーの描き直し）を、済んだ直しの工程として計画に入れ、
        入ったその時に見出しと数を知らせる。前は見出しを出さずに絵を変え、窓の欄は最後の確かめの工程（仕上げ／確かめる 読めるか）の
        まま、確かめの間にキャンバスが変わって見えた（何をしているかが欄と合わない）"""
        old_need = plan.need()
        at = plan.pos
        plan.insert([step("mend", k, item, status="done", flaws=list(flaws[:3]))], at=at)
        j, nn = plan.number(at)
        plan.advance()
        said_no[0] = j
        say(f"工程 {j}/{nn}「{plan.label(plan.steps[at])}」: " + "、".join(flaws[:3]))
        tell_count()
        grew(old_need)

    def mend_layer(k, flaws):
        """最終検品で見つけた欠陥の持ち主の工程 k のレイヤーだけを、その工程の入口の絵から描き直して入れ替える（#456）。
        前は持ち主の工程を求めたあと仕上げに固定し、清書・アタリのレイヤーには触らなかった。入口の絵へ絵全体を戻すと
        塗った絵がラフに戻るので、描き直すのはレイヤーだけにし、今の絵（塗り）とほかのレイヤーは残す。
        清書・線画は、描き直した線のうち今の絵から消えた所だけを戻す（restore_missing_lines と門）。描き直せたら True"""
        snapshot = entry.get(k)
        lay = "清書" if k == LATE_FROM + 1 else names[k]
        if snapshot is None or k not in drawer or not draws(k):
            say(f"「{names[k]}」の入口の記録が無いので、{lay}のレイヤーは描き直せません。仕上げで直します")
            return False
        late_fix_step(k, "最終検品", flaws)
        kept = dict(st)
        kept_layers = dict(st.get("layers") or {})
        visits[k] += 1
        try:
            st.clear()
            st.update(snapshot)
            st["layers"] = dict(snapshot["layers"])
            # 入り口の絵から描き直すと、模型への頼みは初めの回とまったく同じになる（手の 4 段など）。同じ絵しか返らないので、控えた絵を使う
            painter.ready.extend(stage_made.get(k, ()))
            got = drawer[k](visits[k])
            drawn = got.get("lines") if k == 2 else got.get("image")   # アタリは色鉛筆の線（作れなければ None）
            # 描き直した工程の絵を、その工程の検品でもう一度測る（その工程の入口の状態のまま測る。工程の検品は工程の絵を測る物なので）。
            # 前は測り直さず、持ち越した崩れ（remaining）が残ったままになり、最後の検品が毎回同じ崩れを出して、
            # 同じレイヤーの描き直しと数画素の線の戻しを 1 回の直しとして足し続けた（B-408）
            stage_pic = got.get("image")
            relooked = measurer[k](stage_pic) if stage_pic is not None else None
        except (Stopped, pausekeep.Paused, pausekeep.PhaseInstallFailed):
            st.clear()
            st.update(kept)
            raise
        except Exception as e:   # noqa: BLE001  描き直せなくても今の絵とレイヤーは残す。訳は知らせる
            st.clear()
            st.update(kept)
            say(f"{lay}のレイヤーを描き直せませんでした（{type(e).__name__}: {e}）。今の絵のまま仕上げで直します")
            return False
        st.clear()
        st.update(kept)
        if drawn is None:
            say(f"{lay}のレイヤーを描き直せませんでした。今の絵のまま仕上げで直します")
            return False
        img = st.get("image")
        if img is not None and drawn.size != img.size:
            drawn = drawn.resize(img.size)
        if k == LATE_FROM and pro_cleanup_follows and (marks := ink_shadow_marks(drawn)):
            drawn = pencil_picture(marks, drawn.size, over=drawn) or drawn   # 描き直した線画にも、線のあとで影の斜線を引く
        st["layers"] = {**kept_layers, lay: drawn}
        # Pro は描き直した線を清書のレイヤーが持つ。色の絵へ線の切れ端を戻さない（B-430）
        if k in (LATE_FROM, LATE_FROM + 1) and img is not None and not prefer_quality:
            fixed, n_px = pt.restore_missing_lines(drawn, img)
            fixed = admit(img, fixed, f"最終検品（{lay}のレイヤーの描き直し）", skip=LINE_SKIP)
            if n_px and fixed is not img:
                st["image"] = fixed   # 門を通した絵（上の admit）
        try:
            drawn.save(keep / f"layer-{layer_file_no(k):02d}-{lay}.png")
        except OSError as e:
            say(f"描き直した{lay}のレイヤーを保存できませんでした（{e}）")
        say(f"最終検品の崩れ（{'、'.join(flaws[:2])}）を受けて、「{names[k]}」の{lay}のレイヤーだけを描き直しました。塗った絵とほかのレイヤーは残します")
        relook_stage(k, relooked)
        return True

    def relook_stage(k, res):
        """描き直した工程 k の検品の結果で、その工程から持ち越した崩れ（remaining の「工程名: 崩れ」）を測り直した値に置き換える。
        消えた崩れは外し、残った崩れは今の数字で残す。読めなかったときは置き換えない（読めないのに直ったとは言わない）"""
        if not res or not res.get("readable"):
            return
        head = f"{names[k]}: "
        by_item = items.split(list(res.get("flaws", [])))
        for it in list(remaining):
            own = [f for f in remaining[it] if f.startswith(head)]
            if not own or it not in covers[k]:
                continue
            others = [f for f in remaining[it] if not f.startswith(head)]
            now = [head + f for f in by_item.get(it, [])]
            if now or others:
                remaining[it] = others + now
            else:
                remaining.pop(it, None)
            if not now:
                say(f"描き直した「{names[k]}」を測り直すと、「{it}」の崩れは消えていました: " + "、".join(own[:2]))

    def settled_shape(flaw):
        """塗り以降ではもう直さない崩れか。形・数の崩れと、それを数えて元の絵と比べた重さ。塗りの崩れ（色・斑点・線の途切れなど）と、
        足した言葉の反映の確かめは偽"""
        head, sep, tail = str(flaw).partition(": ")
        text = tail if sep and head in names else str(flaw)
        return text.startswith("最初の絵より良くなっていない") or items.item_of(text) in items.SHAPE_ITEMS

    def again():
        """全部の工程が済んだ。検品を通っていなければ、直しの工程を足して続ける（True を返して描く輪を続ける）。
        工程の数・直しの回数・時間では打ち切らない。止めるのは利用者の「止める」（stop の Stopped）と、模型の進みが止まった・
        メモリが危ないときの見張り（engine の見張りと memory_budget.Watch）だけ。
        前はここで「残った崩れ」を付けて未完成のまま返し、検品を通っていない絵で描き終えていた。
        利用者が「このまま進む」を選んだ崩れ（passed_over）と、利用者に聞いて止まった回（asked）は続けない"""
        nonlocal backs, left_now
        if not prefer_quality or only_draw or asked or st.get("image") is None \
                or st.get("final_review_dismissed") or st.get("final_local_only"):
            return False
        v = judge()
        own = [f for f in v["unresolved"] if f not in passed_over]
        if not own:
            judged.update(v=v, image=st.get("image"))
            return False
        left_now = list(own)   # ここで止めたら、窓と記録（phases.json）にこの崩れを出す
        weight = _round_weight(own)
        if round_best and round_best["st"].get("prompt") != st.get("prompt"):
            # 利用者が途中で言葉を足した。前の回の絵はその言葉を受けていないので、比べずに数え直す（戻すと足した言葉が消える）
            round_low.clear()
            round_seen.clear()
            round_best.clear()
        paint_only = [f for f in own if not settled_shape(f)]
        if over_base() and not paint_only:
            # 残ったのは、塗る前の元の絵で試し終えた形の崩れだけ。塗り重ねても形は変わらないので、回を足さずに描き終える。
            # 前はここで仕上げへ戻り、アタリのレイヤーまで模型で描き直して捨てるのを繰り返した（B-832）
            say("塗りの崩れは残っていません。元の絵で直しきれなかった形の崩れは、残った崩れとして付けて描き終えます: " + "、".join(own[:4]))
            judged.update(v=v, image=st.get("image"))
            return False
        lighter = not round_low or weight <= round_low[-1] - PROGRESS_MIN
        idle = round_low.count(round_low[-1]) if round_low else 0   # 軽くならないまま足した回の数（今の回を含む）
        left_key = tuple(sorted(own))
        if left_key in round_seen or (not lighter and idle >= NO_PROGRESS):
            # 仕上げの直しを足しても、残った崩れが前の回とまったく同じか、NO_PROGRESS 回続けて軽くならなかった（直しの中の
            # 「進まなかった」と同じ数え方）。通っていない崩れは残った崩れとして返す（完成にはしない）。
            # 前は崩れの文が 1 字も違わないときだけ止めていた。直しの中の数えは回り直すたびに 0 へ戻るので、
            # 測った数字が 0.01 揺れるだけで、同じ直しを終わりなく足し続けた（B-680）
            if weight > round_best.get("weight", weight) + PROGRESS_MIN:
                say("足した直しで崩れが増えたので、一番良かった絵に戻します")
                # 絵とレイヤーのほかの、利用者の答えと直しの数えは今の物を残す
                carried = {k: st[k] for k in ("prompt", "pro_foundation", "added_during_pro", "phase_recovery", "final_retries") if k in st}
                st.clear()
                st.update(round_best["st"], layers=dict(round_best["st"]["layers"]))
                st.update(carried)
                remaining.clear()
                remaining.update(copy.deepcopy(round_best["remaining"]))
                own = left_now = list(round_best["own"])
                show_phase(st["image"], n - 1)
                last_row = final.get(n - 1)
                try:   # 工程の記録と保存したレイヤーも、返す絵とその崩れに合わせる
                    if last_row is not None:
                        last_row["after"] = list(own)
                        last_row["image"] = save_img(st["image"], n - 1, f"{names[n - 1]}-一番良い絵")
                    for k in (LATE_FROM, LATE_FROM + 1):
                        lay = "線画" if k == LATE_FROM else "清書"
                        path = keep / f"layer-{layer_file_no(k):02d}-{lay}.png"
                        if path.exists() and st["layers"].get(lay) is not None:
                            st["layers"][lay].save(path)
                except OSError as e:   # 記録を書けないだけで、描いた絵を失わない
                    say(f"一番良かった絵の記録を書けませんでした（{type(e).__name__}）。絵はそのまま渡します")
            say("直しの工程を足しても、残った崩れが軽くなりません。進みが止まったので、残った崩れを付けて描き終えます: "
                + "、".join(own[:4]))
            return False
        if weight < round_best.get("weight", float("inf")):
            round_best.update(weight=weight, st={**st, "layers": dict(st["layers"])}, remaining=copy.deepcopy(remaining), own=list(own))
        round_low.append(weight if lighter else round_low[-1])
        round_seen.add(left_key)
        round_open[0] = left_key
        target = again_from(v)
        for k in sorted(set(owners_of_layers)):
            if k in LAYER_MEND_STAGES and k < n - 1:
                # 欠陥の持ち主の線の工程（アタリ・線画・清書）は、その工程のレイヤーだけを描き直す（#456）。塗った絵とほかのレイヤーは残す
                mend_layer(k, [f for f in own if f.startswith(f"{names[k]}: ") or k == v.get("layer_flaws_at", {}).get(f)] or own)
        # 仕上げまで描いた絵を前の工程の入口の絵（ラフ画など）で置き換えない。置き換えると、塗った絵がラフ画に戻り、
        # 止めたときにラフ画が保存された。描き終えたあとの直しは、今の絵を土台にした仕上げの直しだけで行う
        target = n - 1   # 回数では打ち切らない。止めるのは利用者の「止める」だけで、そのときも絵は仕上げの絵のまま
        old = plan.need()
        if target == n - 1:
            # 仕上げの確かめから直し直す。今の絵を土台にし、崩れのある所だけを囲んで直す（絵全体は描き直さない）。
            # 新しい回の記録（phase_row）が、進まなかった直しの数えを数え直す。強さの段（tries）は持ち越して、同じ手を繰り返さない
            last_round[0] = st["image"].copy()
            for it in [it for it in remaining if it in covers[n - 1]]:
                remaining.pop(it, None)
        else:
            snapshot = entry.get(target)
            carried = {k: st[k] for k in ("prompt", "pro_foundation", "added_during_pro", "phase_recovery") if k in st}
            st.clear()
            st.update(snapshot)
            st.update(carried)
            st["layers"] = dict(snapshot["layers"])
            remaining.clear()
            if target <= 2:
                composition_mended.clear()
            last_round[0] = None
        close_rows(target)
        visits[target] += 1
        backs += 1
        plan.restart(target, draws, items_by_phase, extra_by_phase)
        grew(old)
        round_open[0] = None
        say(f"検品を通っていないので、「{names[target]}」から直しの工程を足して続けます（残っている崩れ: "
            + "、".join(own[:4]) + "）")
        return True

    def exit_phase(i, row, s, label):
        """工程の出口（finish_phase。工程の絵とレイヤーの保存を含む）を通す。出口で落ちたら（保存の PermissionError など）、
        工程の作業と検品を済ませた今の絵のまま、出口からやり直せる保留を残して止める（#467）。
        前は出口の呼び出しが工程の例外の受け口の外にあり、保留が作られず、同じ工程から再開できなかった"""
        try:
            if names[i] != "描き込みラフ":   # 確かめる物の無い工程では待たず、筆が描いている間に線画の線を決める
                await_brush()   # 確かめ直しで採った絵も、描き終わってから工程の出口で見る
            finish_phase(i, row)
        except Exception as e:   # noqa: BLE001
            if not pause_key or (isinstance(e, (Stopped, pausekeep.Paused)) and not isinstance(e, StopAndKeep)):
                raise
            nonlocal entry_step
            s["exit_pending"] = True   # 再開したら、この段の作業はやり直さず出口だけを通す
            entry_step = dict(st)
            keep_pause(f"「{label}」の出口で一時停止", {"mend_before": mend_before.copy(), "moved": moved.copy()})
            progress("paused")
            raise pausekeep.Paused(f"「{label}」の出口で一時停止しました（{type(e).__name__}: {e}）。"
                                   "途中まで保存したので、「再開」でこの工程の出口から続けます", pause_key) from e

    def aside_state(work, *held):
        """work を、工程の状態（st と held の並び）を変えずに行う。知らせも出さない。返すのは (work の答え, 変わった st, 消えた名前)"""
        kept, lists, quiet = dict(st), [copy.deepcopy(x) for x in held], hushed[0]
        hushed[0] = True
        try:
            got = work()
            new = {k: v for k, v in st.items() if k not in kept or kept[k] is not v}
            return got, new, [k for k in kept if k not in st]
        finally:
            hushed[0] = quiet
            st.clear()
            st.update(kept)
            for x, was in zip(held, lists):
                x[:] = was

    traced: dict = {}   # 先に決めた線画（原画、大きさ、描く工程の答え）。原画がそのままなら、線画の工程がそのまま使う

    def trace_ahead():
        """線画の線を先に決める。線画は原画だけをなぞるので、原画が同じなら、線画の工程に入ってから決めた線と同じになる"""
        raw = (st.get("base") or {}).get("image")
        if raw is None or st.get("image") is None or _explicit_scene(st["prompt"]) or not draws(LATE_FROM):
            return None
        if traced.get("raw") is not raw or traced.get("size") != st["image"].size:
            traced.clear()
            try:
                traced.update(raw=raw, size=st["image"].size, got=aside_state(lambda: trace(visits[LATE_FROM]), tones))
            except Stopped:
                raise
            except Exception:   # noqa: BLE001  先回りで描けない線は、線画の工程がもう一度決め、訳もそこで出す
                return None
        return traced["got"]

    trace = drawer[LATE_FROM]

    def d_traced(v):
        """線画の工程。先に決めた線の原画が今の原画と同じなら、それを使う"""
        raw = (st.get("base") or {}).get("image")
        if not traced or traced["raw"] is not raw or st.get("image") is None or traced["size"] != st["image"].size:
            return trace(v)
        got, new, gone = traced["got"]
        traced.clear()
        st.update(new)
        for k in gone:
            st.pop(k, None)
        ink_guard(got["image"], "線画の線", reference=raw)   # 目安の線（描き込みラフ）がそろった今の状態で、もう一度見張る
        return dict(got)

    drawer[LATE_FROM] = d_traced


    def lay_tone(i, held=None):
        """清書の済んだ絵に、下塗りの前のトーンを貼らせる。渡すのは濃さを読む元の絵だけで、貼る所と直す線は、窓が描いた線から決める
        （atelier/app/window/pro_line_tone.py）。筆が貼っている間に、こちらは下塗りを計算する。
        held は、原画の直しが済む前に先に貼る回の、まだ線の無い所（bool）。そこは空けておき、直しが済んだあとの回で貼る"""
        raw = (st.get("base") or {}).get("image")
        if not apart or raw is None or "清書" not in names or toned:
            return
        from atelier.paint import tone_layer
        shown = raw.convert("RGB")
        j, nn = plan.number()
        shown.info[PHASE_TAG] = {"phase": tone_layer.NAME, "layer": tone_layer.UNDER_LINES, "no": j, "need": nn, "total": total,
                                 "tool": "brush", "draw_on_layer": True, "go_on": True,
                                 **({} if held is None else {"held": held}), "later": still_to_draw(i, tone_layer.UNDER_LINES),
                                 "parts": pt.parts_known(raw) if _is_person() else None}   # 髪・肌・服ごとに、同じ段のトーンをそろえる
        on_preview(shown)
        if held is None:
            toned.append(True)

    def front_work(call_args):
        """裏の模型が原画の囲み（call_args の 4 つ目）を直している間に、筆の先の仕事をする。直しに掛からない線だけを先に渡すので、
        直しが済んだときに引き直す線が増えない。渡す絵は見せる物だけで、工程の絵は、直した原画から今までどおりに決める"""
        cur = plan.current()
        if cur is None or cur["phase"] != 2 or cur["kind"] != "draw" or len(call_args) < 4 or not atari_live.get("lines"):
            return None

        def show(i, img, strokes):
            foreseeing[0] = True
            try:
                show_phase(img, i, strokes=strokes, pending_save=True)
            finally:
                foreseeing[0] = False

        def rough_detail():
            if "描き込みラフ" in shown_layers or not draws(3):
                return
            got = aside_state(lambda: drawer[3](visits[3]), tones)[0]
            if got.get("shown") is not None:
                show(3, got["shown"], got.get("strokes"))

        def held_back():
            """いま直している所と、このあと直す手（原画の大きさの bool）"""
            import numpy as np
            raw = st["base"]["image"]
            wrong = [(tuple(b), k) for b, k in handcheck.bad_regions(hands_of(raw, st.get("base_tags")))]
            held = np.asarray(call_args[3].convert("L").resize(raw.size)) > 0
            if wrong:
                held = held | (np.asarray(_mask(raw.size, wrong)) > 0)
            return held

        def untouched(strokes, size):
            """直している所に掛からない線"""
            raw, held = st["base"]["image"], held_back()
            sx, sy = raw.width / size[0], raw.height / size[1]
            return [x for x in strokes
                    if not any(held[min(raw.height - 1, max(0, int(p[1] * sy))), min(raw.width - 1, max(0, int(p[0] * sx)))] for p in x["points"])]

        def show_lines(i, got):
            lines = untouched(got["strokes"], got["image"].size)
            pic = pencil_picture(lines, got["image"].size) if lines else None
            if pic is not None:
                show(i, pic, lines)

        def clean_lines_first():
            got = trace_ahead() if "線画" not in shown_layers else None
            if got is not None and got[0].get("strokes"):
                show_lines(LATE_FROM, got[0])

        def ink_first():
            """清書も、直しに掛からない線を先に引く。線画で決めた道の太さだけを変えるので、線画が同じなら同じ線になる"""
            if "線画" not in ahead or "清書" in shown_layers or not pro_cleanup_follows:
                return
            drawn = trace_ahead()
            if drawn is None:
                return
            got, new, gone = drawn

            def clean():
                st.update(new)
                for k in gone:
                    st.pop(k, None)
                st["image"] = got["image"]   # 門の外: aside_state が済んだら戻す仮の絵。窓へ渡すのは線だけで、次の工程の絵は清書の工程が門を通して決める
                st["layers"] = {**st["layers"], "線画": got["image"]}
                return drawer[LATE_FROM + 1](visits[LATE_FROM + 1])
            try:
                made = aside_state(clean, tones)[0]
            except Stopped:
                raise
            except Exception:   # noqa: BLE001  先回りで引けない清書は、清書の工程がもう一度決め、訳もそこで出す
                return
            if made.get("strokes"):
                show_lines(LATE_FROM + 1, made)

        def tone_first():
            """トーンも、直している所を空けて先に貼る。直しを待つ間に筆を止めず、線の切れと段差も早く見つかる"""
            if "清書" in ahead:
                lay_tone(LATE_FROM + 1, held_back())
        return [rough_detail, clean_lines_first, ink_first, tone_first]

    def brush_time(i):
        """筆が工程 i を描いている間に、裏の仕事を進める。終わったら筆の描き終わりを待つ"""
        if apart and unseen:
            if i == 1 and draws(2) and not _explicit_scene(st["prompt"]):
                def first_mend():
                    if st.get("base") is None:
                        paint_base()
                    mend_atari_guide()
                    follow_atari(first=True, show=False)
                    for settle in SETTLES:
                        settle()
                aside_state(lambda: painter.foresee(first_mend), part_tried, judged_hands, hand_change_told, tones, gate_log)
            elif i == 2:
                trace_ahead()
        await_brush()

    if apart:
        painter.__dict__["meanwhile"] = front_work
        for u in (saved or {}).get("unseen") or ():   # 止めたときに筆が描き終えていなかった工程の絵を、続きの初めに渡し直す
            if u["at"] != plan.pos:
                show_phase(u["image"], u["phase"], **u["kw"])

    entry_step = dict(st)
    left_now: list = []
    try:
        while not plan.done() or again() or lay_last_ink_shadow():   # 済んでも検品を通っていなければ、直しの工程を足して続ける
            stop()
            s = plan.current()
            i, item, kind = s["phase"], s.get("item", ""), s["kind"]
            entry_step = dict(st)   # 打ち切られたら、この工程に入ったときの土台から続ける
            step_mend_before = mend_before.copy()
            step_moved = moved.copy()
            step_counts = counts_now()
            row = phase_row(i)
            if not row["steps"] and not resumed:
                entry[i] = {**st, "layers": dict(st["layers"])}  # レイヤーも工程入口の状態として控える
            painter.made.clear()
            if not resumed:
                painter.ready.clear()   # 控えを使うのは、途中で止めた工程をやり直す間だけ
            resumed = False
            j, nn = plan.number()
            said_no[0] = j
            label = "構図ラフ／構図の準備" if i == 1 and kind == "draw" else plan.label(s)
            # 数（i/N と累計）は COUNT_NOTE で欄の 1 行にだけ出す。ここに「直し n 回、累計 m 工程」を足すと、同じ数が文でも出て欄が汚れた
            def announce(at=f"工程 {j}/{nn}「{label}」: ", kind=kind, i=i, s=s):
                say(at + (phase_info[i][1] if kind == "draw" else f"見る物: {phase_info[i][2]}" if kind in ("check", "recheck") else "、".join(s.get("flaws", [])[:3])))
                tell_count()

            if kind not in ("check", "recheck") or s.get("exit_pending"):
                announce()   # 確かめる工程は、筆が描き終わってから知らせる。先に知らせると、描いている途中で「確かめています」に変わる
            progress("drawing", left_now)
            tones.clear()
            if polishes() and i > LATE_FROM and i <= FINISH_DRAW:
                polish_start()
                if i < FINISH_DRAW:
                    polish_poll()
            if kind == "draw" and names[i] == "下塗り":
                settle_edges()
                lay_tone(i)
            t0 = time.time()
            if s.get("exit_pending"):
                # 工程の出口（finish_phase）で落ちて保留した回の再開。工程の作業と検品は済んでいるので、出口だけをやり直す（#467）
                s.pop("exit_pending", None)
                exit_phase(i, row, s, label)
                plan.advance()
                continue
            try:
                if kind == "draw":
                    if i == LATE_FROM and st.get("image") is not None and not st.get("ink_first"):
                        # ラフをレイヤーとして残す。線画はこの上に描き、工程の絵では
                        # ラフを薄くして下に敷く（利用者の進め方）。検品と直しは線の絵で行う
                        if not (_explicit_scene(st["prompt"]) or prefer_quality) or "ラフ" not in st["layers"]:
                            st["layers"]["ラフ"] = st["image"]  # 従来の線・ゴミ検品の参照を保つ
                        paper = st.get("rough_paper", st["layers"]["ラフ"])
                        paper.save(keep / f"layer-{2 + 1:02d}-ラフ.png")
                    if i == LATE_FROM + 1 and st.get("image") is not None and not prefer_quality:
                        # The older non-Pro route has no independently accepted
                        # pen result. Pro must never copy an untyped canvas here.
                        st["layers"].setdefault("線画", st["image"])
                        st["layers"]["清書"] = st["image"]
                    if names[i] == "下塗り" and st.get("image") is not None:
                        # 清書のレイヤー: 清書の済んだ線。色はこの上に乗せる。ゴミ取りは清書で済んでいるので、ここでは消さない
                        # （色の直前にもう一度消すと、細い線やディテールまで消える。利用者の規則）
                        st["layers"].setdefault("線画", st["image"])   # 清書の工程の無い版の途中保存から続けたときだけ、ここで線画を残す
                        st["layers"]["清書"] = st["image"]
                    if i == 2 and not only_draw:
                        make_checklist(row)   # アタリを描き始める前に、アタリで確かめる物を一覧にする
                    got = drawer[i](visits[i])
                    if i in LAYER_MEND_STAGES:
                        stage_made[i] = list(painter.made)
                    before, img = st.get("image"), got.get("image")
                    img, _kept_lines = keep_guarded_lines(i, before, img)
                    gate_base = got.get("gate_base", before)
                    if got.get("gate", True) and gate_base is not None:
                        # 下塗りでは線の紙と色を比べず、線を戻す加工の前に採った色を基準にする。
                        # gate_ref を渡した工程（アタリ）は、比べる相手だけを替えて、門に落ちた
                        # ときの戻り先は入り口の絵のままにする
                        img = admit(gate_base, img, f"「{names[i]}」", skip=PEN_SKIP if names[i] == "線画" else (),
                                    ref=got.get("gate_ref"))
                    if i > LATE_FROM + 1 and img is not None:
                        # 保存と表示の前に直す。崩れた手を 1 度も見せず、後で前の絵へ戻す・描き直す理由を作らない
                        img, put_px = keep_base_shape(img)   # 門の外: 元の絵の色を、元の絵と違う所にだけ置く
                        if put_px:
                            row["shape_painted"] = row.get("shape_painted", 0) + put_px
                            say(f"「{names[i]}」の計算で細い所がつぶれた形を、元の絵の色で塗り重ねました（{put_px} 画素）")
                            if got.get("shown") is not None:
                                got["shown"] = img
                    d = diff(before, img) if img is not None else {"mean": None}
                    s["diff"] = d.get("mean")
                    # Pencil guides can change little of the total page while
                    # still supplying new, visible structure for pen tracing.
                    guide_atari = i == 2 and (_explicit_scene(st["prompt"]) or prefer_quality) and got.get("lines") is not None
                    # 影・明暗・ハイライトは、主役の一部だけを変える筆の工程。絵全体の差の平均が小さくても、変わった画素があれば描いた工程。
                    # 仕上げも、手本に寄せて戻す目・指・縁は絵の一部なので同じに数える（前は数千画素を戻しても差の平均が DIFF_MIN に届かず、
                    # 「描き重ねても絵は変わりませんでした」と言って工程の絵を保存せず、窓へも渡さなかった）
                    small_stroke = guide_atari or names[i] in ("影", "明暗", "ハイライト", "仕上げ") or bool(
                        got.get("strokes") and (names[i] in ("描き込みラフ", "細部", "ハイライト", "仕上げ")
                                                or (prefer_quality and i in (LATE_FROM, LATE_FROM + 1)))
                    )
                    min_diff = 0 if small_stroke else DIFF_MIN
                    s["changed"] = img is not None and (before is None or
                        ((d["mean"] or 0) >= min_diff and (not small_stroke or img.tobytes() != before.tobytes())))
                    s["words"] = list(got.get("words", []))
                    if img is not None:
                        st["image"] = img   # 門を通した絵（上の admit。始めの絵と、頼みの柄を入れた絵は比べる相手が無い）
                    row["words"] += s["words"]
                    if i == 1:
                        st.pop("rough_paper", None)
                        if got.get("shown") is not None:
                            st["rough_paper"] = got["shown"]
                            if _explicit_scene(st["prompt"]) or prefer_quality:
                                st["layers"]["ラフ"] = got["shown"]
                    row["numbers"].update(got.get("numbers") or {})
                    if got.get("note"):
                        row["note"] = got["note"]
                    if s["changed"]:
                        # 工程の絵は表示用の合成があればそちら（線画は薄いラフの上に線）。
                        # 検品・次の工程・前後比較は、レイヤーそのもの（img）で進める
                        # ラフ画は検品した鉛筆の絵を保存し、そのまま窓へ渡す（F97）
                        s["image"] = save_img(got.get("display") or img, i, names[i], shown=got.get("shown", img),
                                              strokes=got.get("strokes") if got.get("shown") is not None else None)
                        row.update({"image": s["image"], "changed": True, "diff": s["diff"]})
                    elif img is not None and (i == LATE_FROM + 1 or (i == LATE_FROM and prefer_quality and got.get("strokes"))):
                        # Even identical pixels belong to a separate ink pass and layer.
                        s["image"] = save_img(got.get("display") or img, i, names[i], shown=img, strokes=got.get("strokes"))
                        row.update({"image": s["image"], "kept": True})   # kept: 絵は変わらないが工程の絵として保存した（累計に数えた）
                    elif img is not None and names[i] in ("アタリ", "描き込みラフ") and got.get("display") is not None:
                        # アタリも清書と同じ。鉛筆の下描きが描き重ねでほとんど変わらなかった回も、利用者に見せる色鉛筆の線の絵
                        # （display）は土台から新しく引いた絵なので、工程の絵として保存する。保存しないと、記録にも測る台の置き場にも
                        # アタリの絵が残らなかった（測る台の draws は image の無い工程を飛ばす）。絵は変わっていないので changed は立てない。
                        # 描き込みラフも同じで、次の工程へ渡す絵は変えず、鉛筆で描き込んだ線の絵（display）を工程の絵として保存する
                        s["image"] = save_img(got["display"], i, names[i], shown=got.get("shown", img),
                                              strokes=got.get("strokes") if got.get("shown") is not None else None)
                        row.update({"image": s["image"], "kept": True})
                    elif img is not None and own_layer(i) not in shown_layers and names[i] != "描き込みラフ" and (
                            names[i] != "仕上げ" or prefer_quality):
                        # 描いたが前の工程の絵とほとんど変わらなかった。保存も記録も変えず、窓にだけ渡して、
                        # この工程のレイヤーを立てる（工程ごとに新しいレイヤーに描く決まり）。仕上げは描き終わりの絵が
                        # 仕上げのレイヤーに届くので渡さない（渡すと、変わらない絵で「仕上げ（直し）」のレイヤーが立った）。
                        # ただし Pro（精度優先）の仕上げは渡す。Pro の仕上げのレイヤーは、それまでの色のレイヤーが塗り残した差と、不透明な
                        # 塗りの下に隠れた清書の線を、描き終わりの絵に合わせて描く工程（窓の exact の筆）で、手本合わせも網点も無い回に
                        # 渡さないと仕上げの筆が動かず、描き終わりの外の線が消えたまま・ハイライトの白がはみ出したままになった（B-415。
                        # 背景の手本で、仕上げのレイヤーが立たず、手本より 24 より明るい画素 704）。同じ絵を後で渡し直しても、show_phase が
                        # 同じレイヤーの同じ画素は渡さないので、「仕上げ（直し）」は立たない
                        # 描き込みラフも渡さない。この工程の img は前の工程の絵（アタリの下描き）そのままで、描き込んだ線（display）が
                        # 無い回に渡すと、窓がその絵を鉛筆でなぞり直し、0 本と記録した工程のレイヤーに前の工程の絵が出た（Issue #488）
                        show_phase(img, i, strokes=got.get("strokes"))
                    if got.get("lines") is not None:
                        # アタリの色鉛筆の線（骨組みの線とパースの線。F97）とそのストローク。アタリのレイヤーにはこの線だけを渡す。
                        # 鉛筆の下描き（img。次の線画の土台）は窓へ渡さない（show_phase）。ラフ画のレイヤーを描き変えないため。
                        # 渡すのはアタリの絵を保存した（累計に数えた）あと。前は保存の前に渡し、印の total がラフ画の累計のままだった
                        show_phase(got["lines"], i, layer="アタリ", strokes=got.get("strokes"))
                    if not s["changed"] and before is not None and img is not None:
                        # 飛ばしたのではなく、確かめたうえで足す物が無かったことが分かる言い方にする（何を確かめたかは描く工程が idle で返す）
                        say(f"「{names[i]}」: " + (got.get("idle") or "描き重ねても絵は変わりませんでした")
                            + "。絵は前のまま、この工程の確かめへ進みます")
                    rough_stroke_count = ((got.get("numbers") or {}).get("rough") or {}).get("strokes", 0)
                    painted = img is not None and (s["changed"] or bool(got.get("strokes") or rough_stroke_count))
                    # 検品には進めるが、絵を変えず筆の記録も無い段を
                    # 「描いた」とは記録しない。元の絵は残す。
                    s["status"] = "done" if painted else "unchanged"
                    no_image = f"{names[i]}／描く"
                    if img is None:
                        remaining[no_image] = [f"「{names[i]}」で描画結果を保存できませんでした"]
                    else:
                        remaining.pop(no_image, None)
                elif kind == "finish":
                    op = finish_recipes.OPS[s["operation"]]
                    before, ref = st["image"], (st.get("base") or {}).get("image")
                    details = row["numbers"].setdefault("仕上げ手法", {"style": profile, "passes": []})
                    record = {"operation": op.key, "brush": op.tool}
                    if op.key == "reserve":
                        s["status"] = "done"
                        record["status"] = "保護"
                    elif before is not None and ref is not None:
                        retry = st.get("phase_recovery", {}).get(names[i], 0)   # 手法の段を持つ工程（仕上げ）へ戻った回数だけ控えめにする
                        candidate, strokes, reason = finish_recipes.render_pass(
                            op, before, ref, reserve=reserve_paper, conservative=retry,
                        )
                        candidate, _kept_lines = keep_guarded_lines(i, before, candidate)
                        if strokes:
                            candidate = mend_crushed(before, candidate, op.label)
                        out = admit(before, candidate, op.label, skip=LINE_SKIP if op.key in ("hard", "tint") else ())
                        if strokes and out is not before and out.tobytes() != before.tobytes():
                            st["image"] = out  # 門（admit）が採用した仕上げの絵
                            s["status"] = "done"
                            s["image"] = save_img(out, i, op.label)
                            row.update({"image": s["image"], "changed": True})
                            record.update(status="描画", strokes=len(strokes))
                        else:
                            s["status"] = "unchanged"
                            record.update(status="見送り", reason=reason or "検品で採用されなかった")
                    else:
                        s["status"] = "unchanged"
                        record.update(status="未描画", reason="描画または参照がない")
                    details["passes"].append(record)
                elif kind in ("check", "recheck"):
                    brush_time(i)
                    announce()
                    res = measure(i, fresh=(kind == "recheck"))
                    got_flaws = list(res["by_item"].get(item, []))
                    s["found"] = got_flaws
                    s["numbers"] = res.get("numbers", {})
                    s["readable"] = bool(res.get("readable"))
                    s["status"] = "done"
                    if kind == "check" and not row["found"] and not row.get("measured"):
                        row["found"] = list(res["flaws"])   # 工程で初めに見つけた崩れ（全部の項目）
                        row["measured"] = True
                    if res.get("show") is not None and not row.get("show") and kind == "check":   # 骨組みを重ねた確かめの絵。数えずに残す
                        p_show = keep / f"{i + 1:02d}-{names[i]}-確かめ.png"
                        res["show"].save(p_show)
                        row["show"] = str(p_show)
                    if kind == "check":   # 初めの並びに無い項目に崩れが出たら、その工程の確かめの最後に確かめる工程を足す。
                        # ただし足すのは、その工程が扱う項目（covers）だけ。測る工程が広いと
                        # （線画は状態の把握にアタリの検品一式でも測る）、他の工程の仕事まで
                        # その場で直し始めて、適所でない直しが膨らみ、絵も壊れる
                        planned = {x.get("item") for x in plan.steps[:plan.end_of_phase(i)] if x["phase"] == i
                                   and x["kind"] == "check" and x.get("visit", visits[i]) == visits[i]}
                        # 崩れは出ていないが読めなかった項目（unread だけの項目）にも確かめる工程を足す。
                        # 足さないと、下の「読めなかった項目を残った崩れにする」所へ届かず、仕上げの透け・目の色・
                        # 確かめられなかった架空の物が、読めないまま完成になっていた（検品できなかった絵は崩れとして扱う）
                        seen_items = list(res["by_item"]) + [u for u in (res.get("unread") or {}) if u not in res["by_item"]]
                        extra = [it for it in seen_items if it not in planned
                                 and (it in (res.get("covers") or ()) or it in (items.OTHER, items.READABLE))]
                        if extra:
                            old = plan.need()
                            plan.insert([step("check", i, it, visit=visits[i]) for it in extra], plan.end_of_phase(i))
                            grew(old)
                    if kind == "recheck":
                        prev = phase_left.get(str(i), {}).get(item, [])
                        kk = tkey(i, item)
                        was_moved = kk in moved
                        moved.discard(kk)
                        if prev and not got_flaws and was_moved:
                            cleared[kk] = cleared.get(kk, 0) + 1
                        # 責任の判定: この直しで別の項目の崩れが増えていたら、それは新しい
                        # 仕事ではなく、この直しが壊した物。直す前の絵に戻し、この直しの
                        # 失敗として数える（壊した分を別の直しに回して「直った」ことに
                        # しない。塗りつぶして見えなくするのも同じで、そもそも壊さない）
                        before = mend_before.pop((i, item), None)
                        if before is not None:
                            others_worse = broken_by_mend(item, before, res)
                            side = mend_side_repair(i, item, before, others_worse) if others_worse else None
                            if side is not None:
                                res = side
                                got_flaws = list(res["by_item"].get(item, []))
                                s["found"] = got_flaws
                                others_worse = []
                            if others_worse:
                                say(f"「{item}」の直しで「{'、'.join(others_worse)}」が壊れたので、直す前の絵に戻します（壊した分は、この直しの失敗として数えます）")
                                got_flaws = prev
                                s["reverted"] = True
                                no_progress[kk] = no_progress.get(kk, 0) + 1
                        if prev and got_flaws and was_moved:
                            # 崩れの重さが、それまでの一番軽い所より PROGRESS_MIN 以上下がったときだけ進んだと数え、
                            # 数え直す。下がっては戻る揺れを進みと数えると、回数で切らない直しが終わらない。
                            # 絵を変えた直しが無い（空振りだけの）ときは比べない。空振りは next_hand が数えている
                            low = best.get(kk, _severity(prev))
                            if _severity(got_flaws) <= low - PROGRESS_MIN:
                                best[kk] = _severity(got_flaws)
                                no_progress.pop(kk, None)
                            else:
                                best.setdefault(kk, low)
                                no_progress[kk] = no_progress.get(kk, 0) + 1
                        if prev and _severity(got_flaws) > _severity(prev) and before is not None:
                            # 直しで崩れが増えた。直す前の絵に戻し、手を替えて直し直す（ゼロには戻らない）
                            say(f"「{item}」の直しで崩れが増えたので、直す前の絵に戻します")
                            got_flaws = prev
                            s["reverted"] = True
                        if s.get("reverted") and before is not None:
                            # 絵と検品結果を一緒に戻す。捨てた絵の枠で次の直しを組まない。
                            res, original = before
                            st.clear()
                            st.update(original)
                            memo["measured"][i] = (st["image"], st["prompt"], res)
                            lines_back = (st.get("layers") or {}).get("アタリ") if names[i] == "アタリ" else None
                            if lines_back is not None:
                                # 下描きと一緒に、アタリの色鉛筆の線も直す前の線へ窓で戻す（捨てた直しの下描きから引き直した線を残さない）。
                                # 窓に同じ線が出ていれば show_phase が渡さない
                                show_phase(lines_back, i, layer="アタリ", strokes=atari_strokes_of(lines_back))
                        elif before is not None and res.get("readable") and (i < n - 1 or line_kept_at_exit(i)):
                            # 確かめ直しで採った直しを、採った時点で窓へ渡す（v0.1.119 までの、仕上げでも直しごとに筆で見せる動き。
                            # v0.1.120 は仕上げだけ工程の最後の 1 回にして、長い直しの間、画面が止まって見えた）。
                            # 取り消した直しは上の分岐で戻すので渡らない。仕上げは、出口の線の見張りが捨てる絵を渡さない
                            show_phase(st["image"], i)
                            mend_shown.add(i)
                        if not s.get("reverted") and before is not None:
                            # 直す前に読めなかった項目が、直した後の絵で測れて崩れが出た。この直しの責任にはしない（_broken_by_mend）が、
                            # 見つかった崩れは消さない。前は、その項目の確かめる工程が直しより前に済んでいると、どこにも残らず
                            # 「崩れなし・完成」になった。この工程の項目なら、工程の最後に確かめる工程を足して直しにいく
                            # （ほかの工程の項目は deferred_of が「この工程では直さない」として残す）
                            late = [k2 for k2 in _found_after_unread(item, before[0], res)
                                    if k2 in covers[i] and plan.pending("check", i, k2) is None
                                    and plan.pending("recheck", i, k2) is None and plan.pending("mend", i, k2) is None]
                            if late:
                                say(f"直す前に読めなかった「{'、'.join(late)}」が、直した後の絵で測れて崩れが見つかりました。確かめて直します")
                                old = plan.need()
                                plan.insert([step("check", i, k2, visit=visits[i]) for k2 in late], plan.end_of_phase(i))
                                grew(old)
                    row["readable"] = bool(res.get("readable"))
                    row["numbers"].update(res.get("numbers") or {})
                    if res.get("note"):
                        row["note"] = res["note"]
                    # 測っていない項目で持ち越した崩れを外さない。
                    covered = item in (res.get("covers") or ()) or bool(got_flaws)
                    unread_why = (res.get("unread") or {}).get(item)
                    if unread_why and not got_flaws:
                        # この項目は測れなかった。崩れが無いのではないので、「崩れは見つかりませんでした」と出さず、
                        # 読めなかったことを記録に残し、持ち越した崩れも外さない。この工程の項目なら残った崩れにする（完成にしない）
                        note_unread = f"検品できませんでした（{item}: {unread_why}）"
                        phase_left.setdefault(str(i), {})[item] = [note_unread]
                        if item in covers[i]:
                            remaining[item] = [f"{names[i]}: {note_unread}"]
                        s["readable"] = False
                        left_now = [note_unread]
                        say(f"「{label}」: 読めませんでした（{unread_why}）。崩れが無いとは扱わず、残った崩れとして記録します")
                        covered = False   # 持ち越した崩れを、読めなかった確かめで外さない
                    elif covered:
                        phase_left.setdefault(str(i), {})[item] = got_flaws
                    if not (unread_why and not got_flaws):
                        left_now = got_flaws
                        skipped = (res.get("unmeasured") or {}).get(item)
                        if skipped and not got_flaws:   # 見ていないので、崩れが無いとは言わない
                            say(f"「{label}」: 測っていません（{skipped}）")
                        else:
                            say(f"「{label}」: " + ("崩れは見つかりませんでした" if not got_flaws else "崩れ " + "、".join(got_flaws[:4])))
                    if got_flaws:
                        hopeless = [r for _n, r in (res.get("unreadable") or [])]   # 部品が無い・例外で読めない検品（描き直しても読めない）
                        if i <= 1:
                            # 目的とラフ画は直さず、描き直さずに次へ進む。ラフ画の崩れはアタリで確かめる物の一覧
                            # （make_checklist）に入れ、アタリで測って直しにいく。ラフ画を種を替えて描き直す輪は、
                            # 崩れの減らない頼みでラフ画を 5〜6 回描き、1 枚の時間を何倍にも延ばした
                            if hopeless:
                                say(f"「{names[i]}」の検品は部品が無くて読めていません（{'、'.join(hopeless)}）。アタリで必ず測ります")
                            say(f"「{names[i]}」の崩れは、アタリで確かめる物に入れて、アタリで直しきります")
                            s["status"] = "listed"
                            row["listed"] = row.get("listed", []) + got_flaws
                            phase_left[str(i)][item] = []
                        else:
                            k = tries.get(tkey(i, item), -1) + 1
                            tries[tkey(i, item)] = k
                            flaws_now = got_flaws
                            if items.UNREADABLE in flaws_now:
                                # 読めなかった検品の扱い。部品が無い・例外で落ちた検品は、絵を直しても
                                # 読めるようにはならない。理由が分かる物は直しを 1 度だけ試し、それでも
                                # 読めなければ絵を直さず、未検品として理由つきで残す（完成にはしない）。
                                # 理由の分からない読めなさ（検品が動いて読めなかった）は、今までどおり直して確かめる
                                flaws_now = [f for f in flaws_now if f != items.UNREADABLE]
                                reasons = [r for _n, r in (res.get("unreadable") or [])]
                                if reasons and (any("がありません" in r for r in reasons)
                                                or any(r in unreadable_hopeless for r in reasons)):
                                    remaining[item] = [f"{names[i]}: 検品できませんでした（{r}）" for r in reasons]
                                    say(f"「{names[i]}」の検品ができませんでした（{'、'.join(reasons)}）。"
                                        "検品の故障は絵を直しても直らないので、絵は直さず、未検品として残します")
                                else:
                                    if reasons:
                                        unreadable_hopeless.update(reasons)
                                    queue_fix(i, item, [items.UNREADABLE], res, k)
                            if flaws_now:
                                queue_fix(i, item, flaws_now, res, k)
                    else:
                        tries.pop(tkey(i, item), None)
                        if covered:
                            remaining.pop(item, None)   # 持ち越した崩れが、この工程の確かめで消えた
                    if unread_why and got_flaws and i > 1 and item in covers[i]:
                        # 同じ項目に崩れと読めなかった訳が並ぶ回（仕上げの架空の物で、描かれていない物と、検出器が無くて
                        # 確かめられなかった物）。崩れの方だけを残すと、読めなかった訳は残った崩れに入らなかった。
                        # 崩れのあとに、読めなかったことも残った崩れとして足す（知らせは工程の終わりの deferred_of が出す）
                        note_unread = f"{names[i]}: 検品できませんでした（{item}: {unread_why}）"
                        if note_unread not in remaining.setdefault(item, []):
                            remaining[item].append(note_unread)
                elif kind == "mend":
                    cur = st["image"]
                    how = s.get("how") or {}
                    op = how.get("op")
                    k = int(s.get("k", 0))
                    if (i > LATE_FROM + 1 and item in items.REGION_ITEMS and how.get("regions") and over_base()
                            and (op == "region_reference" or (op is None and how.get("mask") == "regions"))):
                        # 0.2.24 までの途中保存に残る、塗り以降の手・足・顔の直し（手本の画素へ戻す直しと、模型の描き直し）。今は計画に
                        # 足さない。どちらも、その囲みを元の絵の色で塗り重ねる直しとして続ける。線画の形へ戻すと、塗った絵に線だけの紙が
                        # 貼られて残った（B-838）
                        op, how = "region_reference", {"op": "region_reference", "regions": how["regions"], "ref": "base"}
                    if not prefer_quality and op == "erase_detached" and how.get("regions") and pt.detached_erasure_mask(cur) is None:
                        # 消せる欠片が無い（離れた物は全部、部位かもしれない大きさ）。
                        # 同じ消す直しを繰り返さず、囲みの描き直しに切り替える
                        say("消せる欠片は無いので、離れた物の囲みを描き直します")
                        how = {"mask": "boxes", "regions": how["regions"]}
                        op = None
                    if op == "rejoin":
                        marked = rejoin_mask(cur, k) if cur is not None else None
                        fixed, name, area = (cur, None, None) if marked is None else pen_mend(
                            cur, marked, i, (), what="直しの縁の食い違った線", first=len(FIXES) * (k + 1))
                        better = len([p for _m, found in seam_slips(fixed) for p in found]) < len([p for _m, found in seam_slips(cur) for p in found]) \
                            if name else False
                        if better:   # 食い違いが減った物だけを入れ、この先の工程が元にする絵にも入れる
                            st["image"] = fixed   # 門の外: 縁の食い違いが減った物だけを入れる（上で数えている）
                            note_pen(cur, fixed, pen_area(cur, fixed, area), i, name)
                            s.update(status="done", changed=True)
                            fixes += 1
                            s["image"] = row["image"] = save_img(st["image"], i, f"{names[i]}-縁の直し")
                            say("前の直しの縁で食い違っていた線をつなぎました")
                        else:
                            s["status"] = "unchanged"
                            say("前の直しの縁で食い違っている線は、この描き直しではつながらなかったので、絵に入れず、手を替えます")
                    elif prefer_quality and how.get("mask") == "pen":
                        marked=mend_mask(cur,how) if cur is not None else None
                        fixed, name, area = pen_mend(cur, marked, i, s.get("flaws", []))
                        if name:   # 囲みは利用者の指示なので、描き直した物を汚れの数で捨てない
                            st["image"] = fixed if name == "囲んだ所の描き直し" else admit(cur, fixed, "赤ペンの範囲内の直し")
                        if name and st["image"] is not cur:
                            note_pen(cur, st["image"], pen_area(cur, st["image"], area), i, name)   # 赤ペンで直した所を、後の工程が直す前の形や色へ戻さない
                            s["status"]="done"
                            s["changed"]=True
                            fixes += 1
                            if names[i] == "アタリ":
                                # アタリの絵は窓へ渡らない内部の下描き。窓のアタリのレイヤー（色鉛筆の線）を囲みの中だけ引き直す（#423）
                                if atari_lines_after_mend(st["image"], mask=marked) is None:
                                    say("赤ペンで直した下描きを、アタリの色鉛筆の線に移せませんでした。アタリのレイヤーは前の線のままです")
                            else:
                                # 工程の絵の記録も直した絵にする。記録が直す前のままだと、仕上げで直してから止めた回に、直す前の絵が渡った
                                s["image"] = row["image"] = save_img(st["image"], i, f"{names[i]}-赤ペンの直し")
                            say(f"赤ペンで囲った中の「{name}」だけを直しました")
                        else:
                            s["status"]="unchanged"
                            s.setdefault("flaws", []).append(PEN_LEFT)
                            say(PEN_LEFT)
                    elif prefer_quality and op not in PURE_OPS and not (
                            item in items.REGION_ITEMS and how.get("mask") == "regions" and item in covers[i]
                            and model_parts_at(i)) and not (
                            line_shape(i, item) and how.get("mask") in ("regions", "boxes")):
                        # Older saved plans can contain a pending model repair.
                        s["status"] = "skipped"
                        queue_fix(i, item, s.get("flaws", []), {}, k, why="この工程で使える道具ではこの崩れを直せません")
                    elif op in PURE_OPS:
                        # 模型で描き直さない直し（純粋な操作）。直す工程には、必ず対応する検品がある
                        tried = mask = None   # 消さない直し（回す等）にも囲みの名前を持たせる。無いと remember_removed で落ちた
                        dd = None
                        changed = False
                        mend_name = {"rotate": "回す", "thicken": "太らせる", "erase": "消す",
                                     "shine": "光を付ける", "catchlight": "目に光を置く", "eye_color": "目の色をそろえる", "streak": "端の筋をならす", "mirror": "鏡写し",
                                     "detail": "汚れを戻す",
                                     "erase_detached": "欠片を消す", "blotch": "斑点を消す",
                                     "cover": "塗り残しを埋める", "posterize": "色を寄せる", "fill_text": "文字を背景で埋める",
                                     "prominence": "主役を際立たせる", "saturate": "色を濃くする", "see_through": "脚の輪郭を戻す",
                                     "restore_perspective": "遠近の線を戻す", "hand_ghost": "指の間の薄い描き跡を除く",
                                     "join_lines": "途切れた線をつなぐ",
                                     "level_lines": "段差の出来た線をつなぐ",
                                     "flip_face": "顔の左右を直す",
                                     "region_reference": "線画の形へ戻す" if how.get("ref") == "line" else "元の絵の色で塗り重ねる"}[op]
                        tried_key = None
                        if cur is not None and i > LATE_FROM + 1 and over_base():
                            import hashlib
                            tried_key = (hashlib.md5(cur.tobytes()).hexdigest(), item, json.dumps(how, sort_keys=True, default=str))
                        if cur is None:
                            s["status"] = "skipped"
                            queue_fix(i, item, s.get("flaws", []), {}, k, why="絵がありません")
                        elif tried_key is not None and tried_key in memo.setdefault("tools_tried", set()):
                            # 道具の直しは、同じ絵に同じ掛け方をすれば同じ絵になる。前に掛けて採らなかった物を、もう一度掛けて戻さない
                            say(f"「{item}」のこの直しは、同じ絵に前に掛けて採らなかったので、繰り返しません")
                            tried, dd = cur, {"mean": 0.0, "outside": 0.0, "inside": 0.0}
                        elif op in ("flip_face", "region_reference"):
                            boxes = [b for b, _t in how.get("regions", [])]
                            mask = _box_mask(cur.size, boxes)
                            raw_ref = (st.get("base") or {}).get("image")
                            tried, _hit = cur, 0
                            if op == "region_reference" and how.get("ref") != "line":
                                say("崩れた手・足・顔の囲みの中を、元の絵の色で塗り重ねています: " + "、".join(s.get("flaws", [])[:3]))
                                # 前の版の途中保存は、線画を直した跡も「直した所」に持っている。守ると、崩れた手のその画素だけが残った
                                tried, _hit = paint_over(cur, boxes, mended=None) if over_base() else pt.restore_boxes_from_reference(cur, raw_ref, boxes)
                            elif op == "region_reference":
                                # 清書で崩れた囲みを、形を直しきった線画の画素へ戻す（清書は形を変えない）
                                raw_ref = (st.get("layers") or {}).get("線画")
                                say("清書で崩れた手・足・顔の囲みの中を、線画の形へ戻しています: " + "、".join(s.get("flaws", [])[:3]))
                                tried, _hit = (pt.restore_boxes_from_reference(cur, raw_ref, boxes, keep_lines=False)
                                               if raw_ref is not None else (cur, 0))
                            else:
                                say("反転すると片側に歪んで見える顔を、顔の囲みの中だけ直しています: " + "、".join(s.get("flaws", [])[:3]))
                                box = boxes[0]
                                if raw_ref is not None:
                                    ref_fit = raw_ref if raw_ref.size == cur.size else raw_ref.convert("RGB").resize(cur.size)
                                    now_fv, ref_fv = pt.flip_view(cur, box), pt.flip_view(ref_fit, box)
                                    if ref_fv.get("readable") and now_fv.get("readable") and ref_fv["asym"] < now_fv["asym"]:
                                        tried, _hit = pt.restore_boxes_from_reference(cur, raw_ref, [box])
                                tried, more, _after = pt.symmetrize_face(tried, box)
                                _hit += more
                            dd = diff(cur, tried, mask)
                            changed = _hit > 0 and (dd.get("inside") or 0) > 0
                        elif op == "hand_ghost":
                            from atelier.person import hand_tools
                            say("指の間にだけ残った薄い描き跡を、近くの背景色で直しています")
                            (box, _region_tag), = how["regions"]
                            tried, mask = hand_tools.clear_ghost_finger(cur, box, how["angle"])
                            dd = diff(cur, tried, mask)
                            changed = mask is not None and (dd.get("inside") or 0) > 0
                        elif op == "restore_perspective":
                            mask = _box_mask(cur.size, [b for b, _ in how.get("regions", [])])
                            tried = cur
                            # Both entries are after shadow and highlights.
                            # Search the latest state first, within the measured area only.
                            if mask is not None and _share(mask) <= GROW_MOST:
                                for phase in (i, i - 1):
                                    prior = (entry.get(phase) or {}).get("image")
                                    if prior is None or prior is cur or prior.size != cur.size:
                                        continue
                                    candidate = (joined(cur, prior, mask, "戻した遠近の線", whole=True) or {}).get("image")
                                    if candidate is None or candidate.tobytes() == cur.tobytes():
                                        continue
                                    verified = pt.vanishing(candidate)
                                    if verified.get("readable") and verified["angle"] >= pt.VANISH_ANGLE_LEAST:
                                        tried = candidate
                                        break
                            dd = diff(cur, tried, mask)
                            changed = bool(dd.get("inside") and dd["inside"] >= DIFF_MIN)
                        elif op == "rotate":
                            angle = float(how.get("angle") or 0)
                            # 地平線が右下がり（傾きが正）のとき、反時計回り（正の角度）に回すと水平になる
                            say(f"地平線の傾きを直すため、絵を {angle} 度回しています: " + "、".join(s.get("flaws", [])[:3]))
                            tried = cur.rotate(angle, resample=Image.BICUBIC, fillcolor=pt.paper_color(cur))
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "thicken":
                            say(f"線を太らせ直しています: " + "、".join(s.get("flaws", [])[:3]))
                            r = pt.outline_radius(cur)   # 太さの狙いは直すたびに同じ。半径を大きくして繰り返すと、正常な線画が 10 倍ぐらいの太さになった
                            tried, _hit = pt.weight_lines(cur, r=r)
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                            if not changed and _hit > 0:
                                # 太らせるのは外の輪郭の線だけなので、輪郭の短い絵（廊下の柱）では、絵全体の平均の差は小さい。
                                # 同じ検品の物差しで強弱が付いた直しは、差が小さくても採る（B-543）
                                changed = pt.outline_strong(tried) and not pt.outline_strong(cur)
                        elif op == "level_lines":
                            say("途中で横へずれた線の両側を寄せて、1 本の線につないでいます: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = line_steps.mend(cur)
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体から見つけて直す操作なので、外も中も全体の差
                            changed = _hit > 0
                        elif op == "join_lines":
                            say("外の輪郭の線の無い所にだけ線を引いて、途切れをつないでいます: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.join_lines(cur, allowed=join_allowed(i, cur))
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 輪郭の全周を見る操作なので、外も中も全体の差
                            changed = _hit > 0
                        elif op == "shine":
                            kind = how.get("shine") or "water"
                            say(f"{'水に光の筋' if kind == 'water' else '葉につやの点'}を付けています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.shine_water(cur) if kind == "water" else pt.shine_leaf(cur)
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "catchlight":
                            say("瞳の上に小さな光の点を置いています: " + "、".join(s.get("flaws", [])[:3]))
                            regs = how.get("regions", [])
                            tried, _hit = pt.add_catchlights(cur, [b for b, t in regs if t == "eye"], sure=True, person=_is_person(), irises=irises_at(cur.size))
                            tried, hit1 = pt.add_catchlights(tried, [b for b, t in regs if t not in ("eye", "face_top")])
                            tried, hit2 = pt.add_catchlights(tried, [b for b, t in regs if t == "face_top"], eye_sized=True)
                            _hit += hit1 + hit2
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                            changed = _hit > 0
                        elif op == "streak":
                            say("画面の端の縦の筋を、筋の所だけ横にならしています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.smooth_streaks(cur, [b for b, _t in how.get("regions", [])])
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                            changed = _hit > 0
                        elif op == "eye_color":
                            say("左右の目の色を、片方の瞳の色合いにそろえています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.match_eye_color(cur, [b for b, _t in how.get("regions", [])], st["prompt"])
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                            changed = _hit > 0
                        elif op == "see_through":
                            say("透けた脚の輪郭を、脚と背景の境に描き戻しています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.outline_legs(cur, [b for b, _t in how.get("regions", [])], pt.parts(cur))
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                            changed = _hit > 0
                        elif op == "mirror":
                            say(f"左右対称になるよう、鏡写しで直しています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.mirror_fix(cur)
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "erase_detached":
                            say(f"部位とは言えない小さい離れた欠片を消しています: " + "、".join(s.get("flaws", [])[:3]))
                            mask = pt.detached_erasure_mask(cur)
                            if mask is None:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                                changed = False
                            else:
                                tried = pt.erase_fill(cur, mask)
                                dd = diff(cur, tried, mask)
                                changed = (dd["inside"] or 0) >= 10
                        elif op == "detail":
                            say("増えた汚れを、細部の工程に入る前の色に戻しています: " + "、".join(s.get("flaws", [])[:3]))
                            dentry = st.get("detail_entry")   # 名前は entry にしない（draw の工程の入り口の記録と別物）
                            # 前はアンシャープで質感を締めていたが、粒も一緒に強めて絵を汚した。今は増えた斑点だけを戻す
                            tried = pt.restore_new_marks(dentry, cur) if dentry is not None and dentry.size == cur.size else cur
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "blotch":
                            say(f"色の面の斑点を、周りの色で埋めて消しています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, mask = mend_coat_blotches(cur)
                            if mask is None:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                                changed = False
                            else:
                                dd = diff(cur, tried, mask)
                                changed = (dd["inside"] or 0) >= 10
                        elif op == "cover":
                            say(f"塗り残し（輪郭の内側で紙のままの所）を、周りの色で埋めています: " + "、".join(s.get("flaws", [])[:3]))
                            mask, _cshare = pt.coverage_mask(cur, (st.get("base") or {}).get("image"))   # 白い服は埋めない
                            if mask is None:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                                changed = False
                            else:
                                tried = pt.area_fill(cur, mask)
                                dd = diff(cur, tried, mask)
                                changed = (dd["inside"] or 0) >= 10
                        elif op == "fill_text":
                            say("頼んでいない文字を、囲んだ所の周りの背景で埋めています: " + "、".join(s.get("flaws", [])[:3]))
                            boxes = [b for b, _t in how.get("regions", [])]
                            mask = _box_mask(cur.size, [[b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3] for b in boxes]) if boxes else None
                            if mask is None:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                                changed = False
                            else:
                                tried = pt.erase_fill(cur, mask)
                                dd = diff(cur, tried, mask)
                                changed = (dd["inside"] or 0) >= 10
                                # 消した文字は清書のレイヤーにも線として残っている。線の見張り（line_guard）がこの所を
                                # 「線が消えた」と数えて直しを捨てないよう、消した所を覚えておく（清書のレイヤーは書き換えない）
                                st.setdefault("text_erased", []).append(mask)
                        elif op == "prominence":
                            say(f"主役（紙でない所）だけを少し暗くして、紙との差を付けています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.prominence_fix(cur)
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = _hit and (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "saturate":
                            say(f"主役の色の彩度を上げています: " + "、".join(s.get("flaws", [])[:3]))
                            tried, _hit = pt.saturate_subject(cur)
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = _hit and (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "posterize":
                            say(f"散らかった色を、近い色同士で寄せて減らしています: " + "、".join(s.get("flaws", [])[:3]))
                            # 寄せる目標は検品の境と同じにする（土台の色数と COLORS_MOST の大きい方）。
                            # 境より小さい目標で寄せると、土台が初めから持っている色まで減らそうとして絵の色を変える
                            tried = pt.posterize_base(cur, max(COLORS_MOST, coat_base()["colors"]))
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                        else:  # erase
                            if how.get("what") == "dust":
                                # ゴミは塊そのものだけを消す。枠の円で広げると、線の欠片が集まった所（顔など）が
                                # 紙の色の塊で覆われる（検証 45696035067 の仕上げ: 円の囲みが頭の 19% を覆った）
                                # 出どころの規則: ラフ（清書から後は線画）に最初からあった印は消さない
                                mask = pt.dust_mask(cur, base=dust_origin(i))
                                if mask is not None and (mask.getextrema()[1] == 0 or _share(mask) > GROW_MOST):
                                    mask = None
                            else:
                                mask = mend_mask(cur, how)
                            if mask is None:
                                s["status"] = "skipped"
                                queue_fix(i, item, s.get("flaws", []), {}, k, why="囲めない崩れです")
                            else:
                                import numpy as np
                                tried = pt.erase_fill(cur, mask)
                                dd = diff(cur, tried, mask)
                                # 小さなゴミは全体の差が小さいので、囲みの中の差で変わったかを見る
                                changed = (dd["inside"] or 0) >= 10
                        if tried_key is not None:
                            memo["tools_tried"].add(tried_key)
                        if tried is not None and dd is not None and tried is not cur:
                            tried, kept_lines = keep_guarded_lines(i, cur, tried)
                            if kept_lines and tried.tobytes() == cur.tobytes():
                                # 線の見張りが前に捨てた所の線を残すと、この直しで変わる所が無くなった（同じ崩れを作る直しだった）
                                tried = cur
                                changed = False
                        if tried is not None and dd is not None and tried is not cur:
                            # 門: 模型を使わない直し（回す・太らせる・消す・埋める・光を置く）も、前より汚くなるなら採らない
                            gated = admit(cur, tried, f"「{item}」の直し（{mend_name}）")
                            if gated is cur:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                                changed = False
                                s["rejected"] = True
                            elif op in ("region_reference", "flip_face", "mirror") and mask is not None:
                                # 囲みの中だけを別の絵の画素へ替える直しは、囲みの縁で線が切れることがある
                                got = joined(cur, tried, mask, f"「{item}」の直し（{mend_name}）")
                                tried = cur if got is None else got["image"].convert(cur.mode)
                                dd = diff(cur, tried, mask)
                                if got is None:
                                    changed = False
                                    s["rejected"] = True
                        if tried is not None and dd is not None:
                            s.update({"strength": 1.0, "diff": dd["mean"], "outside": dd.get("outside"), "inside": dd.get("inside"),
                                      "words": [], "changed": changed})
                            mrow = {"phase": names[i], "mend": mend_name, "item": item,
                                    "strength": 1.0, "found": list(s.get("flaws", [])), "diff": dd["mean"], "outside": dd.get("outside"),
                                    "inside": dd.get("inside"), "words": [], "readable": True, "image": None, "changed": changed,
                                    "visit": visits[i]}
                            row["mends"].append(mrow)
                            if changed:
                                fixes += 1
                                moved.add(tkey(i, item))
                                mend_before.setdefault((i, item), (measure(i), dict(st)))   # 責任の判定用: 直す前の絵と検品結果
                                if how.get("ref") != "base":   # 元の絵の色で塗り重ねた所は、守る直しではない
                                    note_mend(cur, tried, op)
                                else:
                                    from atelier.ai import base_paint
                                    settle_crushed(base_paint.touched(cur, tried))
                                st["image"] = tried   # 門を通した絵（上の admit）
                                if op == "rotate":
                                    st["horizon_rotation"] = st.get("horizon_rotation", 0.0) + angle
                                if i == 2:
                                    st["atari_mended"] = True   # アタリの構図が土台から離れた（手・足の指は、アタリそのもので測る）
                                    remember_removed(item, mask)
                                s["image"] = mrow["image"] = save_img(kept_of(i, tried), i, f"{names[i]}-直し", publish=False)
                                s["status"] = "done"
                            else:
                                say(f"直しで絵がほとんど変わらなかったので（差 {dd['mean']}）、試した数に入れず、次の手で直し直します")
                                s["status"] = "unchanged"
                                next_hand(i, item, s, how, k, pure=True)
                    else:
                        k = int(s.get("k", 0))
                        # 直しの種は別の名前に置く。draw の引数 seed に代入すると、利用者が選んだ構図からの描き直しの種が
                        # この直しの種から数えてしまい、同じ頼みと種で同じ絵に戻らなかった
                        mseed = st["seed"] + 509 * (k + 1) + 31 * SEED_NO.get(names[i], i) + 7 * len(row["mends"])
                        full = False
                        attempted = False
                        has_region = how.get("mask") in ("boxes", "regions", "pen")
                        if i == 2 and item in COMPOSITION_ITEMS and can_refine and not has_region:
                            # 描くべき場所が分からない構図の崩れだけ、アタリ全体で物の配置を直す。
                            # 検品で枠が分かるときや利用者が囲んだときは、枠の中だけを直す。
                            strength = MEND[min(k, len(MEND) - 1)]
                            words = phase_prompt(i)
                            missing = how.get("missing") or []
                            if missing:
                                # 描かれていない物は言葉の頭に置く。後ろに足すだけでは埋もれて、模型は同じ物を描かない。
                                # 頭の言葉ほど拡散で重みが大きい
                                words = f"{', '.join(str(x) for x in missing)}, {words}"
                            say(f"アタリ全体を描き直しています（強さ {strength}）: " + "、".join(s.get("flaws", [])[:3]))
                            tell(words)
                            raw = painter.refine(words, mseed, cur, strength=strength, on_step=on_step)
                            # 下描きの描き重ねと同じ守りを掛ける。守りが無いと、直しのたびに霞んで色が薄くなり、
                            # 汚れが広がって良いアタリが壊れる（検証 45696035067: アタリの直しのあとで対比 35.9 → 12.8）
                            kept = keep_tone(raw, cur, "構図の直し")
                            # 発生源の見張り: 全体の描き直しで新しく出た小さい塊だけを、
                            # 直す前の絵に戻す。本題の直しは残す（ゴミ監査の直し）。
                            # ただし斑点を戻すと直し自体が消えてしまう場合は、生の描き直しを
                            # そのまま門と責任判定に渡す
                            cleaned, nrev = pt.revert_new_specks(cur, kept)
                            if nrev and (diff(cur, cleaned)["mean"] or 0) >= DIFF_MIN:
                                kept = cleaned
                                say(f"描き直しで新しく出た小さい塊（{nrev} 個）だけを、直す前の絵に戻しました")
                            tried = admit(cur, kept, "構図の直し")
                            if tried is cur:
                                s["rejected"] = True
                            dd = diff(cur, tried)
                            full = True
                            attempted = True
                        elif how.get("on") == "base":
                            # アタリで試して採らなかった囲みと強さの組はやり直さない（queue_fix が、試していない強さのある囲みだけを渡す）
                            left_of = {v: [(b, t) for b, t in how["regions"] if v not in tried_strengths(cur.size, b, "hand")] for v in FIXES}
                            at = min(k, len(FIXES) - 1)
                            strength = next((v for v in (*FIXES[at:], *FIXES[:at]) if left_of[v]), FIXES[at])
                            how = {**how, "regions": left_of[strength] or how["regions"]}
                            words = fix_words(how["regions"])
                            say(f"線画の元の絵の手を、囲みの中だけ裏で描き直しています（強さ {strength}）: " + "、".join(s.get("flaws", [])[:3]))
                            tell(words)
                            line, m = mend_hand_on_base(i, item, [b for b, _t in how["regions"]], words, mseed, strength,
                                                        tell_steps(f"線画の元の絵の手 {len(how['regions'])} か所、強さ {strength}"))
                            tried = cur if line is None else line
                            dd = diff(cur, tried, m)
                            if line is None:
                                s["rejected"] = True
                            else:
                                dd["inside"] = max(dd["inside"] or 0, DIFF_MIN)   # 線がほとんど同じでも、土台が変わったので測り直す
                            attempted = True
                        else:
                            mask = mend_mask(cur, how) if cur is not None else None
                            if mask is None:
                                s["status"] = "skipped"
                                queue_fix(i, item, s.get("flaws", []), {}, s.get("k", 0), why="囲めない崩れです")
                            else:
                                if how.get("mask") == "pen":
                                    strength, m = MEND[0], mask
                                else:
                                    strength = (FIXES[min(k, len(FIXES) - 1)] if how.get("mask") == "regions"
                                                else (REPAINT if k == 0 else MEND[min(k, len(MEND) - 1)]) if how.get("mask") == "wear"
                                                else (SHINE if k == 0 else MEND[min(k, len(MEND) - 1)]) if how.get("mask") == "eyes"
                                                else MEND[min(k, len(MEND) - 1)])
                                    m = _grow(mask, GROW * k)
                                    r = GROW * k
                                    while r > 0 and _share(m) > max(_share(mask), GROW_MOST):   # 広げすぎて絵全体の描き直しにならないようにする
                                        r //= 2
                                        m = _grow(mask, r)
                                words = emphasize(phase_prompt(i), how["missing"]) if how.get("mask") == "wear" and how.get("missing") else phase_prompt(i)
                                # 消してから描くのが順番（利用者の規則、2026-11-27）。形を変える直しを
                                # 古い形の上に描くと、古い線が薄く残って二重になり、検品に残り続ける。
                                # 前は手・足・顔（regions）だけが消してから描いていて、アタリの骨組み・
                                # 位置ずれ・頼んだ物などは上に描いていた。目（光を足す）・影の側（調子）・
                                # 赤ペン（利用者の印）だけは、元の絵を土台に描き重ねる
                                clean = how.get("mask") not in ("eyes", "shadow_side", "pen")
                                if how.get("mask") == "regions":
                                    # 手・足・顔の形の崩れ：囲みの中を消してから描き直す。
                                    # 囲みの中に渡すのは、その囲みの直す内容の言葉だけ。
                                    # 依頼の文（場面の説明）は渡さない。囲みの外の絵が場面を教える。
                                    # 線の工程では線の言葉だけを足して、線画の調子を保つ。
                                    # 顔だけは、工程の言葉（頼みの訳を含む）のまま描く（fix_words）
                                    fw = fix_words(how.get("regions"))
                                    if fw and any(t != "face" for _b, t in how["regions"]):
                                        words = f"{fw}, {line_words(i)}" if i <= LATE_FROM or names[i] == "清書" else fw
                                # 考える役（atelier/ai/thinker.py）: 思考の模型が、この囲みを直す AI の補完の指示を決める。
                                # 利用者の指示（頼みの言葉）が主で、補完はこの囲みの描き直しにだけ足す。頼みの言葉と記録の words には混ぜない
                                # 強さは上で決めた段（MEND・REPAINT・SHINE）のまま少しずつ上げる。思考の模型の強さ（0.2〜0.85）で
                                # 置き換えると、1 回目から 0.85 で囲みの中を大きく描き替え、段が進んでも少しずつ上がらなくなる。
                                # 思考の模型の役目は直しの言葉だけなので、答えた強さは記録（complement）にだけ残す
                                hint = None
                                if how.get("mask") != "pen":
                                    hint = how.get("hint") or thinker.complement(
                                        st["prompt"], names[i], item, s.get("flaws", []), how.get("missing") or [],
                                        how.get("regions") or [], st.get("negative") or (), model=think_model, say=say)
                                    how["hint"] = hint
                                sent = thinker.merge(words, hint["words"]) if hint and hint.get("words") else words
                                say(f"崩れた所の囲みの中だけを直しています（強さ {strength}）: " + "、".join(s.get("flaws", [])[:3]))
                                tell(words)
                                if sent != words:
                                    say(f"{COMPLEMENT_NOTE}{hint['words']}")
                                # 直しはどの工程でも、絵を広げて設定のステップ数で描く（前は線の段階だけ、時間を理由に
                                # 広げず、ステップ数も減らしていた）。途中の絵も出す（on_step）。出さないと、直しの間ずっと筆が止まって見える
                                if how.get("mask") == "regions" and i >= LATE_FROM:
                                    note_part_try(cur.size, how["regions"])
                                tried = redraw_joined(sent, mseed, cur, m, strength, tell_steps(f"「{names[i]}」の{item}の囲みの中、強さ {strength}"),
                                                      f"「{item}」の描き直し", clean=clean, target=mend_target_of(cur, how, m),
                                                      tone=(lambda out: keep_tone(out, cur, "服・髪・持ち物", m)) if how.get("mask") == "wear" else None)
                                if tried is None:   # つながらない直しは絵に入れない。確かめ直しが、囲みと強さを替えた次の手を差し込む
                                    tried, clean = cur, False
                                    s["rejected"] = True
                                elif names[i] == "線画" and how.get("mask") in ("boxes", "regions") and pt.line_like(cur):
                                    tried = pen_over(cur, tried)
                                if clean and how.get("mask") not in ("boxes", "regions"):
                                    # 後始末の検品: 消して描き直した直しで、消した物の欠片が
                                    # 自動で作った囲みの縁の外に残っていたら、その直しの中で消す。
                                    # 検品で場所が決まった直しは、囲みの外の線と塗りに触れない。
                                    left = pt.edge_leftovers(cur, tried, m)
                                    if left is not None:
                                        say("消した物の欠片が囲みの縁に残っていたので、後始末で消します")
                                        tried = pt.erase_fill(tried, left)
                                dd = diff(cur, tried, m)
                                # 塗りつぶしの見張り: 囲みの中に線や質感があったのに、描き直しで
                                # 平らになっていたら、それは直しではなく塗りつぶして誤魔化した物。
                                # 採用せず元の絵のままにする（形を無くして、判定だけ良く見せない）
                                tex_b = pt.local_texture(cur, m)
                                if tex_b >= 10 and pt.local_texture(tried, m) < tex_b * FLAT_KEEP:
                                    say(f"「{item}」の描き直しが囲みの中を塗りつぶしたので、採用しません（形を無くして良く見せる直しはしません）")
                                    tried = cur
                                    dd = diff(cur, tried, m)
                                    s["rejected"] = True
                                # 斑点の見張り: 描き直しで新しい暗い塊やブツブツが増えていたら採用しない。
                                # 今までこの見張りはディテールの描き重ね（detail_pass）の中だけにあり、
                                # 下塗りの色の直し・影・目の直しなどは斑点を散らかしても採用されていた
                                # 数えるのは孤立した斑点だけ（pd.spots_added）。前の絵に無かった暗い塊を数えると、描き直した指や目の
                                # 線の切れ端まで斑点になり、正しく直った手と顔も全部捨てた。線の絵は、下の門（1 枚ずつ測る物差し）だけで見る
                                colored = not pt.line_like(cur)
                                if colored and pd.spots_added(cur, tried) > SPECKS_MOST:
                                    say(f"「{item}」の描き直しで孤立した斑点が増えたので、採用しません")
                                    tried = cur
                                    dd = diff(cur, tried, m)
                                    s["rejected"] = True
                                elif names[i] == "仕上げ" and how.get("mask") != "pen":
                                    tried = pd.without_new_spots(cur, tried)
                                    dd = diff(cur, tried, m)
                                if tried is not cur and how.get("mask") != "pen":
                                    # 門: 囲みの描き直しも、前より汚くなるなら採らない（赤ペンは利用者が囲んだ指示なので、そのまま採る）
                                    gated = admit(cur, tried, f"「{item}」の直し")
                                    if gated is cur:
                                        tried = cur
                                        dd = diff(cur, tried, m)
                                        s["rejected"] = True
                                attempted = True
                        if attempted:
                            # 変わったかの判定は、囲みのある直しは囲みの中の差（inside）で見る。
                            # 全体の平均（mean）で見ると、小さい囲みの中が大きく変わっても
                            # 「変わらなかった」扱いになり、囲みを広げて描き直す世代が無駄に
                            # 差し込まれる（検証 #44 の手・足の枠直し）。消す系の直しと同じ物差し。
                            # 絵全体の描き直し（full）は囲みが無いので全体の平均のまま
                            changed = ((dd["mean"] if full else dd["inside"]) or 0) >= DIFF_MIN
                            s.update({"strength": strength, "diff": dd["mean"], "outside": dd["outside"], "inside": dd["inside"],
                                      "words": [words], "changed": changed,
                                      **({"complement": how["hint"]} if how.get("hint") else {})})
                            mrow = {"phase": names[i], "mend": "赤ペン" if how.get("mask") == "pen" else k + 1, "item": item,
                                    "strength": strength, "found": list(s.get("flaws", [])), "diff": dd["mean"], "outside": dd["outside"],
                                    "inside": dd["inside"], "words": [words], "readable": True, "image": None, "changed": s["changed"],
                                    "visit": visits[i], **({"pen": True} if how.get("mask") == "pen" else {}),
                                    **({"complement": how["hint"]} if how.get("hint") else {}),
                                    **({"full": True} if full else {})}
                            row["mends"].append(mrow)
                            if s["changed"]:
                                fixes += 1
                                moved.add(tkey(i, item))
                                mend_before.setdefault((i, item), (measure(i), dict(st)))   # 責任の判定用: 直す前の絵と検品結果
                                note_mend(cur, tried)
                                st["image"] = tried   # 門を通した絵（上の admit。赤ペンの直しは利用者の指示なので門の外）
                                if i == 2:
                                    st["atari_mended"] = True   # アタリの構図が土台から離れた（手・足の指は、アタリそのもので測る）
                                    if not full:
                                        remember_removed(item, m)
                                s["image"] = mrow["image"] = save_img(kept_of(i, tried), i, f"{names[i]}-{'赤ペンの' if how.get('mask') == 'pen' else ''}直し", publish=False)
                                s["status"] = "done"
                            else:
                                # 絵がほとんど変わらなかった直しは工程として数えず、囲みを広げ、強さを上げて直し直す（同じ入力を繰り返さない）
                                say(f"直しで絵がほとんど変わらなかったので（差 {dd['mean']}）、試した数に入れず、囲みを広げ、強さと種を替えて直し直します")
                                s["status"] = "unchanged"
                                # 見張りに採用されなかった直しは、同じ手（囲みを広げ・強さを上げた描き直し）を
                                # 繰り返さない。確かめ直しが次の手（mends_for の次の段）を差し込む。
                                # 同じ手を繰り返すと、確実に効く手（塗り残しを埋める等）に永遠に届かない
                                if how.get("mask") != "pen":
                                    next_hand(i, item, s, how, k, pure=False)
                elif kind == "ask" and s.get("terminal_review"):
                    ask_record = dict(s["terminal_review"])
                    ans = ask(i, names[i], ask_record["left"], ask_record["choices"]) if ask is not None else None
                    if prefer_quality and isinstance(ans,(tuple,list)) and len(ans)>1 and ans[0]==REDPEN:
                        current=st.get("image")
                        marked=mend_mask(current,{"mask":"pen","pen":str(ans[1])}) if current is not None else None
                        corrected, name, area = pen_mend(current, marked, i, ask_record.get("left", ()))
                        if name:
                            st["image"] = corrected if name == "囲んだ所の描き直し" else admit(current, corrected, "最終検品・赤ペンの範囲内の直し")
                        if name and st["image"] is not current:
                            note_pen(current, st["image"], pen_area(current, st["image"], area), i, name)
                        if not name or st["image"] is current:
                            say(PEN_LEFT)
                            asked=ask_record
                            break
                        st["final_local_only"]=True
                        fixes+=1
                        s["image"] = row["image"] = save_img(st["image"], i, f"{names[i]}-赤ペンの直し")
                        say(f"赤ペンで囲った中の「{name}」だけを直しました。完成できるか検品し直します")
                        s["status"]="done"
                        plan.advance()
                        continue
                    if ans == RETRY_FINAL and ask_record.get("retry_from") in names \
                            and names.index(ask_record["retry_from"]) in entry:
                        target = names.index(ask_record["retry_from"])
                        snapshot = entry[target]
                        retries = st.get("final_retries", 0) + 1
                        # Reuse the accepted input and never restart generation.
                        # Keep newer prompt edits and the number of manual retries.
                        carried = {k: st[k] for k in ("prompt", "pro_foundation", "added_during_pro") if k in st}
                        st.clear()
                        st.update(snapshot)
                        st.update(carried, final_retries=retries)
                        # 利用者が頼んだやり直しは、初めから数え直す。前は保留の前の「進まなかった」の数えが残り、1 回で諦めた。
                        # 一番良かった絵（round_best）は残し、やり直しで悪くなったときに返せるようにする
                        round_low.clear()
                        round_seen.clear()
                        memo.pop("recovery_low", None)
                        st["layers"] = dict(snapshot["layers"])
                        stage = names[target]
                        if stage in RECOVERY_METHODS:
                            st["phase_recovery"] = {**st.get("phase_recovery", {}), stage: retries}
                        close_rows(target)
                        visits[target] += 1
                        backs += 1
                        s["status"] = "done"
                        old = plan.need()
                        plan.restart(target, draws, items_by_phase, extra_by_phase)
                        grew(old)
                        say(f"最終検品に通らなかったため「{stage}」からやり直します")
                        plan.advance()
                        continue
                    if ans == GO_ON:
                        # Save only as incomplete, not as a successful drawing
                        # even if a check returns a different result this time.
                        st["final_review_dismissed"] = True
                        passed_over += ask_record["left"]
                        s["status"] = "done"
                        plan.advance()
                        continue
                    asked = ask_record
                    break
                elif kind == "ask":
                    why = s.get("why", "")
                    flaws = list(s.get("flaws", []))
                    choices = ["赤ペンで囲んで直す", "言葉を足して直す", "構図から描き直す", "このまま進む"]
                    reason = f"「{names[i]}」で崩れが残りました（{why}）: " + "、".join(flaws[:4])
                    if ask is not None:
                        say(reason + "。直し方を選んでください: " + "、".join(choices))
                    ans = ask(i, names[i], flaws, choices) if ask is not None else None
                    akind = ans[0] if isinstance(ans, (tuple, list)) else ans
                    s["answer"] = akind
                    if akind == RESTART:
                        say("構図から描き直します（利用者が選びました）")
                        s["status"] = "done"
                        backs += 1
                        row["closed"] = True
                        close_rows(1)
                        first = 3 if st.get("ink_first") else 1
                        st.clear()
                        st.update(entry[first])
                        st["seed"] = st.get("seed", seed) + 7919 * (visits[first] + 1)
                        visits[first] += 1
                        tries.clear()
                        old = plan.need()
                        plan.restart(first, draws, items_by_phase, extra_by_phase)
                        grew(old)
                    elif akind == WORDS and isinstance(ans, (tuple, list)) and len(ans) > 1 and str(ans[1]).strip():
                        add = str(ans[1]).strip()
                        st["prompt"] = f"{st['prompt']}, {add}"
                        if prefer_quality:
                            st["added_during_pro"] = [*st.get("added_during_pro", []), add]
                        say(f"言葉を足しました: {add}")
                        s["status"] = "done"
                        tries[tkey(i, item)] = 0
                        old = plan.need()
                        plan.insert([step("recheck", i, item)])   # 足した言葉で測り直し、残れば直す工程を差し込む
                        grew(old)
                    elif akind == REDPEN and isinstance(ans, (tuple, list)) and len(ans) > 1:
                        s["status"] = "done"
                        say("赤ペンで囲んだ所の中だけを直します（利用者が選びました）")
                        old = plan.need()
                        plan.insert([step("mend", i, item, flaws=flaws, k=0, how={"mask": "pen", "pen": str(ans[1])}),
                                     step("recheck", i, item)])
                        tries[tkey(i, item)] = 0
                        grew(old)
                    elif akind == GO_ON:
                        s["status"] = "done"
                        passed_over += [f"{names[i]}: {x}" for x in flaws]
                        phase_left.setdefault(str(i), {})[item] = []
                        tries.pop(tkey(i, item), None)
                    else:
                        asked = {"phase": names[i], "index": i, "item": item, "left": flaws, "why": why, "choices": choices,
                                 "step": plan.number()[0]}
                        s["status"] = "asked"
                        if pause_key:   # 窓のボタンで選んだ答えを持って、この聞く工程から続けられるように残す
                            s["status"] = "todo"
                            entry_step = dict(st)
                            keep_pause(f"「{names[i]}」で崩れが残ったため保留", {"asked": asked})
                            asked["key"] = pause_key
                        break
            except Exception as e:   # noqa: BLE001  止めて捨てずに、この工程に入ったときの計画と土台を残す
                if not pause_key or (isinstance(e, (Stopped, pausekeep.Paused)) and not isinstance(e, StopAndKeep)):
                    raise
                if isinstance(e, pausekeep.PhaseInstallFailed):
                    s["status"] = "todo"
                    # In line-first Pro the foundation is accepted inside the
                    # first ink item. Keep only that reference, not the layer
                    # whose display failed or any later artwork.
                    for key in ("pro_foundation", "base"):
                        if not entry_step.get(key) and st.get(key) is not None:
                            entry_step[key] = st[key]
                st.clear()
                st.update(entry_step)
                keep_pause(f"「{label}」で一時停止", {"mend_before": step_mend_before, "moved": step_moved, "counts": step_counts})
                progress("paused")
                raise pausekeep.Paused(f"「{label}」で一時停止しました（{type(e).__name__}: {e}）。"
                                       "途中まで保存したので、「再開」でこの工程から続けます", pause_key) from e
            s["seconds"] = round(time.time() - t0, 2)
            row["seconds"] = round(row["seconds"] + s["seconds"], 2)
            row["steps"].append(plan.number()[0])
            for t in tones:
                t.setdefault("phase", names[i])
            nxt = plan.next_phase()
            if s["status"] in ("done", "listed", "skipped", "unchanged") and nxt != i and not row.get("closed"):
                exit_phase(i, row, s, label)   # 描き直しを頼まれたら、計画は今の位置のあとに積み直してある
            plan.advance()
    except Stopped as e:
        if isinstance(e, StopAndKeep) and pause_key:
            # 工程と工程の間、または最後の検品（again）の途中。今の絵がそのまま、次の工程の入り口の絵
            entry_step = dict(st)
            if round_open[0] is not None:
                round_seen.discard(round_open[0])
                round_low.pop()   # 直しの工程を足す前なので、続きで「前の回から軽くならなかった」に数えない
            keep_pause("工程の区切りで一時停止", {"between": True})
            progress("paused", left_now)
            raise pausekeep.Paused("工程の区切りで一時停止しました。途中まで保存したので、「再開」で続けます", pause_key) from e
        progress("stopped", left_now)
        (keep / "phases.json").write_text(json.dumps({"history": history, "plan": plan.rows(), "left": left_now, "stopped": True,
                                                      "total": total, "need": plan.need(), "backs": backs, "fixes": fixes}, ensure_ascii=False, indent=1, default=str),
                                          encoding="utf-8")
        raise
    await_brush()
    rows = [final[k] for k in range(n) if final.get(k) is not None]
    v = judged.pop("v", None) if judged.get("image") is st.get("image") else None
    v = v or judge()
    final_check, base_rec, base_sev, final_sev = v["final_check"], v["base_rec"], v["base_sev"], v["final_sev"]
    comparison_unreadable, unresolved, complete = v["comparison_unreadable"], v["unresolved"], v["complete"]
    if needs_review(v):
        # 土台と比べられなかっただけの回も、絵と工程を残して最後の検品から続けられるようにする（#408）。
        # 前はこの分岐に入らず、再開の鍵を消して未完成の絵だけが残り、同じ作業を続けられなかった
        # A failure discovered with no planned steps left needs a live review
        # step. Saving Plan.done() directly would make resume call label(None).
        retry_name = "清書" if final_check["flaws"] and "清書" in names else names[-1]
        choices = ["赤ペンで囲んで直す", "作業を保留"]
        asked = {"phase": names[-1], "index": n - 1, "item": "最終検品",
                 "left": list(unresolved), "why": "最後の検品で崩れが残っています",
                 "choices": choices, "retry_from": retry_name,
                 "terminal_review": True, "key": pause_key}
        plan.insert([step("ask", n - 1, "最終検品", terminal_review=asked)], at=plan.pos)
        # 聞く工程も 1 つの工程として、入ったその時に見出しと数を知らせる。前は N だけを足し、欄は前の工程の番号と名前のままだった
        j, nn = plan.number()
        said_no[0] = j
        say(f"工程 {j}/{nn}「{plan.label(plan.current())}」: {asked['why']}")
        tell_count()   # 聞く工程を足した分も N に入れる
        asked["step"] = plan.number()[0]
        entry_step = dict(st)
        keep_pause("最終検品で崩れが残ったため保留", {"asked": asked})
    if (complete or (not asked and pause_key)) and not keep_record:
        pausekeep.clear(pause_key)
    progress("done" if complete else "asked", unresolved)
    out = {"phases": rows, "history": history, "plan": plan.rows(), "left": unresolved, "checked": not comparison_unreadable, "complete": complete,
           "asked": asked, "backs": backs, "total": total, "need": plan.need(), "fixes": fixes,
           "remaining": [f for fl in remaining.values() for f in fl],
           "base": {"severity": base_sev, "flaws": list(base_rec.get("flaws", [])), "kind": base_rec.get("kind")},
           "brush_waits": brush_waits, "final_severity": final_sev, "final_check": final_check, "gate": gate_log,
           "checklist": checklist_log[-1]["rows"] if checklist_log else [], "checklists": checklist_log,
           # 利用者の指示（頼みの言葉）と AI の補完の指示を、別の欄として並べて残す
           "request_words": st["prompt"] if prefer_quality else prompt, "complements": [dict(m["complement"], phase=m["phase"], item=m["item"])
                                                    for r in history for m in (r.get("mends") or []) if (m.get("complement") or {}).get("words")]}
    (keep / "phases.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return {"image": st["image"], **out, "blocked": None, "unresolved": unresolved}
