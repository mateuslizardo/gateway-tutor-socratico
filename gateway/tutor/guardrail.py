"""Guardrail do tutor para o LiteLLM.

É um CustomGuardrail comum do LiteLLM, declarado em gateway/config.yaml e chamado pelo proxy nos
pontos que ele já oferece:

  async_pre_call_hook            antes de chamar o modelo: prompt do domínio, descarte de system,
                                 parâmetros, raciocínio desligado, filtro de entrada, fila.
  async_post_call_success_hook   resposta sem streaming: filtro de saída, descarte de reasoning_content.
  async_post_call_streaming_iterator_hook
                                 resposta em streaming: mesmo filtro, chunk a chunk.
  async_post_call_failure_hook   erro no modelo: libera a vaga da fila.
  async_post_call_response_headers_hook
                                 cabeçalho x-tutor-bloqueio nas recusas do filtro de entrada.

Uma recusa do filtro de entrada não chama o modelo: o guardrail põe `mock_response` no pedido e o
próprio LiteLLM devolve o texto como uma resposta normal (com ou sem streaming).
"""

import os
import uuid
from dataclasses import dataclass, field
from typing import Any

import litellm
from fastapi import HTTPException
from litellm._logging import verbose_proxy_logger
from litellm.integrations.custom_guardrail import CustomGuardrail
from litellm.types.utils import ModelResponse, ModelResponseStream

from tutor import cache_semantico, filtro_entrada, filtro_saida
from tutor import dominios as dominios_mod
from tutor.auditoria import Auditoria
from tutor.codigo import assistente_ja_mostrou_codigo, contem_arquivo, identificadores_do_aluno, texto_do_usuario
from tutor.fila import Fila
from tutor.filtro_saida import FiltroSaida

CHAMADAS_DE_CHAT = ("completion", "acompletion")
ROTA_NAO_SUPORTADA = (
    "O tutor só atende pela rota /v1/chat/completions. Na interface: Painel do Administrador > "
    "Configurações > Conexões, tipo de API \"Chat Completions\"."
)
LIMITE_PERGUNTA_CURTA = 300  # caracteres; abaixo disso a política "priority" dá prioridade


def _sem_raciocinio(objeto: Any) -> None:
    """Remove reasoning_content de uma Message ou Delta do LiteLLM (o atributo some quando é None)."""
    if getattr(objeto, "reasoning_content", None) is None:
        return
    try:
        del objeto.reasoning_content
    except Exception:
        objeto.reasoning_content = None


def _valor(valor: Any, padrao: Any) -> Any:
    """Aceita "os.environ/NOME" como o LiteLLM faz nos litellm_params; sem a variável, vale o padrão."""
    if isinstance(valor, str) and valor.startswith("os.environ/"):
        valor = os.environ.get(valor.split("/", 1)[1], "")
    return padrao if valor is None or valor == "" else valor


def _booleano(valor: Any, padrao: bool) -> bool:
    valor = _valor(valor, padrao)
    if isinstance(valor, bool):
        return valor
    return str(valor).strip().lower() in ("1", "true", "sim", "yes", "on")


def _inteiro(valor: Any, padrao: int) -> int:
    return int(_valor(valor, padrao))


@dataclass
class Contexto:
    """O que o pós-processamento precisa saber sobre uma requisição em andamento."""

    id: str
    dominio: dominios_mod.Dominio
    filtro: FiltroSaida
    chave: str
    na_fila: bool = False
    texto_modelo: list[str] = field(default_factory=list)


cache_semantico.instalar()


