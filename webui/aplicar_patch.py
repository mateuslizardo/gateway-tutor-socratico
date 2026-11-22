"""Aplica os ajustes do tutor no código do Open WebUI, na construção da imagem.

Uso: python3 aplicar_patch.py /app/backend/open_webui
Cada ajuste troca um trecho exato de um arquivo. Falha (e derruba o build) se algum trecho não for
encontrado exatamente uma vez, para que uma mudança de versão do Open WebUI seja percebida em vez de
passar em silêncio.

1. routers/openai.py: antes de o payload ir ao gateway, chama tutor_patch.preparar_payload (sem
   mensagens system, imagens convertidas em texto por OCR).
2. main.py: chamada de função sempre "legacy". No modo "native" (padrão desde o 0.13), a interface não
   põe o texto dos arquivos anexados no pedido: dá ao modelo ferramentas (view_file, display_file, ...)
   para ele ler o anexo, e o conteúdo chega ao gateway numa mensagem "tool", fora do filtro de entrada,
   além de ~9 mil tokens de definição de ferramentas em cada pedido. No "legacy", o texto do arquivo vai
   na mensagem do aluno (RAG_SYSTEM_CONTEXT=false), onde o guardrail o examina. O aluno continua
   anexando arquivos do mesmo jeito; só não há ferramentas embutidas, que o tutor não usa.
"""

import sys
from pathlib import Path

AJUSTES = [
    (
        "routers/openai.py",
        # Linha única dentro de generate_chat_completion, logo antes de o payload ser serializado e enviado.
        "    requested_model = payload.get('model')\n",
        "    # [tutor] sem mensagens system e imagens convertidas em texto por OCR (webui/tutor_patch.py)\n"
        "    from open_webui.tutor_patch import preparar_payload\n"
        "    payload = await preparar_payload(payload, user)\n"
        "\n"
        "    requested_model = payload.get('model')\n",
    ),
    (
        "main.py",
        # Metadados do pedido em chat_completion: o modo de chamada de função vale para o pedido inteiro.
        "                'function_calling': (\n"
        "                    form_data.get('params', {}).get('function_calling')\n"
        "                    or model_info_params.get('function_calling')\n"
        "                    or 'native'\n"
        "                ),\n",
        "                # [tutor] sempre legacy: arquivo anexado vai na mensagem do aluno (webui/aplicar_patch.py)\n"
        "                'function_calling': 'legacy',\n",
    ),
]


def main(raiz: str) -> None:
    for nome, original, novo in AJUSTES:
        arquivo = Path(raiz) / nome
        texto = arquivo.read_text(encoding="utf-8")
        if novo in texto:
            print(f"{nome}: ajuste já aplicado")
            continue
        ocorrencias = texto.count(original)
        if ocorrencias != 1:
            sys.exit(f"{nome}: trecho encontrado {ocorrencias} vezes em {arquivo}; patch não aplicado")
        arquivo.write_text(texto.replace(original, novo), encoding="utf-8")
        print(f"{nome}: ajuste aplicado")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/app/backend/open_webui")
