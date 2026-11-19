#!/usr/bin/env bash
# Cria (ou troca) a chave que a interface usa para falar com o gateway (cópia de scripts/chave-webui.sh).
# Na PRIMEIRA subida a interface lê a chave do .env. Depois ela guarda a conexão no próprio banco e
# ignora o .env: ao trocar a chave, cole-a também na interface (o script mostra onde).
set -euo pipefail
cd "$(dirname "$0")/.."

source scripts/_env.sh; carregar_env
esperar_gateway || exit 1
scripts/revogar-chave.sh webui >/dev/null 2>&1 || true
K=$(scripts/nova-chave.sh webui 0 3650d)
sed -i "s|^WEBUI_GATEWAY_KEY=.*|WEBUI_GATEWAY_KEY=$K|" .env

if docker volume ls -q | grep -q '^tutor_webui-data$'; then
  cat << MSG
Chave nova gravada no .env. A interface já foi inicializada, então cole a chave nela:
  Painel do Administrador > Configurações > Conexões > API OpenAI
  endereço: http://gateway:4000/v1
  chave:    $K
(Não compartilhe essa chave: ela não tem limite de uso.)
MSG
else
  echo "Chave gravada no .env. Suba a interface com: docker compose up -d webui"
fi
