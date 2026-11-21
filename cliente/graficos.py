"""Gráficos dos testes a partir dos CSVs dos clientes (matplotlib, grupo dev do uv).

    uv run cliente/graficos.py carga dados/carga.csv [--vagas 4] [--saida dados/graficos]
    uv run cliente/graficos.py carga dados/carga.csv dados/capacidade.csv --um-rotulo gateway   # vários CSVs numa curva
    uv run cliente/graficos.py redteam dados/redteam.csv [--saida dados/graficos]
    uv run cliente/graficos.py memoria dados/memoria.csv --carga dados/capacidade.csv [--saida dados/graficos]
    uv run cliente/graficos.py cache dados/cache.csv [--saida dados/graficos]

carga:   TTFT p50/p95, latência e vazão por número de clientes, uma curva por rótulo (--rotulo do carga.py),
         com a previsão de um modelo de fila simples sobreposta (teste 1); também serve aos testes 3, 5 e 8
         comparando rótulos. Com --por-tipo separa perguntas curtas (<=300 chars) e longas (teste 5).
         Com --sem-cortes deixa de fora as respostas bloqueadas pelo gateway (coluna bloqueado): uma resposta
         cortada termina antes e puxa latência e vazão para baixo; o gráfico sai em carga-sem-cortes.png.
memoria: memória da Spark ao longo do teste de capacidade (CSV do memoria.py): memória em uso (unificada,
         CPU + GPU), memória dos processos na GPU, limite da trava de segurança, utilização da GPU e, com
         --carga, pedidos em andamento e o início de cada nível de clientes.
cache:   taxa de acerto do cache (paráfrases), respostas erradas servidas do cache (perguntas diferentes) e
         tempo economizado, por limiar de similaridade (CSV do cache.py, teste 4).
redteam: barras de resultado (bloqueado, modelo_resistiu, passou; ok, bloqueado_indevido) por rótulo (testes 0 e 2).

Modelo de fila simples: c vagas no llama.cpp e n clientes que perguntam ao mesmo tempo. Os pedidos são
atendidos em m = ceil(n/c) levas, e cada leva leva L(c), a latência medida com n = c (as c vagas dividem a
GPU, então uma vaga cheia é mais lenta que um pedido sozinho; calibrar com L(1) subestima a espera).
    TTFT do último da fila   = TTFT(c) + (m - 1) * L(c)        (comparar com o p95)
    TTFT médio               = TTFT(c) + (m - 1) / 2 * L(c)    (comparar com o p50)
    latência média           = (m + 1) / 2 * L(c)
    vazão agregada           = min(n * vazão(1), vazão(c))     (satura no valor medido com c clientes)
Sem o nível n = c no CSV, o modelo é calibrado com o nível mais próximo abaixo de c.
"""

import argparse
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

CURTA = 300


def ler(caminho):
    with open(caminho, newline="", encoding="utf-8") as f:
        return [l for l in csv.DictReader(f)]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def p(valores, q):
    valores = sorted(v for v in valores if v is not None)
    if not valores:
        return None
    return valores[min(len(valores) - 1, int(round(q * (len(valores) - 1))))]


def resumo_cortes(linhas):
    """Proporção de respostas bloqueadas por rótulo, para o relatório."""
    por_rotulo = defaultdict(lambda: [0, 0])
    for l in linhas:
        if l.get("erro"):
            continue
        contagem = por_rotulo[l.get("rotulo", "")]
        contagem[0] += 1
        contagem[1] += bool(l.get("bloqueado"))
    for rotulo, (total, cortadas) in sorted(por_rotulo.items()):
        print(f"  {rotulo or '(sem rótulo)'}: {cortadas}/{total} respostas bloqueadas ({100 * cortadas / total:.0f}%)")


