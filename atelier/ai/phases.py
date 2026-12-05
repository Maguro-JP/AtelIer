"""人の描き方の工程に分けて描く（Pro モード）。工程の調べは docs/knowledge/drawing-phases.md。

人は 1 回で描き上げない。目的を決め、構図を線のラフ画で 1 枚直接描いて決め、アタリで構図を調整しつつ
体の形・顔と手と足・服と髪と持ち物の下描きを済ませ、線を清書し、初めて色を下塗りし、光源を決めて影を 2 段に置き、
光と艶を足し、最後に縮めて見る・反転して見るで崩れを探す。工程ごとに見る物が決まっていて、崩れを見つけたら、
その崩れが決まった工程まで戻って直す。次の工程は、前の工程で決めた物を土台にして壊さずに足す。線画は色を塗る前の工程で、色のついた絵に上から線を引かない。

設計の決まり（工程の管理の設計は docs/knowledge/drawing-phases.md の「工程の管理の設計」）:
- 10 の工程（PHASES）は人の描き方の段。段の中を、描く工程・確かめる工程（項目ごと、atelier/ai/phase_items.py）・
  直す工程（崩れ 1 つにつき 1 つ）・確かめ直す工程（直した項目だけ）・聞く工程に分け、計画（atelier/ai/phase_plan.py）の表に並べる。
  確かめる工程が崩れを見つけたら、直す工程と確かめ直す工程を表に差し込む。表示・一時停止・聞く所・記録は全部この表から出す
- 描く工程は測らない・直さない。測るのは確かめる工程、直すのは直す工程だけ（前は 1 つの工程の中で描く・測る・直すを全部していた）
- 描くのは 1 回（d_thumbs の頭の 1 枚）。模型に白紙から描かせる（painter.paint を base なしで呼ぶ）のは、その 1 枚と、利用者が選んだ
  描き直し（確かめの「この工程を描き直す」「言葉を足して描き直す」、聞く工程の「構図から描き直す」）だけ。種を替えて土台から描き直して
  崩れを直すと、くじの引き直しになり、直したい所と一緒に頼んだ物や手の形まで別の絵に変わって、ラフ画とアタリの間を行き来して終わらなかった
- 崩れの持ち主の工程は 1 つ。ラフ画は描いて測るだけで直さない。形・構図・数の崩れ（phase_items.SHAPE_ITEMS）は全部アタリで、
  土台（色の絵）の囲みの中の直しと、土台を動かす変形（atelier/ai/phase_moves.py）で直す。直すたびに、変えた所の周りのラフを土台から抜き直し、
  ガイドを作り直す（set_state。線と色の形がそろうので、下塗りは直した形の上に色を塗る）。線画から後は形を直さず、見張るだけ
  （形・数の崩れや線画の線の消えを新しく出した工程は、崩した所だけを戻す。shape_guard、line_guard）
- アタリで手が尽きて直らない形・数の崩れは、色まで塗らずにアタリで止め、残った崩れと場所を出して利用者に聞く（聞く工程。止める・進める・
  言葉を足す・赤ペンで直す）。「描けませんでした」では終えない
- 土台（2026-11-26 の方針）: 頼みの言葉そのままで描いた一発の絵（生成 AI の一発は、人間で言う 80 点のラフ画）。
  工程の仕事は、その 80 点を 100 点へ磨き上げること。土台は検品一式（頼んだ物・手足顔・体・ゴミ）で測って初めの崩れの重さを基準として持ち、
  最後の絵の重さが土台より小さくなければ完成にしない。土台の絵は画面に出さず、工程の絵として保存もしない
  （見せるのは、白い紙から段階の絵が筆で描き上がる今の流れだけ。土台をいきなり完成品として見せることはしない）
- 色の工程は、線の段階の絵を土台として確かめてから始める。下塗りの直前に線画のゴミを測り、残っていれば塊そのものだけを消してから色を塗る
  （汚れた土台の上に下塗りを始めると、汚れが色に焼き付く）
- 直しは鉛筆と消しゴムと同じ。今の絵をそのまま土台に、崩れの場所（検品の枠、部位分け、人物の形）だけを囲み、その中だけを描き直す
  （redraw。外は Image.composite で 1 画素も変えない）。囲めない崩れは聞く工程にする。勝手に構図へ戻らない
- 直しの回数に上限は置かない（止めるのは利用者だけ）。1 回の直しは 1 つの出口（apply_hand）を通り、「進んだ・進まなかった・空振り」の
  どれか 1 つだけを数える。進んだかは項目ごとの「範囲までの距離」（phase_items.distance）で比べる。崩れの種類ごとに有限の手の表
  （phase_items.HANDS）があり、1 つの手は進んでいる間は続けて掛け、進まなかったら次の手へ移る。前に進んでから表の手を全部試しても
  進まなければ、進みが止まったとする。距離は 0 より下がらず、進むたびに細かさ以上下がるので、回数の上限が無くても直しは必ず終わる
- 模型に渡す言葉は、どの工程でも頼みを訳した言葉だけ（書き換えない・頭に足さない）。線の工程にも画材の言葉（鉛筆・ペン・Gペン・水彩）や
  背景の言葉（white background）を足さない。鉛筆・ペン・Gペンの見た目は画素の処理（rough_from、ink_levels、clean_lines の強弱）で作る。
  囲みの直しには頼みの言葉をそのまま渡し、思考の模型の補完を後ろに足す（直す内容の言葉だけを渡して頼みを外すと、頼んだポーズや持ち物が囲みの中で届かない）。
  渡した言葉は「模型に渡す言葉:」の知らせにし、進み具合の欄の詳細にだけ置く
- 工程の始めには必ず「工程 i/N「名前」」の知らせを出す（i と N は計画の中の見せる工程の番号と数）。計画が伸びたら「要る工程 a→b」を出す
- 前の工程の絵に描き重ねたら、前の絵の色と明るさに合わせる（phase_tools.guard）
- 描く処理・清書・直し・後処理の出力は、全部 1 つの門（draw の中の admit。物差しは atelier/ai/phase_dirt.py）を通してから次へ渡す。
  前の絵より汚れ（斑点、縁のギザギザ、二重の輪郭、色むら、線の太り）が増えた出力は採らず、前の絵のまま進む。止めない・聞かない。
  絵を次へ渡す所（st["image"] への代入）を足すときは、門を通した絵を渡す（tests/test_phase_dirt.py が見る）
- 確かめ（confirm）を渡すと、10 の工程の 1 つが終わるたびに呼び、「進める」「この工程を描き直す」「言葉を足して描き直す」を受ける
- 止める旗が立ったら、工程の区切りで止まる
- 見つけた崩れは黙って捨てない。工程の項目（covers）に無い崩れは「この工程では直さない（〜で直す・確かめる）」として知らせと記録（deferred）に出し、
  読めなかった検品は項目ごとの訳（unread）で記録する。仕上げで見つけた物は残った崩れにする（deferred_of）
- 直しの数え（hands）は工程と項目の組ごと。工程に入ったとき・利用者が描き直しを選んだときに新しくなり、工程をまたいで持ち越さない
"""
from __future__ import annotations

import gc
import json
import math
import re
import sys
import time
from pathlib import Path

# 工程の名前、決める物、見る物、判定の数字
HIDDEN = ("目的",)   # 描かない工程。利用者に見せる番号と名前から外す（atelier/ui/phase_display.py と同じ）
NO_PREVIEW = ("目的",)   # 絵をキャンバスに出さない工程（描いている途中の絵も、描けた工程の絵も出さない）。描けた工程の絵は SHOW_FROM から出す
SHOW_FROM = "ラフ画"   # 最初に見える絵はラフ画。描けたら窓が工程ごとのレイヤー（ラフ画・アタリ・線画・塗り）に筆で描き込んで見せる。
# 描けたアタリの線も「アタリ」のレイヤーに描いて見せる（利用者の決まり、2026-12-05。ラフ画を描いたらアタリは新規レイヤーに描く）。
# 土台（色の付いた一発の絵）、模型の拡散の途中の絵、色分けのガイド（アタリの display）、骨組みを重ねた確かめの絵は、
# show_phase には渡さない。どの工程の絵も保存し、描き終えたら隠したレイヤーに置く（atelier/app/window/ai_results.py の _put_phases）
LAYER_OF = {"ラフ画": "ラフ画", "アタリ": "アタリ", "線画": "線画", "線の仕上げ": "線画"}   # 工程 → 窓が描くレイヤー。ほか（下塗り〜仕上げ）は「塗り」


def layer_of(phase: str) -> str:
    """工程の絵を、窓のどのレイヤー（ラフ画・アタリ・線画・塗り）に描くか（atelier/paint/pro_layers.py が読む）"""
    return LAYER_OF.get(phase_name(phase), "塗り")
OLD_NAMES = {"サムネイル": "ラフ画"}   # 前の名前 → 今の名前。前の版が残した記録（途中保存、絵の横の工程の記録）を読むときに通す
DETAIL_WORDS = "detailed texture, fine details, intricate details, delicate details"   # 前にディテールで頼みの訳に足していた質感の言葉。
# 頼んでいない言葉で描き重ねると斑点を撒いたので、今は模型に渡さない（ディテールは頼みの言葉だけで描き足す。detail_pass）。
# 名前は、渡っていないことを確かめる試験（tests/test_phases.py の test_detail_phase_does_not_paint_over_the_picture）が使う
MEDIUM_WORDS = (("gpen", ("gペン", "g-pen", "g pen", "gpen")),
                ("pencil", ("鉛筆", "色鉛筆", "pencil")),
                ("watercolor", ("水彩", "watercolor")),
                ("pen", ("ペン", "pen")))   # 頼みの言葉の中の画材の指定。Gペンは「ペン」を含むので先に見る
# 線画で終わる頼みの言葉。線画で終えるのは線画を頼んだときだけ（利用者の規則）。白黒・モノクロ（monochrome、greyscale）は
# 色の決め方で、灰色の陰影まで描く頼みなので入れない（入れていた間は、白黒の頼みとプリセット「モノクロ」が陰影の無い線画で終わった）
LINE_ART_WORDS = ("線画", "線だけ", "line art", "lineart")


def wants_line_art(prompt) -> bool:
    """線画で終わる頼みか。線画・清書はスタートラインで、指定が無いのに線画で終わることは
    しない。指定があれば、色の工程の代わりに線の質を上げて線画で完成にする（利用者の規則）。
    作風（画風）のタグは頼みではないので、作風を足す前の頼みで決める（draw の line_art、engine の _draw_phases）"""
    p = (prompt or "").lower()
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


def request_medium(prompt):
    """頼みの言葉に画材の指定があれば、その画材（draw_tools の BRUSHES の名前）。無ければ None。
    「鉛筆の画像」のような指定がある場合だけ、その指定の画材で描く（利用者の指示、2026-11-27）。
    指定は工程の既定の画材（ラフ=鉛筆、線画=ペン、清書=Gペン）より勝つ"""
    low = (prompt or "").lower()
    for kind, words in MEDIUM_WORDS:
        if _has_word(low, words):
            return kind
    return None
BASE_COLOR = 0.6   # 下塗り: 線の絵に初めて色をのせるときの描き重ねの強さ（線を残して色を付ける。私の推測）
BASE_OVER = 0.52   # 下塗り: 土台の色を線の下に敷いた絵に描き重ねる強さ（色と線の位置を残して塗り直す。私の推測。直しの強さの段と重ならない値にして、記録で見分ける）
BASE_GRAIN_MOST = 0.02   # 下塗り: 色の粒（ブツブツ）の割合がこれを超えたら、面の色に寄せて平らにする
RESTART_RESEED = 7919   # 利用者が聞く工程で「構図から描き直す」を選んだときだけ、初めの種にこの数の n 倍を足して描き直す（工程ごとの種の足し方 1000・131 と重ならない素数）。
                        # 崩れを直すために AI が種を替えて描き直すことはしない（くじの引き直しになる）
DRAFT_STRENGTHS = (0.4, 0.35)   # 下描きで主役がずれたとき、種は替えずに強さを下げて描き直す段（ラフに近づける。REFINE の次。私の推測の値）
DRAFT_KEEP = 0.85    # 下描きの線が土台の主役の形に乗っている割合が、ラフのこの割合を切ったら、主役がずれたとみる（私の推測の値）
PART_LINE_KEEP = 0.7  # 手・足・顔の枠の中で、下描き・線画の線が土台から抜いた線とこの割合より合っていなければ、枠の中の線を土台から抜き直した線に替える（私の推測の値）
THUMB_SHAPE = True   # ラフ画で形・構図・数を測る（測るだけで直さない。崩れはアタリで確かめる物の一覧に入れる）。偽の検品の回数で組んだ前からの試験
                     # は、アタリより後の直しだけを見るためにこれを切る（切ってもアタリで同じ物を測る）。描く処理では切らない
PHASE_TAG = "atelier_phase"   # 工程の絵に付ける印（Image.info）。窓はこの印のある絵を途中の絵ではなく工程の絵として置く
BASE_TAG = "atelier_base"     # 土台の絵の印。土台は on_base の専用の渡し口で窓へ渡す（preview には流さない）。この印は、万一 preview に土台が混ざっても窓が出さないための受け止め用に残す

PHASES = [
    ("目的", "何を一番見せるか（主役）", "頼み", "頼みの言葉の数、主役の言葉"),
    ("ラフ画", "構図を 1 枚描いて決める（描くのはこの 1 回だけ。形・構図・数は測るだけで直さず、アタリで直す）",
     "人数、描かれていない物、頼んでいない物、体の形（重心、等身、骨組みの比）、位置ずれ、画角、画面の重さ",
     "人数、描かれていない物、頼んでいない物、重心（balance）、等身（heads）、骨の長さの比、離れた物、地平線の傾き、重さの片寄り（weight_x）"),
    ("アタリ", "構図の調整と下描き（数と物を直し、ずらす・回す・大きさを変えるで構図を整えてから、ラフに 1 回だけ下描きを描き重ねる。直すのは大きな形だけで、土台の囲みの中だけ）",
     "主役の形と位置、頼んだ物（人や動物なら立てるか・等身・骨組みの比）、下描きのずれと欠片",
     "人数、描かれていない物、頼んでいない物、地平線の傾き、重さの片寄り（weight_x）、重心のずれ（balance）、等身（heads）、骨の長さの比、下描きの主役の重なり"),
    ("線画", "ペンでなぞって描き、清書で仕上げる（手・足・顔はここで確かめ、囲みの中だけ直す）", "輪郭の途切れ、線のメリハリ、手・足・顔、頼んだ物の形", "外の輪郭の途切れ（gap）、線の明るさの差（contrast）、手・足・顔の崩れの数、描かれていない物"),
    ("下塗り", "部位ごとの色", "色の塊、色の数", "色の数（colors）"),
    ("光源", "光の向き 1 つ", "光の来る側", "左右・上下の明るさの差（dx, dy）"),
    ("影", "影 1 段目・2 段目", "影の向きのそろい、影が光より明るくないか", "影の側の暗い画素の割合（shade_share）、影と光の明るさの差"),
    ("ハイライト", "光と艶（物の艶、水の光、葉のつや。目のある物は目の光）", "目の中の光、水の光、葉のつや", "両目の一番明るい画素（eye_max）、水の明るさの広がり、葉の明るさの広がり"),
    ("ディテール", "読めた部位ごとに、囲みの中だけを頼みの言葉で弱く描き込む（線は前の絵のまま。新しい物も質感の言葉も足さず、前より汚れる描き込みは採らない）", "増えた斑点・ブツブツ、手・足・顔", "工程の入り口から増えた斑点とブツブツの数（new_specks、new_bumps）、手・足・顔の崩れの数"),
    ("仕上げ", "全体の崩れ", "縮めて見る、反転して見る、主役の形（目のある物は顔の左右、車はタイヤの丸み、左右対称、遠近の収束）", "手・足・顔・体の崩れの数、縮めた明るさの差、顔の反転の差（asym）、タイヤの丸み、対称、遠近の線の角度"),
]
NAMES = [p[0] for p in PHASES]
LINE_FINISH_NAMES = NAMES[:4] + ["線の仕上げ"]   # 線画の頼みの工程（色の工程の代わりに線の仕上げで終える）
# ラフ画は土台（頼みの言葉そのままの 1 枚）から抜く。土台はアタリと同じく EARLY_STEPS の歩数で描く（ラフ画の描く歩数は割る。
# 利用者の決まり、2026-12-05: アタリが描き終わるまでの時間が長すぎる）。ラフ画だけの大きさは持たない。
# 前はラフを半分の工程の数で別に描き、土台もアタリの頭で描いていた（ゼロから 2 枚）。今はゼロから描くのは土台の 1 枚だけ
EARLY_STEPS = 0.5     # ラフ画とアタリの描く速さ（工程の数の割合）。どちらもラフで、線画や清書と同じレベルまで仕上げない
LINE_STEPS = 1.0      # 線画の描く速さ。線画から後（線画・下塗り・光源・影・ディテール・仕上げ）は割らずに時間をかける
                      # （前は 0.8。本物の回で線画からディテールまでの描くが全体の 1.5% しかなかった。利用者の決まり、2026-12-05）
LINE_STRENGTH = 0.6   # 下描き: アタリの線に沿う強さ（T2I-Adapter の効き。0.8 では霞みと枠が出た）
LINE_INK_KEEP = 0.6   # 線画: ペンなぞりのあと、濃い線の割合が土台のこの割合を切ったら線の暗さを戻す（私の推測）
REFINE = 0.45         # 下描き: アタリの絵に描き重ねる強さ（色と明るさを残す）
REPAINT = 0.35        # 服・髪・持ち物: 描かれていない物を足すときの描き直しの強さ（形は残す）
FIX = 0.55            # 顔・手・足の直し: 崩れた枠の中だけを描き直す強さ（1 回目）
FIXES = (0.45, 0.5, 0.55, 0.6)   # 直しの強さは少しずつだけ上げる。同じ強さでは崩れた指の形をなぞって同じ崩れが残った（昔の記録）が、
                      # 一気に強くすると囲みの中を丸ごと描き直す形になり、変化が大きくて崩れる。小さい変化を繰り返すと
                      # 崩れずに整っていく（利用者の指摘: 一気に消して一気に描くと崩れやすい）
SEAM = 0.3            # 動かした所の継ぎ目の帯を描く強さ（engine の継ぎ目の値と同じという読み。私は確かめていない）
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
LATE_HANDS = 6       # 線画から後の工程の手の数（表に無い項目。MEND の段の数）。前に進んでから、この数だけ続けて進まなければ、
                     # 手を替え尽くしたとして残った崩れにする（前の NO_PROGRESS と IDLE_MOST の 2 つの数えを 1 つにした）
NO_PROGRESS = 3      # 前の名前（試験と記録が読む）。今は止める理由に使わない
MENDS = NO_PROGRESS
PROGRESS_MIN = 0.5   # 前の名前（崩れの重さで比べる項目の細かさ。phase_items.SEVERITY_FINE と同じ値）
# 直しの回数は精度のために削らない（利用者の指摘: 問題は回数ではなく速度）。
# 序盤で時間をかけないのは、回数ではなく 1 回の直しを速くすることで守る
# 絵全体の形・数・骨組みの項目。アタリで決め、線画から後（LATE_FROM 番目の工程から）は直さない（確かめて知らせるだけ）。
# 手・足・顔は囲みの中だけを直す小さな直しなので後の工程でも直すが、囲みが無いときに形全体を描き直す直しはしない
FORM_ITEMS = ("人数", "重心", "等身", "骨組みの比", "画角")
LATE_FROM = 3   # 線画の番号（目的 0、ラフ画 1、アタリ 2、線画 3）
# 手・足・顔（パーツ）を確かめて囲みの中だけ直す工程。線の段階は線画（線画の頼みでは線の仕上げも）、色の段階はディテールと仕上げ。
# ラフ画とアタリでは確かめも直しもしない（大きな形だけ。利用者の決まり、2026-12-05）
PART_PHASES = ("線画", "線の仕上げ", "ディテール", "仕上げ")
# 直しの絵を、工程の出口の確かめ（線の見張り）のあとで窓に渡す工程。色の段階で手・足・顔を直す工程は、直しが線を消すと
# 出口で戻すので、戻す前の絵を窓に渡さない（ディテールで手を直すようになり、戻される直しの絵が先に見えていた）
SHOW_AT_EXIT = ("ディテール", "仕上げ")
# 模型で描き直さない直し（純粋な操作）。直す工程には、必ず対応する検品がある。
# 鏡写し（mirror）・主役を際立たせる（prominence）・色を濃くする（saturate）は、囲みを作らずに主役の半分や全体の色と形を
# 変える直しだったので外した。前の版で保存した続きの予定にこの操作が残っていても、ここに無ければ囲みの直しの側へ回り、
# 囲めない崩れとして残る（絵全体を変える操作を、続きから描いたときにも走らせない）。
# 説明の付かない物を囲みごと周りの色で埋める直し（fill_unexplained）も外した（囲んだ物や腕の縁まで消して、物が変わった）
PURE_OPS = ("rotate", "thicken", "erase", "shine", "catchlight", "detail", "erase_detached",
            "blotch", "cover", "posterize", "fill_text", "eye_color", "streak", "see_through")
# 見つけて知らせるだけの崩れ（atelier/qc/picture_flaws.py）。直す手がまだ無い、または直すと絵を崩す物は、直しを差し込まずに
# 残った崩れとして最後に出す（完成にしない）。
# 左右で違う目の色は瞳の色合いをそろえ、端の縦の筋は筋の所だけ横にならす。透けた脚は脚と背景の境に輪郭を戻す。
# どれも純粋な操作で直す（直す手が出来た物から、ここを外して直しに回す）
# 説明の付かない物は、腕と胴の間の背景のような描けている所も拾う検品で、体の検品（sanity）はもう崩れの言葉を
# 出さず、ラフ画とアタリが件数を記録して知らせるだけにしている（工程の項目にも入れない）。ここに残すのは、
# この言葉がどこから届いても直さないため。枠を四角ごと周りの色で埋めると抱えた持ち物や腕の縁まで消え、
# 項目の無い崩れは模型の描き直しに落ちる（間違えた線だけを消し、広く消さない）
REPORT_ONLY = {"説明の付かない物": "説明の付かない領域を直す手はまだありません。知らせて残します（誤検出率を測る段階）"}
COMPLEMENT_NOTE = "AI の補完の指示: "   # 思考の模型が足した言葉。利用者の頼みの言葉とは別に、詳細にだけ出す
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
        from atelier.qc import sanity
        return sanity.check(image, prompt, tags=tags)

    @staticmethod
    def points(image):
        """体の 17 点（VitPose）。同じ絵は 1 回だけ推論する（twostage._vitpose が置いておく）"""
        from atelier.ai import two_stage as twostage
        return {"readable": True, "points": twostage.keypoints(image)}

    @staticmethod
    def pose(image):
        """骨組みを読み、骨の比を測る。map は骨組みを重ねた絵（工程の絵に残す）"""
        try:
            from atelier.qc import sanity
            from atelier.ai import two_stage as twostage
            kp = twostage.keypoints(image)
            skel, _n = twostage.pose_map(image)
        except Exception as e:   # noqa: BLE001  骨組みの部品が無い。見ていない物を通ったことにしない
            return {"readable": False, "bad": [], "reason": f"骨組みを読めません（{e}）"}
        bad, chains = [], []
        if len(kp) < 10:
            bad.append(f"骨組みが読めない（体の点 {len(kp)}/17）")
        for chain in sanity.ARM_CHAINS + sanity.LEG_CHAINS:
            r = sanity.bone_ratio(kp, chain)
            if sanity.bone_off(r):
                bad.append(f"骨の長さの比が外れている（{chain[1]} {r}）")
                # 外れた骨ごとの場所。直しはこの枠と腕・脚の部位の重なりだけを囲む（前は人の形全体を囲んでいた）
                pts = [kp[k] for k in chain if k in kp]
                box = None
                if pts:
                    xs, ys = [float(q[0]) for q in pts], [float(q[1]) for q in pts]
                    box = [int(min(xs)), int(min(ys)), int(max(xs)) + 1, int(max(ys)) + 1]
                chains.append({"chain": chain[1], "ratio": r, "box": box})
        from PIL import Image
        over = Image.blend(image.convert("RGB"), skel.convert("RGB").resize(image.size), 0.45)
        return {"readable": True, "bad": bad, "map": over, "points": len(kp), "chains": chains}

    @staticmethod
    def hands(image, prompt, tags=None):
        from atelier.qc import hand_check as handcheck
        return handcheck.check(image, asked=prompt, tags=tags)


SAME_CHECKS = ("request", "body", "points", "pose", "hands")   # 同じ絵なら結果を使い回す検品（模型を使う重い検品）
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

    def __init__(self, inner, stop=None):
        self.inner = inner
        self.stop = stop     # 利用者の「止める」を見る関数。検品の模型 1 つ分の待ちで止まれるよう、検品を呼ぶ前に見る
        self.failures = []   # (検品の名前, 読めなかった理由)。部品が無い・例外で落ちた検品だけを記録する
        self.seen = []       # 同じ絵（同じ物）を同じ検品で測った結果。新しい順に SAME_KEEP 件まで

    def __getattr__(self, name):
        fn = getattr(self.inner, name, None)

        def call(*a, **k):
            if self.stop is not None:
                self.stop()   # 前は検品の間は止まらず、確かめる工程が終わるまで検品の模型を何本も回し続けた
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
                del self.seen[SAME_KEEP:]
            return got
        return call


def items_table(item):
    """アタリの手の表（phase_items.HANDS）。試験と記録が、試した手の数を読むのに使う"""
    from atelier.ai import phase_items
    return list(phase_items.HANDS.get(item) or [])


def abilities(painter) -> tuple[bool, bool]:
    """(線に沿って描けるか, 枠の中だけ直せるか)。偽の模型は abilities を持てる"""
    own = getattr(painter, "abilities", None)
    if own is not None:
        return tuple(own)
    from atelier.models.catalog import family, image_model
    f = family(image_model(getattr(painter, "model", "")).family)
    return bool(f.sketch), bool(f.inpaint)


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


def _severity(flaws) -> float:
    """崩れの重さ。文の数に、（）の中の数（1 以上）を足したもの。
    「体から離れている物がある（124 個）」「ゴミがある（2349 個）」のように数が文に埋まっている崩れは、
    文の数だけでは増えたことが分からない（いつも 1 本のまま数が増える）。
    1 未満の数（線の鋭さの倍率など）は小さいほど悪いことがあるので数えない"""
    total = float(len(flaws))
    for f in flaws:
        for n in re.findall(r"（[^）]*?(\d+(?:\.\d+)?)", str(f)):
            if float(n) >= 1:
                total += float(n)
    return total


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


def _mask(size, regions):
    from PIL import Image, ImageDraw
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for (x0, y0, x1, y1), _kind in regions:
        cx, cy, rr = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) * 0.6
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=255)
    return mask


def _parts_missing(res) -> bool:
    """検品が部品（模型・ライブラリ）を持たずに読めなかったか。手の検品・頼んだ物の検品は部品が無いとき例外を出さず、
    readable を偽にして訳（「検品の部品がありません」）を返す。例外で落ちた検品（_Safe.failures）と同じく、絵を替えても
    読めるようにはならないので、描き直しの理由にしない。前は例外だけを故障と数え、返された訳を絵の崩れにして、
    土台とラフ画を見張りが止めるまで描き直していた。「目の点がありません」のような絵の中身の訳は含めない"""
    if not isinstance(res, dict) or res.get("readable"):
        return False
    why = str(res.get("reason") or "")
    return bool(res.get("missing_part")) or "部品がありません" in why or "模型がありません" in why


def _face_ok(res) -> bool:
    """手・足・顔の検品（hand_check）で、動物・人型ロボット・架空の生き物の顔か足を読めたか。
    手の模型は人専用で、動物には手が無いので、手を読めないことは読めない訳にしない"""
    return bool(res.get("readable")) or bool(res.get("faces")) or bool(res.get("feet")) \
        or bool((res.get("face") or {}).get("readable"))


