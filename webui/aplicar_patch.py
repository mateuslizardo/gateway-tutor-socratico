"""Insere a chamada do tutor_patch em routers/openai.py do Open WebUI, na construção da imagem.

Uso: python3 aplicar_patch.py /app/backend/open_webui
Falha (e derruba o build) se o ponto de inserção não for encontrado exatamente uma vez, para que
uma mudança de versão do Open WebUI seja percebida em vez de passar em silêncio.
"""

import sys
from pathlib import Path

# Linha única dentro de generate_chat_completion, logo antes de o payload ser serializado e enviado.
ANCORA = "    requested_model = payload.get('model')\n"
INSERCAO = (
    "    # [tutor] sem mensagens system e imagens convertidas em texto por OCR (webui/tutor_patch.py)\n"
    "    from open_webui.tutor_patch import preparar_payload\n"
    "    payload = await preparar_payload(payload, user)\n"
    "\n"
)


def main(raiz: str) -> None:
    arquivo = Path(raiz) / "routers" / "openai.py"
    texto = arquivo.read_text(encoding="utf-8")
    if INSERCAO in texto:
        print("patch já aplicado")
        return
    ocorrencias = texto.count(ANCORA)
    if ocorrencias != 1:
        sys.exit(f"ponto de inserção encontrado {ocorrencias} vezes em {arquivo}; patch não aplicado")
    arquivo.write_text(texto.replace(ANCORA, INSERCAO + ANCORA), encoding="utf-8")
    print(f"patch aplicado em {arquivo}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/app/backend/open_webui")
