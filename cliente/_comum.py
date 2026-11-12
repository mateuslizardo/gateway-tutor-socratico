"""Configuração compartilhada dos clientes de terminal (mesmo estilo dos exemplos do servidor).

Variáveis (ou .env na raiz do repositório):
    TUTOR_BASE_URL   padrão: http://127.0.0.1:4100/v1 (local); remoto: https://<HOST>:8444/v1
    TUTOR_API_KEY    obrigatória (chave criada por scripts/nova-chave.sh)
    TUTOR_CA_CERT    caminho do fullchain.pem do tutor (obrigatório com https autoassinado)
    TUTOR_MODEL      padrão: tutor-programacao
Requer: openai e httpx (já vêm com `uv sync`).
"""

import os
import sys
from pathlib import Path

import httpx

RAIZ = Path(__file__).resolve().parents[1]


def _carregar_env() -> None:
    arquivo = RAIZ / ".env"
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


_carregar_env()

BASE_URL = os.getenv("TUTOR_BASE_URL", "http://127.0.0.1:4100/v1")
API_KEY = os.getenv("TUTOR_API_KEY") or sys.exit("Defina TUTOR_API_KEY (chave criada por scripts/nova-chave.sh).")
CA_CERT = os.getenv("TUTOR_CA_CERT") or None
MODELO = os.getenv("TUTOR_MODEL", "tutor-programacao")
if BASE_URL.startswith("https://") and not CA_CERT:
    sys.exit("Defina TUTOR_CA_CERT com o caminho do fullchain.pem do tutor.")


def http_client(timeout: float = 600) -> httpx.Client:
    return httpx.Client(verify=CA_CERT or True, timeout=timeout)


def http_client_async(timeout: float = 600) -> httpx.AsyncClient:
    return httpx.AsyncClient(verify=CA_CERT or True, timeout=timeout)