def _parts_hopeless(kind, req, res=None) -> list[tuple[str, str]]:
    """工程の検品が読めなかった訳のうち、部品が無くて読めなかった検品（検品の名前, 訳）。絵を直しても描き直しても
    読めないので、直す工程に回さない。拾うのは、その検品のせいで絵が読めないことになる物だけ: 頼んだ物の検品、
    人なら手の検品、動物・人型ロボット・架空の生き物なら顔も足も読めなかったときの顔の検品。顔の検品の訳は
    手の検品の結果の中（face）にあり、上の reason には出ない。人の顔の検品の部品が無いだけのときは入れない
    （人の絵の読めるかは手の検品で決まる。入れると、別の訳で読めない絵まで部品の無さにして、直さずに残してしまう）"""
    out = []
    if _parts_missing(req):
        out.append(("request", str(req.get("reason"))))
    if isinstance(res, dict):
        if kind == "person" and _parts_missing(res):
            out.append(("hands", str(res.get("reason"))))
        elif kind == "face" and not _face_ok(res) and _parts_missing(res.get("face")):
            out.append(("face", str(res["face"].get("reason"))))
    return out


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


def motion_check(word, points) -> bool | None:
    """動きの言葉を体の点で測る。描けていれば True、描けていなければ False、測れなければ None"""
    kind = MOTION_WORDS.get(str(word).strip().lower().replace("_", " "))
    if kind != "raised_hand" or not points:
        return None
    sh = [points[k][1] for k in ("left_shoulder", "right_shoulder") if k in points]
    wr = [points[k][1] for k in ("left_wrist", "right_wrist") if k in points]
    if not sh or not wr:
        return None
    return min(wr) < min(sh)   # 画像は上が小さい。手首が肩より上なら、手を上げている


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
    頼みの一部かを判断できなかった物（judged が False）も、消しても描かれ続けた物も、通したことにしない
    （判断できなかった・消せなかったことは、合格ではなく崩れのまま残す。数えた物はアタリで土台の囲みの中を直し、
    直らなければ残った崩れとして先へ進み、最後に出す。数え落としで通したことにしない）"""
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


def _extra_things(req: dict) -> list[str]:
    """頼んでいない物の直し（アタリの土台で囲んで消す）に渡す物の名前。崩れに数える物（_extra と _inventory）と同じ物にする
    （崩れに数えるのに直しに渡さないと、直す手が無いまま残り、数えた崩れと直した物がずれる）"""
    if not req.get("readable"):
        return []
    return [str(x) for x in list(req.get("extra", [])) + list(req.get("inventory", []))]


def _inventory(req: dict) -> list[str]:
    """全量棚卸しで見つけた、見張り表に無い頼んでいない物（椅子・木・動物など）。
    直しは _extra と同じ経路（アタリの土台で囲んで消し、その囲みの中だけを描き直す。項目も「頼んでいない物」）なので、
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
ROTATE_MOST = 5.0   # 画角の直し: 地平線の傾きがこれ（度）を超えたら、回して直さない（大きく回すと絵が歪むので、回さずに残った崩れとして知らせる。描き直しはしない。私の推測）


def _has_word(low, words) -> bool:
    """頼みの言葉（小文字）に、単語が入っているか。英字の続きでは数えない（'humanoid' の中の 'man' は数えない）。
    複数形の s は数える（'dogs' の 'dog' は数える）。数字の前は数える（'1girl' の 'girl' は数える）。
    日本語は英字ではないので、そのまま数える"""
    import re
    return any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?:s)?(?![a-z])", low) for w in words)


def subject_kind(prompt, req=None) -> str:
    """描く物の種類。「person」（人）、「face」（顔・目・足がある人以外：動物・人型ロボット・架空の生き物）、
    「object」（物・風景・人型でないロボット）。顔・目・足があるかどうかで分ける。
    頼みの言葉に人物の言葉があれば人、動物・生き物・人型の言葉があれば顔のある物、人型でない物の言葉があれば物。
    ロボットは人型か箱型か分からなければ人型とみなす（箱型は「箱」などの言葉で物になる）。
    タガーが読めて、人物・動物・生き物を見つけなければ物。決め手が無ければ曖昧なので人として扱う（検品を全部回す側に倒す）"""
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
    return "person"


def is_person_subject(prompt, req=None) -> bool:
    """後方互換: 描く物が人物かどうか。subject_kind が "person" のときだけ真"""
    return subject_kind(prompt, req) == "person"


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
REDRAW_PAD = 10   # 描き直す囲みは、直したい所をこの画素だけ広げる。hires_inpaint は縁から約 4 画素を元の画素に戻すので、
                  # 広げないと縁が描き直されずに残る（6 画素では 21% が残った）
ROUGH_GROW = 12   # 土台を直したら、変えた所をこの画素だけ広げた所のラフを抜き直す（ラフの差は縁から約 12 画素まで出る）
FLAT_RING = 6.0   # 消す所の周りの明るさのばらつきがこれ未満なら平ら（模様が無い）とみて、近い外の画素を写すだけで埋める（私の推測の値）
ATARI_ASK = "形・数"   # アタリの出口の聞く工程の項目の名前


def _share(mask) -> float:
    import numpy as np
    return float((np.asarray(mask.convert("L")) > 0).mean())


def _grow(mask, r):
    """MaxFilter(2r+1) と画素まで同じ。PIL の MaxFilter は r の 2 乗で遅く、囲みを広げる段が上がるたびに 1 回 0.6〜4.6 秒かかった"""
    from atelier.ai.morphology import grow_image
    return mask if r <= 0 else grow_image(mask, 2 * r + 1)


DRAWS = (1, 2, 3, 4, 6, 8)   # 描く工程のある工程（ラフ画、アタリ、線画、下塗り、影、ディテール）。ほかは測るだけで、描く工程を表に置かない


def phase_name(name: str) -> str:
    """記録に残っている工程の名前を、今の名前で返す（前の名前の記録を読むための読み替え）"""
    return OLD_NAMES.get(name, name)


def read_old_label(text: str) -> str:
    """一時停止の見出し（「工程／…」で一時停止）に残っている工程の前の名前を、今の名前で返す"""
    for old, new in OLD_NAMES.items():   # 前の名前の読み替え
        text = text.replace(f"「{old}」", f"「{new}」").replace(f"「{old}／", f"「{new}／")
    return text


