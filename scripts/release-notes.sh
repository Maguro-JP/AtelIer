#!/usr/bin/env bash
set -euo pipefail

version=${1:?Pass the release version}
printf '## AtelIer v%s\n' "$version"
awk -v title="## ${version}（" '
    /^## / {
        if (found) exit
        found = index($0, title) == 1
        next
    }
    found { print }
' CHANGELOG.md
