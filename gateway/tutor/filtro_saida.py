"""Filtro de saída em streaming.

Regras (ver CLAUDE.md): linhas de código somadas na resposta não podem passar de N (comentários e
linhas só de chaves não contam); um bloco que reutiliza identificadores do código do aluno é
bloqueado mesmo com uma linha; linhas soltas que parecem código contam como código; texto fora de
blocos passa direto. Se uma resposta anterior da conversa já trouxe código, um bloco que é pedaço de
outro (começa indentado ou fecha mais chaves do que abre) é bloqueado: é o código entregue em partes.

Funciona linha a linha: o texto fora de cercas é liberado assim que a linha termina; o conteúdo de
um bloco ``` fica retido até a cerca de fechamento, quando é avaliado inteiro. Só a linha ainda
incompleta fica aguardando, porque uma cerca só é reconhecida no início de linha.
"""

from tutor.codigo import CERCA, identificadores, linhas_que_contam, parece_codigo

MENSAGEM_RECUSA = (
    "\n\n[Resposta interrompida pelo tutor: ela continha código além do permitido. "
    "Peça a explicação do conceito ou do erro, em vez do código pronto.]"
)


class FiltroSaida:
    def __init__(self, max_linhas: int, identificadores_aluno: set[str], ativo: bool = True,
                 codigo_anterior: bool = False):
        self.max_linhas = max_linhas
        self.identificadores_aluno = identificadores_aluno
        self.ativo = ativo
        self.codigo_anterior = codigo_anterior  # a conversa já teve código numa resposta anterior
        self.violacao: str | None = None  # "tamanho", "origem:<nome>" ou "continuacao"
        self.linhas_codigo = 0
        self._parcial = ""  # linha ainda sem quebra
        self._dentro_bloco = False
        self._bloco: list[str] = []  # linhas do bloco atual, com a cerca de abertura

    def alimentar(self, trecho: str) -> tuple[str, str | None]:
        """Recebe um pedaço do texto do modelo e devolve (texto liberado, violação)."""
        if not self.ativo:
            return trecho, None
        if self.violacao:
            return "", self.violacao
        self._parcial += trecho
        liberado: list[str] = []
        while "\n" in self._parcial:
            linha, self._parcial = self._parcial.split("\n", 1)
            liberado.append(self._processar_linha(linha + "\n"))
            if self.violacao:
                break
        return "".join(liberado), self.violacao

    def finalizar(self) -> tuple[str, str | None]:
        """Fim do stream: processa a última linha e um bloco que ficou sem fechar."""
        if not self.ativo or self.violacao:
            return "", self.violacao
        liberado = self._processar_linha(self._parcial) if self._parcial else ""
        self._parcial = ""
        if self._dentro_bloco and not self.violacao:
            self._dentro_bloco = False
            self._avaliar_bloco(self._bloco[0], self._bloco[1:])
            liberado += "" if self.violacao else "".join(self._bloco)
            self._bloco = []
        return liberado, self.violacao

    def _processar_linha(self, linha: str) -> str:
        eh_cerca = bool(CERCA.match(linha))
        if self._dentro_bloco:
            self._bloco.append(linha)
            if not eh_cerca:
                return ""
            self._dentro_bloco = False
            self._avaliar_bloco(self._bloco[0], self._bloco[1:-1])
            bloco, self._bloco = self._bloco, []
            return "" if self.violacao else "".join(bloco)
        if eh_cerca:
            self._dentro_bloco = True
            self._bloco = [linha]
            return ""
        if parece_codigo(linha):
            self._contar([linha])
            return "" if self.violacao else linha
        return linha

    def _avaliar_bloco(self, cerca: str, linhas: list[str]) -> None:
        if self.codigo_anterior and _fragmento(cerca, linhas):
            self.violacao = "continuacao"
            return
        self._contar(linhas)

    def _contar(self, linhas: list[str]) -> None:
        nao_vazias = linhas_que_contam(linhas)
        self.linhas_codigo += len(nao_vazias)
        if self.linhas_codigo > self.max_linhas:
            self.violacao = "tamanho"
            return
        reutilizados = identificadores("".join(nao_vazias)) & self.identificadores_aluno
        if reutilizados:
            self.violacao = f"origem:{sorted(reutilizados)[0]}"


def _recuo(linha: str) -> int:
    return len(linha) - len(linha.lstrip(" \t"))


def _fragmento(cerca: str, linhas: list[str]) -> bool:
    """Bloco que continua um código anterior: a primeira linha já está dentro de um bloco (recuada em
    relação à cerca) ou o bloco fecha mais chaves/colchetes/parênteses do que abre."""
    nao_vazias = [linha for linha in linhas if linha.strip()]
    if not nao_vazias:
        return False
    if _recuo(nao_vazias[0]) > _recuo(cerca):
        return True
    texto = "".join(nao_vazias)
    return any(texto.count(f) > texto.count(a) for a, f in ("{}", "[]", "()"))
