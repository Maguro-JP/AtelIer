#!/usr/bin/env python3
"""テストを、ファイルごとに別の処理で流す。

1 つの処理で全部を流すと、閉じた窓の分のメモリが増え続け、数百の窓を開け閉めしたあとに Qt の中で落ちる。
モデルの部品（torch、diffusers）が無い環境では、tests/needs_models.txt のファイルを飛ばす（--all で飛ばさない）。

    python3 scripts/run_tests.py            全部（部品が無ければ、要るファイルを飛ばす）
    python3 scripts/run_tests.py test_brushtools test_canvasfix
    python3 scripts/run_tests.py -j 4       4 つの処理を並べて流す（1 ファイルは 1 つの処理のまま）
    python3 scripts/run_tests.py --changed origin/main   変えたファイルに関係する試験だけ（.claude/hooks/test.sh の止まる前の確かめ）

並べて流しても、1 ファイルを 1 つの処理で流す決まりは変えない（窓のメモリが溜まって落ちるのを避ける）。
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 1500   # 1 ファイルの上限（秒）。test_draw は 4 つ並べると 14 分ほどかかる（前の 300 秒では途中で切られた）


def needs_models() -> set[str]:
    lines = (ROOT / "tests" / "needs_models.txt").read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def have_models() -> bool:
    return all(importlib.util.find_spec(name) is not None for name in ("torch", "diffusers"))


def run(name: str) -> tuple[bool, str]:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", ATELIER_CHECK="off", ATELIER_ASSUME_FREE_RAM_GB="64")
    try:
        done = subprocess.run([sys.executable, "-m", "unittest", f"tests.{name}"], cwd=ROOT, env=env, capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, f"{TIMEOUT} 秒で終わらなかった"
    lines = [line for line in done.stderr.splitlines() if "propagateSizeHints" not in line]
    last = next((line for line in reversed(lines) if line.startswith(("OK", "FAILED"))), f"終了コード {done.returncode}")
    return done.returncode == 0, last if done.returncode == 0 else "\n".join(lines[-40:])


def changed_files(base: str) -> list[str]:
    """base から今の作業の木までに変えたファイル（まだコミットしていない物と、新しく足した物も含む）"""
    def git(*a):
        r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, errors="replace")
        return r.stdout.splitlines() if r.returncode == 0 else []
    files = set(git("diff", "--name-only", base)) | set(git("ls-files", "--others", "--exclude-standard"))
    return sorted(f for f in files if f)


def related(files: list[str]) -> list[str]:
    """変えたファイルに関係する試験。変えた試験そのものと、変えた atelier の部品（モジュールの名前）を読み込む試験。
    部品の名前で選ぶので、間接に使う試験は漏れる。マージの前は全部を流す（.claude/hooks/test.sh を引数なしで）"""
    tests = sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
    picked = {Path(f).stem for f in files if f.startswith("tests/test_") and f.endswith(".py")}
    mods = [f[:-3].replace("/", ".") for f in files if f.startswith("atelier/") and f.endswith(".py")]
    if mods:
        words = []
        for m in mods:
            pkg, _, leaf = m.rpartition(".")
            words += [re.escape(m), rf"from {re.escape(pkg)} import[^\n]*\b{re.escape(leaf)}\b"]
        pat = re.compile("|".join(words))
        for t in tests:
            text = (ROOT / "tests" / f"{t}.py").read_text(encoding="utf-8", errors="replace")
            if pat.search(text):
                picked.add(t)
    return sorted(t for t in picked if t in tests)


# 1 本で数分かかる大きな試験のファイルは、組（TestCase）ごとに分けて別の組に配る。分けないと、
# このファイルだけで試験の段の長さが決まった（test_draw は 1 本で約 400 秒）
SPLIT = ("test_draw",)


def shard(todo: list[str], i: int, n: int) -> list[str]:
    """試験を n 組に分けた i 組目（1 から）。大きなファイルは組ごとに分け、名前の順に順番に配る"""
    import re
    units = []
    for name in todo:
        if name in SPLIT:
            text = (ROOT / "tests" / f"{name}.py").read_text(encoding="utf-8")
            units += [f"{name}.{c}" for c in re.findall(r"^class (\w+)\(.*TestCase\)", text, re.M)]
        else:
            units.append(name)
    return units[i - 1::n]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="流すテストのファイルの名前（.py は付けない）")
    parser.add_argument("--all", action="store_true", help="モデルの部品が無くても、全部流す")
    parser.add_argument("-j", "--jobs", type=int, default=1, help="並べて流す処理の数（既定 1）")
    parser.add_argument("--changed", metavar="BASE", help="BASE から変えたファイルに関係する試験だけを流す")
    parser.add_argument("--shard", metavar="I/N", help="全部の試験を N 組に分けた I 組目（1 から）だけを流す。Actions で並べて流すため")
    args = parser.parse_args()
    if args.changed:
        names = related(changed_files(args.changed))
        if not names:
            print("変えたファイルに関係する試験はありません")
            return 0
    else:
        names = args.names or sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
    skip = set() if (args.all or args.names or have_models()) else needs_models()
    failed, start = [], time.time()
    skipped = [n for n in names if n in skip]
    todo = [n for n in names if n not in skip]
    if args.shard:
        i, n = (int(x) for x in args.shard.split("/"))
        todo = shard(todo, i, n)

    def one(name):
        t0 = time.time()
        ok, text = run(name)
        return name, ok, text, time.time() - t0
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for name, ok, text, sec in pool.map(one, todo):
            print(f"{'OK  ' if ok else 'FAIL'} {name}（{sec:.0f} 秒）" + ("" if ok else f"\n{text}"), flush=True)
            if not ok:
                failed.append(name)
    ran = len(todo)
    print(f"\n{ran} ファイルを流し、{len(failed)} ファイルが落ちた（{time.time() - start:.0f} 秒）。"
          + (f"モデルの部品が無いので {len(skipped)} ファイルを飛ばした。" if skipped else ""))
    if failed:
        print("落ちたファイル: " + " ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
