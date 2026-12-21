"""更新の Setup.exe が新しい版を置く途中で止まっても、前の版が起動できる形で残ること（#499）。

Windows の実機はここに無いので、installer.nsi の更新の段（前の版を片づけてから新しい版を置き終えるまで）を
小さな読み手で読んで、偽のインストール先で動かす。新しい版を置く途中で空きが無くなった形を、
NSIS の「中止」（.onInstFailed へ行く）と「無視」（エラーの印が立って先へ進む）の両方で試す。
読み手が知らない命令に当たったら落とすので、installer.nsi に新しい命令を足したら、ここにも足す。
"""
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NSI = ROOT / "packaging" / "installer.nsi"

OLD_FILES = {"VERSION": "0.1.0", "LICENSE": "l", "atelier/__init__.py": "old", "atelier/app/main.py": "old",
             "python/pythonw.exe": "old-py", "python/Lib/os.py": "old", "tools/gen/a.py": "old",
             "config/a.json": "{}", "docs/a.md": "old", "styles/a.json": "{}", "casts/a.json": "{}"}
NEW_FILES = {"atelier/app/main.py": "new", "atelier/app/new.py": "new", "python/Lib/os.py": "new",
             "python/pythonw.exe": "new-py", "tools/gen/a.py": "new", "atelier/__init__.py": "new",
             "config/a.json": "{}", "docs/a.md": "new", "styles/a.json": "{}", "casts/a.json": "{}",
             "LICENSE": "l", "VERSION": "0.2.0"}
USER_FILES = {"my-notes.txt": "利用者の物"}


class _Abort(Exception):
    pass


