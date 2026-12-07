"""HoloOverlay: gaveta lateral da HUD (cards, voz e popups).

Abrir um card nunca esconde nem desloca o núcleo central: o painel fica
ancorado à direita. WebEngine é criado ao abrir e destruído com
deleteLater() ao fechar; cookies são persistentes.
"""

import html as html_lib
import json
import os
import re
import unicodedata
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve, QEvent, QObject, QPropertyAnimation, QRect, QTimer, QUrl, Qt, Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QPushButton, QTabWidget, QTextBrowser,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..isolation import web_profile
from ..theme import AMBER, CYAN, GREEN, MUTED, RED, jarvis_extra_stylesheet, mono, status_color
from .cards import HudCard
from .effects import apply_glow, pulse_glow

# Curvas de easing por nome (config sci_fi.overlay_easing); nome inválido
# cai para Linear — nunca derruba a abertura do overlay.
_EASING_BY_NAME = {
    "Linear": QEasingCurve.Linear,
    "OutCubic": QEasingCurve.OutCubic,
    "InOutCubic": QEasingCurve.InOutCubic,
    "OutBack": QEasingCurve.OutBack,
    "OutQuad": QEasingCurve.OutQuad,
}


def _json_default(value):
    """Capas e thumbs chegam como bytes; nunca derrubem o slot do Qt."""
    if isinstance(value, bytes):
        return "<%d bytes>" % len(value)
    if isinstance(value, (set, tuple)):
        return list(value)
    if isinstance(value, Path):
        return str(value)
    return str(value)


try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
        QWebEngineView = None
except Exception:
    QWebEngineView = None

WEB = Path(__file__).resolve().parent.parent / "web"

# CSS puro (sem <style>): injetado via insertAdjacentHTML no <head>.
DARK_CSS = """
html,body{background:#060B16!important;color:#C8E6F2!important;
  font-family:'JetBrains Mono',Consolas,monospace!important}
::selection{background:rgba(0,243,255,.28)!important}
a{color:#00F3FF!important}iframe{border:0!important}
"""

CLIMA_TABS = (
    ("RADAR & NUVENS · WINDY", "https://windy.com"),
    ("VENTO GLOBAL 3D", "https://nullschool.net"),
    ("MAPA DE RAIOS AO VIVO", "https://blitzortung.org"),
)

MENSAGENS_TABS = (
    ("PROTONMAIL", "https://proton.me"),
    ("GMAIL", "https://mail.google.com"),
    ("WHATSAPP WEB", "https://web.whatsapp.com"),
)


def messages_tabs(config=None):
    """URLs de mensagens vêm de config.json (miniapps.*_url), quando definidas."""
    def url(key, default):
        return str(config.get("miniapps.%s_url" % key, default)) if config else default

    return (
        ("PROTONMAIL", url("protonmail", MENSAGENS_TABS[0][1])),
        ("GMAIL", url("gmail", "https://mail.google.com")),
        ("WHATSAPP WEB", url("whatsapp", MENSAGENS_TABS[2][1])),
    )

VOICE_OVERLAYS = (
    (("radar de chuva", "radar de nuvens", "windy", "nuvens"), "clima", 0),
    (("vento global", "nullschool", "correntes de ar"), "clima", 1),
    (("raios", "blitzortung", "trovões"), "clima", 2),
    (("gráfico da bolsa", "grafico da bolsa", "tradingview", "ibov", "cotação", "cotacao"), "mercado", 0),
    (("leis", "manchete", "notícia", "noticia", "jornal"), "mercado", 1),
    (("processos", "portas", "rede local", "opencode", "monitor local"), "monitor", 0),
    (("protonmail", "gmail", "whatsapp", "mensagens"), "mensagens", 0),
    (("globo", "holo globe", "mapa tático", "mapa tatico"), "globo", 0),
    # Foco do globo (dez/2026, camada voice-first): "mostra no globo a
    # notícia", "foca no globo no clima" — abre o globo e voa (fly_to)
    # até o lugar da notícia/clima, em vez de só abrir o painel.
    (("foca no globo", "mostra no globo", "globo na noticia", "globo no clima",
      "globo na notícia", "aponta o globo"), "globo", 0),
)


