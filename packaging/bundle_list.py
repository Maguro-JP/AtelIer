"""Setup.exe に入れるファイルの一覧を、atelier/ から辿って集める。

    python3 packaging/bundle_list.py        1 行に 1 つ、リポジトリからの相対の道を出す

手で並べた一覧では、atelier が読む tools/gen の台本（feet.py、measure.py など）や設定（styles/、casts/）が
抜けたまま配り、配った版で検品・おまかせ・仕上げ・キャラクターデザインが import で落ちた。手元には全部あるので試験では気付けない。
そこで atelier/ の全部の .py から始めて、次を辿れるだけ辿る:
- import 文（tools/gen は sys.path に足して読むので、`import measure` は tools/gen/measure.py にも当てる）
- 呼び出しの最初の引数の文字列のうち tools/gen の台本の名前と同じ物（importlib や _gen("retouch") で読む物）。
  ほかの文字列（語の表の "bench" など）は台本の名前と同じでも辿らない（README.md まで配り、アンインストールで残った）
- `ROOT / "styles" / "x.json"` の形の割り算の鎖と、"casts/body-plans.json" の形の文字列で、リポジトリにあるファイル
多めに入れる分には困らない。足りない分は tests/test_bundle.py が配る中身だけで動かして見つける。
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEN = "tools/gen"
# 配らない物（試験と、アプリが読まない物）
SKIP_PREFIX = ("tests/",)
ALWAYS = ("VERSION", "LICENSE")
# 台本の名前を文字列で受けて読み込む呼び出し（finishers の _gen など）。ほかの呼び出しの文字列は読み込みではない
IMPORT_CALLS = {"_gen", "import_module", "__import__", "_own_ready", "_own_why"}


def tracked() -> set[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return set(out.splitlines())


def _chain(node) -> list[str] | None:
    """a / "b" / "c" の文字列の部分を順に返す（文字列が 1 つも無ければ None）"""
    parts: list[str] = []
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        if isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
            parts.insert(0, node.right.value)
        else:
            return parts or None
        node = node.left
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        parts.insert(0, node.value)
    return parts or None


def refs(path: str, files: set[str], gen_mods: set[str]) -> set[str]:
    """1 つの .py から辿れるリポジトリのファイル"""
    src = (ROOT / path).read_text(encoding="utf-8")
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set()
    here = str(Path(path).parent)
    found: set[str] = set()

    def module(name: str, level: int = 0):
        if level:
            base = Path(here)
            for _ in range(level - 1):
                base = base.parent
            name = f"{base.as_posix().replace('/', '.')}.{name}" if name else base.as_posix().replace("/", ".")
        p = name.replace(".", "/")
        for c in (f"{p}.py", f"{p}/__init__.py", f"{GEN}/{p}.py", f"{here}/{p}.py"):
            if c in files:
                found.add(c)
        if name.split(".")[0] in gen_mods:
            found.add(f"{GEN}/{name.split('.')[0]}.py")

    def path_like(s: str):
        s = s.strip().lstrip("./")
        if not s or len(s) > 200:
            return
        if s in files:
            found.add(s)
        elif f"{here}/{s}" in files:   # Path(__file__).parent / "traits.json"
            found.add(f"{here}/{s}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                module(a.name)
        elif isinstance(node, ast.ImportFrom):
            module(node.module or "", node.level)
            for a in node.names:   # from atelier.ai import upscale / from . import x
                module(f"{node.module}.{a.name}" if node.module else a.name, node.level)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            parts = _chain(node)
            if parts:
                path_like("/".join(parts))
                for i in range(len(parts)):
                    path_like("/".join(parts[i:]))
        elif isinstance(node, ast.Call):
            # 台本の名前は、呼び出しに渡した文字列（_gen("retouch")、import_module("edit")）のときだけ読み込みとみなす。
            # 語の表の値（"ベンチ": "bench"）が台本の名前と同じでも、読み込みではないので辿らない
            fn = node.func
            called = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
            for a in node.args[:1] if called in IMPORT_CALLS else ():
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.split(".")[0] in gen_mods:
                    module(a.value)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            path_like(node.value)
    found.discard(path)
    return found


def collect() -> list[str]:
    files = tracked()
    gen_mods = {Path(f).stem for f in files if f.startswith(GEN + "/") and f.endswith(".py") and f.count("/") == 2}
    start = {f for f in files if f.startswith("atelier/") and not f.startswith(SKIP_PREFIX)}
    # 拡張の部品が AtelIer から読む模型の読み手（atelier/assets/extensions.json の reads）。拡張は別のリポジトリにあって
    # 辿れないので、名前で足す。足さないと、配った AtelIer では拡張を入れても足と顔の検品が黙って動かない
    for pin in json.loads((ROOT / "atelier" / "assets" / "extensions.json").read_text(encoding="utf-8")).values():
        start |= {f"{GEN}/{name}.py" for name in pin.get("reads", ())}
    seen: set[str] = set()
    todo = sorted(start)
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        if f.endswith(".py"):
            todo.extend(r for r in refs(f, files, gen_mods) if r not in seen and not r.startswith(SKIP_PREFIX))
    # tools/gen を package として読む所のために、途中の __init__.py も入れる
    for f in list(seen):
        parts = Path(f).parts
        for i in range(1, len(parts)):
            init = "/".join(parts[:i]) + "/__init__.py"
            if init in files:
                seen.add(init)
    seen.update(a for a in ALWAYS if a in files)
    return sorted(seen)


if __name__ == "__main__":
    sys.stdout.write("\n".join(collect()) + "\n")
