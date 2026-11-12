"""Log auditável das requisições bloqueadas, uma linha JSON por evento.

Guarda só um trecho do texto e a identificação que o LiteLLM já dá à chave (apelido ou hash),
nunca a chave nem o prompt inteiro.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

TAMANHO_TRECHO = 300


class Auditoria:
    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)

    def registrar(self, *, request_id: str, dominio: str, camada: str, categoria: str,
                  regra: str, chave: str, trecho: str) -> None:
        evento = {
            "quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "request_id": request_id,
            "dominio": dominio,
            "camada": camada,  # entrada | saida
            "categoria": categoria,
            "regra": regra,
            "chave": chave,
            "trecho": trecho[:TAMANHO_TRECHO],
        }
        with self.caminho.open("a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(evento, ensure_ascii=False) + "\n")
