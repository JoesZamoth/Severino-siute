"""Leitura e controle de inicializacao do Windows (winreg + shell:startup)."""

import os
import sys
from pathlib import Path

try:
    import winreg
except ImportError:  # pragma: no cover - apenas Windows
    winreg = None

from ..isolation import LOCAL_ROOT, is_foreign_severino
from ..poller import Poller

RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
SUFFIXES = (".lnk", ".exe", ".bat", ".cmd", ".ps1", ".url")
DISABLED = ".disabled"
# Nome exclusivo: uma versão empresarial pode usar "SeverinoHUD" sem colidir.
APP_NAME = "SeverinoHUD-Local"
LEGACY_NAME = "SeverinoHUD"


def self_command():
    """Comando HKCU\\Run para abrir a HUD sem console."""
    root = Path(__file__).resolve().parent.parent.parent
    script = root / "main.py"
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    if pythonw.exists():
        python = pythonw
    return '"%s" "%s"' % (python, script)


def _read_value(name):
    if winreg is None:
        return None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_PATH, 0, winreg.KEY_READ)
        try:
            value, _kind = winreg.QueryValueEx(key, name)
            return str(value)
        finally:
            winreg.CloseKey(key)
    except OSError:
        return None


def _is_local_command(value):
    """Só considera entradas que apontam para esta raiz local."""
    low = str(value or "").lower()
    marker = (str(LOCAL_ROOT / "main.py")).lower()
    return bool(marker) and marker in low and "severino" in low


def is_self_registered(name=None):
    """Verifica o nome isolado (e o legado somente se apontar para cá)."""
    names = (name,) if name else (APP_NAME, LEGACY_NAME)
    return any(_is_local_command(_read_value(item)) for item in names)


def _drop_value(key, name):
    try:
        winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass


def set_self_registered(enabled, name=None):
    """Ativa/desativa somente a entrada isolada; nunca toca em outra cópia."""
    if winreg is None:
        return False, "winreg indisponivel"
    target = name or APP_NAME
    legacy = _read_value(LEGACY_NAME)
    if legacy and "severino" in legacy.lower() and not _is_local_command(legacy):
        return False, "autostart de outra instalação foi preservado"
    try:
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_PATH)
        try:
            if enabled:
                winreg.SetValueEx(key, target, 0, winreg.REG_SZ, self_command())
                if target != LEGACY_NAME and _is_local_command(_read_value(LEGACY_NAME)):
                    _drop_value(key, LEGACY_NAME)
                return True, "HUD local registrada para iniciar com o Windows"
            _drop_value(key, target)
            if target != LEGACY_NAME and _is_local_command(_read_value(LEGACY_NAME)):
                _drop_value(key, LEGACY_NAME)
            return True, "HUD local removida da inicialização do Windows"
        finally:
            winreg.CloseKey(key)
    except OSError as exc:
        return False, str(exc)


def startup_folder():
    appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _read_values(hive, path):
    found = []
    if winreg is None:
        return found
    try:
        key = winreg.OpenKey(hive, path, 0, winreg.KEY_READ)
    except OSError:
        return found
    try:
        index = 0
        while True:
            try:
                name, value, kind = winreg.EnumValue(key, index)
            except OSError:
                break
            found.append({"name": name, "value": str(value), "kind": kind})
            index += 1
    finally:
        winreg.CloseKey(key)
    return found


def _is_own_entry(name, command):
    """Só a entrada desta HUD local pode ser alterada pela interface."""
    value = str(name or "")
    return value == APP_NAME or (value == LEGACY_NAME and _is_local_command(command))


