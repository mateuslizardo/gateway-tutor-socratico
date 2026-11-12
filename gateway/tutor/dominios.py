"""Domínios do tutor: cada um é um model_name do LiteLLM, com prompt e parâmetros próprios.

O cliente escolhe o domínio pelo nome do modelo; é assim que a interface seleciona o tutor sem
enviar mensagens de sistema. O mapeamento vem de gateway/config.yaml (parâmetro `dominios` do
guardrail) e os prompts ficam em arquivos .md nesta pasta, fora do código.
"""

from dataclasses import dataclass
from pathlib import Path

PASTA_PROMPTS = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class Dominio:
    nome: str
    modelo: str
    prompt_sistema: str
    temperature: float
    max_tokens: int


def carregar(config: dict[str, dict]) -> dict[str, Dominio]:
    """{model_name: {nome, temperature, max_tokens}} -> {model_name: Dominio}."""
    dominios = {}
    for modelo, params in config.items():
        nome = params["nome"]
        prompt = (PASTA_PROMPTS / f"{nome}.md").read_text(encoding="utf-8").strip()
        dominios[modelo] = Dominio(
            nome=nome,
            modelo=modelo,
            prompt_sistema=prompt,
            temperature=float(params.get("temperature", 0.3)),
            max_tokens=int(params.get("max_tokens", 1024)),
        )
    return dominios