def slug(text):
    value = unicodedata.normalize("NFKD", str(text or ""))
    value = "".join(char for char in value if not unicodedata.combining(char)).lower()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def kind_for_card(card):
    """Mapeia qualquer HudCard para (kind, aba_inicial)."""
    title = slug(getattr(card, "card_title", ""))
    if "globo" in title or "globe" in title or "mapa tatico" in title:
        return "globo", 0
    if "clima" in title or "briefing" in title:
        return "clima", 0
    if "the news" in title or "noticias" in title:
        return "mercado", 1
    if "bolsa" in title or "leis" in title:
        return "mercado", 0
    if "monitor" in title or "opencode" in title or "processo" in title:
        return "monitor", 0
    if "mensagem" in title or "gmail" in title or "proton" in title:
        return "mensagens", 0
    return "geral", 0


VOICE_VERBS = (
    "abrir", "abre", "abra", "mostra", "mostrar", "mostre", "exibe", "exibir",
    "bota", "coloca", "traz", "traga", "veja", "ver", "expandir", "expande",
    " abre o", "detalhes", "dossie",
)


def kind_for_voice(text):
    """Intenção de expandir: aceita qualquer verbo natural, não só 'abrir'."""
    value = slug(text)
    if not any(slug(verb) in value for verb in VOICE_VERBS):
        return None
    for keys, kind, tab in VOICE_OVERLAYS:
        if any(slug(key) in value for key in keys):
            return kind, tab
    return None


# Tamanho do overlay expandido (dez/2026): ~82% da HUD, lido de
# ``overlay.open_ratio`` em config.json (padrão 0.82). Clique em qualquer
# card OU comando de voz ("expande o clima", "abre o painel da bolsa")
# chamam o mesmo caminho: ``expand_panel(kind, tab, place)`` — o globo,
# quando há ``place``, recebe ``fly_to()`` para o lugar da notícia/clima.
OPEN_RATIO_DEFAULT = 0.82


def expand_panel(kind, tab=0, place=None):
    """Contrato de expansão (dez/2026): devolve o que a HUD precisa abrir.

    ``kind``/``tab`` vêm de ``kind_for_card`` (clique) ou de
    ``kind_for_voice`` (voz); ``place`` é o lugar geocodificado da
    notícia/clima (``{"name", "lat", "lon"}``) ou None. A HUD usa o
    retorno para abrir o HoloOverlay em ~82% e, com ``place``, voar o
    globo até ele. Esta função não abre nada sozinha — ela só deixa o
    comportamento explícito e testável sem Qt.
    """
    return {"kind": kind, "tab": int(tab), "place": place,
            "open_ratio": OPEN_RATIO_DEFAULT, "expand": True}


class CardClickFilter(QObject):
    """Detecta clique no corpo de qualquer HudCard, em qualquer workspace."""

    clicked = Signal(object)

    def watch(self, card):
        """Instala o filtro no card e em todos os filhos atuais/futuros."""
        card.installEventFilter(self)
        for child in card.findChildren(QWidget):
            child.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                child.installEventFilter(self)
            return False
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            if isinstance(obj, (QAbstractButton, QComboBox, QLineEdit, QListWidget,
                                QTextBrowser, QTreeWidget)):
                return False
            node = obj
            while node is not None:
                if hasattr(node, "node_selected") or hasattr(node, "view"):
                    return False
                if isinstance(node, HudCard):
                    self.clicked.emit(node)
                    break
                node = node.parentWidget()
        return False


class _Backdrop(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(2, 5, 12, 168))

    def mousePressEvent(self, event):
        parent = self.parentWidget()
        if parent is not None and hasattr(parent, "close_overlay"):
            parent.close_overlay()


