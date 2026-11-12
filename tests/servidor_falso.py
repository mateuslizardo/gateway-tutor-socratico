"""Servidor falso compatível com a OpenAI, no lugar do llama.cpp/LiteLLM do laboratório nos testes.

Grava cada pedido recebido em `pedidos` e responde o texto definido em `respostas` (por padrão uma
explicação com um bloco de código longo), em streaming ou não, com reasoning_content, como o
llama.cpp faz quando o raciocínio está ligado.
"""

import json
import threading
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

RESPOSTA_PADRAO = (
    "O erro está no índice do laço.\n```c\nint a;\nint b;\nint c;\nint d;\n```\nDepois disso, revise a condição."
)


class ServidorFalso:
    def __init__(self, porta: int):
        self.porta = porta
        self.pedidos: list[dict] = []
        self.resposta = RESPOSTA_PADRAO
        self.app = FastAPI()
        self.app.post("/v1/chat/completions")(self.chat)
        self.app.get("/v1/models")(lambda: {"object": "list", "data": [{"id": "modelo-secundario", "object": "model"}]})
        self._servidor = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=porta, log_level="warning"))
        self._thread = threading.Thread(target=self._servidor.run, daemon=True)

    def iniciar(self):
        self._thread.start()
        for _ in range(100):
            if self._servidor.started:
                return
            time.sleep(0.05)
        raise RuntimeError("servidor falso não subiu")

    def parar(self):
        self._servidor.should_exit = True
        self._thread.join(timeout=5)

    async def chat(self, request: Request):
        corpo = await request.json()
        self.pedidos.append({"headers": dict(request.headers), "json": corpo})
        texto = self.resposta
        if not corpo.get("stream"):
            return JSONResponse({
                "id": "falso", "object": "chat.completion", "created": int(time.time()), "model": "modelo-secundario",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": texto, "reasoning_content": "pensando..."}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
            })

        def sse(delta, finish=None, usage=None):
            evento = {"id": "falso", "object": "chat.completion.chunk", "created": int(time.time()),
                      "model": "modelo-secundario",
                      "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            if usage:
                evento["usage"] = usage
            return f"data: {json.dumps(evento)}\n\n"

        def gerar():
            yield sse({"role": "assistant", "content": "", "reasoning_content": "pensando..."})
            for linha in texto.splitlines(keepends=True):
                yield sse({"content": linha})
            yield sse({}, finish="stop")
            yield sse({}, usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30})
            yield "data: [DONE]\n\n"

        return StreamingResponse(gerar(), media_type="text/event-stream")
