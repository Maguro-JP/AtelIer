"""Pro モードの「確かめる工程」の項目。工程ごとに確かめる項目と、検品が返した崩れの文をどの項目に振り分けるかを決める。

崩れの文は検品ごとに形が違う（「手 1: 指が 6 本」「重心が足の上に無い（0.7）」など）。項目ごとに確かめ・直し・確かめ直しを
分けるため、文の中の語で 1 つの項目に振り分ける。語の並びは、広い語より狭い語を先にする
（「反転すると顔が…」を顔ではなく反転に、「重心が足の上に無い」を足ではなく重心に、「目の光が無い」を顔ではなく目の光に入れる）。
どの項目の語にも当たらない崩れは「ほかの崩れ」に入れ、黙って捨てない（検品から崩れを逃がさない）。
"""
from __future__ import annotations

import re

UNREADABLE = "検品できませんでした"   # 読めない絵は崩れとして扱う（「崩れが無い」にしない）
OTHER = "ほかの崩れ"
READABLE = "読めるか"

# (項目, 当たる語)。上から順に見て、最初に当たった項目に入れる
# 「足」は「手」より先に見る（「足 1: 指が 6 本」は「指」を含むので、手より先に見ないと手になってしまう）
# 新しい検品の項目は、同じ語を含む古い項目より先に見る（「線の強弱」は「線」より先、「色のにじみ」は「色」より先、「画角」は「地平線」の「線」より先）
# 「左右対称」は「タイヤの丸み」より先に見る（「左右のタイヤの大きさが違う」は「タイヤ」を含むので、対称より先に見ないとタイヤの丸みになってしまう）
# 「遠近の収束」は「線の途切れ」より先に見る（「遠近の収束が無い（線の角度の差 …）」は「線」を含むので、収束より先に見ないと線の途切れになってしまう）
KEYWORDS = [
    (READABLE, ("検品できません",)),
    # 下描き（アタリの線）の崩れは、土台の崩れとは別の項目で数える。文に「離れ」「人数」を含むので先に見る
    ("下描きの欠片", ("下描きの欠片",)),
    ("下描きのずれ", ("下描きのずれ",)),
    ("反転して見る", ("反転",)),
    ("縮めて見る", ("縮める",)),
    # 絵の面の崩れ（atelier/qc/picture_flaws.py）。文に「脚」「目」「線」を含むので、骨組み・顔・線より先に見る
    ("透け", ("透けている所",)),
    ("目の色", ("目の色",)),
    ("端の筋", ("縦の筋",)),
    # 「体が多い（人 2 人…）」は人数の崩れ。前は「ほかの崩れ」に入り、人数の直しにも人数の数えにも入らなかった
    ("人数", ("人数", "体が多い")),
    # 架空の物の崩れ文は「描かれていない」を含むので、描かれていない物より先に見る
    ("架空の物", ("架空の物",)),
    ("物の重複", ("物の重複",)),
    ("説明の付かない物", ("説明の付かない",)),   # 第2段（消し込み）。崩れには数えず記録して知らせるだけ。この言葉が届いても直さない（phases.REPORT_ONLY）
    ("描かれていない物", ("描かれていない", "追加指示")),
    ("頼んでいない物", ("頼んでいない",)),
    ("頼み", ("頼み",)),
    ("画面の重さ", ("重さ",)),
    ("重心", ("重心",)),
    ("等身", ("等身",)),
    ("骨組みの比", ("骨", "腕", "脚", "頭")),
    ("位置ずれ", ("離れている", "つながっていない")),
    ("建物の縦線", ("縦の線",)),
    ("窓の並び", ("窓の並び",)),
    ("空と地面", ("空と地面",)),
    ("車輪の数", ("車輪",)),
    ("物の数", ("物の数",)),
    ("文字", ("文字",)),
    ("模様", ("模様",)),
    ("調べた項目", ("調べた項目",)),
    ("目の光", ("目の光",)),
    ("水の光", ("水の光", "水に光")),
    ("葉のつや", ("葉のつや", "葉につや")),
    ("遠近の収束", ("遠近", "収束", "消失点")),
    ("足", ("足",)),
    ("手", ("手", "指")),
    ("顔", ("顔", "目")),
    ("画角", ("傾いている", "地平線")),
    ("線の強弱", ("強弱",)),
    ("線の途切れ", ("輪郭", "線")),
    ("ディテール", ("ディテール",)),
    ("ゴミ", ("ゴミ", "汚れ")),
    ("背景", ("背景が違う",)),
    ("光の向き", ("光の向き",)),
    ("影の締まり", ("影の締まり",)),
    ("影", ("影",)),
    ("斑点", ("斑点",)),
    ("塗り残し", ("塗り残し",)),
    ("色のにじみ", ("にじみ", "はみ出")),
    ("色の薄さ", ("色が付いていない", "色が薄い")),
    ("色の差", ("色",)),
    ("左右対称", ("左右対称", "左右のタイヤ")),
    ("タイヤの丸み", ("タイヤ",)),
]

