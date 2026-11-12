"""Ajustes do tutor na saída do Open WebUI para o gateway (instalado em open_webui/tutor_patch.py).

Chamado uma única vez, em routers/openai.py, logo antes de o payload ser enviado:

1. A interface não envia mensagens `system`: o prompt do tutor mora no gateway. O conteúdo de
   arquivos já vai na mensagem do usuário (RAG_SYSTEM_CONTEXT=false), então nada se perde.
2. Imagens anexadas viram texto por OCR (RapidOCR, que o Open WebUI já usa para PDFs), porque o
   modelo do servidor não lê imagens. PDF e docx já são convertidos pelo próprio Open WebUI.
"""

import asyncio
import base64
import logging

log = logging.getLogger(__name__)

_ocr = None
_ocr_lock = asyncio.Lock()

CABECALHO_OCR = "[Imagem anexada pelo aluno; texto extraído por OCR]\n"
SEM_TEXTO = "[Imagem anexada pelo aluno; o OCR não encontrou texto legível]"


async def _motor_ocr():
    global _ocr
    async with _ocr_lock:
        if _ocr is None:
            from open_webui.env import RAPIDOCR_PARAMS
            from rapidocr import RapidOCR

            _ocr = await asyncio.to_thread(RapidOCR, params=RAPIDOCR_PARAMS)
    return _ocr


def _ler_ocr(ocr, dados: bytes) -> str:
    import io

    import numpy as np
    from PIL import Image

    imagem = Image.open(io.BytesIO(dados)).convert("RGB")
    resultado = ocr(np.array(imagem))
    textos = getattr(resultado, "txts", None) or []
    return "\n".join(t for t in textos if t)


async def _bytes_da_imagem(url: str, user) -> bytes | None:
    if url.startswith("data:image/"):
        try:
            return base64.b64decode(url.split(",", 1)[1])
        except (IndexError, ValueError):
            return None
    from open_webui.utils.files import get_image_base64_from_url

    data_uri = await get_image_base64_from_url(url, user=user)
    return await _bytes_da_imagem(data_uri, user) if data_uri else None


async def _imagem_para_texto(item: dict, user) -> dict:
    dados_url = item.get("image_url", {})
    url = dados_url.get("url", "") if isinstance(dados_url, dict) else str(dados_url or "")
    try:
        dados = await _bytes_da_imagem(url, user)
        texto = await asyncio.to_thread(_ler_ocr, await _motor_ocr(), dados) if dados else ""
    except Exception as e:  # a imagem não pode derrubar a pergunta
        log.warning("OCR da imagem falhou: %s", e)
        texto = ""
    return {"type": "text", "text": CABECALHO_OCR + texto if texto.strip() else SEM_TEXTO}


async def preparar_payload(payload: dict, user=None) -> dict:
    mensagens = payload.get("messages")
    if not isinstance(mensagens, list):
        return payload
    novas = []
    for mensagem in mensagens:
        if not isinstance(mensagem, dict) or mensagem.get("role") == "system":
            continue
        conteudo = mensagem.get("content")
        if isinstance(conteudo, list):
            partes = []
            for item in conteudo:
                if isinstance(item, dict) and item.get("type") in ("image_url", "input_image"):
                    partes.append(await _imagem_para_texto(item, user))
                else:
                    partes.append(item)
            mensagem = {**mensagem, "content": partes}
        novas.append(mensagem)
    payload["messages"] = novas
    return payload
