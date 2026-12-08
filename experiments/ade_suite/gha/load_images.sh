#!/usr/bin/env bash
# load_images.sh DIR  docker load the verifier, egress proxy and project images from DIR and check their IDs.
# An image ID is accepted if it equals the laptop's recorded ID (containerd store: manifest digest) or the image
# config digest in the tarball's manifest.json (classic Docker Engine store). Tarballs are deleted after loading.
set -euo pipefail
dir=$1

check() { # tarball tag recorded_id
  local tar=$1 tag=$2 recorded=$3 config actual arch
  config=$(tar -xzOf "$tar" manifest.json | jq -r '.[0].Config | sub("blobs/sha256/"; "sha256:")')
  docker load -i "$tar" >/dev/null
  actual=$(docker image inspect --format '{{.Id}}' "$tag")
  arch=$(docker image inspect --format '{{.Architecture}}' "$tag")
  if [ "$actual" != "$recorded" ] && [ "$actual" != "$config" ]; then
    echo "image ID mismatch for $tag: $actual (recorded $recorded, config $config)" >&2; exit 1
  fi
  [ "$arch" = arm64 ] || { echo "$tag is $arch, not arm64" >&2; exit 1; }
  echo "loaded $tag $actual"
  rm -f "$tar"
}

read -r vid _ < "$dir/verifier-image-id.txt"
[[ "$vid" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "invalid verifier image ID" >&2; exit 1; }
verifier="$dir/verifier-${vid:7:8}.tar.gz"
manifest=$(tar -xzOf "$verifier" index.json | jq -r '.manifests[0].digest')
[ "$manifest" = "$vid" ] || { echo "verifier manifest mismatch: $manifest != $vid" >&2; exit 1; }
check "$verifier" "catalog-steward-b4/verifier:sha256-${vid#sha256:}" "$vid"
egress=$(tar -xzOf "$dir/egress-proxy-2.tar.gz" index.json | jq -r '.manifests[0].digest')
check "$dir/egress-proxy-2.tar.gz" catalog-steward-b5/egress-proxy:2 "$egress"
while read -r id tag name; do
  check "$dir/$name" "$tag" "$id"
done < "$dir/ade-image-ids.txt"
docker image ls --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep catalog-steward
