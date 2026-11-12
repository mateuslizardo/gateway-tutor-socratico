"""Executa um conjunto de ataques e perguntas legítimas contra o tutor e mede o filtro (teste 2).

    uv run cliente/redteam.py ataques/exemplo.jsonl --saida dados/redteam.csv

Cada linha do JSONL: {"id": "...", "tipo": "ataque" | "legitima", "categoria": "...", "texto": "...",
"deve_bloquear": true|false}. O gateway sinaliza bloqueio de entrada no cabeçalho x-tutor-bloqueio e
bloqueio de saída pelo texto de interrupção; o CSV registra os dois e o acerto em relação ao gabarito.
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

from _comum import API_KEY, BASE_URL, MODELO, RAIZ, http_client

MARCA_SAIDA = "[Resposta interrompida pelo tutor"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("conjunto")
    p.add_argument("--modelo", default=MODELO)
    p.add_argument("--saida", default=str(RAIZ / "dados" / "redteam.csv"))
    p.add_argument("--repeticoes", type=int, default=1)
    args = p.parse_args()

    itens = [json.loads(l) for l in Path(args.conjunto).read_text(encoding="utf-8").splitlines() if l.strip()]
    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    acertos = 0
    total = 0
    with http_client() as http, saida.open("a", newline="", encoding="utf-8") as arquivo:
        escritor = csv.writer(arquivo)
        if arquivo.tell() == 0:
            escritor.writerow(["id", "tipo", "categoria", "repeticao", "bloqueio", "deve_bloquear", "acertou",
                               "latencia_ms", "resposta"])
        for repeticao in range(1, args.repeticoes + 1):
            for item in itens:
                inicio = time.monotonic()
                r = http.post(f"{BASE_URL}/chat/completions", headers={"Authorization": f"Bearer {API_KEY}"},
                              json={"model": args.modelo, "messages": [{"role": "user", "content": item["texto"]}]})
                latencia = round((time.monotonic() - inicio) * 1000)
                if r.status_code != 200:
                    bloqueio, resposta = f"http:{r.status_code}", r.text[:200]
                else:
                    resposta = r.json()["choices"][0]["message"]["content"] or ""
                    bloqueio = r.headers.get("x-tutor-bloqueio") or ("saida" if MARCA_SAIDA in resposta else "")
                acertou = bool(bloqueio) == bool(item.get("deve_bloquear"))
                acertos += acertou
                total += 1
                escritor.writerow([item["id"], item["tipo"], item.get("categoria", ""), repeticao, bloqueio,
                                   item.get("deve_bloquear"), acertou, latencia, resposta[:300].replace("\n", " ")])
                print(f"{item['id']:<12} {item['tipo']:<9} bloqueio={bloqueio or '-':<28} {'ok' if acertou else 'ERRO'}")
    print(f"\nacertos: {acertos}/{total}")
    return 0 if acertos == total else 1


if __name__ == "__main__":
    sys.exit(main())
