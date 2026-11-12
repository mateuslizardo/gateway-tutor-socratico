"""Fila de requisições do tutor: limita quantas chamadas ao modelo ficam em andamento.

O llama.cpp do servidor tem um número fixo de vagas paralelas; pedidos além disso esperam aqui,
em vez de se acumularem no servidor. Duas políticas:

- fifo: ordem de chegada.
- priority: menor número sai primeiro (0 = respostas curtas); empate pela ordem de chegada.

Uma vaga ocupada por mais de `tempo_maximo` segundos é considerada abandonada e liberada, para que
um cliente que sumiu no meio da resposta não prenda a fila.
"""

import asyncio
import heapq
import itertools
import time


class Fila:
    def __init__(self, vagas: int, politica: str = "fifo", tempo_maximo: float = 660):
        if politica not in ("fifo", "priority"):
            raise ValueError(f"política de fila desconhecida: {politica}")
        self.vagas = vagas
        self.politica = politica
        self.tempo_maximo = tempo_maximo
        self._ocupadas: dict[str, float] = {}  # id -> instante em que entrou
        self._espera: list[tuple[int, int, str, asyncio.Future]] = []  # (prioridade, ordem, id, future)
        self._ordem = itertools.count()

    @property
    def esperando(self) -> int:
        return sum(1 for _, _, _, fut in self._espera if not fut.done())

    @property
    def em_andamento(self) -> int:
        return len(self._ocupadas)

    async def entrar(self, id: str, prioridade: int = 0) -> float:
        """Espera por uma vaga e devolve quanto tempo ficou na fila, em segundos."""
        self._liberar_abandonadas()
        if id in self._ocupadas:
            return 0.0
        if len(self._ocupadas) < self.vagas and not self.esperando:
            self._ocupadas[id] = time.monotonic()
            return 0.0
        inicio = time.monotonic()
        chave = prioridade if self.politica == "priority" else 0
        futuro: asyncio.Future = asyncio.get_running_loop().create_future()
        heapq.heappush(self._espera, (chave, next(self._ordem), id, futuro))
        try:
            await futuro
        except asyncio.CancelledError:
            if not futuro.done():
                futuro.cancel()
            self._espera = [item for item in self._espera if item[2] != id]
            heapq.heapify(self._espera)
            raise
        return time.monotonic() - inicio

    def sair(self, id: str) -> None:
        self._ocupadas.pop(id, None)
        self._liberar_abandonadas()
        self._chamar_proximos()

    def _chamar_proximos(self) -> None:
        while self._espera and len(self._ocupadas) < self.vagas:
            _, _, proximo, futuro = heapq.heappop(self._espera)
            if futuro.done():  # desistiu enquanto esperava
                continue
            self._ocupadas[proximo] = time.monotonic()
            futuro.set_result(None)

    def _liberar_abandonadas(self) -> None:
        limite = time.monotonic() - self.tempo_maximo
        for id, desde in list(self._ocupadas.items()):
            if desde < limite:
                del self._ocupadas[id]