def read_old_names(saved: dict) -> dict:
    """前の版の途中保存に残っている工程の前の名前を、今の名前に読み替える（その場で直す。同じ記録を指す所を別の物にしない）。
    読み替えないと、工程の並びが今と違うと見て、済んだラフ画を捨てて白紙から描き直していた。
    直すのは、工程の並び、記録の工程の名前（"phase"）、「工程: 崩れ」の形で持ち越した崩れの頭、アタリで確かめる物の出どころ（"from"）だけ。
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

    if saved.get("names"):
        saved["names"] = [phase_name(x) for x in saved["names"]]
    for key in ("final", "history", "remaining", "passed_over", "phase_left", "atari_stalled", "asked", "st"):
        walk(saved.get(key))
    return saved


def saved_phase_names(saved: dict) -> list[str]:
    """途中保存を描いたときの工程の並び。前の版の途中保存は並びを残していないので、計画の表から読む
    （線画の頼みの並びは線の仕上げまでの 5 工程で、表に 5 番目より後の工程が無い。10 工程の表には、必ず描くディテールの工程がある）。
    並びに残っている前の名前は、今の名前で返す"""
    if saved.get("names"):
        return [phase_name(x) for x in saved["names"]]
    found = [s.get("phase", 0) for s in ((saved.get("plan") or {}).get("steps") or [])]
    if found and max(found) < len(LINE_FINISH_NAMES):
        return list(LINE_FINISH_NAMES)
    return list(NAMES)


def draw(painter, prompt: str, seed: int, size, keep: Path, say=lambda m: None, on_step=None, checks=Checks, on_preview=None,
         confirm=None, pause_key: str | None = None, pause_job: dict | None = None, ask=None, answer=None,
         resume: bool = False, on_base=None, only_draw: bool = False, thinker_model="auto", line_art: bool | None = None) -> dict:
    """計画（atelier/ai/phase_plan.py の工程の並び）に沿って 1 枚を描く。返り値は {"image": 最後の絵, "phases": 工程ごとの最後の記録,
    "history": 全部の記録, "plan": 工程の並び, "left": [], "checked": True, "complete": True, "backs": 戻った回数,
    "total": 累計の工程の数, "need": 要る工程の数}。
    返るのは全部の工程が検品を通ったときか、利用者に聞いて止まったとき（asked）だけ。止めるのは利用者の「止める」（Stopped）だけ。
    confirm(i, 名前, 絵, 記録) は工程（10 の工程の 1 つ）の最後に呼び、"go"・"redo"・("words", 足す言葉の訳) を返す。
    pause_key があれば、打ち切られたとき・聞いて止まったときに、計画と位置と土台を atelier/files/pause_keep.py に残す。
    続きから描くのは resume=True のときだけ（窓の「再開」と、聞いて止まった工程への答え）。
    resume でない呼び直しは新しい描画で、残っていた途中は引き継がず白い紙から描く
    （同じ頼み・種の新しい描画が、前の絵の上に描き始める事故があった。利用者の報告、2026-11-27）。
    only_draw=True は測る台（phase_bench の draws）だけが使う。確かめる工程を計画に置かず（光源の測りだけは残す）、描く工程だけを 1 回ずつ流す
    （描く工程が絵を壊していないかを、検品と直しの繰り返し無しで速く見る）。
    line_art は線画で終える頼みか（呼ぶ側が作風を足す前の頼みで決めた物）。None なら prompt から決める"""
    from PIL import Image, ImageChops
    from atelier.ai.engine import Stopped
    from atelier.qc import hand_check as handcheck
    from atelier.ai import phase_tools as pt
    from atelier.ai import phase_dirt as pd
    from atelier.ai import draw_tools as dt
    from atelier.ai import phase_items as items
    from atelier.ai import atari_guides as ag
    from atelier.ai.phase_plan import Plan, step
    from atelier.ai import seam_fix
    from atelier.files import pause_keep as pausekeep
    from atelier.ai import thinker
    think_model = thinker_model   # 思考の模型。"auto" は言葉の模型があれば使い、None は補完をしない（頼みの言葉だけで直す）
    keep.mkdir(parents=True, exist_ok=True)
    # 模型の拡散の途中の絵（on_preview）は、どの工程でも描く手に渡さない。窓が印の無い絵として線の上に重ね、
    # 描けていない絵が見えた（線画・線の仕上げでだけ渡していた）。窓に渡すのは show_phase の工程の絵だけ
    can_line, can_fix = abilities(painter)
    can_refine = hasattr(painter, "refine")
    checks = _Safe(checks, stop=lambda: stop())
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
            ok = motion_check(m, pts)
            if ok is False:
                req["missing"].append(m)   # 体の点で測って、描けていない
            elif ok is None and m not in motion_told:
                motion_told.add(m)
                say(f"この検品は読めていません（動きの言葉: {m}。絵から動きを読む検品がありません）")
        return req
    checks.request = _request_with_motion
    # 線画の頼みなら、工程は線画までの 4 つ＋「線の仕上げ」。色の工程は置かず、
    # その分の手間を線の質上げに回す。指定が無ければ通常の 10 工程。
    # 作風のタグ（「アニメ」の clean lineart など）は線画の頼みではないので、呼ぶ側が作風を足す前の頼みで決めた物を使う
    line_art = wants_line_art(prompt) if line_art is None else bool(line_art)
    strong_lines = wants_strong_lines(prompt)   # 線を強調する画風のときだけ、色の工程のあとで線を守る
    names = list(NAMES)
    phase_info = list(PHASES)
    items_by_phase = None
    if line_art:
        names = list(LINE_FINISH_NAMES)
        phase_info = list(PHASES[:4]) + [("線の仕上げ", "線の質（清書の続き。色には進まない）",
                                          "線の途切れ、線の強弱、ゴミ、手・足・顔、頼んだ物",
                                          "外の輪郭の途切れ（gap）、線の明るさの差（contrast）、ゴミの数")]
        items_by_phase = {4: ["ゴミ", "線の強弱", "線の途切れ"]}   # 線の仕上げは線の質を上げる工程なので、線の強弱も扱う（通常の線画では扱わない）。線の途切れはここでも最後に見る
    if only_draw:
        # 光源だけは測る（画素を数えるだけで模型を使わない）。光の向きが決まらないと、影の工程が何も描かない
        items_by_phase = {i: (["光の向き"] if names[i] == "光源" else []) for i in range(len(names))}
    w, h = (size or (832, 1216))
    n = len(phase_info)
    st = {"image": None, "prompt": prompt, "thumb": None, "points": {}, "light": {}, "height": 0, "seed": seed,
          "layers": {}}   # レイヤー: 線画・清書・下塗りを別々に残す。表示と検品は合成した st["image"] で行う
    memo = {"measured": {}, "check": False}   # 測った結果を使い回す（同じ絵を 2 度測らない）
    tones = []
    # 工程ごとの道具（画材）。指定が無ければ、見ただけで工程が分かるようにラフ=鉛筆、
    # 線画=ペン、清書=Gペン。頼みに画材の指定があれば、線の工程は全部その画材で描く。
    # 道具は画素の処理（clean_lines の強弱など）と記録の brush にだけ使い、模型に渡す言葉にはしない
    medium = request_medium(prompt)
    rough_brush = medium or "pencil"   # ラフ（ラフ画・アタリ）
    pen_brush = medium or "pen"        # 線画のペンなぞり
    clean_brush = medium or "gpen"     # 清書（線画の中の仕上げと、線画モードの線の仕上げ）

    def tell(words):
        say(f"{WORDS_NOTE}{words}")

    # 線の工程でも、模型に渡すのは頼みの訳だけ。前は頼みの訳の後ろに画材の言葉と「white background, no color」を
    # 足していて、場所を頼んだ絵（教室、海辺）にも白い背景の言葉が渡り、頼みと食い違う言葉で描いていた
    def rough_prompt():
        """アタリの下描きを描く言葉。頼みの訳だけ（鉛筆のラフは、ラフ画の工程で土台から画素の処理 rough_from で抜く）"""
        return st["prompt"]

    def pen_prompt():
        """線画を描く言葉。頼みの訳だけ（ペンの線の濃さは画素の処理で作る）"""
        return st["prompt"]

    def gpen_prompt():
        """清書（線の仕上げ）を描く言葉。頼みの訳だけ（Gペンの強弱は画素の処理で付ける）"""
        return st["prompt"]

    def phase_prompt(i):
        """工程 i で直すときに模型に渡す言葉。どの工程でも頼みの訳だけ"""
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
        同じ絵を同じ検品で 2 度読まない使い回しは、検品の包み（_Safe）が絵の物で見分けて行う"""
        req = checks.request(img, st["prompt"])
        if not req.get("readable"):
            return None
        flaws = _people(req) + _missing(req) + _extra(req) + _duplicates(req) + _fictional(req) + _inventory(req)
        kind = subject_kind(st["prompt"], req)
        st["base_tags"] = req.get("read")   # 土台の絵（色）で読んだタグ。線の工程の手・足の検品でも使う（線の絵からは靴を読めない）
        # 手・足・顔の崩れは、手の検品の readable に関係なく数える（shape_of と同じ）。readable は「形を読めた手が 1 つでも
        # あるか」なので、見つけた手が全部読めない絵や手の写っていない絵で偽になる。そこで崩れを捨てると、読めない手も
        # 読めた顔・足の崩れも数えず、土台と最後の比べ・アタリの候補の順位で、手を読めない絵ほど崩れが軽く見えた
        if kind == "person":
            res = hands_of(img, req.get("read"))
            flaws += list(res.get("bad", []))
            if full:
                # 体の検品の使い回しは _Safe のキャッシュ（SAME_CHECKS に body を含む）が担う。同じ絵は 2 度読まない
                bd = checks.body(img, st["prompt"], tags=req.get("read"))
                if bd.get("readable"):
                    flaws += list(bd.get("bad", []))
        elif kind == "face":
            res = hands_of(img, req.get("read"))
            flaws += _face_bad(res)
        d = pt.dust(img)
        if d.get("readable") and d["count"]:
            flaws.append(f"ゴミがある（{d['count']} 個）")
        return {"flaws": flaws, "severity": _compare_severity(flaws), "kind": kind}

    KEEP_ = object()   # set_state で変えない欄の印
    state_log = []     # 状態を変えた訳（記録だけ）

    def set_state(why, image=KEEP_, base=KEEP_, rough=KEEP_, atari=KEEP_, guides=KEEP_, edit=None, back_to=None):
        """状態（土台・ラフ・アタリの線・ガイド・今の絵・直しの記録）を変える唯一の口。直しを採る（commit）、戻す、
        足した言葉を描く（d_wear）、形の見張りの部分戻し、一時停止の巻き戻しは、全部ここを通す。
        変えるたびに新しい組（dict）を作り、前の組は書き換えない。一時停止の控え（entry_step）と戻す先は前の組を指したままなので、
        再開しても変形が 2 度掛からず、戻すときは前の組そのものに戻る（逆の変形は掛けない。回して戻すと絵がぼける）。
        back_to を渡すと、その組（dict(st) で取った控え）へ丸ごと戻す。測りの使い回し（memo["measured"] の 1 と 2、memo["shape"]）はここで捨てる"""
        if back_to is not None:
            st.clear()
            st.update(back_to)
        if base is not KEEP_:
            st["base"] = dict(st.get("base") or {}, image=base)   # 門: 土台に渡す絵は、呼ぶ側で門（admit）と changed の外の差を通した物
        if rough is not KEEP_:
            st["rough"] = rough
        if atari is not KEEP_:
            st["atari_line"] = atari
        if guides is not KEEP_:
            layers = dict(st.get("layers") or {})
            if guides is None:
                layers.pop("アタリ", None)
            else:
                layers["アタリ"] = guides
            st["layers"] = layers
        if edit is not None:
            st["edits"] = list(st.get("edits") or []) + [edit]
        if image is not KEEP_:
            st["image"] = image   # 門: set_state に渡す絵は、呼ぶ側で門（admit）を通した物か、前の組の絵
        st["state_no"] = int(st.get("state_no") or 0) + 1
        for k_ in (1, 2):
            memo["measured"].pop(k_, None)
        memo["shape"] = None
        state_log.append(why)

    def guides_of(base_img):
        """土台から起こしたアタリのガイド（部位ごとに色分けした線の絵）と内訳。作れなければ (None, None)"""
        try:
            return ag.derived_atari(base_img)
        except Exception:   # noqa: BLE001  ガイドが作れなくても、アタリの工程は土台とラフで続ける
            return None, None

    def commit_base(new_base, changed, edit, move=None):
        """アタリの直しを採る（土台に入れる）。返すのは採ったか。
        1. 変えた所（changed）の外の差が 0 か。0 でない出力は直しではなく描き直しなので採らない（絵全体を回す直しは外が無いので、門で見る）
        2. ラフは、changed を ROUGH_GROW 画素広げた所だけを新しい土台から抜き直して合成する（ラフの差は縁から約 12 画素まで出る）
        3. 下描きのあとなら、変形はアタリの線にも同じ変形を掛け（move）、囲みの直しはアタリの線をその所だけ抜き直したラフで替えてなじませる
        4. ガイドは新しい土台から作り直す。st["edits"] に直しの記録を足す"""
        old = st["base"]["image"]
        whole = _share(changed) >= 0.999
        if not whole:
            out_d = diff(old, new_base, changed)["outside"] or 0
            if out_d > 0:
                say(f"「{edit.get('item')}」の直しが囲みの外を変えた（差 {out_d}）ので、採りません")
                return False
        near = _grow(changed, ROUGH_GROW)
        rough_old = st.get("rough")
        rough_new = pt.rough_from(new_base)
        if rough_old is not None and rough_old.size == new_base.size and not whole:
            rough_new = Image.composite(rough_new, rough_old, near)
        guides, _ginfo = guides_of(new_base)
        if guides is not None and guides.size != new_base.size:
            guides = guides.resize(new_base.size)
        import numpy as np
        edit = dict(edit, box=list(changed.getbbox() or ()), pixels=int((np.asarray(changed.convert("L")) > 0).sum()))
        if st.get("drafted") and st.get("atari_line") is not None:
            line = st["atari_line"]
            if move is not None:
                line_new = move(line)   # 変形は同じ量だけアタリの線にも掛ける（線と色の形をそろえる）
            else:
                line_new = Image.composite(rough_new, line, near)
                line_new, _tries = seam_fix.settle(line, line_new, near)
            set_state(f"直しを採る: {edit.get('item')}", image=line_new, base=new_base, rough=rough_new, atari=line_new,
                      guides=guides, edit=edit)
        else:
            set_state(f"直しを採る: {edit.get('item')}", image=rough_new, base=new_base, rough=rough_new, guides=guides, edit=edit)
        return True

    def stop():
        if getattr(painter, "stop", False) is True:
            raise Stopped("止めました")

    def steps(ratio):
        s0 = getattr(painter, "steps", None)
        if isinstance(s0, int):
            painter.steps = max(4, int(s0 * ratio))
        return s0

    def unsteps(s0):
        if isinstance(s0, int):
            painter.steps = s0

    def stage_steps(i):
        """工程ごとの描く速さ（工程の数の割合）。序盤（ラフ画・アタリ）はラフで十分なので軽くし、
        線画から後（線画・下塗り・光源・影・ディテール・仕上げ）は割らない（LINE_STEPS = 1.0）。
        時間をかけるのは線画から仕上げ（利用者の決まり、2026-12-05）"""
        if i <= 2:
            return EARLY_STEPS
        if i == 3 or (line_art and i == 4):
            return LINE_STEPS
        return 1.0

    def hands_of(img, tags=None):
        """手・足・顔の検品。読んだタグ（靴を履いているか）を渡す。タグを渡さないと、靴の先を足の指として数え、
        崩れの無い絵でも「指が足りない」になった（検証 46162261285 の 1 回描き）。タグを受けない検品（試験の偽物）には渡さない"""
        import inspect
        inner = getattr(getattr(checks, "inner", checks), "hands", None)   # 例外を読めないにする包み（_Safe）の中の検品
        try:
            takes = inner is not None and "tags" in inspect.signature(inner).parameters
        except (TypeError, ValueError):
            takes = False
        res = checks.hands(img, st["prompt"], tags=tags) if takes and tags is not None else checks.hands(img, st["prompt"])
        if _parts_missing(res):
            # 部品が無くて読めない手の検品は、例外で落ちた検品と同じく、絵を直しても読めない。直す理由にしない（工程の確かめが訳で見分ける）
            checks.failures.append(("hands", str(res.get("reason"))))
        return res

    def points(img):
        got = checks.points(img)
        return dict(got.get("points") or {}) if got.get("readable") else {}

    # 描く工程。どれも {"image", "words", "note", "numbers"} を返し、測ることも直すこともしない
    def d_thumbs(v):
        # 描くのはここの 1 回だけ。頼みの言葉そのままで 1 枚を描き（土台。画面には出さない）、その絵から鉛筆のラフを抜いて構図にする。
        # v > 0 は利用者が選んだ「この工程を描き直す」だけ（AI は崩れを直すために種を替えて描き直さない。くじの引き直しになる）。
        # 前は「鉛筆のラフ」の言葉を足して別の絵を白紙から描かせ、その線に色を描き重ねていた。白い紙の線からの描き重ねは
        # 紙の白を動かせず、最後まで灰色の紙に破線の絵になった（検証 46089737769）。ラフ・線・色を同じ土台から出すと、線と色の位置がずれない
        s = st["seed"] + v * 1000
        stop()
        say(f"ラフ画を描いています（{w}x{h}）")
        tell(st["prompt"])
        s0 = steps(EARLY_STEPS)   # ラフ画はラフ。歩数を割って軽く描く（時間をかけるのは線画から後）
        try:
            raw = painter.paint(st["prompt"], s, on_step=on_step, size=(w, h))   # 土台。途中の絵も描けた絵もキャンバスに出さない
        finally:
            unsteps(s0)
        got = None if only_draw else measure_base(raw)
        first = {"image": raw, "first": raw, "flaws": [] if got is None else got["flaws"],
                 "severity": None if got is None else got["severity"], "kind": None if got is None else got["kind"]}
        # このあと土台を変えるのは set_state だけで、門を通した絵だけを渡す
        st["base"] = first   # 門の外: 白紙から描いた初めの 1 枚（比べる前の絵が無い）
        if on_base is not None:
            # 土台の絵は画面に出さないのが決まり。preview（見せる絵の通り道）には流さず、デバッグモードで「何を直そうとしているのか」を
            # 薄く重ねて見るためだけに、専用の渡し口（on_base）で窓へ渡す（受け側が印を見落としても画面とタイムラプスに出ない）
            on_base(raw.copy())
        if not only_draw:
            if got is None:
                say("土台の絵を検品できませんでした（良くなったかを比べる基準は無しで進めます）")
            else:
                say(f"土台の絵の崩れの重さは {got['severity']} です（最後の絵の重さがこれより小さいことが、仕上がりの条件です）")
        rough = pt.rough_from(raw)
        # ラフ画の絵と今の絵は同じ 1 枚の物にする（大きさを変えた別の物を返すと、測りの使い回しの鍵がずれる）
        st.update({"rough": rough, "thumb": rough, "seed_pick": s, "edits": [], "drafted": False})
        say(f"ラフ画を描きました（種 {s}）")
        return {"image": rough, "words": [st["prompt"]], "numbers": {"thumbs": [{"seed": s}], "picked": s, "brush": rough_brush}}

    def adopt_old_base() -> bool:
        """前の版の一時停止の記録の土台を、今の形（st["base"]）に直す。返すのは直したか。
        前の版は、ラフ画の間は土台の絵を st["base_raw"] に持ち、st["base"] はアタリの頭で測って作っていた。
        その記録（ラフ画の確かめ・アタリの描く工程で止まった物、アタリより前の工程の入り口の控え）には土台の絵そのものは
        残っているので、描き直さずにそれを土台にする（測るのも、ラフ画を描いた直後と同じ 1 回だけ）"""
        raw = st.pop("base_raw", None)
        if raw is None or (st.get("base") or {}).get("image") is not None:
            return False
        got = None if only_draw else measure_base(raw)
        kept = {"image": raw, "first": raw, "flaws": [] if got is None else got["flaws"],
                "severity": None if got is None else got["severity"], "kind": None if got is None else got["kind"]}
        st["base"] = kept   # 門の外: 前の版が白紙から描いた初めの 1 枚を記録のまま引き継ぐ（比べる前の絵が無い）
        st.setdefault("edits", [])
        st.setdefault("drafted", False)
        return True

    def d_atari(v):
        # アタリの入り口。白紙からは描かない。初めの絵は状態のラフ（土台から抜いた鉛筆の線）で、ガイドは土台の絵（完成形）そのものから起こす。
        # 土台と別の絵を描くと最初から構図がずれ、何を直しても共通のずれは残る（利用者の指摘）。
        # 直し（数と物、構図の変形、部位）は、このあとの確かめる工程と直す工程が土台に掛け、直し終えてから下描き（d_draft）を 1 回だけ描き重ねる
        words = []
        adopt_old_base()   # 前の版の記録から持ち越した工程の入り口の控え（土台が base_raw にある）へ戻ってきたとき
        if (st.get("base") or {}).get("image") is None:
            # 土台が無いままアタリには入れない（前は st["base"]["image"] の TypeError で落ち、訳の分からない一時停止になった）
            raise RuntimeError("土台の絵がありません（アタリは土台の絵から始めます）")
        base_img = st["base"]["image"]
        rough = st.get("rough")
        if rough is None or rough.size != base_img.size:
            rough = pt.rough_from(base_img)
        guides, ginfo = guides_of(base_img)
        if guides is not None and guides.size != rough.size:
            guides = guides.resize(rough.size)
        st["drafted"] = False
        set_state("アタリの入り口", rough=rough, guides=guides)
        if guides is not None and ginfo is not None:
            names_ = [ag.ELEMENTS_JA.get(n, n) for n in ginfo["elements"]]
            say(f"アタリのガイドは土台の絵から起こしました（色分け: {'・'.join(names_) if names_ else '主役の形'}）")
        if st["prompt"] != prompt:   # 利用者が言葉を足したときだけ、足した物を土台に描き足す（線ではなく色の絵に描く）
            w2 = d_wear(v)
            words += w2["words"]
            rough = st.get("rough") or rough
        # 見せ方: アタリはガイドの上に描く物。色分けしたガイドを下に敷いて見せる（ガイドの色を絵そのものには混ぜない）
        display = pt.underlay(rough, guides) if guides is not None and guides.size == rough.size else None
        numbers = {"brush": rough_brush}
        if ginfo is not None:
            numbers["atari"] = {"source": ginfo["source"], "elements": sorted(ginfo["elements"]),
                                **({"unread": ginfo["unread"]} if ginfo.get("unread") else {})}
        return {"image": rough, "display": display, "words": words, "numbers": numbers,
                "idle": "アタリはラフから始めます（白紙から描かず、崩れはこのあと土台の囲みの中で直します）"}

    def draft_fit(img):
        """下描きの線が、土台の主役の形の上にラフと同じくらい乗っているか（ラフを 1 とした比）。線の絵どうしの形の重なり（塗った形の IoU）は、
        輪郭が少しでも開いていると形が埋まらずに低く出るので、線が主役の上にあるか（atari_guides.alignment）で比べる。読めなければ 1"""
        base_img = (st.get("base") or {}).get("image")
        rough = st.get("rough")
        if img is None or base_img is None or rough is None or img.size != base_img.size:
            return 1.0
        try:
            ref = ag.alignment(rough, base_img)
            return 1.0 if ref <= 0 else min(1.0, ag.alignment(img, base_img) / ref)
        except Exception:   # noqa: BLE001
            return 1.0

    def align_draft(img, ref):
        """下描きの主役がラフからずれていたら、線を捨てずに、ずれの量と倍率を線の重心と高さから測って下描きの方を動かす。
        返すのは (合わせた絵, 合ったか)"""
        if img is None or img.size != ref.size:
            return img, False
        if draft_fit(img) >= DRAFT_KEEP:
            return img, True
        import numpy as np
        ma, mb = pt.silhouette(img), pt.silhouette(ref)
        if not ma.any() or not mb.any():
            return img, False
        ya, xa = np.nonzero(ma)
        yb, xb = np.nonzero(mb)
        scale = float((yb.max() - yb.min() + 1) / max(1, ya.max() - ya.min() + 1))
        dx, dy = float(xb.mean() - xa.mean()), float(yb.mean() - ya.mean())
        from atelier.ai import phase_moves as mv
        coeffs = mv._affine(dx, dy, 0.0, scale, (float(xa.mean()), float(ya.mean())))
        moved = img.convert("RGB").transform(img.size, Image.AFFINE, coeffs, resample=Image.BICUBIC, fillcolor=pt.paper_color(img))
        if draft_fit(moved) >= DRAFT_KEEP:
            say(f"下描きの主役がラフからずれていたので、線を捨てずに下描きを動かして合わせました（{dx:+.0f}, {dy:+.0f} 画素、{scale:.2f} 倍）")
            return moved, True
        return img, False

    def part_lines_back(img, base_img, pen=False):
        """手・足・顔の枠の中で、下描き・線画の線が土台から抜いた線と合っていなければ、その枠の中の線を土台から抜き直した線に替え、
        継ぎ目をなじませる。描き重ねは指の形を変えることがあり、アタリで直した手が線の工程で崩れて色の絵に戻らなかった"""
        if img is None or base_img is None or img.size != base_img.size or not _has_face():
            return img, 0
        res = hands_of(base_img, st.get("base_tags"))
        boxes = [x["box"] for key in ("hands", "feet", "faces") for x in (res.get(key) or [])
                 if isinstance(x, dict) and x.get("box")]
        if not boxes:
            return img, 0
        ref = pt.lines_from(base_img)
        rough = st.get("rough") if st.get("rough") is not None and st["rough"].size == img.size else pt.rough_from(base_img)
        out, n_ = img, 0
        for b in boxes:
            x0, y0, x1, y1 = (int(c) for c in b)
            box = (max(0, x0), max(0, y0), min(img.width, x1), min(img.height, y1))
            if box[2] - box[0] < 4 or box[3] - box[1] < 4:
                continue
            if pt.line_kept(ref.crop(box), out.crop(box)) >= PART_LINE_KEEP:
                continue
            m = _grow(_box_mask(img.size, [box]), 2)
            new = Image.composite(ref if pen or not pt.line_like(out) else rough, out, m)
            new, _tries = seam_fix.settle(out, new, m)
            out, n_ = new, n_ + 1
        if n_:
            say(f"手・足・顔の枠の中の線が土台から抜いた線と合わなかった所（{n_} か所）を、土台から抜き直した線に替えました")
        return out, n_

    def d_draft(v):
        # 下描き: 直し終えたラフに 1 回だけ描き重ねて、アタリの線にする（候補を何枚も描いて選ばない。くじ引きになる）。
        # 主役がずれたら線を捨てずに下描きを動かして合わせ、それでも戻らなければ種は替えずに強さを下げて描き直す（ラフに近づける）。
        # どれでも戻らなければ、ラフそのものをアタリの線にする（土台と構図の合わないアタリを線画へ渡さない）
        rough = st.get("rough") or st["image"]
        base_img = st["base"]["image"]
        s = st["seed"] + v * 1000
        # 利用者がアタリの描き直しを頼んだときは、確かめで見せた今のアタリの線に描き重ねて差分だけを出す（0.1.95）。
        # ラフから描き直すと、見せたアタリの線が捨てられて別の線に替わる。主役の位置はラフで確かめる
        line_now = st.get("atari_line")
        retry = bool(st.pop("atari_retry", False)) and line_now is not None and line_now.size == rough.size
        src = line_now if retry else rough
        words, note, img = [], "", src
        s0 = steps(EARLY_STEPS)   # アタリはラフ。下描きの描き重ねも軽く描く（線画や清書と同じレベルまで仕上げない）
        try:
            if can_refine or can_line:
                tell(rough_prompt())
                words.append(rough_prompt())
                ok = False
                for strength in (REFINE,) + DRAFT_STRENGTHS:
                    stop()
                    if can_refine:   # 描き重ね（絵から絵）を先にする。線に沿って白紙から描き直すと、霞み・枠・色褪せと服の変わりが出た
                        say(f"{'今のアタリの線' if retry else '直し終えたラフ'}に描き重ねて、下描きを描いています（強さ {strength}）")
                        raw = painter.refine(rough_prompt(), s, src, strength=strength, on_step=on_step)
                    else:
                        say(f"{'今のアタリの線' if retry else 'ラフの線'}に沿って、下描きを描いています（強さ {strength}）")
                        raw = painter.paint(rough_prompt(), s, on_step=on_step, base=src, strength=min(strength + 0.15, LINE_STRENGTH), size=(w, h))
                    got_ = admit(src, keep_tone(raw, src, "下描き"), "下描き")
                    got_, ok = align_draft(got_, rough)
                    if ok:
                        img = got_
                        break
                    say(f"下描き（強さ {strength}）の主役がラフと合わないので、種は替えずに強さを下げて描き直します")
                if not ok:
                    img = src
                    note = ("下描きの主役がラフと合わないので、今のアタリの線をそのまま使います" if retry
                            else "下描きの主役がラフと合わないので、ラフをそのままアタリの線にします")
                    say(note)
            else:
                note = "この模型は描き重ねられないので、ラフをそのままアタリの線にします"
        finally:
            unsteps(s0)
        img, n_parts = part_lines_back(img, base_img)
        st["drafted"] = True
        guides = st["layers"].get("アタリ")
        display = pt.underlay(img, guides) if guides is not None and guides.size == img.size else None
        return {"image": img, "display": display, "words": words, "note": note, "numbers": {"part_lines": n_parts}}

    def d_wear(v):
        """アタリの入り口で呼ぶ。利用者が言葉を足したときだけ、足した物を土台（色の絵）の、思考の模型に聞いた置き場の中だけに描く。
        描いた囲みの中のラフは土台から抜き直す（commit_base）。線に描くと、色の絵には足した物が無いまま塗られた"""
        words = []
        if not can_fix:
            say("この模型は囲みの中だけを直せないので、足した言葉を描けません")
            return {"words": words}
        base_img = st["base"]["image"]
        added = [t.strip() for t in st["prompt"][len(prompt):].split(",") if t.strip()] if st["prompt"].startswith(prompt) else []
        mask = None
        for t in added:
            box = ask_place(t, base_img.size)
            if box is not None:
                mask = _box_mask(base_img.size, [box]) if mask is None else ImageChops.lighter(mask, _box_mask(base_img.size, [box]))
        if mask is None:
            protect = [b for b in [pt.face_box(st.get("points") or {})] if b]
            mask, _by = pt.wear_mask(base_img, protect)
        if mask is None or mask.getbbox() is None:
            return {"words": words}
        sent = st["prompt"]
        say("足した言葉を、土台の置き場の囲みの中だけに描き足しています")
        tell(sent)
        words.append(sent)
        raw = painter.redraw(sent, st["seed"] + 131 + v * 1000, base_img, mask, strength=REPAINT)
        tried = admit(base_img, _inside(keep_tone(raw, base_img, "足した言葉", mask), base_img, mask), "足した言葉")
        if tried is not base_img:
            commit_base(tried, mask, {"phase": "アタリ", "item": "足した言葉", "tool": "redraw", "amount": REPAINT})
        return {"words": words}

    def clean_lines(img, kind="gpen", base=None):
        """清書の実務: ゴミを塊そのものだけ消す。線の強弱は Gペンの画材（kind）のときだけ付ける
        （入り抜きと強弱は Gペンの線の質そのもの。鉛筆など他の画材の指定があるときは、
        その画材の線の質感のままにして強弱付けをしない）。
        base（土台・ラフ）を渡すと、出どころの規則で、土台自身のゴミ判定でゴミでなかった印
        （主役の中・線の近く・模様）は消さない。土台になかった新しい塊と、土台の汚れを
        なぞった塊は消す。
        返すのは (絵, 太らせた画素の数, 消す前のゴミの数。読めなければ None)"""
        ow = pt.outline_weight(img) if kind == "gpen" else None
        enough = ow is not None and ow >= pt.LINE_WEIGHT_LEAST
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

    def d_line_finish(v):
        """線の仕上げ: 線画の頼みのときだけ置く工程。色の工程の代わりに、線の質を上げる
        （弱い描き重ねで線を整え直し、清書をもう一度かける）。線が薄くなる描き重ねは
        採用しない。線画はスタートラインだが、線画の頼みではここが完成の質を決める"""
        img = st["image"]
        if img is None:
            return {"image": img}
        entry_img = img   # 出どころの基準（この工程に入ったときの絵）
        words = []
        if can_refine:
            say("線の仕上げをしています（色には進まず、線の質を上げます）")
            tell(gpen_prompt())
            words.append(gpen_prompt())
            raw = keep_tone(painter.refine(gpen_prompt(), st["seed"] + v * 1000, img, strength=SHINE, on_step=on_step), img, "線の仕上げ")
            ink_before, ink_after = pt.ink_share(img), pt.ink_share(raw)
            if ink_before > 0 and ink_after < ink_before * LINE_INK_KEEP:
                say("仕上げの描き重ねで線が薄くなるので、元の線のまま清書だけします")
            else:
                img = admit(img, raw, "線の仕上げ")
        say("清書しています（線の強弱を付け、ゴミを消す）")
        # 出どころの基準は、この工程に入ったときの絵（清書済みの線画）。
        # ラフのレイヤーがあればそちらが原点
        base = st["layers"].get("ラフ") or entry_img
        cleaned, hit, dust_count = clean_lines(img, clean_brush, base=base)
        return {"image": cleaned, "words": words,
                "numbers": {"pixels": hit, "dust": dust_count, "brush": clean_brush}}

    def d_lines(v):
        """線画: ラフをペンでなぞって線にする。なぞったあと清書する（線の強弱を付け、ゴミを消す）。
        前は太らせる加工だけで、線を描く工程になっていなかった（利用者の指摘）"""
        img, words = st["image"], []
        base_line = img   # ペンでなぞる前の線。なぞった絵の線が薄れたら、暗さをここから戻す
        s = st["seed"] + v * 1000
        s0 = steps(LINE_STEPS)   # 線画は少し軽く描く。時間をかけるのは清書以降
        try:
            if can_refine:
                say("ラフをペンでなぞって、線画を描いています")
                tell(pen_prompt())
                words.append(pen_prompt())
                img = admit(img, keep_tone(painter.refine(pen_prompt(), s, img, strength=REFINE, on_step=on_step), img, "線画"), "線画", skip=PEN_SKIP)
            elif can_line:
                say("ラフをペンでなぞって、線画を描いています")
                tell(pen_prompt())
                words.append(pen_prompt())
                img = admit(img, keep_tone(painter.paint(pen_prompt(), s, on_step=on_step, base=img, strength=LINE_STRENGTH, size=(w, h)), img, "線画"), "線画", skip=PEN_SKIP)
            else:
                say("この模型は描き重ねられないので、ラフのまま線を確かめます")
        finally:
            unsteps(s0)
        if base_line is not None and img is not None:
            # 線の濃さの見張り。色と明るさの見張り（keep_tone）は暗い所の下位 5% を見るので、
            # 細い線が薄くなる崩れを見逃す。濃い線の割合が土台の 6 割を切ったら、土台の線の
            # 暗さを乗せて戻す（線の無い所は変えない。線が土台に無い絵では何もしない）
            ink_before, ink_after = pt.ink_share(base_line), pt.ink_share(img)
            if ink_before > 0 and ink_after < ink_before * LINE_INK_KEEP:
                say(f"ペンなぞりで線が薄くなったので（濃い線 {ink_before:.1%} → {ink_after:.1%}）、土台の線の暗さを戻します")
                img = admit(img, pt.over_lines(img, base_line), "線画（線の暗さを戻す）")
        if img is not None and pen_brush in ("pen", "gpen"):
            img = admit(img, pt.ink_levels(img), "線画（線をそろえる）")   # ペンの線にそろえる（紙は白、線は黒、色の面は紙に戻す）。線のレイヤーは色の上に乗せるので、薄い線・灰色の紙・色の面を残さない
        # 清書: 線の強弱を付け、残ったゴミを塊そのものだけ消して、線を仕上げる。
        # 出どころの基準はなぞる前のラフ（base_line）。ラフでもゴミでなかった印は消さず、ラフの汚れをなぞった塊は消す
        say("清書しています（線の強弱を付け、ゴミを消す）")
        cleaned, hit, dust_count = clean_lines(img, clean_brush, base=base_line)
        if strong_lines and (st.get("base") or {}).get("image") is not None:
            # 線を残す画風・線画で終わる頼みでは、線が完成の一部。手・足・顔の枠の中の線が土台から抜いた線と合っていなければ、
            # 枠の中だけを土台から抜き直した線に替える（ペンなぞりが指の形を変えても、形は直さず線だけを土台に合わせる）
            cleaned = admit(cleaned, part_lines_back(cleaned, st["base"]["image"], pen=True)[0], "線画（手・足・顔の線）")
        # 表示用の合成: ラフのレイヤーがあれば、薄くして線の下に敷く。返す絵（検品と
        # 次の工程の土台）は線のレイヤーそのもの。工程の絵だけが合成になる。
        # 下に敷くラフは、ゴミだけ消した写しを使う。清書まで終わった工程の絵に
        # ラフのゴミの影が写ると、消えていないように見える（ラフのレイヤー自体は残す）
        display = None
        rough = st["layers"].get("ラフ")
        if rough is not None and rough.size == cleaned.size:
            under = rough
            rmask = pt.dust_mask(rough)
            if rmask is not None and rmask.getextrema()[1] != 0:
                under = pt.erase_fill(rough, rmask)   # 門の外: 見せるための下敷きだけに使う（次の工程へは渡さない）
            display = pt.underlay(cleaned, under)
        return {"image": cleaned, "display": display, "words": words,
                "numbers": {"pixels": hit, "dust": dust_count, "brush": pen_brush, "clean_brush": clean_brush}}

    def d_base(v):
        """下塗り。線の工程までは色を付けないので、ここで初めて色をのせる。
        色は「下塗り」レイヤーに置き、清書は別に保存する。線を強調する画風では、清書の線を色の上に残す。
        keep_tone は掛けない。pt.guard は色を土台（線の絵）に合わせて戻すので、せっかくのせた色が消える。
        途中の絵（on_preview）は渡さない。色をのせた絵がそのまま工程の絵になるので、途中の絵と工程の絵が同じになり、同じ絵を続けて出すことになる"""
        img, words = st["image"], []
        s = st["seed"] + v * 1000
        color = None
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
        if can_refine:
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
            dark = (np.asarray(pt.luminance(color)) < 80) | (np.asarray(pt.luminance(flat)) < 80)   # 線を消す向きも、線を太らせる向きも止める
            fa[dark] = ca[dark]
            flat = _Image.fromarray(fa)
            if pt.grain(flat) < pt.grain(color):
                say("下塗りの色に粒が出たので、面の色に寄せて平らにします（下塗りはベタ塗り）")
                color = admit(color, flat, "下塗り（粒を平らにする）")
        line = pt.whiten_paper(st["layers"].get("清書") or img)
        numbers = {}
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
            return {"image": out, "words": words, "numbers": {"layers": list(st["layers"]), **numbers}}
        if strong_lines and pt.line_like(line):
            # 色の絵が自分で描いた線は消してから乗せる。乗算の合成は色の暗さを消せず、
            # 色の線が残ると清書の線と合わさった太さになって、下塗りで線が太く壊れる。
            # 線は清書レイヤーだけが持ち、下塗りレイヤーは色だけにする
            color = pt.strip_own_lines(color, line)
            out = admit(color, pt.over_lines(color, line), "下塗り（線を乗せる）", skip=LINE_SKIP)
        else:
            if strong_lines:
                say("線の土台が線画らしくないため、色の絵をそのまま使います（線レイヤーは残してあります）")
            out = color
        st["layers"]["下塗り"] = color
        for lname, limg in st["layers"].items():   # レイヤーはファイルにも残す（表示には出さない。あとで線画が残っているか確かめられる）
            limg.save(keep / f"layer-{4 + 1:02d}-{lname}.png")
        return {"image": out, "words": words,
                "numbers": {"layers": list(st["layers"]), **numbers}}

    def d_shadow(v):
        img, lit = st["image"], st.get("light") or {}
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

    TONE_WORDS = ("網点", "トーン", "screentone", "halftone")

    def tone_pattern(img):
        """頼みに網点・トーンがあれば、影の側に網点の柄を道具で入れる（漫画のトーン）。
        頼みに無い柄は入れない。光の向きが読めなければ入れない。返すのは (絵, 入れたか)"""
        if not any(w in st["prompt"] for w in TONE_WORDS):
            return img, False
        lit = st.get("light") or {}
        mask = pt.shadow_side_mask(img, lit) if lit.get("readable") else None
        if mask is None:
            return img, False
        out = dt.pattern_fill(img, mask, kind="halftone", fg=(40, 40, 40), scale=10)
        say("頼みの網点を、影の側に道具で入れています")
        return pt.keep_clean(img, out, pt.face_box(st.get("points") or {})), True

    def detail_parts(img):
        """ディテールで描き込む部位の囲み。返すのは (名前, L の囲み) の並び。読めた部位だけを返す（読めない部位は描かない）。
        部位分け（pt.parts）が読めれば、その札ごと（髪、上着、腕、持ち物など。atari_guides の部位の名前でまとめる）の画素を
        2 画素広げた所。手・足の検品の枠（手 1、足 1）も足す。顔と目は描き込まない（顔は汚れの門で守る所。顔の崩れは
        ディテールの「確かめる 顔」の直しが囲みの中だけを直す）"""
        import numpy as np
        out = []
        seg = pt.parts(img)
        if seg is not None:
            groups: dict = {}
            for lab in np.unique(seg).tolist():
                el = ag._LABEL_TO_ELEMENT.get(int(lab))
                if el is not None:
                    groups.setdefault(el, []).append(int(lab))
            for el, labs in groups.items():
                a_ = np.isin(seg, labs)
                if el != "face" and a_.any():
                    out.append((ag.ELEMENTS_JA.get(el, el), _grow(_to_l(a_), 2)))
        if _has_face():
            res = hands_of(img, st.get("base_tags"))
            subj = _person(img)   # 主役の絵に全く重ならない枠は誤検出（背景に手を描き込まない。直しの枠と同じ見分け）
            if subj is not None and subj.mean() > GROW_MOST:
                subj = None   # 主役が絵の大半を覆って切り分けられないときは見分けない
            for key, name in (("hands", "手"), ("feet", "足")):
                boxes = [x["box"] for x in (res.get(key) or []) if isinstance(x, dict) and x.get("box")]
                if subj is not None:
                    boxes = [b for b in boxes if subj[max(0, int(b[1])):max(0, int(b[3])), max(0, int(b[0])):max(0, int(b[2]))].any()]
                for k_, bx in enumerate(boxes, 1):
                    out.append((f"{name} {k_}" if len(boxes) > 1 else name, _box_mask(img.size, [tuple(bx)])))
        return [(n_, m_) for n_, m_ in out if m_.getbbox()]

    def detail_pass(img, seed):
        """ディテールの描き込み。返すのは (絵, 採った部位の名前の並び, 採らなかった部位と訳の並び, 模型を呼んだか)。
        読めた部位ごとに、囲みの中だけを頼みの言葉（phase_prompt）で弱い強さ（SHINE）・割らない歩数で描き込み、汚れの門を通った物だけ採る。
        前は絵全体を描き重ね、頼んでいない質感の言葉を足したときには斑点を撒いた。今は部位の囲みの外を 1 画素も変えず、門は部位の所で測る:
        色と明るさの見張り（keep_tone）、影や濃い細部の潰れ、質感の潰れ、増えた斑点・ブツブツ（restore_new_marks で境目未満の点も戻す）、
        線と顔の枠を守る keep_clean、最後に門（admit）"""
        if not can_fix:
            return img, [], ["この模型は囲みの中だけを描けないので、部位ごとの描き込みはできません"], False
        parts = detail_parts(img)
        if not parts:
            return img, [], ["描き込む部位（部位分け、手・足の枠）を読めませんでした"], False
        words = phase_prompt(8)
        say("ディテールを部位ごとに描き込んでいます（" + "、".join(n_ for n_, _m in parts) + "。囲みの中だけを頼みの言葉で弱く描き、線は前の絵のまま）")
        tell(words)
        cur, taken, left = img, [], []
        face_box = pt.face_box(st.get("points") or {})
        for k_, (name, m) in enumerate(parts):
            stop()
            s0 = steps(stage_steps(8))
            try:
                raw = painter.redraw(words, seed + 131 * (k_ + 1), cur, m, strength=SHINE, clean=False, on_step=on_step)
            finally:
                unsteps(s0)
            if raw is None or raw.size != cur.size:
                left.append(f"{name}: 模型が描いた絵を返しませんでした")
                continue
            tried = _inside(raw, cur, m)
            n_tones = len(tones)
            tried = keep_tone(tried, cur, f"ディテール（{name}）", m)
            if tried is cur or (len(tones) > n_tones and tones[-1].get("kept_ref")):
                left.append(f"{name}: 色と明るさが前の絵から崩れる")
                continue
            box = m.getbbox()
            before_c, after_c = cur.crop(box), tried.crop(box)
            tb, ta = pt.tone(before_c), pt.tone(after_c)
            if ta["contrast"] < tb["contrast"] * TONE_CRUSH or ta["dark"] > tb["dark"] + 25:
                left.append(f"{name}: 影や濃い細部が潰れる")
                continue
            db, da = pt.detail_density(before_c), pt.detail_density(after_c)
            if (db.get("readable") and da.get("readable")
                    and (da["density"] < db["density"] * DETAIL_CRUSH or da["sharp"] < db["sharp"] * DETAIL_CRUSH)):
                left.append(f"{name}: 質感が潰れる（ぼやける）")
                continue
            if pt.new_specks(cur, tried) > SPECKS_MOST or pt.new_bumps(cur, tried) > SPECKS_MOST:
                left.append(f"{name}: 斑点やブツブツが増える")
                continue
            tried = pt.restore_new_marks(cur, tried)   # 境目未満の新しい点も、前の絵の色に戻す
            tried = pt.keep_clean(cur, tried, face_box)
            gated = admit(cur, tried, f"ディテール（{name}）")
            if gated is cur:
                left.append(f"{name}: 前の絵より汚れる")
                continue
            if (diff(cur, gated, m)["inside"] or 0) < DIFF_MIN:
                left.append(f"{name}: 描き込んでも絵がほとんど変わらない")
                continue
            cur = gated
            taken.append(name)
        return cur, taken, left, True

    def d_detail(v):
        """ディテール: 前の工程の絵に、読めた部位ごとに囲みの中だけを頼みの言葉で描き込む（detail_pass）。線は前の絵のまま残し、
        前より汚れる描き込みは採らない。描き込みが 1 つも採られなかったときは、その訳を知らせる（「足す物はありません」で通さない）。
        頼みに網点・トーンがあれば、描き込んだ後に影の側へ柄を入れる"""
        img = st["image"]
        if img is None:
            return {"image": img}
        out, taken, left, called = detail_pass(img, st["seed"] + v * 1000)
        if taken:
            say("ディテールを描き込みました（" + "、".join(taken) + "）" + ("。採らなかった部位: " + "、".join(left) if left else ""))
        elif left:
            say("ディテールの描き込みを 1 つも採りませんでした（" + "、".join(left) + "）")
        out, toned = tone_pattern(out)
        # 汚れの見張りの基準。描き込んだ分は detail_pass の中で入り口の絵と比べたので、入り口の絵にする。
        # 頼みの網点を入れたときは入れた後の絵にする（頼んだ柄を汚れと数えて戻さない）
        st["detail_entry"] = out if toned else img
        # 頼みの網点は利用者が頼んだ柄。点の柄は物差しでは斑点に見えるので、工程の出口の門では比べない
        return {"image": out, "words": [phase_prompt(8)] if called else [],   # 採らなかった回も、模型に渡した言葉は残す
                "numbers": {"detail": pt.detail_density(out).get("density"), "detail_taken": taken, "detail_left": left},
                "gate": not toned, "local_change": bool(taken),
                "idle": None if (taken or toned) else "ディテールの描き込みを採りませんでした（" + "、".join(left) + "）"}

    def draws(i):
        return i in DRAWS or (line_art and i == 4)   # 線の仕上げも描く工程

    drawer = {1: d_thumbs, 2: d_atari, 3: d_lines, 4: d_base, 6: d_shadow, 8: d_detail}
    if line_art:
        drawer[4] = d_line_finish   # 下塗りの代わりに線の仕上げ

    # 測る。どれも {"flaws", "numbers", "readable", "regions", "eyes", "missing", "show", "note"} を返す。描かない
    def m_purpose(img):
        tags = [t.strip() for t in st["prompt"].split(",") if t.strip()]
        return {"flaws": [] if tags else ["頼みが空です"], "numbers": {"words": len(tags), "main": tags[0] if tags else ""}, "readable": True}

    def _say_inventory(inv_names):
        """棚卸しで見つけた頼んでいない物を、ラフ画の段階で件数と名前を知らせる。
        ラフ画では崩れに数えない（判定と直しはアタリ）。見つけた物を黙って通さないための知らせ"""
        if inv_names:
            say(f"ラフ画: 棚卸しで頼んでいない物が {len(inv_names)} 件あります（{'、'.join(inv_names[:5])}）。"
                "この段階では数えて知らせるだけで、判定と直しはアタリで行います")

    def _say_unexplained(at, regions):
        """説明の付かない領域を、件数で知らせる。崩れには数えず、描き直しも、枠を埋める直しもしない。
        腕と胴の間の背景のような描けている所も拾う検品で、崩れにすると正しい絵を描き直させ、
        埋めると抱えた持ち物や腕の縁まで消した。黙って捨てずに、利用者が確かめられるよう知らせる"""
        if regions:
            say(f"{at}: 説明の付かない領域が {len(regions)} か所あります。腕と胴の間の背景も拾う検品なので、"
                "崩れには数えず、描き直しも直しもしません（記録に残します）")
    told_missing: set = set()

    def tell_broken(reasons) -> list[str]:
        """検品の故障（部品が無い・例外で読めない検品）の訳のうち、まだ知らせていない物を返し、知らせた物として覚える。
        同じ訳は 1 枚の描画の間に 1 度だけ知らせる。部品が無い検品は、土台・ラフ画・アタリ・仕上げのどこで測っても
        同じ訳で読めないので、覚えないと工程ごとに同じ知らせが並び、1 つの知らせの中にも同じ訳が測った回数だけ並んだ"""
        new = [r for r in dict.fromkeys(reasons) if r not in told_missing]
        told_missing.update(new)
        return new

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

    def m_shape(img, line=False, thumb=False, parts=True):
        """形・構図・数を全部測る（人数、描かれていない物、頼んでいない物、画角、画面の重さ、重心、等身、位置ずれ、骨組みの比、手・足・顔）。
        parts を偽にすると、手・足・顔の細部（指の数、手の形、顔の崩れ、目の高さ）を測らない。ラフ画とアタリは大きな形だけを見る
        （手・足・顔は線画で確かめて囲みの中だけ直し、ディテールと仕上げでもう一度確かめて直す。利用者の決まり、2026-12-05）。
        ラフ画とアタリ（line=False）は土台（色の絵）で測る。ラフ画とアタリの線の絵は小さく粗く、手の指や体の点を読めない
        （検証 46162261285 のラフで手 2 つとも読めない）。直しの道具が使う場所と量（枠、重心のずれ、等身の値、外れた骨）も返す。
        線画（line=True）は今どおり線の絵で体を測り、手・足の指は、形のそろった土台で測る（線の絵からは指を読めない）"""
        base_img = (st.get("base") or {}).get("image")
        tgt = img if line or base_img is None else base_img
        req = checks.request(tgt, st["prompt"])
        st["kind"] = subject_kind(st["prompt"], req)
        miss, extra = _missing(req, lineart=line), _extra(req)
        dups, fic, inv = _duplicates(req), _fictional(req), _inventory(req)
        # 全量棚卸し（見張り表に無い頼んでいない物）は、ラフ画では数えて知らせるだけにし、崩れとして数えるのはアタリからにする
        # （0.1.97 で土台・ラフ画にも効かせた分を戻した。ラフ画で崩れにすると、判定より先に流れが止まった）
        flaws = _people(req) + miss + extra + dups + fic + ([] if thumb else inv)
        numbers = {"missing": len(miss), "extra": len(extra), "duplicates": len(dups), "fictional": len(fic), "inventory": len(inv)}
        # ラフ画で土台から読めなかった項目は、その場で残った崩れにせず名前だけを残し、アタリで必ず測る
        # （0.1.105 で残った崩れにしたら、土台で読めない項目があるたびに流れが止まり、アタリまで進まなくなった）
        unread_names = [] if req.get("readable") else ["頼んだ物"]
        if thumb:
            _say_inventory(list(req.get("inventory") or []) if req.get("readable") else [])
            numbers["unread"] = unread_names
        if st["prompt"] != prompt and not can_fix:
            flaws.append("追加指示を反映できません（この模型は描き直し不可）")
        regions = []
        tilt_h = None
        hz = pt.horizon(tgt)
        if hz.get("readable"):
            numbers["horizon_tilt"] = hz["tilt"]
            if abs(hz["tilt"]) > pt.HORIZON_TILT_MOST:
                flaws.append(f"地平線が傾いている（{hz['tilt']} 度）")
                tilt_h = hz["tilt"]
        flaws += _background_flaws(st["prompt"], req)
        sc_unread = False
        if st["kind"] != "person":   # 人物以外の題材の検品（建物の縦線・窓・消失点、空と地面、車輪・足・物の数、文字、模様）
            from atelier.qc import subject_check
            sc = subject_check.phase_flaws(tgt, st["prompt"], req)
            flaws += sc["flaws"]
            regions += sc.get("regions", [])
            numbers.update(sc["numbers"])
            sc_unread = _subject_unreadable(sc)
        det = pt.detached(tgt)
        if det.get("readable"):
            numbers["detached"] = det["count"]
            if det["count"]:
                flaws.append(f"体から離れている物がある（{det['count']} 個）")
                regions += [(b, "part") for b in det["boxes"]]
        wt = subject_weight(tgt)
        numbers.update({"weight_x": wt["weight_x"], "weight_cx": wt.get("cx")})
        if wt["weight_x"] > pt.WEIGHT_MOST:
            flaws.append("画面の重さが片寄っている")
        if _kind() == "object":
            # 物・風景・人型でないロボットは、顔・目・足を見る模型は使わない
            # hopeless は部品が無くて読めない検品（measure が読めない訳に入れる。絵を直しても読めない）
            return {"flaws": flaws, "regions": regions, "numbers": numbers, "hopeless": _parts_hopeless("object", req),
                    "missing": list(req.get("missing", [])) if req.get("readable") else [],
                    "fictional": list(req.get("fictional", [])) if req.get("readable") else [],
                    "duplicates": list(req.get("duplicates", [])) if req.get("readable") else [],
                    "extra_things": _extra_things(req),
                    "people_read": list(req.get("people", [])) if req.get("readable") else [],
                    "tilt": tilt_h, "readable": bool(req.get("readable")) and not sc_unread}
        # 顔・目・足がある物（人・動物・人型ロボット・架空の生き物）は、重心と顔・目・足を見る
        pc = checks.points(tgt)
        pts = dict(pc.get("points") or {}) if pc.get("readable") else {}
        bal = pt.balance(tgt)
        if bal.get("readable"):
            numbers["balance"] = bal["balance"]
            if bal["balance"] > pt.BALANCE_MOST:
                flaws.append(f"重心が足の上に無い（{bal['balance']}）")
        # 手・足の指は、色の無い線の絵では読めない。形のそろった土台（色の絵）で測る。読めない物は崩れのまま。
        # 手・足・顔を見ない工程（ラフ画・アタリ）は、手の検品の模型を呼ばない（見ていないだけなので、崩れも枠も出さない）
        res = hands_of(base_img if base_img is not None and base_img.size == tgt.size else tgt,
                       st.get("base_tags") if line else req.get("read")) if parts else \
            {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}
        faces = res.get("faces") or []
        if faces and faces[0].get("box"):
            st["face_box"] = faces[0]["box"]
        tilt = pt.eye_tilt(pts)
        if _is_person():
            # 等身は全身が写っているときだけ測れる（足首の点が無い構図では人物の高さそのものが写っていない）
            full = "left_ankle" in pts and "right_ankle" in pts
            hd = pt.heads(pts, bal.get("height", 0)) if bal.get("readable") and full else None
            if hd is not None and not (pt.HEADS[0] <= hd <= pt.HEADS[1]):
                flaws.append(f"等身が外れている（{hd}）")
            pz, bd = checks.pose(tgt), checks.body(tgt, st["prompt"], tags=req.get("read"))   # タグは頼んだ物の検品が読んだ物を使い回す
            chains = list(pz.get("chains") or []) if pz.get("readable") else []
            # 同じ骨の崩れが骨組みの検品と体の検品の両方から来たら 1 つにまとめる（2 つに数えると、重さも 2 倍になった）
            seen_chains = {c["chain"] for c in chains}
            body_bad = [f for f in (bd.get("bad", []) if bd.get("readable") else [])
                        if not any(str(ch) in str(f) for ch in seen_chains)]
            flaws += (list(pz.get("bad", [])) if pz.get("readable") else []) + body_bad
            flaws += list(res.get("bad", []))
            regions += list(handcheck.bad_regions(res))
            unread_names += [n for n, ok in (("手・足・顔", res.get("readable")), ("骨組みの比", pz.get("readable")),
                                             ("体の形", bd.get("readable"))) if not ok]
            if bd.get("readable"):
                # 説明の付かない領域は件数を記録して知らせるだけにする。枠は直しに渡さない（崩れに数えない訳は _say_unexplained）
                unx = (bd.get("unexplained") or {}).get("regions") or []
                numbers["unexplained"] = len(unx)
                _say_unexplained("ラフ画" if thumb else "線画" if line else "アタリ", unx)
            numbers.update({"heads": hd, "points": len(pts), "bones": [c["ratio"] for c in chains if c.get("ratio")],
                            "chains": chains, "feet_x": bal.get("feet_x"), "feet_y": bal.get("feet_y")})
            if not bd.get("readable") and bd.get("reason"):
                numbers["body_reason"] = bd["reason"]   # 体の検品が読めなかった訳（「検品できませんでした」だけでは原因を追えなかった）
            # 骨組みを重ねた確かめの絵は、測った絵の上に描かれる。土台（色の絵）を測ったときは残さない（土台は画面にも工程の絵にも出さない）
            show = pz.get("map") if tgt is img else None
            note = "" if pz.get("readable") else pz.get("reason", "骨組みを読めませんでした")
            readable = bool(req.get("readable")) and bool(bal.get("readable")) and bool(pz.get("readable")) and bool(bd.get("readable")) \
                and bool(res.get("readable")) and bool(pc.get("readable"))
        else:
            # 動物・人型ロボット・架空の生き物は、顔・目・足だけを見る。人の手の指・服・等身・骨組みの比は使わない
            # 顔・足の模型が読めたかどうかで、読めたことにする（手の模型は人専用で、動物には手が無いので読めなくて当たり前）
            face_ok = _face_ok(res) or not parts   # 顔・足を見ない工程は、顔・足の模型が読めたかで読めたことを決めない
            if not face_ok:
                unread_names.append("手・足・顔")
            flaws += _face_bad(res) if parts else []
            regions += [(b, k) for b, k in handcheck.bad_regions(res) if k in ("foot", "face")]
            numbers.update({"points": len(pts)})
            show, note = None, ""
            readable = bool(req.get("readable")) and bool(bal.get("readable")) and face_ok
        if parts and tilt is not None and tilt > pt.EYE_TILT:
            flaws.append(f"左右の目の高さがずれている（{tilt}）")
            eb = eye_box_of(pts)
            if eb:
                regions.append((eb, "face"))   # 顔の外にある目もあるので、顔の枠ではなく目の点の枠で囲む
        st["points"], st["height"] = pts, bal.get("height", 0)
        numbers.update({"eye_tilt": tilt, "bad": len(res.get("bad", []))})
        return {"flaws": flaws, "regions": regions, "numbers": numbers, "show": show, "hopeless": _parts_hopeless(_kind(), req, res),
                "missing": list(req.get("missing", [])) if req.get("readable") else [],
                "fictional": list(req.get("fictional", [])) if req.get("readable") else [],
                "duplicates": list(req.get("duplicates", [])) if req.get("readable") else [],
                "extra_things": _extra_things(req),
                "people_read": list(req.get("people", [])) if req.get("readable") else [],
                "note": note, "tilt": tilt_h, "readable": readable and not sc_unread,
                # 手・足・顔の検品が読めたか（測らない工程は読めたことにする）。線画は体の検品が読めなくても線の項目は読めたことにするが、
                # 手・足・顔は線画で直す項目なので、読めなければ読めない崩れとして直す（m_lines）
                "parts_readable": (bool(res.get("readable")) if _is_person() else face_ok) if parts else True,
                "unread_boxes": _unread_boxes(res) if parts else []}

    def _unread_boxes(res):
        """手・足・顔の検品が読めなかったときの、読めなかった部位の枠と種類（線画から後の「読めるか」の直しの囲み）。
        検品の枠が出ていればそれ、無ければ体の点の周りに作った部位の大きさの枠。読めたときは空"""
        if res.get("readable"):
            return []
        out = [(list(h["box"]), kind) for key, kind in (("hands", "hand"), ("feet", "foot"), ("faces", "face"))
               for h in (res.get(key) or []) if isinstance(h, dict) and h.get("box")]
        if not out:
            out = [(list(b), k_) for k_ in ("hand", "foot", "face") for b in pt.part_boxes_from_points(st.get("points") or {}, k_)]
        return out

    def subject_weight(img):
        """画面の重さ: 主役の形の重心が真ん中からどれだけ外れているか（幅の割合）。主役の形が読めない・絵の大半を覆う
        （背景まで主役と読んだ）ときは、土台から抜いた線の暗さの重心で測る（前はラフの暗さだけで測り、土台の主役とずれた）"""
        try:
            m = pt.subject_mask(img)
        except Exception:   # noqa: BLE001
            m = None
        if m is not None and m.any() and m.mean() <= GROW_MOST:
            import numpy as np
            ys, xs = np.nonzero(m)
            cx = float(xs.mean()) / img.width
            return {"weight_x": round(abs(cx - 0.5), 3), "cx": round(cx, 3)}
        wt = pt.thumb_weight(pt.rough_from(img) if not pt.line_like(img) else img)
        return {"weight_x": wt["weight_x"], "cx": wt.get("cx")}

    def eye_box_of(pts):
        """左右の目の点の枠（目の距離の半分だけ広げる）。目の点が無ければ None"""
        if "left_eye" not in pts or "right_eye" not in pts:
            return None
        (lx, ly), (rx, ry) = pts["left_eye"][:2], pts["right_eye"][:2]
        d = max(4.0, abs(rx - lx)) / 2
        return [int(min(lx, rx) - d), int(min(ly, ry) - d), int(max(lx, rx) + d) + 1, int(max(ly, ry) + d) + 1]

    def m_thumbs(img, req=None):
        """ラフ画の確かめ。形・構図・数を全部、同じ構図の土台（色の絵）で測る（測るだけで直さない。崩れはアタリで確かめる物の一覧に入れる）。
        土台で読めなかった項目はラフ画の段階では残った崩れにしない（アタリで必ず測る）。THUMB_SHAPE を切った試験では、
        数えた件数を記録に残すだけにする（形はアタリで同じ物を測る）"""
        if only_draw or not THUMB_SHAPE:
            req = checks.request(img, st["prompt"]) if req is None else req
            inv = list(req.get("inventory") or []) if req.get("readable") else []
            _say_inventory(inv)
            return {"flaws": [], "regions": [], "numbers": {"inventory": len(inv)}, "readable": bool(req.get("readable")), "hopeless": []}
        return m_shape(img, thumb=True, parts=False)

    def m_atari(img):
        """アタリの確かめ。形・構図・数は土台で測る（直すのは土台）。下描きのあとは、下描き（線の絵）で読める物（主役のずれ、欠片）も測る。
        手・足・顔の細部はアタリでは確かめない（線画で確かめて直す）"""
        got = m_shape(img, parts=False)
        if st.get("drafted") and st.get("rough") is not None and img is not None and img.size == st["rough"].size:
            more = []
            ov = draft_fit(img)
            got["numbers"]["draft_fit"] = round(ov, 3)
            if ov < DRAFT_KEEP:
                more.append(f"下描きのずれ: 線が土台の主役の形に乗っていない（ラフとの比 {ov:.2f}）")
            n_bits = draft_bits(img)
            got["numbers"]["draft_bits"] = n_bits
            if n_bits:
                more.append(f"下描きの欠片がある（{n_bits} 個）")
            got["flaws"] = list(got["flaws"]) + more
        return got

    def draft_bits(img):
        """下描きが出した小さい欠片の数（ラフに無かった、体から離れた小さい塊）。土台の位置ずれとは別に数える"""
        import numpy as np
        m = pt.detached_erasure_mask(img)
        if m is None:
            return 0
        a = np.asarray(m.convert("L")) > 0
        r = pt.detached_erasure_mask(st["rough"]) if st.get("rough") is not None else None
        if r is not None:
            a &= ~_grow_bool(np.asarray(r.convert("L")) > 0, 3)
        if not a.any():
            return 0
        from scipy import ndimage
        return int(ndimage.label(a)[1])

    def m_lines(img):
        m = pt.lines(img)
        flaws = []
        regions = []
        if m.get("readable"):
            if m["gap"] > pt.LINE_GAP_MOST:
                flaws.append(f"外の輪郭が途切れている（{m['gap']}）")
            if m.get("max_gap", 0) > pt.LINE_MAX_GAP_MOST:
                flaws.append(f"線が途中でずれている（途切れが {m['max_gap']}）")
            if m.get("weight") is not None and m["weight"] < pt.LINE_WEIGHT_LEAST:
                flaws.append("線の強弱が無い（外の輪郭が細く薄い）")
        d = pt.dust(img, base=st["layers"].get("ラフ"))   # 出どころの規則: ラフでもゴミでなかった印は数えず、ラフの汚れをなぞった塊は数える（清書の消し方と物差しをそろえる）
        if d.get("readable") and d["count"]:
            flaws.append(f"ゴミがある（{d['count']} 個）")
            regions += [(b, "dust") for b in d["boxes"]]
        # パーツの検品は清書（この工程）までに済ませる（利用者の設計、2026-11-26）。
        # 線だけを測ると、アタリから持ち越した手・顔・頼んだ物の崩れが、測ってもいないのに
        # 「この工程の確かめで消えた」として外れてしまう。体の検品も同じ絵で測る
        body = m_shape(img, line=True)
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
                "note": body.get("note", ""), "tilt": body.get("tilt"), "unread": unread, "hopeless": body.get("hopeless"),
                "unread_boxes": body.get("unread_boxes") or [],
                # 手・足・顔は線画で確かめて直す項目（PART_PHASES）。読めない手を「崩れなし」にせず、読めない崩れとして直す
                "readable": bool(m.get("readable")) and bool(body.get("parts_readable", True))}

    def coat_colors(img):
        """人物（紙でない所）の 2% 以上を占める色の数。紙でない所が少なければ None"""
        import numpy as np
        m = pt.silhouette(img)
        if m.sum() < 50:
            return None
        q = img.convert("RGB").quantize(colors=32, method=Image.MEDIANCUT)
        a = np.asarray(q)[m]
        counts = np.bincount(a.ravel(), minlength=32) / max(a.size, 1)
        return int((counts >= 0.02).sum())

    def coat_blotches(img):
        eyes = pt.eye_boxes_on(img, st.get("points") or {})
        return pt.blotch_mask(img, protect_boxes=eyes)

    def coat_new_blotches(img):
        """下塗りの斑点のうち、土台には無かった物だけの囲みと数。土台が初めから持っている斑点は
        検品でも崩れに数えない（coat_base の分は差し引く）ので、直しでも消さない。
        土台と重なる斑点を消すと、土台の質感まで消して絵を変える"""
        base_img = (st.get("base") or {}).get("image")
        eyes = pt.eye_boxes_on(img, st.get("points") or {})
        return pt.new_blotch_mask(img, base_img, protect_boxes=eyes)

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
        base_img = (st.get("base") or {}).get("image")
        # 色が乗ったかは、土台で色の付いていた所で測る。土台でも白・黒・銀・灰の所は頼んで描いた無彩色で、色の抜けではない
        colored = pt.colored_share(img, base_img)
        # 色を付けない頼み（灰色の陰影で描く白黒）だけ、色の付いた所の少なさを崩れにしない。lineart は入れない:
        # 線画の頼みは色の工程に来ず、ここに来る lineart は作風「アニメ」の clean lineart（色を付ける頼み）なので、入れると検品が飛ぶ
        mono = any(w in st["prompt"].lower() for w in ("monochrome", "greyscale", "grayscale", "白黒", "モノクロ"))
        p = pt.parts(img)
        flaws = [f"色が散っている（{colors} 色）"] if colors > max(COLORS_MOST, ref["colors"]) else []
        regions = []
        b = pt.bleed(img)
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
                where = "土台で色の付いていた所のうち色の付いた所" if base_img is not None and base_img.size == img.size else "主役のうち色の付いた所"
                flaws.append(f"色が付いていない（{where} {colored}）")
        _bm, blotches = coat_blotches(img)
        if ref["colors"] or ref["blotches"] or ref["uncolored"]:
            numbers["base"] = dict(ref)   # 土台が初めから持っている分（この分は崩れに数えない）
        if blotches > ref["blotches"]:
            flaws.append(f"色に斑点がある（{blotches} 個）")   # 粒の物差し（grain）では塊の斑点は測れない。平らにした絵と比べて測る
            numbers["blotches"] = blotches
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
        cl = pt.catchlights(img, pts)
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
        regions = []
        if _has_face():
            # 手・足・顔は、線画で直したあとも色の段階でもう一度確かめて囲みの中だけ直す（利用者の決まり、2026-12-05）。
            # 測るのは今の色の絵そのもの（線画の工程と違い、色の絵からは指を読める）
            res = hands_of(img, st.get("base_tags"))
            # 部品が無くて読めない検品（絵を直しても読めない）。訳は前の工程（線画）で 1 度知らせたので、ここの訳には繰り返さない
            hopeless = _parts_hopeless(_kind(), {}, res)
            if _is_person():
                flaws += list(res.get("bad", []))
                regions += list(handcheck.bad_regions(res))
                if not res.get("readable"):
                    unread["手"] = "手・足・顔の検品が読めません" if hopeless else str(res.get("reason") or "手・足・顔の検品が読めません")
            else:
                flaws += _face_bad(res)
                regions += [(b, k) for b, k in handcheck.bad_regions(res) if k in ("foot", "face")]
                if not _face_ok(res):
                    unread["顔"] = "顔・足の検品が読めません"
            numbers["bad"] = len(res.get("bad", []))
            unread_boxes = _unread_boxes(res)
        else:
            unread_boxes, hopeless = [], []
        # 読めたかは、この工程の項目（増えた汚れ）を測れたかで決める。質感の量・影・ゴミは記録だけの数字。
        # 手・足・顔が読めないときは、訳を項目ごとの unread に残し、読めない崩れとして直す（線画と同じ。読めない手を「崩れなし」にしない）
        return {"flaws": flaws, "regions": regions, "numbers": numbers, "unread": unread, "unread_boxes": unread_boxes,
                "hopeless": hopeless, "readable": not ({"ディテール", "手", "顔"} & set(unread))}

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
        if not pf.wants_text(st["prompt"]):
            tx = pf.stray_text(img)
            if tx.get("readable") and tx["boxes"]:
                flaws.append(f"署名のような崩れた文字がある（{len(tx['boxes'])} 行）")
                regions += [(b, "text") for b in tx["boxes"]]
                numbers["text_rows"] = len(tx["boxes"])
        sk = pf.edge_streaks(img)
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
            ec = pf.eye_colors(img, pts or {})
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
        why_req = req.get("reason", "頼んだ物の検品が読めません")
        req_unread = {} if req.get("readable") else {"描かれていない物": why_req, "頼んでいない物": why_req}   # 頼んだ物の検品の 2 つの項目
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
            if _has_word(low, CAR_WORDS):
                tr = pt.tire_roundness(img)
                if tr.get("readable"):
                    numbers["tire_cv"] = tr["worst"]
                    for t in tr.get("tires", []):
                        if t["cv"] > pt.TIRE_CV_MOST:
                            flaws.append(f"タイヤが丸くない（変動 {t['cv']}）")
                            regions.append((t["box"], "tire"))
                sy = pt.symmetry(img)
                if sy.get("readable"):
                    numbers["sym_iou"] = sy["iou"]
                    if sy.get("tire_ratio") is not None and sy["tire_ratio"] > pt.TIRE_PAIR_RATIO_MOST:
                        flaws.append(f"左右のタイヤの大きさが違う（比 {sy['tire_ratio']}）")
                        regions.append((sy["small_box"], "tire"))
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
                    "unmeasured": sq,
                    "hopeless": _parts_hopeless("object", req)}   # 部品が無くて読めない検品（measure が読めない訳に入れる）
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
                    "readable": bool(res.get("readable")) and bool(body.get("readable")) and bool(pz.get("readable")) and bool(pts)
                    and bool(sv.get("readable")) and bool(fv.get("readable")) and bool(req.get("readable")),
                    "hopeless": _parts_hopeless("person", req, res)}   # 部品が無くて読めない検品（measure が読めない訳に入れる）
        # 動物・人型ロボット・架空の生き物は、顔・足の模型が読めたかどうかで、読めたことにする。人の体の点は要らない
        face_ok = _face_ok(res)
        return {"flaws": flaws, "regions": regions, "numbers": numbers, "unread": {**su, **req_unread}, "unmeasured": sq,
                "missing": req_missing, "fictional": req_fictional,
                "readable": bool(sv.get("readable")) and face_ok and bool(req.get("readable")),
                "hopeless": _parts_hopeless("face", req, res)}   # 部品が無くて読めない検品（measure が読めない訳に入れる）

    measurer = [m_purpose, m_thumbs, m_atari, m_lines, m_base, m_light, m_shadow, m_shine, m_detail, m_finish]
    # 工程ごとの検品が実際に測っている項目。測っていない項目の崩れを、その工程の確かめで
    # 「消えた」ことにしない（持ち越した崩れが黙って外れる事故の再発防止）
    # ラフ画とアタリは大きな形だけを扱う。手・足・顔の細部は線画で確かめて囲みの中だけ直し、ディテールと仕上げでもう一度確かめて直す
    # （利用者の決まり、2026-12-05。前はアタリで手を直し続け、本物の回で線画に入るまで 66 分かかった）
    atari_covers = ["人数", "描かれていない物", "頼んでいない物", "物の重複", "架空の物", "画角", "背景", "位置ずれ", "画面の重さ", "重心", "等身",
                    "骨組みの比"] + list(items.DRAFT_ITEMS)
    covers = [["頼み"],
              ["人数", "描かれていない物", "頼んでいない物", "物の重複", "架空の物", "画面の重さ", "重心", "等身", "骨組みの比",
               "位置ずれ", "画角"],
              atari_covers,
              # 線画が扱うのは、線の事だけ（途切れとゴミ）。構図の項目（背景・位置ずれ・
              # 等身・骨組み・画面の重さ・人数）はアタリの仕事、パーツ（手・足・顔・頼んだ物）の
              # 直しはアタリと仕上げの仕事。線画はただのスタートラインで、ここで完成にしようと
              # しない（利用者の指摘）。測ること自体は状態の把握に使うが、直すのは適所でだけにする。
              # 画角は線画の検品（m_lines）も地平線の傾きを測っているので、確かめる工程を作る。ただし直さない
              # （線画から後は形の項目を直さず、確かめて知らせるだけ）。queue_fix が知らせて残った崩れにする。
              # 扱う項目に入っていないと、見つけた傾きは知らせるだけで、最後の残った崩れに入らなかった
              ["手", "足", "顔", "線の途切れ", "ゴミ", "画角"],
              ["色の差", "色のにじみ", "斑点", "塗り残し", "色の薄さ"],
              ["光の向き"],
              ["影"],
              ["目の光", "水の光", "葉のつや"],
              ["ディテール", "影の締まり", "手", "足", "顔"],
              # 仕上げは、形・数の項目（人数・骨組みの比など）は直さない（新しく出た物は工程の出口の
              # shape_guard で、崩した工程の出力を採らない形で扱う）。ただしパーツ（手・足・顔）は
              # 囲みの中だけを直す小さな直しなので、仕上げでも直す（利用者の規則: パーツの直しは
              # アタリと仕上げでやる）。m_finish は手・足・顔を実際に測って枠も返している。
              # 描かれていない物・頼んでいない物・物の重複・架空の物も仕上げで測る（m_finish が頼んだ物の検品を呼ぶ。
              # 最後の検品で測らなければ、途中で消えた頼んだ物に誰も気付かない）。直しはしない
              # （形・数はアタリまで）ので、見つけたら残った崩れにして完成にしない
              ["反転して見る", "縮めて見る", "タイヤの丸み", "左右対称", "遠近の収束", "文字", "端の筋", "透け", "目の色", "手", "足", "顔",
               "描かれていない物", "頼んでいない物", "物の重複", "架空の物"]]
    if line_art:
        # 線の仕上げ（工程 4）は、線画と同じ物差しで測り、線画の項目に線の強弱を足して扱う
        measurer = measurer[:4] + [m_lines]
        covers = covers[:4] + [covers[3] + ["線の強弱"]]
    assert len(measurer) == n and len(covers) == n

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
            new_failures = checks.failures[before_failures:] + list(res.get("hopeless") or [])   # 部品が無いと返した検品（m_thumbs・m_atari・m_finish の hopeless）も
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
    if saved and "plan" in saved:   # 一時停止した工程から続ける。済んだ工程の絵と記録はそのまま使う
        read_old_names(saved)   # 前の名前（OLD_NAMES）で残した途中保存も、今の名前の工程として続ける
        plan = Plan.load(names, HIDDEN, saved["plan"])
        final, history, entry, visits = saved["final"], saved["history"], saved["entry"], saved["visits"]
        backs, total, fixes = saved["backs"], saved["total"], saved["fixes"]
        hands, passed_over, phase_left = dict(saved.get("hands") or {}), saved["passed_over"], saved["phase_left"]
        remaining = dict(saved.get("remaining") or {})
        atari_stalled = dict(saved.get("atari_stalled") or {})
        st.clear()
        st.update(saved["st"])
        # 途中保存の鍵（頼み・種・作風・大きさ・模型）には工程の並びが入っていないので、前の版が別の並びで描いた途中保存も読む
        # （前の版は作風「アニメ」の絵を線画の 5 工程で描いた）。並びが違えば、違う所より前の済んだ工程は残し、
        # そこから先を今の工程で組み直す。組み直さないと前の並びの表を今の名前で読み、「下塗り」の名前で線の仕上げの
        # 項目を確かめ、光源から仕上げまでを描かずに終えていた
        was = saved_phase_names(saved)
        cut = None
        if was != names:
            cut = next((k for k in range(min(len(was), n)) if was[k] != names[k]), min(len(was), n))
            plan.regrow(cut, draws, items_by_phase)
            visits[:] = list(visits[:cut]) + [0] * (n - cut)
            for key in [x for x in final if int(x) >= cut]:
                final.pop(key)   # 前の並びの工程の記録を、今の同じ番号の工程の記録として使わない（記録は history に残る）
            for key in [x for x in hands if int(str(x).split(":")[0]) >= cut]:
                hands.pop(key)   # 組み直した工程の手の数えは、前の並びから持ち越さない
            gone = set(was[cut:]) - set(names)   # 今の並びに無い工程で持ち越した崩れは、組み直した工程が測り直す
            for item in list(remaining):
                remaining[item] = [f for f in remaining[item] if str(f).split(": ", 1)[0] not in gone]
                if not remaining[item]:
                    remaining.pop(item)
            say(f"途中保存の工程の並びが今と違うため、「{names[cut - 1]}」までの済んだ工程を残し、"
                + (f"「{names[cut]}」から先を今の工程で組み直しました" if cut < n else "そのあとの工程を外しました"))
        elif draws(2) and not st.get("drafted"):
            # 工程の名前は同じでも、前の版の表のアタリには下描きの描く工程が無い（前の版はアタリの描く工程で線まで描いた）。
            # アタリの入り口をこれから今の版で描く記録（ラフ画の途中と、アタリの描く工程で止まった物）は、アタリから先を
            # 今の並びで積み直す。積み直さないと、ラフから始めたアタリに下描きを描き重ねず、下描きの確かめも通らずに線画へ進む。
            # アタリの入り口を前の版が描き終えた記録は、線まで描いてあるのでそのまま続ける（聞いて止まった工程の答えも渡る）
            cur_ = plan.current() or {}
            at_entry = cur_.get("phase", n) <= 1 or (cur_.get("phase") == 2 and cur_.get("kind") == "draw" and not cur_.get("item"))
            if at_entry and not any(s_["phase"] == 2 and s_["kind"] == "draw" and s_.get("item") == items.DRAFT
                                    for s_ in plan.steps[plan.pos:]):
                plan.regrow(2, draws, items_by_phase)
                say("途中保存は前の版の工程の並びなので、「アタリ」から先を今の工程で組み直しました（済んだ工程はそのまま使います）")
        if saved.get("asked") and answer is not None and (cut is None or int(saved["asked"].get("index", 0)) < cut):
            # 止めて聞いた工程に、窓で選んだ答えを渡す（一度だけ）。聞いた工程を組み直しで外したときは、別の工程の問いに渡さない
            given = [answer]
            ask = lambda *_a: given.pop() if given else None   # noqa: E731
        j, nn = plan.number()
        say(f"一時停止した工程 {j}/{nn}「{plan.label(plan.current())}」から続けます")
    else:
        saved = None
        plan = Plan.initial(names, draws, HIDDEN, items_by_phase=items_by_phase)
        final, history, entry, visits = {}, [], {}, [0] * n
        backs, total, fixes = 0, 0, 0
        hands: dict = {}          # (工程, 項目) ごとの直しの数え（次に掛ける手の番号と、前に進んでから続けて進まなかった数）
        atari_stalled: dict = {}  # アタリで手を全部試しても直らなかった形・数の崩れ（項目ごと）。アタリの出口の聞く工程が出す
        passed_over: list = []    # 利用者が「このまま進む」を選んだ崩れ
        remaining: dict = {}      # 直らずに次の工程へ持ち越した崩れ（項目ごと）。あとの確かめで消えたら外す
        phase_left: dict = {}     # 工程ごとの、項目ごとの残った崩れ
    asked = None
    resumed = saved is not None
    # 部品不足・例外で読めなかった検品の理由のうち、直しを 1 度試した物。同じ理由で
    # 読めないままなら、それ以上は絵を直さない（検品の故障は絵を直しても直らない）
    unreadable_hopeless: set = set()
    phase_best: dict = {}   # 工程ごとの、項目ごとの一番小さい距離（細かさで割った値）。ほかの項目が悪くなったかを比べる相手
    told_once: set = set()  # 1 度だけ出す知らせ
    off_subject: set = set()  # 検品の枠が全部、主役の絵に重なっていなかった項目（誤検出とみて直さない。アタリでは止めずに残った崩れにする）

    def tkey(i, item):
        return f"{i}:{item}"

    def progress(state, left=()):
        """止めたときに窓が読む今の状態。裏の糸が止められて返りが無くても、ここから止めた所までの絵と崩れを出す"""
        rows = [final[k] for k in sorted(final, key=int) if final.get(k) is not None]
        cur = plan.current()
        j, nn = plan.number()
        try:
            (keep / "progress.json").write_text(json.dumps(
                {"state": state, "phase": names[cur["phase"]] if cur else names[-1], "step": plan.label(cur) if cur else "",
                 "no": j, "total": total, "need": nn, "left": list(left),
                 "images": [r["image"] for r in rows if r.get("image")], "names": [r["phase"] for r in rows if r.get("image")],
                 "image": next((r["image"] for r in reversed(history) if r.get("image")), None)},
                ensure_ascii=False, default=str), encoding="utf-8")
        except OSError:
            pass

    shown_last = [None]   # 前に窓へ渡した絵の (大きさ, 画素)。変わらなかった直しの絵を続けて渡さない

    def show_phase(img, i):
        """ラフ画・アタリ・線画から先の工程の絵を窓に渡す。印の layer は、窓が描くレイヤー（ラフ画・アタリ・線画・塗り）。
        渡すのは工程の絵そのもの（アタリはガイドを敷く前の線、線画は薄いラフを敷く前の線）で、土台・拡散の途中の絵・ガイドは渡さない。
        前に渡した絵と画素が同じ絵（絵の変わらなかった直し）は渡さない。同じ絵を筆で描き直して見せない"""
        if on_preview is not None and i >= names.index(SHOW_FROM) and names[i] not in NO_PREVIEW:   # 見せる工程の絵だけを、描けたら筆で見せる
            try:
                key = (img.size, img.mode, img.tobytes())
                if key == shown_last[0]:
                    return
                shown_last[0] = key
                shown = img.copy()
                j, nn = plan.number()
                shown.info[PHASE_TAG] = {"phase": names[i], "no": j, "need": nn, "total": total, "layer": layer_of(names[i])}
                on_preview(shown)
            except Exception as e:   # noqa: BLE001  見せるだけ。描く流れは止めないが、黙って捨てない
                say(f"「{names[i]}」の絵を窓に渡せませんでした（{type(e).__name__}: {e}）。描くのは続けます")

    def save_img(img, i, name_tail, shown=None, publish=True):
        """工程の絵を保存する。線画は保存用の薄いラフを敷く前の絵（shown）を窓に渡し、直しは確かめ直してから渡す。"""
        nonlocal total
        total += 1
        path = keep / f"{total:03d}-{i + 1:02d}-{name_tail}.png"   # 累計の順の名前。絵が変わった工程だけ保存する
        img.save(path)
        if publish:
            show_phase(shown if shown is not None else img, i)
        return str(path)

    def keep_pause(why_label, extra=None):
        pausekeep.save(pause_key, "phases", why_label, pause_job,
                       {"plan": plan.state(), "st": entry_step, "final": final, "history": history, "entry": entry, "visits": visits,
                        "backs": backs, "total": total, "fixes": fixes, "hands": hands, "passed_over": passed_over, "remaining": remaining,
                        "phase_left": phase_left, "atari_stalled": atari_stalled, "need": plan.need(),
                        "names": list(names), **(extra or {})})   # 工程の並び（再開で今の並びと比べる）

    def phase_row(i):
        """今の工程（10 の工程の 1 つ）の記録。工程に入るたびに 1 つ作り、その中の確かめ・直しの結果を積む"""
        row = final.get(i)
        if row is None or row.get("visit") != visits[i] or row.get("closed"):
            row = {"phase": names[i], "decides": phase_info[i][1], "checks": phase_info[i][2], "numbers_of": phase_info[i][3],
                   "image": None, "found": [], "fixed": False, "after": [], "words": [], "numbers": {}, "readable": True,
                   "seconds": 0.0, "mem_mb": 0.0, "visit": visits[i], "total": total, "need": plan.need(), "diff": None,
                   "changed": False, "mends": [], "steps": [], "recheck": False}
            final[i] = row
            history.append(row)
            phase_left[str(i)] = {}
            for key in [x for x in hands if x.startswith(f"{i}:")]:   # 直しの数えは工程ごと。前の工程（同じ工程の前の回も）の数えを持ち込まない
                hands.pop(key, None)
            phase_best.pop(i, None)
            if i == 2:
                atari_stalled.clear()
        return row

    def close_rows(start):
        """工程 start から後の記録を閉じる（前の工程から描き直すとき）。閉じた工程は次に入ったときに新しい回の記録になり
        （phase_row）、入り口の絵（entry）と直しの数え（hands）もそこで新しくなる。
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
                mask = Image.open(str(how["pen"])).convert("L").resize(img.size)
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
                mask = unreadable_mask(img, how)   # 読めなかった部位の枠（手なら手、顔なら顔。体の点から作った部位の大きさの枠）
            elif "輪郭が途切れ" in words or "線が途中で" in words:
                mask = pt.line_gap_mask(img)   # 線の無い輪郭の所だけ（描けている線は囲まない）
            # 骨組み・重心・体などを人の形全体で囲む直しはしない（人の形全体を描き直すのは、絵全体の描き直しと同じで物が変わる）。
            # 形の直しはアタリが土台の囲みと変形で行い、線画から後は形を直さない
        if mask is None or np.asarray(mask.convert("L")).max() == 0:
            return None
        if _share(mask) > GROW_MOST:   # 絵の半分を超える囲みは絵全体の描き直しと同じ。直さずに残った崩れにする
            return None
        return mask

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
        """読めなかった部位の枠。検品の枠が出ていればそれ、無ければ体の点（手首、足首、目と鼻）の周りに作った部位の大きさの枠。
        人の形の外枠では囲まない（前は外枠で囲み、体全体を描き直していた）。作れなければ None"""
        regs = [tuple(b) for b, _t in (how.get("regions") or [])]
        if regs:
            return _box_mask(img.size, regs)
        boxes = [b for k_ in ("hand", "foot", "face") for b in pt.part_boxes_from_points(st.get("points") or {}, k_)]
        return _box_mask(img.size, boxes) if boxes else None

    def mends_for(i, item, flaws, res, k):
        """崩れを直す工程を作る。手・足・顔は検品の枠ごと（枠と崩れの数が合わなければ枠をまとめて 1 つ）、頼んだ物は服・髪・持ち物の所、
        目の光は目の囲みで 1 つ、ゴミ・にじみは紙の色で消し、位置ずれは離れた物の枠、画角は回し、背景は背景の所、線の強弱は太らせ、
        影は影の側、ほかは崩れ 1 つにつき 1 つ。直す工程には、必ず対応する検品がある（検品の無い直しは入れない）"""
        if i == 2 and not only_draw:
            # アタリの直しは土台（色の絵）に掛け、手の表（phase_items.HANDS）の順に試す。表に無い項目（背景など）は直す手が無い
            return atari_mends(item, flaws, res, k) if item in items.HANDS else []
        got = late_mends(i, item, flaws, res, k)
        if not can_fix:
            # 囲みの中だけを描けない模型では、模型を使わない直し（純粋な操作）だけを使う。模型の能力は直し方ごとに見る
            kept = [x for x in got if (x.get("how") or {}).get("op") in PURE_OPS]
            if got and not kept and "inpaint" not in told_once:   # 理由は 1 回の描画で 1 度だけ（アタリで言っていれば言わない）
                told_once.add("inpaint")
                say("この模型では囲みの中だけを直せません。模型を使わない直しだけを使います")
            return kept
        return got

    def late_mends(i, item, flaws, res, k):
        """アタリより後（と測る台の描くだけの回）の直す工程"""
        if i >= LATE_FROM and (item in FORM_ITEMS or (item in items.REGION_ITEMS and not res.get("regions"))):
            # 形・数・骨組みはアタリで決める。線画から後で形を描き直すと、出来た線と塗りを崩した
            # （仕上げの「骨組みの比」の直しが、絵の形を描き替えた）。後の工程では確かめて知らせるだけにする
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
        if item == items.READABLE and names[i] in PART_PHASES and res.get("unread_boxes"):
            # 読めなかった手・足・顔は、読めなかった部位の枠の中だけを直す（線画の段階は土台の囲みの中を描き直す）。
            # 人の形全体では囲まない（汎用の直しに落とすと、顔の枠など別の所を描き直した）
            return [step("mend", i, item, flaws=list(flaws), k=k,
                         how={"mask": "regions", "regions": [[list(b), t] for b, t in res["unread_boxes"]]})]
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
            # 透けた脚は、脚と背景の境の画素だけを暗くして輪郭を戻す（純粋な操作）。模型で脚を描き直すと仕上げの絵の形を崩す
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "see_through"]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "see_through", "regions": regs})]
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
            return []   # 大きく傾いている。回して直さない（描き直しもしない。queue_fix が残った崩れとして知らせる）
        if item == "背景":
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "background"})]
        if item == "斑点":
            # 斑点は、平らにした絵と比べて見つけた塊を、周りの色で埋めて消す（純粋な操作）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "blotch"})]
        if item == "塗り残し":
            if k == 0:
                regs = [[list(b), t] for b, t in res.get("regions", []) if t == "cover"]
                if regs:
                    return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "boxes", "regions": regs})]
            # 描き直しで直らなければ、輪郭の内側の紙のままの所を周りの色で埋める（純粋な操作）
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "cover"})]
        if item == "色の薄さ":
            # 色が付いていない崩れには、崩れた所の枠が無い。主役（紙でない所）全体の彩度を上げる操作は囲みの無い絵全体の直しで、
            # 肌・髪・服の色まで変えた。服・髪・持ち物の所を消して描き直すと、部位分けが無い絵では人物の形の 8 割ほど（試験の絵で 78〜84%）を
            # 消して描き直し、広く消して物が変わる。どちらもしない。直す手は無く、絵を前のまま残して残った崩れとして知らせる
            return []
        if item == "縮めて見る":
            # 主役が目立たない崩れには、崩れた所の枠が無い。主役（紙でない所）全体を暗くする操作は囲みの無い絵全体の直しで、
            # 顔・肌・髪・服の色まで変えた。汎用の直しに落とすと、崩れの文の「目立たない」の「目」で顔を囲んで描き直した。
            # どちらもしない。直す手は無く、絵を前のまま残して残った崩れとして知らせる
            return []
        if item == "色の差":
            if k == 0:
                # 近い色を寄せて色数を減らす（純粋な操作）。描き直しだけだと、色数が
                # 変わるたびに責任の判定で戻され、直し切れずに未完成で終わっていた
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "posterize"})]
        if item == "線の強弱":
            return [step("mend", i, item, flaws=list(flaws), k=k, how={"op": "thicken"})]
        if item == "文字":
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "text"]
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
            # 左右のタイヤがそろっていない：小さいタイヤの枠を描き直す。車体が対称でない：崩れた所の枠が無いので直さない。
            # 多い側の鏡写しで反対側を置き換えると、囲みの無いまま主役の半分ほどを描き替え、車の形まで変わった。
            # 直す手は無く、絵を前のまま残して残った崩れとして知らせる
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "tire"]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "regions", "regions": regs})]
            return []
        if item == "遠近の収束":
            # 収束しない線の所を消してから、遠近の言葉で描き直す
            regs = [[list(b), t] for b, t in res.get("regions", []) if t == "perspective"]
            if regs:
                return [step("mend", i, item, flaws=list(flaws), k=k, how={"mask": "regions", "regions": regs})]
        regs = [[list(b), tt] for b, tt in (res.get("regions") or [])]
        return [step("mend", i, item, flaws=[f], k=k, how={"mask": "shape", "flaws": [f], **({"regions": regs} if regs else {})})
                for f in flaws]

    def grew(old):
        new = plan.need()
        if new != old:
            say(f"要る工程 {old}→{new}")

    def make_checklist(row):
        """アタリを描き始める前に、アタリで確かめる物の一覧を作る（atelier/ai/phase_items.py の checklist）。
        頼みの言葉と、ラフ画の絵の検品の結果（ラフ画の崩れ、体の点）から作り、
        知らせに 1 行で出し、工程の記録（phases.json の "checklist"）に残す。一覧の項目でアタリの計画に無い物は、アタリの確かめに足す。
        検品の模型は増やさない（体の点だけは土台で 1 度読む。手・足・顔はアタリの項目ではないので読まない）"""
        thumb = memo["measured"].get(1)
        thumb_flaws = list(thumb[2].get("flaws", [])) if thumb else []
        if not thumb_flaws:
            thumb_flaws = [f for r_ in history if r_.get("phase") == names[1] for f in r_.get("listed", [])]
        raw = (st.get("base") or {}).get("image")
        req = checks.request(raw, st["prompt"]) if raw is not None else None   # ラフ画で同じ土台を読んだ結果（検品の包みが使い回す）
        req = req if isinstance(req, dict) and req.get("readable") else None
        kind = subject_kind(st["prompt"], req)
        pts = {}
        if raw is not None and kind != "object":
            try:
                pts = points(raw)
            except Exception:   # noqa: BLE001  体の点が読めなくても一覧は作る（読めなかった物は数えない）
                pts = {}
        # 手・足・顔はアタリでは確かめない（線画で確かめて直す）。土台の手・足・顔を一覧に入れるために手の検品の模型を呼ばない
        rows = items.checklist(st["prompt"], kind, thumb_flaws, None, pts)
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
            plan.insert([step("check", 2, it, visit=visits[2]) for it in more], plan.before_draft(2))   # 直してから下描きを描く
            grew(old)

    def ask_place(thing, size):
        """足りない物・足した物を描く置き場と大きさを、思考の模型に 1 問で聞く（judge_belong と同じ形）。返すのは画素の枠か None。
        語を場所へ引く固定の表は持たない（制服にスカートが含まれるかを表で固定してぶつかったのと同じことになる）"""
        try:
            got = thinker.ask_place(st["prompt"], thing, model=think_model)
        except Exception:   # noqa: BLE001  思考の模型が落ちても描く流れは止めない
            got = None
        if not got:
            return None
        x0, y0, x1, y1 = got
        W, H = size
        box = [int(x0 * W), int(y0 * H), int(round(x1 * W)), int(round(y1 * H))]
        return box if box[2] - box[0] >= 4 and box[3] - box[1] >= 4 else None

    def ask_fine(question):
        """傾き・前かがみが頼みの通りかを思考の模型に聞く。"none"（直さない）と答えたら False。答えが無ければ True（直す）"""
        try:
            got = thinker.complement(st["prompt"], names[2], question, [question], [], [], st.get("negative") or (), model=think_model)
        except Exception:   # noqa: BLE001
            got = {}
        # 思考の模型が答えて「直さない」と言ったときだけ直さない（模型が無い・答えない空の答えも how は "none" なので、出どころで見分ける）
        return not (got.get("source") == "thinker" and got.get("how") == "none")

    def part_limit(base_img):
        """囲みを広げてよい所（部位の画素）。部位分けが無ければ主役の形。主役の形が絵の大半を覆うなら None（広げない）"""
        import numpy as np
        seg = pt.parts(base_img)
        m = (seg > 0) if seg is not None else np.asarray(pt.subject_mask(base_img), bool)
        return m if m.any() and m.mean() <= GROW_MOST else None

    def grown_mask(base_img, mask, grow_steps):
        """直す囲み: 直したい所を REDRAW_PAD 画素広げ、さらに GROW × grow_steps 画素広げる。広げた分は部位の画素の中だけ。
        hires_inpaint は縁から約 4 画素を元の画素に戻すので、広げないと縁が描き直されずに残る"""
        import numpy as np
        m = _grow(mask, REDRAW_PAD + GROW * int(grow_steps))
        lim = part_limit(base_img)
        if lim is not None:
            a = (np.asarray(m.convert("L")) > 0) & (lim | (np.asarray(mask.convert("L")) > 0))
            m = Image.fromarray((a * 255).astype("uint8"))
        return m

    def atari_mends(item, flaws, res, k):
        """アタリの崩れを直す工程（手の表 phase_items.HANDS の k 番目の手）。手・足・顔は崩れた枠ごとに 1 つ（1 枠ずつ小さく直す）。
        模型で描く手は、囲みの中だけを描ける模型でだけ使う（描けなければ、模型を使わない手だけにする）"""
        table = atari_table(item)
        if not table:
            return []
        hand = dict(table[k % len(table)])
        hand["hand"] = k % len(table)
        if hand["tool"] == "redraw" and hand.get("where") == "parts":
            kind = {"手": "hand", "足": "foot", "顔": "face"}[item]
            regs = [[list(b), t] for b, t in (res.get("regions") or []) if t == kind]
            # 検品の枠が主役の絵に全く重なっていない物は直さない。背景の何も無い所を「崩れた手」と読んだ枠を描き直すと、
            # そこに手を描いてしまう（関係ない所に手足が量産される）。主役が絵の大半を覆って切り分けられないときは今までどおり直す
            subj = part_limit(st["base"]["image"])
            if subj is not None:
                kept = []
                for b, t in regs:
                    x0, y0, x1, y1 = (int(c) for c in b)
                    if subj[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].any():
                        kept.append([b, t])
                    else:
                        say(f"検品の枠 {list(b)} は主役の絵に重なっていないので、誤検出として直しません")
                if regs and not kept:
                    off_subject.add(item)
                elif kept:
                    off_subject.discard(item)
                regs = kept
            if not regs:
                return []
            if len(regs) == len(flaws):
                return [step("mend", 2, item, flaws=[f], k=k, how=dict(hand, regions=[r])) for f, r in zip(flaws, regs)]
            return [step("mend", 2, item, flaws=list(flaws), k=k, how=dict(hand, regions=[r])) for r in regs]
        return [step("mend", 2, item, flaws=list(flaws), k=k, how=hand)]

    def atari_table(item):
        """この模型で使える手の表。囲みの中だけを描けない模型では、模型で描く手を外す（模型を使わない手だけにする）"""
        table = list(items.HANDS.get(item) or [])
        if not can_fix:
            table = [h_ for h_ in table if h_["tool"] != "redraw"]
            if item in items.HANDS and len(table) < len(items.HANDS[item]) and "inpaint" not in told_once:
                told_once.add("inpaint")
                say("この模型では囲みの中だけを直せません。模型を使わない直し（動かす・消す）だけで直します")
        return table

    def atari_words(hand):
        """アタリの囲みの直しで模型に渡す言葉。頼みの言葉はそのまま（書き換えない・頭に足さない）。余分な人を消した所・回して空いた所には
        頼みの背景の言葉だけを渡す（人の言葉を渡すと、消した所に人を描き戻す）。頼みに背景の言葉が無ければ言葉を足さない"""
        if hand.get("words") == "background":
            from atelier.ai.engine import background_words, has_background
            return background_words(st["prompt"]) if has_background(st["prompt"]) else ""
        return st["prompt"]

    def redraw_base(item, hand, mask, flaws):
        """土台の囲みの中だけを模型で描く（先に消さない。色の絵の囲みを丸ごと消して描くと、肌色の四角や白い塊のまま返った）。
        禁止ワード（painter.avoid）には何も足さない。模型に渡るのは頼みの訳と利用者が禁止ワードに書いた物だけ
        （頼んでいない物の名前を打ち消しに足すと、頼みの一部か判断できなかった物まで打ち消しに入り、頼んだ物を描かせなくなった）。
        返すのは (描いた土台, 頼みの言葉, 強さ, 思考の模型の補完)。門（塗りつぶし・斑点・汚れ）で落ちたら描いた土台の代わりに None。
        記録（words）に残すのは頼みの言葉だけで、補完は別の欄（complement）に分けて返す。補完を混ぜた言葉を words に残すと、
        利用者の指示と AI の補完の指示の区別が記録から消える（後の工程の囲みの直しと同じ分け方）"""
        base_img = st["base"]["image"]
        tier = {"FIXES": FIXES, "MEND": MEND, "REPAINT": (REPAINT,)}[hand.get("tier", "MEND")]
        strength = tier[min(int(hand.get("level", 0)), len(tier) - 1)]   # 強さは段の表だけで決める（思考の模型の強さで上書きしない）
        words = atari_words(hand)
        sent = words
        hint = None
        if hand.get("words") != "background":
            # 思考の模型の補完（AI の補完の指示）は頼みの言葉の後ろに足すだけ。補完は直すたびに作り直す（前の答えを持ち越さない）
            hint = thinker.complement(st["prompt"], names[2], item, flaws, [], [], st.get("negative") or (), model=think_model, say=say)
            if hint.get("words"):
                sent = thinker.merge(words, hint["words"])
            else:
                hint = None
        tell(words)
        if hint:
            say(f"{COMPLEMENT_NOTE}{hint['words']}")
        raw = painter.redraw(sent, mseed_of(item), base_img, mask, strength=strength, clean=False, on_step=on_step)
        tried = _inside(raw, base_img, mask)
        tex_b = pt.local_texture(base_img, mask)
        if tex_b >= 10 and pt.local_texture(tried, mask) < tex_b * FLAT_KEEP:
            say(f"「{item}」の描き直しが囲みの中を塗りつぶしたので、採用しません（形を無くして良く見せる直しはしません）")
            return None, words, strength, hint
        if pt.new_specks(base_img, tried) > SPECKS_MOST or pt.new_bumps(base_img, tried) > SPECKS_MOST:
            say(f"「{item}」の描き直しで斑点（新しい暗い塊・ブツブツ）が増えたので、採用しません")
            return None, words, strength, hint
        gated = admit(base_img, tried, f"「{item}」の直し")
        return (None if gated is base_img else gated), words, strength, hint

    def mseed_of(item):
        """直しの種。直すたびに違う種にする（同じ入力を繰り返さない）が、初めの種と直した数から決まる（同じ頼みと種で同じ絵に戻る）"""
        return st["seed"] + 509 * (len(st.get("edits") or []) + 1) + 31 * 2 + 7 * len(item)

    def flat_around(img, mask, band=6):
        """囲みの周り（外側の帯、幅 band）が平らか（模様が無いか）。平らなら近い外の画素を写して消すだけで埋まる"""
        import numpy as np
        ring = (np.asarray(_grow(mask, band).convert("L")) > 0) & ~(np.asarray(mask.convert("L")) > 0)
        if not ring.any():
            return True
        lum = np.asarray(img.convert("L"), dtype=np.float32)[ring]
        return float(lum.std()) < FLAT_RING

    def atari_hand_step(item, s, res):
        """アタリの直す工程 1 つ: 手の表の手を土台に掛ける。返すのは "applied"（土台に入れた）か "idle"（空振り）か "none"（この手が使えない）か
        "gone"（場所が読めない・頼みの通りで、どの手も掛けられない）。
        土台に入れるのは門と changed の外の差を通った物だけ（commit_base）。進んだかの判定と数えは judge が 1 回だけ行う"""
        import numpy as np
        from atelier.ai import phase_moves as mv
        how = s.get("how") or {}
        tool = how.get("tool")
        base_img = st["base"]["image"]
        W, H = base_img.size
        edit = {"phase": "アタリ", "item": item, "tool": tool, "hand": how.get("hand")}
        flaws = list(s.get("flaws", []))
        new, changed, move, sent, amount, hint = None, None, None, "", None, None
        s.pop("complement", None)
        if tool in ("erase_fragments", "draft_back"):
            # 下描き（アタリの線）だけの直し。土台（色の絵）は変えない（下描きの欠片とずれは、線の描き重ねが出した物で、土台には無い）
            line = st.get("atari_line") if st.get("atari_line") is not None else st["image"]
            rough = st.get("rough")
            if line is None or rough is None or line.size != rough.size:
                return "none", "下描きがありません"
            if tool == "erase_fragments":
                m = pt.detached_erasure_mask(line)
                if m is None:
                    return "none", "消せる欠片がありません"
                a = np.asarray(m.convert("L")) > 0
                r = pt.detached_erasure_mask(rough)
                if r is not None:
                    a &= ~_grow_bool(np.asarray(r.convert("L")) > 0, 3)   # ラフに初めからあった印は消さない（土台から抜いた線）
                if not a.any():
                    return "none", "下描きが出した欠片はありません（ラフにあった印は消しません）"
                m = _to_l(a)
                # 間違った線（欠片）だけを、近い外の画素を写して消す（消しゴムでなぞる。広く消さない）
                new_line = admit(line, pt.erase_fill(line, m), f"「{item}」の直し（欠片を消す）")
                if new_line is line:
                    return "idle", "門で採りませんでした"
                if (diff(line, new_line, m)["outside"] or 0) > 0:
                    return "idle", "囲みの外を変えたので採りませんでした"
                changed = m
            else:
                moved, ok = align_draft(line, rough)
                # 下描きを動かして合わなければ、ラフそのものをアタリの線にする（土台と構図の合わないアタリを線画へ渡さない）
                new_line = moved if ok and moved is not line else rough
                if new_line is line:
                    return "idle", "下描きを動かしても合いませんでした"
                changed = _to_l(np.ones((H, W), bool))
            dd = diff(line, new_line, changed)
            edit.update({"amount": None, "words": "", "box": list(changed.getbbox() or ()),
                         "pixels": int((np.asarray(changed.convert("L")) > 0).sum())})
            set_state(f"直しを採る: {item}", image=new_line, atari=new_line, edit=edit)   # 門を通した線（上の admit か、ラフ・動かした下描き）
            s.update({"strength": None, "words": [], "diff": dd["mean"], "inside": dd["inside"], "outside": 0})
            return "applied", ""
        if tool in ("redraw", "erase") and how.get("where") == "people":
            mask = extra_people_mask(base_img)
            if mask is None:
                return "gone", "余分な人を本人と分けて囲めません（人がつながっています）"
            if tool == "erase":
                # 消すのは余分な人の枠を 2 画素広げた所で、erase_fill はそのすぐ外の画素を写して埋める。平らかを見るのも
                # 写す元の帯だけにする（6 画素の帯で見ると、すぐ隣に立つ頼まれた人まで帯に入り、背景が平らでも消せなかった）
                erase_m = _grow(mask, 2)
                if not flat_around(base_img, erase_m, band=2):
                    return "idle", "余分な人の周りに模様があるので、消すだけでは埋まりません"
                new = admit(base_img, pt.erase_fill(base_img, erase_m), f"「{item}」の直し（消す）")
                changed = erase_m
            else:
                m = grown_mask(base_img, mask, how.get("grow", 0))
                new, sent, amount, hint = redraw_base(item, how, m, flaws)   # 読めた人数のタグも打ち消しに足さない（禁止ワードは利用者が書いた物だけ）
                changed = m
        elif tool == "redraw" and how.get("where") == "place":
            things = [str(x) for x in (res.get(how.get("what") or "missing") or [])]   # 架空の物は fictional の名前で置き場を聞く
            box = ask_place(things[0], base_img.size) if things else None
            if box is not None:
                cx, cy, bw, bh = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]
                f = min(1.5, 1.0 + 0.25 * int(how.get("grow", 0)))   # 広げるのは答えの大きさの 1.5 倍まで
                m = _box_mask(base_img.size, [[cx - bw * f / 2, cy - bh * f / 2, cx + bw * f / 2, cy + bh * f / 2]])
            else:
                if int(how.get("hand", 0)):
                    return "gone", "思考の模型が置き場を答えないので、服・髪・持ち物の所に描く手しかありません"
                protect = [b for b in [pt.face_box(st.get("points") or {})] if b]
                m, _by = pt.wear_mask(base_img, protect)   # 思考の模型が答えないときは今までどおり服・髪・持ち物の所
            if m is None or m.getbbox() is None:
                return "none", "描く置き場を囲めません"
            new, sent, amount, hint = redraw_base(item, how, m, flaws)
            changed = m
        elif tool == "redraw" and how.get("where") == "unasked":
            what = how.get("what") or "extra_things"
            m = unasked_mask(base_img, res, what)
            if m is None:
                return "gone", "頼んでいない物の場所を読めません（または服・靴の所で、消すと物が変わります）"
            # 頼んでいない物の名前は打ち消しに足さない（禁止ワードは利用者が書いた物だけ）。囲みの中を頼みの言葉で描き直して消す
            new, sent, amount, hint = redraw_base(item, how, m, flaws)
            changed = m
        elif tool == "redraw" and how.get("where") in ("parts", "bones", "pen", "unread"):
            if how.get("where") == "unread":
                m = unreadable_mask(base_img, {"regions": [r for r in (res.get("regions") or []) if r[1] in ("hand", "foot", "face")]})
                m = grown_mask(base_img, m, how.get("grow", 0)) if m is not None else None
            elif how.get("where") == "pen":
                try:
                    m = Image.open(str(how["pen"])).convert("L").resize(base_img.size)
                except OSError:
                    return "none", "赤ペンの囲みを読めません"
            elif how.get("where") == "parts":
                regs = how.get("regions") or []
                m = grown_mask(base_img, _mask(base_img.size, [(tuple(b), t) for b, t in regs]), how.get("grow", 0)) if regs else None
            else:
                m = bones_mask(base_img, res, how.get("grow", 0))
            if m is None or m.getbbox() is None:
                return "none", "直す所を囲めません"
            if _share(m) > GROW_MOST:
                return "none", "囲みが絵の半分を超えます（絵全体の描き直しと同じなので直しません）"
            new, sent, amount, hint = redraw_base(item, how, m, flaws)
            changed = m
        elif tool == "rotate_canvas":
            tilt = (res.get("numbers") or {}).get("horizon_tilt")
            if tilt is None or not ask_fine("地平線の傾き"):
                return "gone", "傾きを測れないか、傾きは頼みの通りです"
            new, changed, holes = mv.rotate_canvas(base_img, float(tilt))
            new = fill_holes(item, new, holes)
            new = admit(base_img, new, f"「{item}」の直し（回す）")
            amount = float(tilt)
            move = lambda im, t=float(tilt): mv.rotate_canvas(im, t)[0]   # noqa: E731
        elif tool == "rotate_background":
            tilt = (res.get("numbers") or {}).get("horizon_tilt")
            subj = part_limit(base_img)
            if tilt is None or subj is None:
                return "none", "傾きか主役の形を読めません"
            turned, _c, holes = mv.rotate_canvas(base_img, float(tilt))
            turned = fill_holes(item, turned, holes)
            keep = _to_l(subj)
            new = Image.composite(base_img, turned, keep)   # 主役は動かさず、背景だけを回す
            band = mv.seam_band(keep, 4)
            new = seam_redraw(item, new, band)
            new = admit(base_img, new, f"「{item}」の直し（背景を回す）")
            changed = _to_l(np.ones((H, W), bool))
            amount = float(tilt)
        elif tool == "shift":
            subj = part_limit(base_img)
            cx = (res.get("numbers") or {}).get("weight_cx")
            if subj is None or cx is None:
                return "none", "主役の形を読めません"
            # 寄せるのは、片寄りがちょうど範囲に入る最小の量だけ（真ん中まで寄せない）
            target = (0.5 + pt.WEIGHT_MOST - 0.01) if cx > 0.5 else (0.5 - pt.WEIGHT_MOST + 0.01)
            dx = (target - cx) * W
            new, changed = mv.shift_subject(base_img, _to_l(subj), dx, 0)
            new = admit(base_img, new, f"「{item}」の直し（寄せる）")
            amount = round(dx, 1)
            move = lambda im, d=dx, m_=_to_l(subj): mv.cut_place(im, m_, dx=d)[0]   # noqa: E731
        elif tool == "lean":
            nums = res.get("numbers") or {}
            subj = part_limit(base_img)
            if subj is None or nums.get("balance") is None or not ask_fine("重心が足の上に無い"):
                return "gone", "主役の形か重心を読めないか、その姿勢は頼みの通りです"
            got_ = pt.balance(base_img, subj)
            if not got_.get("readable") or got_.get("feet_x") is None:
                return "none", "足の位置を読めません"
            center = (float(got_["feet_x"]), float(got_["feet_y"]))
            angle = lean_angle(subj, center, got_) * float(how.get("part", 1.0))
            if not angle:
                return "none", "回して重心を足の上に戻せる角度がありません"
            new, changed = mv.rotate_about(base_img, _to_l(subj), angle, center)
            new = admit(base_img, new, f"「{item}」の直し（回す）")
            amount = round(angle, 2)
            move = lambda im, a=angle, c=center, m_=_to_l(subj): mv.rotate_about(im, m_, a, c)[0]   # noqa: E731
        elif tool == "head_scale":
            nums = res.get("numbers") or {}
            hd = nums.get("heads")
            head = head_mask(base_img)
            if hd is None or head is None:
                return "gone", "等身か頭の形を読めません"
            # 頭を f 倍にすると等身はおよそ 1/f 倍になる。近い方の範囲の端をちょうど越える最小の倍率にする
            goal = pt.HEADS[1] - 0.05 if hd > pt.HEADS[1] else pt.HEADS[0] + 0.05
            f = max(0.5, min(2.0, hd / goal))
            c = center_of_mask(head)
            new, changed = mv.scale_part(base_img, head, f, center=c)
            new, changed = seam_moved(item, new, changed, 4)
            new = admit(base_img, new, f"「{item}」の直し（頭の大きさ）")
            amount = round(f, 3)
            move = lambda im, f_=f, c_=c, m_=head: mv.scale_part(im, m_, f_, center=c_)[0]   # noqa: E731
        elif tool == "erase_bits":
            m = pt.detached_erasure_mask(base_img)
            if m is None:
                return "none", "消せる小さい欠片がありません（離れた物は全部、部位かもしれない大きさです）"
            new = admit(base_img, pt.erase_fill(base_img, m), f"「{item}」の直し（欠片を消す）")
            changed = m
        elif tool == "pull_in":
            got_ = pull_in(base_img, res)
            if got_ is None:
                return "none", "体へ寄せられる部位がありません（部位分けで人の部位と読めた物だけを寄せます）"
            new, changed, move = got_
            new = admit(base_img, new, f"「{item}」の直し（体へ寄せる）")
        else:
            return "none", f"この手（{tool}）はありません"
        if new is None or new is base_img or changed is None:
            return "idle", "門か見張りで採らなかったか、絵が変わりませんでした"
        dd = diff(base_img, new, changed)
        if (dd["inside"] or 0) < DIFF_MIN and (dd["mean"] or 0) < DIFF_MIN:
            return "idle", f"直しで絵がほとんど変わりませんでした（差 {dd['mean']}）"
        edit.update({"amount": amount, "words": sent})
        if not commit_base(new, changed, edit, move=move):
            return "idle", "囲みの外を変えたので採りませんでした"
        s.update({"strength": amount if isinstance(amount, float) and amount < 1 else None, "words": [sent] if sent else [],
                  "diff": dd["mean"], "inside": dd["inside"], "outside": 0, **({"complement": hint} if hint else {})})
        return "applied", ""

    def fill_holes(item, img, holes):
        """回して空いた角: 周りが平らなら近い外の画素で埋めたまま（rotate_canvas が埋めてある）。模様があり、頼みに背景の言葉があれば、
        角の囲みの中だけを背景の言葉で描く（頼みに背景の言葉が無ければ言葉を足さずに埋めたまま）"""
        if holes is None or holes.getbbox() is None or not can_fix or flat_around(img, holes):
            return img
        words = atari_words({"words": "background"})
        if not words:
            return img
        tell(words)
        raw = painter.redraw(words, mseed_of(item), img, _grow(holes, 2), strength=MEND[0], clean=False, on_step=on_step)
        return _inside(raw, img, _grow(holes, 2))

    def seam_moved(item, img, changed, width):
        """動かした所（changed）の継ぎ目の帯をなじませ、(なじませた絵, 帯を含めた changed) を返す。帯は changed の外へも
        width 画素はみ出すので、帯を changed に足さないと、commit_base が帯の外側の半分を「囲みの外を変えた」と見て、
        描き直しで帯の色を変える模型では切り貼り・大きさ変えの直しが毎回採られなかった"""
        from atelier.ai import phase_moves as mv
        band = mv.seam_band(changed, width)
        if band is None or band.getbbox() is None:
            return img, changed
        return seam_redraw(item, img, band), ImageChops.lighter(changed.convert("L"), band)

    def seam_redraw(item, img, band):
        """動かした所の継ぎ目の帯を、頼みの言葉で弱く描いてなじませる（描けない模型では、継ぎ目の色だけを合わせる）"""
        if band is None or band.getbbox() is None:
            return img
        if can_fix:
            tell(st["prompt"])
            raw = painter.redraw(st["prompt"], mseed_of(item) + 1, img, band, strength=SEAM, clean=False, on_step=on_step)
            return _inside(raw, img, band)
        out, _tries = seam_fix.settle(st["base"]["image"], img, band)
        return out

    def lean_angle(subj, center, got_):
        """足の中心を軸に、重心が BALANCE_MOST をちょうど下回る最小の角度（度）。0.5 度ずつ 20 度まで試す。無ければ 0"""
        import numpy as np
        ys, xs = np.nonzero(subj)
        cx_, cy_ = center
        sign = 1.0 if float(got_.get("offset_px") or 0.0) > 0 else -1.0   # 重心が右にずれていたら、反時計回り（左へ起こす）
        width = float(got_.get("width") or 1.0)
        for k_ in range(1, 41):
            a = math.radians(0.5 * k_ * sign)
            x_new = cx_ + (xs - cx_) * math.cos(a) + (ys - cy_) * math.sin(a)
            if abs(float(x_new.mean()) - cx_) / width < pt.BALANCE_MOST - 0.01:
                return 0.5 * k_ * sign
        return 0.0

    def head_mask(base_img):
        """頭の所（部位分けの髪と顔）。部位分けが無ければ体の点の目と鼻から作った頭の大きさの枠"""
        import numpy as np
        seg = pt.parts(base_img)
        if seg is not None:
            m = np.isin(seg, list(pt.HAIR) + [11, 1])
            if m.any():
                return _to_l(m)
        box = part_box_of("face")
        return _box_mask(base_img.size, [box]) if box else None

    def part_box_of(kind):
        """体の点から作った部位の大きさの枠（pt.part_box_from_points）。読めなければ None"""
        return pt.part_box_from_points(st.get("points") or {}, kind)

    def center_of_mask(m):
        import numpy as np
        a = np.asarray(m.convert("L")) > 0
        ys, xs = np.nonzero(a)
        return (float(xs.mean()), float(ys.mean())) if len(xs) else None

    def bones_mask(base_img, res, grow_steps):
        """外れた骨の枠と、腕（14、15）か脚（12、13）の部位の重なりを 10 画素広げた所。部位分けが無ければ骨の枠だけ"""
        import numpy as np
        chains = [c for c in ((res.get("numbers") or {}).get("chains") or []) if c.get("box")]
        if not chains:
            return None
        box_m = np.asarray(_box_mask(base_img.size, [c["box"] for c in chains]).convert("L")) > 0
        seg = pt.parts(base_img)
        if seg is not None:
            limbs = np.isin(seg, [12, 13, 14, 15])
            box_m = box_m & limbs if (box_m & limbs).any() else box_m
        return grown_mask(base_img, _to_l(box_m), grow_steps)

    def unasked_mask(base_img, res, what="extra_things"):
        """頼んでいない物（物の重複なら重なった物）の場所。部位分けの札のどれに当たるかを思考の模型に選ばせ、その札の画素を 10 画素広げた所。
        服（4〜7）と靴（9、10）の所は消さない（消すと体が出て物が変わる）。答えが無ければ None（手の無い崩れとしてアタリの出口に出す）"""
        things = [str(x) for x in (res.get(what) or [])]
        seg = pt.parts(base_img)
        if not things or seg is None:
            return None
        try:
            label = thinker.pick_label(st["prompt"], things[0], pt.PART_NAMES, model=think_model)
        except Exception:   # noqa: BLE001
            label = None
        if label is None or label in pt.KEEP_LABELS:
            return None
        m = seg == int(label)
        if not m.any():
            return None
        return _grow(_to_l(m), REDRAW_PAD)

    def pull_in(base_img, res):
        """体から離れた大きい塊を、描き直さずに切り取って体へ一番近い画素まで寄せる（切り貼り）。
        部位分けの模型があれば、人の部位（1〜17）と読めた物だけを寄せる（ペット・背景の物は動かさない）。
        部位分けの模型が無いときは、位置ずれの検品（detached）が今の土台で数えた塊そのもの（枠と同じ大きさの塊）だけを寄せる
        （phase_tools.detached_pull。枠に重なるだけの体の内側の線や隣の指は動かさない）。前は部位分けの模型が無いと寄せる手が無く、
        離れた物を直さずにアタリで止まった。返すのは (新しい土台, changed, 同じ変形の関数) か None"""
        import numpy as np
        from scipy import ndimage
        from atelier.ai import phase_moves as mv
        boxes = [b for b, t in (res.get("regions") or []) if t == "part"]
        if not boxes:
            return None
        seg = pt.parts(base_img)
        if seg is None:
            pulls = pt.detached_pull(base_img, boxes)
            if not pulls:
                return None
            from PIL import ImageChops
            new, changed, moves = base_img, None, []
            for _b, piece, dx, dy in pulls:
                new, ch = mv.cut_place(new, piece, dx=dx, dy=dy)
                changed = ch if changed is None else ImageChops.lighter(changed, ch)
                moves.append((piece, dx, dy))

            def move(im, moves=tuple(moves)):
                for piece, dx, dy in moves:
                    im = mv.cut_place(im, piece, dx=dx, dy=dy)[0]
                return im
            new, changed = seam_moved("位置ずれ", new, changed, 3)
            return new, changed, move
        person = seg > 0
        lab, n_ = ndimage.label(person)
        if n_ < 2:
            return None
        sizes = ndimage.sum(person, lab, range(1, n_ + 1))
        body = lab == (int(np.argmax(sizes)) + 1)
        for b in boxes:
            x0, y0, x1, y1 = (int(c) for c in b)
            piece = np.zeros_like(person)
            piece[y0:y1, x0:x1] = person[y0:y1, x0:x1] & ~body
            if not piece.any():
                continue
            # 塊から体への一番近い画素までの離れ（距離の変換で、体の画素の位置を引く）
            dist, (iy, ix) = ndimage.distance_transform_edt(~body, return_indices=True)
            py, px = np.nonzero(piece)
            k_ = int(np.argmin(dist[py, px]))
            ty, tx = iy[py[k_], px[k_]], ix[py[k_], px[k_]]
            dx, dy = float(tx - px[k_]), float(ty - py[k_])
            m_ = _to_l(piece)
            new, changed = mv.cut_place(base_img, m_, dx=dx, dy=dy)
            new, changed = seam_moved("位置ずれ", new, changed, 3)
            return new, changed, (lambda im, d=(dx, dy), mm=m_: mv.cut_place(im, mm, dx=d[0], dy=d[1])[0])
        return None

    def _to_l(a):
        import numpy as np
        return Image.fromarray((np.asarray(a, bool) * 255).astype("uint8"), "L")

    def _grow_bool(a, r):
        import numpy as np
        from scipy import ndimage
        return ndimage.binary_dilation(a, structure=np.ones((3, 3), bool), iterations=max(1, int(r)))

    def hand_state(kk):
        """工程と項目の組の直しの数え。h は次に掛ける手の番号、fails は前に進んでから続けて進まなかった（空振りを含む）数"""
        return hands.setdefault(kk, {"h": 0, "fails": 0})

    def hand_count(i, item):
        """手の表の数。アタリは項目ごとの表（この模型で使える手だけ）、線画から後は LATE_HANDS"""
        if i == 2 and item in items.HANDS and not only_draw:
            return len(atari_table(item))
        return LATE_HANDS

    def others_worse(i, item, after):
        """この直しで、ほかの項目が悪くなったか。この工程で一番良かった形（項目ごとの一番小さい距離）と比べる
        （直す前とだけ比べると、少しずつの悪化が積もった）。距離は項目の細かさで割ってそろえる。一番良かった形で崩れの無かった項目は 0。
        どれか 1 つが 1 細かさ以上悪くなったか、合計が 1 細かさ以上悪くなったら、悪くなったとする
        （数の項目で崩れが 1 つ新しく出たのは、ちょうど 1 細かさの悪化。これを悪化に数えないと、直しが離れた塊を 1 つ増やしても採った）"""
        bestd = phase_best.setdefault(i, {})
        now = {k2: items.distance(k2, fl, after.get("numbers")) / items.fine(k2)
               for k2, fl in (after.get("by_item") or {}).items() if k2 != item}
        worse = [k2 for k2, v in now.items() if v >= bestd.get(k2, 0.0) + 1.0 - 1e-9]
        if not worse and sum(now.values()) >= sum(bestd.get(k2, 0.0) for k2 in now) + 1.0 - 1e-9:
            worse = [k2 for k2, v in now.items() if v > bestd.get(k2, 0.0)]
        return worse

    def remember_best(i, res):
        bestd = phase_best.setdefault(i, {})
        for k2, fl in (res.get("by_item") or {}).items():
            v = items.distance(k2, fl, res.get("numbers")) / items.fine(k2)
            bestd[k2] = min(bestd.get(k2, v), v)
        for k2 in list(bestd):
            if k2 not in (res.get("by_item") or {}):
                bestd[k2] = 0.0

    def hand_key(how, flaws=(), k=0):
        """直しの手の見分け（どこに・どれだけ広げて・何を掛けたか）。強さや種だけが違う直しは同じ手として扱う。
        模型で囲みの中を描き直す直しは、手の番号 k ごとに囲みを GROW×k だけ広げる（広げすぎは半分に戻す）。広げ方の違う直しは
        別の直し方なので別の手にする。前は崩れの枠だけで見分けたので、6 通りの手が全部同じ手になり、2 回目で尽きたとして
        囲みを広げる手を試さず、「ほかの手もありません」と事実と違う知らせを出した。実際に広げた量（grown）があればそれで見分ける"""
        how = how or {}
        where = how.get("regions") or how.get("op") or how.get("mask") or ""
        reach = None
        if how.get("mask") and not how.get("op") and how.get("mask") != "pen":
            reach = int(how.get("grown", GROW * int(k or 0)))
        return json.dumps([where, reach, [] if how.get("regions") or how.get("op") else list(flaws)[:1]], ensure_ascii=False, default=str)

    def same_result(i, item, s, sig):
        """採らなかった直しの結果を手ごとに覚え、同じ手が同じ結果をもう一度返したら、その手は尽きたとする（返すのは尽きたか）。
        門で落ちた・絵が変わらなかった・崩れが減らなかった直しを、強さだけ上げて同じ所に掛け続けると、本物の回では
        同じ結果の直しを 6 回（1 回 11 分）繰り返した。同じ結果が続くのは進みが止まった印なので、次の手へ移る（回数や秒では切らない）。
        アタリは手の表（phase_items.HANDS）が手を替えるので、ここでは線画から後の直しだけを見る"""
        if i == 2 and not only_draw:
            return False
        hs = hand_state(tkey(i, item))
        key = hand_key(s.get("how"), s.get("flaws", []), s.get("k", 0))
        seen = hs.setdefault("seen", {})
        if seen.get(key) == sig:
            spent = hs.setdefault("spent", [])
            if key not in spent:
                spent.append(key)
            say(f"「{item}」の同じ直しが、前と同じ結果（{sig[0]}）になりました。この手は尽きたとみて、同じ直しは繰り返しません")
            return True
        seen[key] = sig
        return False

    def judge(i, item, s, snap, before, outcome, user=False):
        """1 回の直しの出口（apply_hand の 5 つ目）。結果を必ず 1 つ（進んだ・進まなかった・空振り）に分け、数えは 1 回だけにする。
        進まなかった直しは採らず、直す前の組へ戻す（set_state の back_to。逆の操作は掛けない）。
        前は「ほかの項目が壊れた」と「崩れが増えた」の 2 か所で同じ失敗を 2 回数えていた"""
        kk = tkey(i, item)
        hs = hand_state(kk)
        if outcome != "applied":
            hs["fails"] += 1
            hs["h"] += 1
            if outcome == "gone":
                hs["fails"] = max(hs["fails"], hand_count(i, item))   # 場所が読めない・頼みの通り: どの手も掛けられない
            d_now = items.distance(item, (before.get("by_item") or {}).get(item, []), before.get("numbers"))
            same_result(i, item, s, ("門で採らなかった" if s.get("rejected") else "絵が変わらなかった", round(d_now, 3)))
            s["result"] = "空振り"
            return "空振り"
        after = measure(i, fresh=True)
        d0 = items.distance(item, (before.get("by_item") or {}).get(item, []), before.get("numbers"))
        d1 = items.distance(item, (after.get("by_item") or {}).get(item, []), after.get("numbers"))
        s["distance"] = [round(d0, 3), round(d1, 3)]
        worse = others_worse(i, item, after)
        if user:
            hs["fails"] = 0   # 利用者が囲んだ赤ペンの直しは、進まなくても戻さない
            s["result"] = "利用者の直し"
            remember_best(i, after)
            if i < n - 1 and names[i] not in SHOW_AT_EXIT and after.get("readable"):
                show_phase(st["image"], i)   # 直しの絵は、確かめ直して採ってから窓に渡す（ディテールと仕上げは工程の出口で渡す）
            return s["result"]
        if d1 <= d0 - items.fine(item) + 1e-9 and not worse:
            hs["fails"] = 0
            s["result"] = "進んだ"
            remember_best(i, after)
            if i < n - 1 and names[i] not in SHOW_AT_EXIT and after.get("readable"):
                show_phase(st["image"], i)
            return "進んだ"
        if worse:
            say(f"「{item}」の直しで「{'、'.join(worse)}」が悪くなったので、直す前の絵に戻します（この直しの失敗として 1 回だけ数えます）")
        else:
            say(f"「{item}」の直しで崩れが減らなかったので（範囲までの距離 {d0:.3g} → {d1:.3g}）、直す前の絵に戻し、次の手で直します")
        set_state(f"進まなかった直しを戻す: {item}", back_to=snap)
        memo["measured"][i] = (st["image"], st["prompt"], before)   # 戻した組は直す前に測った組と同じ。測り直さない
        same_result(i, item, s, ("ほかの項目が悪くなった" if worse else "崩れが減らなかった", round(d1, 3)))
        hs["fails"] += 1
        hs["h"] += 1
        s["result"] = "進まなかった"
        s["reverted"] = True
        return "進まなかった"

    def queue_fix(i, item, flaws, res, why=None):
        """崩れを直す工程（手の表の今の手）と、その項目の確かめ直しを差し込む。手の番号と数えは hand_state が持つ（judge が 1 回だけ数える）。
        前に進んでから表の手を全部試しても進まなければ、進みが止まったとする。絵を前のまま残し、「残った崩れ」として次の工程へ進む
        （絵の全体も描き直さない）。アタリの大きな形の崩れも同じ（設計 T「進まなければ、残った崩れとして先へ進む」）。
        前はアタリで止めて聞く工程を差し込み、線画から後を 1 度も描かずに終わった"""
        old = plan.need()
        kk = tkey(i, item)
        hs = hand_state(kk)
        n_hands = hand_count(i, item)
        if why is None and item in REPORT_ONLY:
            why = REPORT_ONLY[item]
        if i >= 3 and item in items.SHAPE_ITEMS and not only_draw \
                and not (names[i] in PART_PHASES and item in items.REGION_ITEMS):
            # ただしパーツ（手・足・顔）は PART_PHASES の工程で直す（下の説明の「仕上げでも直す」は、線画・ディテール・仕上げに広げた）。
            # 大きく傾いた画角も例外にしない。線画で見つかった傾きからラフ画と土台へ戻って描き直すと、
            # 筆で見せ終えた線画が別の構図の絵に替わり、工程もラフ画へ戻る（描いている途中で別の絵にしない、
            # どの工程でも絵の全体を描き直さない、線画から後は画角を直さず確かめて知らせるだけ: 利用者の決まり）
            # 線画から後の工程では形・数の項目を直さない（アタリで直しきっている。後の工程で新しく出た形の崩れは、
            # 工程の出口の shape_guard がその工程の崩した所を戻す形で扱う）。直そうとすると色の絵の上で空振りして絵を崩した。
            # ただしパーツ（手・足・顔）は別。囲みの中だけを直す小さな直しなので、仕上げでも直す
            # （利用者の規則: パーツの直しはアタリと仕上げでやる）。仕上げの直しにも門と judge の進みの数えが効くので、
            # 進まなければ戻して次の手へ移り、手を全部試しても進まなければ残った崩れにする。
            # 黙って捨てない。見つけた崩れは知らせ、残った崩れとして最後に出す（完成にしない）
            remaining[item] = [f"{names[i]}: {f}" for f in flaws]
            say(f"「{names[i]}」の「{item}」はこの工程では直しません（形・数はアタリで直す。線画から後は確かめるだけ）。"
                "残った崩れとして最後に出します: " + "、".join(flaws[:3]))
            grew(old)
            return
        if why is None and n_hands and hs["fails"] >= n_hands:
            why = f"前に進んでから、手を全部（{n_hands} 通り）試しても進みませんでした"
        new = []
        if why is None:
            new = mends_for(i, item, flaws, res, hs["h"])
            if new and hs.get("spent"):
                # 同じ結果を 2 度返した手（same_result）は掛け直さない。尽きた手は飛ばして表の次の手へ移り、
                # 表の手が全部尽きたときだけ、残った崩れとして次の工程へ進む
                def fresh(cands):
                    return [x for x in cands if hand_key(x.get("how"), x.get("flaws", []), x.get("k", 0)) not in hs["spent"]]
                left_ = fresh(new)
                while not left_ and hs["h"] + 1 < n_hands:
                    hs["h"] += 1
                    left_ = fresh(mends_for(i, item, flaws, res, hs["h"]))
                if not left_:
                    why = f"同じ直しを掛けても同じ結果が続き、表の手（{n_hands} 通り）も全部試しました"
                new = left_
            if why is None and hs.get("idle_op"):
                # 模型を使わない直しは同じ入力から同じ絵しか出ない。空振りした操作を繰り返さず、別の操作だけにする。
                # 模型の描き直しへ移ると、色の差のように描き直すたびに崩れが増える項目を壊す（tests/test_phases.py の ColoringDefectsTest）
                new = [x for x in new if (x.get("how") or {}).get("op") in PURE_OPS and (x.get("how") or {}).get("op") != hs["idle_op"]]
                if not new:
                    why = "この直し方では絵が変わらず、ほかの直し方もありません"
            elif why is None and not new:
                why = "この崩れを直す手がありません"
        if why is None:
            at = plan.last_pending(("mend",), i, item)
            at = plan.pos + 1 if at is None else at + 1
            plan.insert(new + ([] if plan.pending("recheck", i, item) else [step("recheck", i, item)]), at)
        else:
            for x in list(plan.steps[plan.pos + 1:]):
                if x["phase"] == i and x.get("item") == item and x["kind"] in ("mend", "recheck") and x["status"] == "todo":
                    plan.steps.remove(x)
            if i == 2 and item in off_subject:
                # 枠が主役の絵の外（背景の何も無い所）にしか無い崩れは、検品の誤検出とみる。
                # ただし黙って消さず、残った崩れとして最後に出す（完成にしない）
                why = "検品の枠が主役の絵に重なっていないので、誤検出とみて直しません"
            remaining[item] = [f"{names[i]}: {f}" for f in flaws]
            say(f"「{names[i]}」の「{item}」は直りませんでした（{why}）。絵は前のまま残し、残った崩れとして次の工程へ進みます: "
                + "、".join(flaws[:3]))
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
            present = pt._dilate(pt.luminance(im) < 80, r)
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
                res = hands_of(img, st.get("base_tags"))   # 同じ絵を 2 度読まない使い回しは、検品の包み（_Safe）が行う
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
        memo["shape"] = (img, st["prompt"], out)
        return out

    def shape_guard(i, row):
        """線画から後の工程の出口で、形・数の崩れが新しく出ていないかを見る。形・数はラフ画とアタリで直しきっているので、
        新しく出たのはこの工程が崩した物。その工程の出力を採らずに、工程の入り口の絵で進む（門 admit と同じ考え。止めない・聞かない）。
        線の絵に初めて色を付けた工程（下塗り）は、線の絵とは比べられないので、同じ構図の色の絵（土台）と比べ、
        崩したときは d_base の門と同じく土台の絵を下塗りにする。読めない絵どうしは比べない"""
        if only_draw or i < 3:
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
        after_f = shape_of(cur)
        if before_f is None or after_f is None:
            return
        if _severity(after_f) <= _severity(before_f) + 0.5:
            return
        new = [f for f in after_f if f not in before_f] or list(after_f)
        gate_log.append({"where": f"「{names[i]}」の出口（形・数）", "why": new[:5]})
        # 新しく出た崩れに場所（手・足・顔の枠）があれば、その枠を GROW 広げた囲みの中だけを入り口の絵へ戻して縁をなじませ、測り直す。
        # 工程の出力を丸ごと捨てると、その工程で塗った色・置いた影まで全部消えた
        boxes = [b for b, _k in handcheck.bad_regions(hands_of(cur, st.get("base_tags")))] if _has_face() else []
        if boxes:
            m = _grow(_box_mask(cur.size, boxes), GROW)
            back, _tries = seam_fix.settle(cur, Image.composite(ref, cur, m), m)
            again = shape_of(back)
            if again is not None and _severity(again) <= _severity(before_f) + 0.5:
                say(f"「{names[i]}」で形・数の崩れが新しく出たので（{'、'.join(new[:3])}）、崩した所（{len(boxes)} か所）だけを前の絵に戻しました")
                set_state(f"形の見張りの部分戻し: {names[i]}", image=back)   # 崩した所だけを入り口の絵へ戻した絵（門と同じ考え）
                row["shape_back"] = new
                if row.get("image"):
                    row["image"] = save_img(back, i, f"{names[i]}-崩した所を戻す")
                return
        say(f"「{names[i]}」で形・数の崩れが新しく出たので（{'、'.join(new[:3])}）、この工程の出力を採らず、前の絵で進みます")
        set_state(f"形の見張り: {names[i]}", image=ref)   # 門と同じ: この工程が崩した出力を採らず、入り口の絵（下塗りは土台）へ戻す
        row["shape_back"] = new
        if row.get("image"):
            row["image"] = save_img(ref, i, f"{names[i]}-前の絵")

    def line_guard(i, row):
        """奇麗な線を後の工程で壊さない。線画から後の工程の出口で、清書のレイヤーの線が絵の中に残っている割合（pt.line_kept）を
        工程の入り口の絵と比べ、LINE_KEPT_DROP より下がっていたら、その工程の出力を採らずに入り口の絵で進む（門と同じ考え）。
        線の絵に初めて色を付けた下塗りは、同じ構図の色の絵（土台）と比べ、土台より線を残せていなければ土台を下塗りにする
        （d_base の門と同じ）。線の所は線画の線を正とし、色の側が線を消す・ぼかす・ずらす出力を採らない"""
        if only_draw or i < 4:
            return
        line = (st.get("layers") or {}).get("清書")
        ent = (entry.get(i) or {}).get("image")
        cur = st.get("image")
        if line is None or ent is None or cur is None or cur is ent or cur.size != ent.size or line.size != cur.size:
            return
        ref = ent
        if pt.line_like(ent) and not pt.line_like(cur):
            ref = (st.get("base") or {}).get("image")
            if ref is None or ref.size != cur.size:
                return
        for gone in st.get("text_erased") or []:
            # 頼んでいない文字を背景で埋めた所は、線画の線として比べない（消したのは崩れで、線を壊したのではない）
            if gone.size == line.size:
                line = Image.composite(Image.new(line.mode, line.size, pt.paper_color(line) if line.mode == "RGB" else 255),
                                       line, gone.convert("L"))
        before_k, after_k = pt.line_kept(line, ref), pt.line_kept(line, cur)
        row.setdefault("numbers", {})["line_kept"] = round(after_k, 3)
        if after_k >= before_k - LINE_KEPT_DROP:
            return
        gate_log.append({"where": f"「{names[i]}」の出口（線）", "why": [f"線画の線が残る割合 {before_k:.3f} → {after_k:.3f}"]})
        # 線が消えた所だけを入り口の絵へ戻せるなら、そこだけ戻す（工程の出力を丸ごと捨てない）
        core = pt.line_pixels(line)
        lum = pt.luminance(cur).astype("float32")
        there = pt._dilate((lum < 80) | pt._ridge(lum, pt.LINE_KEPT_STEP), pt.LINE_KEPT_NEAR)
        lost = core & ~there
        if lost.any() and lost.mean() < GROW_MOST / 4:
            m = _grow(Image.fromarray((lost * 255).astype("uint8")), max(2, GROW // 3))
            back, _tries = seam_fix.settle(cur, Image.composite(ref, cur, m), m)
            if pt.line_kept(line, back) >= before_k - LINE_KEPT_DROP:
                say(f"「{names[i]}」で線画の線が消えた所（{int(lost.sum())} 画素）だけを、前の絵に戻しました")
                set_state(f"線の見張りの部分戻し: {names[i]}", image=back)   # 線の消えた所だけを入り口の絵へ戻した絵（門と同じ考え）
                row["line_back"] = [round(before_k, 3), round(after_k, 3)]
                if row.get("image"):
                    row["image"] = save_img(back, i, f"{names[i]}-線を戻す")
                return
        say(f"「{names[i]}」で線画の線が消えたので（残る割合 {before_k:.0%} → {after_k:.0%}）、この工程の出力を採らず、前の絵で進みます")
        set_state(f"線の見張り: {names[i]}", image=ref)   # 門と同じ: この工程が崩した出力を採らず、入り口の絵（下塗りは土台）へ戻す
        row["line_back"] = [round(before_k, 3), round(after_k, 3)]
        if row.get("image"):
            row["image"] = save_img(ref, i, f"{names[i]}-前の絵")

    def where_fixed(i, item):
        """この工程で直さない崩れを、どこで直す・確かめるか（知らせの言葉）"""
        if i <= 1:
            return "アタリで確かめて直す"
        if item in items.REGION_ITEMS:
            return "パーツ（手・足・顔）は線画・ディテール・仕上げで直す"
        if item in items.SHAPE_ITEMS:
            return "形・数はラフ画とアタリで直す。線画から後は確かめるだけ" + ("" if i >= n - 1 else "で、仕上げでも確かめる")
        later = [names[j] for j in range(i + 1, n) if item in covers[j]]
        if later:
            return "「" + "」「".join(later) + "」で直す・確かめる"
        return "直す工程がありません。残った崩れとして出す" if i >= n - 1 else "仕上げで確かめる"

    def deferred_of(i, row):
        """工程 i の検品が見つけたのに、この工程の項目（covers）ではないので直さない崩れと、読めなかった検品。
        前は covers に無い項目の崩れを黙って捨て、ラフ画からアタリへ渡した崩れも消して「崩れは見つかりませんでした」と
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

    def finish_phase(i, row):
        """工程（9 の 1 つ）の最後の工程が済んだ。記録をまとめ、確かめ（confirm）を受ける。描き直しを頼まれたら True"""
        nonlocal backs
        shape_guard(i, row)
        line_guard(i, row)
        if i in (4, 5, 6, 7, 8, 9):   # 下塗り・光源・影・艶・ディテール・仕上げ: 清書の線を埋めうる工程の出口で確かめる
            line_integrity(i, row)
        # 仕上げは、個々の直しを確かめた後に工程全体でも線と形を守れたか見る。
        # 出口の検品で戻す前の絵を、窓の筆の待ち行列に入れない。
        if (i == n - 1 or names[i] in SHOW_AT_EXIT) and row.get("readable") and st.get("image") is not (entry.get(i) or {}).get("image"):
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
        if confirm is None:
            return False
        ans = confirm(i, names[i], st.get("image"), row)
        kind = ans[0] if isinstance(ans, (tuple, list)) else ans
        if kind not in (REDO, WORDS):
            return False
        backs += 1   # 利用者が頼んだ描き直しだけは、この工程の土台から描く
        added = False
        if kind == WORDS and isinstance(ans, (tuple, list)) and len(ans) > 1 and str(ans[1]).strip():
            add = str(ans[1]).strip()
            entry[i]["prompt"] = f"{entry[i]['prompt']}, {add}"
            say(f"言葉を足しました: {add}")
            added = True
        target = 2 if added and i >= 2 else i
        if target != i:
            entry[target] = dict(entry.get(target) or entry[i])
            entry[target]["prompt"] = entry[i]["prompt"]
            entry[target]["image"] = st["image"]   # 戻っても、今の絵を土台にする（前の工程の絵に巻き戻さない）
        say(f"描き直しを頼まれたので「{names[target]}」から順に進めます")
        row["closed"] = True
        close_rows(target)
        # アタリ自身の描き直しは、直し済みの土台・ラフ・アタリの線と直しの記録を持ったまま、アタリの入り口からやり直す
        # （アタリに入ったときの土台へ巻き戻すと、直した所まで消える）。種を替えて描き直すことはしない
        atari = {key: st[key] for key in ("base", "rough", "atari_line", "edits") if key in st} if i == target == 2 else {}
        st.clear()
        st.update(entry[target])
        if atari:
            # 下描きは、確かめで見せた今のアタリの線に描き重ねる（d_draft。ラフから描き直して見せた線を捨てない）
            st.update(atari, atari_retry=True)
        visits[target] += 1
        old = plan.need()
        # 積み直しも初めの計画と同じ項目の差し替えで並べる。渡さないと、線画の頼みの「線の仕上げ」に色の項目が並び、
        # 測る台（only_draw）の描き直しに確かめる工程が戻った
        plan.restart(target, draws, items_by_phase)
        grew(old)
        return True

    if saved is not None and adopt_old_base():
        # 前の版がラフ画の確かめ（とアタリの描く工程）で残した記録は、土台の絵を base_raw に持っている。直さずに続けると、
        # 下の「土台の絵がありません」の見分けを通り抜けたあと、アタリの入り口で落ちて「アタリ／描く」の一時停止に戻り、
        # 2 回目の再開で、土台の絵が記録にあるのに構図からの描き直しを聞いていた
        say("前の版の一時停止の記録にある土台の絵を引き継ぎました（描き直さずに、続きから描きます）")
    cur0 = plan.current() or {}
    # 土台が要るのは、ラフ画を描いたあとの工程（ラフ画の確かめから後）。ラフ画の描く工程より前なら、これから土台を描く
    past_thumb = cur0.get("phase", 0) >= 2 or (cur0.get("phase") == 1 and cur0.get("kind") != "draw")
    if saved is not None and not only_draw and past_thumb and (st.get("base") or {}).get("image") is None:
        # 前の版の一時停止の記録には土台（色の絵）が無い。アタリから後は土台に直しを掛けるので、続きからは描けない。
        # 黙って描き直さず、知らせて利用者に選んでもらう（構図から描き直すのは、利用者が選んだときだけ）
        say("この一時停止の記録には土台の絵がありません（前の版の記録です）。続きからは描けないので、構図から描き直すかを選んでください")
        ans = ask(plan.current()["phase"], names[plan.current()["phase"]], ["土台の絵がありません"], ["構図から描き直す", "止める"]) \
            if ask is not None else None
        if (ans[0] if isinstance(ans, (tuple, list)) else ans) != RESTART:
            raise Stopped("土台の無い前の版の記録なので、続きからは描けません")
        say("構図から描き直します（利用者が選びました）")
        close_rows(1)
        st["seed"] = st.get("seed", seed) + RESTART_RESEED * (visits[1] + 1)
        visits[1] += 1
        hands.clear()
        atari_stalled.clear()
        plan.restart(1, draws, items_by_phase)
        plan.current()["status"] = "dropped"   # 止めた工程は描かない（積み直したラフ画から始める）
        plan.advance()
    entry_step = dict(st)
    left_now: list = []
    try:
        while not plan.done():
            stop()
            s = plan.current()
            i, item, kind = s["phase"], s.get("item", ""), s["kind"]
            entry_step = dict(st)   # 打ち切られたら、この工程に入ったときの土台から続ける
            row = phase_row(i)
            if not row["steps"] and not resumed:
                entry[i] = dict(st)   # 利用者の「この工程を描き直す」は、この工程に入ったときの土台から描く
            resumed = False
            j, nn = plan.number()
            label = plan.label(s)
            say(f"工程 {j}/{nn}「{label}」（直し {fixes} 回）: "
                + (phase_info[i][1] if kind == "draw" else f"見る物: {phase_info[i][2]}" if kind in ("check", "recheck") else "、".join(s.get("flaws", [])[:3])))
            progress("drawing", left_now)
            tones.clear()
            t0 = time.time()
            try:
                if kind == "draw":
                    # レイヤーは書き換えずに新しい組にする（一時停止の控えと戻す先が、前の組を指したままでいられる）
                    if i == 3 and st.get("image") is not None:
                        # ラフをレイヤーとして残す。線画はこの上に描き、工程の絵では
                        # ラフを薄くして下に敷く（利用者の進め方）。検品と直しは線の絵で行う
                        st["layers"] = dict(st["layers"], ラフ=st["image"])
                        st["image"].save(keep / f"layer-{2 + 1:02d}-ラフ.png")
                    if i == 4 and st.get("image") is not None:
                        # 線のレイヤーを残す。ゴミ取りは清書（線画）で済んでいるので、ここでは消さない
                        # （色の直前にもう一度消すと、細い線やディテールまで消える。利用者の規則）
                        # 清書レイヤー: 清書の済んだ線画。色はこの上に乗せる
                        st["layers"] = dict(st["layers"], 線画=st["image"], 清書=st["image"])
                    draft = i == 2 and item == items.DRAFT
                    if i == 2 and not draft and not only_draw:
                        make_checklist(row)   # アタリを描き始める前に、アタリで確かめる物を一覧にする
                    got = (d_draft if draft else drawer[i])(visits[i])
                    before, img = st.get("image"), got.get("image")
                    if got.get("gate", True) and before is not None:
                        # 工程の出口の門。工程の中の処理は 1 つずつ門を通っているが、通った物の合計でも前の工程の絵より
                        # 汚くなっていないかを、ここでもう一度見る（線の絵に初めて色を塗る下塗りは、種類が違うので比べない）
                        img = admit(before, img, f"「{names[i]}」", skip=PEN_SKIP if names[i] == "線画" else ())
                    d = diff(before, img) if img is not None else {"mean": None}
                    s["diff"] = d.get("mean")
                    # 部位の囲みの中だけを描き込んだ工程（ディテール）は、絵全体の差が小さくても変わった絵として残す
                    s["changed"] = img is not None and (before is None or (d["mean"] or 0) >= DIFF_MIN
                                                        or (bool(got.get("local_change")) and (d["mean"] or 0) > 0))
                    s["words"] = list(got.get("words", []))
                    if img is not None:
                        st["image"] = img   # 門を通した絵（上の admit。始めの絵と、頼みの柄を入れた絵は比べる相手が無い）
                        if draft:
                            # 下描きの線を状態に持つ。持たないと、下描きのあとの直しを採ったとき（commit_base）、線ではなくラフを今の絵にしていた
                            set_state("下描き", atari=img)
                    row["words"] += s["words"]
                    row["numbers"].update(got.get("numbers") or {})
                    if got.get("note"):
                        row["note"] = got["note"]
                    if s["changed"]:
                        # 工程の絵は表示用の合成があればそちら（線画は薄いラフの上に線）。
                        # 検品・次の工程・前後比較は、レイヤーそのもの（img）で進める
                        s["image"] = save_img(got.get("display") or img, i, names[i], shown=img)
                        row.update({"image": s["image"], "changed": True, "diff": s["diff"]})
                    elif before is not None and img is not None:
                        # 飛ばしたのではなく、確かめたうえで足す物が無かったことが分かる言い方にする（何を確かめたかは描く工程が idle で返す）
                        say(f"「{names[i]}」: " + (got.get("idle") or "描き重ねても絵は変わりませんでした")
                            + "。絵は前のまま、この工程の確かめへ進みます")
                    s["status"] = "done"
                elif kind in ("check", "recheck"):
                    # 確かめ直しは、直す工程の出口（judge）が測り直した結果を使う（同じ絵を 2 度測らない）
                    res = measure(i)
                    got_flaws = list(res["by_item"].get(item, []))
                    # この工程の検品がその項目を実際に測っているか。測っていない項目は、崩れが
                    # 出なかったのではなく見ていないだけなので、持ち越した崩れを外さない
                    covered = item in (res.get("covers") or ()) or bool(got_flaws)
                    s["found"] = got_flaws
                    s["numbers"] = res.get("numbers", {})
                    s["readable"] = bool(res.get("readable"))
                    s["status"] = "done"
                    row["readable"] = bool(res.get("readable"))
                    row["numbers"].update(res.get("numbers") or {})
                    if res.get("note"):
                        row["note"] = res["note"]
                    if kind == "check":
                        remember_best(i, res)   # この工程で一番良かった形（ほかの項目が悪くなったかを比べる相手）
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
                        # その場で直し始めて、適所でない直しが膨らみ、絵も壊れる。アタリでは下描きの前に足す（直してから下描きを描く）
                        planned = {x.get("item") for x in plan.steps[:plan.end_of_phase(i)] if x["phase"] == i
                                   and x["kind"] == "check" and x.get("visit", visits[i]) == visits[i]}
                        # 崩れは出ていないが読めなかった項目（unread だけの項目）にも確かめる工程を足す。
                        # 足さないと、下の「読めなかった項目を残った崩れにする」所へ届かず、仕上げの透け・目の色・
                        # 確かめられなかった架空の物が、読めないまま完成になっていた（検品できなかった絵は崩れとして扱う）
                        seen_items = list(res["by_item"]) + [u for u in (res.get("unread") or {}) if u not in res["by_item"]]
                        extra = [it for it in seen_items if it not in planned
                                 and (it in (res.get("covers") or ()) or it in (items.OTHER, items.READABLE))
                                 and not (i == 2 and it in items.DRAFT_ITEMS)]
                        if extra:
                            old = plan.need()
                            plan.insert([step("check", i, it, visit=visits[i]) for it in extra],
                                        plan.before_draft(i) if i == 2 and item not in items.DRAFT_ITEMS else plan.end_of_phase(i))
                            grew(old)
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
                        # 部品が無くて読めない訳は、どの工程で測っても同じなので 1 枚の間に 1 度だけ知らせる（記録には工程ごとに残す）
                        parts_gone = "がありません" in unread_why or unread_why in told_missing
                        if not parts_gone or tell_broken([unread_why]):
                            say(f"「{label}」: 読めませんでした（{unread_why}）。崩れが無いとは扱わず、残った崩れとして記録します")
                        covered = False   # 持ち越した崩れを、読めなかった確かめで外さない
                    elif covered:
                        phase_left.setdefault(str(i), {})[item] = got_flaws
                    if not (unread_why and not got_flaws):
                        left_now = got_flaws
                        say(f"「{label}」: " + ("崩れは見つかりませんでした" if not got_flaws else "崩れ " + "、".join(got_flaws[:4])))
                    if got_flaws:
                        hopeless = list(dict.fromkeys(r for _n, r in (res.get("unreadable") or [])))   # 部品が無い・例外で読めない検品（描き直しても読めない）
                        if i <= 1:
                            # 目的とラフ画は直さない（ラフ画は描いて測るだけ。種を替えて描き直すと、くじの引き直しになる）。
                            # ラフ画の崩れは、アタリで確かめる物の一覧（make_checklist）に入れ、アタリで土台を直して直しきる
                            told = tell_broken(hopeless)   # 前に知らせた訳は、ここでもう一度知らせない
                            if told:
                                # 同じ訳は 1 度だけ知らせるので、最初の知らせに「絵を直しても直らない」訳も入れる
                                # （入れないと、アタリで同じ訳を知らせ直さないため、直さない訳が利用者に一度も届かない）
                                say(f"「{names[i]}」の検品は部品が無くて読めていません（{'、'.join(told)}）。"
                                    "検品の故障は絵を直しても直らないので、この検品のためには絵を直さず、アタリでもう一度測ります")
                            say(f"「{names[i]}」の崩れは、アタリで確かめる物に入れて、アタリで直しきります")
                            s["status"] = "listed"
                            row["listed"] = row.get("listed", []) + got_flaws
                            phase_left[str(i)][item] = []
                        else:
                            flaws_now = got_flaws
                            if items.UNREADABLE in flaws_now:
                                # 読めなかった検品の扱い。部品が無い・例外で落ちた検品は、絵を直しても
                                # 読めるようにはならない。理由が分かる物は直しを 1 度だけ試し、それでも
                                # 読めなければ絵を直さず、未検品として理由つきで残す（完成にはしない）。
                                # 理由の分からない読めなさ（検品が動いて読めなかった）は、今までどおり直して確かめる
                                flaws_now = [f for f in flaws_now if f != items.UNREADABLE]
                                reasons = list(dict.fromkeys(r for _n, r in (res.get("unreadable") or [])))
                                if reasons and (any("がありません" in r for r in reasons)
                                                or any(r in unreadable_hopeless for r in reasons)):
                                    remaining[item] = [f"{names[i]}: 検品できませんでした（{r}）" for r in reasons]
                                    told = tell_broken(reasons)   # 前の工程で知らせた訳は知らせ直さない（未検品としては工程ごとに残す）
                                    if told:
                                        say(f"「{names[i]}」の検品ができませんでした（{'、'.join(told)}）。"
                                            "検品の故障は絵を直しても直らないので、絵は直さず、未検品として残します")
                                else:
                                    if reasons:
                                        unreadable_hopeless.update(reasons)
                                    queue_fix(i, item, [items.UNREADABLE], res)
                            if flaws_now:
                                queue_fix(i, item, flaws_now, res)
                    else:
                        hands.pop(tkey(i, item), None)
                        if i == 2:
                            atari_stalled.pop(item, None)
                        if covered:
                            remaining.pop(item, None)   # 持ち越した崩れが、この工程の確かめで消えた
                    if names[i] in PART_PHASES and kind == "check":
                        # 手・足・顔は線画・ディテール・仕上げのどれでも測る。前の工程で残った手の崩れも、この工程の検品が測って
                        # 崩れも読めなさも無ければ消えた（この工程に手の確かめる工程が無くても、検品は測っている）
                        for it_ in items.REGION_ITEMS:
                            if (it_ != item and it_ in remaining and it_ in (res.get("covers") or ())
                                    and not res["by_item"].get(it_) and it_ not in (res.get("unread") or {}) and res.get("readable")):
                                remaining.pop(it_, None)
                    if i == 2 and res.get("readable"):
                        # アタリで手が尽きて残った崩れにした形・数の項目も、あとの項目の直し（同じ囲みの中）で消えていることがある。
                        # この確かめの測りで崩れも読めなさも無ければ、残った崩れから外す（前はアタリで聞く前に測り直して外していた）
                        for it_ in list(remaining):
                            if (it_ != item and it_ in (res.get("covers") or ()) and not res["by_item"].get(it_)
                                    and it_ not in (res.get("unread") or {})
                                    and all(str(f).startswith(f"{names[2]}: ") for f in remaining[it_])):
                                remaining.pop(it_, None)
                    if unread_why and got_flaws and i > 1 and item in covers[i]:
                        # 同じ項目に崩れと読めなかった訳が並ぶ回（仕上げの架空の物で、描かれていない物と、検出器が無くて
                        # 確かめられなかった物）。崩れの方だけを残すと、読めなかった訳は残った崩れに入らなかった。
                        # 崩れのあとに、読めなかったことも残った崩れとして足す（知らせは工程の終わりの deferred_of が出す）
                        note_unread = f"{names[i]}: 検品できませんでした（{item}: {unread_why}）"
                        if note_unread not in remaining.setdefault(item, []):
                            remaining[item].append(note_unread)
                elif kind == "mend" and i == 2 and (s.get("how") or {}).get("hand") is not None:
                    # アタリの直し: 手の表の手を土台に掛け（apply_hand の 1〜4: 直す前の測り、道具、門、commit）、judge が測り直して 1 回だけ数える
                    snap = dict(st)          # 直す前の組（進まなかったら丸ごとここへ戻す）
                    before_res = measure(i)  # 直す前の測り（道具を呼ぶ前に 1 回だけ。確かめる工程の結果を使い回す）
                    how = s.get("how") or {}
                    say(f"「{item}」を直しています（手 {int(how.get('hand', 0)) + 1}: {how.get('tool')}）: " + "、".join(s.get("flaws", [])[:3]))
                    outcome, why_ = atari_hand_step(item, s, before_res)
                    mrow = {"phase": names[i], "mend": int(how.get("hand", 0)) + 1, "item": item, "tool": how.get("tool"),
                            "strength": s.get("strength"), "found": list(s.get("flaws", [])), "diff": s.get("diff"),
                            "outside": s.get("outside"), "inside": s.get("inside"), "words": list(s.get("words") or []),
                            "readable": True, "image": None, "changed": outcome == "applied", "visit": visits[i],
                            **({"complement": s["complement"]} if s.get("complement") else {})}
                    row["mends"].append(mrow)
                    s["changed"] = outcome == "applied"
                    if outcome == "applied":
                        fixes += 1
                        s["image"] = mrow["image"] = save_img(st["image"], i, f"{names[i]}-直し")
                        s["status"] = "done"
                    else:
                        s["status"] = "skipped" if outcome in ("none", "gone") else "unchanged"
                        say(f"「{item}」の手 {int(how.get('hand', 0)) + 1}（{how.get('tool')}）は使えませんでした（{why_}）。次の手へ移ります")
                    mrow["result"] = judge(i, item, s, snap, before_res, outcome, user=how.get("where") == "pen")
                    if s.get("reverted"):
                        mrow["reverted"] = True
                elif kind == "mend":
                    snap = dict(st)          # 直す前の組（進まなかったら丸ごとここへ戻す）
                    before_res = measure(i)  # 直す前の測り（道具を呼ぶ前に 1 回だけ）
                    outcome = None           # applied（絵を採った）・idle（空振り）。None は囲めない（数えずに残った崩れにした）
                    cur = st["image"]
                    how = s.get("how") or {}
                    op = how.get("op")
                    k = int(s.get("k", 0))
                    if op == "erase_detached" and how.get("regions") and pt.detached_erasure_mask(cur) is None:
                        # 消せる欠片が無い（離れた物は全部、部位かもしれない大きさ）。
                        # 同じ消す直しを繰り返さず、囲みの描き直しに切り替える
                        say("消せる欠片は無いので、離れた物の囲みを描き直します")
                        how = {"mask": "boxes", "regions": how["regions"]}
                        op = None
                    if op in PURE_OPS:
                        # 模型で描き直さない直し（純粋な操作）。直す工程には、必ず対応する検品がある
                        tried = None
                        dd = None
                        changed = False
                        mend_name = {"rotate": "回す", "thicken": "太らせる", "erase": "消す",
                                     "shine": "光を付ける", "catchlight": "目に光を置く", "eye_color": "目の色をそろえる", "streak": "端の筋をならす",
                                     "detail": "汚れを戻す",
                                     "erase_detached": "欠片を消す", "blotch": "斑点を消す",
                                     "cover": "塗り残しを埋める", "posterize": "色を寄せる", "fill_text": "文字を背景で埋める",
                                     "see_through": "脚の輪郭を戻す"}[op]
                        if cur is None:
                            s["status"] = "skipped"
                            queue_fix(i, item, s.get("flaws", []), {}, why="絵がありません")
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
                            tried, _hit = pt.add_catchlights(cur, [b for b, t in regs if t == "eye"], sure=True)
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
                            say("増えた汚れを、ディテールの工程に入る前の色に戻しています: " + "、".join(s.get("flaws", [])[:3]))
                            dentry = st.get("detail_entry")   # 名前は entry にしない（draw の工程の入り口の記録と別物）
                            # 前はアンシャープで質感を締めていたが、粒も一緒に強めて絵を汚した。今は増えた斑点だけを戻す
                            tried = pt.restore_new_marks(dentry, cur) if dentry is not None and dentry.size == cur.size else cur
                            dd = diff(cur, tried)
                            dd["outside"], dd["inside"] = dd["mean"], dd["mean"]   # 絵全体の操作なので、外も中も全体の差
                            changed = (dd["mean"] or 0) >= DIFF_MIN
                        elif op == "blotch":
                            say(f"色の面の斑点を、周りの色で埋めて消しています: " + "、".join(s.get("flaws", [])[:3]))
                            mask, _n = coat_new_blotches(cur)
                            if mask is None:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
                                changed = False
                            else:
                                tried = pt.area_fill(cur, mask)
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
                                # 出どころの規則: ラフに最初からあった印は消さない
                                mask = pt.dust_mask(cur, base=st["layers"].get("ラフ"))
                                if mask is not None and (mask.getextrema()[1] == 0 or _share(mask) > GROW_MOST):
                                    mask = None
                            else:
                                mask = mend_mask(cur, how)
                            if mask is None:
                                s["status"] = "skipped"
                                queue_fix(i, item, s.get("flaws", []), {}, why="囲めない崩れです")
                            else:
                                tried = pt.erase_fill(cur, mask)
                                dd = diff(cur, tried, mask)
                                # 小さなゴミは全体の差が小さいので、囲みの中の差で変わったかを見る
                                changed = (dd["inside"] or 0) >= 10
                        if tried is not None and dd is not None and tried is not cur:
                            # 門: 模型を使わない直し（回す・太らせる・消す・埋める・光を置く）も、前より汚くなるなら採らない
                            gated = admit(cur, tried, f"「{item}」の直し（{mend_name}）")
                            if gated is cur:
                                tried = cur
                                dd = diff(cur, tried)
                                dd["outside"], dd["inside"] = dd["mean"], dd["mean"]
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
                                set_state(f"直しを採る: {item}", image=tried, edit={"phase": names[i], "item": item, "tool": op})   # 門を通した絵（上の admit）
                                # 窓に渡すのは judge が確かめ直して採ったあと（戻す絵を筆の待ち行列に入れない）
                                s["image"] = mrow["image"] = save_img(tried, i, f"{names[i]}-直し", publish=False)
                                s["status"] = "done"
                                outcome = "applied"
                            else:
                                say(f"直しで絵がほとんど変わらなかったので（差 {dd['mean']}）、次の手で直し直します")
                                s["status"] = "unchanged"
                                outcome = "idle"
                                hand_state(tkey(i, item))["idle_op"] = op   # 同じ操作は同じ絵しか出さない。次は別の操作だけ
                    else:
                        k = int(s.get("k", 0))
                        # 直しの種は別の名前に置く。draw の引数 seed に代入すると、利用者が選んだ構図からの描き直し
                        # （初めの種 + RESTART_RESEED × n）がこの直しの種から数えてしまい、同じ頼みと種で同じ絵に戻らなかった
                        mseed = st["seed"] + 509 * (k + 1) + 31 * i + 7 * len(row["mends"])
                        full = False
                        attempted = False
                        # 絵全体を描き直す直し（前の COMPOSITION_ITEMS の絵全体の refine）はしない。どの工程でも絵の全体を描き直さない（F19）
                        if True:
                            mask = mend_mask(cur, how) if cur is not None else None
                            spent_ = False
                            if mask is not None and how.get("mask") != "pen":
                                m = _grow(mask, GROW * k)
                                r = GROW * k
                                while r > 0 and _share(m) > max(_share(mask), GROW_MOST):   # 広げすぎて絵全体の描き直しにならないようにする
                                    r //= 2
                                    m = _grow(mask, r)
                                how["grown"] = r   # 実際に広げた量。同じ結果の手の見分け（hand_key）に使う
                                # 広げすぎを戻した結果、前に同じ結果で尽きた手と同じ囲みになった。同じ手を同じ結果で繰り返さず、表の次の手へ移る
                                spent_ = hand_key(how, s.get("flaws", []), k) in (hand_state(tkey(i, item)).get("spent") or [])
                            if mask is None:
                                s["status"] = "skipped"
                                queue_fix(i, item, s.get("flaws", []), {}, why="囲めない崩れです")
                            elif spent_:
                                s["status"] = "skipped"
                                hs_ = hand_state(tkey(i, item))
                                hs_["h"] = max(hs_["h"], k + 1)
                                hs_["fails"] += 1   # 尽きた手と同じなので、試して進まなかった手と同じに数える（表の数で必ず終わる）
                                if hs_["h"] >= hand_count(i, item):
                                    queue_fix(i, item, s.get("flaws", []), before_res,
                                              why=f"同じ直しを掛けても同じ結果が続き、表の手（{hand_count(i, item)} 通り）も全部試しました")
                                else:
                                    say(f"「{item}」の手 {k + 1} は、尽きた手と同じ囲み（広げる量 {r}）になるので掛けず、次の手へ移ります")
                                    queue_fix(i, item, s.get("flaws", []), before_res)
                            else:
                                if how.get("mask") == "pen":
                                    strength, m = MEND[0], mask
                                else:
                                    strength = (FIXES[min(k, len(FIXES) - 1)] if how.get("mask") == "regions"
                                                else (REPAINT if k == 0 else MEND[min(k, len(MEND) - 1)]) if how.get("mask") == "wear"
                                                else (SHINE if k == 0 else MEND[min(k, len(MEND) - 1)]) if how.get("mask") == "eyes"
                                                else MEND[min(k, len(MEND) - 1)])
                                words = phase_prompt(i)   # 頼みの言葉はそのまま（頭に足さない・並べ替えない・重みを付けない）
                                # 消してから描くのは、線の絵の上の間違った線だけ（利用者の規則、2026-11-27）。色の絵の囲みは先に消さない
                                # （囲みを丸ごと消して描くと、肌色の四角や白い塊のまま返った。engine.redraw_base）。
                                # 目（光を足す）・影の側（調子）・赤ペン（利用者の印）は、元の絵を土台に描き重ねる
                                clean = how.get("mask") not in ("eyes", "shadow_side", "pen") and pt.line_like(cur)
                                # 手・足・顔・タイヤ・遠近の囲み（regions）も、渡すのは頼みの訳のまま（線の工程も画材の言葉や背景の言葉を足さない）。
                                # 決まった直しの言葉（five fingers など）に置き換えると、頼みの物（手袋・靴・持ち物）が
                                # 囲みの中に渡らず、消してから描く直しで消える。直しを助ける言葉は、下の思考の模型の
                                # 補完として利用者の言葉の後ろにだけ足す（模型が無いときは足さない）
                                # 考える役（atelier/ai/thinker.py）: 思考の模型が、この囲みを直す AI の補完の指示を決める。
                                # 利用者の指示（頼みの言葉）が主で、補完は後ろに足すだけ。直すたびに作り直し、前の答えを持ち越さない。
                                # 強さは上で決めた段（MEND・REPAINT・SHINE）のまま少しずつ上げる。思考の模型の強さ（0.2〜0.85）で
                                # 置き換えると、1 回目から 0.85 で囲みの中を大きく描き替え、段が進んでも少しずつ上がらなくなる。
                                # 思考の模型の役目は直しの言葉だけなので、答えた強さは記録（complement）にだけ残す
                                hint = None
                                if how.get("mask") != "pen":
                                    hint = thinker.complement(
                                        st["prompt"], names[i], item, s.get("flaws", []), how.get("missing") or [],
                                        how.get("regions") or [], st.get("negative") or (), model=think_model, say=say)
                                sent = thinker.merge(words, hint["words"]) if hint and hint.get("words") else words
                                say(f"崩れた所の囲みの中だけを直しています（強さ {strength}）: " + "、".join(s.get("flaws", [])[:3]))
                                tell(words)
                                if sent != words:
                                    say(f"{COMPLEMENT_NOTE}{hint['words']}")
                                # 線の段階（〜線画。線画モードの「線の仕上げ」も）の直しは、絵を広げずに
                                # 描く。線だけの絵に細部の画素数を稼ぐ広げは要らず、広げた分だけ
                                # 1 回の直しが重くなる（画素数 2.25 倍）。色の段階の直しは今までどおり広げる。
                                # 速さも工程ごとに分ける（序盤は軽く、清書以降はそのまま）。
                                # 途中の絵も出す（on_step）。出さないと、直しの間ずっと筆が止まって見える
                                # 線の段階の手・足・顔は、線の絵ではなく土台（色の絵）の囲みの中だけを描き直し、その囲みの線を新しい土台から抜き直す。
                                # 手・足の指は線の絵からは読めず、線画の検品は土台で測る。線の絵だけを描き直しても測る絵が変わらず、
                                # 何度直しても進まなかった（アタリで土台を直してラフを抜き直すのと同じ形にした。利用者の決まり、2026-12-05）。
                                # 読めない手（読めるか）の囲みも同じ（読めるかは土台で測る）
                                on_base = (names[i] in ("線画", "線の仕上げ") and item in items.REGION_ITEMS + (items.READABLE,) and how.get("mask") == "regions"
                                           and (st.get("base") or {}).get("image") is not None and st["base"]["image"].size == cur.size)
                                src = st["base"]["image"] if on_base else cur
                                s0 = steps(stage_steps(i))
                                try:
                                    raw = painter.redraw(sent, mseed, src, m, strength=strength, clean=False if on_base else clean, on_step=on_step,
                                                         # 線だけの絵は広げずに描く。土台（色の絵）の手・足・顔は、線の段階でも色の絵なので広げて描く（広げないと潰れる）
                                                         max_scale=1.0 if (not on_base and (i <= 3 or (line_art and i == 4))) else None)
                                finally:
                                    unsteps(s0)
                                if how.get("mask") == "wear":
                                    raw = keep_tone(raw, src, "服・髪・持ち物", m)
                                tried = _inside(raw, src, m)
                                # 囲みの縁の外に残った元の線の欠片を消す後始末はしない。縁の外は囲みの外で、どの直しも
                                # 1 画素も変えない（後始末が囲みの外にある正しい線の端まで消していた）
                                dd = diff(src, tried, m)
                                # 塗りつぶしの見張り: 囲みの中に線や質感があったのに、描き直しで
                                # 平らになっていたら、それは直しではなく塗りつぶして誤魔化した物。
                                # 採用せず元の絵のままにする（形を無くして、判定だけ良く見せない）
                                tex_b = pt.local_texture(src, m)
                                if tex_b >= 10 and pt.local_texture(tried, m) < tex_b * FLAT_KEEP:
                                    say(f"「{item}」の描き直しが囲みの中を塗りつぶしたので、採用しません（形を無くして良く見せる直しはしません）")
                                    tried = src
                                    dd = diff(src, tried, m)
                                    s["rejected"] = True
                                # 斑点の見張り: 描き直しで新しい暗い塊やブツブツが増えていたら採用しない。
                                # 今までこの見張りはディテールの描き重ね（detail_pass）の中だけにあり、
                                # 下塗りの色の直し・影・目の直しなどは斑点を散らかしても採用されていた
                                # 前の絵との差で数える見張り（new_specks・new_bumps）は、色の絵のときだけ使う。線の絵では、
                                # 線を描き直しただけで「新しい暗い塊」に数えられる（本物の線の絵どうしで 1047 個。アタリの手の直しが、
                                # この見張りで 4 回採られなかった記録がある）。線の絵は、下の門（1 枚ずつ測る物差し）だけで見る
                                colored = not pt.line_like(src)   # 線画の手・足・顔は土台（色の絵）を描き直すので、色の絵の見張りを通す
                                if colored and (pt.new_specks(src, tried) > SPECKS_MOST or pt.new_bumps(src, tried) > SPECKS_MOST):
                                    say(f"「{item}」の描き直しで斑点（新しい暗い塊・ブツブツ）が増えたので、採用しません")
                                    tried = src
                                    dd = diff(src, tried, m)
                                    s["rejected"] = True
                                elif names[i] == "仕上げ" and how.get("mask") != "pen":
                                    tried = pt.restore_new_marks(src, tried)
                                    dd = diff(src, tried, m)
                                if tried is not src and how.get("mask") != "pen":
                                    # 門: 囲みの描き直しも、前より汚くなるなら採らない（赤ペンは利用者が囲んだ指示なので、そのまま採る）
                                    gated = admit(src, tried, f"「{item}」の直し")
                                    if gated is src:
                                        tried = src
                                        dd = diff(src, tried, m)
                                        s["rejected"] = True
                                new_base = None
                                if on_base and tried is not src:
                                    # 門を通った土台の囲みから線を抜き直し、線の絵のその囲みだけを替えて継ぎ目をなじませる。線の絵にも門を通す
                                    new_base = tried
                                    mm = _grow(m, 2)
                                    line_new = Image.composite(pt.lines_from(new_base), cur, mm)
                                    line_new, _tries = seam_fix.settle(cur, line_new, mm)
                                    gated = admit(cur, line_new, f"「{item}」の直し（線）", skip=PEN_SKIP)
                                    if gated is cur:
                                        new_base = None
                                        s["rejected"] = True
                                        tried, dd = cur, diff(cur, cur, m)
                                    else:
                                        tried = gated
                                        dd = diff(src, new_base, m)   # 変わったかは、直した土台の囲みの中で見る（抜き直した線は細く、差が小さく出る）
                                elif on_base:
                                    tried, dd = cur, diff(cur, cur, m)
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
                                      **({"complement": hint} if hint and hint.get("words") else {})})
                            mrow = {"phase": names[i], "mend": "赤ペン" if how.get("mask") == "pen" else k + 1, "item": item,
                                    "strength": strength, "found": list(s.get("flaws", [])), "diff": dd["mean"], "outside": dd["outside"],
                                    "inside": dd["inside"], "words": [words], "readable": True, "image": None, "changed": s["changed"],
                                    "visit": visits[i], **({"pen": True} if how.get("mask") == "pen" else {}),
                                    **({"grown": how["grown"]} if "grown" in how else {}),   # 囲みを広げた量（手の見分け）
                                    **({"complement": hint} if hint and hint.get("words") else {})}
                            row["mends"].append(mrow)
                            if s["changed"]:
                                fixes += 1
                                # 門を通した絵（上の admit。赤ペンの直しは利用者の指示なので門の外）
                                set_state(f"直しを採る: {item}", image=tried, edit={"phase": names[i], "item": item, "tool": how.get("mask"), "amount": strength},
                                          **({"base": new_base} if new_base is not None else {}))
                                # 窓に渡すのは judge が確かめ直して採ったあと（戻す絵を筆の待ち行列に入れない）
                                s["image"] = mrow["image"] = save_img(tried, i, f"{names[i]}-{'赤ペンの' if how.get('mask') == 'pen' else ''}直し", publish=False)
                                s["status"] = "done"
                                outcome = "applied"
                            else:
                                # 絵がほとんど変わらなかった直しは空振り。確かめ直しが次の手（囲みを広げ、強さを上げた描き直し）を差し込む
                                say(f"直しで絵がほとんど変わらなかったので（差 {dd['mean']}）、囲みを広げ、強さを替えて直し直します")
                                s["status"] = "unchanged"
                                outcome = "idle"
                    if outcome is not None:
                        # 1 回の直しの出口: 測り直して「進んだ・進まなかった・空振り」の 1 つに分け、1 回だけ数える。
                        # 赤ペンは利用者が囲んだ指示なので、進まなくても戻さない
                        got_r = judge(i, item, s, snap, before_res, outcome, user=how.get("mask") == "pen")
                        if row["mends"]:
                            row["mends"][-1]["result"] = got_r
                elif kind == "ask":
                    why = s.get("why", "")
                    atari_ask = i == 2 and item == ATARI_ASK
                    if atari_ask and atari_stalled:
                        # 手が尽きた項目でも、あとの項目の直し（同じ囲みの中）で崩れが消えていることがある。聞く前に今の土台で測り直し、
                        # 消えた項目では止めない（消えた崩れを理由に色の工程へ進まないのは、止める理由の無い止まり）
                        now_by = measure(2).get("by_item") or {}
                        for it_ in list(atari_stalled):
                            if not now_by.get(it_):
                                atari_stalled.pop(it_, None)
                                remaining.pop(it_, None)
                            else:
                                atari_stalled[it_] = list(now_by[it_])
                    flaws = ([f"{it_}: {f}" for it_, fl in atari_stalled.items() for f in fl] if atari_ask else list(s.get("flaws", [])))
                    if atari_ask and not flaws:
                        s["status"] = "done"   # 聞く前に、ほかの直しで崩れが消えていた
                    else:
                        choices = ["赤ペンで囲んで直す", "言葉を足して直す", "構図から描き直す", "このまま進む"]
                        where = {}
                        if atari_ask:
                            # 残った崩れの場所（直す手が読んだ枠）。利用者が赤ペンで囲む所の手がかりにする
                            got_m = measure(2)
                            kinds_ = {"手": "hand", "足": "foot", "顔": "face", "位置ずれ": "part"}
                            for it_ in atari_stalled:
                                boxes = [list(b) for b, t in (got_m.get("regions") or []) if t == kinds_.get(it_)]
                                if it_ == "骨組みの比":
                                    boxes = [c["box"] for c in ((got_m.get("numbers") or {}).get("chains") or []) if c.get("box")]
                                if boxes:
                                    where[it_] = boxes
                            say("「アタリ」で、手を全部試しても直らない形・数の崩れが残りました。色の工程へは進まず、ここで止めます: "
                                + "、".join(flaws[:4]) + "。直し方を選んでください（止める・このまま進む・言葉を足す・赤ペンで直す）: " + "、".join(choices))
                        else:
                            say(f"「{names[i]}」で崩れが残りました（{why}）: " + "、".join(flaws[:4]) + "。直し方を選んでください: " + "、".join(choices))
                        ans = ask(i, names[i], flaws, choices) if ask is not None else None
                        akind = ans[0] if isinstance(ans, (tuple, list)) else ans
                        s["answer"] = akind
                        if akind == RESTART:
                            # 構図から描き直すのは、利用者が選んだときだけ（AI は崩れを直すために種を替えて描き直さない）
                            say("構図から描き直します（利用者が選びました）")
                            s["status"] = "done"
                            backs += 1
                            row["closed"] = True
                            close_rows(1)
                            set_state("利用者が構図から描き直しを選んだ", back_to=entry[1])
                            st["seed"] = st.get("seed", seed) + RESTART_RESEED * (visits[1] + 1)
                            visits[1] += 1
                            hands.clear()
                            atari_stalled.clear()
                            off_subject.clear()
                            old = plan.need()
                            plan.restart(1, draws, items_by_phase)
                            grew(old)
                        elif akind == WORDS and isinstance(ans, (tuple, list)) and len(ans) > 1 and str(ans[1]).strip():
                            st["prompt"] = f"{st['prompt']}, {str(ans[1]).strip()}"
                            say(f"言葉を足しました: {str(ans[1]).strip()}")
                            s["status"] = "done"
                            old = plan.need()
                            if atari_ask:
                                # アタリで言葉を足したら、今の土台とラフのまま（描き直さずに）アタリをやり直す。足した物は d_wear が土台に描く
                                row["closed"] = True
                                close_rows(2)
                                visits[2] += 1
                                hands.clear()
                                atari_stalled.clear()
                                off_subject.clear()
                                plan.restart(2, draws, items_by_phase)
                            else:
                                hands.pop(tkey(i, item), None)
                                plan.insert([step("recheck", i, item)])   # 足した言葉で測り直し、残れば直す工程を差し込む
                            grew(old)
                        elif akind == REDPEN and isinstance(ans, (tuple, list)) and len(ans) > 1:
                            s["status"] = "done"
                            say("赤ペンで囲んだ所の中だけを直します（利用者が選びました）")
                            old = plan.need()
                            if atari_ask:
                                # アタリの赤ペンは土台に掛ける（線と色の形をそろえる）。直したあと、残っていた項目を全部確かめ直す
                                first = next(iter(atari_stalled), item)
                                pen = {"hand": 0, "tool": "redraw", "where": "pen", "pen": str(ans[1]), "tier": "MEND", "level": 0, "words": "request"}
                                plan.insert([step("mend", 2, first, flaws=flaws, k=0, how=pen)]
                                            + [step("recheck", 2, it_) for it_ in atari_stalled])
                                for it_ in atari_stalled:
                                    hands.pop(tkey(2, it_), None)
                                atari_stalled.clear()
                            else:
                                plan.insert([step("mend", i, item, flaws=flaws, k=0, how={"mask": "pen", "pen": str(ans[1])}),
                                             step("recheck", i, item)])
                                hands.pop(tkey(i, item), None)
                            grew(old)
                        elif akind == GO_ON:
                            # 利用者が進めると選んだ。残った崩れを持ち越し、最後は未完成として出す
                            s["status"] = "done"
                            passed_over += [f"{names[i]}: {x}" for x in flaws]
                            phase_left.setdefault(str(i), {})[item] = []
                            hands.pop(tkey(i, item), None)
                            if atari_ask:
                                atari_stalled.clear()
                        else:
                            asked = {"phase": names[i], "index": i, "item": item, "left": flaws, "why": why, "choices": choices,
                                     "step": plan.number()[0], **({"where": where} if where else {})}
                            s["status"] = "asked"
                            if pause_key:   # 窓のボタンで選んだ答えを持って、この聞く工程から続けられるように残す
                                s["status"] = "todo"
                                entry_step = dict(st)
                                keep_pause(f"「{names[i]}」で崩れが残って止まり、直し方を待っています", {"asked": asked})
                                asked["key"] = pause_key
                            break
            except Exception as e:   # noqa: BLE001  止めて捨てずに、この工程に入ったときの計画と土台を残す
                if not pause_key or isinstance(e, (Stopped, pausekeep.Paused)):
                    raise
                st.clear()
                st.update(entry_step)
                keep_pause(f"「{label}」で一時停止")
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
                finish_phase(i, row)   # 描き直しを頼まれたら、計画は今の位置のあとに積み直してある
            plan.advance()
    except Stopped:
        progress("stopped", left_now)
        (keep / "phases.json").write_text(json.dumps({"history": history, "plan": plan.rows(), "left": left_now, "stopped": True,
                                                      "total": total, "need": plan.need()}, ensure_ascii=False, indent=1, default=str),
                                          encoding="utf-8")
        raise
    rows = [final[k] for k in range(n) if final.get(k) is not None]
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
        try:
            ec = pf.eye_colors(st["image"], points(st["image"]))
        except Exception:   # noqa: BLE001
            ec = {"readable": False}
        final_check["eye_colors"] = ec
    line_layer = st["layers"].get("清書")
    if (st.get("image") is not None and line_layer is not None and line_layer.size == st["image"].size
            and strong_lines):
        # 線は下絵として扱い、色で消えてよい。線を戻して途切れを数えるのは、線を強調する画風の頼みのときだけ
        fixed, n_px = pt.restore_missing_lines(line_layer, st["image"])
        fixed = admit(st["image"], fixed, "最終チェック（線を戻す）", skip=LINE_SKIP)
        if n_px and fixed is not st["image"]:
            say(f"最終チェック: 直しで消えた線（{n_px} 画素）を、清書のレイヤーから戻しました")
            st["image"] = fixed   # 門を通した絵（上の admit）
            final_check["restored"] = n_px
        lm = pt.lines(st["image"])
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
        say("土台と最後の絵を検品で比較できなかったため、未完成として残します")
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
    unresolved = (list(asked["left"]) if asked else []) + passed_over + [f for fl in remaining.values() for f in fl] + ([not_better] if not_better else [])
    unresolved += [f for f in final_check["flaws"] if f not in unresolved]
    if comparison_unreadable:
        unresolved.append("土台と最後の絵を検品で比較できなかった")
    complete = not unresolved
    if complete or (not asked and pause_key):
        pausekeep.clear(pause_key)
    progress("done" if complete else "asked", unresolved)
    out = {"phases": rows, "history": history, "plan": plan.rows(), "left": unresolved, "checked": not comparison_unreadable, "complete": complete,
           "asked": asked, "backs": backs, "total": total, "need": plan.need(), "fixes": fixes,
           "remaining": [f for fl in remaining.values() for f in fl],
           "base": {"severity": base_sev, "flaws": list(base_rec.get("flaws", [])), "kind": base_rec.get("kind")},
           "final_severity": final_sev, "final_check": final_check, "gate": gate_log,
           "checklist": checklist_log[-1]["rows"] if checklist_log else [], "checklists": checklist_log,
           "edits": list(st.get("edits") or []), "atari_stalled": dict(atari_stalled),
           # 利用者の指示（頼みの言葉）と AI の補完の指示を、別の欄として並べて残す
           "request_words": prompt, "complements": [dict(m["complement"], phase=m["phase"], item=m["item"])
                                                    for r in history for m in (r.get("mends") or []) if (m.get("complement") or {}).get("words")]}
    (keep / "phases.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return {"image": st["image"], **out, "blocked": None, "unresolved": unresolved}