class Nsis:
    """installer.nsi の更新の段に出る命令だけを読む小さな読み手"""

    def __init__(self, text, inst, fail_after=None, on_fail="abort", locked=(), release_after_sleeps=None):
        self.inst, self.fail_after, self.on_fail = inst, fail_after, on_fail
        self.locked = {inst / n for n in locked}     # 使われていて付け替えも消すのもできない物
        # 閉じたアプリがファイルを離すまでの Sleep の回数（None は離さないまま）
        self.release_after_sleeps, self.sleeps = release_after_sleeps, 0
        self.defines, self.macros, self.funcs, self.vars = {}, {}, {}, {}
        self.errors = False
        lines = [l.strip() for l in text.splitlines()]
        i = 0
        while i < len(lines):
            l = lines[i]
            m = re.match(r'!define (\S+) "(.*)"$', l)
            if m:
                self.defines[m.group(1)] = m.group(2)
            if l.startswith("!macro "):
                head = l.split()[1:]
                j = lines.index("!macroend", i)
                self.macros[head[0]] = (head[1:], lines[i + 1:j])
                i = j
            elif l.startswith("Function "):
                j = lines.index("FunctionEnd", i)
                self.funcs[l.split()[1]] = lines[i + 1:j]
                i = j
            i += 1
        main = text.split('Section "AtelIer" SecMain', 1)[1].split("SectionEnd", 1)[0]
        body = [l.strip() for l in main.splitlines()]
        # 動いている AtelIer を閉じる段のあとから、アンインストーラーを書く前まで
        closed = next(k for k, l in enumerate(body) if l.startswith('DetailPrint "動いていた AtelIer を閉じました"'))
        start = next(k for k in range(closed, len(body)) if body[k] == "${EndIf}") + 1
        stop = next(k for k, l in enumerate(body) if l.startswith("WriteUninstaller"))
        self.main = body[start:stop]

    def path(self, s):
        for _ in range(5):
            s = re.sub(r"\$\{(\w+)\}", lambda m: self.defines.get(m.group(1), m.group(0)), s)
        s = s.replace("$INSTDIR", str(self.inst))
        if s.endswith("\\*.*"):
            s = s[:-4]
        return Path(s.replace("\\", "/"))

    def cond(self, l):
        neg = "Not}" in l.split()[0]
        rest = l.split(None, 1)[1]
        if rest.startswith("${FileExists}"):
            v = self.path(rest.split(None, 1)[1].strip('"')).exists()
        elif rest == "${Errors}":
            v = self.errors
        else:
            m = re.match(r'(\$\w+) (==|!=) "(.*)"$', rest)
            if not m:
                raise AssertionError(f"読めない条件: {l}")
            v = (self.vars.get(m.group(1), "") == m.group(3)) == (m.group(2) == "==")
        return v != neg

    def run(self, block):
        i = 0
        while i < len(block):
            l = block[i]
            if l.startswith("${If}") or l.startswith("${IfNot}"):
                # 対の ${Else} と ${EndIf} を探す
                depth, j, els = 0, i, None
                while True:
                    j += 1
                    t = block[j]
                    if t.startswith("${If}") or t.startswith("${IfNot}"):
                        depth += 1
                    elif t == "${EndIf}":
                        if depth == 0:
                            break
                        depth -= 1
                    elif t == "${Else}" and depth == 0:
                        els = j
                v = self.cond(l)
                k = i + 1
                while block[k].startswith(("${AndIf", "${OrIf")):
                    c = self.cond(block[k])
                    v = (v and c) if block[k].startswith("${AndIf") else (v or c)
                    k += 1
                end_true = els if els is not None else j
                self.run(block[k:end_true] if v else (block[els + 1:j] if els is not None else []))
                i = j + 1
                continue
            self.step(l)
            i += 1

    def step(self, l):
        if not l or l.startswith(";") or l.split()[0] in ("SetOutPath", "DetailPrint"):
            return
        words = l.split(None, 1)
        cmd, arg = words[0], (words[1] if len(words) > 1 else "")
        args = re.findall(r'"([^"]*)"|(\S+)', arg)
        args = [a or b for a, b in args]
        if cmd == "!insertmacro":
            params, body = self.macros[args[0]]
            sub = dict(zip(params, args[1:]))
            self.run([re.sub(r"\$\{(\w+)\}", lambda m: sub.get(m.group(1), m.group(0)), b) for b in body])
        elif cmd == "Call":
            self.run(self.funcs[args[0]])
        elif cmd == "Sleep":
            self.sleeps += 1
            if self.release_after_sleeps is not None and self.sleeps >= self.release_after_sleeps:
                self.locked = set()
        elif cmd == "ClearErrors":
            self.errors = False
        elif cmd == "StrCpy":
            self.vars[args[0]] = args[1]
        elif cmd == "CreateDirectory":
            self.path(args[0]).mkdir(parents=True, exist_ok=True)
        elif cmd == "Rename":
            src, dst = self.path(args[0]), self.path(args[1])
            if src.exists() and not dst.exists() and src not in self.locked:
                src.rename(dst)
            else:
                self.errors = True
        elif cmd == "RMDir":
            if args[0] == "/r":
                if self.path(args[1]) in self.locked:
                    # Windows では、掴まれた 1 つだけが残り、ほかのファイルは消える
                    files = sorted(f for f in self.path(args[1]).rglob("*") if f.is_file())
                    for f in files[1:]:
                        f.unlink()
                    return
                shutil.rmtree(self.path(args[1]), ignore_errors=True)
            else:
                try:
                    self.path(args[0]).rmdir()
                except OSError:
                    self.errors = True
        elif cmd == "Delete":
            p = self.path(args[0])
            if p.is_file():
                p.unlink()
        elif cmd == "Abort":
            raise _Abort(arg)
        elif cmd == "File":
            self.extract()
        else:
            raise AssertionError(f"読み手の知らない命令: {l}")

    def extract(self):
        for n, (rel, body) in enumerate(NEW_FILES.items()):
            if self.fail_after is not None and n >= self.fail_after:
                if self.on_fail == "abort":
                    raise _Abort("disk full")
                self.errors = True
                continue
            p = self.inst / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")

    def install(self):
        try:
            self.run(self.main)
            return "ok"
        except _Abort:
            if ".onInstFailed" in self.funcs:
                self.run(self.funcs[".onInstFailed"])
            return "failed"


def tree(d):
    return {p.relative_to(d).as_posix(): p.read_text(encoding="utf-8") for p in sorted(d.rglob("*")) if p.is_file()}


class InstallerUpdateRollbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/dev/shm" if Path("/dev/shm").is_dir() else None))
        self.inst = self.tmp / "AtelIer"
        for rel, body in {**OLD_FILES, **USER_FILES}.items():
            (self.inst / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.inst / rel).write_text(body, encoding="utf-8")
        (self.inst / "Uninstall.exe").write_text("u", encoding="utf-8")
        self.text = NSI.read_text(encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def old_left_whole(self):
        want = {**OLD_FILES, **USER_FILES, "Uninstall.exe": "u"}
        self.assertEqual(tree(self.inst), want, "前の版が元のまま残っていない")

    def test_abort_while_extracting_keeps_old(self):
        for n in (0, 1, 5, len(NEW_FILES) - 1):
            with self.subTest(fail_after=n):
                self.setUp()
                self.assertEqual(Nsis(self.text, self.inst, fail_after=n, on_fail="abort").install(), "failed")
                self.old_left_whole()

    def test_ignored_write_errors_keep_old(self):
        for n in (0, 3, len(NEW_FILES) - 1):
            with self.subTest(fail_after=n):
                self.setUp()
                self.assertEqual(Nsis(self.text, self.inst, fail_after=n, on_fail="ignore").install(), "failed")
                self.old_left_whole()

    def test_success_replaces_old_and_leaves_no_backup(self):
        self.assertEqual(Nsis(self.text, self.inst).install(), "ok")
        got = tree(self.inst)
        self.assertEqual(got, {**NEW_FILES, **USER_FILES, "Uninstall.exe": "u"}, "古いファイルが残るか、新しい版が欠けた")

    def test_next_setup_recovers_from_killed_update(self):
        """電源が落ちるなどで Setup.exe ごと止まり控えが残ったまま。次の Setup.exe が失敗しても前の版が残り、通れば新しい版になる"""
        nsis = Nsis(self.text, self.inst, fail_after=4, on_fail="abort")
        nsis.funcs.pop(".onInstFailed", None)     # 戻す前に止まった形
        nsis.install()
        self.assertEqual(Nsis(self.text, self.inst, fail_after=2, on_fail="abort").install(), "failed")
        self.old_left_whole()
        self.assertEqual(Nsis(self.text, self.inst).install(), "ok")
        self.assertEqual(tree(self.inst), {**NEW_FILES, **USER_FILES, "Uninstall.exe": "u"})

    def test_locked_item_while_moving_keeps_old(self):
        """前の版の物が使われていて控えへ移せないときは、移した物も元へ戻し、前の版のまま止める"""
        self.assertEqual(Nsis(self.text, self.inst, locked=("python",)).install(), "failed")
        self.old_left_whole()
        self.assertFalse((self.inst / ".update-old").exists())

    def test_item_released_soon_after_closing_is_moved(self):
        """閉じたアプリがファイルを少し遅れて離すときは、待って移し直して入れきる（すぐ中止にしない）"""
        self.assertEqual(Nsis(self.text, self.inst, locked=("python",), release_after_sleeps=2).install(), "ok")
        self.assertEqual(tree(self.inst), {**NEW_FILES, **USER_FILES, "Uninstall.exe": "u"})

    def test_fresh_install_failure_does_not_touch_user_files(self):
        for rel in OLD_FILES:
            (self.inst / rel).unlink()
        self.assertEqual(Nsis(self.text, self.inst, fail_after=3, on_fail="abort").install(), "failed")
        self.assertEqual({k: v for k, v in tree(self.inst).items() if k in USER_FILES}, USER_FILES)

    def test_lists_name_the_same_items(self):
        """控えへ移す名前と、消す名前の並びがずれると、移さずに残った古い物や戻せない物が出る"""
        def names(macro, pat):
            body = self.text.split(f"!macro {macro}", 1)[1].split("!macroend", 1)[0]
            return set(re.findall(pat, body))
        self.assertEqual(names("MoveAppItems", r'"\$\{TO\}" "([^"]+)"'),
                         names("RemoveAppItems", r'"\$INSTDIR\\([^"\\]+)"'))


if __name__ == "__main__":
    unittest.main()
