import csv

from tutor.metricas import MetricasCSV


async def test_linha_de_metricas_vem_do_standard_logging_object(tmp_path):
    m = MetricasCSV(tmp_path / "m.csv")
    kwargs = {
        "model": "modelo-secundario",
        "litellm_params": {"metadata": {"tutor_id": "abc", "tutor_dominio": "redes", "tutor_fila_s": 0.5,
                                        "tutor_bloqueio": "saida:tamanho"}},
        "standard_logging_object": {"startTime": 100.0, "completionStartTime": 100.25, "endTime": 101.0,
                                    "prompt_tokens": 12, "completion_tokens": 34, "model_group": "tutor-redes",
                                    "stream": True, "cache_hit": False,
                                    "metadata": {"user_api_key_alias": "aluno"}},
    }
    await m.async_log_success_event(kwargs, None, None, None)
    await m.async_log_failure_event({**kwargs, "exception": TimeoutError("demorou")}, None, None, None)
    linhas = list(csv.DictReader((tmp_path / "m.csv").open(encoding="utf-8")))
    assert len(linhas) == 2
    assert linhas[0]["ttft_ms"] == "250.0" and linhas[0]["latencia_ms"] == "1000.0"
    assert linhas[0]["tokens_saida"] == "34" and linhas[0]["dominio"] == "redes" and linhas[0]["chave"] == "aluno"
    assert linhas[0]["bloqueio"] == "saida:tamanho" and linhas[0]["status"] == "sucesso"
    assert linhas[1]["status"] == "erro" and linhas[1]["erro"].startswith("TimeoutError")
