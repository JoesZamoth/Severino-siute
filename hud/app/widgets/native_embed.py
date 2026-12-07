"""Mini janelas nativas do Windows embutidas no MODO COMANDO.

Um executável configurado como ``"type": "native"`` é iniciado como processo
local e sua janela é reparentada para um painel da HUD via Win32 ``SetParent``,
com bordas removidas e ``MoveWindow``. Nada disso acontece em
``QT_QPA_PLATFORM=offscreen`` nem fora do Windows: o guard abaixo impede
qualquer chamada a ``SetParent`` nesses modos e mostra apenas um painel de
fallback com a linha de comando.

A barra própria tem EXPANDIR · DESTACAR · MINIMIZAR · FECHAR, então a janela
hospedeira nunca depende dos botões nativos da barra de título do app.
"""

import os
import subprocess
import sys
from ctypes import (
    WINFUNCTYPE, POINTER, byref, c_bool, c_int, c_long, c_ulong, c_void_p,
    windll,
)

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTextBrowser,
    QVBoxLayout, QWidget,
)

from ..theme import CYAN, GREEN, LINE, MUTED, mono

GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SW_MINIMIZE = 6
SW_RESTORE = 9
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040

BORDER_BITS = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX


def offscreen():
    return os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen"


def can_embed():
    """Único guard: nunca chamar SetParent fora do Windows real."""
    return sys.platform == "win32" and not offscreen()


class _Win32:
    """Envelope fino para as chamadas Win32; instanciado só com can_embed()."""

    def __init__(self):
        self.user32 = windll.user32
        self.enum_windows = WINFUNCTYPE(c_bool, c_void_p, c_void_p)(
            self._enum_windows)
        self.user32.EnumWindows.argtypes = [WINFUNCTYPE(c_bool, c_void_p, c_void_p), c_void_p]
        self.user32.GetWindowThreadProcessId.argtypes = [c_void_p, POINTER(c_ulong)]
        self.user32.GetWindowThreadProcessId.restype = c_ulong
        self.user32.IsWindowVisible.argtypes = [c_void_p]
        self.user32.IsWindowVisible.restype = c_bool
        self.user32.SetParent.argtypes = [c_void_p, c_void_p]
        self.user32.SetParent.restype = c_void_p
        self.user32.MoveWindow.argtypes = [c_void_p, c_int, c_int, c_int, c_int, c_bool]
        self.user32.MoveWindow.restype = c_bool
        self.user32.ShowWindow.argtypes = [c_void_p, c_int]
        self.user32.ShowWindow.restype = c_bool
        self.user32.SetWindowPos.argtypes = [c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_ulong]
        self.user32.SetWindowPos.restype = c_bool
        set_long = getattr(self.user32, "SetWindowLongPtrW", None) or self.user32.SetWindowLongW
        self.set_window_long = set_long
        self.set_window_long.argtypes = [c_void_p, c_int, c_long]
        self.set_window_long.restype = c_long

    def _enum_windows(self, hwnd, _param):
        pid = c_ulong(0)
        self.user32.GetWindowThreadProcessId(hwnd, byref(pid))
        if pid.value != self._pid:
            return True
        if not self.user32.IsWindowVisible(hwnd):
            return True
        self._found = hwnd
        return False

    def find_window(self, pid, timeout_ms=6000):
        self._pid = int(pid)
        self._found = None
        # Varredura curta: o processo pode levar alguns ms para criar a janela.
        import time
        end = time.monotonic() + timeout_ms / 1000.0
        while time.monotonic() < end:
            self._found = None
            self.user32.EnumWindows(self.enum_windows, None)
            if self._found is not None:
                return self._found
            time.sleep(0.05)
        return None

    def embed(self, hwnd, parent_hwnd, rect):
        style = self.set_window_long(hwnd, GWL_STYLE, 0) & ~BORDER_BITS
        self.set_window_long(hwnd, GWL_STYLE, style | WS_CHILD | WS_VISIBLE)
        self.user32.SetParent(hwnd, c_void_p(parent_hwnd))
        self.resize(hwnd, rect)

    def resize(self, hwnd, rect):
        self.user32.MoveWindow(hwnd, int(rect.x()), int(rect.y()),
                               max(80, rect.width()), max(60, rect.height()), True)

    def topmost(self, hwnd, enabled):
        order = HWND_TOPMOST if enabled else HWND_NOTOPMOST
        self.user32.SetWindowPos(hwnd, c_void_p(order), 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)

    def minimize(self, hwnd, minimized):
        self.user32.ShowWindow(hwnd, SW_MINIMIZE if minimized else SW_RESTORE)