# 工程ごとに、計画に初めから並べる確かめる項目（phases.PHASES と同じ順）。崩れが出た項目がこの表に無ければ、その工程の確かめの最後に足す
PHASE_ITEMS = [
    ["頼み"],                                       # 目的
    ["人数", "描かれていない物", "頼んでいない物", "物の重複", "架空の物", "画面の重さ", "重心", "等身", "骨組みの比", "手", "足", "顔", "位置ずれ", "画角"],
    # サムネイル（形・構図・数を全部ここで測るだけ。直さない。崩れはアタリで確かめる物の一覧に入れ、アタリで直す）
    ["人数", "描かれていない物", "頼んでいない物", "物の重複", "架空の物", "画角", "画面の重さ", "重心", "等身", "位置ずれ", "骨組みの比", "手", "足", "顔", "背景"],
    # アタリ（直すのはここだけ）。人の描き方の順: 数と物を直し、構図を動かして整え（変形）、部位を直す。
    # 動かすと継ぎ目が変わるので、部位の直しは変形のあと。下描きとその確かめは DRAFT_ITEMS（描き終えた土台に 1 回だけ描き重ねる）
    ["ゴミ", "線の途切れ"],   # 線画（ペンで描く+清書）。線画が直すのは線の事だけ。パーツ（手・足・顔・頼んだ物）は
    # 線画でも測る（状態の把握と、清書までに検品を済ませるため）が、直しはしない。線画はただの
    # スタートラインで、ここで完成にしようとするのがおかしい（利用者の指摘、2026-11-27）。
    # パーツの直しはアタリ（下描き）と仕上げ（最終の検品と直し）でやる。線の途切れは一番最後に
    # 見る（途中の直しで切れた線も、最後の確かめで拾う）
    ["色の差", "色のにじみ", "斑点", "塗り残し", "色の薄さ"],     # 下塗り
    ["光の向き"],                                    # 光源
    ["影"],                                          # 影
    ["目の光", "水の光", "葉のつや"],                # ハイライト
    ["ディテール"],                                  # ディテール（頼みの言葉だけで描き足す。描き足しで増えた汚れを工程の入り口の色に戻す）
    ["縮めて見る", "反転して見る", "タイヤの丸み", "左右対称", "遠近の収束"],   # 仕上げ（ゴミは数えるだけ。消すのは清書だけ）。
    # 骨組みの比などの形・数は仕上げでは直さない（サムネイルとアタリで直しきる。後の工程が崩したら、その工程の出力を採らない）。
    # パーツ（手・足・顔）は囲み直しを仕上げでもやる（利用者の規則）。初めの並びには入れず、仕上げの検品が
    # 見つけたら、その工程が扱う項目（phases の covers）として確かめる工程を足す
]

# アタリの下描き（直し終えたラフに 1 回だけ描き重ねる）のあとの確かめ。線の絵で読める物だけを見る
DRAFT = "下描き"
DRAFT_ITEMS = ["下描きのずれ", "下描きの欠片"]

# 検品の枠（手・足・顔の箱）で囲んで直す項目
REGION_ITEMS = ("手", "足", "顔")

# 形・構図・数の項目。サムネイルは測るだけで、アタリで直しきり、線画から後の工程では直さない（パーツ＝手・足・顔だけは
# 例外で、囲みの中だけを直す小さな直しを仕上げでもやる。利用者の規則: パーツの直しはアタリと仕上げ）。
# 後の工程で直そうとすると、色の付いた絵の上で同じ崩れを何度も囲み、直しが空振りして絵を崩した（本物の回の記録で、
# アタリで直りきらなかった手の指が仕上げでもう一度見つかり、仕上げの直しも空振りして未完成で終わった）。
# 線画から後で新しく出たら、その工程が崩した物なので、その工程の出力を採らずに前の絵で進む
SHAPE_ITEMS = ("人数", "描かれていない物", "頼んでいない物", "物の重複", "架空の物", "画面の重さ", "重心", "等身", "骨組みの比", "手", "足", "顔",
               "位置ずれ", "画角")
