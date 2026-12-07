"""Janela frameless, workspaces, hotkey global e orquestracao dos workers."""

import html as html_lib
import json
import os
from datetime import datetime
from html import unescape
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QImage, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QTabWidget, QVBoxLayout, QWidget, QWidgetAction,
)

from .. import theme, ui_scale
from ..config import ROOT
from ..hotkey import GlobalHotkey
from ..logbus import LogBus, SystemLogBar
from ..modules.agenda import AgendaPoller
from ..modules.breaking_news import BreakingNewsPoller
from ..modules.clock_weather import WeatherPoller, date_extenso, weather_text
from ..modules.feeds import FeedPoller, TheNewsPoller, nodes_from_items
from ..modules.gmail import GmailPoller
from ..modules.market import MarketPoller
from ..modules.opencode_monitor import OpenCodePoller
from ..modules.processes import KillTask, ProcessPoller
from ..modules.spotify_smtc import (
    SpotifyPoller, has_spotify_session, open_spotify_desktop,
)
from ..modules.system_metrics import SystemPoller
from ..modules.tasks import TaskStore
from ..modules.tmdb import StreamingsPoller
from ..modules.traffic import TrafficPoller
from ..modules.startup import (
    StartupManager, StartupReader, is_self_registered, set_self_registered,
)
from ..isolation import describe as isolation_describe, resolve_local
from ..services import geo_resolver
from ..services import mobile_tls
from ..services.mobile_server import MobileServer, mobile_url, qr_png
from ..services.voice_assistant import CommandWorker, VoiceAssistant, norm as norm_voice
from ..theme import (
    CYAN, GREEN, GRID, LINE, MUTED, PANEL, RED, display, mono, status_color,
)
from .cards import HudCard
from .holo_overlay import CardClickFilter, HoloOverlay, ToastPopup, kind_for_card
from .pages import CommandPage, DevPage, StealthPage
from .tactical_core import CoreClock
from .telemetry_bar import TelemetryBar


class Surface(QWidget):
    """Painel interno com cantos chanfrados, grade e scanline."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hudSurface")
        self._scan = 0.0
        self.scan_timer = QTimer(self)
        self.scan_timer.setInterval(90)
        self.scan_timer.timeout.connect(self._advance_scan)
        self.scan_timer.start()

    def _advance_scan(self):
        self._scan = (self._scan + 1.6) % 100.0
        self.update()

    def _path(self):
        width = float(self.width())
        height = float(self.height())
        cut = float(ui_scale.px(22))
        path = QPainterPath()
        path.moveTo(cut, 0)
        path.lineTo(width, 0)
        path.lineTo(width, height - cut)
        path.lineTo(width - cut, height)
        path.lineTo(0, height)
        path.lineTo(0, cut)
        path.closeSubpath()
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = self._path()
        fill = QColor(PANEL)
        fill.setAlpha(238)
        painter.fillPath(shape, fill)
        painter.setClipPath(shape)

        grid = QColor(GRID)
        grid.setAlpha(120)
        painter.setPen(QPen(grid, 1))
        step = ui_scale.px(40)
        for x in range(0, self.width(), step):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step):
            painter.drawLine(0, y, self.width(), y)

        scan_y = int(self.height() * self._scan / 100.0)
        scan = QColor(CYAN)
        scan.setAlpha(22)
        painter.fillRect(0, max(0, scan_y - ui_scale.px(2)),
                         self.width(), ui_scale.px(5), scan)

        rule_y = ui_scale.px(58)
        painter.setPen(QPen(QColor(CYAN).lighter(40), 1))
        painter.drawLine(0, rule_y, self.width(), rule_y)
        painter.setPen(QPen(QColor(CYAN), 1))
        painter.drawPath(shape)
        painter.setPen(QPen(QColor(LINE), 1))
        inset = ui_scale.px(6)
        painter.drawRect(inset, ui_scale.px(66), self.width() - 2 * inset,
                         self.height() - ui_scale.px(74))


class TitleBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(ui_scale.px(58))
        self.setObjectName("hudTitleBar")

        title = QLabel("S.E.V.E.R.I.N.O.")
        title.setFont(display(15))
        title.setStyleSheet("color: %s; background: transparent;" % CYAN)
        subtitle = QLabel("SISTEMA · EMPRESARIAL · VIRTUAL · ESTRATÉGICO · ROTEIRIZADO · INTELIGENTE · NEGOCIAL · OPERACIONAL")
        subtitle.setFont(mono(7))
        subtitle.setStyleSheet("color: %s; background: transparent;" % MUTED)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(18, 4, 0, 2)
        text_layout.setSpacing(0)
        text_layout.addWidget(title)
        text_layout.addWidget(subtitle)
        left = QWidget()
        left.setLayout(text_layout)

        self.core = CoreClock()
        self.core.set_time()

        self.voice_button = QPushButton("🎙 VOZ")
        self.voice_button.setToolTip("Ouvir comando (Ctrl+Shift+V)")
        self.voice_input = QLineEdit()
        self.voice_input.setPlaceholderText("COMANDO / TEXTO · ENTER")
        self.voice_input.setFixedWidth(ui_scale.px(240))
        self.voice_input.setFont(mono(8))
        self.voice_input.setStyleSheet("color: %s; background: #060B16;" % CYAN)

        self.mobile_button = QPushButton("📱")
        self.mobile_button.setToolTip("Mobile Companion · IP/QR Code")
        self.mobile_button.setFixedSize(ui_scale.px(40), ui_scale.px(28))
        self.mobile_button.setCursor(Qt.PointingHandCursor)

        self.min_button = QPushButton("─")
        self.fs_button = QPushButton("⛶")
        self.max_button = QPushButton("□")
        self.close_button = QPushButton("×")
        self.fs_button.setToolTip("Tela cheia sem bordas (F11)")
        for button in (self.min_button, self.fs_button, self.max_button, self.close_button):
            button.setFixedSize(ui_scale.px(34), ui_scale.px(28))
            button.setCursor(Qt.PointingHandCursor)
        self.close_button.setStyleSheet("color: %s;" % RED)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 16, 0)
        buttons.setSpacing(4)
        buttons.addStretch(1)
        buttons.addWidget(self.voice_input)
        buttons.addWidget(self.voice_button)
        buttons.addWidget(self.mobile_button)
        buttons.addWidget(self.min_button)
        buttons.addWidget(self.fs_button)
        buttons.addWidget(self.max_button)
        buttons.addWidget(self.close_button)
        right = QWidget()
        right.setLayout(buttons)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(left, 1)
        layout.addWidget(self.core, 0, Qt.AlignCenter)
        layout.addWidget(right, 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is None or not isinstance(child, (QPushButton, QLineEdit, CoreClock)):
                handle = self.window().windowHandle()
                if handle:
                    handle.startSystemMove()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        window = self.window()
        if hasattr(window, "toggle_maximize"):
            window.toggle_maximize()


class _KeyFilter(QObject):
    """F11/Esc confiáveis mesmo quando QLineEdit/WebEngine tem o foco."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress:
            window = self.window
            if event.key() == Qt.Key_F11:
                window.toggle_fullscreen()
                return True
            if event.key() == Qt.Key_Escape:
                if window.overlay.is_open():
                    window.overlay.close_overlay()
                    return True
                if window._fullscreen:
                    window.exit_fullscreen()
                    return True
        return False


