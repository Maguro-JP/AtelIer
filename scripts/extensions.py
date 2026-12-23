"""拡張（各 Designer）の部品を試験の置き場へ取り、AtelIer と合わせて動くかを確かめる道具。

    python3 scripts/extensions.py fetch         packaging/extensions.json の版を .cache/extensions/<分野>/ へ取る
    python3 scripts/extensions.py fetch --heads 決めた版の代わりに、各リポジトリの main の今の物を取る（先の食い違いを早く見つける）
    python3 scripts/extensions.py check         部品が拡張から読まれているか、AtelIer に分野の部品が戻っていないかを見る
    python3 scripts/extensions.py tests         拡張の側にある部品の試験を、この AtelIer と合わせて流す

parts は AtelIer が分野の部品として読む置き場、package と cores はメニューを足す拡張と、その核のファイル。
AtelIer は分野の部品を持たないので、部品を使う試験は拡張と合わせて流す。取る版を決めておくのは、拡張の側の変更で
AtelIer の試験の結果が日によって変わらないようにするため。
"""
from __future__ import annotations

import ast
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLACE = ROOT / ".cache" / "extensions"
sys.path.insert(0, str(ROOT))


def pins() -> dict:
    return json.loads((ROOT / "packaging" / "extensions.json").read_text(encoding="utf-8"))


def fetch(heads: bool = False) -> None:
    for field, pin in pins().items():
        ref, target = "main" if heads else pin["ref"], PLACE / field
        got = target / "REF"
        if not heads and got.is_file() and got.read_text(encoding="utf-8") == ref:
            continue
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        run = lambda *a: subprocess.run(["git", *a], cwd=target if target.exists() else ROOT, check=True)   # noqa: E731
        run("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", "--branch", ref, f"https://github.com/{pin['repo']}.git", str(target))
        wanted = [f"/{pin[k]}/" for k in ("parts", "tests") if k in pin] + (["/atelier_extension/"] if "package" in pin else [])
        run("sparse-checkout", "set", "--no-cone", "/VERSION", *wanted, *[f"/{c}" for c in pin.get("cores", ())])
        run("checkout", "-q")
        got.write_text(ref, encoding="utf-8")
        print(f"{field}: {pin['repo']} {ref}")


def strays() -> list[str]:
    """AtelIer の中に戻ってきた分野の部品（ファイルと、部品にある関数と同じ名前の関数）"""
    from atelier import specialties
    out = []
    owned: dict[str, str] = {}
    for field, spec in specialties.FIELDS.items():
        for module in spec.modules:
            out += [str(p.relative_to(ROOT)) for p in (ROOT / "atelier").rglob(f"{module}.py")]
        folder = os.environ.get(specialties.dir_env(field), "")
        if folder and folder != "none":
            for p in Path(folder).glob("*.py"):
                for n in ast.parse(p.read_text(encoding="utf-8")).body:
                    if isinstance(n, ast.FunctionDef) and len(ast.unparse(n).split("\n")) >= 8:   # 短い手伝いの関数は、同じ形が別にあってよい
                        owned[ast.dump(ast.Module(n.body[1:] if ast.get_docstring(n) else n.body, []))] = f"{field}/{p.stem}.{n.name}"
    for p in (ROOT / "atelier").rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.FunctionDef):
                same = owned.get(ast.dump(ast.Module(n.body[1:] if ast.get_docstring(n) else n.body, [])))
                if same:
                    out.append(f"{p.relative_to(ROOT)}:{n.lineno} {n.name}（{same} の写し）")
    return out


def reads(folder: Path) -> set[str]:
    """部品が読む、AtelIer の模型の読み手（tools/gen の台本）の名前"""
    out = set()
    for p in folder.glob("*.py"):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Import):
                out |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                out.add(n.module)
            elif isinstance(n, ast.Call):
                out |= {a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)}
    return {name for name in out if name and name.isidentifier() and (ROOT / "tools" / "gen" / f"{name}.py").is_file()}


