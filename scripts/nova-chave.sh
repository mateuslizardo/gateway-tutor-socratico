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
esperar_gateway
RESP=$(curl -sS -w '\n%{http_code}' http://127.0.0.1:${GATEWAY_LOCAL_PORT:-4100}/key/generate \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY" -H "Content-Type: application/json" -d "$BODY")
CODE=${RESP##*$'\n'}; RESP=${RESP%$'\n'*}
if [ "$CODE" != 200 ]; then
  echo "o gateway recusou a criação da chave (HTTP $CODE): $RESP" >&2
  if [[ "$RESP" == *"already exists"* ]]; then
    echo "já existe uma chave '$ALIAS' (o valor dela não pode ser lido de novo). Use outro apelido ou" >&2
    echo "revogue a antiga e crie de novo:  scripts/revogar-chave.sh $ALIAS && scripts/nova-chave.sh $*" >&2
  else
    echo "(401: LITELLM_MASTER_KEY do .env difere da do contêiner? 400/500 com 'database': o postgres está de pé?)" >&2
  fi
  exit 1
fi
printf '%s' "$RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['key'])"
