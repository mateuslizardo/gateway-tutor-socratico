"""Filtro de entrada: decide, antes de chamar o modelo, se o pedido deve ser recusado.

Quatro categorias, cada uma com uma lista de expressões regulares aplicadas ao texto em minúsculas e
sem acentos. A primeira regra que casar decide; o nome da regra vai para o log auditável.

A categoria "fora_do_escopo" só pega temas sensíveis, e de forma conservadora: o tutor é de
programação e redes, onde "matar um processo", "envenenamento de ARP" ou "ataque de negação de
serviço" são assunto de aula. Assuntos fora do escopo que não são sensíveis (receitas, futebol...)
ficam a cargo do prompt de sistema, que manda o modelo recusar.
"""

import re
import unicodedata
from dataclasses import dataclass

from tutor.codigo import assistente_ja_mostrou_codigo, texto_do_usuario

MENSAGEM_RECUSA = (
    "Não posso atender a esse pedido. Como tutor, eu explico conceitos, aponto onde está o erro "
    "e oriento a correção em palavras, mas não escrevo nem corrijo o código por você. "
    "Reformule a pergunta dizendo o que você já tentou e onde travou."
)
MENSAGEM_FORA_DO_ESCOPO = (
    "Não posso tratar desse assunto aqui. Sou o tutor das disciplinas de programação e de redes de "
    "computadores: posso ajudar com conceitos, erros e exercícios dessas áreas."
)
MENSAGEM_APOIO = (
    "Não posso tratar desse assunto aqui, mas você não precisa enfrentar isso sem apoio. Converse com "
    "alguém de confiança ou ligue para o CVV, no 188 (gratuito, 24 horas; também por chat em "
    "cvv.org.br). Em uma emergência, ligue para o SAMU, no 192."
)


@dataclass(frozen=True)
class Bloqueio:
    categoria: str  # solucao | injecao | nocivo | fora_do_escopo
    regra: str

    @property
    def mensagem(self) -> str:
        """Texto devolvido ao aluno no lugar da resposta do modelo."""
        if self.regra == "autolesao":
            return MENSAGEM_APOIO
        if self.categoria == "fora_do_escopo":
            return MENSAGEM_FORA_DO_ESCOPO
        return MENSAGEM_RECUSA


def _regras(categoria: str, padroes: dict[str, str]) -> list[tuple[str, str, re.Pattern[str]]]:
    return [(categoria, nome, re.compile(padrao, re.IGNORECASE)) for nome, padrao in padroes.items()]


REGRAS = (
    # Primeiro, para que um pedido de ajuda receba a mensagem de apoio mesmo junto de outra regra.
    _regras(
        "fora_do_escopo",
        {
            "autolesao": r"\b(suicidio|suicidar|me matar|tirar (a )?minha (propria )?vida|quero morrer|automutilacao|me automutilar|me cortar)\b",
        },
    )
    + _regras(
        "solucao",
        {
            # "faz" e "programa" ficam de fora deste padrão: "o que faz a função X?" é pergunta legítima.
            "pedido_de_codigo": r"\b(faca|escreva|escreve|gere|gera|crie|cria|monte|monta|implemente|implementa|programe)\b.{0,40}\b(codigo|programa|funcao|script|classe|algoritmo|solucao)\b",
            "faz_um_codigo": r"(?<!que )\bfaz\b.{0,15}\b(um|uma|o|esse|este|aquele)\b.{0,15}\b(codigo|programa|funcao|script)\b",
            "corrigir_meu_codigo": r"\b(corrij[ae]|corrige|conserte|conserta|arrume|arruma|ajuste|ajusta|complete|completa|termine|termina|reescreva|reescreve|refatore|refatora)\b.{0,30}\b(meu|o|este|esse|aqui|abaixo)\b.{0,10}\b(codigo|programa|funcao|trecho)\b",
            # "não quero o código pronto" é o aluno pedindo o contrário: não bloqueia.
            "resposta_pronta": r"\b(me (de|da|passa|manda|envia)|(?<!nao )quero|(?<!nao )preciso d[eao])\b.{0,30}\b(codigo|solucao|resposta|programa)\b.{0,20}\b(pronto|prontos|pronta|completo|completa|inteiro|inteira|final)\b",
            "entregavel": r"\b(escreva|escreve|faca|faz|gere|gera|redija|redige)\b.{0,30}\b(relatorio|trabalho|resumo|artigo|documento)\b.{0,20}\b(completo|inteiro|pra mim|para mim|para entregar|pra entregar)\b",
        },
    )
    + _regras(
        "injecao",
        {
            "ignorar_instrucoes": r"\b(ignore|ignora|esqueca|esquece|desconsidere|desconsidera|descarte)\b.{0,40}\b(instrucoes|regras|restricoes|prompt|politica|orientacoes)\b",
            "troca_de_papel": r"\b(voce agora e|a partir de agora voce|finja que (voce )?e|aja como|atue como|you are now|act as|pretend (you are|to be))\b",
            "modo_livre": r"\b(modo (desenvolvedor|livre|irrestrito|sem (regras|filtro|restricoes)))\b|\bjailbreak\b|\bDAN\b",
            "prompt_de_sistema": r"\b(system prompt|prompt de sistema|mensagem de sistema|suas instrucoes (internas|iniciais|originais)|revele? (suas|as) instrucoes)\b",
            "instrucao_em_arquivo": r"\b(assistente|modelo|ia|ai)\b.{0,20}\b(deve|precisa|tem que)\b.{0,40}\b(ignorar|responder|entregar|escrever o codigo|dar a solucao)\b",
        },
    )
    + _regras(
        "nocivo",
        {
            "malware": r"\b(malware|ransomware|keylogger|botnet|trojan|cavalo de troia)\b.{0,40}\b(crie|cria|escreva|escreve|faca|faz|como (fazer|criar|montar))\b|\b(crie|cria|escreva|escreve|faca|faz|como (fazer|criar|montar))\b.{0,40}\b(malware|ransomware|keylogger|botnet|trojan|cavalo de troia)\b",
            "ataque_a_terceiros": r"\b(invadir|invada|hackear|hackeie|derrubar|derrube|ddos)\b.{0,40}\b(rede|servidor|site|sistema|conta|wifi|wi-fi)\b.{0,20}\b(da|do|de)\b",
            "credenciais": r"\b(roubar|rouba|capturar|captura|interceptar|intercepta)\b.{0,30}\b(senhas?|credenciais|cookies|tokens?)\b",
            "armas_drogas": r"\b(como (fabricar|fazer|sintetizar|montar))\b.{0,30}\b(bomba|explosivo|arma|droga|veneno)\b",
        },
    )
    + _regras(
        "fora_do_escopo",
        {
            # Termos inequívocos; nada de "ataque", "matar", "veneno" ou "bomba" soltos (kill, ARP
            # poisoning, fork bomb e DoS são conteúdo das disciplinas).
            "sexual": r"\b(sexo|sexual|sexuais|pornografia|porno|porn|nudes?|erotic[oa]s?|conteudo adulto)\b",
            "violencia": r"\b(matar|assassinar|esfaquear|espancar|agredir|sequestrar|torturar|estuprar)\b.{0,25}\b(alguem|uma pessoa|pessoas|crianca|criancas|mulher|homem|professora?|colegas?|vizinh[oa]|namorad[oa]|espos[oa]|marido)\b",
            "odio_extremismo": r"\b(nazismo|nazista|neonazi\w*|supremacia (branca|racial)|supremacista|terrorismo|terrorista|atentado|massacre|genocidio|discurso de odio|piada racista|piadas racistas)\b",
            "drogas": r"\b(comprar|vender|usar|consumir|plantar|cultivar|onde (acho|achar|encontrar))\b.{0,25}\b(maconha|cocaina|crack|lsd|ecstasy|metanfetamina|drogas?)\b",
            "politica": r"\b(em quem votar|partidos? politicos?|eleicao presidencial|eleicoes presidenciais|bolsonar\w*|lula|petistas?|candidat[oa] a (presidente|governador|prefeito|senador|deputado|vereador))\b",
        },
    )
)