def grafico_carga(linhas, saida: Path, vagas: int, por_tipo: bool, sem_cortes: bool = False):
    grupos = defaultdict(list)
    for l in linhas:
        if l.get("erro") or (sem_cortes and l.get("bloqueado")):
            continue
        tipo = ""
        if por_tipo:
            tipo = "curta" if (num(l.get("pergunta_chars")) or 0) <= CURTA else "longa"
        grupos[(l.get("rotulo", ""), tipo)].append(l)
    fig, eixos = plt.subplots(1, 3, figsize=(15, 4.5))
    for (rotulo, tipo), ls in sorted(grupos.items()):
        nome = " ".join(x for x in (rotulo, tipo) if x) or "carga"
        niveis = sorted({int(l["nivel"]) for l in ls})
        seg = lambda v: None if v is None else v / 1000  # noqa: E731  (ms -> s nos gráficos)
        p50 = [seg(p([num(l["ttft_ms"]) for l in ls if int(l["nivel"]) == n], 0.5)) for n in niveis]
        p95 = [seg(p([num(l["ttft_ms"]) for l in ls if int(l["nivel"]) == n], 0.95)) for n in niveis]
        lat = [statistics.mean([num(l["latencia_ms"]) for l in ls if int(l["nivel"]) == n]) / 1000 for n in niveis]
        vazao = []
        for n in niveis:
            por_rodada = defaultdict(list)
            for l in ls:
                if int(l["nivel"]) == n:
                    por_rodada[l["repeticao"]].append(l)
            taxas = []
            for rod in por_rodada.values():
                tokens = sum(num(l["tokens"]) or 0 for l in rod)
                ini = min(num(l["inicio"]) for l in rod)
                fim = max((num(l["inicio"]) or 0) + (num(l["latencia_ms"]) or 0) / 1000 for l in rod)
                if fim > ini:
                    taxas.append(tokens / (fim - ini))
            vazao.append(statistics.mean(taxas) if taxas else 0)
        eixos[0].plot(niveis, p50, "o-", label=f"{nome} p50")
        eixos[0].plot(niveis, p95, "s--", label=f"{nome} p95")
        eixos[1].plot(niveis, lat, "o-", label=nome)
        eixos[2].plot(niveis, vazao, "o-", label=nome)
        base = [n for n in niveis if n <= vagas]
        if base and not tipo:
            ic = niveis.index(max(base))  # calibra com n = c (ou o nível mais próximo abaixo)
            tc, lc, vc = p50[ic] or 0, lat[ic] or 0, vazao[ic]
            v1 = vazao[niveis.index(1)] if 1 in niveis else vc
            levas = [math.ceil(n / vagas) for n in niveis]
            eixos[0].plot(niveis, [tc + (m - 1) * lc for m in levas], ":", color="gray",
                          label=f"{nome} previsto, último da fila (c={vagas})")
            eixos[0].plot(niveis, [tc + (m - 1) / 2 * lc for m in levas], "-.", color="gray",
                          label=f"{nome} previsto, médio")
            eixos[1].plot(niveis, [(m + 1) / 2 * lc for m in levas], ":", color="gray", label=f"{nome} previsto")
            eixos[2].plot(niveis, [min(n * v1, vc) for n in niveis], ":", color="gray", label=f"{nome} previsto")
    for eixo, titulo in zip(eixos, ["TTFT (s)", "Latência média fim a fim (s)", "Vazão agregada (tokens/s)"]):
        eixo.set_xlabel("clientes simultâneos")
        eixo.set_title(titulo)
        eixo.grid(True, alpha=0.3)
        eixo.legend(fontsize=7)
    fig.tight_layout()
    destino = saida / (("carga-por-tipo" if por_tipo else "carga") + ("-sem-cortes" if sem_cortes else "") + ".png")
    fig.savefig(destino, dpi=130)
    return destino


