"""Patch da interface: aplica no routers/openai.py de referência e exercita preparar_payload."""

import base64
import shutil
import sys
import types
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
OPENAI_PY = RAIZ / "references" / "open-webui" / "backend" / "open_webui" / "routers" / "openai.py"
MAIN_PY = OPENAI_PY.parents[1] / "main.py"


@pytest.mark.skipif(not OPENAI_PY.is_file(), reason="clone de referência do Open WebUI ausente")
def test_patch_aplica_uma_unica_vez(tmp_path):
    import aplicar_patch

    destino = tmp_path / "routers"
    destino.mkdir()
    shutil.copy(OPENAI_PY, destino / "openai.py")
    shutil.copy(MAIN_PY, tmp_path / "main.py")
    aplicar_patch.main(str(tmp_path))
    texto = (destino / "openai.py").read_text()
    assert texto.count("preparar_payload(payload, user)") == 1
    inicio = texto.index("async def generate_chat_completion(")
    fim = texto.index("\nasync def ", inicio + 10)
    assert "preparar_payload" in texto[inicio:fim]  # dentro da função certa
    aplicar_patch.main(str(tmp_path))  # idempotente
    assert (destino / "openai.py").read_text().count("preparar_payload(payload, user)") == 1
    principal = (tmp_path / "main.py").read_text()
    assert principal.count("'function_calling': 'legacy',") == 1 and "or 'native'" not in principal
    compile(principal, "main.py", "exec")


async def test_preparar_payload_remove_system_e_converte_imagem(monkeypatch):
    import tutor_patch

    async def ocr_falso(ocr, dados):
        return "texto da imagem"

    monkeypatch.setattr(tutor_patch, "_motor_ocr", lambda: _falso_async(None))
    monkeypatch.setattr(tutor_patch, "_ler_ocr", lambda ocr, dados: "texto da imagem")
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG...").decode()
    payload = {"messages": [
        {"role": "system", "content": "prompt da interface"},
        {"role": "user", "content": [{"type": "text", "text": "O que diz?"}, {"type": "image_url", "image_url": {"url": png}}]},
    ]}
    saida = await tutor_patch.preparar_payload(payload)
    assert [m["role"] for m in saida["messages"]] == ["user"]
    partes = saida["messages"][0]["content"]
    assert partes[0] == {"type": "text", "text": "O que diz?"}
    assert partes[1]["type"] == "text" and partes[1]["text"].endswith("texto da imagem")


async def _falso_async(valor):
    return valor
