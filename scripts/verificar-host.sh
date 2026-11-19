#!/usr/bin/env bash
# Verificações antes de subir o tutor (adaptado de scripts/verificar-host.sh do servidor do laboratório).
# Em especial, confere se as portas do .env estão livres: numa máquina com outros serviços (ou com o
# servidor do laboratório), WEB_PORT, API_PORT ou GATEWAY_LOCAL_PORT podem já estar em uso, e aí o
# docker compose falha com "address already in use". Troque a porta no .env e rode de novo.
ok()   { printf "  \e[32m[ok]\e[0m %s\n" "$*"; }
warn() { printf "  \e[33m[!!]\e[0m %s\n" "$*"; }
fail() { printf "  \e[31m[xx]\e[0m %s\n" "$*"; FAILED=1; }
FAILED=0
cd "$(dirname "$0")/.."
source scripts/_env.sh

echo "== Docker"
docker info >/dev/null 2>&1 && ok "daemon Docker acessível" || fail "não consegui falar com o Docker (usuário no grupo docker? sudo usermod -aG docker $USER)"
docker compose version >/dev/null 2>&1 && ok "docker compose disponível" || fail "falta o plugin docker-compose-plugin"

echo "== Arquivos"
[ -f .env ] && ok ".env existe" || fail "falta .env (cp .env.example .env; scripts/gerar-segredos.sh)"
[ -f .env ] && carregar_env
if [ -f .env ]; then
  for V in LITELLM_MASTER_KEY LITELLM_SALT_KEY POSTGRES_PASSWORD WEBUI_SECRET_KEY REDIS_PASSWORD; do
    VAL=${!V:-}
    [ ${#VAL} -lt 20 ] && fail "segredo $V vazio ou curto (rode scripts/gerar-segredos.sh)"
  done
  [ -n "${WEBUI_GATEWAY_KEY:-}" ] && ok "WEBUI_GATEWAY_KEY definida" || warn "WEBUI_GATEWAY_KEY vazia: rode scripts/chave-webui.sh depois de subir o gateway"
  [ -n "${LLM_API_KEY:-}" ] && [[ "${LLM_API_KEY}" != sk-chave-sem-limite* ]] && ok "LLM_API_KEY definida" || fail "LLM_API_KEY do servidor do laboratório não definida"
  [[ "${LLM_BASE_URL:-}" == http* ]] && [[ "${LLM_BASE_URL}" != *IP_DO_SERVIDOR* ]] && ok "LLM_BASE_URL=$LLM_BASE_URL" || fail "LLM_BASE_URL não definida"
  if [ -n "${LLM_CA_CERT:-}" ]; then
    # o contêiner monta ./nginx/certs em /certs
    LOCAL_CA="nginx/certs/${LLM_CA_CERT#/certs/}"
    if [[ "$LLM_CA_CERT" != /certs/* ]]; then
      fail "LLM_CA_CERT=$LLM_CA_CERT deve ficar em /certs/ (é ./nginx/certs dentro do contêiner)"
    elif [ -f "$LOCAL_CA" ]; then
      ok "certificado do laboratório presente ($LOCAL_CA)"
    else
      fail "LLM_CA_CERT aponta para $LOCAL_CA, que não existe: o gateway cai na partida. Copie o arquivo ou comente LLM_CA_CERT"
    fi
  elif [[ "${LLM_BASE_URL:-}" == https://* ]]; then
    warn "LLM_BASE_URL é https sem LLM_CA_CERT: funciona só se o certificado do laboratório for público"
  fi
fi
[ -f nginx/certs/fullchain.pem ] && [ -f nginx/certs/privkey.pem ] && ok "certificado do tutor presente" || warn "sem certificado em nginx/certs (rode scripts/gerar-certificado.sh; o nginx não sobe sem ele)"
if [ -f .env ]; then
  [[ "${SERVER_NAME:-}" == IP_OU_NOME_DESTA_MAQUINA || -z "${SERVER_NAME:-}" ]] && fail "SERVER_NAME no .env ainda é o valor de exemplo"
  if [ -f nginx/certs/fullchain.pem ] && [ -n "${SERVER_NAME:-}" ] && \
     ! openssl x509 -in nginx/certs/fullchain.pem -noout -ext subjectAltName 2>/dev/null | grep -qF "$SERVER_NAME"; then
    fail "o certificado do tutor não vale para SERVER_NAME=$SERVER_NAME (rode scripts/gerar-certificado.sh e docker compose restart nginx)"
  fi
fi

echo "== Banco"
if docker volume inspect tutor_pg-data >/dev/null 2>&1; then
  warn "o volume tutor_pg-data já existe: o Postgres guardou a senha da PRIMEIRA subida e ignora mudanças em POSTGRES_PASSWORD."
  warn "se o gateway der 'password authentication failed for user \"litellm\"', veja \"Problemas comuns\" no README"
else
  ok "banco novo: será criado com o POSTGRES_PASSWORD do .env"
fi

echo "== Portas"
for PAR in "WEB_PORT:${WEB_PORT:-8445}" "API_PORT:${API_PORT:-8444}" "GATEWAY_LOCAL_PORT:${GATEWAY_LOCAL_PORT:-4100}"; do
  NOME=${PAR%%:*}; PORTA=${PAR##*:}
  USO=$(ss -ltnpH "( sport = :$PORTA )" 2>/dev/null | head -1)
  if [ -n "$USO" ]; then
    PROC=$(echo "$USO" | grep -o 'users:(("[^"]*"' | head -1 | cut -d'"' -f2)
    fail "porta $PORTA ($NOME) já em uso${PROC:+ por $PROC}; troque $NOME no .env"
  else
    ok "porta $PORTA ($NOME) livre"
  fi
done

echo
[ $FAILED -eq 0 ] && echo "Pronto para: docker compose up -d --build" || echo "Resolva os itens [xx] antes de continuar."
exit $FAILED
