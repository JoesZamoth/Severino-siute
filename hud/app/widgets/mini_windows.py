"""Dock de mini janelas em gaveta lateral (Chromium embutido).

Os apps vêm do array ``dock`` de config.json. Cada app abre dentro da gaveta,
ao lado do núcleo central — o globo nunca é escondido nem deslocado. Em
QT_QPA_PLATFORM=offscreen nenhum WebEngine é criado: o painel de fallback
mostra a URL configurada e um botão para abrir no navegador local.
"""

import os

from PySide6.QtCore import QSize, QUrl, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QTextBrowser, QVBoxLayout, QWidget,
)

from .. import ui_scale
from ..isolation import WEB_USER_AGENT, web_profile
from ..modules import screen_capture
from ..modules.miniapps import (
    DEFAULT_URLS, dock_apps, dock_web_url, launch as launch_miniapp, match_app,
    native_command, native_keys, native_label,
)
from ..theme import CYAN, GREEN, LINE, mono
from .native_embed import NativeEmbedHost

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEnginePage
    if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
        QWebEngineView = None
        QWebEnginePage = None
except Exception:  # pragma: no cover - WebEngine é opcional
    QWebEngineView = None
    QWebEnginePage = None

# Fallback usado apenas quando config.json não traz o array ``dock``.
DOCK_APPS = (
    ("GITHUB", "github"),
    ("WHATSAPP", "whatsapp"),
    ("PROTONMAIL", "protonmail"),
    ("GMAIL", "gmail"),
    ("SPOTIFY", "spotify"),
    ("GEMINI", "gemini"),
    ("CHATGPT", "chatgpt"),
    ("TRADINGVIEW", "tradingview"),
)

CONSOLE_APPS = (("TERMINAL", "terminal"), ("GIT", "git"))


def app_for_voice(text):
    """Alias único para o parser de mini-apps (sem regras duplicadas)."""
    return match_app(text)


if QWebEnginePage is not None:
    class MiniWebPage(QWebEnginePage):
        """Página com createWindow(): popups/target=_blank viram nova mini janela."""

        def __init__(self, profile, parent=None, on_popup=None):
            super().__init__(profile, parent)
            self._on_popup = on_popup

        def createWindow(self, _type):
            page = MiniWebPage(self.profile(), self.parent(), self._on_popup)
            if callable(self._on_popup):
                page.urlChanged.connect(lambda url: self._on_popup(url.toString()))
            return page
else:  # offscreen: nunca instanciada, mantém o módulo importável no smoke
    MiniWebPage = None


def app_url(config, key):
    """Prioriza o array ``dock``; depois miniapps.<key>_url e o fallback."""
    return (dock_web_url(config, key)
            or (str(config.get("miniapps.%s_url" % key, "")) if config else "")
            or DEFAULT_URLS.get(str(key).lower(), ""))


def _dock_icon(key, config):
    """Ícone real do executável/navegador, com monograma colorido por fallback."""
    command = native_command(config, key) if config is not None else ""
    path = screen_capture.executable_for(key, command)
    return (screen_capture.icon_for(path)
            or screen_capture.monogram_icon(key))