REQUEST_ITEMS = ("描かれていない物", "頼んでいない物")   # 前の「頼んだ物」。足りない物と余計な物は直し方が逆なので分ける

# 頼みの言葉のうち、人数を決める言葉（1girl、2boys、solo など）
PEOPLE_TAG = re.compile(r"^(\d+\+?(girl|boy|other)s?|solo|multiple (girls|boys)|no humans)$")


def checklist(prompt: str, kind: str, thumb_flaws=(), base_hands=None, points=None) -> list[dict]:
    """アタリを描き始める前に作る、アタリで確かめる物の一覧。返すのは {"item", "what", "from"} の並び。

    項目は 3 つの出どころから作る。頼みの言葉（何人、頼んだ物・服・色・ポーズの言葉 1 つずつ）、
    題材の種類で決まる形の項目（人なら手・足・顔・重心・等身・骨組みの比・位置ずれ・画角）、
    サムネイルの絵の検品の結果（見つけた崩れ、土台で読めた手・足・顔の数と位置、体の点の数）。
    アタリの確かめは、この一覧の項目が全部通るまで、土台の囲みの中の直しと変形を続ける（線画へ持ち越さない。
    種を替えて描き直さない）。手が尽きて直らない崩れは、アタリで止めて利用者に渡す"""
    rows: list[dict] = []
    tags = [t.strip() for t in str(prompt or "").split(",") if t.strip()]
    for t in tags:
        if PEOPLE_TAG.match(t.lower()):
            rows.append({"item": "人数", "what": t, "from": "頼み"})
        else:
            rows.append({"item": "描かれていない物", "what": t, "from": "頼み"})
    if kind == "person":
        shape = [("手", "指の数と形"), ("足", "指の数と形"), ("顔", "目の高さと形"), ("重心", "立てるか"), ("等身", "等身"),
                 ("骨組みの比", "腕と脚の長さ"), ("位置ずれ", "体から離れた物が無いか"), ("画角", "地平線の傾き")]
    elif kind == "face":
        shape = [("足", "指の数と形"), ("顔", "目の高さと形"), ("位置ずれ", "体から離れた物が無いか"), ("画角", "地平線の傾き")]
    else:
        shape = [("画面の重さ", "重さの片寄り"), ("位置ずれ", "離れた物が無いか"), ("画角", "地平線の傾き")]
    rows += [{"item": it, "what": what, "from": "形"} for it, what in shape]
    seen = base_hands if isinstance(base_hands, dict) else {}
    for key, name in (("hands", "手"), ("feet", "足"), ("faces", "顔")):
        got = [x for x in (seen.get(key) or []) if isinstance(x, dict)]
        if got and (kind == "person" or name != "手"):
            where = "、".join(str([int(v) for v in x["box"]]) for x in got if x.get("box"))
            rows.append({"item": name, "what": f"{len(got)} つ" + (f"（位置 {where}）" if where else ""), "from": "サムネイル"})
    if points:
        rows.append({"item": "骨組みの比" if kind == "person" else "位置ずれ", "what": f"体の点 {len(points)} 個", "from": "サムネイル"})
    for f in thumb_flaws or ():
        rows.append({"item": item_of(f), "what": str(f), "from": "サムネイルの崩れ"})
    return rows


def checklist_line(rows) -> str:
    """一覧を 1 行の知らせにする（項目ごとにまとめる）"""
    order: list[str] = []
    what: dict[str, list[str]] = {}
    for r in rows:
        if r["item"] not in what:
            order.append(r["item"])
            what[r["item"]] = []
        if r["what"] not in what[r["item"]]:
            what[r["item"]].append(r["what"])
    return "アタリで確かめる物: " + "、".join(f"{it}（{'・'.join(what[it])}）" for it in order)


# 手・足・顔の検品の文は「手 2: …」「足 1: …」「顔 1: …」と、頭に部位と番号が付く。頭で決まる文は、中の語では決めない
# （「手 2: 指が足りない」は「足りない」の「足」に当たって足の項目に入り、足の枠で直そうとして手が直らなかった）。
# 番号の無い頭（手で見た検品の「顔: …」など、atelier/qc/manual_check.py）も同じに扱う
PART_HEAD = re.compile(r"^(手|足|顔) ?\d* ?[:：]")
# 「足りる・足りない」の「足」は部位の足ではない。語で振り分けるときは外して見る
# （頭の無い「目が足りない」「指が足りない」が足の項目に入っていた）
NOT_FOOT = re.compile(r"足り|足す|足し|足さ|付け足")