class HoloOverlay(QWidget):
    """Modal translúcido, ~82% da HUD, com abas internas e WebEngine sob demanda."""

    opened = Signal(str)
    closed = Signal()

    def __init__(self, config, bus, parent=None):
        super().__init__(parent)
        self.config = config
        self.bus = bus
        self.kind = ""
        self.title = ""
        # O globo pertence ao núcleo central; o overlay nunca o registra.
        self.tactical_map = None
        self._map_home = None
        self._profile = None
        self._views = {}
        self._lazy_urls = {}
        self._animation = None
        self.hide()
        self.backdrop = _Backdrop(parent) if parent is not None else None

        self.setStyleSheet("""
            QWidget{background:rgba(4,8,18,.94);color:#C8E6F2}
            QTabWidget::pane{border:1px solid #17405A;background:rgba(4,8,18,.94)}
            QTabBar::tab{background:#0A1424;color:#6E93A8;padding:7px 12px;
              border:1px solid #17405A;font-family:'JetBrains Mono';font-size:9px}
            QTabBar::tab:selected{color:#00F3FF;border-bottom:2px solid #00F3FF}
            QPushButton{background:#0A1424;color:#00F3FF;border:1px solid #17405A;
              padding:5px 10px;font-family:'JetBrains Mono';font-size:9px}
        """ + jarvis_extra_stylesheet())

        header = QHBoxLayout()
        header.setContentsMargins(16, 10, 16, 6)
        self.title_label = QLabel("// HOLO OVERLAY", self)
        self.title_label.setFont(mono(12, True))
        self.title_label.setStyleSheet("color: %s; background: transparent;" % CYAN)
        apply_glow(self.title_label, CYAN, blur=12, alpha=110)
        self.status_label = QLabel("", self)
        self.status_label.setFont(mono(8))
        self.status_label.setStyleSheet("color: %s; background: transparent;" % MUTED)
        close = QPushButton("[ESC / FECHAR]")
        close.clicked.connect(self.close_overlay)
        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.status_label)
        header.addWidget(close)

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(6)
        root.addLayout(header)
        root.addWidget(self.tabs, 1)

    # ------------------------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(4, 8, 18, 240))
        border = QColor(CYAN)
        border.setAlpha(190)
        painter.setPen(QPen(border, 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        cut = 20
        painter.setPen(QPen(border, 3))
        painter.drawLine(0, cut, 0, 0)
        painter.drawLine(0, 0, cut, 0)
        painter.drawLine(self.width() - cut, self.height(), self.width(), self.height())
        painter.drawLine(self.width(), self.height(), self.width(), self.height() - cut)

    def _configure_profile(self):
        """Perfil isolado: cookies e cache ficam dentro da instalação local."""
        if QWebEngineView is None:
            return None
        try:
            if self._profile is None:
                self._profile = web_profile(self)
            return self._profile
        except Exception:
            return None

    def _web_view(self):
        if QWebEngineView is None:
            view = QTextBrowser(self.tabs)
            view.setHtml("<h3>WEBENGINE INDISPONÍVEL</h3>")
        else:
            view = QWebEngineView(self.tabs)
            profile = self._configure_profile()
            if profile is not None:
                try:
                    from PySide6.QtWebEngineCore import QWebEnginePage
                    view.setPage(QWebEnginePage(profile, view))
                except Exception:
                    pass
            view.loadFinished.connect(lambda _ok, v=view: self._inject(v))
        view.setStyleSheet("background:#060B16;color:#C8E6F2;font-size:10px;")
        return view

    def _set_html(self, view, html, base=None):
        """WebEngine aceita baseUrl; QTextBrowser (fallback) aceita só o html."""
        if QWebEngineView is None:
            view.setHtml(html)
        else:
            view.setHtml(html, base if base is not None else QUrl())

    def _inject(self, view):
        if QWebEngineView is None or not hasattr(view, "page"):
            return
        try:
            view.page().runJavaScript(
                "document.head && document.head.insertAdjacentHTML("
                "'beforeend',%s);" % json.dumps("<style>%s</style>" % DARK_CSS,
                                            default=_json_default))
        except Exception:
            pass

    def _add_web_tab(self, label, url=None, html=None, load=False):
        index = self.tabs.count()
        view = self._web_view()
        self._views[index] = view
        if html is not None:
            self._set_html(view, html, QUrl.fromLocalFile(str(WEB) + "/"))
        elif url:
            self._lazy_urls[index] = url
            if load and hasattr(view, "setUrl"):
                view.setUrl(QUrl(url))
        self.tabs.addTab(view, label)
        return view

    def _on_tab_changed(self, index):
        url = self._lazy_urls.pop(index, None)
        if url:
            view = self._views.get(index)
            if view is not None and hasattr(view, "setUrl"):
                view.setUrl(QUrl(url))
            else:
                view = self._views.get(index)
                if view is not None:
                    view.setHtml("<h3>ABRINDO %s</h3><p>%s</p>" % (
                        html_lib.escape(str(url)), html_lib.escape(str(url))))

    def _cfg(self, key, default=None):
        return self.config.get(key, default) if self.config is not None else default

    def _tab_holding(self, widget):
        for index in range(self.tabs.count()):
            panel = self.tabs.widget(index)
            if panel is widget or (panel is not None and widget in panel.findChildren(type(widget))):
                return index
        return None

    def _release_widget(self, widget, home):
        if widget is None or home is None:
            return
        index = self._tab_holding(widget)
        if index is not None:
            self.tabs.removeTab(index)
        try:
            home.insertWidget(0, widget)
        except Exception:
            home.addWidget(widget)
        if hasattr(widget, "set_active"):
            widget.set_active(True)

    def _release_map(self):
        self._release_widget(self.tactical_map, self._map_home)
        self._map_home = None

    def attach_map(self, tactical_map, home_layout):
        """Registra o mapa tático para dividir a aba com o globo."""
        self.tactical_map = tactical_map
        self._map_home = home_layout

    def _clear(self):
        self._release_map()
        for view in list(self._views.values()):
            try:
                if hasattr(view, "stop"):
                    view.stop()
                view.setParent(None)
                view.deleteLater()
            except Exception:
                pass
        self._views.clear()
        self._lazy_urls.clear()
        kept = {id(self.tactical_map)} if self.tactical_map is not None else set()
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if widget is not None and id(widget) not in kept:
                widget.setParent(None)
                widget.deleteLater()

    # ------------------------------------------------------------------
    def show_at(self, kind, data=None, title=None, tab=None):
        if not bool(self._cfg("overlay.enabled", True)):
            return
        data = dict(data or {})
        self._configure_profile()
        self._clear()
        self.kind = str(kind or "geral")
        self.title = str(title or self._title_for(self.kind))
        self.title_label.setText("// %s" % self.title)
        self.status_label.setText(str(data.get("updated", "")))

        builder = getattr(self, "_build_" + self.kind, self._build_generic)
        builder(data)
        if tab is not None and 0 <= int(tab) < self.tabs.count():
            self.tabs.setCurrentIndex(int(tab))
        self._on_tab_changed(self.tabs.currentIndex())

        # Overlay é uma gaveta: nunca cobre o núcleo/globo central.
        if self.backdrop is not None:
            self.backdrop.hide()
        self.raise_()
        self._animate_open()
        self.show()
        # A sincronização precisa acontecer com o widget visível.
        self._on_tab_changed(self.tabs.currentIndex())
        self.opened.emit(self.kind)

    def _animate_open(self):
        parent = self.parentWidget()
        if parent is None:
            return
        ratio = float(self._cfg("overlay.open_ratio", 0.34))
        width = max(360, min(520, int(parent.width() * ratio)))
        height = max(320, int(parent.height()) - 36)
        target = self.parent_geometry(width, height)
        # Abertura estilo Jarvis (dez/2026): começa em 88% do tamanho e
        # desacelera até o fim (OutCubic), em vez de crescer linear.
        start = self.parent_geometry(int(width * 0.88), int(height * 0.88))
        self.setGeometry(start)
        if self._animation is not None:
            self._animation.stop()
        self._animation = QPropertyAnimation(self, b"geometry", self)
        self._animation.setDuration(int(self._cfg("overlay.animation_ms", 240)))
        easing = _EASING_BY_NAME.get(
            str(self._cfg("sci_fi.overlay_easing", "OutCubic")), QEasingCurve.Linear)
        if not bool(self._cfg("sci_fi.enabled", True)):
            easing = QEasingCurve.Linear
        self._animation.setEasingCurve(QEasingCurve(easing))
        self._animation.setStartValue(start)
        self._animation.setEndValue(target)
        self._animation.start()
        # Brilho de foco no título enquanto o painel abre.
        pulse_glow(self.title_label, CYAN, blur=16, alpha=180)

    def parent_geometry(self, width, height):
        parent = self.parentWidget()
        pw = parent.width() if parent else width + 60
        ph = parent.height() if parent else height + 60
        width = min(width, max(320, pw - 24))
        height = min(height, max(240, ph - 24))
        # Gaveta ancorada à direita: o centro com o globo fica livre.
        return QRect(pw - width - 12, (ph - height) // 2, width, height)

    def close_overlay(self):
        if not self.isVisible():
            return
        if self.backdrop is not None:
            self.backdrop.hide()
        self.hide()
        self._clear()
        self.closed.emit()

    def is_open(self):
        return self.isVisible()

    def describe(self):
        texts = [self.title or "HOLO OVERLAY FECHADO"]
        for index in range(self.tabs.count()):
            texts.append("ABA %d: %s" % (index + 1, self.tabs.tabText(index)))
        return texts

    # ------------------------------------------------------------------
    def _title_for(self, kind):
        return {
            "clima": "CLIMA · RADAR & NUVENS",
            "mercado": "BOLSA / LEIS · TRADINGVIEW",
            "monitor": "MONITOR LOCAL · PROCESSOS E REDE",
            "mensagens": "MENSAGENS · PROTON / GMAIL / WHATSAPP",
            "globo": "HOLO GLOBE 2.5D · COMANDO TÁTICO",
        }.get(kind, "VISÃO EXPANDIDA")

    def _build_clima(self, data):
        for label, url in CLIMA_TABS:
            self._add_web_tab(label, url=url)
        # O globo nunca sai do núcleo central: a aba mostra só dados/URLs.
        text = QTextBrowser(self.tabs)
        text.setStyleSheet("background:#060B16;color:#C8E6F2;font-size:10px;")
        text.setHtml("<pre>%s</pre>" % html_lib.escape(
            json.dumps(data.get("weather", {}), ensure_ascii=False, indent=2,
                       default=_json_default)[:4000]))
        self.tabs.addTab(text, "DADOS OPEN-METEO")

    def _build_mercado(self, data):
        page = WEB / "tradingview.html"
        self._add_web_tab("TRADINGVIEW · IBOV + USDBRL",
                          url=QUrl.fromLocalFile(str(page)).toString(), load=True)
        reader = QWidget(self.tabs)
        layout = QVBoxLayout(reader)
        layout.setContentsMargins(8, 8, 8, 8)
        listing = QListWidget(reader)
        listing.setStyleSheet("background:#060B16;color:#00F3FF;font-size:10px;")
        article = self._web_view()
        article.setMinimumHeight(200)
        items = list((data.get("news", {}) or {}).get("items", [])) + \
                list((data.get("laws", {}) or {}).get("items", []))
        for item in items:
            listing.addItem("%s · %s" % (
                item.get("source", "FONTE"), str(item.get("title", ""))[:120]))
        listing.itemClicked.connect(lambda row: self._open_article(row, article, items))
        layout.addWidget(listing, 1)
        layout.addWidget(article, 2)
        self.tabs.addTab(reader, "LEIS / NOTÍCIAS · LEITOR")

    def _open_article(self, row, view, items):
        listing = row.listWidget()
        index = listing.currentRow() if listing is not None else 0
        item = items[index] if 0 <= index < len(items) else {}
        link = str(item.get("link", ""))
        if link.startswith("http") and hasattr(view, "setUrl"):
            view.setUrl(QUrl(link))
        else:
            view.setHtml("<h3 style='color:#00F3FF'>%s</h3><p>%s</p>" % (
                html_lib.escape(str(item.get("title", "Sem matéria"))),
                html_lib.escape(str(item.get("summary", "")))))

    def _build_monitor(self, data):
        tree = QTreeWidget(self.tabs)
        tree.setHeaderLabels(["PID", "PROCESSO", "RAM MB", "CPU %"])
        tree.setAlternatingRowColors(True)
        tree.setStyleSheet("background:#060B16;color:#C8E6F2;font-size:10px;")
        sample = data.get("process", {}) or {}
        for row in list(sample.get("top_ram", [])) + list(sample.get("top_cpu", [])):
            tree.addTopLevelItem(QTreeWidgetItem([
                str(row.get("pid", "")), str(row.get("name", "")),
                "%.1f" % float(row.get("rss_mb", 0)), "%.1f" % float(row.get("cpu", 0))]))
        self.tabs.addTab(tree, "ÁRVORE DE PROCESSOS")

        ports = QTreeWidget(self.tabs)
        ports.setHeaderLabels(["ESTADO", "LOCAL", "REMOTO", "PID"])
        ports.setStyleSheet("background:#060B16;color:#C8E6F2;font-size:10px;")
        try:
            import psutil
            for conn in psutil.net_connections(kind="inet")[:150]:
                local = "%s:%s" % (conn.laddr.ip if conn.laddr else "",
                                   conn.laddr.port if conn.laddr else "")
                remote = "%s:%s" % (conn.raddr.ip if conn.raddr else "",
                                    conn.raddr.port if conn.raddr else "")
                ports.addTopLevelItem(QTreeWidgetItem([
                    str(conn.status or ""), local, remote, str(conn.pid or "")]))
        except Exception as exc:
            ports.addTopLevelItem(QTreeWidgetItem(["ERRO", type(exc).__name__, "", ""]))
        self.tabs.addTab(ports, "PORTAS LOCAIS")

        nodes, edges = self._network_graph(data)
        graph = self._web_view()
        payload = json.dumps({"nodes": nodes, "edges": edges}, ensure_ascii=False,
                             default=_json_default)
        source = (WEB / "network_graph.html").read_text(encoding="utf-8")
        self._set_html(graph, source.replace("/*SEVERINO_DATA*/",
                                             "window.SEVERINO_DATA = %s;" % payload),
                       QUrl.fromLocalFile(str(WEB / "network_graph.html")))
        self.tabs.addTab(graph, "GRAFO DE CONEXÕES")

    def _network_graph(self, data):
        nodes, edges = [], []
        process = data.get("process", {}) or {}
        for row in list(process.get("top_ram", []))[:8] + list(process.get("top_cpu", []))[:6]:
            name = str(row.get("name", "proc"))
            if name not in [node["id"] for node in nodes]:
                nodes.append({"id": name, "kind": "process"})
                edges.append({"from": "LOCAL", "to": name})
        nodes.append({"id": "LOCAL", "kind": "host"})
        return nodes, edges

    def _build_mensagens(self, data):
        for label, url in messages_tabs(self.config):
            self._add_web_tab(label, url=url)

    def _build_globo(self, data):
        """Mapa tático ao lado; o globo permanece fixo no núcleo central."""
        stage = QWidget(self.tabs)
        split = QHBoxLayout(stage)
        split.setContentsMargins(4, 4, 4, 4)
        split.setSpacing(6)
        if self.tactical_map is not None:
            split.addWidget(self.tactical_map, 1)
        else:
            empty = QLabel("GLOBO ATIVO NO CENTRO DA HUD", stage)
            empty.setWordWrap(True)
            split.addWidget(empty, 1)
        self.tabs.addTab(stage, "MAPA TÁTICO · GLOBO NO CENTRO")

        panel = QTextBrowser(self.tabs)
        panel.setStyleSheet("background:#060B16;color:#00F3FF;font-size:10px;")
        target = data.get("target", {}) or {}
        panel.setHtml("<h3>%s</h3><p>%s</p><p>%s</p><p>%s</p>" % (
            html_lib.escape(str(target.get("label", "SEM ALVO"))),
            html_lib.escape(str(target.get("details", ""))),
            html_lib.escape(str(data.get("dossier", "SEM DOSSIÊ"))),
            html_lib.escape(str(target.get("updated", "")))))
        self.tabs.addTab(panel, "DOSSIÊ DO ALVO")

    def _build_generic(self, data):
        text = QTextBrowser(self.tabs)
        text.setStyleSheet("background:#060B16;color:#C8E6F2;font-size:10px;")
        text.setHtml("<pre>%s</pre>" % html_lib.escape(
            json.dumps(data, ensure_ascii=False, indent=2,
                       default=_json_default)[:6000]))
        self.tabs.addTab(text, "DADOS")


class ToastPopup(QWidget):
    """Popup curto e não modal para atualizações relevantes da HUD."""

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.ToolTip)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.hide()

        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.effect.setOpacity(0.0)

        self.label = QLabel("", self)
        self.label.setFont(mono(8))
        self.label.setWordWrap(True)
        self.label.setStyleSheet(
            "background:rgba(4,8,18,.94);color:#00F3FF;border:1px solid #00F3FF;"
            "padding:8px 12px;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._anim = None
        self._keys = {str(k).upper() for k in (
            self.config.get("overlay.popup_keys",
                            ["VOZ", "GLOBO", "ALERT", "BOLSA", "NEWS", "LEIS", "CONFIG"])
            or [])}

    def notify(self, key, message, level="info"):
        if not bool(self.config.get("overlay.enabled", True)):
            return
        if self._keys and str(key).upper() not in self._keys:
            return
        text = str(message or "").strip()
        if not text:
            return
        color = status_color(level)
        self.label.setStyleSheet(
            "background:rgba(4,8,18,.94);color:%s;border:1px solid %s;"
            "padding:8px 12px;" % (color, color))
        self.label.setText("<b>%s</b> · %s" % (
            html_lib.escape(str(key)[:18]), html_lib.escape(text[:170])))
        self.setFixedWidth(360)
        self.label.adjustSize()
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            self.move(parent.width() - self.width() - 28, 78)
        self.show()
        self.raise_()
        self._fade(1.0, 180)
        self._timer.start(int(self.config.get("overlay.popup_ms", 3200)))

    def _fade(self, target, duration):
        if self._anim is not None:
            self._anim.stop()
        self._anim = QPropertyAnimation(self.effect, b"opacity", self)
        self._anim.setDuration(duration)
        self._anim.setStartValue(self.effect.opacity())
        self._anim.setEndValue(target)
        self._anim.start()

    def _fade_out(self):
        self._fade(0.0, 260)
        QTimer.singleShot(280, self.hide)
