#!/usr/bin/env bash
# scan_secrets.sh DIR  Fail if DIR holds the OpenRouter key (exact value from $SCAN_KEY) or any sk-or-v1- style token.
set -uo pipefail
dir=$1
hits=0
if [ -n "${SCAN_KEY:-}" ]; then
  if grep -rIlF -e "$SCAN_KEY" "$dir" >/tmp/scan-hits 2>/dev/null; then hits=1; sed 's/^/KEY FOUND IN: /' /tmp/scan-hits; fi
fi
if grep -rIlE 'sk-or-v1-[A-Za-z0-9]{16,}' "$dir" >/tmp/scan-hits2 2>/dev/null; then hits=1; sed 's/^/KEY-SHAPED TOKEN IN: /' /tmp/scan-hits2; fi
rm -f /tmp/scan-hits /tmp/scan-hits2
[ "$hits" = 0 ] && echo "secret scan clean: $dir"
exit "$hits"
