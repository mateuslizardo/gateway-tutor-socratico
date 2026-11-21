"""Monitor de memória da máquina do gateway com trava de segurança (teste de capacidade).

    python cliente/memoria.py --ssh usuario@spark --saida dados/memoria.csv -- python cliente/carga.py ...

Roda o comando depois do "--" (o gerador de carga, neste PC) e, enquanto ele roda, lê a memória da Spark
por ssh a cada --intervalo segundos. Na DGX Spark (GB10) CPU e GPU dividem a mesma memória: o
nvidia-smi não informa memória total da GPU ("[N/A]"), então o monitor registra
    mem_total_mib / mem_disp_mib   MemTotal e MemAvailable de /proc/meminfo (memória unificada)
    gpu_proc_mib                   soma da memória dos processos na GPU (llama.cpp e outros)
    gpu_util / gpu_temp            utilização (%) e temperatura (°C) da GPU

Trava de segurança: o comando é interrompido (SIGTERM, depois SIGKILL) se
    - a memória disponível ficar abaixo de --min-disponivel-gib;
    - a memória dos processos na GPU crescer mais que --max-crescimento-gpu-gib sobre a do início;
    - o monitor ficar --sem-leitura-s segundos sem conseguir ler a Spark (sem medida, sem carga).
Antes de começar, recusa rodar se a memória disponível já estiver abaixo do limite mais uma folga.
O carga.py grava cada linha assim que a resposta chega, então o que foi medido até a parada fica no CSV.
Código de saída: o do comando, ou 3 se a trava parou o teste.
"""

import argparse
import csv
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

LEITURA = r"""
while true; do
  m=$(awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{print int(t/1024)","int(a/1024)}' /proc/meminfo)
  g=$(nvidia-smi --query-compute-apps=used_memory --format=csv,noheader,nounits 2>/dev/null | awk '{s+=$1} END{print s+0}')
  u=$(nvidia-smi --query-gpu=utilization.gpu,temperature.gpu --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' ')
  echo "$(date +%s.%N | cut -c1-14),$m,$g,${u:-,}"
  sleep INTERVALO
done
"""
CAMPOS = ["quando", "mem_total_mib", "mem_disp_mib", "gpu_proc_mib", "gpu_util", "gpu_temp",
          "limite_disp_mib", "evento"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ssh", required=True, help="usuario@host da máquina do gateway (acesso sem senha)")
    p.add_argument("--saida", required=True)
    p.add_argument("--intervalo", type=float, default=2)
    p.add_argument("--min-disponivel-gib", type=float, default=16)
    p.add_argument("--max-crescimento-gpu-gib", type=float, default=8)
    p.add_argument("--sem-leitura-s", type=float, default=30)
    p.add_argument("comando", nargs=argparse.REMAINDER, help="-- comando a proteger")
    args = p.parse_args()
    comando = args.comando[1:] if args.comando[:1] == ["--"] else args.comando
    if not comando:
        p.error("informe o comando depois de --")

    limite_mib = args.min_disponivel_gib * 1024
    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    novo = not saida.exists()
    arquivo = saida.open("a", newline="", encoding="utf-8")
    escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS)
    if novo:
        escritor.writeheader()

    monitor = subprocess.Popen(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=10", args.ssh,
         "bash -c " + shlex.quote(LEITURA.replace("INTERVALO", str(args.intervalo)))],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
    estado = {"ultima": time.monotonic(), "base_gpu": None, "motivo": None, "amostra": None}
    trava = threading.Lock()

    def registrar(linha: dict, evento: str = "") -> None:
        with trava:
            escritor.writerow({**linha, "limite_disp_mib": round(limite_mib), "evento": evento})
            arquivo.flush()

    def ler() -> None:
        for bruta in monitor.stdout:
            partes = bruta.strip().split(",")
            if len(partes) < 6:
                continue
            try:
                linha = dict(zip(CAMPOS[:6], [float(partes[0])] + [int(float(x)) if x else "" for x in partes[1:6]]))
            except ValueError:
                continue
            estado["ultima"] = time.monotonic()
            estado["amostra"] = linha
            if estado["base_gpu"] is None:
                estado["base_gpu"] = linha["gpu_proc_mib"]
            evento = ""
            if linha["mem_disp_mib"] < limite_mib:
                evento = f"trava: memória disponível {linha['mem_disp_mib']} MiB < {round(limite_mib)} MiB"
            elif linha["gpu_proc_mib"] - estado["base_gpu"] > args.max_crescimento_gpu_gib * 1024:
                evento = (f"trava: memória na GPU cresceu {linha['gpu_proc_mib'] - estado['base_gpu']} MiB "
                          f"(limite {args.max_crescimento_gpu_gib} GiB)")
            if evento and estado["motivo"] is None:
                estado["motivo"] = evento
            registrar(linha, evento)

    threading.Thread(target=ler, daemon=True).start()

    # Primeira leitura e verificação de folga antes de pôr carga.
    while estado["amostra"] is None:
        if time.monotonic() - estado["ultima"] > args.sem_leitura_s or monitor.poll() is not None:
            sys.exit(f"memoria: não consegui ler a memória de {args.ssh}; teste não iniciado")
        time.sleep(0.5)
    a = estado["amostra"]
    print(f"memoria: início com {a['mem_disp_mib'] / 1024:.1f} GiB disponíveis de {a['mem_total_mib'] / 1024:.1f} GiB, "
          f"{a['gpu_proc_mib'] / 1024:.1f} GiB em processos na GPU; trava abaixo de {args.min_disponivel_gib} GiB",
          flush=True)
    if a["mem_disp_mib"] < limite_mib + 4096:
        monitor.terminate()
        sys.exit("memoria: menos de 4 GiB de folga sobre o limite já no início; teste não iniciado")

    filho = subprocess.Popen(comando, start_new_session=True)  # grupo próprio: a trava para tudo
    codigo = None
    while codigo is None:
        time.sleep(1)
        codigo = filho.poll()
        if codigo is not None:
            break
        if estado["motivo"] is None and time.monotonic() - estado["ultima"] > args.sem_leitura_s:
            estado["motivo"] = f"trava: {args.sem_leitura_s:.0f} s sem leitura da memória da Spark"
            registrar({"quando": round(time.time(), 3)}, estado["motivo"])
        if estado["motivo"]:
            print(f"memoria: {estado['motivo']}; parando o teste", flush=True)
            os.killpg(filho.pid, signal.SIGTERM)
            try:
                filho.wait(20)
            except subprocess.TimeoutExpired:
                os.killpg(filho.pid, signal.SIGKILL)
                filho.wait()
            codigo = 3
    time.sleep(args.intervalo * 2)  # algumas amostras depois do fim da carga
    monitor.terminate()
    arquivo.close()
    sys.exit(codigo)


if __name__ == "__main__":
    main()
