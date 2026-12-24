#!/usr/bin/env bash
set -euo pipefail

version=${1:?Pass the release version}
printf '## AtelIer v%s\n' "$version"
# 見出しは日付のある物（## 0.2.0（2026-10-24））と無い物がある。同じ番号が前の系列にもあるので、先に出た方（新しい方）だけを読む
awk -v title="## ${version}" '
    /^## / {
        if (found) exit
        found = $0 == title || index($0, title "（") == 1
        next
    }
    found { print }
' CHANGELOG.md
