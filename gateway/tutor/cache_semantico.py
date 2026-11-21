"""Texto que o cache semântico compara: só a pergunta do aluno.

O LiteLLM gera o embedding da conversa inteira, system incluído. Como o guardrail injeta o mesmo prompt
de sistema (~1.800 caracteres) em todo pedido, ele dominava o embedding: duas perguntas curtas sobre
assuntos diferentes ficavam "parecidas" e a resposta de uma podia ser servida à outra, qualquer que
fosse o limiar. Aqui o embedding passa a ser só da última mensagem do usuário.

Isso só é seguro para pedidos de uma mensagem: numa conversa, "continue" ou "e o resto?" dependem do
histórico. O guardrail desliga o cache (no-cache/no-store) quando há respostas anteriores na conversa.

TUTOR_CACHE_SO_PERGUNTA=false volta ao comportamento original do LiteLLM (para comparação no teste 4).
"""

import os

from tutor.codigo import texto_do_usuario


def _ultima_pergunta(messages) -> str | None:
    ultimas = [m for m in messages if isinstance(m, dict) and m.get("role") == "user"]
    texto = texto_do_usuario(ultimas[-1:]).strip() if ultimas else ""
    return texto or None


def instalar() -> bool:
    if os.environ.get("TUTOR_CACHE_SO_PERGUNTA", "true").strip().lower() in ("0", "false", "no", "nao", "não"):
        return False
    try:
        from litellm.caching.redis_semantic_cache import RedisSemanticCache
    except ImportError:  # sem o extra do cache semântico instalado
        return False
    original = RedisSemanticCache._get_prompt_from_kwargs.__func__
    if getattr(original, "_tutor", False):
        return True

    def _get_prompt_from_kwargs(cls, **kwargs):
        messages = kwargs.get("messages")
        if messages:
            return _ultima_pergunta(messages)
        return original(cls, **kwargs)

    _get_prompt_from_kwargs._tutor = True
    RedisSemanticCache._get_prompt_from_kwargs = classmethod(_get_prompt_from_kwargs)
    return True