def item_of(flaw: str) -> str:
    text = str(flaw)
    head = PART_HEAD.match(text)
    if head:
        return head.group(1)
    plain = NOT_FOOT.sub("", text)
    for item, words in KEYWORDS:
        if any(w in plain for w in words):
            return item
    return OTHER


def split(flaws) -> dict[str, list[str]]:
    """崩れの文を項目ごとに分ける（項目の順は崩れの出た順）"""
    out: dict[str, list[str]] = {}
    for f in flaws:
        out.setdefault(item_of(f), []).append(str(f))
    return out


# 進みの比べ。項目ごとの「範囲までの距離」と、その細かさ（これ以上下がった直しだけを進んだと数える）。
# 前は崩れの文の中の数（phases._severity）で比べていて、等身が 1.8 から 1.95 へ良くなっても数が増えたので「悪くなった」と数え、
# 画面の重さは文に数が無くていつも 1 で、どれだけ寄せても進んだと数えられなかった。式と細かさは私の推測の値
FINE = {"等身": 0.05, "画面の重さ": 0.02, "重心": 0.05, "骨組みの比": 0.05, "画角": 0.5}
COUNT_FINE = 1.0     # 数の項目（人数、描かれていない物、手・足・顔の崩れの数…）の細かさ
SEVERITY_FINE = 0.5  # 表に無い項目（色・光・線の工程の項目）は今までどおり崩れの重さで比べる
BONE_MOST = 2.2      # 骨の長さの比の範囲（atelier/qc/sanity.py の BONE_MOST と同じ）
COUNTED = ("人数", "描かれていない物", "頼んでいない物", "物の重複", "架空の物", "手", "足", "顔", "下描きの欠片", "下描きのずれ", READABLE, UNREADABLE)


def severity(flaws) -> float:
    """崩れの重さ（phases._severity と同じ物差し）。文の数に、（）の中の 1 以上の数を足した物"""
    total = float(len(flaws))
    for f in flaws:
        for n in re.findall(r"（[^）]*?(\d+(?:\.\d+)?)", str(f)):
            if float(n) >= 1:
                total += float(n)
    return total


def _ratios(flaws, numbers):
    got = [float(r) for r in (numbers.get("bones") or []) if r]
    if got:
        return got
    out = []
    for f in flaws:
        for n in re.findall(r"(\d+(?:\.\d+)?)", str(f)):
            if float(n) > 0:
                out.append(float(n))
    return out


def fine(item) -> float:
    """項目の細かさ。距離がこれ以上下がった直しだけを進んだと数える"""
    if item in FINE:
        return FINE[item]
    return COUNT_FINE if item in COUNTED or item == "位置ずれ" else SEVERITY_FINE


def distance(item, flaws, numbers=None) -> float:
    """項目の「範囲までの距離」。崩れが無ければ 0。数の項目は崩れの数、範囲の項目は範囲の端からの離れ。
    範囲の値が測れていなければ（数字が無い）、崩れがある限り細かさより大きい値にして、無いことにしない"""
    import math
    flaws = list(flaws or [])
    if not flaws:
        return 0.0
    numbers = numbers or {}
    from atelier.ai import phase_tools as pt

    def at_least(v):
        return max(float(v), fine(item))   # 崩れの文がある限り 0 にしない（読めた数字が範囲の端ちょうどでも）
    if item == "等身" and numbers.get("heads") is not None:
        hd = float(numbers["heads"])
        return at_least(max(0.0, pt.HEADS[0] - hd, hd - pt.HEADS[1]))
    if item == "画面の重さ" and numbers.get("weight_x") is not None:
        return at_least(max(0.0, float(numbers["weight_x"]) - pt.WEIGHT_MOST))
    if item == "重心" and numbers.get("balance") is not None:
        return at_least(max(0.0, float(numbers["balance"]) - pt.BALANCE_MOST))
    if item == "画角" and numbers.get("horizon_tilt") is not None:
        return at_least(max(0.0, abs(float(numbers["horizon_tilt"])) - pt.HORIZON_TILT_MOST))
    if item == "骨組みの比":
        rs = _ratios(flaws, numbers)
        if rs:
            return at_least(max(max(0.0, abs(math.log(r)) - math.log(BONE_MOST)) for r in rs))
        return float(len(flaws))
    if item == "位置ずれ" and numbers.get("detached") is not None:
        return at_least(float(numbers["detached"]))
    if item in COUNTED:
        return float(len(flaws))
    return severity(flaws)


