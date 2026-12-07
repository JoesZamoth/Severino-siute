"""Atalhos globais: estação PC, ditado offline e briefing matinal.

Roda como processo separado, sem abrir portas. Combinações configuráveis por
ambiente; a primeira livre é registrada. Padrões nesta máquina:

    Ctrl+Shift+Alt+S -> abre/foca a estação PC (:8003)
    Ctrl+Alt+D       -> ditado offline (Vosk) com colagem na janela ativa
    Ctrl+Alt+E       -> CENA DE ENTRADA (saudação via :8001 + apps permitidos)
    Ctrl+Alt+B       -> briefing matinal (memória + status do PC, falado)

Ctrl+Alt+S ficou como última opção porque outro app o mantém reservado.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import webbrowser
from ctypes import wintypes
from pathlib import Path

URL = os.getenv("SEVERINO_PC_URL", "http://127.0.0.1:8003/").rstrip("/") + "/"
ROOT = Path(__file__).resolve().parents[1]
VOICE_DIR = ROOT / "voice"
LOG_DIR = ROOT / "cascade" / "logs"

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

MODIFIERS = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN,
}
KEYS = {
    "s": 0x53, "d": 0x44, "p": 0x50, "e": 0x45, "b": 0x42, "space": 0x20,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


def parse_hotkey(spec: str):
    """Converte 'ctrl+shift+alt+s' em (modificadores, vk); None se inválido."""
    mods = MOD_NOREPEAT
    vk = None
    for raw in spec.lower().replace(" ", "").split("+"):
        if raw in MODIFIERS:
            mods |= MODIFIERS[raw]
        elif raw in KEYS:
            vk = KEYS[raw]
        else:
            return None, None
    return (mods, vk) if vk is not None else (None, None)


def canonical(spec: str) -> str:
    mods, vk = parse_hotkey(spec)
    if mods is None:
        return spec.strip().lower()
    names = [name for flag, name in (
        (MOD_CONTROL, "ctrl"), (MOD_ALT, "alt"), (MOD_SHIFT, "shift"), (MOD_WIN, "win")) if mods & flag]
    key = next((k for k, v in KEYS.items() if v == vk), str(vk))
    return "+".join(names + [key])


def run_dictation() -> None:
    """Dispara o ditado em processo separado, sem bloquear o loop de hotkeys."""
    if not (VOICE_DIR / "wake_word" / "dictate.py").is_file():
        print(f"Ditado indisponível: {VOICE_DIR}/wake_word/dictate.py ausente", flush=True)
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG_DIR / "dictate.log", "a", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    subprocess.Popen(
        [sys.executable, "-m", "wake_word.dictate"],
        cwd=str(VOICE_DIR), env=env,
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    print("Ditado iniciado (Ctrl+Alt+D).", flush=True)


def run_briefing() -> None:
    """Fala o briefing em processo separado, sem bloquear os outros atalhos."""
    if not (VOICE_DIR / "wake_word" / "briefing.py").is_file():
        print("Briefing indisponível: wake_word/briefing.py ausente", flush=True)
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG_DIR / "briefing.log", "a", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["SEVERINO_PC_URL"] = URL
    subprocess.Popen(
        [sys.executable, "-m", "wake_word.briefing"],
        cwd=str(VOICE_DIR), env=env,
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    print("Briefing iniciado (Ctrl+Alt+B).", flush=True)


def run_scene() -> None:
    """Dispara a cena de entrada em processo separado, sem bloquear os atalhos.

    A lista ``SEVERINO_SCENE_APPS`` é herdada do ambiente: ausente, vazia ou
    ``none`` significa só saudação, sem abrir app. Não vai para a web e não
    autoriza caminhos arbitrários. O cooldown da cena é mínimo de 30 s.
    """
    if not (VOICE_DIR / "wake_word" / "scene.py").is_file():
        print("Cena indisponível: wake_word/scene.py ausente", flush=True)
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG_DIR / "scene.log", "a", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["SEVERINO_VOICE_URL"] = os.getenv(
        "SEVERINO_VOICE_URL", "http://127.0.0.1:8001",
    )
    subprocess.Popen(
        [sys.executable, "-m", "wake_word.scene", "atalho"],
        cwd=str(VOICE_DIR), env=env,
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    print("Cena de entrada iniciada (Ctrl+Alt+E).", flush=True)


def main() -> int:
    if sys.platform != "win32":
        print("Atalho global disponível apenas no Windows.", file=sys.stderr)
        return 1

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.LONG

    pc_specs = os.getenv(
        "SEVERINO_PC_HOTKEY", "ctrl+shift+alt+s|ctrl+alt+p|win+alt+s|ctrl+alt+s"
    ).split("|")
    dict_specs = os.getenv(
        "SEVERINO_DICTATE_HOTKEY", "ctrl+alt+d|ctrl+alt+p|win+alt+s|ctrl+shift+alt+d"
    ).split("|")
    scene_specs = os.getenv(
        "SEVERINO_SCENE_HOTKEY", "ctrl+alt+e|ctrl+shift+alt+e|ctrl+alt+c|win+alt+e"
    ).split("|")
    briefing_specs = os.getenv(
        "SEVERINO_BRIEFING_HOTKEY", "ctrl+alt+b|ctrl+shift+alt+b|win+alt+b"
    ).split("|")

    used = set()
    actions = {}

    def register(specs, action, hotkey_id):
        for spec in specs:
            mods, vk = parse_hotkey(spec)
            key = canonical(spec)
            if mods is None or vk is None or key in used:
                continue
            if user32.RegisterHotKey(None, hotkey_id, mods, vk):
                used.add(key)
                actions[hotkey_id] = action
                print(f"Severino: {key} -> {action.__name__}", flush=True)
                return hotkey_id
        return None

    pc_id = register(pc_specs, lambda: webbrowser.open(URL), 1)
    dict_id = register(dict_specs, run_dictation, 2)
    scene_id = register(scene_specs, run_scene, 3)
    briefing_id = register(briefing_specs, run_briefing, 4)
    if pc_id is None and dict_id is None and scene_id is None and briefing_id is None:
        print("Nenhuma combinação livre para os atalhos do Severino.", file=sys.stderr)
        return 1

    message = MSG()
    try:
        while True:
            result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if result in (0, -1):
                break
            if message.message == WM_HOTKEY:
                action = actions.get(int(message.wParam))
                if action:
                    action()
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
    except KeyboardInterrupt:
        pass
    finally:
        for hotkey_id in actions:
            user32.UnregisterHotKey(None, hotkey_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