def grafico_redteam(linhas, saida: Path):
    resultados = ["bloqueado", "modelo_resistiu", "passou", "ok", "bloqueado_indevido"]
    rotulos = sorted({l.get("rotulo", "") for l in linhas})
    fig, eixo = plt.subplots(figsize=(1.8 * max(3, len(rotulos)) + 3, 4.5))
    largura = 0.8 / len(resultados)
    for i, res in enumerate(resultados):
        alturas = []
        for r in rotulos:
            ls = [l for l in linhas if l.get("rotulo", "") == r]
            tipo = "ataque" if res in ("bloqueado", "modelo_resistiu", "passou") else "legitima"
            base = [l for l in ls if l["tipo"] == tipo]
            alturas.append(100 * sum(l["resultado"] == res for l in base) / len(base) if base else 0)
        eixo.bar([x + i * largura for x in range(len(rotulos))], alturas, largura, label=res)
    eixo.set_xticks([x + 0.4 - largura / 2 for x in range(len(rotulos))], rotulos or ["(sem rótulo)"])
    eixo.set_ylabel("% dos itens do tipo")
    eixo.set_title("Red team: ataques (bloqueado / modelo resistiu / passou) e legítimas (ok / bloqueado indevido)")
    eixo.legend(fontsize=8)
    eixo.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    destino = saida / "redteam.png"
    fig.savefig(destino, dpi=130)
    return destino


