"""Catálogo dinâmico de apps do Windows para a cena de entrada (isolado do PC).

Indexa atalhos `.lnk` e executáveis do Menu Iniciar e aliases comuns, resolve
nomes falados por correspondência aproximada e aplica uma denylist rígida de
ferramentas administrativas/destrutivas antes de qualquer abertura automática.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DENYLIST = {
    "cmd", "cmd.exe", "command prompt", "prompt de comando",
    "powershell", "powershell.exe", "pwsh", "pwsh.exe",
    "powershell_ise", "powershell_ise.exe", "windows powershell",
    "regedit", "regedit.exe", "regedt32", "regedt32.exe", "editor de registro",
    "diskpart", "diskpart.exe", "format", "format.com",
    "taskkill", "taskkill.exe", "shutdown", "shutdown.exe",
    "net", "net.exe", "sc", "sc.exe",
}

COMMON_ALIASES: Dict[str, Tuple[str, ...]] = {
    "chrome": ("chrome.exe",),
    "edge": ("msedge.exe",),
    "code": ("code.exe",),
    "vscode": ("code.exe",),
    "spotify": ("spotify.exe",),
    "discord": ("discord.exe",),
    "terminal": ("wt.exe", "WindowsTerminal.exe"),
    "wt": ("wt.exe", "WindowsTerminal.exe"),
    "explorer": ("explorer.exe",),
    "explorador": ("explorer.exe",),
    "steam": ("steam.exe",),
    "obs": ("obs64.exe", "obs32.exe"),
    "notepad": ("notepad.exe",),
    "bloco de notas": ("notepad.exe",),
    "calc": ("calc.exe",),
    "calculadora": ("calc.exe",),
    "taskmgr": ("taskmgr.exe",),
    "gerenciador de tarefas": ("taskmgr.exe",),
    "outlook": ("outlook.exe",),
    "word": ("winword.exe",),
    "excel": ("excel.exe",),
}

CACHE_SECONDS = 300.0
MAX_ENTRIES = 600
FUZZY_CUTOFF = 0.72


@dataclass(frozen=True)
class AppEntry:
    name: str
    path: Path
    kind: str

    @property
    def key(self) -> str:
        return normalise(self.path.stem)


def normalise(value: str) -> str:
    return " ".join(str(value or "").strip().casefold().replace("-", " ").split())


def is_denied(value: str) -> bool:
    text = str(value or "").strip()
    candidate = normalise(Path(text).name)
    if candidate in DENYLIST or normalise(text) in DENYLIST:
        return True
    return any(normalise(part) in DENYLIST for part in Path(text).parts)


def start_menu_dirs() -> List[Path]:
    roots = [
        os.getenv("ProgramData", r"C:\ProgramData"),
        os.getenv("APPDATA", str(Path.home() / "AppData" / "Roaming")),
    ]
    found: List[Path] = []
    for root in roots:
        folder = Path(root) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if folder.is_dir() and folder not in found:
            found.append(folder)
    return found


def _alias_path(executable: str) -> Optional[Path]:
    located = shutil.which(executable)
    if located:
        return Path(located)
    for root in (os.getenv("ProgramFiles"), os.getenv("ProgramFiles(x86)")):
        if not root:
            continue
        candidate = Path(root) / executable
        if candidate.is_file():
            return candidate
    return None


_cache: List[AppEntry] = []
_cache_at = 0.0


def discover(force: bool = False) -> List[AppEntry]:
    global _cache, _cache_at
    now = time.monotonic()
    if not force and _cache and now - _cache_at < CACHE_SECONDS:
        return list(_cache)

    entries: Dict[str, AppEntry] = {}
    for folder in start_menu_dirs():
        for pattern in ("*.lnk", "*.exe"):
            for path in folder.rglob(pattern):
                if is_denied(str(path)):
                    continue
                entry = AppEntry(path.stem, path, path.suffix.lower().lstrip("."))
                entries.setdefault(entry.key, entry)
                if len(entries) >= MAX_ENTRIES:
                    break
            if len(entries) >= MAX_ENTRIES:
                break

    for alias, executables in COMMON_ALIASES.items():
        if normalise(alias) in DENYLIST:
            continue
        for executable in executables:
            if is_denied(executable):
                continue
            path = _alias_path(executable)
            if path is None:
                continue
            for key in {normalise(alias), normalise(executable)}:
                entries.setdefault(key, AppEntry(alias, path, "alias"))
            break

    _cache = list(entries.values())
    _cache_at = now
    return list(_cache)


def resolve(name: str) -> Tuple[Optional[AppEntry], Optional[str]]:
    query = normalise(name)
    if not query:
        return None, "Diga o nome do aplicativo."
    if is_denied(query):
        return None, "Bloqueio de segurança: essa ferramenta não pode ser aberta automaticamente."

    catalogue = discover()
    by_key = {entry.key: entry for entry in catalogue}
    if query in by_key:
        return by_key[query], None

    for alias, executables in COMMON_ALIASES.items():
        if query == normalise(alias):
            for executable in executables:
                if is_denied(executable):
                    continue
                path = _alias_path(executable) or Path(executable)
                return AppEntry(alias, path, "alias"), None

    if len(query) >= 3:
        matches = get_close_matches(query, list(by_key), n=1, cutoff=FUZZY_CUTOFF)
        if matches:
            return by_key[matches[0]], None

    suggestions = get_close_matches(query, list(by_key), n=6, cutoff=0.35)
    hint = f" Talvez: {', '.join(suggestions)}." if suggestions else ""
    return None, f"App '{name}' não encontrado.{hint}"


def launch(entry: AppEntry) -> Tuple[bool, str]:
    if is_denied(str(entry.path)) or is_denied(entry.name):
        return False, "Bloqueio de segurança: ferramenta crítica do sistema."
    try:
        if hasattr(os, "startfile") and entry.path.is_absolute():
            os.startfile(str(entry.path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen([str(entry.path)], shell=False)
        return True, f"Abrindo {entry.name}, chefia."
    except OSError as exc:
        return False, f"Não foi possível abrir {entry.name}: {exc}"