class MiniWindow(QFrame):
    """Painel compacto da gaveta, com conteúdo Chromium utilizável."""

    closed = Signal(str)
    minimized_changed = Signal(str, bool)
    drawer_collapse_requested = Signal()

    def __init__(self, key, title, url, config, bus, host, on_popup=None):
        super().__init__(host)
        self.key = str(key)
        self.url = str(url or "")
        self.config = config
        self.bus = bus
        self.host = host
        self.setObjectName("miniWindow:%s" % self.key)
        self.setStyleSheet(
            "QFrame{background:rgba(6,11,22,0.97);border:1px solid #17405A;}"
            "QPushButton{background:#0A1424;color:#00F3FF;border:1px solid #17405A;"
            "padding:1px 6px;font-family:'JetBrains Mono';font-size:8px;}"
            "QPushButton:hover{border-color:#00F3FF;}")
        self.setMinimumHeight(ui_scale.px(110))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._minimized = False
        self._on_popup = on_popup

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(ui_scale.px(24))
        head_layout = QHBoxLayout(header)
        head_layout.setContentsMargins(6, 1, 3, 1)
        head_layout.setSpacing(4)
        self.title_label = QLabel("%s · %s" % (self.key.upper(), title))
        self.title_label.setFont(mono(8, True))
        self.title_label.setStyleSheet("color: %s; background: transparent;" % CYAN)
        self.title_label.setWordWrap(True)
        self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        head_layout.addWidget(self.title_label, 1)

        self.reload_button = QPushButton("⟳")
        self.reload_button.setToolTip("Recarregar")
        self.reload_button.clicked.connect(self.reload)
        self.focus_button = QPushButton("FOCO")
        self.focus_button.setToolTip("Trazer esta mini janela para o foco")
        self.focus_button.clicked.connect(self.focus_window)
        self.min_button = QPushButton("▫")
        self.min_button.setToolTip("Minimizar mini janela")
        self.min_button.clicked.connect(self.toggle_minimize)
        # Botão rápido para recolher a gaveta sem fechar as janelas.
        self.tuck_button = QPushButton("›")
        self.tuck_button.setToolTip("Recolher gaveta do Dock")
        self.tuck_button.clicked.connect(self.drawer_collapse_requested.emit)
        self.close_button = QPushButton("×")
        self.close_button.setToolTip("Fechar mini janela")
        self.close_button.clicked.connect(self.close_window)
        for button in (self.reload_button, self.focus_button, self.min_button,
                       self.tuck_button, self.close_button):
            button.setFixedHeight(ui_scale.px(19))
            head_layout.addWidget(button, 0)
        root.addWidget(header)

        self.body = QWidget(self)
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self.view = None
        if QWebEngineView is not None:
            try:
                view = QWebEngineView(self.body)
                try:
                    profile = web_profile(view)
                    if profile is not None and MiniWebPage is not None:
                        page = MiniWebPage(
                            profile, view,
                            on_popup=lambda url: self._open_popup(url))
                        view.setPage(page)
                    elif profile is not None:
                        view.page().setHttpUserAgent(WEB_USER_AGENT)
                except Exception:
                    pass
                view.setUrl(QUrl(self.url))
                self.view = view
                body_layout.addWidget(view, 1)
            except Exception:
                self.view = None
        if self.view is None:
            fallback = QTextBrowser(self.body)
            fallback.setOpenExternalLinks(False)
            fallback.setStyleSheet(
                "background:#060B16;color:#C8E6F2;border:1px solid #17405A;"
                "font-family:'JetBrains Mono';font-size:9px;")
            fallback.setHtml(
                "<h3 style='color:#00F3FF'>%s</h3>"
                "<p>Chromium indisponível neste modo.</p>"
                "<p><a href='%s'>%s</a></p>" % (title, self.url, self.url))
            body_layout.addWidget(fallback, 1)
            open_button = QPushButton("ABRIR NO NAVEGADOR")
            open_button.clicked.connect(
                lambda: launch_miniapp(self.key, self.config, self.bus))
            body_layout.addWidget(open_button, 0)
        root.addWidget(self.body, 1)
        self.setCursor(Qt.ArrowCursor)

    def _open_popup(self, url):
        if url and callable(self._on_popup):
            self._on_popup(url)

    def reload(self):
        if self.view is not None:
            self.view.reload()

    def set_lifecycle(self, state):
        """Active/Frozen/Discarded do Chromium, conforme visibilidade da HUD."""
        page = self.view.page() if self.view is not None else None
        if page is None or QWebEnginePage is None:
            return
        states = getattr(QWebEnginePage, "LifecycleState", QWebEnginePage)
        chosen = getattr(states, str(state).capitalize(), None)
        if chosen is None:
            chosen = getattr(QWebEnginePage, "Active", None)
        if chosen is None:
            return
        try:
            page.setLifecycleState(chosen)
        except Exception:
            pass

    def toggle_minimize(self):
        self._minimized = not self._minimized
        self.body.setVisible(not self._minimized)
        self.min_button.setText("▫" if self._minimized else "▢")
        self.minimized_changed.emit(self.key, self._minimized)
        self.set_lifecycle("frozen" if self._minimized else "active")
        self.updateGeometry()

    def focus_window(self):
        if self._minimized:
            self.toggle_minimize()
        self.raise_()
        self.show()
        self.setFocus()
        self.set_lifecycle("active")

    def close_window(self):
        self.closed.emit(self.key)

    def describe(self):
        state = "MINIMIZADA" if self._minimized else "ATIVA"
        return ["%s · %s · %s" % (self.key.upper(), self.url, state)]


