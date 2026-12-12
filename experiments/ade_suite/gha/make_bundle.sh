#!/usr/bin/env bash
# Publish the evaluation bundle as GitHub release assets from the laptop that built it.
# Usage: make_bundle.sh [--repo OWNER/REPO] [--tag TAG] [--inbound DIR] [--dry-run]
# The release notes carry one "<sha256>  <asset>" line per asset; heldout-matrix.yml verifies them.
# Task packages hold private keys: the release is public by decision (see README.md).
set -euo pipefail

repo=alfenn/agentic-catalog-interface
tag=heldout-bundle-taskbank5
inbound="$HOME/.capy/work/cloud-inbound"
dry=0
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) repo=$2; shift 2 ;;
    --tag) tag=$2; shift 2 ;;
    --inbound) inbound=$2; shift 2 ;;
    --dry-run) dry=1; shift ;;
    *) echo "unknown argument $1" >&2; exit 2 ;;
  esac
done

for f in taskbank-5 taskbank-5-optional-sql-facts verifier-2e23053c.tar.gz egress-proxy-2.tar.gz verifier-image-id.txt; do
  [ -e "$inbound/$f" ] || { echo "missing $inbound/$f" >&2; exit 1; }
done

work=$(mktemp -d "${TMPDIR:-/tmp}/heldout-bundle.XXXXXX")
trap 'rm -rf "$work"' EXIT
sha() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

# Project images the task Dockerfiles are FROM (referenced by content tag).
images=$(grep -rhoE '^FROM catalog-steward-ade/[^ ]+' "$inbound"/taskbank-5/harbor/*/*/environment/Dockerfile | sed 's/^FROM //' | sort -u)
: > "$work/ade-image-ids.txt"
assets=()
for tagname in $images; do
  id=$(docker image inspect --format '{{.Id}}' "$tagname")
  name="ade-$(echo "$tagname" | sed 's#catalog-steward-ade/##; s#:#-#').tar.gz"
  echo "$id $tagname $name" >> "$work/ade-image-ids.txt"
  docker save "$tagname" | gzip -n -6 > "$work/$name"
  assets+=("$work/$name")
done

# macOS bsdtar would add AppleDouble "._*" entries that GNU tar extracts as real files on the runner.
COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -C "$inbound" -czf "$work/taskbank-packages.tar.gz" taskbank-5 taskbank-5-optional-sql-facts 2>/dev/null \
  || COPYFILE_DISABLE=1 tar -C "$inbound" -czf "$work/taskbank-packages.tar.gz" taskbank-5 taskbank-5-optional-sql-facts
python3 - "$work/taskbank-packages.tar.gz" <<'PY'
import sys, tarfile
bad = [m.name for m in tarfile.open(sys.argv[1]) if "/._" in m.name or m.name.startswith("._")]
sys.exit(f"{len(bad)} AppleDouble entries, e.g. {bad[:2]}" if bad else 0)
PY
cp "$inbound/verifier-2e23053c.tar.gz" "$inbound/egress-proxy-2.tar.gz" "$inbound/verifier-image-id.txt" "$work/"
# Pinned Codex package (rust-v0.167.0, linux-arm64 musl); must equal PACKAGE_SHA256 in harbor/codex.py.
codex_name=codex-package-aarch64-unknown-linux-musl.tar.gz
gh release download rust-v0.167.0 --repo openai/codex --pattern "$codex_name" --dir "$work"
pinned=$(sed -n 's/^PACKAGE_SHA256 = "\(.*\)"/\1/p' "$(dirname "$0")/../../../src/catalog_steward/harbor/codex.py")
[ "$(sha "$work/$codex_name")" = "$pinned" ] || { echo "Codex package differs from the pinned PACKAGE_SHA256" >&2; exit 1; }
assets+=("$work/$codex_name")
assets+=("$work/taskbank-packages.tar.gz" "$work/verifier-2e23053c.tar.gz" "$work/egress-proxy-2.tar.gz"
         "$work/verifier-image-id.txt" "$work/ade-image-ids.txt")

for a in "${assets[@]}"; do
  size=$(wc -c < "$a")
  [ "$size" -lt 2147483648 ] || { echo "$a is $size bytes; GitHub's per-asset limit is 2 GiB" >&2; exit 1; }
done

{
  echo "Evaluation bundle for heldout-matrix.yml (public by decision: task packages, keys and results)."
  echo
  echo "Asset checksums (verified in CI):"
  echo
  echo '```'
  for a in "${assets[@]}"; do echo "$(sha "$a")  $(basename "$a")"; done
  echo '```'
} > "$work/notes.md"
cat "$work/notes.md"
[ "$dry" = 1 ] && exit 0

if ! gh release view "$tag" --repo "$repo" >/dev/null 2>&1; then
  gh release create "$tag" --repo "$repo" --title "$tag" --notes-file "$work/notes.md" --prerelease
fi
gh release upload "$tag" --repo "$repo" --clobber "${assets[@]}"
gh release edit "$tag" --repo "$repo" --notes-file "$work/notes.md"