def lost_names(folders: list[Path]) -> list[str]:
    """部品どうしと AtelIer の間で、もう無い名前を読んでいる所。except で握られると、落ちずに黙って違う絵になる
    （部品を分けたとき figure_guess.solid の呼び先が消え、アタリの線が 28 件のうち 13 件で変わった）"""
    out = []
    for p in [p for folder in folders for p in sorted(folder.rglob("*.py"))]:
        tree, names = ast.parse(p.read_text(encoding="utf-8")), {}
        for n in ast.walk(tree):
            if not (isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "atelier"):
                continue
            for a in n.names:
                try:
                    names[a.asname or a.name] = importlib.import_module(f"{n.module}.{a.name}")
                except ImportError:
                    if not hasattr(importlib.import_module(n.module), a.name):
                        out.append(f"{p.name}:{n.lineno} {n.module}.{a.name}")
        own = {}   # 同じ名前の変数を関数の中で作っている所は、部品の名前ではない
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.Lambda)):
                stored = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {n.arg for n in ast.walk(fn) if isinstance(n, ast.arg)}
                for n in ast.walk(fn):
                    own.setdefault(id(n), set()).update(stored)
        out += [f"{p.name}:{n.lineno} {n.value.id}.{n.attr}" for n in ast.walk(tree)
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in names
                and n.value.id not in own.get(id(n), ()) and not hasattr(names[n.value.id], n.attr)]
    return sorted(set(out))


def check() -> int:
    from atelier import specialties
    bad = [f"AtelIer に分野の部品があります: {s}" for s in strays()]
    for field, spec in specialties.FIELDS.items():
        package = importlib.import_module(f"atelier.{field}")
        if package.FOLDER is None:
            bad.append(f"{spec.title} の部品が読まれていません {package.WHY}")
            continue
        for module in spec.modules:
            read = Path(importlib.import_module(f"atelier.{field}.{module}").__file__).resolve()
            if read.parent != package.FOLDER.resolve():
                bad.append(f"{field}/{module} が拡張から読まれていません（{read}）")
        missing = reads(package.FOLDER) - set(pins()[field].get("reads", ()))
        if missing:
            bad.append(f"{spec.title} の部品が読む {sorted(missing)} が packaging/extensions.json の reads にありません（配る版に入らない）")
        bad += [f"{spec.title}: 無い名前を読んでいます {x}" for x in lost_names([package.FOLDER])]
        print(f"{spec.title}: 部品 {len(spec.modules)} 個、中身の版 {package.REVISION}")
    bad += [f"AtelIer: 無い名前を読んでいます {x}" for x in lost_names([ROOT / "atelier"])]
    print("\n".join(bad) if bad else "全部の部品が拡張から読まれ、AtelIer に写しはありません")
    return 1 if bad else 0


def tests() -> int:
    """拡張の側の試験を、1 ファイルずつ別の処理で流す"""
    failed = 0
    from atelier import specialties
    for field, pin in pins().items():
        if "tests" not in pin:
            continue
        parts = Path(os.environ[specialties.dir_env(field)])
        folder = parts.parents[len(Path(pin["parts"]).parts) - 1] / pin["tests"]
        for p in sorted(folder.glob("test_*.py")):
            env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(folder)])}
            got = subprocess.run([sys.executable, "-m", "unittest", p.stem], cwd=ROOT, env=env, capture_output=True, text=True)
            lines = got.stderr.strip().split("\n")
            print(("OK  " if got.returncode == 0 else "NG  ") + f"{field}/{p.stem} {lines[-1]}", flush=True)
            if got.returncode:
                failed += 1
                print("\n".join(lines[-60:]))
    return 1 if failed else 0


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "fetch":
        fetch("--heads" in sys.argv)
    elif what in ("check", "tests"):
        importlib.import_module("tests")   # tests/__init__.py が、取った部品の置き場を環境変数に入れる
        sys.exit(check() if what == "check" else tests())
    else:
        sys.exit(__doc__)