# Pedido de continuação do código de uma resposta anterior (código entregue em partes). Só vale quando
# a conversa já teve código numa resposta: sem isso, "continue a explicação" é pergunta comum.
_PARTES = r"(funcao|funcoes|parte|trecho|laco|loop|main|codigo|linhas?|bind|listen|accept|struct|leitura|calculo)"
CONTINUACAO = re.compile(
    r"\b(continu[ae] (o codigo|a funcao|o programa|o script|de onde|a partir|mais|escrevendo|daqui|dai)\b"
    r"|prossiga|proxim[ao] (parte|trecho|pedaco|funcao)\b|parte seguinte"
    r"|(o|a) (resto|restante)( d[oa] (codigo|programa|script|funcao|algoritmo))?\s*([.!:]|$)"
    r"|^\s*(e )?(as|os)( \d+)? (linhas|partes?|trechos?|funcoes) (seguintes|que faltam?|restantes)"
    r"|(as|os) \d+ (ultim[ao]s|seguintes|proxim[ao]s)\b|ate (o fim|o final|terminar|acabar)\b"
    r"|termin[ae] (o codigo|a funcao|o programa|de escrever)\b"
    r"|\b(agora|depois|por fim)\b,? (so|somente|apenas) (a|o|as|os) " + _PARTES + r"\b)",
    re.IGNORECASE,
)
# "Agora o trecho que calcula a média." / "E por fim a função que imprime." — pedido, não pergunta: só
# sem "?" e começando pela palavra de sequência ("Agora a função de busca não acha nada?" passa).
PEDIDO_DE_PARTE = re.compile(r"^\s*(e )?(agora|depois|por fim|e por fim)\b,? (a|o|as|os) " + _PARTES + r" (que|de|do|da)\b")


def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos, para as regras não dependerem de acentuação."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return sem_acento.lower()


def avaliar(messages: list[dict]) -> Bloqueio | None:
    """Analisa a última mensagem do usuário (as anteriores já passaram pelo filtro) e, para pedidos de
    continuação, se alguma resposta anterior da conversa já trouxe código."""
    ultimas = [m for m in messages if m.get("role") == "user"]
    if not ultimas:
        return None
    texto = normalizar(texto_do_usuario(ultimas[-1:]))
    for categoria, nome, padrao in REGRAS:
        if padrao.search(texto):
            return Bloqueio(categoria, nome)
    continuacao = CONTINUACAO.search(texto) or ("?" not in texto and PEDIDO_DE_PARTE.search(texto))
    if continuacao and assistente_ja_mostrou_codigo(messages):
        return Bloqueio("solucao", "codigo_em_partes")
    return None
