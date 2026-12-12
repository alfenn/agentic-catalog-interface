#!/usr/bin/env bash
# Publish the corrected C4 bundle as a new, immutable release; never overwrite the original release.
set -euo pipefail
repo=${BUNDLE_REPO:-alfenn/agentic-catalog-interface}
tag=${BUNDLE_TAG:-heldout-bundle-taskbank5-c4fix2-8a63d19f}
source_tag=heldout-bundle-taskbank5
source_dir=${C4_PACKAGE_DIR:-"$HOME/.capy/work/b1-images/taskbank-5-verifier-fix2"}
id=sha256:8a63d19f107c503e3425e6a69afd48aa69e32270226773594e4697079d826259
image="catalog-steward-b4/verifier:sha256-${id#sha256:}"

if gh release view "$tag" --repo "$repo" >/dev/null 2>&1; then
  echo "Release $tag already exists; refusing to overwrite provenance" >&2
  exit 1
fi
test -d "$source_dir/harbor/airbnb" && test -d "$source_dir/harbor/helixops_saas"
actual=$(docker image inspect --format '{{.Id}} {{.Architecture}}' "$image")
[ "$actual" = "$id arm64" ] || { echo "Unexpected verifier image: $actual" >&2; exit 1; }
python3 - "$source_dir" "$image" <<'PY'
import json, pathlib, sys
root, image = pathlib.Path(sys.argv[1]), sys.argv[2]
mapping = json.loads((root / "verifier-mapping.json").read_text())
assert mapping["image"]["tag"] == image, "verifier mapping does not match"
tasks = sorted((root / "harbor").glob("*/*/tests/Dockerfile"))
assert len(tasks) == 104, f"expected 104 evaluation tasks, got {len(tasks)}"
for path in tasks:
    assert path.read_text().splitlines()[0] == f"FROM {image}", f"wrong verifier: {path}"
PY

work=$(mktemp -d "${TMPDIR:-/tmp}/c4-bundle.XXXXXX")
trap 'rm -rf "$work"' EXIT
sha() { shasum -a 256 "$1" | cut -d' ' -f1; }
notes=$(gh release view "$source_tag" --repo "$repo" --json body -q .body)
fetch() {
  local name=$1 want got
  want=$(printf '%s\n' "$notes" | awk -v a="$name" '$2 == a && length($1) == 64 {print $1}')
  [ "$(printf '%s\n' "$want" | grep -c .)" = 1 ] || { echo "Missing checksum: $name" >&2; exit 1; }
  gh release download "$source_tag" --repo "$repo" --pattern "$name" --dir "$work"
  got=$(sha "$work/$name")
  [ "$got" = "$want" ] || { echo "Checksum mismatch: $name" >&2; exit 1; }
}
fetch ade-image-ids.txt
while read -r _ _ name; do fetch "$name"; done < "$work/ade-image-ids.txt"
fetch egress-proxy-2.tar.gz
fetch codex-package-aarch64-unknown-linux-musl.tar.gz
pinned=$(sed -n 's/^PACKAGE_SHA256 = "\(.*\)"/\1/p' "$(dirname "$0")/../../../src/catalog_steward/harbor/codex.py")
[ "$(sha "$work/codex-package-aarch64-unknown-linux-musl.tar.gz")" = "$pinned" ]

# Stage a symlink so the archive has the expected taskbank-5 root, without copying the package.
ln -s "$source_dir" "$work/taskbank-5"
COPYFILE_DISABLE=1 tar -h -C "$work" -czf "$work/taskbank-packages.tar.gz" taskbank-5
python3 - "$work/taskbank-packages.tar.gz" <<'PY'
import sys, tarfile
with tarfile.open(sys.argv[1]) as tar:
    bad = [m.name for m in tar if "/._" in m.name or m.name.startswith("._")]
assert not bad, f"AppleDouble entries: {bad[:2]}"
PY
printf '%s arm64\n' "$id" > "$work/verifier-image-id.txt"
docker save "$image" | gzip -n -6 > "$work/verifier-8a63d19f.tar.gz"
manifest=$(tar -xzOf "$work/verifier-8a63d19f.tar.gz" index.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["manifests"][0]["digest"])')
[ "$manifest" = "$id" ] || { echo "Saved verifier manifest mismatch: $manifest" >&2; exit 1; }
assets=("$work"/*.tar.gz "$work/ade-image-ids.txt" "$work/verifier-image-id.txt")
{
  echo "Corrected C4 taskbank-5 and verifier ($id). Original assets remain in $source_tag."
  echo "Source verifier mapping: $(sha "$source_dir/verifier-mapping.json"); C4 accounting: fe/b5-c4-fix f84e037."
  echo "Public release: task packages, verifier keys, and results are approved for publication."
  echo
  echo '```'
  for asset in "${assets[@]}"; do printf '%s  %s\n' "$(sha "$asset")" "$(basename "$asset")"; done
  echo '```'
} > "$work/notes.md"
cat "$work/notes.md"
gh release create "$tag" --repo "$repo" --title "$tag" --notes-file "$work/notes.md" --prerelease "${assets[@]}"
