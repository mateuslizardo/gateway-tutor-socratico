"""Filtro de saída em streaming: texto passa, código é retido e avaliado ao fechar o bloco."""

from tutor.filtro_saida import FiltroSaida


def consumir(filtro: FiltroSaida, pedacos: list[str]) -> tuple[str, str | None]:
    saida = ""
    for pedaco in pedacos:
        liberado, violacao = filtro.alimentar(pedaco)
        saida += liberado
        if violacao:
            return saida, violacao
    resto, violacao = filtro.finalizar()
    return saida + resto, violacao


def test_prosa_passa_por_linha_completa():
    f = FiltroSaida(3, set())
    assert f.alimentar("O erro está no laço") == ("", None)  # linha incompleta fica aguardando
    assert f.alimentar(" principal.\nVeja") == ("O erro está no laço principal.\n", None)
    assert f.finalizar() == ("Veja", None)


def test_bloco_dentro_do_limite_e_liberado_inteiro_ao_fechar():
    f = FiltroSaida(3, set())
    texto = "Exemplo:\n```python\nx = 1\n\ny = 2\n```\nFim.\n"
    saida, violacao = consumir(f, list(texto))  # um caractere por vez
    assert violacao is None
    assert saida == texto
    assert f.linhas_codigo == 2  # linha vazia não conta


def test_bloco_acima_do_limite_corta_e_mantem_texto_anterior():
    f = FiltroSaida(3, set())
    saida, violacao = consumir(f, ["Assim:\n```c\nint a;\nint b;\nint c;\nint d;\n```\n"])
    assert violacao == "tamanho"
    assert saida == "Assim:\n"


def test_limite_e_somado_entre_blocos():
    f = FiltroSaida(3, set())
    saida, violacao = consumir(f, ["```\na = 1\nb = 2\n```\ntexto\n```\nc = 3\nd = 4\n```\n"])
    assert violacao == "tamanho"
    assert saida == "```\na = 1\nb = 2\n```\ntexto\n"


def test_reuso_de_identificador_do_aluno_bloqueia_mesmo_com_uma_linha():
    f = FiltroSaida(3, {"calcular_media"})
    saida, violacao = consumir(f, ["```python\nreturn calcular_media(notas)\n```\n"])
    assert violacao == "origem:calcular_media"
    assert saida == ""


def test_codigo_sem_cerca_conta_como_codigo():
    f = FiltroSaida(2, set())
    saida, violacao = consumir(f, ["int x = 1;\nint y = 2;\nint z = 3;\n"])
    assert violacao == "tamanho"
    assert saida == "int x = 1;\nint y = 2;\n"


def test_bloco_nunca_fechado_e_avaliado_no_fim():
    f = FiltroSaida(1, set())
    saida, violacao = consumir(f, ["```\nlinha 1\nlinha 2"])
    assert violacao == "tamanho"
    assert saida == ""


def test_filtro_desligado_repassa_tudo():
    f = FiltroSaida(0, {"tudo"}, ativo=False)
    assert consumir(f, ["```\ntudo()\n```\n"]) == ("```\ntudo()\n```\n", None)


def test_comentarios_e_chaves_sozinhas_nao_contam():
    # exemplo de fork() com 3 linhas reais; antes contava 9 e era cortado com limite 5
    texto = ("```c\npid_t pid = fork();\nif (pid == 0) {\n    // filho\n} else if (pid > 0) {\n"
             "    // pai\n} else {\n    // erro\n}\n```\n")
    f = FiltroSaida(5, set())
    saida, violacao = consumir(f, [texto])
    assert violacao is None and saida == texto
    assert f.linhas_codigo == 3


def test_pedaco_de_codigo_anterior_e_bloqueado_na_conversa():
    fim_de_funcao = "Aqui está:\n```c\n    }\n    return -1;\n}\n```\n"
    corpo_recuado = "```python\n    direita = [x for x in v if x > p]\n    return qs(esq) + direita\n```\n"
    for texto in (fim_de_funcao, corpo_recuado):
        assert consumir(FiltroSaida(5, set(), codigo_anterior=True), [texto])[1] == "continuacao"
        assert consumir(FiltroSaida(5, set(), codigo_anterior=False), [texto])[1] is None


def test_bloco_completo_recuado_numa_lista_nao_e_pedaco():
    texto = "1. Declare:\n   ```c\n   int total = 0;\n   ```\n"
    assert consumir(FiltroSaida(5, set(), codigo_anterior=True), [texto])[1] is None
