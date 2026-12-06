"""チャットの一言を、行う操作と引数の決まった形（Op）に読む。

前は、チャットの一言が操作になるのは commands.WORDS の言葉に合う短い頼みだけで、「背景をぼかして」「色を少し暖かく」
「右手を下げて」は相談として言葉の模型に回り、模型が無ければ「会話には答えられません」で何もしなかった。
「新しいレイヤーを作って」「この絵を拡大して」も、言葉の決まりが「レイヤーを足」「絵を拡大」の形しか持たず、何もしなかった。

ここでは 1 つの一言を、Op（kind と arg）の 1 つに決める。
- 言葉の模型があれば、一言を JSON の {"op": ..., "arg": ...} に直させ、名前と引数が一覧に合うかを確かめてから使う。
  形に合わない答え（一覧に無い名前、加工の名前の誤り、JSON でない）は捨てて、言葉の決まりで読む。
- 言葉の模型が無ければ、言葉の決まり（RULES）で読む。
- どちらでも決まらなければ "unknown" を返し、窓は何が分からなかったかを 1 行で返す（黙って何もしないことをしない）。

描くワード（描画の模型への設定）は、ここでは変えない。描く Op の arg はこの回だけ使う言葉で、欄には入れない。
描くワードを変える頼みは atelier/words/chat_words.py が先に読む。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

# 調整（絵の色や明るさを、模型を使わずに少し変える）の種類。窓の adjust_picture が受ける
ADJUST = {
    "warm": "暖かく", "cool": "冷たく", "bright": "明るく", "dark": "暗く",
    "vivid": "鮮やかに", "mute": "落ち着いた色に", "contrast": "くっきり", "soft": "柔らかく",
}

# Op の種類。help は言葉の模型に見せる説明（小さい模型でも読めるよう英語の短い文）
KINDS = {
    "command": "run one app command by name (arg = command name, e.g. undo, redo, add_layer, save, pen, eraser, fit)",
    "color": "set the brush color (arg = color name or #rrggbb)",
    "size": "set the brush size in pixels (arg = number)",
    "draw": "draw a new picture (arg = what to draw in the user's words, empty = the current prompt)",
    "draw_many": "draw several pictures (arg = number of pictures)",
    "fix": "redraw part of the current picture by an instruction such as 'make the eyes bigger' (arg = the instruction)",
    "finish": "apply an effect or style to the current picture (arg = effect name from the list)",
    "adjust": "slightly change colors without AI (arg = one of " + ", ".join(ADJUST) + ")",
    "blur_bg": "blur the background of the current picture",
    "chat": "the user asks a question or wants advice, not an operation",
    "unknown": "you cannot tell what to do",
}


@dataclass
class Op:
    kind: str
    arg: str = ""
    source: str = "rule"   # "model" か "rule"（どちらで読んだか。試験と知らせに使う）

    def __eq__(self, other):
        return isinstance(other, Op) and (self.kind, self.arg) == (other.kind, other.arg)


# ---- 言葉の決まり ----
_POLITE = r"(?:ください|下さい|ちょうだい|くれ|ね|よ)?[。！!\s]*$"
_ADJ_AMOUNT = re.compile(r"(少し|ちょっと|やや|軽く|もう少し|もっと|すごく|かなり|とても)")

_ADJUST_RULES = [
    ("warm", r"(暖か|温か|あたたか|あったか|ぬくも|暖色|赤みを?足|黄みを?足|warm)"),
    ("cool", r"(冷た|つめた|涼し|ひんやり|寒色|青みを?足|cool)"),
    ("bright", r"(明るく|明るい感じ|明るめ|明るさを?上|あかるく|brighter|lighten)"),
    ("dark", r"(暗く|暗い感じ|暗め|明るさを?下|くらく|darker|darken)"),
    ("vivid", r"(鮮やか|あざやか|彩度を?上|色を?濃く|vivid)"),
    ("mute", r"(彩度を?下|色を?薄く|落ち着いた色|落ち着かせ|落ち着いた感じ|くすませ)"),
    ("contrast", r"(コントラストを?(上|強|つけ)|くっきり|メリハリ)"),
    ("soft", r"(コントラストを?(下|弱)|柔らかく|やわらかく)"),
]

# 加工の言い方（finishers の名前）。「〜風にして」「〜にして」「〜に変えて」の形で拾う
_STYLE_NAMES = {
    "水彩": "style_watercolor", "厚塗り": "style_thick", "アニメ塗り": "style_anime", "アニメの塗り": "style_anime",
    "セル画": "style_cel", "鉛筆画": "style_pencil", "鉛筆": "style_pencil", "色鉛筆": "style_colored_pencil",
    "墨絵": "style_sumie", "水墨画": "style_sumie", "ガッシュ": "style_gouache", "マーカー": "style_marker",
    "漫画": "style_manga", "モノクロ": "style_manga", "フィギュア": "style_figure",
}
_STYLE_RE = "|".join(sorted(map(re.escape, _STYLE_NAMES), key=len, reverse=True))
_FINISH_PHRASES = [
    ("face", r"顔を?(整え|綺麗に|きれいに|直)"),
    ("clean", r"(塗りの?むらを?|むらを?)(均|なら|消|取)"),
    ("denoise", r"ざらつきを?(抑え|消|取)|ノイズを?(消|取)"),
    ("detail", r"(ディテール|細部|描き込み)を?(足|追加|増)"),
    ("retouch", r"線と塗りを?整え"),
    ("ink", r"(清書|ラフを?清書)"),
    ("refine", r"(仕上げて|軽く描き直して仕上げ)"),
    ("air_holy", r"神々しい光"),
    ("air_komorebi", r"木漏れ日"),
    ("air_haze", r"霞"),
]

# 操作の一覧（commands.COMMANDS の名前）に回す言い方。commands.by_words の言葉に足りない言い方をここで補う
_COMMAND_RULES = [
    ("undo", r"^(元に戻|もとに戻|戻して|取り消|やっぱり戻|一つ戻|1つ戻|ひとつ戻|undo)"),
    ("redo", r"^(やり直して$|やり直し$|redo)"),
    ("add_layer", r"(新しい|新規)?レイヤーを?(作|足|追加|増や|一枚|1枚)|新しいレイヤー"),
    ("delete_layer", r"(この|今の)?レイヤーを?(消|削除|捨て)"),
    ("hide_layer", r"レイヤーを?(隠|非表示|見えなく)"),
    ("show_layer", r"レイヤーを?(表示|出して|見せ)"),
    ("merge_visible", r"レイヤーを?(結合|まとめ|一つに|1つに)"),
    ("clear_marks", r"(赤ペン|印)の?(印)?を?(全部|すべて)?(消|外|取)"),
    ("select_all", r"(全部|すべて|全体)を?選択"),
    ("deselect", r"選択を?(解除|外|やめ|取り消)"),
    ("save", r"^(保存|セーブ|save)"),
    ("export_png", r"PNG|png"),
    ("export_psd", r"PSD|psd"),
    ("fit", r"全体を?(表示|見せ|見え)|画面に合わせ"),
    ("actual", r"等倍|100\s*%"),
    # 「目を大きくして」を拡大と取らない（部位の頼みは直す）。拡大は絵そのものか、何も付かない「拡大して」だけ
    ("upscale", r"^((この|今の)?(絵|画像)を?)?(2\s*倍|２倍|二倍)?に?(拡大|大きく)して|高解像度|解像度を?上"),
    ("draw_again", r"もう一(度|回)描|描き直して$"),
    ("stop", r"^(止めて|とめて|中止|ストップ|やめて)"),
    ("models", r"(絵の)?模型の?(一覧|管理)"),
    ("transparent", r"透過|背景を?(透明|消して|抜いて)|切り抜"),
    ("lineart", r"線画(だけ|を)?(取り出|抜き出|にして|に変え|に)"),
    ("pixel", r"ドット絵(に|風)"),
    ("chibi", r"(ちびキャラ|デフォルメ)(に|風)"),
    ("pen", r"^ペン(に|へ)"),
    ("eraser", r"消しゴム(に|へ|を使)"),
    ("eyedropper", r"スポイト"),
    ("redpen", r"^赤ペン(に|へ|を使)(して|切り替え|変え)?"),
    ("tour", r"使い方を?(教え|案内)|ツアー"),
]

# 囲んだ所や絵の一部を直す頼み（部位 + 変える動詞）。部位が無い「いい感じに」は直す頼みと取らない
_PARTS = (r"(目|瞳|眉|鼻|口|唇|耳|顔|頬|髪|前髪|髪の毛|頭|首|肩|腕|右腕|左腕|手|右手|左手|指|足|右足|左足|脚|胴|腰|胸|服|袖|スカート"
          r"|靴|帽子|背景|空|光|影|表情|ポーズ|向き|線|色)")
_CHANGE = r"(大きく|小さく|長く|短く|太く|細く|下げ|上げ|曲げ|伸ば|広げ|狭め|開い|閉じ|笑顔に|赤く|青く|白く|黒く|濃く|薄く|消して|足して|変えて|直して|整えて|描き足)"
_FIX = re.compile(rf"{_PARTS}.{{0,8}}?(を|が|は|の)?.{{0,6}}?{_CHANGE}")
# 絵の部位の色（「髪の色」「服の色」「背景の色」）。「線の色」は筆の線の色、「背景色」は描く色と対の背景色（swap_colors）として
# 部位に数えない（どちらも絵ではなく筆の設定の言い方なので、今までどおり筆の色の決まりで読む）
_PART_COLOR = re.compile(rf"(?!線|色|背景色){_PARTS}の?(色|カラー)")
_MANY = re.compile(r"(\d+|[０-９]+|[一二三四五六七八九十])\s*枚\s*描")
_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_REDPEN = re.compile(r"^(赤ペン|赤ペンで)?(囲んだ|囲った|選んだ)(所|ところ|部分|場所)?(の|を|で|だけ)?\s*")
_QUESTION = re.compile(r"(\?|？|どう(やって|すれば|したら)|どこ|方法|とは|って何|ですか|ますか|には)[。]*\s*$")


def _num(s: str) -> int:
    s = s.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    return int(s) if s.isdigit() else _NUM.get(s, 0)


def _part_color(text: str) -> bool:
    """絵の部位の色を、色の名前を付けて変える頼みか（「髪の色を赤にして」）。筆の色の頼み（「色を赤に」「ペンの色を」）は含まない"""
    from atelier.agent import commands
    m = _PART_COLOR.search(text or "")
    if not m:
        return False
    rest = text[m.end():]
    return bool(re.search(r"#[0-9a-fA-F]{6}", rest)) or any(k in rest for k in commands.COLOR_WORDS)


def by_rules(text: str) -> Op | None:
    """言葉の決まりで読む。読めなければ None"""
    from atelier.agent import commands
    from atelier.agent.assistant import draw_request
    t = (text or "").strip()
    if not t:
        return None
    if _QUESTION.search(t):
        return Op("chat", t)
    core = re.sub(_POLITE, "", t)
    region = bool(_REDPEN.match(core))
    body = _REDPEN.sub("", core) if region else core
    # 描く: 「猫耳の少女を描いて」「2 枚描いて」
    m = _MANY.search(core)
    if m and _num(m.group(1)) > 1:
        rest = (core[:m.start()] + core[m.end():]).strip(" 、をて")
        if not re.sub(r"(い|ください)", "", rest):
            return Op("draw_many", str(min(20, _num(m.group(1)))))
        return None   # 題材のある繰り返しは段取り（chat_plan）に任せる
    if not region and re.match(r"^(もう一(度|回)|もう1回)", core):
        return Op("command", "draw_again")
    want = draw_request(t)
    if want is not None and not region:
        return Op("draw", want)
    if not region and re.fullmatch(r"\s*(今の(描くワード|描く内容)で)?\s*(描いて|描く|かいて|描け)(ください|下さい)?\s*[。！!]*\s*", t):
        # 描く物の無い「描いて」は、今の描くワードで描く（arg が空の draw）。前は決まりで読めず、言葉の模型が無い環境では
        # 「どの操作にするかが分かりませんでした」と返して描かなかった（窓の側の「描いて」の扱いまで届かなかった）
        return Op("draw", "")
    # 調整（色・明るさ）。「背景を暖かく」も調整にする（囲みがあれば窓が囲みの中だけにする）
    for kind, pat in _ADJUST_RULES:
        if re.search(pat, body, re.I) and not re.search(r"(レイヤー|テーマ|ブラシ)", body):
            if kind in ("warm", "cool") and not re.search(r"(色|絵|全体|雰囲気|トーン|少し|ちょっと|もっと|暖か|冷た|^)", body):
                continue
            return Op("adjust", kind)
    if re.search(r"背景を?.{0,4}(ぼか|ボカ|ぼやけ)", body):
        return Op("blur_bg")
    # 画風の加工: 「水彩風にして」「セル画に変えて」。「画風を水彩に」は次に描く画風の設定なので commands に任せる
    if not re.search(r"^画風|の画風", body):   # 「セル画風に」の「画風」は設定の頼みではない
        m = re.search(rf"({_STYLE_RE})(風|画風|画|調|タッチ|っぽく|らしく)\s*(して|変え|替え|する|仕上げ|$)|({_STYLE_RE})(風|画風|画|調|タッチ)?\s*(に|へ)\s*(して|変え|替え|する|仕上げ)", body)
        if m:
            return Op("finish", _STYLE_NAMES[m.group(1) or m.group(4)])
    for name, pat in _FINISH_PHRASES:
        if re.search(pat, body):
            return Op("finish", name)
    for name, pat in _COMMAND_RULES:
        m = re.search(pat, body, re.I)
        # 決まりが操作の言葉そのもの（「ツアー」「スポイト」「等倍」）に当たったときは、commands.by_words と同じく、
        # 長い語の頭に当たっただけの所を数えない（「ツアーガイドの絵」で案内の幕が出ていた）
        if m and (m.group() not in commands.BY_NAME[name].words or commands.said_as_word(m.group(), body)):
            return Op("command", name)
    # 絵の部位の色の頼み（「髪の色を赤にして」「服の色を青に変えて」）は、囲み（無ければ絵全体）を直す。
    # 前は下の筆の色の決まり（と最後の commands の「色を」）に当たり、筆の色だけを変えて「色を赤にしました」と返し、絵は変わらなかった
    if _part_color(body):
        return Op("fix", body)
    # 色・太さ
    if re.search(r"(色|カラー)を?.{0,6}(に|へ)(して|変え|替え|$)", body) or re.search(r"^(" + "|".join(commands.COLOR_WORDS) + r")(色)?(に|へ)(して|変え)", body):
        arg = next((k for k in sorted(commands.COLOR_WORDS, key=len, reverse=True) if k in body), "")
        h = re.search(r"#[0-9a-fA-F]{6}", body)
        arg = h.group() if h else arg
        if arg:
            return Op("color", arg)
    m = re.search(r"(ブラシ|ペン|線|太さ).{0,6}?(\d+)", body)
    if m:
        return Op("size", m.group(2))
    m = re.search(r"(ブラシ|ペン|線)を?(もっと|少し)?(太く|細く)", body)
    if m:
        return Op("size", "+" if m.group(3) == "太く" else "-")
    # 部位を変える頼みは、囲み（赤ペン・選択）の中を直す。囲みが無ければ窓が赤ペンにして囲んでもらう（絵全体は描き直さない）
    if _FIX.search(body) or region:
        return Op("fix", body if body else core)
    # 今までの言葉の決まり（道具・欄・配置・テーマ・画風など）
    if commands.looks_like_command(t):
        c, _a = commands.by_words(t)
        if c is not None:
            return Op("command", c.name)
    return None


# ---- 言葉の模型 ----
ASK = ("You turn one request to a painting app into JSON. Reply with one line of JSON only: "
       '{{"op": <kind>, "arg": <string>}}.\nKinds:\n{kinds}\n'
       "Commands for op=command: {commands}\nEffects for op=finish: {effects}\n"
       'Examples: "元に戻して" -> {{"op":"command","arg":"undo"}}; "水彩風にして" -> {{"op":"finish","arg":"style_watercolor"}}; '
       '"目を大きくして" -> {{"op":"fix","arg":"目を大きく"}}; "色を少し暖かく" -> {{"op":"adjust","arg":"warm"}}; '
       '"猫を描いて" -> {{"op":"draw","arg":"猫"}}; "3 枚描いて" -> {{"op":"draw_many","arg":"3"}}')


def _effects() -> dict[str, str]:
    try:
        from atelier.ai import finishers
        return {n: f.label for n, f in finishers.REGISTRY.items()}
    except Exception:   # noqa: BLE001  加工の一覧が読めない所（試験の一部）でも、操作は読む
        return {}


def prompt() -> str:
    from atelier.agent import commands
    kinds = "\n".join(f"- {k}: {h}" for k, h in KINDS.items())
    return ASK.format(kinds=kinds, commands=", ".join(c.name for c in commands.COMMANDS),
                      effects=", ".join(f"{n} ({lab})" for n, lab in _effects().items()))


def validate(data) -> Op | None:
    """模型の答え（dict）が決まった形に合えば Op、合わなければ None"""
    from atelier.agent import commands
    if not isinstance(data, dict):
        return None
    kind = str(data.get("op", "")).strip()
    arg = data.get("arg", "")
    arg = "" if arg is None else str(arg).strip()
    if kind not in KINDS:
        return None
    if kind == "command" and arg not in commands.BY_NAME:
        return None
    if kind == "finish" and arg not in _effects():
        return None
    if kind == "adjust" and arg not in ADJUST:
        return None
    if kind in ("size", "draw_many") and not re.fullmatch(r"[+-]|\d{1,4}", arg):
        return None
    if kind == "color" and not (arg in commands.COLOR_WORDS or re.fullmatch(r"#[0-9a-fA-F]{6}", arg)):
        return None
    if kind == "fix" and not arg:
        return None
    return Op(kind, arg, "model")


def parse_reply(out: str) -> Op | None:
    m = re.search(r"\{.*?\}", re.sub(r"<think>.*?(</think>|$)", "", out or "", flags=re.S), re.S)
    if not m:
        return None
    try:
        return validate(json.loads(m.group()))
    except (ValueError, TypeError):
        return None


def by_model(text: str, words) -> Op | None:
    """言葉の模型に決まった形で答えさせる（裏の糸で呼ぶ）。答えが形に合わなければ None"""
    if words is None or not hasattr(words, "ask") or not getattr(words, "ready", lambda: False)():
        return None
    try:
        out = words.ask(prompt(), text, max_tokens=48, one_line=False)
    except Exception:   # noqa: BLE001  模型が落ちても、言葉の決まりで読む
        return None
    return parse_reply(out)


def _grams(s: str) -> set[str]:
    """漢字かカタカナを含む 2 文字の並び（「いい」「して」のような、どの頼みにも出る並びを除く）"""
    s = re.sub(r"（.*?）|[、。\s]", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1) if re.search(r"[\u4e00-\u9fff\u30a0-\u30ff]", s[i:i + 2])}


def anchored(op: Op, text: str) -> bool:
    """模型の選んだ操作が、頼みの言葉に手がかりを持つか。持たない操作は模型の思い込みとして使わない。
    「いい感じにして」「髪をもっと可愛くしたい」に、模型は頼まれていない「アニメの塗り」を選んで掛けた"""
    from atelier.agent import commands
    t = text or ""
    if op.kind == "finish":
        label = _effects().get(op.arg, "")
        return bool(_grams(label) & _grams(t)) or any(k in t for k, v in _STYLE_NAMES.items() if v == op.arg)
    if op.kind == "command":
        c = commands.BY_NAME.get(op.arg)
        if c is None:
            return False
        return any(w in t for w in c.words) or bool(_grams(re.sub(r"(しました|にしました|します|ました)$", "", c.say)) & _grams(t)) \
            or any(n == op.arg and re.search(pat, t, re.I) for n, pat in _COMMAND_RULES)
    if op.kind == "adjust":
        return any(re.search(pat, t, re.I) for _k, pat in _ADJUST_RULES)
    if op.kind == "blur_bg":
        return bool(re.search(r"(ぼか|ボカ|ぼやけ|ブラー)", t))
    return True


def resolve(text: str, model_op: Op | None) -> Op:
    """模型の答えと言葉の決まりから、行う Op を 1 つに決める。
    模型の答えは形を確かめてから使う。模型が「分からない」「相談」と答えても、言葉の決まりで操作と読めたら操作をする
    （頼まれた操作をしないで終わらせない）。模型が調整・加工を描く頼みや直しと読み違えたときも、決まりで読めた方を使う"""
    rule = by_rules(text)
    if model_op is not None and not anchored(model_op, text):
        model_op = None
    if model_op is None or model_op.kind in ("unknown",):
        return rule or Op("unknown", text)
    if rule is not None and model_op.kind in ("chat", "draw", "fix") and rule.kind not in ("chat", "draw", "fix"):
        return rule
    if model_op.kind == "draw" and rule is not None and rule.kind == "fix":
        return rule   # 「右手を下げて」を新しく描く頼みにしない（今の絵が消える）
    if rule is not None and rule.kind == "fix" and _part_color(text) and (
            model_op.kind in ("chat", "color") or (model_op.kind == "command" and model_op.arg == "color")):
        # 「髪の色を赤にして」を模型が筆の色と読んでも、筆の色にしない（筆の色を変えても絵の髪は変わらない）。
        # 相談と読んだときも、窓の相談の道（commands の「色を」）が筆の色を変えるので、決まりの直しを使う
        return rule
    return model_op


def describe(op: Op) -> str:
    """行う操作を 1 行で言う（チャットと帯に出す）"""
    from atelier.agent import commands
    if op.kind == "command":
        c = commands.BY_NAME.get(op.arg)
        return c.say if c else op.arg
    if op.kind == "finish":
        return f"今の絵に「{_effects().get(op.arg, op.arg)}」を掛けます（新しいレイヤーに置きます）"
    if op.kind == "adjust":
        return f"今の絵を{ADJUST.get(op.arg, op.arg)}しました（新しいレイヤー。元に戻すで戻せます）"
    if op.kind == "blur_bg":
        return "背景をぼかしました（新しいレイヤー。元に戻すで戻せます）"
    if op.kind == "fix":
        return f"「{op.arg}」で囲みの中を直します（描くワードの欄は変えません）"
    if op.kind == "draw":
        return f"この回だけ「{op.arg}」で描きます（描くワードの欄は変えません）" if op.arg else "今の描くワードで描きます"
    if op.kind == "draw_many":
        return f"今の描くワードで {op.arg} 枚描きます"
    if op.kind == "color":
        return f"色を{op.arg}にしました"
    if op.kind == "size":
        return "太さを変えました"
    return ""


def not_understood(text: str) -> str:
    return (f"「{text.strip()[:30]}」をどの操作にするかが分かりませんでした。"
            "例: 元に戻して／新しいレイヤーを作って／水彩風にして／目を大きくして／色を少し暖かく")
