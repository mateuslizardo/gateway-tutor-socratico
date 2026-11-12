#!/usr/bin/env bash
# Certificado autoassinado para o nome ou IP desta máquina (cópia do script do servidor do laboratório).
# Navegadores mostram um aviso; clientes da API precisam confiar em nginx/certs/fullchain.pem.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/_env.sh; carregar_env
CN=${SERVER_NAME:?defina SERVER_NAME no .env}
if [[ $CN =~ ^[0-9.]+$ ]]; then SAN="IP:$CN"; else SAN="DNS:$CN"; fi
mkdir -p nginx/certs
openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \
  -keyout nginx/certs/privkey.pem -out nginx/certs/fullchain.pem \
  -subj "/CN=$CN/O=Tutor" -addext "subjectAltName=$SAN,IP:127.0.0.1"
chmod 600 nginx/certs/privkey.pem
echo "Certificado gerado para $SAN (válido por 825 dias)."
