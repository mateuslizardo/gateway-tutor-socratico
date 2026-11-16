"""Sobe o gateway de verdade (LiteLLM + guardrail do tutor) na frente do servidor falso, para testes
manuais sem o modelo: clientes de terminal, interface, scripts de chave.

    uv run tests/local/pilha_local.py [config.yaml|config.cache.yaml] [porta] [DATABASE_URL]

O servidor falso fica em porta-1 e grava cada pedido recebido em dados/local/pedidos-<porta>.jsonl
(para conferir o que chegaria ao modelo). Métricas e auditoria vão para dados/local/. Com DATABASE_URL
(Postgres) o LiteLLM usa banco de chaves, como no Docker; sem ele só a master key vale.
Variáveis úteis: LITELLM_MASTER_KEY (padrão sk-teste-master), REDIS_PASSWORD (config.cache.yaml).
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "tests"))
from servidor_falso import ServidorFalso  # noqa: E402

config = sys.argv[1] if len(sys.argv) > 1 else "config.yaml"
porta = int(sys.argv[2]) if len(sys.argv) > 2 else 4199
dados = RAIZ / "dados" / "local"
dados.mkdir(parents=True, exist_ok=True)

falso = ServidorFalso(porta - 1)


class Pedidos(list):
    def append(self, pedido):
        super().append(pedido)
        with (dados / f"pedidos-{porta}.jsonl").open("a") as f:
            f.write(json.dumps(pedido, ensure_ascii=False) + "\n")


falso.pedidos = Pedidos()
falso.iniciar()

ambiente = {
    **os.environ,
    "LLM_BASE_URL": f"http://127.0.0.1:{porta - 1}/v1",
    "LLM_API_KEY": "sk-laboratorio",
    "LITELLM_MASTER_KEY": os.environ.get("LITELLM_MASTER_KEY", "sk-teste-master"),
    "TUTOR_METRICS_CSV": str(dados / "metricas.csv"),
    "TUTOR_AUDIT_LOG": str(dados / "auditoria.jsonl"),
    "PYTHONPATH": str(RAIZ / "gateway"),
}
if len(sys.argv) > 3:
    ambiente["DATABASE_URL"] = sys.argv[3]
else:
    ambiente.pop("DATABASE_URL", None)

log = (dados / f"litellm-{porta}.log").open("w")
proc = subprocess.Popen(
    [str(Path(sys.executable).with_name("litellm")), "--config", str(RAIZ / "gateway" / config), "--port", str(porta)],
    env=ambiente, stdout=log, stderr=subprocess.STDOUT, cwd=str(RAIZ),
)
print(f"servidor falso em 127.0.0.1:{porta - 1}; gateway em http://127.0.0.1:{porta}/v1 "
      f"(master key {ambiente['LITELLM_MASTER_KEY']}); log em {log.name}", flush=True)


def encerrar(*_):
    proc.terminate()
    falso.parar()
    sys.exit(0)


signal.signal(signal.SIGTERM, encerrar)
signal.signal(signal.SIGINT, encerrar)
while proc.poll() is None:
    time.sleep(1)
print("o LiteLLM saiu com código", proc.returncode, "- veja", log.name)
sys.exit(proc.returncode)
