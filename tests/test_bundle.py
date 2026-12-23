"""Setup.exe に入れる中身だけで、アプリの機能（おまかせ・検品・独自の作画監督・仕上げ）が呼べるかを見る。

手元のリポジトリには tools/gen が全部あるので、ほかの試験は配った版にしか無い欠け（入れ忘れた台本や設定）を見つけられなかった。
ここでは packaging/bundle_list.py の一覧だけを一時の置き場に出し、リポジトリの外から python -I で、
その置き場だけを読む道にして入口を呼ぶ。描く部品（torch、scipy）と模型は配らないので、それが無くて止まるのは良しとし、
リポジトリの中の物（台本・設定）が無くて止まったときだけ落とす。
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from atelier.specialties import FIELDS  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

PROBE = r'''
import importlib, json, os, sys, tempfile, traceback
root, local, out_path = sys.argv[1], set(json.loads(sys.argv[2])), sys.argv[3]
libs = [p for p in sys.argv[4:] if p]
sys.path[:] = [root] + [p for p in sys.path if p and "site-packages" not in p and "dist-packages" not in p] + libs + \
              [p for p in sys.path if p and ("site-packages" in p or "dist-packages" in p)]
home = tempfile.mkdtemp()
os.environ.update(ATELIER_HOME=os.path.join(home, "cd"), ATELIER_FETCH="0", CHATDRAW_HOME=home, QT_QPA_PLATFORM="offscreen")
fails, notes = [], []

def chain(e):
    while e is not None:
        yield e
        e = e.__cause__ or e.__context__

def missing_local(e):
    """リポジトリの中の物が無くて止まったなら、その名前"""
    for x in chain(e):
        if isinstance(x, ModuleNotFoundError) and x.name and x.name.split(".")[0] in local:
            return f"module {x.name}"
        if isinstance(x, FileNotFoundError) and x.filename and str(x.filename).startswith(root):
            return f"file {os.path.relpath(str(x.filename), root)}"
        if "入っていません。アプリを入れ直して" in str(x):
            return str(x)
    return None

def call(label, fn, *a, **k):
    try:
        r = fn(*a, **k)
    except BaseException as e:
        why = missing_local(e)
        (fails if why else notes).append(f"{label}: {why or type(e).__name__ + ': ' + str(e)[:160]}")
        return None
    # 例外を飲み込んで訳だけを返す入口（handcheck の足・顔）も、リポジトリの中の物が無いなら落とす
    text = str(r)
    for name in local:
        if f"No module named '{name}'" in text or f"No module named \\'{name}\\'" in text:
            fails.append(f"{label}: 返りに module {name} が無いと出た")
    if root in text and ("No such file" in text or "FileNotFoundError" in text):
        fails.append(f"{label}: 返りに無いファイルが出た")
    return r

from PIL import Image
img = Image.new("RGB", (512, 512), (240, 220, 200))

# 1. 配った台本は全部読めること
for dirpath, _dirs, names in sorted(os.walk(os.path.join(root, "atelier"))):
    for f in sorted(names):
        if f.endswith(".py") and f not in ("__init__.py", "__main__.py"):
            mod = os.path.relpath(os.path.join(dirpath, f[:-3]), root).replace(os.sep, ".")
            call(f"import {mod}", importlib.import_module, mod)
gen = os.path.join(root, "tools", "gen")
if os.path.isdir(gen):
    sys.path.append(gen)
    for f in sorted(os.listdir(gen)):
        if f.endswith(".py"):
            call(f"import tools/gen/{f}", importlib.import_module, f[:-3])

# 2. 入口を呼ぶ
from atelier.ai import omakase
from atelier.qc import hand_check as handcheck
from atelier.qc import original_qc as origqc
from atelier.ai import finishers
p = call("omakase.plan", omakase.plan, "赤い髪の女の子", [])
if p is not None:
    notes.append(f"omakase.plan finish={p.finish}")
call("omakase.finishers", omakase.finishers)
call("omakase._default_check", omakase._default_check, img, "girl")
call("handcheck.check", handcheck.check, img, fetch=False)
call("handcheck._hands", handcheck._hands)
call("origqc._setup", origqc._setup)
call("origqc.check", origqc.check, img, "girl")
for t in call("finishers.available", finishers.available) or []:
    if not t["ready"]:
        if "入れ直して" in t["reason"]:
            fails.append(f"finishers.available {t['name']}: {t['reason']}")
        continue
    call(f"finishers.run {t['name']}", finishers.run, t["name"], img)
for name in ("retouch", "inking", "atmosphere", "materials", "upscale", "detail", "edit", "measure", "normlearn",
             "faceform", "facecheck", "feet", "hands", "bible", "tagger"):
    call(f"finishers._gen {name}", finishers._gen, name)
json.dump({"fails": fails, "notes": notes}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
'''


def bundle_files() -> list[str]:
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import bundle_list
    finally:
        sys.path.pop(0)
    return bundle_list.collect()


def probe(files: list[str], extensions: bool = True) -> dict:
    """extensions を False にすると、拡張の無い人の AtelIer として呼ぶ。files だけを一時の置き場に写し、リポジトリの外から入口を呼んだ結果（fails と notes）"""
    local = sorted({Path(f).stem for f in subprocess.run(["git", "ls-files", "tools/gen", "atelier"], cwd=ROOT,
                                                          capture_output=True, text=True).stdout.split()
                    if f.endswith(".py")} | {"atelier", "tools"})
    with tempfile.TemporaryDirectory() as d:
        app = Path(d) / "app"
        for f in files:
            if f.startswith("tests/"):
                continue
            (app / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / f, app / f)
        script, out = Path(d) / "probe" / "probe.py", Path(d) / "out.json"
        script.parent.mkdir()
        script.write_text(PROBE, encoding="utf-8")
        # 描く部品は配らず初めの起動で取るので、手元にあれば読ませて、その先の入口まで通す（worktree では元のリポジトリの .cache）
        common = Path(subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
                                     capture_output=True, text=True).stdout.strip() or ROOT / ".git").parent
        libs = list(dict.fromkeys(str(b / p) for b in (ROOT, common) for p in (".cache/gen/lib", ".cache/simple/lib")
                                  if (b / p).is_dir()))
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        if not extensions:
            env.update({k: "none" for k in env if re.fullmatch(r"ATELIER_[A-Z]+_DIR", k) and k.split("_")[1].lower() in FIELDS})
        env["TMPDIR"] = d   # probe の mkdtemp（約 140MB の部品の置き場）を d の中に作り、終わりに一緒に消す。/tmp に残って空きを食い潰した
        r = subprocess.run([sys.executable, "-I", str(script), str(app), json.dumps(local), str(out), *libs],
                           cwd=d, env=env, capture_output=True, text=True, timeout=600)
        if not out.exists():
            raise AssertionError(f"probe が終わらなかった:\n{r.stdout[-2000:]}\n{r.stderr[-3000:]}")
        return json.loads(out.read_text(encoding="utf-8"))


class BundleTest(unittest.TestCase):
    def test_bundle_has_what_features_read(self):
        res = probe(bundle_files())
        self.assertEqual(res["fails"], [], "配る中身に無い物を読んでいる:\n" + "\n".join(res["fails"]))

    def test_bundle_works_without_the_extensions(self):
        """拡張を 1 つも入れていない人の AtelIer でも、同じ入口が全部通る"""
        res = probe(bundle_files(), extensions=False)
        self.assertEqual(res["fails"], [], "拡張が無いと動かない:\n" + "\n".join(res["fails"]))

    def test_uninstall_removes_every_top_level(self):
        """配る一覧の最上位の名前は、アンインストールで全部消す（README.md が足されて残り、0.1.32 の試験で落ちた）"""
        out = subprocess.run([sys.executable, str(ROOT / "packaging" / "bundle_list.py")], capture_output=True, text=True, check=True).stdout
        tops = {line.split("/")[0] for line in out.splitlines() if line} | {"python"}
        nsi = (ROOT / "packaging" / "installer.nsi").read_text(encoding="utf-8")
        # RemoveAppFiles は、前の AtelIer の印を見てから RemoveAppItems の名前を消す
        self.assertIn("!insertmacro RemoveAppItems", nsi.split("!macro RemoveAppFiles", 1)[1].split("!macroend", 1)[0])
        macro = nsi.split("!macro RemoveAppItems", 1)[1].split("!macroend", 1)[0]
        left = sorted(t for t in tops if f'"$INSTDIR\\{t}"' not in macro)
        self.assertEqual(left, [], "RemoveAppItems で消さない最上位の物")

    def test_word_strings_do_not_pull_scripts(self):
        """語の文字列（"ベンチ": "bench"）が台本の名前と同じでも配る一覧に入れず、読み込む台本は全部入れる"""
        import ast
        out = subprocess.run([sys.executable, str(ROOT / "packaging" / "bundle_list.py")], capture_output=True, text=True, check=True).stdout
        have = set(out.splitlines())
        self.assertNotIn("README.md", have)
        self.assertNotIn("tools/gen/bench.py", have)
        gen = {p.stem for p in (ROOT / "tools" / "gen").glob("*.py")}
        need = set()
        for f in (ROOT / "atelier").rglob("*.py"):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Import):
                    need |= {a.name.split(".")[0] for a in n.names}
                elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                    need.add(n.module.split(".")[0])
                elif isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                    fn = n.func
                    if (fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")) in ("_gen", "import_module", "__import__"):
                        need.add(n.args[0].value.split(".")[0])
        lost = sorted(f"tools/gen/{m}.py" for m in need & gen if f"tools/gen/{m}.py" not in have)
        self.assertEqual(lost, [], "atelier が読み込む台本が配る一覧から抜けた")

    def test_build_uses_bundle_list(self):
        """build.sh が手で並べた一覧に戻っていないこと"""
        sh = (ROOT / "packaging" / "build.sh").read_text(encoding="utf-8")
        self.assertIn("bundle_list.py", sh)
        self.assertNotIn("tools/gen/hands.py tools/gen/cdhome.py", sh)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--files"]:   # 別の一覧（例: 直す前の build.sh の一覧）で流す
        print(json.dumps(probe(sys.argv[2:]), ensure_ascii=False, indent=1))
    elif sys.argv[1:2] == ["--list"]:  # 一覧のファイル（1 行に 1 つ）で流す
        print(json.dumps(probe(Path(sys.argv[2]).read_text(encoding="utf-8").split()), ensure_ascii=False, indent=1))
    else:
        unittest.main()
