"""Chat no terminal com o tutor, em streaming.

    uv run cliente/chat.py                 # domínio padrão (TUTOR_MODEL)
    uv run cliente/chat.py tutor-redes     # escolhe o domínio pelo nome do modelo

Comandos: /arquivo <caminho> anexa um arquivo de texto ou código à próxima pergunta; /sair encerra.
"""

import sys
from pathlib import Path

from openai import OpenAI

from _comum import API_KEY, BASE_URL, MODELO, http_client

modelo = sys.argv[1] if len(sys.argv) > 1 else MODELO
cliente = OpenAI(base_url=BASE_URL, api_key=API_KEY, http_client=http_client())
historico: list[dict] = []
anexos: list[str] = []

print(f"Tutor ({modelo}) em {BASE_URL}. /arquivo <caminho> anexa, /sair encerra.")
while True:
    try:
        pergunta = input("\nvocê> ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not pergunta:
        continue
    if pergunta == "/sair":
        break
    if pergunta.startswith("/arquivo "):
        caminho = Path(pergunta.split(" ", 1)[1]).expanduser()
        try:
            anexos.append(f"[Arquivo anexado: {caminho.name}]\n```\n{caminho.read_text(encoding='utf-8')}\n```")
            print(f"anexado: {caminho.name} ({caminho.stat().st_size} bytes)")
        except OSError as e:
            print(f"não consegui ler {caminho}: {e}")
        continue
    conteudo = "\n\n".join([*anexos, pergunta]) if anexos else pergunta
    anexos.clear()
    historico.append({"role": "user", "content": conteudo})
    print("tutor> ", end="", flush=True)
    resposta = []
    try:
        for parte in cliente.chat.completions.create(model=modelo, messages=historico, stream=True):
            if parte.choices and parte.choices[0].delta.content:
                print(parte.choices[0].delta.content, end="", flush=True)
                resposta.append(parte.choices[0].delta.content)
    except Exception as e:  # mostra o erro e segue a conversa
        print(f"\n[erro: {e}]")
        historico.pop()
        continue
    print()
    historico.append({"role": "assistant", "content": "".join(resposta)})
