"""Ativação da estação: intent, resultado e rotina limpa da tela inicial."""

import pytest

from app.config import Config
from app.logbus import LogBus
from app.services.voice_assistant import CommandWorker, classify_intent
from app.widgets.hud_window import HudWindow


PHRASES = (
    "ativar estação",
    "ATIVAR ESTACAO, chefia!",
    "ativa estação",
    "ativar a estação",
    "severino ativar",
    "ativar severino",
    "modo comando",
    "tela inicial",
)


@pytest.mark.parametrize("phrase", PHRASES)
def test_classify_intent_ativar_estacao(phrase):
    assert classify_intent(phrase)[0] == "ativar_estacao"


def test_desativar_estacao_nao_e_ativacao():
    assert classify_intent("desativar estação")[0] != "ativar_estacao"


def _result(config, phrase):
    worker = CommandWorker(config, phrase, {})
    captured = {}
    worker.ready.connect(captured.update)
    worker.run()
    return captured


def test_worker_nao_pede_fly_to_nem_overlay():
    result = _result(Config(), "ativar estação")
    assert result["intent"] == "ativar_estacao"
    assert result["ok"] is True
    assert result.get("place") is None
    assert result.get("overlay") is None
    assert "tela inicial" in result["text"].lower()


@pytest.fixture
def window(qapp):
    config = Config()
    config.set("mobile.enabled", False)
    config.set("voice.enabled", False)
    # O teste controla o tamanho; fullscreen/maximizar do config.json competiria
    # com o resize e deixaria a janela em estado diferente do solicitado.
    config.set("window.start_fullscreen", False)
    config.set("window.start_maximized", False)
    widget = HudWindow(config, LogBus())
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_rotina_limpa_volta_a_tela_inicial(window):
    entries = []
    statuses = []
    window.bus.entry.connect(lambda key, message, level: entries.append((key, message)))
    window.bus.status.connect(lambda key, value: statuses.append((key, value)))

    window.tabs.setCurrentIndex(1)
    window.overlay.show_at("globo", window._overlay_data(), tab=0)
    window.globe.fly_to(-23.55, -46.63, "São Paulo", "alvo de teste")
    assert window.overlay.is_open()
    assert window.globe.last_target()

    window._on_voice_answer(_result(window.config, "ativar estação"))

    assert window.tabs.currentIndex() == 0
    assert not window.overlay.is_open()
    assert window.globe.last_target() == {}
    assert ("VIEW", "estação ativada · tela inicial") in entries
    assert ("VIEW", "INICIAL") in statuses
