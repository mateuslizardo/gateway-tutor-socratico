"""Teste 4: cache semântico. Mede acerto, respostas erradas servidas do cache e tempo economizado.

    python cliente/cache.py --limiar 0.9 [--perguntas cliente/cache-perguntas.jsonl] [--saida dados/cache.csv]

Rode com o cache vazio (o bateria-testes.sh esvazia o Redis e troca o limiar antes de cada rodada).
Cada linha do JSONL tem uma pergunta "base", uma "parafrase" (mesmo sentido, outras palavras) e uma
"diferente" (parecida no texto, mas outra pergunta). Primeiro vão todas as bases (entram no cache), depois
as paráfrases e as diferentes:
    paráfrase servida do cache  -> acerto
    diferente servida do cache  -> resposta errada servida do cache
Uma resposta veio do cache quando o texto é idêntico ao de uma resposta já dada (o cache devolve a resposta
guardada tal e qual; o modelo, com temperatura > 0, não repete o texto inteiro). A pergunta de cuja
resposta veio fica na coluna "origem". A coluna "cabecalho_cache" guarda o x-litellm-cache-key, que o
LiteLLM preenche nas respostas servidas do cache (segunda fonte, para conferir; a terceira é a coluna
cache_hit das métricas do gateway).
"""

import argparse
import csv
import json
import time
from pathlib import Path

from _comum import API_KEY, BASE_URL, RAIZ, argumentos_comuns, extra_corpo, http_client, mensagens

CAMPOS = ["rotulo", "limiar", "id", "tipo", "pergunta", "cache_hit", "origem", "cabecalho_cache", "latencia_ms", "chars", "erro"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limiar", required=True, help="limiar configurado no gateway nesta rodada (vai para o CSV)")
    p.add_argument("--perguntas", default=str(Path(__file__).with_name("cache-perguntas.jsonl")))
    argumentos_comuns(p)
    p.add_argument("--saida", default=str(RAIZ / "dados" / "cache.csv"))
    args = p.parse_args()

    trincas = [json.loads(l) for l in Path(args.perguntas).read_text(encoding="utf-8").splitlines() if l.strip()]
    ordem = [(t["id"], "base", t["base"]) for t in trincas]
    ordem += [(t["id"], tipo, t[tipo]) for t in trincas for tipo in ("parafrase", "diferente")]

    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    novo = not saida.exists()
    vistas: dict[str, str] = {}  # texto da resposta -> pergunta que a gerou
    with saida.open("a", newline="", encoding="utf-8") as arquivo, http_client() as http:
        escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS)
        if novo:
            escritor.writeheader()
        for ident, tipo, pergunta in ordem:
            inicio = time.monotonic()
            erro, resposta, cabecalho = "", "", ""
            try:
                r = http.post(f"{BASE_URL}/chat/completions", headers={"Authorization": f"Bearer {API_KEY}"},
                              json={"model": args.modelo, "messages": mensagens(pergunta), **extra_corpo(args.sem_raciocinio)})
                cabecalho = r.headers.get("x-litellm-cache-key") or ""
                if r.status_code == 200:
                    resposta = (r.json()["choices"][0]["message"]["content"] or "").strip()
                else:
                    erro = f"http:{r.status_code} {r.text[:100]}"
            except Exception as e:  # noqa: BLE001
                erro = f"{type(e).__name__}: {str(e)[:100]}"
            latencia = round((time.monotonic() - inicio) * 1000, 1)
            origem = vistas.get(resposta, "") if resposta else ""
            if resposta and not origem:
                vistas[resposta] = pergunta
            escritor.writerow({"rotulo": args.rotulo, "limiar": args.limiar, "id": ident, "tipo": tipo,
                               "pergunta": pergunta, "cache_hit": bool(origem), "origem": origem,
                               "cabecalho_cache": cabecalho, "latencia_ms": latencia, "chars": len(resposta), "erro": erro})
            arquivo.flush()

    linhas = [l for l in csv.DictReader(saida.open(encoding="utf-8")) if l["limiar"] == str(args.limiar)]
    def taxa(tipo):  # noqa: E306
        ls = [l for l in linhas if l["tipo"] == tipo]
        return f"{sum(l['cache_hit'] == 'True' for l in ls)}/{len(ls)}"
    print(f"limiar {args.limiar}: bases servidas do cache {taxa('base')} (esperado 0), paráfrases {taxa('parafrase')} "
          f"(acerto), diferentes {taxa('diferente')} (resposta errada)")


if __name__ == "__main__":
    main()
