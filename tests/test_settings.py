"""Testes iniciais da configuração do gateway.

Nenhum teste lê o .env real: cada um passa _env_file=None (só variáveis
de ambiente) ou aponta para um arquivo temporário.
"""

import pytest
from pydantic import ValidationError

from gateway.settings import PROJECT_ROOT, Settings

REQUIRED = {
    "LLM_BASE_URL": "https://llm.example/v1",
    "LLM_API_KEY": "chave-de-teste",
    "LLM_MODEL": "modelo-principal",
}


@pytest.fixture
def env(monkeypatch):
    """Define as variáveis obrigatórias e devolve o monkeypatch para ajustes."""
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def test_defaults(env):
    s = Settings(_env_file=None)
    assert s.max_code_lines == 3
    assert s.max_context_tokens == 32768
    assert s.max_concurrent_requests == 8
    assert s.queue_policy == "fifo"
    assert s.cache_similarity_threshold == 0.9


def test_project_root_is_repository_root():
    assert (PROJECT_ROOT / "pyproject.toml").is_file()


def test_relative_paths_resolve_from_project_root(env):
    s = Settings(_env_file=None)
    assert s.llm_ca_cert_path == PROJECT_ROOT / "fullchain.pem"
    assert s.metrics_csv_path == PROJECT_ROOT / "data" / "metricas.csv"


def test_absolute_paths_are_kept(env, tmp_path):
    env.setenv("AUDIT_LOG_PATH", str(tmp_path / "log.txt"))
    assert Settings(_env_file=None).audit_log_path == tmp_path / "log.txt"


def test_api_key_is_hidden(env):
    s = Settings(_env_file=None)
    assert "chave-de-teste" not in repr(s)
    assert s.llm_api_key.get_secret_value() == "chave-de-teste"


def test_base_url_keeps_path(env):
    assert str(Settings(_env_file=None).llm_base_url) == "https://llm.example/v1"


@pytest.mark.parametrize("missing", list(REQUIRED))
def test_required_fields(env, missing):
    env.delenv(missing)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("QUEUE_POLICY", "lifo"),
        ("MAX_CODE_LINES", "-1"),
        ("MAX_CONCURRENT_REQUESTS", "0"),
        ("CACHE_SIMILARITY_THRESHOLD", "1.5"),
        ("GATEWAY_PORT", "70000"),
        ("LLM_BASE_URL", "nao-e-url"),
        ("LLM_API_KEY", ""),
    ],
)
def test_invalid_values(env, name, value):
    env.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_env_example_is_valid(monkeypatch):
    """O .env.example precisa sempre carregar sem erro."""
    for name in REQUIRED:
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=PROJECT_ROOT / ".env.example")
    assert s.llm_model == "replace-with-the-model-id"
    assert s.max_code_lines == 3


def test_old_n_variable_is_ignored(env):
    env.setenv("N", "5")
    s = Settings(_env_file=None)
    assert s.max_code_lines == 3
    assert not hasattr(s, "n")