class MobileBridge(QObject):
    """Entrega comandos do servidor à thread da interface, sem chamadas diretas."""

    command = Signal(str, bool, object)


class HudWindow(QWidget):
    def __init__(self, config, bus=None):
        super().__init__()
        self.config = config
        self.bus = bus or LogBus()
        self._maximized = False
        self._restore_geometry = None
        self._fullscreen = False
        self._fs_restore_geometry = None
        self._briefed_on = None
        self._briefing_workers = []
        self._ram_critical = False
        self._rain_peak = 0
        self._rain_alert = ""
        self._rain_alert_reported = False
        self._last_weather = None
        self._last_market = None
        self._last_laws = None
        self._last_news = None
        self._last_process = None
        self._last_opencode = None
        self._last_breaking = None
        self._last_traffic = None
        self._last_spotify = None
        self._last_streamings = None
        self._last_system = None
        self._mobile_workers = []
        self.extra_pollers = []
        self.task_store = TaskStore()

        width = int(config.get("window.width", 1680))
        height = int(config.get("window.height", 940))
        self.resize(width, height)
        ui_scale.configure(width, height)
        self._user_ui_scale = float(config.get("window.ui_scale", 1.0))
        # A árvore é construída na resolução de projeto: capturar fontes,
        # margens e tamanhos fixos aqui evita escalar valores já escalados
        # quando a janela entra em fullscreen antes do primeiro resize.
        ui_scale.set_dynamic(1.0)
        theme.set_scale(self._user_ui_scale)
        app = QApplication.instance()
        if app is not None:
            app.setFont(theme.mono(9))
            app.setStyleSheet(theme.stylesheet())
        self.setMinimumSize(1100, 680)
        self.setWindowTitle("S.E.V.E.R.I.N.O. — Central de Comando")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        surface = Surface()
        self.surface = surface
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.addWidget(surface)
        self.outer = outer

        layout = QVBoxLayout(surface)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.title_bar = TitleBar()
        self.title_bar.min_button.clicked.connect(self.showMinimized)
        self.title_bar.fs_button.clicked.connect(self.toggle_fullscreen)
        self.title_bar.max_button.clicked.connect(self.toggle_maximize)
        self.title_bar.close_button.clicked.connect(self.close)
        layout.addWidget(self.title_bar)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setFixedHeight(ui_scale.px(34))
        self.command_page = CommandPage(config, self.bus)
        self.dev_page = DevPage(config, self.bus)
        self.stealth_page = StealthPage(config, self.bus)
        self.tabs.addTab(self.command_page, "MODO COMANDO")
        self.tabs.addTab(self.dev_page, "MODO DEV")
        self.tabs.addTab(self.stealth_page, "MODO STEALTH")
        layout.addWidget(self.tabs, 1)

        # Globo 2.5D vive no card 01, junto com o mapa (ex-cards 01 e 09).
        self.globe = self.command_page.globe
        self.globe_home_layout = self.command_page.globe_home_layout
        if self.globe is not None:
            self.globe.target_changed.connect(self._on_globe_target)

        self.command_page.node_chosen.connect(self._on_map_node)
        self.command_page.globe_requested.connect(self._expand_globe)
        self.command_page.briefing_requested.connect(self._request_briefing)

        self.overlay = HoloOverlay(config, self.bus, self)
        # O globo nunca é reparentado: permanece no núcleo central.
        if self.globe is not None:
            self.globe.expand_requested.connect(self._expand_globe)
        self.overlay.attach_map(self.command_page.map, self.command_page.map_home_layout)
        self.overlay.opened.connect(self._sync_globe_active)
        self.overlay.closed.connect(self._sync_globe_active)
        self.toast = ToastPopup(config, self)
        self.bus.entry.connect(self._on_bus_entry)

        self.card_filter = CardClickFilter(self)
        for card in self.findChildren(HudCard):
            self.card_filter.watch(card)
        self.card_filter.clicked.connect(self._on_card_clicked)

        self.voice = VoiceAssistant(config, self.bus, self)
        self.voice.heard.connect(self._on_voice_heard)
        self.voice.answered.connect(self._on_voice_answer)
        self.voice.error.connect(
            lambda message: self.bus.post("VOZ", message, "warn"))
        self.voice.listening.connect(self._on_voice_listening)
        self.voice.screen_provider = self.describe_screen
        if not self.voice.enabled:
            self.title_bar.voice_button.setEnabled(False)
            self.title_bar.voice_input.setEnabled(False)
            self.title_bar.voice_input.setPlaceholderText("VOZ DESATIVADA · CONFIG.JSON")
        self.title_bar.voice_button.clicked.connect(self._voice_trigger)
        self.title_bar.voice_input.returnPressed.connect(self._on_voice_text)

        # Companion Android: servidor local isolado e ponte com a thread da UI.
        if config.get("mobile.enabled", True):
            self.mobile_bridge = MobileBridge(self)
            self.mobile_bridge.command.connect(self._on_mobile_command, Qt.QueuedConnection)
            self.mobile = MobileServer(
                config, self.mobile_snapshot, self.mobile_bridge.command.emit)
            self.mobile.start()
            self.title_bar.mobile_button.clicked.connect(self._show_mobile_menu)
            self.title_bar.mobile_button.setToolTip(
                "Mobile Companion · %s" % mobile_url(
                    config, include_token=False, secure=self.mobile.secure))
        else:
            self.mobile = None
            self.title_bar.mobile_button.setEnabled(False)
            self.title_bar.mobile_button.setToolTip("Mobile Companion desativado em config.json")

        self.telemetry = TelemetryBar(
            float(config.get("monitor.network_max_mbps", 10)),
            ticker_seconds=int(config.get("sci_fi.ticker_seconds", 4) or 4))
        if not bool(config.get("sci_fi.ticker_enabled", True)):
            self.telemetry.set_ticker_enabled(False)
        layout.addWidget(self.telemetry)

        self.log_bar = SystemLogBar(self.bus, int(config.get("monitor.keep_history", 400)))
        layout.addWidget(self.log_bar)

        self.tabs.currentChanged.connect(self._on_workspace_changed)

        self.dev_page.kill_requested.connect(self._kill_process)
        self.dev_page.startup_toggled.connect(self._toggle_startup)
        self.dev_page.autostart_toggled.connect(self._on_autostart_toggled)
        try:
            self.dev_page.set_autostart(is_self_registered())
        except Exception:
            pass

        self.hotkey = GlobalHotkey(
            QApplication.instance(), self.bus,
            config.get("hotkey.primary", "Alt+Space"),
            config.get("hotkey.fallback", "Ctrl+Alt+Space"),
            config.get("hotkey.voice", "Ctrl+Shift+V"),
            config.get("hotkey.snapshot", "Ctrl+Shift+D"),
        )
        self.hotkey.activated.connect(self.toggle_visibility)
        self.hotkey.voice_activated.connect(self._voice_trigger)
        self.hotkey.snapshot_activated.connect(self._snapshot)
        self._key_filter = _KeyFilter(self)
        QApplication.instance().installEventFilter(self._key_filter)

        refresh_ms = max(500, int(float(config.get("monitor.refresh_seconds", 2)) * 1000))
        weather_ms = max(60000, int(float(config.get("weather.update_minutes", 10)) * 60000))
        market_ms = max(60000, int(float(config.get("market.update_minutes", 5)) * 60000))
        feeds_ms = max(60000, int(float(config.get("feeds.update_minutes", 10)) * 60000))
        news_ms = max(60000, int(float(config.get("news.update_minutes", 15)) * 60000))
        gmail_ms = max(60000, int(float(config.get("gmail.update_minutes", 5)) * 60000))
        agenda_ms = max(60000, int(float(config.get("agenda.update_minutes", 15)) * 60000))
        self.weather_poller = WeatherPoller(config, weather_ms)
        self.oc_poller = OpenCodePoller(config, refresh_ms)
        self.process_poller = ProcessPoller(config, refresh_ms)
        self.startup_poller = StartupReader(config, 60000)
        self.market_poller = MarketPoller(config, market_ms)
        self.feed_poller = FeedPoller(config, feeds_ms)
        self.news_poller = TheNewsPoller(config, news_ms)
        self.gmail_poller = GmailPoller(config, gmail_ms)
        self.agenda_poller = AgendaPoller(config, agenda_ms)
        breaking_ms = max(60000, int(float(config.get("breaking.update_minutes", 5)) * 60000))
        traffic_ms = max(60000, int(float(config.get("traffic.update_minutes", 5)) * 60000))
        spotify_ms = max(500, int(float(config.get("spotify.poll_seconds", 1)) * 1000))
        streamings_ms = max(60000, int(float(config.get("streamings.update_minutes", 360)) * 60000))
        system_ms = max(500, int(float(config.get("system.refresh_seconds", 2)) * 1000))

        def add_poller(name, poller, handler):
            self._wire(poller, name, handler)
            self.extra_pollers.append(poller)
            return poller

        if config.get("breaking.enabled", True):
            self.breaking_poller = add_poller(
                "URGENTE", BreakingNewsPoller(config, breaking_ms), self._on_breaking)
        if config.get("traffic.enabled", True):
            self.traffic_poller = add_poller(
                "TRANSITO", TrafficPoller(config, traffic_ms), self._on_traffic)
        if config.get("spotify.enabled", True):
            self.spotify_poller = add_poller(
                "MIDIA", SpotifyPoller(config, spotify_ms), self._on_spotify)
            self.command_page.spotify_command = self._on_spotify_command
        if config.get("streamings.enabled", True):
            self.streamings_poller = add_poller(
                "STREAMINGS", StreamingsPoller(config, streamings_ms), self._on_streamings)
        self.system_poller = add_poller(
            "SISTEMA", SystemPoller(config, system_ms), self._on_system)

        self.startup_manager = StartupManager(config)
        self._wire(self.weather_poller, "WEATHER", self._on_weather)
        self._wire(self.oc_poller, "OPENCODE", self._on_opencode)
        self._wire(self.process_poller, "MONITOR", self._on_process)
        self._wire(self.startup_poller, "STARTUP", self._on_startup)
        self._wire(self.market_poller, "BOLSA", self._on_market)
        self._wire(self.feed_poller, "LEIS", self._on_feeds)
        self._wire(self.news_poller, "NEWS", self._on_news)
        self._wire(self.gmail_poller, "GMAIL", self._on_gmail)
        self._wire(self.agenda_poller, "AGENDA", self._on_agenda)

        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(1000)
        self.clock_timer.timeout.connect(self._tick)

        if config.get("window.start_maximized", False):
            QTimer.singleShot(0, self.toggle_maximize)
        if config.get("window.start_fullscreen", False):
            QTimer.singleShot(0, self.enter_fullscreen)
        QTimer.singleShot(0, self.start_workers)
        # Mini janelas configuradas (WhatsApp, Spotify e e-mails) já abertas.
        # Timer nominal: uma chamada manual (boot sincronizado de teste/smoke)
        # cancela o disparo pendente e não reabre a gaveta depois dela recolhida.
        self._startup_apps_timer = QTimer(self)
        self._startup_apps_timer.setSingleShot(True)
        self._startup_apps_timer.timeout.connect(self._restore_startup_apps)
        self._startup_apps_timer.start(180)
        self._apply_ui_scale()

    # ------------------------------------------------------------------
    def _apply_ui_scale(self):
        """Reaplica fontes, estilos e geometria ao tamanho atual da janela."""
        if getattr(self, "_ui_resizing", False):
            return
        self._ui_resizing = True
        try:
            scale = ui_scale.for_size(self.width(), self.height())
            absolute = min(2.0, max(0.7, self._user_ui_scale * scale))
            theme.set_scale(absolute)
            app = QApplication.instance()
            if app is not None:
                app.setFont(theme.mono(9))
                app.setStyleSheet(theme.stylesheet())
            ui_scale.apply_to_widget(self.surface, scale)
            if hasattr(self, "command_page"):
                page = self.command_page
                for scroll in (page.left_scroll, page.right_scroll,
                               page.drawer.body):
                    scroll._severinoFitScale = None
                page._apply_layout()
            for extra in (getattr(self, "overlay", None),
                          getattr(self, "toast", None)):
                if extra is not None and hasattr(extra, "set_ui_scale"):
                    extra.set_ui_scale(scale)
        finally:
            self._ui_resizing = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "_user_ui_scale"):
            return
        self._apply_ui_scale()

    def _restore_startup_apps(self, stagger=True):
        """Abre as mini janelas do boot; ``stagger`` evita pico de WebEngine."""
        timer = getattr(self, "_startup_apps_timer", None)
        if timer is not None:
            timer.stop()
        raw = self.config.get("dock_startup", []) or []
        if not isinstance(raw, (list, tuple)):
            return []
        keys = []
        for item in raw:
            key = str(item or "").strip().lower()
            if key and key not in keys:
                keys.append(key)
        for index, key in enumerate(keys):
            if stagger and index:
                QTimer.singleShot(index * 180,
                                  lambda app_key=key: self._open_startup_app(app_key))
            else:
                self._open_startup_app(key)
        return keys

    def _open_startup_app(self, key):
        """Só abre chaves declaradas no dock; nunca duplica janela existente."""
        if str(key) not in getattr(self.command_page.dock, "_buttons", {}):
            return None
        return self.command_page.open_miniapp(str(key))

    def _wire(self, poller, key, handler):
        poller.updated.connect(handler)
        poller.failed.connect(lambda message, name=key: self.bus.post(name, message, "warn"))

    # ------------------------------------------------------------------
    # Offsets, globo, overlay e voz
    def _on_bus_entry(self, key, message, level):
        try:
            self.toast.notify(key, message, level)
        except Exception:
            pass

    def _sync_globe_active(self):
        if self.globe is None:
            return
        # Overlay e gaveta são laterais: o globo continua ativo no MODO COMANDO.
        self.globe.set_active(self.tabs.currentIndex() == 0)

    def _activate_home_screen(self):
        """Ativação da estação: aba inicial, sem overlay e globo em repouso."""
        if self.overlay is not None and self.overlay.is_open():
            self.overlay.close_overlay()
        self.tabs.setCurrentIndex(0)
        if self.globe is not None:
            self.globe.reset()
            self.globe.set_active(True)
        self._sync_globe_active()
        # VIEW não está em overlay.popup_keys: entra no log sem estourar toast.
        self.bus.set_status("VIEW", "INICIAL")
        self.bus.post("VIEW", "estação ativada · tela inicial", "info")

    def _fly_to_node(self, node, source="mapa"):
        """Um único alvo para mapa, notícias, voz e globo."""
        if self.globe is None or not isinstance(node, dict):
            return None
        lat = float(node.get("lat", 0) or 0)
        lon = float(node.get("lon", 0) or 0)
        label = str(node.get("city") or node.get("name") or "ALVO")[:80]
        details = str(node.get("title") or node.get("details") or "")[:400]
        level = str(node.get("level") or "info").lower()
        self.globe.fly_to(lat, lon, label, details, level)
        target = self.globe.last_target()
        self.config.set("globe.last_target", target)
        self.config.set_voice_context(dict(self.config.voice_context(), target=target))
        self.bus.post("GLOBO", "%s → %s · %.3f, %.3f" % (
            source, label, lat, lon), "ok" if level in ("ok", "info") else "warn")
        return target

    def _on_map_node(self, node):
        """Clique no mapa move o globo, atualiza o dossiê e pode expandir."""
        self._fly_to_node(node, "MAPA")
        if bool(self.config.get("globe.auto_expand", True)):
            self.overlay.show_at("globo", self._overlay_data(), tab=0)

    def _on_globe_target(self, target):
        """Seleção no globo realça o nó no mapa e no card central."""
        self.command_page.focus_card.set_target(target.get("label", "LOCAL"))
        try:
            self.command_page.map.highlight(
                target.get("lat", 0), target.get("lng", 0), target.get("label", "ALVO"))
        except Exception:
            pass

    def _snapshot(self):
        self.dump_screen()

    def _open_card_overlay(self, card):
        kind, tab = kind_for_card(card)
        self.overlay.show_at(kind, self._overlay_data(), tab=tab)

    def _expand_globe(self):
        """EXPANDIR/🌐 do card 01 abre o overlay; nunca cria um 7º card."""
        self.overlay.show_at("globo", self._overlay_data(),
                             title="HOLO GLOBE 2.5D · COMANDO TÁTICO", tab=0)

    def _on_card_clicked(self, card):
        if card is getattr(self.command_page, "focus_card", None):
            self._request_briefing(source="CARD")
            return
        try:
            self._open_card_overlay(card)
        except Exception as exc:
            # Um payload ruim (capa em bytes, por exemplo) não pode fechar a HUD.
            self.bus.post("CARD", "overlay indisponível: %s" % str(exc)[:120], "warn")

    def _request_briefing(self, source="VOZ"):
        """Reusa o CommandWorker: mesma cena da voz e do card central."""
        self._sync_voice_context()
        worker = CommandWorker(self.config, "briefing", self.config.voice_context(), self)
        worker.ready.connect(self._on_voice_answer)
        worker.finished.connect(lambda w=worker: self._forget_briefing(w))
        self._briefing_workers.append(worker)
        worker.start()

    def _forget_briefing(self, worker):
        if worker in self._briefing_workers:
            self._briefing_workers.remove(worker)

    def _play_briefing(self, result):
        resumo = str(result.get("text", "") or "")
        fonte = str(result.get("briefing_source", "cache-local"))
        html_text = (
            "<b>CENA · BRIEFING</b><br>%s<br><font color='#6E93A8'>%s</font>"
            % (html_lib.escape(resumo)[:700], html_lib.escape(fonte))
        )
        self.command_page.set_brief(html_text)
        focus = result.get("focus")
        if focus:
            self._fly_to_node(focus, "CENA")
        self.bus.post("CENA", "briefing · foco %s" % (
            focus.get("country") if focus else "local"), "info")

    def _overlay_data(self):
        updated = max([
            str((self._last_weather or {}).get("updated", "")),
            str((self._last_market or {}).get("updated", "")),
            str((self._last_laws or {}).get("updated", "")),
            str((self._last_news or {}).get("updated", "")),
        ])
        return {
            "weather": self._last_weather or {},
            "market": self._last_market or {},
            "laws": self._last_laws or {},
            "news": self._last_news or self._last_laws or {},
            "breaking": self._last_breaking or {},
            "traffic": self._last_traffic or {},
            "spotify": self._last_spotify or {},
            "streamings": self._last_streamings or {},
            "tasks": self.task_store.load(),
            "process": self._last_process or {},
            "opencode": self._last_opencode or {},
            "target": self.globe.last_target() if self.globe is not None else {},
            "dossier": geo_resolver.describe(
                self.globe.last_target() if self.globe is not None else None),
            "updated": updated,
        }

    def _restore_cached_state(self):
        """Mostra os últimos dados em disco antes de qualquer rede."""
        def read_cache(key, default=None):
            name = self.config.get(key, "")
            if not name:
                return default
            path = self.config.cache_path(key, str(name))
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return default

        weather = read_cache("weather.cache_file")
        if isinstance(weather, dict) and weather.get("current"):
            hourly = weather.get("hourly", {}) or {}
            self._last_weather = {
                "ok": True, "cached": True,
                "city": str(self.config.get("weather.city", "Petrópolis")),
                "current": weather.get("current", {}),
                "rain_next": list(hourly.get("precipitation_probability", []))[:6],
                "daily": weather.get("daily", {}),
                "updated": str(weather.get("current", {}).get("time", "")),
            }
            self.command_page.set_weather(self._last_weather)
            self.stealth_page.set_weather(self._last_weather)

        market = read_cache("market.cache_file")
        if isinstance(market, dict) and market.get("items"):
            market = dict(market)
            market["cached"] = True
            self._last_market = market
            self.command_page.set_market(market)

        laws = read_cache("feeds.cache_file")
        if isinstance(laws, dict) and laws.get("items"):
            laws = dict(laws)
            laws["cached"] = True
            self._last_laws = laws
            self.command_page.set_laws(laws)

        news = read_cache("news.cache_file")
        if isinstance(news, dict) and news.get("items"):
            news = dict(news)
            news["cached"] = True
            self._last_news = news
            self.command_page.set_news(news)
            nodes = news.get("nodes") or nodes_from_items(news.get("items", []))
            self.command_page.set_map_nodes(nodes, bool(news.get("demo", False)))
            if bool(self.config.get("globe.focus_on_news", True)) and nodes and self.globe is not None:
                self._fly_to_node(nodes[0], "CACHE")
        elif self._last_laws:
            self._last_news = dict(self._last_laws)
            self.command_page.set_map_nodes(nodes_from_items(self._last_news.get("items", [])))
        self._sync_voice_context()

    def _sync_voice_context(self):
        self.config.set_voice_context({
            "weather": self._last_weather or {},
            "market": self._last_market or {},
            "news": self._last_news or self._last_laws or {},
            "breaking": self._last_breaking or {},
            "traffic": self._last_traffic or {},
            "spotify": self._last_spotify or {},
            "streamings": self._last_streamings or {},
            "system": self._last_system or {},
            "tasks": self.task_store.load(),
            "laws": self._last_laws or {},
            "process": self._last_process or {},
            "opencode": self._last_opencode or {},
            "target": self.globe.last_target() if self.globe is not None else {},
        })
        if self.mobile is not None:
            self.mobile.publish(self.mobile_snapshot())

    # -- Pollers adicionais (6 widgets) ---------------------------------
    def _on_breaking(self, data):
        self._last_breaking = data
        self.command_page.set_breaking(data)
        for item in (data or {}).get("items", []):
            if item.get("bomb"):
                self.bus.post("URGENTE", str(item.get("title", ""))[:110], "warn")
                break
        self._sync_voice_context()

    def _on_traffic(self, data):
        self._last_traffic = data
        self.command_page.set_traffic(data)
        self._sync_voice_context()

    def _on_spotify(self, data):
        self._last_spotify = data
        self.command_page.set_spotify(data)
        if self.mobile is not None:
            self.mobile.publish(self.mobile_snapshot())

    def _on_spotify_command(self, action):
        poller = getattr(self, "spotify_poller", None)
        if poller is None:
            self.bus.post("MIDIA", "player SMTC indisponível", "warn")
            return
        poller.request(str(action))
        self.bus.post("MIDIA", "comando %s enviado ao player" % action, "info")

    def _on_streamings(self, data):
        self._last_streamings = data
        self.command_page.set_streamings(data)
        self._sync_voice_context()

    def _on_system(self, data):
        self._last_system = data
        self.command_page.set_system(data)
        if self.mobile is not None:
            self.mobile.publish(self.mobile_snapshot())

    def _on_voice_listening(self, active):
        self.title_bar.voice_button.setText("🎙 OUVIDO" if active else "🎙 VOZ")
        # Camada sci-fi (dez/2026): anel laranja pulsante no globo + ticker.
        if self.globe is not None:
            self.globe.set_listening(bool(active))
        bar = getattr(self, "telemetry", None)
        if bar is not None and hasattr(bar, "set_status"):
            bar.set_status("ESCUTANDO…" if active else "SISTEMAS ONLINE")

    def _voice_trigger(self):
        self._sync_voice_context()
        self.voice.trigger()
        self.bus.post("VOZ", "aguardando comando · Ctrl+Shift+V", "info")

    def _on_voice_text(self):
        text = self.title_bar.voice_input.text().strip()
        self.title_bar.voice_input.clear()
        if text:
            self._sync_voice_context()
            self.voice.submit(text)

    def _on_voice_heard(self, text):
        self._sync_voice_context()
        self.voice.submit(text)

    def _on_voice_answer(self, result):
        if result.get("kind") == "audio":
            return
        intent = result.get("intent")
        if intent == "ativar_estacao":
            self._activate_home_screen()
        elif intent == "briefing":
            self._play_briefing(result)
        elif intent == "dock_open":
            app = str(result.get("app", "")).strip().lower()
            if app == "spotify" and not has_spotify_session():
                open_spotify_desktop()
                self.bus.post("MIDIA", "player Spotify aberto via spotify:", "ok")
            else:
                self.command_page.open_miniapp(app)
        elif intent == "task_add":
            items = self.task_store.add(result.get("task", ""))
            self.command_page.daily.set_tasks(items)
            self.bus.post("TAREFA", str(result.get("task", ""))[:100], "ok")
        elif intent == "task_toggle":
            term = norm_voice(result.get("term", ""))
            items = self.task_store.load()
            chosen = None
            for item in items:
                if term and term in norm_voice(item.get("text", "")):
                    chosen = item
                    break
            if chosen is None and items:
                pending = [item for item in items if not item.get("done")]
                chosen = pending[-1] if pending else items[-1]
            if chosen is not None:
                items = self.task_store.toggle(chosen.get("id"))
                self.command_page.daily.set_tasks(items)
        elif intent == "media":
            self._on_spotify_command(result.get("action", ""))
        elif intent == "mode":
            self.tabs.setCurrentIndex(int(result.get("tab", 0)))
        elif intent == "refresh":
            self.refresh_all()

        place = result.get("place")
        if place:
            target = dict(place)
            target["details"] = result.get("details", "")
            target["level"] = result.get("level", "info")
            self._fly_to_node(target, "VOZ")
        # Camada sci-fi (dez/2026): "mostra as rotas" desenha pinos + arcos
        # Petrópolis -> cada alvo das notícias, sem mover a câmera.
        arcs = result.get("arcs")
        if arcs and self.globe is not None:
            self.globe.show_targets(arcs)
        overlay = result.get("overlay")
        if overlay:
            self.overlay.show_at(
                overlay.get("kind", "geral"), self._overlay_data(),
                title=overlay.get("title"), tab=int(overlay.get("tab", 0)))
        self._sync_voice_context()

    # ------------------------------------------------------------------
    # Mobile Companion
    def mobile_snapshot(self):
        """Snapshot somente-leitura dos mesmos dados dos cards da HUD."""
        news = self._last_news or self._last_laws or {}
        nodes = news.get("nodes") or nodes_from_items(news.get("items", []))
        target = self.globe.last_target() if self.globe is not None else {}
        updated = max([
            str((self._last_weather or {}).get("updated", "")),
            str((self._last_market or {}).get("updated", "")),
            str((self._last_laws or {}).get("updated", "")),
            str((self._last_news or {}).get("updated", "")),
        ])
        alerts = []
        if self._rain_alert:
            alerts.append(self._rain_alert)
        if self._ram_critical:
            alerts.append("RAM crítica %.0f%%" % (self._last_process or {}).get("ram_pct", 0))
        return {
            "updated": updated,
            "weather": self._last_weather or {},
            "market": self._last_market or {},
            "news": news,
            "breaking": self._last_breaking or {},
            "traffic": self._last_traffic or {},
            "tasks": self.task_store.load(),
            "spotify": self._last_spotify or {},
            "streamings": self._last_streamings or {},
            "laws": self._last_laws or {},
            "opencode": self._last_opencode or {},
            "telemetry": self._last_process or {},
            "target": target,
            "nodes": nodes[:12],
            "dossier": geo_resolver.describe(target),
            "system": {str(key): unescape(str(value))
                       for key, value in (self.log_bar.statuses or {}).items()},
            "alerts": alerts,
        }

    def _on_mobile_command(self, text, speak, request):
        """Executa o comando na thread da UI, sem TTS duplicado no PC."""
        if not bool(self.config.get("mobile.allow_commands", True)):
            request.result = {"ok": False, "intent": "error",
                              "text": "Comandos remotos desativados em config.json."}
            request.event.set()
            return
        self._sync_voice_context()
        context = self.config.voice_context()
        try:
            context["screen"] = self.describe_screen()
        except Exception:
            pass
        worker = CommandWorker(self.config, text, context, self)
        self._mobile_workers.append(worker)
        finished = {"done": False}

        def complete(result):
            if finished["done"]:
                return
            finished["done"] = True
            request.result = dict(result or {})
            request.event.set()
            self._on_voice_answer(request.result)
            self.bus.post("MOBILE", "comando: %s" % text[:70], "ok")

        def timeout():
            if finished["done"]:
                return
            finished["done"] = True
            request.result = {"ok": False, "intent": "timeout",
                              "text": "A HUD não respondeu ao comando remoto."}
            request.event.set()

        worker.ready.connect(complete)
        worker.finished.connect(lambda w=worker: self._forget_mobile_worker(w))
        worker.start()
        QTimer.singleShot(13000, timeout)

    def _forget_mobile_worker(self, worker):
        if worker in self._mobile_workers:
            self._mobile_workers.remove(worker)

    def _show_mobile_menu(self):
        """IP, QR Code e atalhos para abrir o PWA no Chrome do Android."""
        button = self.title_bar.mobile_button
        menu = QMenu(self)
        secure = self.mobile.secure if self.mobile is not None else None
        visible_url = mobile_url(self.config, include_token=False, secure=secure)
        full_url = mobile_url(self.config, secure=secure)

        header = QWidgetAction(menu)
        label = QLabel("MOBILE COMPANION\nABRA NO CHROME DO ANDROID")
        label.setFont(mono(8))
        label.setStyleSheet("color: %s; padding: 6px 8px;" % CYAN)
        header.setDefaultWidget(label)
        menu.addAction(header)

        png = qr_png(full_url)
        if png:
            image = QImage.fromData(png)
            pixmap = QPixmap.fromImage(image).scaled(
                176, 176, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            qr_action = QWidgetAction(menu)
            qr_label = QLabel()
            qr_label.setPixmap(pixmap)
            qr_label.setAlignment(Qt.AlignCenter)
            qr_label.setStyleSheet("padding: 4px;")
            qr_action.setDefaultWidget(qr_label)
            menu.addAction(qr_action)

        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(8, 4, 8, 8)
        panel_layout.setSpacing(5)
        address = QLineEdit(visible_url)
        address.setReadOnly(True)
        address.setFixedWidth(256)
        address.setFont(mono(8))
        address.setStyleSheet("color: %s; background: #060B16;" % CYAN)
        panel_layout.addWidget(address)
        copy_button = QPushButton("COPIAR URL")
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(full_url))
        panel_layout.addWidget(copy_button)
        open_button = QPushButton("ABRIR NO NAVEGADOR")
        open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(full_url)))
        panel_layout.addWidget(open_button)
        if self.mobile is not None and self.mobile.secure:
            ca_button = QPushButton("COPIAR CA PARA O ANDROID")
            ca_button.setToolTip("Instale o .pem em Configurações › Segurança no celular")
            ca_button.clicked.connect(lambda: QApplication.clipboard().setText(
                str(mobile_tls.paths()["ca_cert"])))
            panel_layout.addWidget(ca_button)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)

        menu.addSeparator()
        status = menu.addAction(
            "SERVIDOR %s · TLS %s · COMANDOS %s" % (
                "ON" if self.mobile and self.mobile.describe()[0].endswith("ON") else "OFF",
                "ON" if self.mobile and self.mobile.secure else "OFF",
                "ON" if self.config.get("mobile.allow_commands", True) else "OFF"))
        status.setEnabled(False)
        menu.exec(button.mapToGlobal(QPoint(0, button.height())))

    def _on_workspace_changed(self, index):
        """Decodificação sutil dos títulos + telemetria compacta no Stealth."""
        name = self.tabs.tabText(index)
        try:
            self.telemetry.set_compact("STEALTH" in name.upper())
        except Exception:
            pass
        page = self.tabs.widget(index)
        if page is None:
            return
        for card in page.findChildren(QWidget):
            if not hasattr(card, "scramble_title"):
                continue
            try:
                card.scramble_title()
            except Exception:
                pass
        self.bus.post("VIEW", "%s · títulos decodificados" % name, "info")
        self._sync_globe_active()
        stealth = "STEALTH" in name.upper() and not self.isHidden()
        self._set_pollers_throttled(stealth)
        self.command_page.mini_host.set_lifecycle("discarded" if stealth else "active")

    # ------------------------------------------------------------------
    # Throttling: oculto/Stealth espaça a coleta; restaurar acorda na hora.
    def _all_pollers(self):
        pollers = [
            self.weather_poller, self.oc_poller, self.process_poller,
            self.startup_poller, self.market_poller, self.feed_poller,
            self.news_poller, self.gmail_poller, self.agenda_poller,
        ]
        return pollers + list(getattr(self, "extra_pollers", []))

    def _set_pollers_throttled(self, throttled):
        for poller in self._all_pollers():
            try:
                poller.set_throttled(bool(throttled))
            except Exception:
                pass

    def refresh_all(self):
        """Alt+Space, troca de aba, voz ou mobile: refresh imediato."""
        for poller in self._all_pollers():
            try:
                poller.refresh()
            except Exception:
                pass
        self._sync_voice_context()

    def start_workers(self):
        self._restore_cached_state()
        self.hotkey.start()
        for poller in self._all_pollers():
            if not poller.isRunning():
                poller.start()
        self.command_page.daily.set_tasks(self.task_store.load())
        self.clock_timer.start()
        self.voice.start()
        self._tick()
        self._sync_globe_active()
        if self.mobile is not None:
            self.mobile.publish(self.mobile_snapshot())
            self.bus.post("MOBILE", "PWA em %s" % mobile_url(
                self.config, include_token=False), "ok")
        self.bus.post("BOOT", "HUD iniciado · cache · globo/voz/overlay/mobile ativos", "ok")
        self.bus.set_status("BOOT", "ONLINE")

    def _tick(self):
        now = datetime.now()
        self.title_bar.core.set_time(now)
        self.command_page.set_clock(now)
        self.stealth_page.set_clock(now)
        if now.second % 10 == 0:
            self.bus.set_status("CLOCK", now.strftime("%H:%M:%S"))

    def _on_weather(self, data):
        self._last_weather = data
        self.command_page.set_weather(data)
        self.stealth_page.set_weather(data)
        if not data.get("ok"):
            self.bus.set_status("WEATHER", "OFF")
            self.bus.post("WEATHER", data.get("error", "falha na consulta"), "warn")
            return
        current = data.get("current", {})
        temp = current.get("temperature_2m", "?")
        self.bus.set_status("WEATHER", "%s°C" % temp)
        self.bus.post("WEATHER", "%s · %s%s" % (
            data.get("city", ""), weather_text(current.get("weather_code")),
            " (cache)" if data.get("cached") else ""), "ok")
        rain = [int(value or 0) for value in data.get("rain_next", [])]
        peak = max(rain) if rain else 0
        threshold = float(self.config.get("weather.rain_alert_mm", 2.0) or 2.0)
        rain_mm = float(current.get("precipitation", 0) or 0)
        self._rain_peak = peak
        if rain_mm >= threshold:
            self._rain_alert = "chuva atual %.1f mm" % rain_mm
            if not self._rain_alert_reported:
                self.bus.post("ALERT", self._rain_alert, "warn")
                self._rain_alert_reported = True
        elif peak >= 60:
            self._rain_alert = "chance de chuva de %d%%" % peak
            if not self._rain_alert_reported:
                self.bus.post("ALERT", self._rain_alert + " nas próximas horas", "warn")
                self._rain_alert_reported = True
        else:
            self._rain_alert = ""
            self._rain_alert_reported = False
        self._refresh_alert()

        today = datetime.now().strftime("%Y-%m-%d")
        if self._briefed_on != today:
            self._briefed_on = today
            state = self.config.load_state()
            state["last_briefing"] = today
            self.config.save_state(state)
            text = (
                "<b>%s</b><br>"
                "CLIMA · %s°C, %s<br>"
                "CHUVA 6H · pico %d%%<br>"
                "AGENDA / IBOV / THE NEWS · fontes das fases 2 e 3"
                % (date_extenso(datetime.now()), temp, weather_text(current.get("weather_code")), peak)
            )
            self.command_page.set_brief(text)
            self.bus.post("BRIEF", "briefing matinal gerado", "ok")

    def _on_opencode(self, info):
        self._last_opencode = info
        self._sync_voice_context()
        if self._last_process:
            self.command_page.set_process(self._last_process, info)
        self.dev_page.set_opencode(info)
        self.stealth_page.set_opencode(info)
        state = "ATIVO %s%%" % info.get("cpu", 0) if info.get("active") else "EM ESPERA"
        self.bus.set_status("OPENCODE", state)
        if info.get("active"):
            self.bus.post("OPENCODE", "PIDs %s · sessão %s" % (
                ", ".join(str(pid) for pid in info.get("pids", [])), info.get("uptime", "—")), "ok")

    def _on_process(self, sample):
        self._last_process = sample
        self._sync_voice_context()
        self.telemetry.set_sample(sample)
        if self._last_opencode:
            self.command_page.set_process(sample, self._last_opencode)
        self.dev_page.set_process(sample)
        self.bus.set_status("CPU", "%s%%" % sample.get("cpu", 0))
        self.bus.set_status("RAM", "%.0f%%" % sample.get("ram_pct", 0))
        self.bus.set_status("NET", "%.2f Mb/s" % sample.get("net_mbps", 0))
        self.bus.set_status("PROC", str(sample.get("process_count", 0)))
        if sample.get("ram_pct", 0) >= 90 and not self._ram_critical:
            self.bus.post("ALERT", "RAM crítica: %.0f%%" % sample["ram_pct"], "crit")
            self._ram_critical = True
        elif sample.get("ram_pct", 0) < 85 and self._ram_critical:
            self._ram_critical = False
            self.bus.post("ALERT", "RAM normalizada", "ok")
        self._refresh_alert()

    def _refresh_alert(self):
        if self._ram_critical:
            self.stealth_page.set_alert("RAM CRÍTICA %.0f%%" % self._last_process.get("ram_pct", 0), "crit")
        elif self._rain_alert:
            self.stealth_page.set_alert(self._rain_alert, "warn")
        else:
            self.stealth_page.set_alert("NENHUM", "muted")

    def _on_startup(self, data):
        self.dev_page.set_startup(data)
        self.bus.set_status("STARTUP", "%s itens" % len(data.get("items", [])))

    def _on_market(self, data):
        self._last_market = data
        self.command_page.set_market(data)
        items = data.get("items", [])
        if not data.get("ok"):
            self.bus.set_status("IBOV", "OFF")
            self.bus.post("BOLSA", data.get("error", "sem cotações"), "warn")
            return
        quotes = {item.get("key"): item for item in items}
        ibov = quotes.get("ibov") or (items[0] if items else {})
        self.bus.set_status("IBOV", ibov.get("price_text", "—"))
        self.bus.post("BOLSA", " · ".join("%s %s" % (
            item.get("label", ""), item.get("price_text", "—")) for item in items[:4])
            + (" · CACHE" if data.get("cached") else ""), "warn" if data.get("cached") else "ok")

    def _on_feeds(self, data):
        self._last_laws = data
        self.command_page.set_laws(data)
        count = len(data.get("items", []))
        self.bus.set_status("LEIS", "%s RSS" % count)
        if data.get("ok"):
            first = data["items"][0] if data.get("items") else {}
            self.bus.post("LEIS", "%s manchetes · %s%s" % (
                count, first.get("source", ""),
                ": " + first.get("title", "")[:70] if first else ""),
                "warn" if data.get("cached") else "ok")
        else:
            self.bus.post("LEIS", data.get("error", "RSS indisponível"), "warn")

    def _on_news(self, data):
        self._last_news = data
        self.command_page.set_news(data)
        items = data.get("items", [])
        nodes = data.get("nodes") or nodes_from_items(items)
        self.command_page.set_map_nodes(nodes, bool(data.get("demo", False)))
        if bool(self.config.get("globe.focus_on_news", True)) and nodes and self.globe is not None:
            top = nodes[0]
            last = self.globe.last_target()
            if (last.get("label"), round(float(last.get("lat", 0)), 3),
                    round(float(last.get("lng", 0)), 3)) != (
                    str(top.get("city", "")), round(float(top.get("lat", 0)), 3),
                    round(float(top.get("lon", 0)), 3)):
                self._fly_to_node(top, "NEWS")
        self.bus.set_status("NEWS", "DEMO · %s" % len(nodes) if data.get("demo") else "%s nós" % len(nodes))
        if data.get("ok"):
            self.bus.post("NEWS", "mapa com %s nós · %s" % (
                len(nodes), "dados demo locais" if data.get("demo") else "RSS configurada"),
                "warn" if data.get("cached") else "ok")
        else:
            self.bus.post("NEWS", data.get("error", "sem edição"), "warn")

    def _on_gmail(self, data):
        self.command_page.set_gmail(data)
        if data.get("ok"):
            count = int(data.get("count", 0))
            self.bus.set_status("GMAIL", "%d não lidos" % count)
            self.bus.post("GMAIL", "%d não lidos%s" % (
                count, " · cache" if data.get("cached") else ""),
                "warn" if data.get("cached") else "ok")
        else:
            self.bus.set_status("GMAIL", "OFF")
            self.bus.post("GMAIL", data.get("error", "Gmail indisponível"), "warn")

    def _on_agenda(self, data):
        self.command_page.set_agenda(data)
        if data.get("ok"):
            count = int(data.get("count", 0))
            self.bus.set_status("AGENDA", "%d eventos" % count)
            self.bus.post("AGENDA", "%d eventos%s" % (
                count, " · cache" if data.get("cached") else ""),
                "warn" if data.get("cached") else "ok")
        else:
            self.bus.set_status("AGENDA", "OFF")
            self.bus.post("AGENDA", data.get("error", "Agenda indisponível"), "warn")

    def _kill_process(self, pid, name):
        if int(pid) == os.getpid():
            self.bus.post("PROC", "a HUD nao pode encerrar a si mesma", "warn")
            return
        protected = {str(item).lower() for item in self.config.get("monitor.protected_processes", [])}
        if str(name).lower() in protected:
            self.bus.post("PROC", "%s esta na lista de proteção" % name, "warn")
            return
        answer = QMessageBox.question(
            self, "Encerrar processo",
            "Encerrar <b>%s</b> (PID %s)?<br>Pode causar perda de dados não salvos."
            % (name, pid), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            QThreadPool.globalInstance().start(KillTask(pid, name, self.bus))

    def _toggle_startup(self, item, enabled):
        warning = ""
        if "severino" in item.get("name", "").lower():
            warning = "<br><b>Atenção:</b> isto controla o autostart do próprio S.E.V.E.R.I.N.O."
        if bool(self.config.get("startup.confirm_before_toggle", True)):
            answer = QMessageBox.question(
                self, "Inicialização do Windows",
                "%s <b>%s</b> na inicialização?%s" % (
                    "Ativar" if enabled else "Desativar", item.get("name", ""), warning),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        ok, message = self.startup_manager.set_enabled(item, enabled)
        self.bus.post("STARTUP", message, "ok" if ok else "crit")
        self._on_startup(self.startup_poller.poll())

    # ------------------------------------------------------------------
    def _edge(self, point):
        margin = 8
        rect = self.rect()
        left = point.x() <= margin
        right = point.x() >= rect.width() - margin
        top = point.y() <= margin
        bottom = point.y() >= rect.height() - margin
        edges = Qt.Edges()
        if left:
            edges |= Qt.LeftEdge
        if right:
            edges |= Qt.RightEdge
        if top:
            edges |= Qt.TopEdge
        if bottom:
            edges |= Qt.BottomEdge
        return edges if edges else None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            edges = self._edge(event.position().toPoint())
            if edges:
                handle = self.windowHandle()
                if handle:
                    handle.startSystemResize(edges)
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        edges = self._edge(event.position().toPoint())
        if edges:
            if edges & Qt.LeftEdge and edges & Qt.TopEdge or edges & Qt.RightEdge and edges & Qt.BottomEdge:
                self.setCursor(Qt.SizeFDiagCursor)
            elif edges & Qt.RightEdge and edges & Qt.TopEdge or edges & Qt.LeftEdge and edges & Qt.BottomEdge:
                self.setCursor(Qt.SizeBDiagCursor)
            elif edges & Qt.LeftEdge or edges & Qt.RightEdge:
                self.setCursor(Qt.SizeHorCursor)
            else:
                self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def toggle_visibility(self):
        if self.isHidden():
            self.show()
            stealth = "STEALTH" in self.tabs.tabText(self.tabs.currentIndex()).upper()
            self._set_pollers_throttled(stealth)
            self.command_page.mini_host.set_lifecycle("discarded" if stealth else "active")
            self.refresh_all()
        elif self.isActiveWindow():
            self.hide()
            self._set_pollers_throttled(True)
            self.command_page.mini_host.set_lifecycle("frozen")
            return
        self.raise_()
        self.activateWindow()
        self.showNormal() if self.isMinimized() else None
        self._set_pollers_throttled(False)
        self.command_page.mini_host.set_lifecycle("active")
        self.refresh_all()

    def toggle_maximize(self):
        if self._fullscreen:
            self.exit_fullscreen()
            return
        if self._maximized:
            self.showNormal()
            if self._restore_geometry:
                self.setGeometry(self._restore_geometry)
        else:
            self._restore_geometry = self.geometry()
            self.showMaximized()
        self._maximized = not self._maximized

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F11:
            self.toggle_fullscreen()
            event.accept()
            return
        if event.key() == Qt.Key_Escape and self.overlay.is_open():
            self.overlay.close_overlay()
            event.accept()
            return
        modifiers = event.modifiers()
        if (event.key() == Qt.Key_V and
                (modifiers & Qt.ControlModifier) and (modifiers & Qt.ShiftModifier) and
                QApplication.focusWidget() is not self.title_bar.voice_input):
            self._voice_trigger()
            event.accept()
            return
        if (event.key() == Qt.Key_D and
                (modifiers & Qt.ControlModifier) and (modifiers & Qt.ShiftModifier)):
            self._snapshot()
            event.accept()
            return
        if event.key() == Qt.Key_Escape and self._fullscreen:
            self.exit_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def enter_fullscreen(self):
        if self._fullscreen:
            return
        self._fs_restore_geometry = self.geometry()
        self.outer.setContentsMargins(0, 0, 0, 0)
        self._fullscreen = True
        self.showFullScreen()
        self.title_bar.fs_button.setText("❐")
        self.title_bar.fs_button.setToolTip("Sair da tela cheia (F11 ou Esc)")
        self.bus.post("VIEW", "tela cheia sem bordas · F11/Esc para sair", "ok")

    def exit_fullscreen(self):
        if not self._fullscreen:
            return
        self.showNormal()
        if self._fs_restore_geometry:
            self.setGeometry(self._fs_restore_geometry)
        self.outer.setContentsMargins(8, 8, 8, 8)
        self._fullscreen = False
        self.title_bar.fs_button.setText("⛶")
        self.title_bar.fs_button.setToolTip("Tela cheia sem bordas (F11)")
        self.bus.post("VIEW", "janela restaurada", "info")

    def toggle_fullscreen(self):
        if self._fullscreen:
            self.exit_fullscreen()
        else:
            self.enter_fullscreen()

    def _on_autostart_toggled(self, enabled):
        try:
            ok, message = set_self_registered(enabled)
            self.bus.post("STARTUP", message, "ok" if ok else "warn")
        except Exception as exc:
            self.bus.post("STARTUP", "falha ao atualizar inicialização: %s" % exc, "warn")
        try:
            self.dev_page.set_autostart(is_self_registered())
        except Exception:
            pass

    @staticmethod
    def _collect_texts(widget):
        values = []
        for child in [widget] + widget.findChildren(QWidget):
            text = ""
            if hasattr(child, "text"):
                try:
                    text = child.text()
                except Exception:
                    text = ""
            elif hasattr(child, "toPlainText"):
                try:
                    text = child.toPlainText()
                except Exception:
                    text = ""
            value = str(text or "").strip()
            if value and value not in values:
                values.append(value)
        return values

    def describe_screen(self):
        """Snapshot legível de todos os workspaces e cards, sem sair da máquina."""
        result = {}
        for index in range(self.tabs.count()):
            name = self.tabs.tabText(index)
            page = self.tabs.widget(index)
            if hasattr(page, "describe_widgets"):
                result[name] = page.describe_widgets()
            else:
                result[name] = {"texts": self._collect_texts(page)}
        result["NUCLEO"] = {"texts": [self.title_bar.core.describe()]}
        result["TELEMETRIA"] = {"texts": self.telemetry.describe()}
        result["SYSTEM_LOG"] = {"texts": self.log_bar.describe()}
        result["HOLO_OVERLAY"] = {"texts": self.overlay.describe()}
        result["VOZ"] = {"texts": self.voice.describe()}
        result["GLOBO"] = {"texts": self.globe.describe() if self.globe is not None else ["OFF"]}
        result["MOBILE"] = {"texts": self.mobile.describe() if self.mobile is not None else ["OFF"]}
        result["ISOLAMENTO"] = {"texts": isolation_describe()}
        return result

    def dump_screen(self, path=None):
        candidate = resolve_local(path, "hud_screen.json") if path else None
        target = Path(candidate) if candidate else (ROOT / "hud_screen.json")
        try:
            with open(str(target), "w", encoding="utf-8") as handle:
                json.dump(self.describe_screen(), handle, ensure_ascii=False, indent=2)
            self.bus.post("LEITURA", "snapshot da tela salvo em %s" % target.name, "ok")
            return True, str(target)
        except OSError as exc:
            self.bus.post("LEITURA", "falha ao salvar snapshot: %s" % exc, "warn")
            return False, str(exc)

    def closeEvent(self, event):
        for poller in self._all_pollers():
            try:
                poller.stop()
            except Exception:
                pass
        self.clock_timer.stop()
        self.overlay.close_overlay()
        self.voice.stop()
        for worker in list(self._mobile_workers):
            if worker.isRunning():
                worker.wait(1500)
        if self.mobile is not None:
            self.mobile.stop()
        if self.globe is not None:
            self.globe.stop()
        self.hotkey.close()
        try:
            QApplication.instance().removeEventFilter(self._key_filter)
        except Exception:
            pass
        self.bus.post("BOOT", "HUD encerrado", "info")
        super().closeEvent(event)
