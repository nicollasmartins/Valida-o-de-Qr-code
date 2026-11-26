#!/usr/bin/env bash
# Emite o certificado HTTPS da LAN assinado pela CA interna (SAN IP + DNS).
# Uso: bash deploy/ca/create-host-cert.sh 'IP:192.168.0.30,DNS:lan.local'
set -euo pipefail

SAN="${1:?Uso: create-host-cert.sh 'IP:192.168.0.30,DNS:lan.local'}"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ ! -f "$DIR/ca.crt" || ! -f "$DIR/ca.key" ]]; then
  echo "Execute create-ca.sh primeiro." >&2
  exit 1
fi
if [[ -e "$DIR/lan.key" && "${FORCE:-0}" != "1" ]]; then
  echo "Certificado da LAN já existe (use FORCE=1 para substituir)." >&2
  exit 1
fi

CN="${SAN%%,*}"
CN="${CN#IP:}"
CN="${CN#DNS:}"

TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
cat >"$TMP" <<EOF
[req]
distinguished_name = dn
prompt = no
[dn]
CN = $CN
[v3_req]
subjectAltName = $SAN
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
EOF

openssl req -new -newkey rsa:3072 -nodes \
  -keyout "$DIR/lan.key" -out "$DIR/lan.csr" -config "$TMP"
openssl x509 -req -in "$DIR/lan.csr" \
  -CA "$DIR/ca.crt" -CAkey "$DIR/ca.key" -CAcreateserial \
  -out "$DIR/lan.crt" -days 365 -sha256 -extfile "$TMP" -extensions v3_req

chmod 600 "$DIR/lan.key"
chmod 644 "$DIR/lan.crt" "$DIR/lan.csr"
echo "Certificado emitido: $DIR/lan.crt / $DIR/lan.key"
echo "Copie para /etc/caddy/lan/ no notebook antes de subir o Caddy."
