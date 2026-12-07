"""Testes do catálogo dinâmico de apps e da denylist da cena."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word import apps  # noqa: E402


def test_denylist_rigida_cobre_ferramentas_criticas():
    blocked = [
        "cmd", "cmd.exe", "powershell", "powershell.exe", "regedit",
        "diskpart", "format", "taskkill", "shutdown", "net", "sc",
        r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
    ]
    for value in blocked:
        assert apps.is_denied(value), value
    for value in ("chrome", "spotify", "obs64.exe", "notepad.exe"):
        assert not apps.is_denied(value), value


def test_descoberta_indexa_atalhos_e_executaveis(tmp_path):
    start = tmp_path / "Programs"
    (start / "Editor").mkdir(parents=True)
    (start / "Editor" / "Meu Editor.lnk").write_bytes(b"x")
    (start / "Spotify.exe").write_bytes(b"x")
    (start / "cmd.exe").write_bytes(b"x")
    with patch.object(apps, "start_menu_dirs", return_value=[start]), \
         patch.object(apps, "_alias_path", return_value=None):
        found = apps.discover(force=True)

    names = {item.name for item in found}
    assert "Meu Editor" in names
    assert "Spotify" in names
    assert "cmd" not in names  # denylist antes do índice


def test_resolve_exato_e_fuzzy(tmp_path):
    start = tmp_path / "Programs"
    start.mkdir(parents=True, exist_ok=True)
    (start / "Spotify.lnk").write_bytes(b"x")
    with patch.object(apps, "start_menu_dirs", return_value=[start]), \
         patch.object(apps, "_alias_path", return_value=None):
        exact, error = apps.resolve("spotify")
        assert error is None and exact is not None
        fuzzy, error = apps.resolve("spotfy")
        assert error is None and fuzzy is not None
        assert fuzzy.name == "Spotify"
        denied, error = apps.resolve("powershell")
        assert denied is None and "Bloqueio de segurança" in error


def test_launch_bloqueia_denylist_antes_de_qualquer_processo():
    entry = apps.AppEntry("cmd", Path(r"C:\Windows\System32\cmd.exe"), "exe")
    with patch.object(apps.subprocess, "Popen") as popen:
        ok, message = apps.launch(entry)
    assert ok is False
    assert "Bloqueio" in message
    popen.assert_not_called()
