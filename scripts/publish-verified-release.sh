#!/usr/bin/env bash
# Publish verified artifacts from one exact commit; never move tags or replace assets.
set -euo pipefail

tag=${1:?release tag}
source_sha=${2:?tested commit}
setup=${3:?Windows installer}
# 空なら APK を付けない（決まった鍵で署名できなかった版。付けるとスマホで前の版の上から入らない）
apk=${4-}
notes=${5:?release notes}
repo=${GITHUB_REPOSITORY:?repository}
[[ "$source_sha" =~ ^[0-9a-f]{40}$ ]]
die() { printf '%s\n' "$*" >&2; exit 1; }
test -s "$setup" && test -s "$notes" || die "A tested artifact or the release notes are missing."
[[ -z "$apk" ]] || test -s "$apk" || die "The tested APK is missing."
assets=("$setup")
[[ -z "$apk" ]] || assets+=("$apk")

tag_commit() {
  git ls-remote --tags origin "refs/tags/$tag" "refs/tags/$tag^{}" |
    awk -v ref="refs/tags/$tag" '
      $2 == ref { plain = $1 }
      $2 == ref "^{}" { peeled = $1 }
      END { print peeled != "" ? peeled : plain }'
}

checked_tag_commit() {
  local actual
  actual=$(tag_commit) || die "Could not read remote tag $tag."
  [[ -z "$actual" || "$actual" == "$source_sha" ]] ||
    die "$tag points to $actual, not tested commit $source_sha."
  printf '%s\n' "$actual"
}

actual=$(checked_tag_commit)
# List successfully before deciding there is no release. A 403/timeout
# must not be interpreted as a missing release or trigger creation.
pages=$(gh api --paginate --slurp "repos/$repo/releases?per_page=100")
release=$(jq -ce --arg tag "$tag" '
  [.[][] | select(.tag_name == $tag)] |
  if length > 1 then error("multiple releases for tag")
  elif length == 1 then .[0]
  else {} end
' <<< "$pages")

if [[ "$release" == '{}' ]]; then
  latest=$(checked_tag_commit)
  [[ "$latest" == "$actual" ]] || die "$tag changed before release creation."
  if [[ -n "$actual" ]]; then
    gh release create "$tag" "${assets[@]}" --repo "$repo" --verify-tag \
      --title "AtelIer $tag" --notes-file "$notes"
  else
    gh release create "$tag" "${assets[@]}" --repo "$repo" --target "$source_sha" \
      --title "AtelIer $tag" --notes-file "$notes"
  fi
  exit 0
fi

jq -e '.prerelease == false and (.draft | type == "boolean")' <<< "$release" >/dev/null ||
  die "$tag is a prerelease or returned an invalid release record."
draft=$(jq -r '.draft' <<< "$release")
if [[ -z "$actual" ]]; then
  [[ "$draft" == true ]] || die "Public release $tag has no remote tag."
  jq -e --arg sha "$source_sha" '.target_commitish == $sha' <<< "$release" >/dev/null ||
    die "Draft $tag does not target tested commit $source_sha."
fi

missing=()
for path in "${assets[@]}"; do
  name=${path##*/}
  hash=$(sha256sum -- "$path"); hash=${hash%% *}
  # Accept only an uploaded file proven to be the exact same bytes. No
  # --clobber, and a same-name partial/conflicting file requires review.
  state=$(jq -er --arg name "$name" --arg digest "sha256:$hash" '
    [.assets[] | select(.name == $name)] |
    if length == 0 then "missing"
    elif length == 1 and .[0].state == "uploaded" and .[0].digest == $digest then "match"
    else "conflict" end
  ' <<< "$release")
  case "$state" in
    missing) missing+=("$path") ;;
    match) ;;
    *) die "Existing asset $name cannot be verified against tested artifacts; not replacing it." ;;
  esac
done

latest=$(checked_tag_commit)
if [[ "$latest" != "$actual" ]]; then
  die "$tag changed while checking release assets; not uploading."
fi
if (( ${#missing[@]} )); then
  gh release upload "$tag" "${missing[@]}" --repo "$repo"
fi
if [[ "$draft" == true ]]; then
  latest=$(checked_tag_commit)
  [[ "$latest" == "$actual" ]] || die "$tag changed before publication."
  gh release edit "$tag" --repo "$repo" --draft=false --latest
fi
printf '%s\n' "$tag matches the tested commit and distribution files."