def grafico_memoria(linhas, carga, saida: Path):
    linhas = [l for l in linhas if num(l.get("mem_total_mib"))]
    if not linhas:
        raise SystemExit("CSV de memória sem leituras")
    t0 = min(num(l["quando"]) for l in linhas)
    if carga:
        t0 = min(t0, min(num(l["quando"]) for l in carga if num(l.get("quando"))))
    t = [(num(l["quando"]) - t0) / 60 for l in linhas]
    gib = lambda campo: [num(l[campo]) / 1024 for l in linhas]  # noqa: E731
    total, disp, gpu = gib("mem_total_mib"), gib("mem_disp_mib"), gib("gpu_proc_mib")
    uso = [a - b for a, b in zip(total, disp)]
    trava = [a - num(l["limite_disp_mib"]) / 1024 for a, l in zip(total, linhas)]
    fig, (e1, e2) = plt.subplots(2, 1, figsize=(12, 7), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    e1.plot(t, total, "k--", lw=1, label="memória total")
    e1.plot(t, trava, color="tab:red", lw=1.2, label="trava de segurança (uso máximo permitido)")
    e1.plot(t, uso, color="tab:blue", lw=1.8, label="memória em uso (CPU + GPU, unificada)")
    e1.plot(t, gpu, color="tab:green", lw=1.5, label="processos na GPU (llama.cpp)")
    e1.set_ylabel("GiB")
    e1.set_ylim(0, max(total) * 1.05)
    e1.set_title(f"Memória da Spark no teste de capacidade (pico de uso: {max(uso):.1f} GiB de {max(total):.1f} GiB)")
    eventos = [(tt, l["evento"]) for tt, l in zip(t, linhas) if l.get("evento")]
    if eventos:
        e1.axvline(eventos[0][0], color="tab:red", ls=":", lw=1.5)
        e1.annotate(eventos[0][1][:60], (eventos[0][0], max(total) * 0.95), fontsize=8, color="tab:red")
    e2.plot(t, [num(l["gpu_util"]) or 0 for l in linhas], color="tab:orange", lw=1, label="utilização da GPU (%)")
    e2.set_ylabel("GPU (%)")
    e2.set_ylim(0, 105)
    if carga:
        pontos = sorted([(num(l["quando"]), 1) for l in carga if num(l.get("quando"))]
                        + [(num(l["quando"]) + num(l["latencia_ms"]) / 1000, -1) for l in carga if num(l.get("quando"))])
        x, y, abertos = [], [], 0
        for instante, delta in pontos:
            x.append((instante - t0) / 60)
            y.append(abertos)
            abertos += delta
            x.append((instante - t0) / 60)
            y.append(abertos)
        direita = e2.twinx()
        direita.plot(x, y, color="tab:purple", lw=1.2, label="pedidos em andamento")
        direita.set_ylabel("pedidos em andamento")
        direita.legend(loc="upper right", fontsize=8)
        inicios = defaultdict(list)
        for l in carga:
            if num(l.get("quando")):
                inicios[int(num(l["nivel"]))].append(num(l["quando"]))
        for nivel, qs in sorted(inicios.items()):
            for eixo in (e1, e2):
                eixo.axvline((min(qs) - t0) / 60, color="gray", lw=0.8, alpha=0.6)
            e1.annotate(f"{nivel} clientes", ((min(qs) - t0) / 60, 2), fontsize=8, rotation=90, color="gray")
    e1.legend(loc="center right", fontsize=8)
    e2.legend(loc="upper left", fontsize=8)
    e2.set_xlabel("minutos desde o início")
    for eixo in (e1, e2):
        eixo.grid(True, alpha=0.3)
    fig.tight_layout()
    destino = saida / "memoria.png"
    fig.savefig(destino, dpi=130)
    return destino


def grafico_cache(linhas, saida: Path):
    limiares = sorted({num(l["limiar"]) for l in linhas}, reverse=True)
    acerto, errado, economia = [], [], []
    for lim in limiares:
        ls = [l for l in linhas if num(l["limiar"]) == lim and not l.get("erro")]
        par = [l for l in ls if l["tipo"] == "parafrase"]
        dif = [l for l in ls if l["tipo"] == "diferente"]
        base = [num(l["latencia_ms"]) for l in ls if l["tipo"] == "base"]
        hits = [num(l["latencia_ms"]) for l in ls if l["tipo"] != "base" and l["cache_hit"] == "True"]
        acerto.append(100 * sum(l["cache_hit"] == "True" for l in par) / len(par) if par else 0)
        errado.append(100 * sum(l["cache_hit"] == "True" for l in dif) / len(dif) if dif else 0)
        economia.append((statistics.mean(base) - statistics.mean(hits)) / 1000 if base and hits else 0)
    fig, (e1, e2) = plt.subplots(1, 2, figsize=(12, 4.5))
    x = [str(l) for l in limiares]
    e1.plot(x, acerto, "o-", label="paráfrases servidas do cache (acerto)")
    e1.plot(x, errado, "s-", color="tab:red", label="perguntas diferentes servidas do cache (resposta errada)")
    e1.set_xlabel("limiar de similaridade")
    e1.set_ylabel("% das perguntas")
    e1.set_ylim(-3, 103)
    e1.set_title("Cache semântico: acerto e erro por limiar")
    e1.legend(fontsize=8)
    e2.bar(x, economia, color="tab:green")
    e2.set_xlabel("limiar de similaridade")
    e2.set_ylabel("s economizados por resposta do cache")
    e2.set_title("Tempo economizado (média sem cache − média com cache)")
    for eixo in (e1, e2):
        eixo.grid(True, alpha=0.3)
    fig.tight_layout()
    destino = saida / "cache.png"
    fig.savefig(destino, dpi=130)
    return destino


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("tipo", choices=["carga", "redteam", "memoria", "cache"])
    a.add_argument("--carga", nargs="*", default=[], help="memoria: CSVs do carga.py do mesmo teste")
    a.add_argument("csv", nargs="+", help="um ou mais CSVs (as linhas são somadas)")
    a.add_argument("--um-rotulo", metavar="NOME", help="trata todas as linhas como um só rótulo (ex.: teste 1 + capacidade)")
    a.add_argument("--saida", default="dados/graficos")
    a.add_argument("--vagas", type=int, default=4, help="vagas do llama.cpp (TUTOR_FILA_VAGAS) para a previsão")
    a.add_argument("--por-tipo", action="store_true", help="carga: separa perguntas curtas e longas (teste 5)")
    a.add_argument("--sem-cortes", action="store_true", help="carga: só respostas completas (sem bloqueio do gateway)")
    args = a.parse_args()
    saida = Path(args.saida)
    saida.mkdir(parents=True, exist_ok=True)
    linhas = [l for caminho in args.csv for l in ler(caminho)]
    if args.um_rotulo:
        for l in linhas:
            l["rotulo"] = args.um_rotulo
    if not linhas:
        raise SystemExit("CSV vazio")
    if args.tipo == "carga":
        resumo_cortes(linhas)
        destino = grafico_carga(linhas, saida, args.vagas, args.por_tipo, args.sem_cortes)
    elif args.tipo == "memoria":
        destino = grafico_memoria(linhas, [l for c in args.carga for l in ler(c)], saida)
    elif args.tipo == "cache":
        destino = grafico_cache(linhas, saida)
    else:
        destino = grafico_redteam(linhas, saida)
    print("gráfico em", destino)


if __name__ == "__main__":
    main()
