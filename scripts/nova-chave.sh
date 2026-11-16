#!/usr/bin/env bash
# Cria uma chave de API do tutor para um aluno (cópia de scripts/nova-chave.sh do servidor).
# Roda na máquina onde o tutor está (usa 127.0.0.1:GATEWAY_LOCAL_PORT do .env).
# Uso: scripts/nova-chave.sh <apelido> [rpm] [validade]
#   ex.: scripts/nova-chave.sh aluno-fulano 30 90d      scripts/nova-chave.sh carga 0 7d  (rpm 0 = sem limite)
set -euo pipefail
ALIAS=${1:?informe um apelido, ex.: aluno-fulano}
RPM=${2:-30}
DUR=${3:-90d}
cd "$(dirname "$0")/.."
source scripts/_env.sh; carregar_env
BODY=$(printf '{"key_alias":"%s","duration":"%s"%s}' \
  "$ALIAS" "$DUR" "$([ "$RPM" != 0 ] && echo ",\"rpm_limit\":$RPM")")
curl -fsS http://127.0.0.1:${GATEWAY_LOCAL_PORT:-4100}/key/generate \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY" -H "Content-Type: application/json" \
  -d "$BODY" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['key'])"
