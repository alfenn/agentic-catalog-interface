#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
gha="$here/../ade_suite/gha"
download_dir=$1
task_dir=$2
images=${3:-false}
assets=(taskbank-packages.tar.gz)
if [ "$images" = true ]; then
  assets+=(egress-proxy-2.tar.gz verifier-image-id.txt ade-image-ids.txt)
fi
"$gha/fetch_bundle.sh" "$download_dir" "${assets[@]}"
uv run --locked --group harbor python "$here/tasks.py" unpack "$download_dir/taskbank-packages.tar.gz" "$task_dir"
rm "$download_dir/taskbank-packages.tar.gz"
if [ "${BUNDLE_TAG:-}" = heldout-bundle-taskbank5-c4fix2-8a63d19f ]; then
  uv run --locked --group harbor python "$here/tasks.py" view "$task_dir/taskbank-5" "$here/tasks" --check
fi
if [ "$images" = true ]; then
  read -r verifier_id _ < "$download_dir/verifier-image-id.txt"
  [[ "$verifier_id" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "Invalid verifier image ID" >&2; exit 1; }
  image_assets=("verifier-${verifier_id:7:8}.tar.gz")
  while read -r _ _ name; do
    [[ "$name" =~ ^ade-[a-zA-Z0-9._-]+\.tar\.gz$ ]] || { echo "Invalid project image asset" >&2; exit 1; }
    image_assets+=("$name")
  done < "$download_dir/ade-image-ids.txt"
  "$gha/fetch_bundle.sh" "$download_dir" "${image_assets[@]}"
  "$gha/load_images.sh" "$download_dir"
fi
