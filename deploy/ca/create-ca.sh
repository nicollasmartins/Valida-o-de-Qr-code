#!/usr/bin/env bash
# Cria a CA interna do fallback LAN. Nunca versionar ca.key (chmod 600).
# Uso: bash deploy/ca/create-ca.sh [--force]
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FORCE="${FORCE:-0}"
if [[ "${1:-}" == "--force" ]]; then FORCE=1; fi

if [[ -e "$DIR/ca.key" && "$FORCE" != "1" ]]; then
  echo "CA já existe em $DIR/ca.key (use --force para substituir)." >&2
  exit 1
fi

openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 365 \
  -keyout "$DIR/ca.key" -out "$DIR/ca.crt" \
  -subj "/CN=MRP2026 LAN CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign"

chmod 600 "$DIR/ca.key"
chmod 644 "$DIR/ca.crt"
echo "CA criada: $DIR/ca.crt (distribua aos celulares); ca.key permanece no servidor."
