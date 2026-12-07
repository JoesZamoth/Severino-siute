"""Testes do wake word: frases, normalização, cooldown e ordem do fluxo."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word import cli, feedback, phrases  # noqa: E402
from wake_word.detector import WakeDetector  # noqa: E402

PHRASES = [
    "ativar estação",
    "ativar a estação",
    "ativa estação",
    "ô severino",
    "o severino",
    "severino",
    "cadê o severino",
    "cade o severino",
]


@pytest.mark.parametrize("phrase", PHRASES)
def test_todas_as_frases_acordam(phrase):
    assert phrases.match_wake(phrase) is not None


def test_normalizacao_aceita_maiusculas_e_pontuacao():
    assert phrases.match_wake("Ô SEVERINO, faz tal coisa!") is not None
    assert phrases.match_wake("Cadê o Severino?") is not None
    assert phrases.match_wake("severino") is not None
    assert phrases.match_wake("ATIVAR ESTACAO, lista os projetos!") is not None
    assert phrases.match_wake("terceirino") is None
    assert phrases.match_wake("bom dia") is None
    assert phrases.match_wake("desativar estação") is None


def test_cooldown_evita_disparo_duplo():
    detector = WakeDetector(on_wake=lambda event: None)
    first = detector._consume("ô severino")
    second = detector._consume("severino de novo")
    assert first is not None
    assert second is None


def test_bip_e_wav_valido():
    payload = feedback.generate_beep()
    assert payload[:4] == b"RIFF"
    assert payload[8:12] == b"WAVE"
    assert len(payload) > 1000


def test_fluxo_bip_antes_da_gravacao_e_do_post():
    order = []

    class FakeRecording:
        audio = b"\x00\x01" * 2000
        duration = 1.0
        reason = "silencio"

    def fake_feedback():
        order.append("bip")
        return "bip-interno"

    def fake_record():
        order.append("gravar")
        return FakeRecording()

    def fake_transcribe(pcm):
        order.append("transcrever")
        return "ô severino, lista os projetos"

    def fake_call(message):
        order.append("post")
        return "Feito, chefia."

    def fake_notify(message):
        order.append("hud")
        return True

    with patch.object(cli, "play_feedback", side_effect=fake_feedback), \
         patch.object(cli, "record_command", side_effect=fake_record), \
         patch.object(cli, "transcribe_command", side_effect=fake_transcribe), \
         patch.object(cli, "call_assistant", side_effect=fake_call), \
         patch.object(cli, "notify_hud", side_effect=fake_notify), \
         patch.object(cli, "notify_hud_async", side_effect=fake_notify), \
         patch.object(cli, "speak", return_value=False):
        event = cli.WakeEvent(phrase="o severino", transcript="ô severino", timestamp=0.0)
        cli.on_wake(event)

    assert order == ["hud", "bip", "gravar", "transcrever", "post"]


def test_notify_hud_usa_rota_local_e_token():
    response = type("Response", (), {"status_code": 200})()
    with patch.object(cli.httpx, "post", return_value=response) as post, \
         patch.object(cli, "HUD_URL", "https://127.0.0.1:8765"), \
         patch.object(cli, "HUD_TOKEN", "token-interno"):
        assert cli.notify_hud() is True

    args, kwargs = post.call_args
    assert args[0] == "https://127.0.0.1:8765/api/comando"
    assert kwargs["headers"]["X-Severino-Token"] == "token-interno"
    assert kwargs["json"] == {"text": "ativar estação", "speak": False}
    assert kwargs["verify"] is False


def test_notify_hud_sem_token_e_com_hud_fora_do_ar():
    response = type("Response", (), {"status_code": 200})()
    with patch.object(cli.httpx, "post", return_value=response) as post, \
         patch.object(cli, "HUD_TOKEN", ""):
        assert cli.notify_hud("ativar estação") is True
    assert "X-Severino-Token" not in post.call_args.kwargs["headers"]

    with patch.object(cli.httpx, "post", side_effect=OSError("offline")):
        assert cli.notify_hud() is False