class NativeEmbedBar(QWidget):
    """Barra sem borda do sistema: expandir, destacar, minimizar e fechar."""

    expand_requested = Signal()
    pin_requested = Signal()
    minimize_requested = Signal()
    close_requested = Signal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setFixedHeight(26)
        self.setStyleSheet(
            "#nativeBar{background:rgba(5,14,23,0.92);border-bottom:1px solid #17405A;}")
        self.setObjectName("nativeBar")
        root = QHBoxLayout(self)
        root.setContentsMargins(6, 1, 3, 1)
        root.setSpacing(4)
        label = QLabel("NATIVO · %s" % title)
        label.setFont(mono(8, True))
        label.setStyleSheet("color: %s; background: transparent;" % CYAN)
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(label, 1)
        specs = (
            ("EXPANDIR", self.expand_requested),
            ("DESTACAR", self.pin_requested),
            ("MINIMIZAR", self.minimize_requested),
            ("FECHAR", self.close_requested),
        )
        for text, signal in specs:
            button = QPushButton(text)
            button.setObjectName("nativeBarButton:%s" % text)
            button.setToolTip(text.title())
            button.setFixedHeight(19)
            button.clicked.connect(signal.emit)
            root.addWidget(button, 0)


class NativeEmbed(QFrame):
    """Processo local + janela Win32 reparentada, com fallback offscreen."""

    closed = Signal(str)
    minimized_changed = Signal(str, bool)

    def __init__(self, key, command, config=None, bus=None, host=None, title=None):
        super().__init__(host)
        self.key = str(key)
        self.command = str(command or "")
        self.config = config
        self.bus = bus
        self.host = host
        self.title = str(title or self.key.upper())
        self.process = None
        self.hwnd = None
        self._win32 = None
        self._minimized = False
        self._pinned = False
        self._expanded = False
        self.setObjectName("nativeEmbed:%s" % self.key)
        self.setStyleSheet(
            "QFrame{background:rgba(8,22,34,0.72);border:1px solid #17405A;}")
        self.setMinimumSize(320, 180)
        self.resize(560, 380)

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(0)
        self.bar = NativeEmbedBar(self.title, self)
        self.bar.expand_requested.connect(self.toggle_expand)
        self.bar.pin_requested.connect(self.toggle_pin)
        self.bar.minimize_requested.connect(self.toggle_minimize)
        self.bar.close_requested.connect(self.close_window)
        root.addWidget(self.bar)
        self.surface = QWidget(self)
        self.surface.setObjectName("nativeSurface")
        surface_layout = QVBoxLayout(self.surface)
        surface_layout.setContentsMargins(0, 0, 0, 0)
        self.fallback = QTextBrowser(self.surface)
        self.fallback.setReadOnly(True)
        self.fallback.setStyleSheet(
            "background:%s;color:#C8E6F2;border:1px solid %s;"
            "font-family:'JetBrains Mono';font-size:9px;" % (CYAN, LINE))
        self.fallback.setHtml(
            "<h3 style='color:%s'>%s</h3><p>%s</p>"
            "<p>Modo offscreen: SetParent não é chamado.</p>"
            % (CYAN, self.title, self.command.replace("<", "&lt;")))
        surface_layout.addWidget(self.fallback, 1)
        self.fallback.setVisible(not can_embed())
        root.addWidget(self.surface, 1)

    # -- Ciclo de vida ---------------------------------------------------
    def start(self):
        if not self.command:
            return False
        if not can_embed():
            if self.bus is not None:
                self.bus.post("DOCK", "%s · embutimento nativo indisponível aqui"
                              % self.key.upper(), "info")
            return True
        try:
            import shlex
            args = shlex.split(self.command, posix=False)
            self.process = subprocess.Popen(args)
            self._win32 = _Win32()
            self._attach_timer = QTimer(self)
            self._attach_timer.setInterval(120)
            self._attach_timer.timeout.connect(self._try_attach)
            self._attach_timer.start()
            return True
        except Exception as exc:
            if self.bus is not None:
                self.bus.post("DOCK", "%s falhou: %s" % (self.key.upper(),
                              type(exc).__name__), "warn")
            return False

    def _try_attach(self):
        if self.hwnd is not None or self.process is None:
            return
        if self.process.poll() is not None:
            self._attach_timer.stop()
            return
        handle = self._win32.find_window(self.process.pid, timeout_ms=200)
        if handle is None:
            return
        self._attach_timer.stop()
        self.hwnd = handle
        self.fallback.hide()
        self._win32.embed(handle, int(self.winId()), self.surface.rect())
        if self.bus is not None:
            self.bus.post("DOCK", "%s nativo embutido · SetParent ativo"
                          % self.key.upper(), "ok")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.hwnd is not None and self._win32 is not None:
            self._win32.resize(self.hwnd, self.surface.rect())

    def focus_window(self):
        self.raise_()
        self.show()
        if self._minimized:
            self.toggle_minimize()

    def toggle_expand(self):
        if self.host is None:
            return
        self._expanded = not self._expanded
        # Expansão permanece dentro da gaveta: nunca cobre o núcleo/globo.
        if self._expanded:
            width = max(300, min(self.host.width() - 8, 720))
            height = max(300, min(self.host.height() - 8, 520))
        else:
            width, height = 360, 240
        self.resize(width, height)
        self.updateGeometry()
        self.raise_()

    def toggle_pin(self):
        self._pinned = not self._pinned
        if self.hwnd is not None and self._win32 is not None:
            self._win32.topmost(self.hwnd, self._pinned)
        if self.bus is not None:
            self.bus.post("DOCK", "%s %s" % (
                self.key.upper(), "destacado" if self._pinned else "normal"), "info")

    def toggle_minimize(self):
        self._minimized = not self._minimized
        if self.hwnd is not None and self._win32 is not None:
            self._win32.minimize(self.hwnd, self._minimized)
        self.surface.setVisible(not self._minimized)
        self.minimized_changed.emit(self.key, self._minimized)

    def close_window(self):
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.terminate()
            except Exception:
                pass
        self.closed.emit(self.key)

    def set_lifecycle(self, state):
        if str(state).lower() != "active" and not self._minimized:
            self.surface.hide()
        else:
            self.surface.show()

    def describe(self):
        state = "MINIMIZADA" if self._minimized else "ATIVA"
        mode = "EMBUTIDA" if self.hwnd is not None else "FALLBACK"
        return ["NATIVO %s · %s · %s · %s" % (self.key.upper(), self.command, state, mode)]


