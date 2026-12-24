"""検品の部品（模型）の目録と、取り方・そろったかの見方。

検品（atelier/person/sanity.py、atelier/person/hand_check.py、atelier/qc/request_check.py、tools/gen/facecheck.py、tools/gen/edit.py の部位分け）は、
部品が置き場に無いと「読めない」を返すだけで、誰も取りに行かなかった。とくに部位分けは、検品の側が取らない設定
（HF_HUB_OFFLINE=1）で読むので、置き場に無いと「huggingface.co につながらない」と出て、毎回落ちていた。
ここに目録を 1 つだけ置き、初回の取得（atelier/models/first_setup.py の Fetcher）と取り直しの両方がここを通る。
表は docs/knowledge/qc-parts.md。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Part:
    key: str
    name: str            # 画面に出す名前
    mb: int              # 取る大きさの目安
    license: str
    repo: str = ""       # Hugging Face の模型（置き場は HUB）
    files: tuple = field(default_factory=tuple)   # 取るファイルの型（allow_patterns）
    pip: str = ""        # pip で入れる部品（模型でなく Python の部品）。入れる名前と読む名前が同じ物だけ


# 名前は読む側の定数と同じにする（tests/test_qcparts.py が読む側と比べる）
SEG = "sayeed99/segformer_b3_clothes"            # tools/gen/edit.py SEG_MODEL
PERSON = "PekingU/rtdetr_r50vd_coco_o365"        # atelier/person/sanity.py PERSON_MODEL
TAGGER = "SmilingWolf/wd-vit-tagger-v3"          # atelier/qc/request_check.py REPO
POSE = "usyd-community/vitpose-base-simple"      # atelier/ai/two_stage.py POSE

PARTS = [
    Part("parts", "部位分け", 189, "MIT", SEG, ("config.json", "model.safetensors")),
    Part("person", "人の枠", 172, "Apache-2.0", PERSON, ("*.json", "*.safetensors")),
    Part("tagger", "顔と頼んだ物のタグ", 380, "Apache-2.0", TAGGER, ("model.onnx", "selected_tags.csv")),
    Part("pose", "体の点", 344, "Apache-2.0", POSE, ("*.json", "*.safetensors")),
    Part("hands", "手", 8, "Apache-2.0"),
    Part("feet", "足", 134, "Apache-2.0"),
    Part("hand_judge", "手の見比べ", 89, "Apache-2.0"),
    # 文字とロゴの絵で、頼んだ文字が読めるかを見る（atelier/qc/subject_check.py）。描く部品と一緒に入れるが、
    # 前に描く部品を入れた人には入っていないので、ここで足りない部品として入れ直す
    Part("ocr", "文字の読み", 60, "Apache-2.0", pip="rapidocr_onnxruntime"),
]


def _hub() -> Path:
    from atelier.files.paths import HUB
    return HUB


def _hf_ready(p: Part) -> bool:
    from huggingface_hub import snapshot_download
    try:
        folder = Path(snapshot_download(p.repo, cache_dir=str(_hub()), local_files_only=True, allow_patterns=list(p.files)))
    except Exception:
        return False
    # 型が * のものは 1 つでもあればよい。名前を挙げたものは全部要る
    return all(any(folder.glob(f)) for f in p.files)


def _hand_judge():
    """描き直した手を元の手と見比べる部品。拡張に無ければ None（取る物も無い）"""
    import importlib
    try:
        return importlib.import_module("atelier.person.hand_judge")
    except ImportError:
        return None


def ready(p: Part) -> bool:
    """置き場にそろっているか。部品（huggingface_hub など）がまだ入っていないときも、そろっていない扱いにする"""
    try:
        if p.pip:
            import importlib
            import importlib.util
            importlib.invalidate_caches()   # 入れた直後の部品も見つける
            return importlib.util.find_spec(p.pip) is not None
        if p.repo:
            return _hf_ready(p)
        from atelier.person import hand_check as handcheck
        if p.key == "hands":
            return handcheck.ensure_models(fetch=False)
        if p.key == "hand_judge":
            judge = _hand_judge()
            return judge is None or judge.ensure_model(fetch=False)
        return handcheck.ensure_feet_model(fetch=False)
    except Exception:
        return False


def missing() -> list[Part]:
    return [p for p in PARTS if not ready(p)]


def _fetch(p: Part):
    if p.pip:
        from atelier.files.paths import HOME
        from atelier.models.first_setup import run_pip
        lib = HOME / "gen" / "lib"   # 描く部品と同じ置き場（first_setup.install_engine）
        lib.mkdir(parents=True, exist_ok=True)
        run_pip(["install", "-q", "--disable-pip-version-check", "--no-cache-dir", "--target", str(lib), p.pip])
        import sys
        if str(lib) not in sys.path:
            sys.path.append(str(lib))
        return
    if p.repo:
        import huggingface_hub.constants as c
        from huggingface_hub import snapshot_download
        # 検品の側（tools/gen/edit.py）を先に読むと、取らない設定（HF_HUB_OFFLINE）が入り、取る時も取れなかった。取る間だけ外す
        was = c.HF_HUB_OFFLINE
        c.HF_HUB_OFFLINE = False
        try:
            snapshot_download(p.repo, cache_dir=str(_hub()), allow_patterns=list(p.files))
        finally:
            c.HF_HUB_OFFLINE = was
        return
    from atelier.person import hand_check as handcheck
    if p.key == "hands":
        handcheck.ensure_models(fetch=True)
    elif p.key == "hand_judge":
        judge = _hand_judge()
        if judge is not None:
            judge.ensure_model(fetch=True)
    else:
        handcheck.ensure_feet_model(fetch=True)


def fetch(say=lambda msg, pct: None, fetcher=None, only=None) -> list[str]:
    """無い部品を取る。取れなかった部品の名前を返す（途中で 1 つ落ちても、残りは取る）。fetcher は試験で取り方を差し替える。
    only は取る部品の key の組（起動のときに pip の部品だけを入れ直すのに使う）"""
    lack = [p for p in missing() if only is None or p.key in only]
    failed = []
    for i, p in enumerate(lack, 1):
        say(f"検品の部品（{p.name}、約 {p.mb}MB）を取っています（{i}/{len(lack)}）", -1)
        try:
            (fetcher or _fetch)(p)
            if fetcher is None and not ready(p):
                raise FileNotFoundError(p.repo or p.key)
        except Exception:
            failed.append(p.name)
    return failed


def failed_line(failed: list[str]) -> str:
    """取れなかった部品の 1 行。取り直しの入口も書く"""
    if not failed:
        return ""
    return f"検品の部品（{'、'.join(failed)}）を取れませんでした。AI のメニューの「検品の部品を取り直す」から取り直せます"


REPAIR_KEYS = ("person", "parts")   # 起動のときに入れ直す模型。体の検品（sanity）がこれを使い、無いといつも「読めない」になる


def repair_missing() -> list[Part]:
    """起動のときに入れ直す、足りない部品。pip の部品（文字の読み）に加えて、体の検品が使う人の枠と部位分けの模型。
    人の枠が無い機械では、体の検品が「人の数: Can't load image processor」で毎回読めず、Pro モードのアタリと仕上げが
    「検品できませんでした」で落ちた（run 46198115578。台が取っていなかったのと同じ形が、後から部品が増えた利用者の機械でも起きる）"""
    return [p for p in PARTS if (p.pip or p.key in REPAIR_KEYS) and not ready(p)]


def pip_missing() -> list[Part]:
    """足りない pip の部品。前に描く部品を入れた人に、後から足した部品が入っていないときに起動で入れ直す"""
    return [p for p in PARTS if p.pip and not ready(p)]
