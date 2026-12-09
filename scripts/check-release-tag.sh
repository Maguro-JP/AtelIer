#!/bin/sh
# Do not treat a release created from another commit as this build's release.
set -eu
tag=${1:?tag}
expected=${2:?commit}
remote=${3:-origin}
refs=$(git ls-remote --tags "$remote" "refs/tags/$tag" "refs/tags/$tag^{}")
actual=$(printf '%s\n' "$refs" | awk -v ref="refs/tags/$tag" '
  $2 == ref { plain = $1 }
  $2 == ref "^{}" { peeled = $1 }
  END { print peeled != "" ? peeled : plain }
')
if [ -n "$actual" ] && [ "$actual" != "$expected" ]; then
  echo "$tag は別コミット $actual を指しています（今回 $expected）。版番号を変えてください。" >&2
  exit 1
fi
