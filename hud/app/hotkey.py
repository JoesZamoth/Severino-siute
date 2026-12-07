"""Atalhos globais nativos via user32.RegisterHotKey (sem dependências extras).

Os chords vêm de config.json (hotkey.primary/fallback/voice/snapshot). O ID é
derivado do APP_ID local para não colidir com outra instalação do S.E.V.E.R.I.N.O.
"""

import ctypes
import zlib
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

from .isolation import APP_ID

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
HOTKEY_ID = 0x5356 ^ (zlib.crc32(APP_ID.encode("utf-8")) & 0x0FFF)

_KEY_MAP = {
    "space": 0x20, "v": 0x56, "d": 0x44, "s": 0x53, "a": 0x41,
    "f11": 0x7A, "f12": 0x7B,
}
_MOD_MAP = {
    "alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "shift": MOD_SHIFT, "win": MOD_WIN, "super": MOD_WIN,
}


def parse_chord(label):
    """Converte 'Ctrl+Shift+V' em (modificadores, VK) para RegisterHotKey."""
    parts = [part.strip().lower() for part in str(label or "").split("+")]
    modifiers = MOD_NOREPEAT
    key = None
    for part in parts:
        if part in _MOD_MAP:
            modifiers |= _MOD_MAP[part]
        elif part in _KEY_MAP:
            key = _KEY_MAP[part]
    return (modifiers, key) if key else (None, None)


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, eventType, message):
        try:
            if bytes(eventType) not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                return False, 0
            msg = ctypes.cast(int(message), ctypes.POINTER(MSG)).contents
            action = self.owner._ids.get(msg.wParam) if msg.message == WM_HOTKEY else None
            if action:
                getattr(self.owner, action).emit()
                return True, 0
        except Exception:
            return False, 0
        return False, 0


class GlobalHotkey(QObject):
    activated = Signal()
    voice_activated = Signal()
    snapshot_activated = Signal()

    def __init__(self, app, bus, primary="Alt+Space", fallback="Ctrl+Alt+Space",
                 voice="Ctrl+Shift+V", snapshot="Ctrl+Shift+D"):
        super().__init__(app)
        self.app = app
        self.bus = bus
        self.chords = {
            "activated": [primary, fallback],
            "voice_activated": [voice],
            "snapshot_activated": [snapshot],
        }
        self.registered = {}
        self._ids = {}
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.RegisterHotKey.argtypes = [
            wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.user32.RegisterHotKey.restype = wintypes.BOOL
        self.user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.UnregisterHotKey.restype = wintypes.BOOL
        self._filter = _Filter(self)
        app.installNativeEventFilter(self._filter)

    def start(self):
        next_id = HOTKEY_ID
        for action, labels in self.chords.items():
            for label in labels:
                modifiers, key = parse_chord(label)
                if modifiers is None:
                    continue
                if self.user32.RegisterHotKey(None, next_id, modifiers, key):
                    self._ids[next_id] = action
                    self.registered[action] = label
                    self.bus.post("HOTKEY", "%s: %s" % (action, label), "ok")
                    self.bus.set_status("HOTKEY", label)
                    next_id += 1
                    break
                self.bus.post("HOTKEY", "falha ao registrar %s (erro %s)" % (
                    label, ctypes.get_last_error()), "warn")
        if not self.registered:
            self.bus.post("HOTKEY", "nenhum atalho global; use os botões da barra", "crit")
        return bool(self.registered)

    def close(self):
        for hotkey_id in list(self._ids):
            try:
                self.user32.UnregisterHotKey(None, hotkey_id)
            except Exception:
                pass
        self._ids.clear()
        self.registered.clear()
        try:
            self.app.removeNativeEventFilter(self._filter)
        except Exception:
            pass
