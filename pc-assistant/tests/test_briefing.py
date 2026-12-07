"""Testes do briefing matinal e do modo didático do operador."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

os.environ.setdefault("SEVERINO_PC_DATA_DIR", tempfile.mkdtemp(prefix="severino-briefing-test-"))

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import briefing, main, memory, ollama, prompt  # noqa: E402

memory.init()
client = TestClient(main.app)
TOKEN = main.PC_TOKEN


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


def test_briefing_usa_memoria_e_status_existente():
    memory.add_task("revisar contrato da Acme")
    memory.add_reminder("chamar cliente", "2026-11-25T14:00:00")

    data = briefing.build(datetime(2026, 11, 25, 8, 30))

    assert data["periodo"] == "manhã"
    assert data["saudacao"] == "Bom dia, chefia."
    assert "revisar contrato da Acme" in data["resumo"]
    assert "chamar cliente" in data["resumo"]
    assert data["fonte"].startswith("memória local")
    assert len(data["resumo"]) < 900
    assert "nenhuma" in data["resumo"]


def test_briefing_sem_tarefas_e_honesto():
    data = briefing.build(datetime(2026, 11, 25, 13, 0))
    assert data["periodo"] == "tarde"
    assert data["saudacao"] == "Boa tarde, chefia."
    if not data["tarefas"]:
        assert "Sem tarefas abertas" in data["resumo"]


def test_endpoint_de_briefing_exige_token_local():
    assert client.get("/api/briefing").status_code == 403

    response = client.get("/api/briefing", headers={"X-Severino-Token": TOKEN})
    assert response.status_code == 200
    assert response.json()["resumo"]


def test_didatico_da_frase_chega_ao_prompt_da_estacao():
    calls = []

    def fake_post(url, json=None, timeout=None, **kwargs):
        calls.append(json)
        return FakeResponse({"message": {"content": "Feito, chefia.", "tool_calls": []}})

    with patch.object(ollama.httpx, "post", side_effect=fake_post):
        response = client.post(
            "/api/chat",
            headers={"X-Severino-Token": TOKEN},
            json={"message": "Me explica como funciona a memória"},
        )

    assert response.status_code == 200
    assert response.json()["didatico"] is True
    assert "MODO DIDÁTICO" in calls[0]["messages"][0]["content"]
    assert prompt.is_didactic("Me explica") is True
    assert prompt.is_didactic("Abre o notepad") is False
