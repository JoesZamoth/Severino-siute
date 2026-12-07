"""Testes puros do parser de atalhos — sem registrar hotkey nem abrir janelas."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hotkey  # noqa: E402


def test_parse_hotkey_ctrl_shift_alt_s():
    mods, vk = hotkey.parse_hotkey("ctrl+shift+alt+s")
    assert mods & hotkey.MOD_CONTROL
    assert mods & hotkey.MOD_SHIFT
    assert mods & hotkey.MOD_ALT
    assert mods & hotkey.MOD_NOREPEAT
    assert vk == 0x53


def test_parse_hotkey_invalido():
    assert hotkey.parse_hotkey("ctrl+inexistente") == (None, None)
    assert hotkey.parse_hotkey("") == (None, None)


def test_canonical_e_deterministica():
    assert hotkey.canonical("ctrl+shift+alt+s") == "ctrl+alt+shift+s"
    assert hotkey.canonical("ctrl+shift+alt+s") == hotkey.canonical("alt+ctrl+shift+s")


def test_parse_hotkey_cena_ctrl_alt_e():
    mods, vk = hotkey.parse_hotkey("ctrl+alt+e")
    assert mods & hotkey.MOD_CONTROL
    assert mods & hotkey.MOD_ALT
    assert vk == 0x45


def test_padroes_padrao_nao_colidem():
    pc = [hotkey.canonical(x) for x in "ctrl+shift+alt+s|ctrl+alt+p|win+alt+s|ctrl+alt+s".split("|")]
    ditado = [hotkey.canonical(x) for x in "ctrl+alt+d|ctrl+alt+p|win+alt+s|ctrl+shift+alt+d".split("|")]
    cena = [hotkey.canonical(x) for x in "ctrl+alt+e|ctrl+shift+alt+e|ctrl+alt+c|win+alt+e".split("|")]
    briefing = [hotkey.canonical(x) for x in "ctrl+alt+b|ctrl+shift+alt+b|win+alt+b".split("|")]
    assert not set(pc[:1]) & set(ditado[:1])
    assert not set(pc[:1]) & set(cena[:1])
    assert not set(ditado[:1]) & set(cena[:1])
    assert not set(cena[:1]) & set(briefing[:1])
    assert pc[0] == "ctrl+alt+shift+s"
    assert ditado[0] == "ctrl+alt+d"
    assert cena[0] == "ctrl+alt+e"
    assert briefing[0] == "ctrl+alt+b"


def test_run_scene_spawna_modulo_local_sem_shell(monkeypatch):
    calls = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            calls.append((args, kwargs))

    monkeypatch.setattr(hotkey.subprocess, "Popen", FakePopen)
    monkeypatch.setenv("SEVERINO_SCENE_APPS", "notepad;calc")
    monkeypatch.setenv("SEVERINO_VOICE_URL", "http://127.0.0.1:8001")

    hotkey.run_scene()

    args, kwargs = calls[0]
    assert args[1:3] == ["-m", "wake_word.scene"]
    assert args[3] == "atalho"
    assert kwargs["cwd"].endswith("voice")
    assert kwargs["env"]["SEVERINO_SCENE_APPS"] == "notepad;calc"
    assert kwargs["env"]["SEVERINO_VOICE_URL"] == "http://127.0.0.1:8001"
    assert "shell" not in kwargs
