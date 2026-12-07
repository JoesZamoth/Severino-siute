"""Testes da descoberta dinâmica de apps, fuzzy match e denylist rígida."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

# Isola o banco local antes de importar app.config (os outros testes fazem o mesmo).
os.environ.setdefault("SEVERINO_PC_DATA_DIR", tempfile.mkdtemp(prefix="severino-apps-test-"))

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import apps, guard, tools  # noqa: E402


def test_denylist_cobre_ferramentas_criticas():
    for value in (
        "cmd", "cmd.exe", "powershell", "pwsh", "regedit", "diskpart",
        "format", "taskkill", "shutdown", "net", "sc",
        r"C:\Windows\System32\cmd.exe",
    ):
        assert apps.is_denied(value), value
    assert not apps.is_denied("chrome")
    assert not apps.is_denied("spotify")


def test_descoberta_de_atalhos_e_executaveis(tmp_path):
    start = tmp_path / "Programs"
    (start / "Editor").mkdir(parents=True)
    (start / "Editor" / "Meu Editor.lnk").write_bytes(b"x")
    (start / "Spotify.exe").write_bytes(b"x")
    (start / "regedit.exe").write_bytes(b"x")
    with patch.object(apps, "start_menu_dirs", return_value=[start]), \
         patch.object(apps, "_alias_path", return_value=None):
        found = apps.discover(force=True)

    names = {item.name for item in found}
    assert "Meu Editor" in names
    assert "Spotify" in names
    assert "regedit" not in names


def test_resolve_fuzzy_e_recusa_bloqueado(tmp_path):
    start = tmp_path / "Programs"
    start.mkdir(parents=True, exist_ok=True)
    (start / "Spotify.lnk").write_bytes(b"x")
    with patch.object(apps, "start_menu_dirs", return_value=[start]), \
         patch.object(apps, "_alias_path", return_value=None):
        entry, error = apps.resolve("spotfy")
        assert error is None and entry is not None
        assert entry.name == "Spotify"
        assert apps.resolve("powershell")[0] is None


def test_launch_bloqueia_denylist_sem_iniciar_processo():
    entry = apps.AppEntry("cmd", Path(r"C:\Windows\System32\cmd.exe"), "exe")
    with patch.object(apps.subprocess, "Popen") as popen, \
         patch.object(apps.os, "startfile", create=True) as startfile:
        ok, message = apps.launch(entry)
    assert ok is False and "Bloqueio" in message
    popen.assert_not_called()
    startfile.assert_not_called()


def test_open_app_passa_pelo_guard_e_pela_denylist():
    decision, _context = guard.evaluate("open_app", {"nome": "powershell"}, False, True)
    assert decision == "deny"

    entry = apps.AppEntry("notepad", Path(r"C:\Windows\System32\notepad.exe"), "exe")
    with patch.object(apps, "resolve", return_value=(entry, None)), \
         patch.object(apps, "launch", return_value=(True, "Abrindo notepad, chefia.")):
        result = tools.dispatch("open_app", {"nome": "notepad"}, False, True)
    assert result["ok"] is True
    assert "notepad" in result["mensagem"]


def test_manifesto_expõe_open_app():
    names = {item["function"]["name"] for item in tools.TOOL_SCHEMAS}
    assert "open_app" in names
    assert "cmd" not in tools.APP_ALLOWLIST
    assert "powershell" not in tools.APP_ALLOWLIST
