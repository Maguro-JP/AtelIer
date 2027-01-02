"""頼んだ物が描かれたかの検品。描いた絵からアニメ絵のタグを読み、頼んだタグのうち読めなかった物を返す。

描く模型（Animagine など）も同じ Danbooru のタグで描くので、頼んだタグと読んだタグをそのまま比べられる。
読む模型は SmilingWolf/wd-vit-tagger-v3（Apache-2.0、約 380MB の ONNX）。測り方は tools/gen/tagger.py の 1 か所だけに置き、
ここはアプリと 2 段で描く流れから呼ぶ入口にする。模型は Hugging Face の置き場（HUB）に、2 段の部品と一緒に取る。
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "SmilingWolf/wd-vit-tagger-v3"
FILES = ["model.onnx", "selected_tags.csv"]


def _tagger(fetch: bool):
    from atelier.files.paths import use_tools_gen
    use_tools_gen()   # ATELIER_HOME を書き換えない。書き換えると利用者の設定（★・非表示など）の置き場がずれた
    import tagger
    from huggingface_hub import hf_hub_download
    from atelier.files.paths import HUB
    path = None
    for f in FILES:
        path = hf_hub_download(REPO, f, cache_dir=str(HUB), local_files_only=not fetch)
    tagger.DIR = Path(path).parent   # 2 つのファイルは同じ置き場（snapshot）に並ぶ
    return tagger


# 1 人を頼んだのに 2 人以上を描いた印。同じ人を並べた絵（multiple views）も、頼んだ 1 枚の絵ではない
MANY = {"2girls": 0.35, "3girls": 0.35, "4girls": 0.35, "multiple girls": 0.35, "2boys": 0.35, "multiple boys": 0.35,
        "multiple views": 0.5, "1boy": 0.5, "1other": 0.5}
SOLO = ("solo", "1girl", "1boy", "1other")


# この値より低ければ、頼んだ男女の印は絵から読めなかったとみる。兜の騎士の確かめ（run 46891286644）は、読む側が 0.35 未満を
# 捨てていた間に通った（記録の読みに 1boy が無い）。低い所まで読むようにしても、男女の読めなさは同じ 0.35 で決める
# （兜の騎士の 1boy が 0.2〜0.35 だと、1other を 2 人目に数え直してしまう）
GENDER_LEAST = 0.35
# タグは低い確からしさまで読む。missing（0.2）・solo（0.2）は 0.35 未満の値で決めてあるのに、
# 読む側が 0.35 未満を捨てていたので、0.2〜0.35 で読めた頼んだ物を「描かれていない」、solo を「人数が違う（solo 0.0）」とした。
# 他の検品に渡す read は、今まで通り READ_LEAST 以上だけにする（人がいるかの見方などを変えない）
READ_LOW = 0.05      # tools/gen/tagger.py の check と同じ
READ_LEAST = 0.35    # tools/gen/tagger.py の read の既定


def stand_in(tags: str, got: dict) -> str | None:
    """1 人（1boy か 1girl）を頼み、絵からはその男女が読めず 1other（男女の分からない 1 人）だけが読めたときの、頼んだ側の語。
    兜をかぶった騎士は顔が隠れて男女が読めず、1other と読まれた。人数違いと「1boy が描かれていない」の 2 つで土台を落とし、
    騎士の頼みはラフ画の段から先へ進まなかった（本物の確かめ run 46891286644。土台 3 枚とも 1other 0.65〜0.84）。
    頼んだ男女も読めている絵の 1other は 2 人目なので、ここでは代わりにしない"""
    asked = [t.strip().lower() for t in tags.split(",")]
    single = [t for t in ("1girl", "1boy") if t in asked]
    if len(single) != 1 or "1other" in asked or got.get("1other", 0.0) < MANY["1other"]:
        return None
    if any(got.get(t, 0.0) >= GENDER_LEAST for t in ("1girl", "1boy")):
        return None
    return single[0]


def people(tags: str, got: dict) -> list[str]:
    """頼んだ人数（solo / 1girl）と違う人数を描いた印。2 人目は手・足・顔の検品では崩れと読めず、描き直されずに残った"""
    asked = [t.strip().lower() for t in tags.split(",")]
    many = any(t in asked for t in MANY if not t.startswith("1")) or sum(t in asked for t in ("1girl", "1boy", "1other")) > 1
    if not any(t in SOLO for t in asked) or many:
        return []
    same = "1other" if stand_in(tags, got) else None   # 男女の読めない頼んだ 1 人は、2 人目に数えない
    out = [f"{t} {got[t]}" for t, least in MANY.items() if got.get(t, 0.0) >= least and t not in asked and t != same]
    if "solo" in asked and got and got.get("solo", 0.0) < 0.2 and not out:
        out.append(f"solo {got.get('solo', 0.0)}")
    return out


# 身につける物。手に持つ物（鞄・傘・武器）と、上に羽織る布は入れない
CLOTHES = ("shirt", "jacket", "coat", "hoodie", "sweater", "cardigan", "vest", "skirt", "pants", "shorts", "jeans", "dress", "kimono",
           "apron", "cape", "robe", "hat", "cap", "gloves", "scarf", "necktie", "pantyhose", "thighhighs", "clothes")


def own_clothes(tags: str, extra: str) -> bool:
    """名前のあるキャラクターを頼み、服を書いていないときの、絵の服か。名前を頼むことは、その人の服を頼むことでもあるので、
    「頼んでいない物」に数えない（数えると、正しく描けた制服やネクタイのたびに描き直しが始まる）。
    頼みに服が書かれていれば、書かれていない服は今までどおり数える"""
    from atelier.words import name_tags
    asked = [t.strip().lower() for t in tags.split(",")]
    known = [name_tags.knows(t) for t in asked]
    if extra.split()[-1:] and extra.split()[-1] not in CLOTHES or not any(e and e.kind == "c" for e in known):
        return False
    worn = {w for e in known if e and e.kind == "c" for w in e.wear}
    return not any(t not in worn and t.split()[-1:] and t.split()[-1] in CLOTHES + ("uniform", "swimsuit", "bikini", "suit", "costume")
                   for t in asked)


def judged_extras(tags: str, extra: list[str], model="auto") -> tuple[list[str], list[str]]:
    """頼んでいない物の候補から、思考の模型が「頼みの一部」と判断した物を外す。(残す候補, 一部と判断された物)。
    判断はその回の頼みの言葉でする。検品側に「制服にはスカートが含まれる」のような固定した定義は置かない
    （利用者の指示、2026-12-01）。判断できなかった（模型が無い・答えが形に合わない）ときは、定義で埋めず
    候補をそのまま返す（読めた語と頼みの語の突き合わせのまま）。判断できなかったときの 2 つ目は None"""
    if not extra:
        return extra, []
    try:
        from atelier.ai import thinker
        belong = thinker.judge_belong(tags, extra, model=model)
    except Exception:   # 判断の部品が無くても検品は止めない
        belong = None
    if belong is None:
        return extra, None
    return [e for e in extra if e not in belong], sorted(belong)


def _dup_candidates(tg, tags: str, got: dict) -> list[str]:
    """タグの複数形の読み（物の重複の候補）。読む側に duplicates が無い・落ちたときは候補なしで続ける"""
    fn = getattr(tg, "duplicates", None)
    if not callable(fn):
        return []
    try:
        return list(fn(tags, got) or [])
    except Exception:   # noqa: BLE001  読みの補助が落ちても検品は止めない
        return []


def _detector_duplicates(path, tags: str) -> list[str]:
    """文字で物を探す検出器（tools/gen/pieces）が取ってあれば、頼んだ物が離れた 2 か所以上に無いかを見る。
    検出器は任意の部品で、アプリの部品目録（atelier/qc/parts.py）には入れていない（約 600MB を初回の設定で
    全員に取らせないため）。無い・落ちたときは見ない（タグの読みが本体の検品で、検出器は数えの補助）"""
    try:
        from atelier.files.paths import use_tools_gen
        use_tools_gen()
        import pieces
        if not pieces.ready():
            return []
        return list(pieces.count_extra(path, tags))
    except Exception:   # noqa: BLE001
        return []


FIND_LEAST = 0.25   # 検出器に「描かれているか」を聞くときの下限（私の推測。count_extra の 0.2 より少し上）


def _detector_find(path, word: str):
    """検出器にその物があるかを聞く。見つかれば True、探して見つからなければ False、
    部品が無い・落ちたら None（確かめられなかった。描けたことにも描けていないことにもしない）"""
    try:
        from atelier.files.paths import use_tools_gen
        use_tools_gen()
        import pieces
        if not pieces.ready():
            return None
        return bool(pieces.detect(path, [f"a {word}", word], least=FIND_LEAST))
    except Exception:   # noqa: BLE001
        return None


def duplicates_of(tg, tags: str, got: dict, path=None, cands=None, model="auto") -> dict:
    """物の重複の検品の本体（check と manual_check が同じ経路で使う。台帳 #3）。
    タグの複数形の読みと、部品があるときだけ検出器の数えを合わせ、複数形の読みは思考の模型の判断を通す。
    重複の候補は頼んでいない物（extra）には入れない（二重に数えない）。
    返すのは {"duplicates": 崩れとして数える重複, "belong": 頼みの一部と判断された物,
    "judged": 判断できたか, "avoid": 描かない物に足せるタグの形の重複（検出器の文章の理由は入れない）}"""
    cands = _dup_candidates(tg, tags, got) if cands is None else list(cands)
    keep, belong, judged = list(cands), [], True
    if cands:
        try:
            from atelier.ai import thinker
            ok = thinker.judge_multiplicity(tags, cands, model=model)
        except Exception:   # noqa: BLE001  判断の入口が落ちても検品は止めない
            ok = None
        if ok is None:
            judged = False   # 判断できなかった物は突き合わせのまま数える（判断できなかったことは合格ではない）
        else:
            belong = [c for c in cands if c in ok]
            keep = [c for c in cands if c not in ok]
    found = _detector_duplicates(path, tags) if path else []
    return {"duplicates": keep + [f for f in found if f not in keep], "belong": belong,
            "judged": judged, "avoid": list(keep)}


def inventory_of(tg, tags: str, got: dict, taken=(), model="auto") -> dict:
    """読めた物の全量棚卸しの本体（名前の付けられない物の漏れA。check と manual_check が同じ経路で使う）。
    タガーは語彙内のタグを全量読んでいるのに、頼んでいない物の候補は見張り表（服・持ち物）に当たる物だけ
    だったため、椅子・木・動物のように名前は付いているのに表に無い物が黙って捨てられていた。
    ここでは絞りをやめ、読めた全タグを候補にして、思考の模型がその回の頼みで仕分ける
    （頼みの一部／頼んだ場所に当たり前にある物／どちらでもない）。どちらでもない物が崩れ。
    taken は既に別で数えた物（頼んでいない物の候補・重複の候補）で、二重に数えないため候補から外す。
    頼みの文字列の中にあるが頼んだ物そのものとは決まらない読み（cat ears の cat、sunflower field の flower。
    tagger.inventory_in_request）も思考の模型に渡し、判断できない回は突き合わせのまま頼んだ物とみて数えない。
    返すのは {"inventory": 崩れとして数える物, "belong": 頼みの一部・場所に当たり前と判断された物,
    "judged": 判断できたか}。判断できなかった物は突き合わせのまま数える（合格にしない）"""
    empty = {"inventory": [], "belong": [], "judged": True}
    fn = getattr(tg, "inventory", None)
    if not callable(fn):
        return empty
    try:
        cands = [c for c in (fn(tags, got) or []) if c not in taken]
    except Exception:   # noqa: BLE001  読みの補助が落ちても検品は止めない
        return empty
    in_request = getattr(tg, "inventory_in_request", None)
    try:
        asked = [c for c in (in_request(tags, got) or []) if c not in taken and c not in cands] if callable(in_request) else []
    except Exception:   # noqa: BLE001  読みの補助が落ちても、突き合わせの候補だけで検品を続ける
        asked = []
    whole = cands + asked
    keep, belong, judged = list(cands), [], True
    if whole:
        try:
            from atelier.ai import thinker
            ok = thinker.judge_inventory(tags, whole, model=model)
        except Exception:   # noqa: BLE001  判断の入口が落ちても検品は止めない
            ok = None
        if ok is None:
            # 判断できなかった物は突き合わせのまま数える（判断できなかったことは合格ではない）。頼みの文字列の中にある読みは、
            # 突き合わせでは頼んだ物なので数えない。数えると、言葉の模型が無い回に頼んだ物を描かない物に足していた
            judged = False
        else:
            belong = [c for c in whole if c in ok]
            keep = [c for c in whole if c not in ok]
    return {"inventory": keep, "belong": belong, "judged": judged}


def fictional_of(tg, tags: str, path=None, model="auto") -> dict:
    """架空の物の検品の本体（台帳 #5）。タグの模型が知らない頼みの語のうち、物や生き物を指す語を
    思考の模型にその回の頼みで判断させ、部品があるときだけ検出器で描かれているか確かめる。
    返すのは {"fictional": 探して見つからなかった物（崩れとして数える）,
    "unverified": 検出器が無くて確かめられなかった物, "drawn": 描かれていた物}。
    確かめられなかった物を、描けたことにしない（結果と summary に残す）"""
    empty = {"fictional": [], "unverified": [], "drawn": []}
    fn = getattr(tg, "unknown", None)
    if not callable(fn) or not path:
        return empty
    try:
        from atelier.words import name_tags
        # 名前（作品、キャラクター）は物ではない。検品の語彙に無い名前を、検出器で探して「見つからない物」と数えない
        words = [w for w in fn(tags) or [] if not name_tags.knows(w)]
    except Exception:   # noqa: BLE001  語彙の読みが落ちても検品は止めない
        return empty
    if not words:
        return empty
    try:
        from atelier.ai import thinker
        things = thinker.judge_things(tags, words, model=model)
    except Exception:   # noqa: BLE001
        things = None
    if things is not None:
        words = [w for w in words if w in things]   # 判断できなかった語は、検出器の確かめにそのまま進める
    fictional, unverified, drawn = [], [], []
    for w in words:
        found = _detector_find(path, w)
        if found is True:
            drawn.append(w)
        elif found is False:
            fictional.append(w)
        else:
            unverified.append(w)
    return {"fictional": fictional, "unverified": unverified, "drawn": drawn}


def check(image, tags: str, fetch: bool = False, model="auto") -> dict:
    """image（道か PIL）から読めなかった頼みのタグ（missing）。模型か部品が無ければ readable を False にして理由を返す。
    頼んでいない物（extra）は、思考の模型が頼みの一部と判断した物を除いた残り。一部と判断された物は belong に返す。
    物の重複（duplicates）は頼んでいない物とは別に数える。架空の物（fictional）は、タガーが知らない頼んだ物のうち
    検出器が探して見つからなかった物。検出器が無くて確かめられなかった物は unknown_unverified に残す。
    棚卸し（inventory）は、見張り表に無い頼んでいない物（椅子・木・動物など）を全タグから拾った物で、extra とは別の欄"""
    if os.environ.get("ATELIER_CHECK") == "off":
        return {"readable": False, "missing": [], "extra": [], "reason": "検品を止めています（ATELIER_CHECK=off）"}
    try:
        __import__('importlib').import_module("onnxruntime")   # 無ければ ImportError で読めないと返す
        tg = _tagger(fetch)
        import shutil
        import tempfile
        d = None
        try:
            if isinstance(image, (str, Path)):
                path = str(image)
            else:
                d = tempfile.mkdtemp()
                path = str(Path(d) / "check.png")
                image.save(path, compress_level=1)   # 画素は同じ。書く時間を縮める
            full = tg.read(path, threshold=READ_LOW)
            got = {t: p for t, p in full.items() if p >= READ_LEAST}
            from atelier.person import body_check as bodycheck
            # 物の重複の候補は低い所までの読み（full）で決める。下限（tools/gen/tagger.py の MANY_COUNT、dual wielding は 0.2）が
            # 0.35 より低く、0.35 以上だけの読みでは、剣を両手に 1 本ずつ描いた絵の dual wielding（0.25〜0.3）を拾えない
            dup_cands = _dup_candidates(tg, tags, full)
            extra_cands = [e for e in tg.extras(tags, got) if e not in dup_cands and not own_clothes(tags, e)]
            extra, belong = judged_extras(tags, extra_cands, model=model)
            # judged: 頼みの一部かを思考の模型が判断できたか（記録のためだけに残す）。
            # 判断できなかった物も、突き合わせのまま extra に残して数える（2026-12-01 の決まり）。
            # 判断できなかったことを理由に数え落とすと、判断の模型が落ちた回は検品がすり抜ける
            dups = duplicates_of(tg, tags, full, path, dup_cands, model=model)
            fict = fictional_of(tg, tags, path, model=model)
            # 全量棚卸し: 見張り表に無い頼んでいない物を拾う。既に数えた候補（頼んでいない物・重複）は外す
            inv = inventory_of(tg, tags, got, taken=set(extra_cands) | set(dup_cands), model=model)
            sub = stand_in(tags, full)
            missing = [m for m in tg.missing(tags, full) if m != sub]   # 男女が読めず 1other と読めた頼んだ 1 人は、描かれている
            return {"readable": True, "missing": missing, "extra": extra, "belong": belong or [],
                    "duplicates": dups["duplicates"], "dup_belong": dups["belong"], "dup_judged": dups["judged"],
                    "duplicates_avoid": dups["avoid"],
                    "fictional": fict["fictional"], "unknown_unverified": fict["unverified"],
                    "unknown_drawn": fict["drawn"],
                    "inventory": inv["inventory"], "inv_belong": inv["belong"], "inv_judged": inv["judged"],
                    "judged": belong is not None, "read": got,
                    "people": people(tags, full), "body": bodycheck.from_tags(got, tags)}
        finally:
            if d is not None:
                shutil.rmtree(d, ignore_errors=True)   # 1 枚ごとに書く絵を一時の置き場に溜めない
    except Exception as e:   # 部品か模型が無い。描いた絵は止めず、検品が無いことを返す
        return {"readable": False, "missing": [], "extra": [], "reason": f"頼んだ物の検品の部品がありません（{e}）"}


def counted_extras(res: dict) -> list[str]:
    """崩れとして数え、描かない物に足してよい頼んでいない物。読めた物は全部数える。
    頼みの一部かを判断できなかった物も、突き合わせのまま数える（判断できなかったことは合格ではない）"""
    if not res.get("readable"):
        return []
    return list(res.get("extra", []))


def counted_duplicates(res: dict) -> list[str]:
    """崩れとして数える物の重複。頼みの一部かを判断できなかった物も、突き合わせのまま数える
    （counted_extras と同じ決まり）"""
    if not res.get("readable"):
        return []
    return list(res.get("duplicates", []))


def counted_fictional(res: dict) -> list[str]:
    """崩れとして数える架空の物（検出器が探して見つからなかった、タガーが知らない頼んだ物）。
    確かめられなかった物（unknown_unverified）はここには入れない。崩れではないが、描けたことにもしない"""
    if not res.get("readable"):
        return []
    return list(res.get("fictional", []))


def counted_inventory(res: dict) -> list[str]:
    """崩れとして数える、棚卸しで見つけた頼んでいない物（見張り表に無い物）。
    頼みの一部か・場所に当たり前かを判断できなかった物も、突き合わせのまま数える（counted_extras と同じ決まり）"""
    if not res.get("readable"):
        return []
    return list(res.get("inventory", []))


def summary(res: dict) -> str:
    if not res["readable"]:
        return f"検品: {res.get('reason', '頼んだ物を読めませんでした')}"
    parts = []
    if res["missing"]:
        parts.append("頼んだのに描かれていない物 " + str(len(res["missing"])) + " 件（" + "、".join(res["missing"]) + "）")
    if res.get("extra"):
        parts.append("頼んでいない物 " + str(len(res["extra"])) + " 件（" + "、".join(res["extra"]) + "）")
    if res.get("duplicates"):
        parts.append("物の重複 " + str(len(res["duplicates"])) + " 件（" + "、".join(res["duplicates"]) + "）")
    if res.get("inventory"):
        parts.append("棚卸しで見つけた頼んでいない物 " + str(len(res["inventory"])) + " 件（" + "、".join(res["inventory"]) + "）")
    if res.get("fictional"):
        parts.append("架空の物が描かれていない " + str(len(res["fictional"])) + " 件（" + "、".join(res["fictional"]) + "）")
    if res.get("unknown_unverified"):
        parts.append("タガーが知らない物で、検出器が無く確かめられていない物 " + str(len(res["unknown_unverified"]))
                     + " 件（" + "、".join(res["unknown_unverified"]) + "）")
    if res.get("people"):
        parts.append("頼んだ人数と違う（" + "、".join(res["people"]) + "）")
    if res.get("body"):
        parts.append("、".join(b.removeprefix("体: ") for b in res["body"]))
    if parts:
        return "検品: " + "、".join(parts)
    return "検品: 頼んだ物はすべて描かれていました"