# 崩れの種類ごとの手の表（アタリで土台を直す手）。有限で、決めた順に試す。1 つの手は進んでいる間は続けて掛け、
# 進まなかったら次の手へ移る。種だけを替えて同じ手を繰り返すことはしない（候補を描かせて選ぶのと同じくじ引きになる）。
# tool: redraw（囲みの中だけを模型で描く）、erase（近い外の画素を写して消す）、変形（phase_moves）、そのほか下描きの道具。
# tier と level は強さの段（phases.FIXES / MEND / REPAINT の何段目か）、grow は囲みを GROW 画素ずつ何段広げるか
HANDS = {
    "人数": [{"tool": "erase", "where": "people"},
             {"tool": "redraw", "where": "people", "words": "background", "tier": "MEND", "level": 0},
             {"tool": "redraw", "where": "people", "words": "background", "tier": "MEND", "level": 0, "grow": 1},
             {"tool": "redraw", "where": "people", "words": "background", "tier": "MEND", "level": 0, "grow": 2}],
    "描かれていない物": [{"tool": "redraw", "where": "place", "words": "request", "tier": "REPAINT", "level": 0},
                         {"tool": "redraw", "where": "place", "words": "request", "tier": "MEND", "level": 0, "grow": 1},
                         {"tool": "redraw", "where": "place", "words": "request", "tier": "MEND", "level": 2, "grow": 1},
                         {"tool": "redraw", "where": "place", "words": "request", "tier": "MEND", "level": 4, "grow": 2}],
    "頼んでいない物": [{"tool": "redraw", "where": "unasked", "words": "request", "tier": "MEND", "level": k} for k in range(6)],
    # 架空の物（タガーが知らず、検出器が探して見つからなかった頼んだ物）は、描かれていない物と同じく置き場を聞いて
    # その囲みの中だけに頼みの言葉で描く。物の重複は、頼んでいない物と同じく重なった物の所を囲み、その中だけを頼みの言葉で描き直す
    # （重なった物の名前は打ち消しに渡さない。頼んだ物そのものなので、打ち消すと 1 つも描かれなくなる）
    "架空の物": [dict(h, what="fictional") for h in (
        {"tool": "redraw", "where": "place", "words": "request", "tier": "REPAINT", "level": 0},
        {"tool": "redraw", "where": "place", "words": "request", "tier": "MEND", "level": 0, "grow": 1},
        {"tool": "redraw", "where": "place", "words": "request", "tier": "MEND", "level": 2, "grow": 1},
        {"tool": "redraw", "where": "place", "words": "request", "tier": "MEND", "level": 4, "grow": 2})],
    "物の重複": [{"tool": "redraw", "where": "unasked", "what": "duplicates", "words": "request", "tier": "MEND", "level": k} for k in range(6)],
    "画角": [{"tool": "rotate_canvas"}, {"tool": "rotate_background"}],
    "画面の重さ": [{"tool": "shift"}],
    "重心": [{"tool": "lean", "part": 1.0}, {"tool": "lean", "part": 0.5}],
    "等身": [{"tool": "head_scale"}],
    "位置ずれ": [{"tool": "erase_bits"}, {"tool": "pull_in"}],
    "骨組みの比": [{"tool": "redraw", "where": "bones", "words": "request", "tier": "MEND", "level": k, "grow": g}
                   for k, g in ((0, 0), (1, 0), (2, 1), (3, 1), (4, 2))],
    "手": [{"tool": "redraw", "where": "parts", "words": "request", "tier": "FIXES", "level": k, "grow": g}
           for k, g in ((0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2))],
    "下描きの欠片": [{"tool": "erase_fragments"}],
    "下描きのずれ": [{"tool": "draft_back"}],
}
HANDS["足"] = HANDS["手"]
HANDS["顔"] = HANDS["手"]
# 読めない手・足・顔は崩れとして直す（読めないのを「崩れが無い」にしない）。囲みは検品の枠か、体の点の周りの部位の大きさの枠
HANDS[READABLE] = [dict(h, where="unread") for h in HANDS["手"]]
