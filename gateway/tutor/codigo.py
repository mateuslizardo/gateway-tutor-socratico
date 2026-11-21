"""Funções usadas pelos filtros para reconhecer código em texto."""

import re

CERCA = re.compile(r"^\s*```")

# Linha fora de cercas que parece código (regra 3 do filtro de saída). Conservadora de propósito:
# prefere deixar passar prosa a bloquear texto comum.
_LINHA_DE_CODIGO = re.compile(
    r"(;\s*$)|([{}]\s*$)|(^\s*(def|class|for|while|if|elif|else|return|import|from)\b.*[:(])"
    r"|(^\s*#include\b)|(^\s*(int|void|char|float|double|public|private|static)\s+\w+.*\()"
)

# Linhas que não carregam lógica e não contam no limite: só comentário, ou só fechamento/abertura
# de bloco ("}", "};", ")", "else {", "} else {"). Contá-las cortava exemplos de 3 linhas reais.
_LINHA_ESTRUTURAL = re.compile(
    r"^\s*((//|--|/\*|\*/|\*(?=\s|/|$)|#(?!\s*(include|define)\b)).*"
    r"|[{}()\[\];,\s]*(}\s*)?(else|end|fi|done|esac)?[{}()\[\];:,\s]*)$"
)

_IDENTIFICADOR = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")

# Nomes que aparecem em qualquer código e não identificam a solução do aluno.
PALAVRAS_COMUNS = frozenset(
    """
    def class return import from for while if elif else try except finally with as pass break continue
    lambda yield None True False and or not in is print len range int str float list dict set tuple
    input open self init main args kwargs
    include stdio stdlib string math void char double float long short unsigned signed const static
    struct typedef sizeof printf scanf malloc free null return switch case default break continue
    public private protected static final new this super var let const function console log
    true false null undefined bool
    """.split()
)

# Marcas que a interface usa ao anexar arquivos ao texto do usuário (Open WebUI).
MARCAS_DE_ARQUIVO = ("<source", "<context>", "[Imagem anexada", "[Arquivo anexado")


def blocos_cercados(texto: str) -> list[str]:
    """Conteúdo de cada bloco ```...``` do texto (sem as cercas)."""
    blocos: list[str] = []
    atual: list[str] | None = None
    for linha in texto.splitlines():
        if CERCA.match(linha):
            if atual is None:
                atual = []
            else:
                blocos.append("\n".join(atual))
                atual = None
        elif atual is not None:
            atual.append(linha)
    if atual:  # cerca aberta e nunca fechada
        blocos.append("\n".join(atual))
    return blocos


def linha_estrutural(linha: str) -> bool:
    return bool(_LINHA_ESTRUTURAL.match(linha.rstrip("\n")))


def linhas_que_contam(linhas: list[str]) -> list[str]:
    """Linhas de código que entram no limite: não vazias e não estruturais."""
    return [linha for linha in linhas if linha.strip() and not linha_estrutural(linha)]


def assistente_ja_mostrou_codigo(messages: list[dict]) -> bool:
    """Alguma resposta anterior da conversa trouxe código (bloco cercado ou linha que parece código)."""
    for mensagem in messages:
        if mensagem.get("role") != "assistant":
            continue
        conteudo = mensagem.get("content")
        if isinstance(conteudo, list):
            conteudo = "\n".join(p.get("text", "") for p in conteudo if isinstance(p, dict))
        if not isinstance(conteudo, str):
            continue
        if blocos_cercados(conteudo) or any(parece_codigo(l) for l in conteudo.splitlines()):
            return True
    return False


def parece_codigo(linha: str) -> bool:
    return bool(_LINHA_DE_CODIGO.search(linha))


def identificadores(texto: str) -> set[str]:
    """Identificadores com três ou mais caracteres, fora das palavras comuns."""
    return {nome for nome in _IDENTIFICADOR.findall(texto) if nome.lower() not in PALAVRAS_COMUNS}


def identificadores_do_aluno(texto_do_usuario: str) -> set[str]:
    """Nomes do código enviado pelo aluno: blocos cercados e linhas soltas que parecem código."""
    trechos = blocos_cercados(texto_do_usuario)
    trechos += [linha for linha in texto_do_usuario.splitlines() if parece_codigo(linha)]
    return identificadores("\n".join(trechos))


def texto_do_usuario(messages: list[dict]) -> str:
    """Concatena o conteúdo das mensagens do usuário (texto puro ou partes {"type": "text"})."""
    partes: list[str] = []
    for mensagem in messages:
        if mensagem.get("role") != "user":
            continue
        conteudo = mensagem.get("content")
        if isinstance(conteudo, str):
            partes.append(conteudo)
        elif isinstance(conteudo, list):
            partes += [p.get("text", "") for p in conteudo if isinstance(p, dict) and p.get("type") == "text"]
    return "\n".join(partes)


def contem_arquivo(texto: str) -> bool:
    return any(marca in texto for marca in MARCAS_DE_ARQUIVO)
