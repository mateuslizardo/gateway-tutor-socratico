# Mesma imagem do LiteLLM que roda no servidor do laboratório, mais o pacote do tutor.
# Construir a partir da raiz do repositório:  docker compose build gateway
ARG LITELLM_TAG=main-stable
FROM ghcr.io/berriai/litellm:${LITELLM_TAG}

# O LiteLLM carrega "tutor.guardrail.TutorGuardrail" procurando tutor/guardrail.py ao lado do
# config.yaml; PYTHONPATH deixa o pacote importável também de dentro dos módulos.
COPY gateway/tutor /app/tutor
COPY gateway/config.yaml gateway/config.cache.yaml /app/
ENV PYTHONPATH=/app
