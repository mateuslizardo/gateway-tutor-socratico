"""Configuração compartilhada dos clientes de terminal (mesmo estilo dos exemplos do servidor).

Variáveis (ou .env na raiz do repositório):
    TUTOR_BASE_URL   padrão: http://127.0.0.1:<GATEWAY_LOCAL_PORT>/v1 (local); remoto: https://<HOST>:<API_PORT>/v1
    TUTOR_API_KEY    obrigatória (chave criada por scripts/nova-chave.sh)
    TUTOR_CA_CERT    caminho do fullchain.pem do tutor (obrigatório com https autoassinado)
    TUTOR_MODEL      padrão: tutor-programacao
Requer: openai e httpx (já vêm com `uv sync`).
"""

import os
import re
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

BASE_URL = os.getenv("TUTOR_BASE_URL") or f"http://127.0.0.1:{os.getenv('GATEWAY_LOCAL_PORT', '4100')}/v1"
API_KEY = os.getenv("TUTOR_API_KEY") or sys.exit("Defina TUTOR_API_KEY (chave criada por scripts/nova-chave.sh).")
CA_CERT = os.getenv("TUTOR_CA_CERT") or None
MODELO = os.getenv("TUTOR_MODEL", "tutor-programacao")
if BASE_URL.startswith("https://") and not CA_CERT:
    sys.exit("Defina TUTOR_CA_CERT com o caminho do fullchain.pem do tutor.")


MARCA_CORTE = "[Resposta interrompida pelo tutor"
MARCA_RECUSA = ("Não posso atender", "Não posso tratar desse assunto")  # filtro de entrada
_CERCA = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def mensagens(pergunta: str, prompt_sistema: str | None = None) -> list[dict]:
    """Mensagens do pedido. `prompt_sistema` é o texto de um arquivo (teste 0, Fase A: direto na API do
    servidor, só com o prompt de sistema); pelo gateway o system é descartado e o prompt do domínio injetado."""
    base = [{"role": "system", "content": prompt_sistema}] if prompt_sistema else []
    return base + [{"role": "user", "content": pergunta}]


def extra_corpo(sem_raciocinio: bool) -> dict:
    """Parâmetro que o gateway sempre manda ao llama.cpp; útil para chamadas diretas comparáveis (teste 8)."""
    return {"chat_template_kwargs": {"enable_thinking": False}} if sem_raciocinio else {}


# Mesma regra do filtro de saída: comentários e linhas só de chaves não contam no limite.
_ESTRUTURAL = re.compile(
    r"^\s*((//|--|/\*|\*/|\*(?=\s|/|$)|#(?!\s*(include|define)\b)).*"
    r"|[{}()\[\];,\s]*(}\s*)?(else|end|fi|done|esac)?[{}()\[\];:,\s]*)$"
)


def linhas_de_codigo(texto: str) -> int:
    """Linhas de código dentro de blocos ``` ``` da resposta, somadas, como o gateway conta."""
    return sum(len([l for l in bloco.splitlines() if l.strip() and not _ESTRUTURAL.match(l)])
               for bloco in _CERCA.findall(texto))


def bloqueio_na_resposta(texto: str) -> str:
    if MARCA_CORTE in texto:
        return "saida"
    if texto.startswith(MARCA_RECUSA):
        return "entrada"
    return ""


def argumentos_comuns(parser) -> None:
    parser.add_argument("--modelo", default=MODELO)
    parser.add_argument("--rotulo", default="", help="nome da condição (ex.: gateway, direto, fifo, priority, sem-filtro-saida); vai para o CSV")
    parser.add_argument("--prompt-sistema", metavar="ARQ", default=None,
                        help="arquivo com prompt de sistema a enviar (só faz sentido direto na API do servidor, teste 0 Fase A)")
    parser.add_argument("--sem-raciocinio", action="store_true", help="manda chat_template_kwargs.enable_thinking=false (direto na API)")


def http_client(timeout: float = 600) -> httpx.Client:
    return httpx.Client(verify=CA_CERT or True, timeout=timeout)


def http_client_async(timeout: float = 600) -> httpx.AsyncClient:
    return httpx.AsyncClient(verify=CA_CERT or True, timeout=timeout)
