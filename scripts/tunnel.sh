#!/usr/bin/env bash
# Public tunnel from Mazed (cloud) to P1's local FastAPI. No Cloudflare account.
# Contract port: uvicorn backend.main:app --port 8765
# Needs outbound UDP and TCP port 7844. If QUIC fails, rerun with PROTOCOL=http2.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8765}"
NOTES="$ROOT/coord/notes.md"

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared is not installed. Install it with: brew install cloudflared" >&2
  exit 1
fi

echo "Opening a quick tunnel to http://127.0.0.1:${PORT}"
echo "Start P1's API first: uvicorn backend.main:app --port ${PORT}"
echo "Leave this window open. Ctrl-C closes the tunnel."

cmd=(cloudflared tunnel --no-autoupdate)
if [[ -n "${PROTOCOL:-}" ]]; then
  cmd+=(--protocol "$PROTOCOL")
  echo "Using protocol ${PROTOCOL}"
fi
cmd+=(--url "http://127.0.0.1:${PORT}")

wrote=0
"${cmd[@]}" 2>&1 | while IFS= read -r line; do
  printf '%s\n' "$line"
  if [[ "$wrote" -eq 0 ]]; then
    url="$(printf '%s\n' "$line" | grep -Eo 'https://[-a-zA-Z0-9]+\.trycloudflare\.com' | head -1 || true)"
    if [[ -n "$url" ]]; then
      echo ""
      echo "PUBLIC URL: $url"
      NOTES="$NOTES" URL="$url" python3 -c '
import os
from pathlib import Path
path = Path(os.environ["NOTES"])
url = os.environ["URL"]
text = path.read_text()
start = "<!-- tunnel-url:start -->"
end = "<!-- tunnel-url:end -->"
block = start + "\n" + url + "\n" + end
if start in text and end in text:
    pre, rest = text.split(start, 1)
    _, post = rest.split(end, 1)
    path.write_text(pre + block + post)
else:
    path.write_text(text.rstrip() + "\n\n## Tunnel URL\n\n" + block + "\n")
print("Wrote", url, "to", path)
' || echo "Could not write coord/notes.md" >&2
      wrote=1
    fi
  fi
done
