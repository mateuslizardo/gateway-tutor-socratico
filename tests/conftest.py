import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# O pacote do tutor fica em gateway/tutor (ao lado do config.yaml, como o LiteLLM espera);
# o patch da interface fica em webui/.
for pasta in (RAIZ / "gateway", RAIZ / "webui"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))
