"""Captura leve da janela em foco e ícones reais dos apps (Windows).

Usado pelo card de SISTEMA para mostrar uma miniatura ao vivo do que está na
tela, sem depender de GPU, servidor ou biblioteca externa. Em offscreen ou
fora do Windows todas as funções retornam ``None`` — o HUD segue utilizável.
"""

import ctypes
import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QFileInfo, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFileIconProvider

try:
    from ctypes import wintypes
    USER32 = ctypes.windll.user32
    KERNEL32 = ctypes.windll.kernel32
except Exception:  # pragma: no cover - não Windows
    wintypes = None
    USER32 = None
    KERNEL32 = None

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GW_HWNDFIRST = 0
GW_HWNDNEXT = 2

_BROWSERS = ("chrome.exe", "msedge.exe", "opera.exe", "firefox.exe")
_BROWSER_PATHS = (
    "Google/Chrome/Application/chrome.exe",
    "Microsoft/Edge/Application/msedge.exe",
    "Opera/opera.exe",
    "Mozilla Firefox/firefox.exe",
)
_BRAND = {
    "whatsapp": "#25D366", "gmail": "#EA4335", "protonmail": "#6D4AFF",
    "github": "#8B949E", "spotify": "#1DB954", "gemini": "#4285F4",
    "chatgpt": "#10A37F", "tradingview": "#2962FF", "notepad": "#00F3FF",
    "wt": "#00F3FF", "calc": "#00F3FF", "terminal": "#00F3FF", "git": "#F05033",
}


def available():
    return (sys.platform == "win32" and USER32 is not None
            and not _offscreen())


def _offscreen():
    return os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen"


def _title(hwnd):
    length = USER32.GetWindowTextLengthW(hwnd)
    if not length:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    USER32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value.strip()


def _pid(hwnd):
    pid = wintypes.DWORD()
    USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _exe(pid):
    if not pid or KERNEL32 is None:
        return ""
    handle = KERNEL32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        ok = KERNEL32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
        return buffer.value if ok else ""
    finally:
        KERNEL32.CloseHandle(handle)


def visible_windows(limit=160):
    """Janelas visíveis com título, excluindo o próprio processo da HUD."""
    if not available():
        return []
    USER32.GetWindow.restype = wintypes.HWND
    USER32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    USER32.IsWindowVisible.argtypes = [wintypes.HWND]
    desktop = USER32.GetDesktopWindow()
    hwnd = USER32.GetWindow(desktop, GW_HWNDFIRST)
    result = []
    seen = set()
    own_pid = os.getpid()
    while hwnd and len(result) < limit:
        try:
            if USER32.IsWindowVisible(hwnd):
                pid = _pid(hwnd)
                title = _title(hwnd)
                if pid and pid != own_pid and title and pid not in seen:
                    seen.add(pid)
                    result.append({"hwnd": int(hwnd), "pid": pid,
                                   "title": title, "exe": _exe(pid)})
        except Exception:
            pass
        hwnd = USER32.GetWindow(hwnd, GW_HWNDNEXT)
    return result


def current_app():
    """Janela em foco; se a HUD estiver na frente, pega a próxima visível."""
    if not available():
        return None
    try:
        USER32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = USER32.GetForegroundWindow()
        if hwnd and _pid(hwnd) != os.getpid():
            title = _title(hwnd)
            if title:
                pid = _pid(hwnd)
                return {"hwnd": int(hwnd), "pid": pid,
                        "title": title, "exe": _exe(pid)}
    except Exception:
        pass
    windows = visible_windows()
    return windows[0] if windows else None


def grab_window(hwnd):
    """Pixmap da janela native; nunca captura a própria HUD."""
    if not available() or not hwnd:
        return None
    try:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return None
        pixmap = screen.grabWindow(int(hwnd))
        return None if pixmap.isNull() else pixmap
    except Exception:
        return None


def icon_for(path):
    if not path:
        return None
    try:
        icon = QFileIconProvider().icon(QFileInfo(str(path)))
        return None if icon.isNull() else icon
    except Exception:
        return None


def executable_for(key, command=""):
    """Executável plausível para um app nativo ou navegador web."""
    names = []
    if command:
        names.append(command.strip().split()[0])
    if str(key).lower() in ("whatsapp", "gmail", "protonmail", "github",
                            "gemini", "chatgpt", "tradingview"):
        names.extend(_BROWSERS)
    folders = (
        Path(os.environ.get("ProgramFiles", "C:/Program Files")),
        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
    )
    for name in names:
        found = shutil.which(name)
        if not found:
            for folder in folders:
                candidate = folder / name
                if candidate.is_file():
                    found = str(candidate)
                    break
                for relative in _BROWSER_PATHS:
                    candidate = folder / relative
                    if candidate.is_file():
                        found = str(candidate)
                        break
                if found:
                    break
        if found and os.path.isfile(found):
            return found
    return ""


def monogram_icon(key):
    """Ícone colorido de fallback when o executável não é encontrado."""
    text = str(key or "?").strip()[:1].upper() or "?"
    pixmap = QPixmap(24, 24)
    pixmap.fill(QColor(_BRAND.get(str(key).lower(), "#17405A")))
    painter = QPainter(pixmap)
    painter.setPen(QColor("#040810"))
    from PySide6.QtGui import QFont
    painter.setFont(QFont("JetBrains Mono", 12))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, text)
    painter.end()
    return QIcon(pixmap)