class MiniWindowHost(QWidget):
    """Pilha vertical dentro da gaveta; nunca usa move()/setGeometry()."""

    windows_changed = Signal()
    minimized_changed = Signal(str, bool)
    drawer_collapse_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.windows = {}
        self.order = []
        self.setObjectName("miniHost")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)
        self.native_host = NativeEmbedHost(self)
        self.native_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.native_host.minimized_changed.connect(self.minimized_changed.emit)
        self.native_host.windows_changed.connect(self.windows_changed.emit)
        root.addWidget(self.native_host, 0)
        self._root = root

    def open(self, key, config, bus):
        """Abre/foca um app; console/git seguem no console do Windows."""
        key = str(key or "").strip().lower()
        if key in ("terminal", "git"):
            ok, _message = launch_miniapp(key, config, bus)
            self.drawer_collapse_requested.emit() if ok else None
            return None if not ok else "console"
        existing = self.windows.get(key)
        if existing is not None:
            existing.focus_window()
            return existing
        if native_command(config, key):
            window = self.native_host.open(key, config, bus)
        else:
            url = app_url(config, key)
            if not url:
                bus.post("DOCK", "sem URL configurada para %s" % key.upper(), "warn")
                return None
            window = self._create(key, url, config, bus)
        self.drawer_collapse_requested.emit() if window is None else None
        return window

    def _create(self, key, url, config, bus):
        title = url.split("//", 1)[-1].split("/", 1)[0]
        window = MiniWindow(
            key, title, url, config, bus, self,
            on_popup=lambda popped: self._popup(key, popped, config, bus))
        window.closed.connect(lambda app_key=key: self.close(app_key))
        window.minimized_changed.connect(self.minimized_changed.emit)
        window.drawer_collapse_requested.connect(self.drawer_collapse_requested.emit)
        self.windows[key] = window
        self.order.append(key)
        self._root.addWidget(window, 1)
        window.show()
        window.raise_()
        window.setFocus()
        self.windows_changed.emit()
        bus.post("DOCK", "mini janela %s aberta na gaveta" % key.upper(), "ok")
        return window

    def _popup(self, parent_key, url, config, bus):
        """target=_blank vira outra mini janela, sem sair do Chromium local."""
        if not url or url.startswith("about:"):
            return
        key = "popup-%d" % (abs(hash(url)) % 100000)
        existing = self.windows.get(key)
        if existing is not None:
            if existing.url == url:
                existing.focus_window()
                return
            self.close(key)
        self._create(key, url, config, bus)

    def set_lifecycle(self, state):
        """Frozen/Discarded/Active em todas as páginas, sem fechar a janela."""
        for window in self.windows.values():
            if str(state).lower() != "active" and window._minimized:
                continue
            window.set_lifecycle(state)
        self.native_host.set_lifecycle(state)

    def close(self, key):
        window = self.windows.pop(str(key), None)
        if window is not None:
            if key in self.order:
                self.order.remove(key)
            self._root.removeWidget(window)
            window.setParent(None)
            window.deleteLater()
            self.windows_changed.emit()
        if key in self.native_host.windows:
            self.native_host.close(key)

    def close_all(self):
        for key in list(self.windows):
            self.close(key)
        self.native_host.close_all()

    def describe(self):
        result = ["MINI JANELA %s · %s" % (key, self.windows[key].url)
                  for key in self.order if key in self.windows]
        result.extend(self.native_host.describe())
        return result


class MiniWindowDock(QWidget):
    """Faixa compacta com um botão por app; nunca duplica o widget no mosaico."""

    app_requested = Signal(str)

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.widget_key = "mini_dock"
        self.config = config
        self.setObjectName("widget:mini_dock")
        self.setFixedHeight(ui_scale.px(30))
        self.setStyleSheet(
            "#miniDock{background:rgba(6,11,22,0.86);border:1px solid #17405A;}")
        self.setObjectName("miniDock")
        root = QHBoxLayout(self)
        root.setContentsMargins(4, 2, 4, 2)
        root.setSpacing(3)
        tag = QLabel("DOCK")
        tag.setFont(mono(7, True))
        tag.setStyleSheet("color: %s; background: transparent;" % GREEN)
        tag.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(tag, 0)
        root.addWidget(self._separator(), 0)

        self._buttons = {}
        self._titles = {}
        entries = dock_apps(config)
        if not entries:
            entries = [{"key": key, "label": title, "type": "web", "url": ""}
                       for title, key in DOCK_APPS]
        for entry in entries:
            self._add_button(root, entry["key"], entry["label"], "miniDockButton")
        root.addWidget(self._separator(), 0)
        for title, key in CONSOLE_APPS:
            self._add_button(root, key, title, "miniDockButton")
        self._native_keys = list(native_keys(config)) if config is not None else []
        for key in self._native_keys:
            self._add_button(root, key, native_label(config, key), "nativeDockButton")
        root.addStretch(1)

    def _separator(self):
        line = QFrame(self)
        line.setFixedSize(ui_scale.px(1), ui_scale.px(14))
        line.setStyleSheet("background: %s;" % LINE)
        return line

    def _add_button(self, root, key, title, prefix):
        button = QPushButton(title)
        button.setObjectName("%s:%s" % (prefix, key))
        button.setToolTip("Abrir %s" % title)
        button.setIcon(_dock_icon(key, self.config))
        button.setIconSize(QSize(ui_scale.px(14), ui_scale.px(14)))
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        button.clicked.connect(
            lambda _checked=False, app_key=key: self.app_requested.emit(app_key))
        self._buttons[key] = button
        self._titles[key] = title
        root.addWidget(button, 0)

    def set_window_state(self, key, minimized):
        """Indicador ▫ no dock quando a mini janela está minimizada."""
        button = self._buttons.get(str(key))
        if button is None:
            return
        title = self._titles.get(str(key), str(key).upper())
        button.setText(("▫ " if minimized else "") + title)
        button.setToolTip(("Restaurar " if minimized else "Abrir ") + title)

    def describe(self):
        keys = list(self._buttons)
        return ["DOCK: " + ", ".join(keys)]


