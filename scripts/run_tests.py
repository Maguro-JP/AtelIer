#!/usr/bin/env python3
"""テストを、ファイルごとに別の処理で流す。

1 つの処理で全部を流すと、閉じた窓の分のメモリが増え続け、数百の窓を開け閉めしたあとに Qt の中で落ちる。
モデルの部品（torch、diffusers）が無い環境では、tests/needs_models.txt のファイルを飛ばす（--all で飛ばさない）。
今は 1 つも書いていない。部品の中身を使わない試験は空の部品で流し、使う試験だけを 1 本ずつ飛ばす（tests/model_parts.py）。

    python3 scripts/run_tests.py            全部（部品が無ければ、要るファイルを飛ばす）
    python3 scripts/run_tests.py test_brushtools test_canvasfix
    python3 scripts/run_tests.py -j 4       4 つの処理を並べて流す（1 ファイルは 1 つの処理のまま）
    python3 scripts/run_tests.py --changed origin/main   変えたファイルに関係する試験だけ（.claude/hooks/test.sh の止まる前の確かめ）

並べて流しても、1 ファイルを 1 つの処理で流す決まりは変えない（窓のメモリが溜まって落ちるのを避ける）。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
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
    """本物の部品があるか。試験が置く空の部品（tests/stubs）は数えない。見分け方は tests/model_parts.py の 1 か所に置き、
    tests の一式（tests/__init__.py は Qt と設定の置き場を用意する）を読み込まずに、そのファイルだけを読む"""
    spec = importlib.util.spec_from_file_location("model_parts", ROOT / "tests" / "model_parts.py")
    parts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parts)
    return parts.have_real()


def counts(output: str) -> tuple[int, int]:
    """unittest の出力から、流した試験の本数と、そのうち試験の中で飛ばした本数を読む（読めなければ 0）。
    ファイルは流れても、中の試験が飛んでいれば確かめていない。飛ばした本数を毎回出して、流れていない試験に気づけるようにする"""
    ran = re.findall(r"^Ran (\d+) tests? in", output, re.M)   # unittest のまとめは最後に出る。試験が出した同じ形の行は読まない
    skipped = re.findall(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", output, re.M)
    return int(ran[-1]) if ran else 0, int(skipped[-1]) if skipped else 0


def run(name: str) -> tuple[bool, str, int, int]:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", ATELIER_CHECK="off", ATELIER_ASSUME_FREE_RAM_GB="64")
    try:
        done = subprocess.run([sys.executable, "-m", "unittest", f"tests.{name}"], cwd=ROOT, env=env, capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, f"{TIMEOUT} 秒で終わらなかった", 0, 0
    lines = [line for line in done.stderr.splitlines() if "propagateSizeHints" not in line]
    last = next((line for line in reversed(lines) if line.startswith(("OK", "FAILED"))), f"終了コード {done.returncode}")
    return (done.returncode == 0, last if done.returncode == 0 else "\n".join(lines[-40:]), *counts(done.stderr))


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


# 1 本で数分かかる大きな試験のファイルは、組（TestCase）ごとか試験（test_ の関数）ごとに分けて別の組に配る。分けないと、
# このファイルだけで試験の段の長さが決まった（test_draw は 1 本で約 400 秒、test_layout_entrances は約 360 秒）
SPLIT = {"test_draw": "class", "test_layout_entrances": "method"}
# 単位（ファイル、または分けたファイルの組か試験）ごとの、Actions で -j 4 で流したときの秒。組の分け方にだけ使う。
# 表に無い物は中くらいの重さ（表の中央値）とみなす。測り直すときは --save-seconds を付けて全部を流す
SECONDS = ROOT / "tests" / "shard_seconds.json"


def units(name: str) -> list[str]:
    """1 つの試験のファイルを、別の処理で流す単位に分ける。SPLIT に無いファイルはファイルそのものが 1 単位"""
    how = SPLIT.get(name)
    if not how:
        return [name]
    out, cls = [], None
    for line in (ROOT / "tests" / f"{name}.py").read_text(encoding="utf-8").splitlines():
        m = re.match(r"class (\w+)\(", line)
        if m:
            cls = m.group(1)
            continue
        m = re.match(r"    def (test\w*)\(", line)
        if m and cls:
            unit = f"{name}.{cls}" if how == "class" else f"{name}.{cls}.{m.group(1)}"
            if unit not in out:
                out.append(unit)
    return out


def load_seconds() -> dict[str, float]:
    try:
        return {k: float(v) for k, v in json.loads(SECONDS.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        return {}


def shard(todo: list[str], i: int, n: int, seconds: dict[str, float] | None = None) -> list[str]:
    """試験を n 組に分けた i 組目（1 から）。重い順に、今の秒の合計が一番少ない組へ配る。
    どの組の処理も同じ一覧と同じ表から同じ分け方を出す。組の中は重い順に並べ、長い物から先に始める"""
    seconds = load_seconds() if seconds is None else seconds
    every = [u for name in todo for u in units(name)]
    known = sorted(seconds.values())
    middle = known[len(known) // 2] if known else 1.0
    cost = {u: seconds.get(u, middle) for u in every}
    groups: list[list[str]] = [[] for _ in range(n)]
    total = [0.0] * n
    for u in sorted(every, key=lambda u: (-cost[u], u)):
        k = min(range(n), key=lambda k: (total[k], k))
        groups[k].append(u)
        total[k] += cost[u]
    return groups[i - 1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="流すテストのファイルの名前（.py は付けない）")
    parser.add_argument("--all", action="store_true", help="モデルの部品が無くても、全部流す")
    parser.add_argument("-j", "--jobs", type=int, default=1, help="並べて流す処理の数（既定 1）")
    parser.add_argument("--changed", metavar="BASE", help="BASE から変えたファイルに関係する試験だけを流す")
    parser.add_argument("--shard", metavar="I/N", help="全部の試験を N 組に分けた I 組目（1 から）だけを流す。Actions で並べて流すため")
    parser.add_argument("--save-seconds", action="store_true", help="流した単位の秒を tests/shard_seconds.json に書き足す（組の分け方に使う）")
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
        ok, text, n, cut = run(name)
        return name, ok, text, time.time() - t0, n, cut
    took, tests, cuts = {}, 0, 0
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for name, ok, text, sec, n, cut in pool.map(one, todo):
            print(f"{'OK  ' if ok else 'FAIL'} {name}（{sec:.0f} 秒、{n} 本" + (f"、うち {cut} 本を飛ばした" if cut else "") + "）"
                  + ("" if ok else f"\n{text}"), flush=True)
            took[name] = round(sec)
            tests += n
            cuts += cut
            if not ok:
                failed.append(name)
    if args.save_seconds:
        table = load_seconds() | took
        SECONDS.write_text(json.dumps(dict(sorted(table.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    ran = len(todo)
    print(f"\n{ran} ファイル（{tests} 本）を流し、{len(failed)} ファイルが落ちた（{time.time() - start:.0f} 秒）。"
          + (f"試験の中で {cuts} 本を飛ばした（本物の部品や模型が要る物など）。" if cuts else "")
          + (f"モデルの部品が無いので {len(skipped)} ファイルを飛ばした。" if skipped else ""))
    if failed:
        print("落ちたファイル: " + " ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
