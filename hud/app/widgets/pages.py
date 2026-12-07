"""Os tres workspaces: COMANDO, DEV e STEALTH.

O MODO COMANDO tem um núcleo central permanente: voz no topo, globo 3D,
card de foco/capa e dock na base. Os seis widgets modulares fluem nas faixas
laterais; a gaveta do Dock abre ao lado sem cobrir o globo.
"""

import random
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSplitter,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import ui_scale
from ..modules.clock_weather import date_extenso, weather_text
from ..theme import AMBER, CYAN, GREEN, MUTED, RED, TEXT, display, mono, status_color
from .cards import HudCard
from .flow import FlowLayout
from .gauges import Gauge
from .holo_globe import HoloGlobe
from .mini_windows import MiniDrawer, MiniWindowDock
from .registry import assert_unique
from .six import (
    DailyWidget, MarketLawsWidget, SpotifyWidget, StreamingsWidget,
    SystemWidget, TheNewsWidget,
)
from .tactical_map import TacticalMap


def label(text="", size=8, color=TEXT, bold=False, wrap=False):
    item = QLabel(text)
    item.setFont(mono(size, bold))
    item.setStyleSheet("color: %s; background: transparent;" % color)
    item.setWordWrap(wrap)
    return item


class FocusCard(HudCard):
    """Card inferior do núcleo: briefing, alvo e capa do foco."""

    widget_key = "focus_center"
    briefing_requested = Signal()

    def __init__(self, config, parent=None):
        super().__init__("CENTRO · FOCO", "CENA · BRIEFING · ALVO DO GLOBO",
                         CYAN, parent)
        self.config = config
        self.setObjectName("focusCard")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setMinimumHeight(96)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.cover = QLabel("CAPA\nSEM ALVO", self)
        self.cover.setFont(mono(7))
        self.cover.setFixedWidth(74)
        self.cover.setMinimumHeight(46)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setWordWrap(True)
        self.cover.setStyleSheet(
            "background:#071523;color:%s;border:1px solid #17405A;" % MUTED)
        row.addWidget(self.cover, 0)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        self.brief_button = QPushButton("🌅 BRIEFING / CENA")
        self.brief_button.setToolTip("Resumo matinal e foco do globo na manchete")
        self.brief_button.clicked.connect(self.briefing_requested.emit)
        self.target_label = label("ALVO: PETRÓPOLIS/RJ", 7, MUTED, wrap=True)
        info.addWidget(self.brief_button, 0)
        info.addWidget(self.target_label, 0)
        info.addStretch(1)
        row.addLayout(info, 1)
        self.body.addLayout(row, 1)

    def set_target(self, text):
        self.target_label.setText("ALVO: %s" % str(text or "PETRÓPOLIS/RJ")[:90])

    def set_cover(self, art=None, caption=""):
        """Capa do foco: bytes de imagem ou texto curto quando offscreen."""
        if art:
            from PySide6.QtGui import QPixmap

            pixmap = QPixmap()
            if pixmap.loadFromData(bytes(art)):
                self.cover.setPixmap(pixmap.scaled(
                    74, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                return
        self.cover.setText("CAPA\n%s" % str(caption or "SEM ALVO")[:26])


class _MosaicCompat:
    """Adapter somente-leitura para ferramentas antigas que esperam ``mosaic``."""

    def __init__(self, page):
        self.page = page
        self.column_map = {}

    @property
    def cards(self):
        result = []
        for widget in self.page.all_cards:
            key = getattr(widget, "widget_key", widget.accessibleName())
            result.append({
                "widget": widget,
                "key": key,
                "weight": 1.0,
                "geometry": [
                    widget.geometry().x(), widget.geometry().y(),
                    widget.geometry().width(), widget.geometry().height(),
                ],
            })
        return result

    def set_focus(self, key):
        self.page._focus_key = str(key)

    def set_pulse(self, _value):
        return None

    def relayout(self, seed=None):
        self.page.relayout(seed)

    def describe_all(self):
        return [{
            "key": item["key"],
            "title": getattr(item["widget"], "card_title", item["key"]),
            "texts": (item["widget"].describe()
                      if hasattr(item["widget"], "describe") else []),
            "geometry": item["geometry"],
        } for item in self.cards]


class CommandPage(QWidget):
    """Núcleo central fixo + cards fluidos + gaveta do Dock."""

    node_chosen = Signal(dict)
    globe_requested = Signal()
    briefing_requested = Signal()

    SIDE_GAP = 10

    def __init__(self, config, bus, parent=None):
        super().__init__(parent)
        self.setObjectName("commandPage")
        self.config = config
        self.bus = bus
        self.now = datetime.now()
        state = config.load_state()
        self.seed = int(state.get("layout_seed", config.get("layout.seed", 7)))
        self._collapsed = set(state.get("collapsed_cards", []) or [])
        self._focus_key = None

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(4)

        header = QHBoxLayout()
        header.addWidget(label("// MODO COMANDO · NÚCLEO CENTRAL", 8, CYAN, True))
        header.addWidget(
            label("voz · globo · foco · dock | cards ao redor", 7, MUTED), 0)
        header.addStretch(1)
        self.focus_label = label("FOCO: —", 8, GREEN, True)
        header.addWidget(self.focus_label)
        self.seed_label = label("SEED %04d" % (self.seed % 10000), 7, MUTED)
        header.addWidget(self.seed_label)
        self.shuffle_button = QPushButton("⟳ REEMBARALHAR")
        self.shuffle_button.setToolTip("Redistribui os cards sem mudar a prioridade")
        self.shuffle_button.clicked.connect(self._shuffle)
        header.addWidget(self.shuffle_button)
        self.reset_button = QPushButton("RESET LAYOUT")
        self.reset_button.setToolTip("Restaura posição, colapso e gaveta")
        self.reset_button.clicked.connect(self.reset_layout)
        header.addWidget(self.reset_button)
        root.addLayout(header)

        self.body = QWidget(self)
        self.body.setObjectName("orbitBody")
        root.addWidget(self.body, 1)

        # Faixas laterais com scroll transparente e layout fluido.
        self.left_scroll = QScrollArea(self.body)
        self.right_scroll = QScrollArea(self.body)
        for scroll, name in ((self.left_scroll, "orbitLeft"),
                             (self.right_scroll, "orbitRight")):
            scroll.setObjectName("orbitScroll")
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setStyleSheet("background: transparent;")
            ui_scale.skip_geometry(scroll)
            content = QWidget(scroll)
            content.setObjectName("orbitScrollContent")
            layout = FlowLayout(content, margin=0, spacing=self.SIDE_GAP)
            content.setLayout(layout)
            scroll.setWidget(content)

        # Núcleo permanente: voice → globo → foco/capa → dock.
        self.core = QWidget(self.body)
        self.core.setObjectName("coreShell")
        ui_scale.skip_geometry(self.core)
        core_layout = QVBoxLayout(self.core)
        core_layout.setContentsMargins(6, 6, 6, 4)
        core_layout.setSpacing(3)
        self.voice_label = label("🎙 VOZ · PRONTA", 8, GREEN, True, True)
        core_layout.addWidget(self.voice_label, 0)

        self.globe_holder = QWidget(self.core)
        self.globe_layout = QVBoxLayout(self.globe_holder)
        self.globe_layout.setContentsMargins(0, 0, 0, 0)
        self.globe_layout.setSpacing(0)
        self.globe_home_layout = self.globe_layout
        self.globe = (HoloGlobe(config, self.globe_holder)
                      if bool(config.get("globe.enabled", True)) else None)
        if self.globe is not None:
            self.globe_layout.addWidget(self.globe, 1)
            self.globe.target_changed.connect(self._on_globe_target)
        core_layout.addWidget(self.globe_holder, 1)

        self.focus_card = FocusCard(config, self.core)
        self.focus_card.briefing_requested.connect(self.briefing_requested.emit)
        core_layout.addWidget(self.focus_card, 0)

        self.dock = MiniWindowDock(config, self.core)
        self.dock.app_requested.connect(self.open_miniapp)
        core_layout.addWidget(self.dock, 0)

        # Mapa não ocupa card; o overlay o usa como projeção auxiliar.
        self.map = TacticalMap()
        self.map.node_selected.connect(self._on_node)
        self.map_host = QWidget(self)
        self.map_home_layout = QVBoxLayout(self.map_host)
        self.map_home_layout.setContentsMargins(0, 0, 0, 0)
        self.map_home_layout.addWidget(self.map, 1)
        self.map_host.hide()

        # Gaveta do Dock: as mini janelas vivem aqui, nunca sobre o globo.
        self.drawer = MiniDrawer(config, self.body)
        ui_scale.skip_geometry(self.drawer)
        self.drawer.bus = bus
        self.drawer.collapsed_changed.connect(self._apply_layout)
        self.mini_host = self.drawer.host
        self.mini_host.minimized_changed.connect(self.dock.set_window_state)
        self.mini_host.drawer_collapse_requested.connect(
            lambda: self.drawer.set_collapsed(True))

        # Seis widgets modulares, distribuídos livremente nas duas faixas.
        self.the_news = TheNewsWidget()
        self.market_laws = MarketLawsWidget(config)
        self.daily = DailyWidget(config)
        self.spotify = SpotifyWidget(config)
        self.streamings = StreamingsWidget(config)
        self.system = SystemWidget(config)
        widgets = [self.the_news, self.market_laws, self.daily,
                   self.spotify, self.streamings, self.system]
        assert_unique("MODO COMANDO", widgets)
        self.side_widgets = widgets
        self.all_cards = widgets + [self.focus_card]
        for widget in self.all_cards:
            ui_scale.skip_geometry(widget)
            widget.collapse_toggled.connect(self._on_card_collapsed)
            widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

        self.the_news.globe_requested.connect(self.globe_requested.emit)
        self.spotify.command_requested.connect(self._on_spotify_command)

        for key in self._collapsed:
            for widget in self.all_cards:
                if getattr(widget, "widget_key", "") == key:
                    widget.set_collapsed(True)

        self.mosaic = _MosaicCompat(self)
        self.focus_seconds = max(2, int(config.get("layout.focus_seconds", 8)))
        self._pulse_tick = 0
        self.pulse_timer = QTimer(self)
        self.pulse_timer.setInterval(120)
        self.pulse_timer.timeout.connect(self._pulse_focus)
        self.pulse_timer.start()
        self.auto_shuffle_minutes = max(0, int(config.get("layout.auto_shuffle_minutes", 0)))
        if self.auto_shuffle_minutes:
            self.shuffle_timer = QTimer(self)
            self.shuffle_timer.setInterval(self.auto_shuffle_minutes * 60000)
            self.shuffle_timer.timeout.connect(self._shuffle)
            self.shuffle_timer.start()

        self._apply_layout()
        self._advance_focus()

    # ------------------------------------------------------------------
    # Layout v2
    def _streams(self):
        """Duas faixas laterais, ordem determinística pelo seed."""
        rng = random.Random(self.seed)
        entries = []
        for widget in self.side_widgets:
            key = getattr(widget, "widget_key", widget.accessibleName())
            entries.append({"widget": widget, "key": key,
                            "weight": rng.uniform(0.82, 1.0)})
        rng.shuffle(entries)
        if not self.drawer.collapsed:
            # Gaveta aberta consome a faixa direita: todos os cards fluem à
            # esquerda para nenhum desaparecer.
            return entries, [], rng
        left, right = [], []
        for index, entry in enumerate(entries):
            (left if index % 2 == 0 else right).append(entry)
        return left, right, rng

    @staticmethod
    def _clear_stream(scroll):
        layout = scroll.widget().layout()
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)

    def _fill_stream(self, scroll, entries, rng):
        if not entries:
            return
        layout = scroll.widget().layout()
        min_width = ui_scale.px(150)
        gutter = ui_scale.px(4)
        width = max(min_width, scroll.viewport().width() - gutter)
        columns = max(1, min(3, width // min_width))
        slot = max(min_width, width // columns)
        for entry in entries:
            widget = entry["widget"]
            card_width = max(min_width, min(width,
                                           int(slot * entry["weight"])))
            widget.setFixedWidth(card_width)
            if widget.collapsed:
                widget.setFixedHeight(ui_scale.px(34))
            else:
                widget.setMinimumHeight(ui_scale.px(48))
                widget.setMaximumHeight(16777215)
            layout.addWidget(widget)
            widget.show()
        refresh = getattr(layout, "refresh", None)
        if callable(refresh):
            refresh()
        else:
            layout.invalidate()

    @staticmethod
    def _fit_scroll(scroll):
        """Reduz o conteúdo interno até o scrollbar vertical zerar."""
        content = scroll.widget()
        if content is None:
            return
        layout = content.layout()
        base = ui_scale.dynamic()
        fit = getattr(scroll, "_severinoFitScale", None)
        if fit is None or fit > base:
            fit = base
        for _ in range(6):
            available = scroll.viewport().height()
            if available <= 0:
                break
            if layout is not None and hasattr(layout, "heightForWidth"):
                needed = layout.heightForWidth(scroll.viewport().width())
            else:
                needed = content.sizeHint().height()
            if needed <= available:
                break
            # Reserva maior que um px de fonte: rótulos com wordWrap podem
            # ganhar uma linha depois que o event loop recomputa o layout.
            margin = max(ui_scale.px(24), int(available * 0.04))
            safe = max(1, available - margin)
            fit = min(fit, max(0.25, base * 0.80 * float(safe) / needed))
            ui_scale.apply_to_widget(content, fit)
            if layout is not None:
                refresh = getattr(layout, "refresh", None)
                if callable(refresh):
                    refresh()
                else:
                    layout.invalidate()
            content.updateGeometry()
            scroll.updateGeometry()
        ui_scale.apply_to_widget(content, fit)
        scroll._severinoFitScale = fit

    def _apply_layout(self, *_args):
        width, height = max(1, self.body.width()), max(1, self.body.height())
        gap = ui_scale.px(self.SIDE_GAP)
        drawer_w = (ui_scale.px(34) if self.drawer.collapsed
                    else MiniDrawer.width_hint(width))
        core_w = max(ui_scale.px(420), min(int(width * 0.46),
                                           width - 2 * (drawer_w + gap)))
        core_h = max(ui_scale.px(330), min(int(height * 0.82),
                                           height - ui_scale.px(20)))
        core_x = (width - core_w) // 2
        core_y = (height - core_h) // 2
        self.core.setGeometry(core_x, core_y, core_w, core_h)
        self.drawer.setGeometry(width - drawer_w, 0, drawer_w, height)
        self.drawer.raise_()

        side_w = max(0, (width - core_w) // 2 - gap)
        self.left_scroll.setGeometry(0, 0, side_w, height)
        right_x = core_x + core_w + gap
        right_w = max(0, width - drawer_w - gap - right_x)
        self.right_scroll.setVisible(bool(self.drawer.collapsed))
        self.right_scroll.setGeometry(right_x, 0, right_w, height)

        left, right, rng = self._streams()
        # Limpa as duas faixas antes de redistribuir: um card nunca fica
        # órfão no scroll escondido quando a gaveta abre ou fecha.
        self._clear_stream(self.left_scroll)
        self._clear_stream(self.right_scroll)
        self._fill_stream(self.left_scroll, left, rng)
        self._fill_stream(self.right_scroll, right, rng)
        self._fit_scroll(self.left_scroll)
        if self.right_scroll.isVisible():
            self._fit_scroll(self.right_scroll)
        self._fit_scroll(self.drawer.body)
        self.drawer.fit_windows()
        self.core.raise_()

    def relayout(self, seed=None):
        if seed is not None:
            self.seed = int(seed)
            self.seed_label.setText("SEED %04d" % (self.seed % 10000))
        self._apply_layout()

    def reset_layout(self):
        state = self.config.load_state()
        state["collapsed_cards"] = []
        state["layout_seed"] = int(self.config.get("layout.seed", 7))
        self.config.save_state(state)
        self.seed = int(state["layout_seed"])
        self._collapsed.clear()
        for widget in self.all_cards:
            widget.set_collapsed(False)
        self.drawer.set_collapsed(False)
        self.seed_label.setText("SEED %04d" % (self.seed % 10000))
        self._apply_layout()
        self.bus.post("LAYOUT", "núcleo central e cards restaurados", "ok")

    def _on_card_collapsed(self, title, collapsed):
        key = ""
        for widget in self.all_cards:
            if getattr(widget, "card_title", "") == title:
                key = getattr(widget, "widget_key", "")
                break
        if collapsed:
            self._collapsed.add(key)
        else:
            self._collapsed.discard(key)
        state = self.config.load_state()
        state["collapsed_cards"] = sorted(self._collapsed)
        self.config.save_state(state)
        QTimer.singleShot(0, self._apply_layout)

    def _pulse_focus(self):
        self._pulse_tick += 1
        step = max(1, int(self.focus_seconds * 1000 / 120))
        if self._pulse_tick % step == 0:
            self._advance_focus()

    def _advance_focus(self):
        keys = [getattr(widget, "widget_key", "") for widget in self.side_widgets]
        if not keys:
            return
        index = self._pulse_tick // max(1, int(self.focus_seconds * 1000 / 120))
        key = keys[index % len(keys)]
        self._focus_key = key
        titles = {getattr(widget, "widget_key", ""):
                  getattr(widget, "card_title", widget.accessibleName())
                  for widget in self.side_widgets}
        self.focus_label.setText("FOCO: %s" % titles.get(key, key.upper()))

    def _shuffle(self):
        self.seed = (self.seed * 1103515245 + 12345) & 0x7FFFFFFF
        state = self.config.load_state()
        state["layout_seed"] = self.seed
        self.config.save_state(state)
        self.relayout(self.seed)
        self.bus.post("LAYOUT", "cards reembaralhados · seed %d" % self.seed, "info")

    def _on_globe_target(self, target):
        self.focus_card.set_cover(caption=str(
            (target or {}).get("label", "ALVO")) if target else "SEM ALVO")

    def _on_node(self, node):
        self.bus.post("MAPA", "%s · %s — %s" % (
            node.get("code", "??"), node.get("city", "—"), node.get("title", ""))[:150], "info")
        self.node_chosen.emit(dict(node))

    def open_miniapp(self, key):
        """Abre ou foca uma mini janela; chamado pelo dock, voz e mobile."""
        return self.drawer.open(str(key or ""))

    def _on_spotify_command(self, name):
        requester = getattr(self, "spotify_command", None)
        if requester is not None:
            requester(str(name))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_layout()

    # ------------------------------------------------------------------
    # Setters usados pelos workers do HudWindow.
    def set_clock(self, now):
        self.now = now or datetime.now()
        self.daily.set_clock(self.now)

    def set_weather(self, data):
        self.daily.set_weather(data)

    def set_traffic(self, data):
        self.daily.set_traffic(data)

    def set_brief(self, text):
        self.daily.set_brief(text)

    def set_market(self, data):
        self.market_laws.set_market(data)

    def set_laws(self, data):
        self.market_laws.set_laws(data)

    def set_breaking(self, data):
        self.market_laws.set_breaking(data)

    def set_news(self, data):
        self.the_news.set_news(data)

    def set_spotify(self, data):
        self.spotify.set_spotify(data)

    def set_streamings(self, data):
        self.streamings.set_streamings(data)

    def set_system(self, data):
        self.system.set_system(data)

    def set_process(self, sample, opencode=None):
        self.system.set_process(sample, opencode)

    def set_gmail(self, data):
        # A antiga card de mensagens foi absorvida pelo dock/HoloOverlay.
        return None

    def set_agenda(self, data):
        # A antiga card de agenda foi absorvida pelo Cotidiano.
        return None

    def set_map_nodes(self, nodes, demo=False):
        self.map.set_nodes(nodes, demo)

    def describe_widgets(self):
        return {
            "header": [self.focus_label.text(), self.seed_label.text()],
            "cards": self.mosaic.describe_all(),
            "dock": self.dock.describe(),
            "mini_windows": self.mini_host.describe(),
        }


class DevPage(QWidget):
    """Workspace DEV: OpenCode, processos, medidores e inicializacao."""

    kill_requested = Signal(int, str)
    startup_toggled = Signal(dict, bool)
    autostart_toggled = Signal(bool)

    def __init__(self, config, bus, parent=None):
        super().__init__(parent)
        self.config = config
        self.bus = bus
        self.sample = None

        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        oc = HudCard("OPENCODE · LIVE", "PROCESSO · SESSÃO · CONTEXTO (ESTIMATIVA)", CYAN)
        self.oc_state = label("OPENCODE: —", 11, CYAN, True)
        self.oc_meta = label("PIDs: —\nSessão: —\nCPU: —\nRAM: —", 8, TEXT, wrap=True)
        self.context_bar = QProgressBar()
        self.context_bar.setRange(0, 1000)
        self.context_bar.setFormat("CONTEXTO %p%")
        self.context_bar.setStyleSheet("QProgressBar::chunk { background: %s; }" % CYAN)
        self.oc_file = label("Último arquivo: —", 8, MUTED, wrap=True)
        oc.body.addWidget(self.oc_state)
        oc.body.addWidget(self.oc_meta)
        oc.body.addWidget(self.context_bar)
        oc.body.addWidget(self.oc_file)
        left_layout.addWidget(oc, 2)

        proc = HudCard("GERENCIADOR TÁTICO", "TOP 5 · ENCERRAMENTO COM CONFIRMAÇÃO", AMBER)
        controls = QHBoxLayout()
        controls.addWidget(label("Ordenar:", 8, MUTED))
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["RAM", "CPU"])
        self.sort_combo.setFixedWidth(90)
        self.sort_combo.currentTextChanged.connect(self._refresh_table)
        controls.addWidget(self.sort_combo)
        self.proc_count = label("", 8, MUTED)
        controls.addWidget(self.proc_count)
        controls.addStretch(1)
        proc.body.addLayout(controls)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["PID", "PROCESSO", "RAM MB", "CPU %", "CARGA", "[X]"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for column, width in ((0, 72), (2, 80), (3, 70), (4, 120), (5, 42)):
            self.table.setColumnWidth(column, width)
        self.table.setFixedHeight(210)
        proc.body.addWidget(self.table)
        left_layout.addWidget(proc, 3)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        gauges = HudCard("MEDIDORES GLOBAIS", "CPU / RAM / TRÁFEGO DE REDE", GREEN)
        gauge_row = QHBoxLayout()
        self.g_cpu = Gauge("CPU", 100, "%")
        self.g_ram = Gauge("RAM", 100, "%")
        self.g_net = Gauge("REDE", float(config.get("monitor.network_max_mbps", 10)), "Mb/s")
        for gauge in (self.g_cpu, self.g_ram, self.g_net):
            gauge_row.addWidget(gauge)
        gauges.body.addLayout(gauge_row)
        right_layout.addWidget(gauges, 1)

        startup = HudCard("STARTUP APPS", "HKCU RUN + SHELL:STARTUP", AMBER)
        auto_row = QHBoxLayout()
        auto_row.setContentsMargins(0, 0, 4, 4)
        self.autostart_check = QCheckBox("Iniciar S.E.V.E.R.I.N.O. com o Windows")
        self.autostart_check.setToolTip("Registro HKCU\\Run · não exige administrador")
        self.autostart_check.stateChanged.connect(
            lambda state: self.autostart_toggled.emit(int(state) == int(Qt.Checked))
        )
        auto_row.addWidget(self.autostart_check)
        auto_row.addStretch(1)
        startup.body.addLayout(auto_row)
        self.startup_table = QTableWidget(0, 5)
        self.startup_table.setHorizontalHeaderLabels(["ATIVO", "ITEM", "ORIGEM", "COMANDO", "AÇÃO"])
        self.startup_table.verticalHeader().hide()
        self.startup_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.startup_table.setAlternatingRowColors(True)
        startup_header = self.startup_table.horizontalHeader()
        startup_header.setSectionResizeMode(3, QHeaderView.Stretch)
        for column, width in ((0, 58), (1, 170), (2, 110), (4, 96)):
            self.startup_table.setColumnWidth(column, width)
        startup.body.addWidget(self.startup_table)
        right_layout.addWidget(startup, 2)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 4)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.addWidget(splitter)

    def set_process(self, sample):
        self.sample = sample
        self.g_cpu.set_value(sample.get("cpu", 0))
        self.g_ram.set_value(sample.get("ram_pct", 0))
        self.g_net.set_value(sample.get("net_mbps", 0), float(self.config.get("monitor.network_max_mbps", 10)))
        self.proc_count.setText("%s processos · RX %.2f GB / TX %.2f GB" % (
            sample.get("process_count", 0), sample.get("net_rx_gb", 0), sample.get("net_tx_gb", 0)))
        self._refresh_table()

    def _refresh_table(self):
        if not self.sample:
            return
        rows = self.sample.get("top_ram" if self.sort_combo.currentText() == "RAM" else "top_cpu", [])
        protected = {str(name).lower() for name in self.config.get("monitor.protected_processes", [])}
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = [str(row["pid"]), row["name"], "%.1f" % row["rss_mb"], "%.1f" % row["cpu"]]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter if column != 1 else Qt.AlignLeft | Qt.AlignVCenter)
                self.table.setItem(row_index, column, item)
            bar = QProgressBar()
            maximum = max(1.0, max(entry.get("rss_mb", 0) for entry in rows))
            bar.setRange(0, int(maximum * 10))
            bar.setValue(int(row["rss_mb"] * 10))
            bar.setFormat("%.0f" % row["rss_mb"])
            self.table.setCellWidget(row_index, 4, bar)

            button = QPushButton("X")
            button.setToolTip("Encerrar %s (PID %s)" % (row["name"], row["pid"]))
            unsafe = str(row["name"]).lower() in protected
            button.setEnabled(not unsafe)
            button.clicked.connect(
                lambda _checked=False, pid=row["pid"], name=row["name"]:
                self.kill_requested.emit(pid, name))
            self.table.setCellWidget(row_index, 5, button)

    def set_opencode(self, info):
        active = info.get("active", False)
        self.oc_state.setText("OPENCODE: %s" % ("ATIVO" if active else "EM ESPERA"))
        self.oc_state.setStyleSheet("color: %s;" % (GREEN if active else MUTED))
        self.oc_meta.setText(
            "PIDs: %s\nSessão: %s\nCPU soma: %s%%\nRAM soma: %s MB\nArquivos de sessão: %s bytes" % (
                ", ".join(str(pid) for pid in info.get("pids", [])) or "—",
                info.get("uptime", "—"), info.get("cpu", 0), info.get("rss_mb", 0),
                info.get("context_bytes", 0),
            )
        )
        self.context_bar.setValue(int(info.get("context_pct", 0) * 10))
        self.oc_file.setText("Último arquivo: %s%s" % (
            info.get("last_file", "—"),
            " · " + info.get("last_stamp", "") if info.get("last_stamp") else ""))

    def set_autostart(self, enabled):
        self.autostart_check.blockSignals(True)
        self.autostart_check.setChecked(bool(enabled))
        self.autostart_check.blockSignals(False)

    def set_startup(self, data):
        items = data.get("items", [])
        self._startup_items = items
        self.startup_table.setRowCount(len(items))
        for row_index, item in enumerate(items):
            state = QTableWidgetItem("●" if item["enabled"] else "○")
            state.setTextAlignment(Qt.AlignCenter)
            state.setForeground(QColor(GREEN if item["enabled"] else MUTED))
            self.startup_table.setItem(row_index, 0, state)
            self.startup_table.setItem(row_index, 1, QTableWidgetItem(item["name"]))
            self.startup_table.setItem(row_index, 2, QTableWidgetItem(item["location"]))
            self.startup_table.setItem(row_index, 3, QTableWidgetItem(item["command"]))
            button = QPushButton("DESATIVAR" if item["enabled"] else "ATIVAR")
            button.setEnabled(bool(item.get("writable")))
            if not item.get("writable"):
                button.setToolTip("Requer administrador para alterar HKLM")
            button.clicked.connect(
                lambda _checked=False, entry=item, enable=not item["enabled"]:
                self.startup_toggled.emit(entry, enable))
            self.startup_table.setCellWidget(row_index, 4, button)


class StealthPage(QWidget):
    """Barra minima: hora, clima, OpenCode e alertas criticos."""

    def __init__(self, config, bus, parent=None):
        super().__init__(parent)
        self.config = config
        self.bus = bus
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.addStretch(1)

        bar = HudCard("S.E.V.E.R.I.N.O. // STEALTH", "BARRA COMPACTA · ALTERNE AS ABAS", CYAN)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.lbl_time = label("—", 13, CYAN, True)
        self.lbl_time.setFont(display(18))
        self.lbl_weather = label("CLIMA: —", 9, TEXT)
        self.lbl_oc = label("OPENCODE: —", 9, GREEN)
        self.lbl_alert = label("ALERTAS: NENHUM", 9, MUTED)
        for widget in (self.lbl_time, self.lbl_weather, self.lbl_oc, self.lbl_alert):
            widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            row.addWidget(widget)
        bar.body.addLayout(row)
        root.addWidget(bar)
        root.addStretch(2)

    def set_clock(self, now):
        self.lbl_time.setText(now.strftime("%H:%M:%S") + "  " + date_extenso(now))

    def set_weather(self, data):
        if data.get("ok"):
            current = data.get("current", {})
            self.lbl_weather.setText("CLIMA: %s°C · %s" % (
                current.get("temperature_2m", "?"), weather_text(current.get("weather_code"))))
        else:
            self.lbl_weather.setText("CLIMA: INDISPONÍVEL")

    def set_opencode(self, info):
        active = info.get("active")
        self.lbl_oc.setText("OPENCODE: %s · %s" % (
            "ATIVO" if active else "EM ESPERA", info.get("uptime", "—")))
        self.lbl_oc.setStyleSheet("color: %s;" % (GREEN if active else MUTED))

    def set_alert(self, text, level="muted"):
        self.lbl_alert.setText("ALERTAS: " + text)
        self.lbl_alert.setStyleSheet("color: %s;" % (
            RED if level == "crit" else AMBER if level == "warn" else status_color(level)))
