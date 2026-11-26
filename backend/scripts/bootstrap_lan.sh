#!/usr/bin/env bash
# Snapshot Oracle -> LAN na manhã do evento (sem systemd, sem Docker).
# Uso: bash scripts/bootstrap_lan.sh [--dump FILE] [--skip-keys]
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$BACKEND_DIR"

DUMP_FILE="${DUMP_FILE:-checkin-snapshot.dump}"
SKIP_KEYS=0
while (($# > 0)); do
  case "$1" in
    --dump) DUMP_FILE="${2:?--dump exige um caminho}"; shift 2 ;;
    --dump=*) DUMP_FILE="${1#*=}"; shift ;;
    --skip-keys) SKIP_KEYS=1; shift ;;
    -h | --help)
      cat <<EOF
Uso: $0 [--dump FILE] [--skip-keys]

Variáveis obrigatórias de origem (Oracle):
  PROD_DB_NAME, PROD_DB_USER, PROD_DB_PASSWORD, PROD_DB_HOST, PROD_DB_PORT
Variáveis de destino (LAN, .env local):
  DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT
Chaves (cópia por USB/SCP, nunca por chat/e-mail):
  ED25519_PRIVATE_SRC, ED25519_PUBLIC_SRC
EOF
      exit 0
      ;;
    *) echo "Erro: argumento desconhecido: $1" >&2; exit 1 ;;
  esac
done

for var in PROD_DB_NAME PROD_DB_USER PROD_DB_PASSWORD PROD_DB_HOST PROD_DB_PORT; do
  [[ -n "${!var:-}" ]] || { echo "Erro: defina $var" >&2; exit 1; }
done
for var in DB_NAME DB_USER DB_HOST DB_PORT; do
  [[ -n "${!var:-}" ]] || { echo "Erro: defina $var no .env da LAN" >&2; exit 1; }
done

echo "Gerando snapshot em $DUMP_FILE ..."
PGPASSWORD="$PROD_DB_PASSWORD" pg_dump \
  -h "$PROD_DB_HOST" -p "$PROD_DB_PORT" -U "$PROD_DB_USER" \
  -d "$PROD_DB_NAME" -Fc -f "$DUMP_FILE"

echo "Restaurando no PostgreSQL local ($DB_HOST:$DB_PORT/$DB_NAME) ..."
PGPASSWORD="${DB_PASSWORD:-}" pg_restore \
  -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" \
  -d "$DB_NAME" --clean --if-exists --no-owner "$DUMP_FILE"

if [[ "$SKIP_KEYS" == 0 ]]; then
  [[ -n "${ED25519_PRIVATE_SRC:-}" && -n "${ED25519_PUBLIC_SRC:-}" ]] || {
    echo "Erro: defina ED25519_PRIVATE_SRC e ED25519_PUBLIC_SRC (ou --skip-keys)" >&2
    exit 1
  }
  mkdir -p secrets
  install -m 600 "$ED25519_PRIVATE_SRC" secrets/ed25519_private.pem
  install -m 644 "$ED25519_PUBLIC_SRC" secrets/ed25519_public.pem
  echo "Chaves Ed25519 instaladas em secrets/ (privada chmod 600)."
fi

echo "Snapshot concluído. Valide com: backend/.venv/bin/python manage.py check"