class MiniDrawer(QFrame):
    """Gaveta lateral com as mini janelas; o globo permanece no centro."""

    collapsed_changed = Signal(bool)
    app_requested = Signal(str)

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.config = config
        self.setObjectName("miniDrawer")
        self._collapsed = False
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(3)
        header = QWidget(self)
        header.setFixedHeight(ui_scale.px(26))
        head = QHBoxLayout(header)
        head.setContentsMargins(4, 1, 2, 1)
        head.setSpacing(3)
        self.title = QLabel("DOCK · GAVETA")
        self.title.setFont(mono(7, True))
        self.title.setStyleSheet("color: %s; background: transparent;" % GREEN)
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        head.addWidget(self.title, 1)
        self.toggle_button = QPushButton("RECOLHER")
        self.toggle_button.setObjectName("drawerToggle")
        self.toggle_button.setToolTip("Recolher a gaveta (as janelas continuam abertas)")
        self.toggle_button.clicked.connect(self.toggle_collapsed)
        head.addWidget(self.toggle_button, 0)
        root.addWidget(header, 0)

        self.body = QScrollArea(self)
        self.body.setObjectName("orbitScroll")
        self.body.setFrameShape(QFrame.NoFrame)
        self.body.setWidgetResizable(True)
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.setStyleSheet("background: transparent;")
        ui_scale.skip_geometry(self.body)
        self.host = MiniWindowHost(self.body)
        self.host.minimized_changed.connect(self._on_minimized)
        self.host.drawer_collapse_requested.connect(self.collapse)
        self.body.setWidget(self.host)
        root.addWidget(self.body, 1)
        self._root = root
        # Sem app aberto a gaveta começa recolhida: os 6 cards ficam visíveis.
        self.set_collapsed(True)

    @staticmethod
    def width_hint(parent_width):
        return (ui_scale.px(360) if int(parent_width) < ui_scale.px(1400)
                else ui_scale.px(420))

    @property
    def collapsed(self):
        return self._collapsed

    def toggle_collapsed(self):
        self.set_collapsed(not self._collapsed)

    def collapse(self):
        self.set_collapsed(True)

    def set_collapsed(self, value):
        value = bool(value)
        if value == self._collapsed:
            return
        self._collapsed = value
        self.body.setVisible(not value)
        self.title.setVisible(not value)
        self.toggle_button.setText("›" if value else "RECOLHER")
        self.toggle_button.setToolTip("Abrir gaveta do Dock" if value
                                      else "Recolher a gaveta (as janelas continuam abertas)")
        self.setFixedWidth(ui_scale.px(34) if value else self.width_hint(
            self.parentWidget().width() if self.parentWidget() else
            ui_scale.px(1600)))
        self.collapsed_changed.emit(value)

    def set_ui_scale(self, _scale):
        parent_width = (self.parentWidget().width() if self.parentWidget()
                        else ui_scale.px(1600))
        self.setFixedWidth(ui_scale.px(34) if self.collapsed
                           else self.width_hint(parent_width))

    def fit_windows(self):
        """Distribui a altura da gaveta entre as mini janelas abertas."""
        windows = [w for w in self.host.findChildren(MiniWindow)
                   if w.isVisible()]
        if not windows:
            return
        height = self.body.viewport().height()
        spacing = ui_scale.px(6)
        maximum = max(ui_scale.px(40),
                      (height - spacing * (len(windows) - 1)
                       - ui_scale.px(8)) // len(windows))
        for window in windows:
            window.setMaximumHeight(maximum)

    def open(self, key):
        result = self.host.open(str(key or "").strip().lower(), self.config,
                                getattr(self, "bus", None))
        if result is not None:
            self.set_collapsed(False)
        return result

    def _on_minimized(self, key, minimized):
        dock = getattr(self.parentWidget(), "dock", None)
        if dock is not None:
            dock.set_window_state(key, minimized)

    def describe(self):
        return self.host.describe()
