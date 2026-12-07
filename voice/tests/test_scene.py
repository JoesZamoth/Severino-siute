"""Testes da cena de entrada anti-falso-disparo e da allowlist de apps."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word import scene  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_scene_state(tmp_path, monkeypatch):
    """Cada teste tem seu próprio timestamp de cooldown entre processos."""
    monkeypatch.setenv("SEVERINO_SCENE_STATE_FILE", str(tmp_path / "scene_last.txt"))


def impulse() -> bytes:
    data = np.zeros(512, dtype="<i2")
    data[128] = 12000
    return data.tobytes()


def quiet() -> bytes:
    return np.zeros(512, dtype="<i2").tobytes()


def noise() -> bytes:
    return np.full(512, 8000, dtype="<i2").tobytes()


def pair(detector, start):
    """Linha de base, pico, silêncio, segundo pico 300 ms depois."""
    assert detector.feed(quiet(), start + 0.00) is False
    assert detector.feed(impulse(), start + 0.05) is False
    assert detector.feed(quiet(), start + 0.08) is False
    return detector.feed(impulse(), start + 0.35)


def test_palma_dupla_exige_linha_de_base_e_cai_entre_025_e_09s():
    detector = scene.DoublePalmDetector()
    assert pair(detector, 10.0) is True

    fast = scene.DoublePalmDetector()
    assert fast.feed(quiet(), 10.0) is False
    assert fast.feed(impulse(), 10.05) is False
    assert fast.feed(quiet(), 10.08) is False
    assert fast.feed(impulse(), 10.25) is False  # 200 ms

    slow = scene.DoublePalmDetector()
    assert slow.feed(quiet(), 10.0) is False
    assert slow.feed(impulse(), 10.05) is False
    assert slow.feed(quiet(), 10.08) is False
    assert slow.feed(impulse(), 11.05) is False  # 1 s


def test_primeiro_pico_sem_silencio_anterior_nao_arma():
    detector = scene.DoublePalmDetector()
    # Sem linha de base, o primeiro estalo é descartado e não vira "primeira palma".
    assert detector.feed(impulse(), 10.00) is False
    assert detector.feed(quiet(), 10.03) is False
    assert detector.feed(impulse(), 10.30) is False
    # Agora sim, do zero: silêncio, dois picos com pausa.
    detector.reset()
    assert pair(detector, 11.00) is True


def test_ruido_continuo_e_palma_unica_nao_abrem():
    detector = scene.DoublePalmDetector()
    for moment in (10.0, 10.05, 10.10, 10.15):
        assert detector.feed(noise(), moment) is False

    single = scene.DoublePalmDetector()
    assert single.feed(quiet(), 10.0) is False
    assert single.feed(impulse(), 10.1) is False
    assert single.feed(quiet(), 11.0) is False


def test_cooldown_minimo_de_trinta_segundos():
    detector = scene.DoublePalmDetector(cooldown=30)
    assert pair(detector, 10.0) is True
    assert pair(detector, 15.0) is False   # ainda em cooldown
    assert pair(detector, 41.0) is True    # 30 s após o disparo aceito


def test_gate_de_cena_respeita_atalho_cooldown_e_suspensao(tmp_path, monkeypatch):
    gate = scene.SceneGate(cooldown=30, arm_seconds=0)
    base = gate.gate.started
    assert gate.hotkey(base + 1) is not None
    assert gate.hotkey(base + 2) is None
    assert gate.hotkey(base + 32) is None  # cooldown entre processos também vale

    # Portão novo: estado de cooldown isolado para testar só a suspensão.
    monkeypatch.setenv("SEVERINO_SCENE_STATE_FILE", str(tmp_path / "outro.txt"))
    suspended = scene.SceneGate(cooldown=0, arm_seconds=0)
    start = suspended.gate.started
    suspended.suspend(5, now=start + 100)
    assert suspended.hotkey(start + 101) is None
    assert suspended.hotkey(start + 135) is not None


def test_palmas_nao_disparam_por_padrao_e_so_com_opt_in():
    gate = scene.SceneGate(cooldown=30, arm_seconds=0)
    base = gate.gate.started
    with patch.object(scene, "CLAP_ENABLED", False):
        for offset in (0.0, 0.05, 0.08, 0.35):
            assert gate.feed(impulse() if offset in (0.05, 0.35) else quiet(),
                             base + offset) is None

    enabled = scene.SceneGate(cooldown=30, arm_seconds=0)
    start = enabled.gate.started
    with patch.object(scene, "CLAP_ENABLED", True):
        assert enabled.feed(quiet(), start + 0.0) is None
        assert enabled.feed(impulse(), start + 0.05) is None
        assert enabled.feed(quiet(), start + 0.08) is None
        trigger = enabled.feed(impulse(), start + 0.35)
    assert trigger is not None
    assert trigger.source == "palmas"
    assert trigger.phrase == "duas palmas"


def test_comando_de_voz_abre_cena_mesmo_durante_suspensao_e_loga_motivo(caplog):
    gate = scene.SceneGate(cooldown=30, arm_seconds=0)
    base = gate.gate.started
    gate.suspend(12, now=base)

    with caplog.at_level(logging.INFO, logger="severino.wake.scene"):
        trigger = gate.command("Severino, iniciar cena", now=base + 1)

    assert trigger is not None
    assert trigger.source == "voz"
    assert trigger.transcript == "Severino, iniciar cena"
    assert "motivo=voz" in caplog.text
    assert gate.command("modo trabalho", now=base + 2) is None


def test_allowlist_de_apps_ignora_o_fora_da_lista():
    def fake_resolve(name):
        key = name.strip().casefold()
        if key in {"notepad", "calc"}:
            return scene.app_catalog.AppEntry(key, Path(f"C:\\Apps\\{key}.exe"), "exe"), None
        return None, "não encontrado"

    with patch.object(scene.app_catalog, "resolve", side_effect=fake_resolve):
        names = scene.allowed_apps("notepad, calc;evil.exe;C:\\Windows\\System32\\cmd.exe")
        assert names == ["notepad", "calc"]
        assert scene.allowed_apps("all") == []
        assert scene.allowed_apps("none") == []
        assert scene.allowed_apps("NONE") == []
        assert scene.allowed_apps("") == []
        with patch.dict("os.environ", {}, clear=True):
            assert scene.allowed_apps() == []


class FakeResponse:
    status_code = 200
    content = b"RIFFfake-wave"

    def json(self):
        return {}


class FakeClient:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json, timeout))
        return FakeResponse()


def test_saudacao_vai_para_o_servico_de_voz_local():
    client = FakeClient()
    with patch.object(scene, "play_audio", return_value=True) as play:
        assert scene.greet(client, text="Bom, chefia.") is True
    url, payload, _timeout = client.calls[0]
    assert url.endswith("/speak")
    assert payload == {"text": "Bom, chefia."}
    play.assert_called_once_with(b"RIFFfake-wave")


def test_run_scene_fala_e_abre_somente_apps_permitidos():
    trigger = scene.Trigger(
        source="atalho", phrase="ctrl+alt+e", transcript="", timestamp=123.0,
    )
    with patch.object(scene, "greet", return_value=True) as greet, \
         patch.object(scene, "open_apps", return_value=["notepad.exe"]) as open_apps:
        result = scene.run_scene(trigger)

    greet.assert_called_once()
    open_apps.assert_called_once()
    assert result == {
        "origem": "atalho", "frase": "ctrl+alt+e", "saudacao": True,
        "apps": ["notepad.exe"], "timestamp": 123.0,
    }
