#!/bin/sh
# Actions の作業ブランチの回で、重い段を流す意味があるかを決め、GITHUB_OUTPUT に run=true か run=false を書く。
#
#   sh scripts/ci_gate.sh              main に無い変更が 1 つでもあれば流す
#   sh scripts/ci_gate.sh android/     main に無い変更のうち、android/ の下の物があるときだけ流す
#
# マージ済みのブランチや、main を取り込んだだけで main と同じ中身のブランチの push でも、同じ試験が流れ続けていた。
# main と手で動かした回は必ず流す（Release を決める回を飛ばさない）。main と比べられなかったときも流す（見落とすより無駄の方がよい）。
set -u
out=${GITHUB_OUTPUT:-/dev/stdout}
say() { echo "$1"; echo "run=$2" >>"$out"; exit 0; }

[ "${GITHUB_EVENT_NAME:-}" = push ] && [ "${GITHUB_REF:-}" != refs/heads/main ] || say "main か手で動かした回なので流します" true

# 比べる API は main と分かれた所からのブランチの変更を出す。main を取り込んで中身が同じになったブランチは 0 件になる
files=$(gh api "repos/$GITHUB_REPOSITORY/compare/main...$GITHUB_SHA" \
  --jq 'if .status == "identical" or .status == "behind" then empty else .files[].filename end') \
  || say "main と比べられなかったので流します" true
[ -n "$files" ] || say "この commit の中身は main に入っているので流しません" false
# API が返すファイルは 300 件までなので、300 件あれば絞らずに流す
[ "$(printf '%s\n' "$files" | wc -l)" -lt 300 ] || say "変えたファイルが多いので流します" true
[ $# -gt 0 ] || say "main に無い変更があるので流します" true
for prefix in "$@"; do
  printf '%s\n' "$files" | grep -q "^$prefix" && say "$prefix の下を変えたので流します" true
done
say "$* の下は変えていないので流しません" false
