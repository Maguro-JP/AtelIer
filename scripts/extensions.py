"""拡張（各 Designer）の部品を試験の置き場へ取り、AtelIer と合わせて動くかを確かめる道具。

    python3 scripts/extensions.py fetch         atelier/assets/extensions.json の版を .cache/extensions/<分野>/ へ取る
    python3 scripts/extensions.py fetch --heads 決めた版の代わりに、各リポジトリの main の今の物を取る（先の食い違いを早く見つける）
                       --ref person=<ブランチ> その分野だけ、決めた版の代わりに取る
    python3 scripts/extensions.py without       Actions の後の段を、拡張を 1 つも入れていない人と同じに動かす
    python3 scripts/extensions.py check         部品が拡張から読まれているか、AtelIer に分野の部品が戻っていないかを見る
    python3 scripts/extensions.py pin           取った版のファイルの sha256 を atelier/assets/extension_files.json に書く（版を上げたとき）
    python3 scripts/extensions.py tests         拡張の側にある部品の試験を、この AtelIer と合わせて流す

parts は AtelIer が分野の部品として読む置き場、package と cores はメニューを足す拡張と、その核のファイル。
AtelIer は分野の部品を持たないので、部品を使う試験は拡張と合わせて流す。取る版を決めておくのは、拡張の側の変更で
AtelIer の試験の結果が日によって変わらないようにするため。
"""
from __future__ import annotations

import ast
import hashlib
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
    return json.loads((ROOT / "atelier" / "assets" / "extensions.json").read_text(encoding="utf-8"))


def for_later_steps(folders: dict[str, str]) -> None:
    """Actions の後の段が起動する AtelIer にも、同じ部品を読ませる"""
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
            f.writelines(f"ATELIER_{field.upper()}_DIR={folder}\n" for field, folder in folders.items())


def fetch(heads: bool = False, refs: dict[str, str] | None = None) -> None:
    for_later_steps({field: str(PLACE / field / pin["parts"]) for field, pin in pins().items() if "parts" in pin})
    for field, pin in pins().items():
        ref, target = (refs or {}).get(field) or ("main" if heads else pin["ref"]), PLACE / field
        got = target / "REF"
        if not heads and got.is_file() and got.read_text(encoding="utf-8") == ref:
            continue
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        run = lambda *a: subprocess.run(["git", *a], cwd=target if target.exists() else ROOT, check=True)   # noqa: E731
        # 版の名前（タグ、ブランチ）でも commit の番号でも取れる形にする（clone --branch は commit の番号を受け取れない）
        run("init", "-q", str(target))
        run("remote", "add", "origin", f"https://github.com/{pin['repo']}.git")
        wanted = [f"/{pin[k]}/" for k in ("parts", "tests") if k in pin] + (["/atelier_extension/"] if "cores" in pin else [])
        wanted += [f"/{folder}/" for folder in pin.get("folders", ())]
        run("sparse-checkout", "set", "--no-cone", "/VERSION", "/LICENSE", *wanted, *[f"/{c}" for c in pin.get("cores", ())])
        run("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", ref)
        run("checkout", "-q", "FETCH_HEAD")
        got.write_text(ref, encoding="utf-8")
        print(f"{field}: {pin['repo']} {ref}")


def files(field: str) -> dict[str, str]:
    """拡張を入れるときに取るファイル（リポジトリの中の道 → sha256）"""
    pin, repo = pins()[field], PLACE / field
    paths = sorted((repo / pin["parts"]).glob("*.py")) if "parts" in pin else []
    if "bundle" in pin:   # 拡張の側が、自分のインストーラーに入れる物の一覧を持っている。同じ物を入れる
        listed = subprocess.run([sys.executable, str(repo / pin["bundle"])], capture_output=True, text=True, check=True).stdout.splitlines()
        paths = [repo / name for name in listed]
    if "cores" in pin:
        paths += [repo / "atelier_extension" / "extension.json", *sorted((repo / "atelier_extension" / pin["package"]).glob("*.py")),
                  *[repo / core for core in pin["cores"]]]
    return {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def not_raised(before: dict, after: dict) -> list[str]:
    """部品が変わったのに、中身の版（atelier_parts/__init__.py の REVISION）が前と同じ分野。
    AtelIer は、写しが 2 つあればこの数の大きい方を読む。同じ数では、直す前の部品が選ばれることがある"""
    out = []
    for field, pin in pins().items():
        if "parts" in pin:
            old, new = ({k: v for k, v in have.get(field, {}).items() if k.startswith(pin["parts"] + "/")} for have in (before, after))
            head = pin["parts"] + "/__init__.py"
            if old and old != new and old.get(head) == new.get(head):
                out.append(field)
    return out


def pin() -> None:
    """取った版の中身を atelier/assets/extension_files.json に書く。AtelIer が拡張を入れるときの照合に使う"""
    place = ROOT / "atelier" / "assets" / "extension_files.json"
    after = {field: files(field) for field in pins()}
    forgot = not_raised(json.loads(place.read_text(encoding="utf-8")), after)
    if forgot:
        sys.exit(f"部品が変わったのに REVISION が前のまま: {'、'.join(forgot)}。拡張の側で REVISION を上げてから、その版を取る")
    place.write_text(json.dumps(after, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def strays() -> list[str]:
    """AtelIer の中に戻ってきた分野の部品（ファイルと、部品にある関数と同じ名前の関数）"""
    from atelier import specialties
    out = []
    owned: dict[str, str] = {}
    for field, spec in specialties.FIELDS.items():
        for module in spec.modules + spec.later:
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
        for module in spec.modules + spec.later:
            read = Path(importlib.import_module(f"atelier.{field}.{module}").__file__).resolve()
            if read.parent != package.FOLDER.resolve():
                bad.append(f"{field}/{module} が拡張から読まれていません（{read}）")
        missing = reads(package.FOLDER) - set(pins()[field].get("reads", ()))
        if missing:
            bad.append(f"{spec.title} の部品が読む {sorted(missing)} が atelier/assets/extensions.json の reads にありません（配る版に入らない）")
        bad += [f"{spec.title}: 無い名前を読んでいます {x}" for x in lost_names([package.FOLDER])]
        print(f"{spec.title}: 部品 {len(spec.modules + spec.later)} 個、中身の版 {package.REVISION}")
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
        fetch("--heads" in sys.argv, dict(sys.argv[i + 1].split("=", 1) for i, a in enumerate(sys.argv) if a == "--ref"))
    elif what == "without":
        for_later_steps({field: "none" for field, spec in pins().items() if "parts" in spec})
    elif what == "pin":
        pin()
    elif what in ("check", "tests"):
        importlib.import_module("tests")   # tests/__init__.py が、取った部品の置き場を環境変数に入れる
        sys.exit(check() if what == "check" else tests())
    else:
        sys.exit(__doc__)
