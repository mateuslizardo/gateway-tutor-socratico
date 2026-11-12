# Mesma imagem do Open WebUI que roda no servidor do laboratório, mais o ajuste do tutor
# (sem mensagens system, imagens por OCR). O resto é configuração por variáveis de ambiente
# no docker-compose.yml. Construir a partir da raiz do repositório:  docker compose build webui
ARG OPENWEBUI_TAG=main
FROM ghcr.io/open-webui/open-webui:${OPENWEBUI_TAG}

COPY webui/tutor_patch.py /app/backend/open_webui/tutor_patch.py
COPY webui/aplicar_patch.py /tmp/aplicar_patch.py
RUN python3 /tmp/aplicar_patch.py /app/backend/open_webui && rm /tmp/aplicar_patch.py
