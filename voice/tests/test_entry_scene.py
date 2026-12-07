"""Testes da cena de entrada (wake/palmas) e do gatilho de briefing."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word import cli, entry  # noqa: E402
from wake_word.entry import ClapDetector, EntryGate  # noqa: E402


def impulse() -> bytes:
    """Pico curto: 512 amostras, uma única amostra forte."""
    data = np.zeros(512, dtype="<i2")
    data[128] = 12000
    return data.tobytes()


def quiet() -> bytes:
    return np.zeros(512, dtype="<i2").tobytes()


def noise() -> bytes:
    """Ruído sustentado: RMS alto, sem característica de estalo."""
    data = np.full(512, 8000, dtype="<i2")
    return data.tobytes()


def test_par_de_palmas_e_aceito_com_silencio_entre_elas():
    detector = ClapDetector(cooldown=0)
    assert detector.feed(impulse(), 10.00) is False
    assert detector.feed(quiet(), 10.03) is False
    assert detector.feed(impulse(), 10.25) is True


def test_palma_unica_e_ruido_continuo_nao_disparam():
    single = ClapDetector(cooldown=0)
    assert single.feed(impulse(), 10.00) is False
    assert single.feed(quiet(), 11.00) is False
    assert single.feed(impulse(), 12.00) is False

    continuous = ClapDetector(cooldown=0)
    for moment in (10.00, 10.02, 10.04, 10.06, 10.08):
        assert continuous.feed(noise(), moment) is False


def test_palmas_muito_proximas_ou_muito_afastadas_nao_disparam():
    fast = ClapDetector(cooldown=0)
    fast.feed(impulse(), 10.00)
    fast.feed(quiet(), 10.01)
    assert fast.feed(impulse(), 10.05) is False  # < 120 ms

    slow = ClapDetector(cooldown=0)
    slow.feed(impulse(), 10.00)
    slow.feed(quiet(), 10.05)
    assert slow.feed(impulse(), 11.00) is False  # > 550 ms


def test_portao_respeita_armado_cooldown_e_suspensao():
    gate = EntryGate(cooldown=3, arm_seconds=2)
    assert gate.accept("palmas", "duas palmas", now=gate.started + 1) is None

    first = gate.accept("palmas", "duas palmas", now=gate.started + 2.1)
    assert first is not None
    assert gate.accept("palmas", "duas palmas", now=gate.started + 2.2) is None
    assert gate.accept("palmas", "duas palmas", now=gate.started + 6) is not None

    speaking = EntryGate(cooldown=0, arm_seconds=0)
    base = speaking.started
    speaking.suspend(5, now=base + 100)
    assert speaking.accept("palmas", "duas palmas", now=base + 101) is None
    assert speaking.accept("palmas", "duas palmas", now=base + 106) is not None


def test_feed_clap_devolve_trigger_e_respeita_cooldown():
    gate = EntryGate(cooldown=5, arm_seconds=0, clap=ClapDetector(cooldown=0))
    base = gate.started
    with patch.object(entry, "CLAP_ENABLED", True):
        assert gate.feed_clap(impulse(), base + 0.00) is None
        assert gate.feed_clap(quiet(), base + 0.03) is None
        trigger = gate.feed_clap(impulse(), base + 0.25)
        assert trigger is not None
        assert trigger.source == "palmas"

        gate.clap.reset()
        gate.feed_clap(impulse(), base + 1.00)
        gate.feed_clap(quiet(), base + 1.03)
        assert gate.feed_clap(impulse(), base + 1.25) is None


def test_palmas_ignoradas_por_padrao_no_portao_legado():
    gate = EntryGate(cooldown=0, arm_seconds=0, clap=ClapDetector(cooldown=0))
    with patch.object(entry, "CLAP_ENABLED", False):
        assert gate.feed_clap(impulse(), gate.started + 0.0) is None
        assert gate.feed_clap(quiet(), gate.started + 0.03) is None
        assert gate.feed_clap(impulse(), gate.started + 0.25) is None


def test_comando_de_voz_explicito_reconhece_cena():
    assert cli.wants_scene("Severino, iniciar cena") is True
    assert cli.wants_scene("severino modo trabalho") is True
    assert cli.wants_scene("Lista os projetos") is False


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


def test_bom_dia_vai_direto_ao_briefing_local(monkeypatch):
    monkeypatch.setattr(cli, "PC_URL", "http://127.0.0.1:8003", raising=False)
    monkeypatch.setattr(cli, "PC_TOKEN", "token-local", raising=False)
    cli.HISTORY.clear()

    with patch.object(cli.httpx, "get", return_value=FakeResponse(
        {"resumo": "Bom dia, chefia. Sem tarefas abertas."}
    )) as get, patch.object(cli.httpx, "post") as post:
        reply = cli.call_assistant("Bom dia, Severino")

    assert reply == "Bom dia, chefia. Sem tarefas abertas."
    assert get.call_args.args[0].endswith("/api/briefing")
    post.assert_not_called()
    assert cli.HISTORY[-1]["role"] == "assistant"


def test_comando_normal_continua_indo_ao_modelo(monkeypatch):
    monkeypatch.setattr(cli, "PC_URL", "http://127.0.0.1:8003", raising=False)
    monkeypatch.setattr(cli, "PC_TOKEN", "token-local", raising=False)

    with patch.object(cli.httpx, "get") as get, patch.object(cli.httpx, "post", return_value=FakeResponse(
        {"reply": "Feito, chefia."}
    )) as post:
        reply = cli.call_assistant("Lista os projetos")

    assert reply == "Feito, chefia."
    get.assert_not_called()
    assert post.call_args.args[0].endswith("/api/chat")
