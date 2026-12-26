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
        words = list(fn(tags) or [])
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
            extra_cands = [e for e in tg.extras(tags, got) if e not in dup_cands]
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


# 直しの前後で確からしさがこれより動いた語は、直しが物を描いた・消したとみる（私の推測）。本物の清書の直し 3 回と線の絵への描き足し・消しで
# 測ると、直していない物の揺れは 0.15 まで（door 0.293 → 0.409）、描いた・消した物は 0.39 から上（ball 0.755、glasses 0.845、hat 0.879）
CHANGE_LEAST = 0.25
DRAWN_LEAST = 0.5        # 崩れに出ていない語でも、変わった所の切り抜きでこれより上がれば、直しが描いた物とみる（私の推測。本物の直しは 0.31 まで、尾を足した絵は 0.64）
CHANGED_PIXEL = 8       # 明るさがこれより変わった画素を、変わった所とみる（私の推測）
CHANGED_AROUND = 0.35   # 変わった所の切り抜きの、両側に足す広さ（枠の長い辺の割合。物の形が分かる周りを残す。私の推測）
CHANGED_WHOLE = 0.7     # 切り抜きが絵のこの割合を超えたら、絵全体の読みと同じなので読まない（私の推測）


def changed_places(before, after) -> list[tuple]:
    """before と after で変わった所を含む切り抜きの枠。離れた所は別の枠にする。絵全体に近い枠は入れない"""
    import numpy as np
    from scipy import ndimage
    d = np.abs(np.asarray(before.convert("RGB")).astype(int) - np.asarray(after.convert("RGB")).astype(int)).max(-1) > CHANGED_PIXEL
    if not d.any():
        return []
    w, h = before.size
    cell = max(1, min(w, h) // 16)
    grid = np.zeros((-(-h // cell), -(-w // cell)), bool)
    ys, xs = np.nonzero(d)
    grid[ys // cell, xs // cell] = True
    lab, n = ndimage.label(ndimage.binary_dilation(grid, np.ones((3, 3), bool)), structure=np.ones((3, 3), bool))
    at = lab[ys // cell, xs // cell]
    out = []
    for k in range(1, n + 1):
        x, y = xs[at == k], ys[at == k]
        x0, y0, x1, y1 = int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1
        half = max(x1 - x0, y1 - y0, min(w, h) // 4) * (0.5 + CHANGED_AROUND)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        box = (max(0, int(cx - half)), max(0, int(cy - half)), min(w, int(cx + half)), min(h, int(cy + half)))
        if (box[2] - box[0]) * (box[3] - box[1]) <= CHANGED_WHOLE * w * h and box not in out:
            out.append(box)
    return out


# 直しが形を描いた・消したとみる量。どちらも短い辺 768 画素の絵に直した画素の数で、私の推測。本物の直し 35 回と、色や太さだけを変えた絵 31 枚は、
# 線が 621 まで、線が 300 を超えた物の面は 468 まで。語の読みでは見逃した壊した直し（足した腕、消したマフラーなど）18 件は、全部どちらかを超えた
SHAPE_LINE = 640        # 前の線から離れた所に出た・消えた線の、一番大きい塊
SHAPE_LINE_LOW = 300    # 線がこれだけでも、面が SHAPE_AREA を超えれば、描いた・消したとみる
SHAPE_AREA = 1000       # ならした色が大きく変わった面の、一番大きい塊
SHAPE_NEAR = 6          # 前の線からこれより離れた線を、新しい線とみる（短い辺 768 画素の絵の画素）


def shape_moved(before, after) -> dict:
    """直しの前後で、変わった所に新しく出た・消えた線と、色の変わった面の大きさ。語では読めない物（3 本目の腕、尾の一部）を
    描いた・消した直しを見つける。線の太さ・濃さ、肌の色、背景のぼかしだけを変えた直しでは、線の場所が動かないので小さい"""
    import numpy as np
    from scipy import ndimage

    from atelier.ai import phase_tools as pt
    a, b = before.convert("RGB"), after.convert("RGB")
    s = min(a.size) / 768.0
    diff = np.asarray(b).astype(np.float32) - np.asarray(a).astype(np.float32)
    touched = ndimage.binary_dilation(np.abs(diff).max(-1) > CHANGED_PIXEL, iterations=3)
    if not touched.any():
        return {"lines": 0, "area": 0, "changed": False}

    def ink(im):
        lum = pt.luminance(im if pt.line_like(im) else pt.lines_from(im).convert("RGB"))
        return lum <= np.percentile(lum, 90) - 60

    def biggest(mask, join=0):
        lab, n = ndimage.label(ndimage.binary_dilation(mask, iterations=join) if join else mask)
        return int(np.bincount(lab[mask]).max() / (s * s)) if n and mask.any() else 0

    old, new = ink(a), ink(b)
    near = max(2.0, SHAPE_NEAR * s)   # 小さい絵でも、1 画素太っただけの線は新しい線と数えない
    drawn = new & touched & (ndimage.distance_transform_edt(~old) > near)
    gone = old & touched & (ndimage.distance_transform_edt(~new) > near)
    join = max(1, round(8 * s))
    lines = max(biggest(drawn, join), biggest(gone, join))
    smooth = np.stack([ndimage.gaussian_filter(diff[..., c], SHAPE_NEAR * s) for c in range(3)], -1)
    area = biggest(np.abs(smooth).max(-1) > 40)
    return {"lines": lines, "area": area, "changed": lines >= SHAPE_LINE or (lines >= SHAPE_LINE_LOW and area >= SHAPE_AREA)}


def things_changed(before, after, words, asked: str = "", fetch: bool = False) -> dict:
    """直しの前後の絵で、words（読まれるようになった・読まれなくなった物の語）のうち、直しが本当に描いた・消した物。
    絵全体の読みは、離れた所の線が変わるだけで境目を越えて揺れる（顔の囲みの中だけを直した清書で、囲みの外の door が 0.293 → 0.409）。
    語の一覧では決めず、絵全体と、変わった所の切り抜きの両方を前と後で読み比べ、どれかで確からしさが CHANGE_LEAST より動いた語を返す。
    切り抜きだけでは決めない（周りの無い切り抜きでは、描き足したボールが 0.026 としか読めなかった）。
    words に無い語も 2 つ見る。頼み（asked）の語が CHANGE_LEAST より下がれば直しが消した物、切り抜きで DRAWN_LEAST より上がった語は
    直しが描いた物として返す。words だけを見ると、頼んだマフラーを消した直しが、弱い別の語の揺れとして通った（B-766）。
    模型の語彙に無い語は比べられないので、変わった方に入れる。模型が無いときは readable を偽にする"""
    if os.environ.get("ATELIER_CHECK") == "off" or before is None or after is None or before.size != after.size:
        return {"readable": False, "changed": list(words), "reason": "直しの前後の絵を比べられません"}
    import tempfile
    try:
        tg = _tagger(fetch)
        vocab = tg.vocabulary()
        with tempfile.TemporaryDirectory() as d:
            def read(im):
                p = Path(d) / "part.png"
                im.convert("RGB").save(p, compress_level=1)
                return tg.read(str(p), threshold=READ_LOW)

            pairs = [(read(before), read(after))]
            pairs += [(read(before.crop(b)), read(after.crop(b))) for b in changed_places(before, after)]
    except Exception as e:   # noqa: BLE001  部品か模型が無い。比べたことにしない
        return {"readable": False, "changed": list(words), "reason": f"直しの前後の物を読み比べられません（{e}）"}
    changed, moves = [], {}
    for word in words:
        t = str(word).strip().lower().replace("_", " ")
        # 頼んだ語の読み方は missing と同じ（「holding 〜」は物の名前でも読む）。色の付いた語は、色を除いた物の名前でも読む
        names = [x for x in dict.fromkeys((t, t.partition(" ")[2])) if x in vocab]
        moves[word] = max((abs(b.get(x, 0.0) - a.get(x, 0.0)) for a, b in pairs for x in names), default=None)
        if moves[word] is None or moves[word] >= CHANGE_LEAST:
            changed.append(word)
    for part in (x.strip().lower().replace("_", " ") for x in asked.split(",")):
        names = [x for x in dict.fromkeys((part, part.partition(" ")[2])) if x in vocab]
        if part not in changed and max((a.get(x, 0.0) - b.get(x, 0.0) for a, b in pairs for x in names), default=0.0) >= CHANGE_LEAST:
            changed.append(part)
    wanted = asked.lower().replace("_", " ")
    for word in dict.fromkeys(x for _a, b in pairs[1:] for x in b):
        if word not in changed and word not in wanted and max(b.get(word, 0.0) - a.get(word, 0.0) for a, b in pairs[1:]) >= DRAWN_LEAST:
            changed.append(word)
    return {"readable": True, "changed": changed, "moves": moves}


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