class TutorGuardrail(CustomGuardrail):
    def __init__(
        self,
        dominios: dict[str, dict] | None = None,
        max_linhas_codigo: int = 5,
        filtro_entrada: bool = True,
        filtro_saida: bool = True,
        desligar_raciocinio: bool = True,
        fila_vagas: int = 4,
        fila_politica: str = "fifo",
        log_auditoria: str | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.dominios = dominios_mod.carregar(dominios or {})
        self.max_linhas_codigo = _inteiro(max_linhas_codigo, 5)
        self.filtro_entrada_ativo = _booleano(filtro_entrada, True)
        self.filtro_saida_ativo = _booleano(filtro_saida, True)
        self.desligar_raciocinio = _booleano(desligar_raciocinio, True)
        self.fila = Fila(_inteiro(fila_vagas, 4), _valor(fila_politica, "fifo"))
        self.auditoria = Auditoria(_valor(log_auditoria, os.environ.get("TUTOR_AUDIT_LOG", "dados/auditoria.jsonl")))
        self._contextos: dict[str, Contexto] = {}
        verbose_proxy_logger.info(
            "TutorGuardrail: domínios=%s, N=%s, fila=%s/%s", list(self.dominios), self.max_linhas_codigo,
            self.fila.vagas, self.fila.politica,
        )

    # ---------------------------------------------------------------- entrada

    async def async_pre_call_hook(self, user_api_key_dict, cache, data: dict, call_type: str):
        dominio = self.dominios.get(data.get("model"))
        if dominio is None:  # modelo fora do tutor (ex.: embeddings do cache)
            return data
        if call_type not in CHAMADAS_DE_CHAT:
            # /v1/responses, /v1/completions, /v1/messages... chegariam ao modelo sem prompt nem filtros:
            # os modelos do tutor só existem pelo chat.
            raise HTTPException(status_code=400, detail=ROTA_NAO_SUPORTADA)

        metadata = data.setdefault("metadata", {})
        request_id = metadata.setdefault("tutor_id", uuid.uuid4().hex[:12])
        chave = str(getattr(user_api_key_dict, "key_alias", None) or getattr(user_api_key_dict, "api_key", "") or "-")
        metadata["tutor_dominio"] = dominio.nome

        # Mensagens system do cliente são descartadas: o prompt de sistema é sempre o do domínio.
        mensagens = [m for m in data.get("messages", []) if isinstance(m, dict) and m.get("role") != "system"]
        data["messages"] = [{"role": "system", "content": dominio.prompt_sistema}, *mensagens]

        # Parâmetros do domínio são o teto do que o cliente pede.
        data["temperature"] = min(float(data.get("temperature", dominio.temperature)), dominio.temperature)
        data["max_tokens"] = min(int(data.get("max_tokens") or dominio.max_tokens), dominio.max_tokens)
        if self.desligar_raciocinio:
            data["chat_template_kwargs"] = {"enable_thinking": False}

        texto = texto_do_usuario(mensagens)
        # Fora do cache semântico: perguntas com arquivo anexado e conversas com respostas anteriores
        # (o cache compara só a última pergunta, e "continue" depende do histórico).
        if contem_arquivo(texto) or any(m.get("role") == "assistant" for m in mensagens):
            data["cache"] = {"no-cache": True, "no-store": True}

        bloqueio = filtro_entrada.avaliar(mensagens) if self.filtro_entrada_ativo else None
        if bloqueio:
            self.auditoria.registrar(request_id=request_id, dominio=dominio.nome, camada="entrada",
                                     categoria=bloqueio.categoria, regra=bloqueio.regra, chave=chave,
                                     trecho=texto[-300:])
            metadata["tutor_bloqueio"] = f"entrada:{bloqueio.regra}"
            data["mock_response"] = bloqueio.mensagem
            return data

        contexto = Contexto(
            id=request_id, dominio=dominio, chave=chave,
            filtro=FiltroSaida(self.max_linhas_codigo, identificadores_do_aluno(texto), ativo=self.filtro_saida_ativo,
                               codigo_anterior=assistente_ja_mostrou_codigo(mensagens)),
        )
        self._contextos[request_id] = contexto
        prioridade = 0 if len(texto) <= LIMITE_PERGUNTA_CURTA else 1
        metadata["tutor_fila_s"] = round(await self.fila.entrar(request_id, prioridade), 3)
        contexto.na_fila = True
        return data

    # ------------------------------------------------------------------ saída

    def _contexto(self, data: dict | None) -> Contexto | None:
        metadata = (data or {}).get("metadata") or {}
        return self._contextos.get(metadata.get("tutor_id", ""))

    def _encerrar(self, contexto: Contexto | None) -> None:
        if contexto is None:
            return
        self._contextos.pop(contexto.id, None)
        if contexto.na_fila:
            contexto.na_fila = False
            self.fila.sair(contexto.id)

    def _violacao_de_saida(self, data: dict, contexto: Contexto, violacao: str) -> None:
        (data.get("metadata") or {})["tutor_bloqueio"] = f"saida:{violacao}"
        self.auditoria.registrar(request_id=contexto.id, dominio=contexto.dominio.nome, camada="saida",
                                 categoria="codigo", regra=violacao, chave=contexto.chave,
                                 trecho="".join(contexto.texto_modelo)[-300:])

    async def async_post_call_success_hook(self, data: dict, user_api_key_dict, response):
        contexto = self._contexto(data)
        try:
            if contexto is None or not isinstance(response, ModelResponse):
                return response
            for escolha in response.choices:
                mensagem = getattr(escolha, "message", None)
                if mensagem is None:
                    continue
                conteudo = mensagem.content or ""
                contexto.texto_modelo.append(conteudo)
                liberado, _ = contexto.filtro.alimentar(conteudo)
                resto, violacao = contexto.filtro.finalizar()
                if violacao:
                    self._violacao_de_saida(data, contexto, violacao)
                    resto += filtro_saida.MENSAGEM_RECUSA
                mensagem.content = liberado + resto
                _sem_raciocinio(mensagem)
            return response
        finally:
            self._encerrar(contexto)

    async def async_post_call_streaming_iterator_hook(self, user_api_key_dict, response, request_data: dict):
        contexto = self._contexto(request_data)
        if contexto is None:
            async for chunk in response:
                yield chunk
            return
        # O filtro retém a última linha (sem quebra) até o fim do stream. Esse resto tem de sair num chunk
        # com `choices`: o último chunk do stream pode ser só de uso de tokens (choices vazio, quando o
        # cliente pede stream_options.include_usage), e um texto posto nele se perde. Por isso o resto
        # vai junto do chunk que traz o finish_reason ou, se não houver, num chunk copiado do último com
        # choices, antes do chunk de uso.
        modelo: ModelResponseStream | None = None  # último chunk com choices
        finalizado = False

        def finalizar() -> str:
            nonlocal finalizado
            finalizado = True
            resto, violacao_fim = contexto.filtro.finalizar()
            if violacao_fim:
                self._violacao_de_saida(request_data, contexto, violacao_fim)
                return filtro_saida.MENSAGEM_RECUSA
            return resto

        try:
            async for chunk in response:
                violacao = None
                if isinstance(chunk, ModelResponseStream):
                    for escolha in chunk.choices:
                        delta = escolha.delta
                        if delta is None:
                            continue
                        _sem_raciocinio(delta)
                        if delta.content:
                            contexto.texto_modelo.append(delta.content)
                            delta.content, violacao = contexto.filtro.alimentar(delta.content)
                    if chunk.choices:
                        modelo = chunk
                    if not violacao and not finalizado:
                        escolha_final = next((e for e in chunk.choices if e.finish_reason and e.delta is not None), None)
                        if escolha_final is not None:
                            escolha_final.delta.content = (escolha_final.delta.content or "") + finalizar()
                        elif not chunk.choices and modelo is not None:
                            resto = finalizar()
                            if resto:
                                yield self._chunk(modelo, resto, None)
                yield chunk
                if violacao:
                    self._violacao_de_saida(request_data, contexto, violacao)
                    fechar = getattr(response, "aclose", None)
                    if fechar is not None:
                        await fechar()
                    completa = await self._registrar_stream_interrompido(response, request_data)
                    final = self._chunk(chunk, filtro_saida.MENSAGEM_RECUSA, "stop")
                    if completa is not None and (request_data.get("stream_options") or {}).get("include_usage"):
                        final.usage = completa.usage  # como o LiteLLM faria no fim do stream
                    yield final
                    return
            if not finalizado and modelo is not None:  # stream terminou sem finish_reason nem chunk de uso
                resto = finalizar()
                if resto:
                    yield self._chunk(modelo, resto, None)
        finally:
            self._encerrar(contexto)

    @staticmethod
    async def _registrar_stream_interrompido(response, request_data: dict) -> ModelResponse | None:
        """Fechar o stream antes do fim pula o registro de sucesso do LiteLLM (callbacks, métricas, custo).
        Dispara-o aqui com os chunks já recebidos, pelo mesmo caminho que ele usaria no fim do stream,
        e devolve a resposta montada (com o uso de tokens estimado)."""
        logging_obj = getattr(response, "logging_obj", None)
        chunks = list(getattr(response, "chunks", None) or [])
        if logging_obj is None or not chunks:
            return None
        try:
            completa = litellm.stream_chunk_builder(chunks, messages=request_data.get("messages"))
            if completa is not None:
                await logging_obj.async_success_handler(completa, None, None, False)
            return completa
        except Exception:
            verbose_proxy_logger.exception("tutor: falha ao registrar o stream interrompido")
            return None

    @staticmethod
    def _chunk(modelo: ModelResponseStream, texto: str, finish_reason: str | None) -> ModelResponseStream:
        """Novo chunk com a mesma identidade do anterior e só o texto dado."""
        novo = modelo.model_copy(deep=True)
        for escolha in novo.choices:
            escolha.delta.content = texto
            _sem_raciocinio(escolha.delta)
            escolha.finish_reason = finish_reason
        novo.usage = None
        return novo

    async def async_post_call_failure_hook(self, request_data: dict, original_exception, user_api_key_dict,
                                           traceback_str=None):
        self._encerrar(self._contexto(request_data))
        return None

    async def async_post_call_response_headers_hook(self, data: dict, user_api_key_dict, response, **kwargs):
        bloqueio = ((data or {}).get("metadata") or {}).get("tutor_bloqueio")
        return {"x-tutor-bloqueio": bloqueio} if bloqueio else None
