#!/usr/bin/env bash
# 試験を流す。落ちたら exit 2 で止め、出力を返す。通れば最後の 1 行だけ出す。
#
# 2 つの使い方がある。
# - マージの前（CLAUDE.md の決まり）: bash .claude/hooks/test.sh </dev/null
#   torch の要らない試験を全部、ファイルごとに別の処理で、並べて流す（tests/needs_models.txt の試験は部品が無ければ飛ばす）。
# - 止まる前のフック（.claude/settings.json の Stop。上限 600 秒）: 標準入力にフックの JSON が来る。
#   全部では上限に収まらないので、origin/main から変えたファイルに関係する試験だけを流す（scripts/run_tests.py --changed）。
# 前は「コマンドが見つからなかったので何もしない」で exit 0 だけをしていて、マージ前に流す決まりが空になっていた。
# ATELIER_TESTS=all を付けると、フックでも全部を流す。
set -uo pipefail
input="$(cat 2>/dev/null || true)"
# 自分が止めた直後の再実行では走らない（無限ループ防止）
if python3 -c 'import json, sys; sys.exit(0 if json.load(sys.stdin.buffer).get("stop_hook_active") else 1)' <<<"$input" 2>/dev/null; then exit 0; fi  # no-fake: ignore（読めない入力では、Traceback を出さずに、いつも通り走る）
cd "$(git rev-parse --show-toplevel)" || exit 2
jobs="$(python3 -c 'import os; print(max(1, min(4, os.cpu_count() or 1)))')"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
if [ -n "$input" ] && [ "${ATELIER_TESTS:-}" != "all" ]; then
  base="origin/main"
  git rev-parse --verify -q "$base" >/dev/null || base="HEAD"
  python3 scripts/run_tests.py -j "$jobs" --changed "$base" >"$log" 2>&1
else
  python3 scripts/run_tests.py -j "$jobs" >"$log" 2>&1
fi
status=$?
if [ "$status" -ne 0 ]; then
  grep -v '^OK  ' "$log" | tail -n 200 >&2
  exit 2
fi
tail -n 1 "$log"
exit 0