class NativeEmbedHost(QWidget):
    """Area das mini janelas nativas, irmã do host de Chromium."""

    windows_changed = Signal()
    minimized_changed = Signal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.windows = {}
        self.order = []
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

    def open(self, key, config, bus):
        from ..modules.miniapps import native_command, native_label

        key = str(key or "").strip().lower()
        command = native_command(config, key)
        if not command:
            bus.post("DOCK", "app nativo %s não configurado" % key.upper(), "warn")
            return None
        existing = self.windows.get(key)
        if existing is not None:
            existing.focus_window()
            return existing
        window = NativeEmbed(key, command, config, bus, self,
                             title=native_label(config, key))
        window.closed.connect(lambda app_key=key: self.close(app_key))
        window.minimized_changed.connect(self.minimized_changed.emit)
        self._root.addWidget(window, 1)
        window.resize(max(300, min(self.width() - 8, 560)), 240)
        self.windows[key] = window
        self.order.append(key)
        window.show()
        window.raise_()
        window.start()
        self.windows_changed.emit()
        bus.post("DOCK", "app nativo %s aberto" % key.upper(), "ok")
        return window

    def close(self, key):
        window = self.windows.pop(str(key), None)
        if window is not None:
            if key in self.order:
                self.order.remove(key)
            self._root.removeWidget(window)
            window.setParent(None)
            window.deleteLater()
            self.windows_changed.emit()

    def close_all(self):
        for key in list(self.windows):
            self.close(key)

    def set_lifecycle(self, state):
        for window in self.windows.values():
            window.set_lifecycle(state)

    def describe(self):
        result = []
        for key in self.order:
            result.extend(self.windows[key].describe())
        return result
