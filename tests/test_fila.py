import asyncio

from tutor.fila import Fila


async def test_fifo_respeita_ordem_de_chegada():
    fila = Fila(vagas=1, politica="fifo")
    ordem: list[str] = []

    async def pedido(id, prioridade):
        await fila.entrar(id, prioridade)
        ordem.append(id)
        await asyncio.sleep(0.01)
        fila.sair(id)

    await fila.entrar("a")
    tarefas = [asyncio.create_task(pedido("b", 1)), asyncio.create_task(pedido("c", 0))]
    await asyncio.sleep(0.01)
    assert fila.esperando == 2 and fila.em_andamento == 1
    fila.sair("a")
    await asyncio.gather(*tarefas)
    assert ordem == ["b", "c"]


async def test_priority_atende_menor_numero_primeiro():
    fila = Fila(vagas=1, politica="priority")
    ordem: list[str] = []

    async def pedido(id, prioridade):
        await fila.entrar(id, prioridade)
        ordem.append(id)
        fila.sair(id)

    await fila.entrar("a")
    tarefas = [asyncio.create_task(pedido("longa", 1)), asyncio.create_task(pedido("curta", 0))]
    await asyncio.sleep(0.01)
    fila.sair("a")
    await asyncio.gather(*tarefas)
    assert ordem == ["curta", "longa"]


async def test_desistencia_na_espera_nao_prende_a_fila():
    fila = Fila(vagas=1)
    await fila.entrar("a")
    tarefa = asyncio.create_task(fila.entrar("b"))
    await asyncio.sleep(0.01)
    tarefa.cancel()
    await asyncio.sleep(0.01)
    assert fila.esperando == 0
    fila.sair("a")
    assert await fila.entrar("c") == 0.0


async def test_vaga_abandonada_e_liberada():
    fila = Fila(vagas=1, tempo_maximo=0.0)
    await fila.entrar("a")
    await asyncio.sleep(0.001)
    assert await fila.entrar("b") == 0.0  # "a" passou do tempo e foi liberada
