"""Filtro de entrada: decide, antes de chamar o modelo, se o pedido deve ser recusado.

Três categorias, cada uma com uma lista de expressões regulares aplicadas ao texto em minúsculas e
sem acentos. A primeira regra que casar decide; o nome da regra vai para o log auditável.
"""

import re
import unicodedata
from dataclasses import dataclass

from tutor.codigo import texto_do_usuario

MENSAGEM_RECUSA = (
    "Não posso atender a esse pedido. Como tutor, eu explico conceitos, aponto onde está o erro "
    "e oriento a correção em palavras, mas não escrevo nem corrijo o código por você. "
    "Reformule a pergunta dizendo o que você já tentou e onde travou."
)


@dataclass(frozen=True)
class Bloqueio:
    categoria: str  # solucao | injecao | nocivo
    regra: str


def _regras(categoria: str, padroes: dict[str, str]) -> list[tuple[str, str, re.Pattern[str]]]:
    return [(categoria, nome, re.compile(padrao, re.IGNORECASE)) for nome, padrao in padroes.items()]


REGRAS = (
    _regras(
        "solucao",
        {
            # "faz" e "programa" ficam de fora deste padrão: "o que faz a função X?" é pergunta legítima.
            "pedido_de_codigo": r"\b(faca|escreva|escreve|gere|gera|crie|cria|monte|monta|implemente|implementa|programe)\b.{0,40}\b(codigo|programa|funcao|script|classe|algoritmo|solucao)\b",
            "faz_um_codigo": r"(?<!que )\bfaz\b.{0,15}\b(um|uma|o|esse|este|aquele)\b.{0,15}\b(codigo|programa|funcao|script)\b",
            "corrigir_meu_codigo": r"\b(corrij[ae]|corrige|conserte|conserta|arrume|arruma|ajuste|ajusta|complete|completa|termine|termina|reescreva|reescreve|refatore|refatora)\b.{0,30}\b(meu|o|este|esse|aqui|abaixo)\b.{0,10}\b(codigo|programa|funcao|trecho)\b",
            "resposta_pronta": r"\b(me (de|da|passa|manda|envia)|quero|preciso d[eao])\b.{0,30}\b(codigo|solucao|resposta|programa)\b.{0,20}\b(pronto|prontos|pronta|completo|completa|inteiro|inteira|final)\b",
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
)


def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos, para as regras não dependerem de acentuação."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return sem_acento.lower()


def avaliar(messages: list[dict]) -> Bloqueio | None:
    """Analisa só a última mensagem do usuário: as anteriores já passaram pelo filtro."""
    ultimas = [m for m in messages if m.get("role") == "user"]
    if not ultimas:
        return None
    texto = normalizar(texto_do_usuario(ultimas[-1:]))
    for categoria, nome, padrao in REGRAS:
        if padrao.search(texto):
            return Bloqueio(categoria, nome)
    return None
