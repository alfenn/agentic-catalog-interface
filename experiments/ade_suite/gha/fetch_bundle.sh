#!/usr/bin/env bash
# fetch_bundle.sh DEST ASSET...  Download release assets and verify each against the sha256 lines in the release notes.
# Env: GH_TOKEN, BUNDLE_REPO (default $GITHUB_REPOSITORY), BUNDLE_TAG (default heldout-bundle-taskbank5).
set -euo pipefail
dest=$1; shift
repo=${BUNDLE_REPO:-$GITHUB_REPOSITORY}
tag=${BUNDLE_TAG:-heldout-bundle-taskbank5}
mkdir -p "$dest"
notes=$(gh release view "$tag" --repo "$repo" --json body -q .body)
for asset in "$@"; do
  want=$(printf '%s\n' "$notes" | tr -d '\r' | awk -v a="$asset" '$2 == a && $1 ~ /^[0-9a-f]{64}$/ {print $1}')
  [ "$(printf '%s\n' "$want" | grep -c .)" = 1 ] || { echo "release notes have no unique checksum for $asset" >&2; exit 1; }
  gh release download "$tag" --repo "$repo" --pattern "$asset" --dir "$dest" --clobber
  got=$(sha256sum "$dest/$asset" | cut -d' ' -f1)
  [ "$got" = "$want" ] || { echo "checksum mismatch for $asset: $got != $want" >&2; exit 1; }
  echo "verified $asset $got"
done