class StartupReader(Poller):
    def __init__(self, config, interval_ms=60000):
        super().__init__(interval_ms)
        self.config = config
        self.disabled_path = str(config.get("startup.disabled_registry_key", RUN_PATH + "Disabled"))

    def poll(self):
        items = []
        for name, hive, label in (
            ("HKCU", winreg.HKEY_CURRENT_USER if winreg else None, "Registro · usuário"),
            ("HKLM", winreg.HKEY_LOCAL_MACHINE if winreg else None, "Registro · máquina"),
        ):
            if hive is None or (name == "HKLM" and not self.config.get("startup.scan_hklm", True)):
                continue
            for entry in _read_values(hive, RUN_PATH):
                items.append({
                    "id": "reg:%s:%s" % (name, entry["name"]),
                    "source": name,
                    "location": label,
                    "name": entry["name"],
                    "command": entry["value"],
                    "enabled": True,
                    "writable": name == "HKCU" and _is_own_entry(entry["name"], entry["value"]),
                    "kind": entry["kind"],
                })
            if name == "HKCU":
                for entry in _read_values(hive, self.disabled_path):
                    items.append({
                        "id": "reg:%s:%s" % (name, entry["name"]),
                        "source": name,
                        "location": "Registro · desativado",
                        "name": entry["name"],
                        "command": entry["value"],
                        "enabled": False,
                        "writable": _is_own_entry(entry["name"], entry["value"]),
                        "kind": entry["kind"],
                    })

        folder = startup_folder()
        try:
            for path in folder.iterdir():
                if path.name.endswith(DISABLED):
                    real = Path(str(path)[:-len(DISABLED)])
                    enabled = False
                else:
                    real = path
                    enabled = True
                if real.suffix.lower() not in SUFFIXES:
                    continue
                items.append({
                    "id": "folder:" + real.name,
                    "source": "FOLDER",
                    "location": "shell:startup",
                    "name": real.stem,
                    "command": str(real),
                    "enabled": enabled,
                    "writable": _is_own_entry(real.stem, str(real)),
                    "kind": None,
                })
        except OSError:
            pass

        items.sort(key=lambda item: (not item["enabled"], item["name"].lower()))
        return {"items": items}


class StartupManager:
    def __init__(self, config):
        self.config = config
        self.disabled_path = str(config.get("startup.disabled_registry_key", RUN_PATH + "Disabled"))

    def set_enabled(self, item, enabled):
        if not item.get("writable"):
            return False, "item protegido (HKLM exige administrador)"
        if is_foreign_severino(item.get("command")):
            return False, "outra instalação do S.E.V.E.R.I.N.O. foi preservada"
        name = str(item.get("name", ""))
        own = name == APP_NAME or (name == LEGACY_NAME and _is_local_command(item.get("command")))
        if not own:
            return False, "item de terceiros preservado (HUD local isolada)"
        try:
            if item["source"] == "FOLDER":
                path = Path(item["command"])
                target = Path(str(path) + DISABLED) if not enabled else path
                origin = path if not enabled else Path(str(path) + DISABLED)
                if not origin.exists():
                    return False, "arquivo de origem nao encontrado"
                origin.rename(target)
                return True, "%s %s" % (item["name"], "ativado" if enabled else "desativado")
            if winreg is None:
                return False, "winreg indisponivel"
            run = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_PATH, 0, winreg.KEY_ALL_ACCESS)
            try:
                if enabled:
                    disabled = winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.disabled_path, 0, winreg.KEY_ALL_ACCESS)
                    try:
                        value, kind = winreg.QueryValueEx(disabled, item["name"])
                        winreg.SetValueEx(run, item["name"], 0, kind, value)
                        winreg.DeleteValue(disabled, item["name"])
                    finally:
                        winreg.CloseKey(disabled)
                else:
                    value, kind = winreg.QueryValueEx(run, item["name"])
                    disabled = winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.disabled_path)
                    try:
                        winreg.SetValueEx(disabled, item["name"], 0, kind, value)
                        winreg.DeleteValue(run, item["name"])
                    finally:
                        winreg.CloseKey(disabled)
            finally:
                winreg.CloseKey(run)
            return True, "%s %s" % (item["name"], "ativado" if enabled else "desativado")
        except OSError as exc:
            return False, str(exc)
