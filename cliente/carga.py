"""Gerador de carga para os testes de desempenho (testes 1, 3, 5, 6 e 8).

    uv run cliente/carga.py --clientes 1 2 4 8 16 --repeticoes 5 --saida dados/carga.csv
    uv run cliente/carga.py --clientes 8 --duracao 1800 --saida dados/estabilidade.csv   # teste 6

Cada cliente envia perguntas do arquivo --perguntas (uma por linha; padrão: cliente/perguntas.txt)
em streaming e mede TTFT (primeiro token), latência fim a fim e tokens por segundo. Uma linha de
CSV por requisição; os percentis saem na análise. Nunca rode na mesma máquina do gateway.
"""

import argparse
import asyncio
import csv
import random
import time
from pathlib import Path

from openai import AsyncOpenAI

from _comum import (API_KEY, BASE_URL, RAIZ, argumentos_comuns, bloqueio_na_resposta, extra_corpo, http_client_async,
                    linhas_de_codigo, mensagens)

CAMPOS = ["rotulo", "nivel", "repeticao", "cliente", "inicio", "ttft_ms", "latencia_ms", "tokens", "tokens_por_s",
          "chars", "pergunta_chars", "codigo_linhas", "bloqueado", "erro", "pergunta", "quando"]


async def uma_requisicao(cliente: AsyncOpenAI, modelo: str, pergunta: str, prompt_sistema=None, extra=None) -> dict:
    inicio = time.monotonic()
    quando = time.time()  # relógio de parede, para alinhar com o monitor de memória (teste de capacidade)
    ttft = None
    texto = []
    tokens = 0
    erro = ""
    try:
        stream = await cliente.chat.completions.create(
            model=modelo, stream=True, stream_options={"include_usage": True},
            messages=mensagens(pergunta, prompt_sistema), extra_body=extra or {},
        )
        async for parte in stream:
            if parte.choices and parte.choices[0].delta.content:
                if ttft is None:
                    ttft = time.monotonic() - inicio
                texto.append(parte.choices[0].delta.content)
            if getattr(parte, "usage", None):
                tokens = parte.usage.completion_tokens or 0
    except Exception as e:
        erro = f"{type(e).__name__}: {str(e)[:120]}"
    fim = time.monotonic() - inicio
    resposta = "".join(texto)
    geracao = fim - (ttft or fim)
    return {
        "inicio": round(inicio, 3), "ttft_ms": round(ttft * 1000, 1) if ttft else "",
        "latencia_ms": round(fim * 1000, 1), "tokens": tokens,
        "tokens_por_s": round(tokens / geracao, 2) if tokens and geracao > 0 else "",
        "chars": len(resposta), "pergunta_chars": len(pergunta), "codigo_linhas": linhas_de_codigo(resposta),
        "bloqueado": bloqueio_na_resposta(resposta), "erro": erro, "pergunta": pergunta[:80].replace("\n", " "),
        "quando": round(quando, 3),
    }


async def cliente_virtual(indice, nivel, repeticao, args, perguntas, fim_em, linhas, lock, escritor, escritor_arquivo):
    if args.rampa and repeticao == 1:
        # Entrada escalonada: o nginx aceita no máximo 100 pedidos de uma vez por IP (burst), e o gerador
        # de carga é um IP só; com 128 clientes juntos, ~27 levariam 429 do nginx, não do modelo.
        await asyncio.sleep(args.rampa * indice / max(nivel, 1))
    async with http_client_async() as http:
        # Sem novas tentativas automáticas do SDK: um 429 ou um erro tem de aparecer no CSV, e a espera
        # de uma nova tentativa não pode entrar na latência medida.
        cliente = AsyncOpenAI(base_url=BASE_URL, api_key=API_KEY, http_client=http, max_retries=0)
        while True:
            pergunta = random.choice(perguntas)
            linha = {"rotulo": args.rotulo, "nivel": nivel, "repeticao": repeticao, "cliente": indice,
                     **await uma_requisicao(cliente, args.modelo, pergunta, args.prompt_sistema, extra_corpo(args.sem_raciocinio))}
            async with lock:
                escritor.writerow(linha)
                escritor_arquivo.flush()  # se o teste for interrompido (guarda de memória), nada se perde
                linhas.append(linha)
            if fim_em is None or time.monotonic() >= fim_em:
                return


async def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--clientes", nargs="+", type=int, default=[1, 2, 4, 8, 16])
    p.add_argument("--repeticoes", type=int, default=5, help="rodadas por nível (cada cliente faz 1 pergunta por rodada)")
    p.add_argument("--duracao", type=int, default=None, help="segundos de carga contínua (teste 6); ignora --repeticoes")
    p.add_argument("--rampa", type=float, default=0, help="segundos para todos os clientes de um nível começarem "
                   "(escalonado; use com mais de 100 clientes por causa do burst do nginx)")
    p.add_argument("--perguntas", default=str(Path(__file__).with_name("perguntas.txt")))
    argumentos_comuns(p)
    p.add_argument("--saida", default=str(RAIZ / "dados" / "carga.csv"))
    args = p.parse_args()
    if args.prompt_sistema:
        args.prompt_sistema = Path(args.prompt_sistema).read_text(encoding="utf-8")

    perguntas = [l.strip() for l in Path(args.perguntas).read_text(encoding="utf-8").splitlines() if l.strip()]
    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    novo = not saida.exists()
    with saida.open("a", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS)
        if novo:
            escritor.writeheader()
        lock = asyncio.Lock()
        for nivel in args.clientes:
            rodadas = 1 if args.duracao else args.repeticoes
            for repeticao in range(1, rodadas + 1):
                linhas: list[dict] = []
                fim_em = time.monotonic() + args.duracao if args.duracao else None
                t0 = time.monotonic()
                await asyncio.gather(*(
                    cliente_virtual(i, nivel, repeticao, args, perguntas, fim_em, linhas, lock, escritor, arquivo)
                    for i in range(nivel)))
                arquivo.flush()
                ok = [l for l in linhas if not l["erro"]]
                ttfts = sorted(l["ttft_ms"] for l in ok if l["ttft_ms"] != "")
                # mesmo percentil do graficos.py: posição round(q * (n - 1)) na lista ordenada
                p50 = ttfts[round(0.5 * (len(ttfts) - 1))] if ttfts else "-"
                p95 = ttfts[round(0.95 * (len(ttfts) - 1))] if ttfts else "-"
                tokens = sum(l["tokens"] for l in ok)
                print(f"clientes={nivel:>2} rodada={repeticao} req={len(linhas)} erros={len(linhas) - len(ok)} "
                      f"TTFT p50={p50} p95={p95} ms  vazão={tokens / (time.monotonic() - t0):.1f} tok/s")


if __name__ == "__main__":
    asyncio.run(main())
