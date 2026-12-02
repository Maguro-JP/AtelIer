"""頼んだ物が描かれたかの検品。描いた絵からアニメ絵のタグを読み、頼んだタグのうち読めなかった物を返す。

描く模型（Animagine など）も同じ Danbooru のタグで描くので、頼んだタグと読んだタグをそのまま比べられる。
読む模型は SmilingWolf/wd-vit-tagger-v3（Apache-2.0、約 380MB の ONNX）。測り方は tools/gen/tagger.py の 1 か所だけに置き、
ここはアプリと 2 段で描く流れから呼ぶ入口にする。模型は Hugging Face の置き場（HUB）に、2 段の部品と一緒に取る。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "SmilingWolf/wd-vit-tagger-v3"
FILES = ["model.onnx", "selected_tags.csv"]


def pass_stop(e: BaseException):
    """「止める」の知らせ（engine.Stopped）だけは捨てずに外へ通す。検品の except は部品や模型が無くても描く流れを
    止めないためのもので、緊急停止が裏の糸へ 1 回だけ投げ込んだ Stopped まで捨てると、止めたのに次の重い検品
    （手・足・顔の模型、2 回目の言葉の模型）へ進み、止まるまで次の頼みが待たされた。
    engine を読み込まずに比べる（torch の無い機械でも except の中で落ちない）。engine が読まれていなければ、
    Stopped を投げる所（kill_thread・check_stop）も無いので、通す物も無い"""
    eng = sys.modules.get("atelier.ai.engine")
    if eng is not None and isinstance(e, eng.Stopped):
        raise e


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
    騎士の頼みはサムネイルの段から先へ進まなかった（本物の確かめ run 46891286644。土台 3 枚とも 1other 0.65〜0.84）。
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
    solo = got.get("solo", 0.0)
    # 0.2〜0.35 の弱い solo を通すのは、ほかの人の印が 1 つも読めないときだけにする。弱い solo を 0.2 で通しながら
    # 2 人目の印を 0.35 で見ていたので、どちらも弱い絵（2 人の体が混ざった絵の solo 0.2・multiple girls 0.18）が崩れ 0 件で通った
    other = any(got.get(t, 0.0) >= READ_LOW for t in MANY if t not in asked and t != same)
    if "solo" in asked and got and not out and (solo < 0.2 or (solo < READ_LEAST and other)):
        out.append(f"solo {solo}")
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
    except Exception as e:   # 判断の部品が無くても検品は止めない
        pass_stop(e)
        belong = None
    if belong is None:
        return extra, None
    return [e for e in extra if e not in belong], sorted(belong)


def check(image, tags: str, fetch: bool = False, model="auto") -> dict:
    """image（道か PIL）から読めなかった頼みのタグ（missing）。模型か部品が無ければ readable を False にして理由を返す。
    頼んでいない物（extra）は、思考の模型が頼みの一部と判断した物を除いた残り。一部と判断された物は belong に返す"""
    if os.environ.get("ATELIER_CHECK") == "off":
        return {"readable": False, "missing": [], "extra": [], "reason": "検品を止めています（ATELIER_CHECK=off）"}
    try:
        __import__('importlib').import_module("onnxruntime")   # 無ければ ImportError で読めないと返す
        tg = _tagger(fetch)
        if not isinstance(image, (str, Path)):
            import shutil
            import tempfile
            d = tempfile.mkdtemp()
            try:
                tmp = Path(d) / "check.png"
                image.save(tmp, compress_level=1)   # 画素は同じ。書く時間を縮める
                full = tg.read(str(tmp), threshold=READ_LOW)
            finally:
                shutil.rmtree(d, ignore_errors=True)   # 1 枚ごとに書く絵を一時の置き場に溜めない
        else:
            full = tg.read(str(image), threshold=READ_LOW)
        got = {t: p for t, p in full.items() if p >= READ_LEAST}
        from atelier.qc import body_check as bodycheck
        # 頼んでいない物（0.3、dual wielding は 0.2）と体（gigantic breasts 0.3）も 0.35 未満の値で決めてあるので、
        # 低い所まで読んだ full を渡す。got を渡すと、2 本目の剣（dual wielding 0.28）や薄い羽織り（0.32）を見逃した
        extra, belong = judged_extras(tags, tg.extras(tags, full), model=model)
        # judged: 頼みの一部かを思考の模型が判断できたか。判断できなかった頼んでいない物は、絵を落とす理由にしない
        # （制服のスカートを頼んでいない物と数え、土台を 40 枚以上描き直し続けた。本物の確かめの回）
        sub = stand_in(tags, full)
        # 頼んだ男女（1girl・1boy・1other）の欠けは、ほかの頼んだ物の 0.2 ではなく GENDER_LEAST で決める。
        # 0.2 で決めると、頼んだ男女が 0.2〜0.35 で逆の男女に寄った絵（1girl 0.3・1boy 0.45）を「描かれている」とし、
        # 人数違い（1boy は 0.5 から）にもならず、男女の取り違えが崩れ 0 件で通った
        seen = {t: p for t, p in full.items() if t not in ("1girl", "1boy", "1other") or p >= GENDER_LEAST}
        missing = [m for m in tg.missing(tags, seen) if m != sub]   # 男女が読めず 1other と読めた頼んだ 1 人は、描かれている
        return {"readable": True, "missing": missing, "extra": extra, "belong": belong or [],
                "judged": belong is not None, "read": got,
                "people": people(tags, full), "body": bodycheck.from_tags(full, tags)}
    except Exception as e:   # 部品か模型が無い。描いた絵は止めず、検品が無いことを返す
        pass_stop(e)
        return {"readable": False, "missing": [], "extra": [], "reason": f"頼んだ物の検品の部品がありません（{e}）"}


def counted_extras(res: dict) -> list[str]:
    """崩れとして数え、描かない物に足してよい頼んでいない物。頼みの一部かを思考の模型が判断できなかった物は数えない
    （制服のスカートを頼んでいない物と数え、描かない物に足すと、頼んだ制服のスカートまで描かれなくなる）"""
    if not res.get("readable") or not res.get("judged", True):
        return []
    return list(res.get("extra", []))


def summary(res: dict) -> str:
    if not res["readable"]:
        return f"検品: {res.get('reason', '頼んだ物を読めませんでした')}"
    parts = []
    if res["missing"]:
        parts.append("頼んだのに描かれていない物 " + str(len(res["missing"])) + " 件（" + "、".join(res["missing"]) + "）")
    if res.get("extra"):
        parts.append("頼んでいない物 " + str(len(res["extra"])) + " 件（" + "、".join(res["extra"]) + "）")
    if res.get("people"):
        parts.append("頼んだ人数と違う（" + "、".join(res["people"]) + "）")
    if res.get("body"):
        parts.append("、".join(b.removeprefix("体: ") for b in res["body"]))
    if parts:
        return "検品: " + "、".join(parts)
    return "検品: 頼んだ物はすべて描かれていました"
