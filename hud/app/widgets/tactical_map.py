"""Mapa tatico mundial em SVG + nos de noticia, sem WebEngine e sem rede."""

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QToolTip, QWidget

from ..theme import AMBER, CYAN, GRID, MUTED, mono

# Mesmas coordenadas do painel WinForms (SeverinoCommand.cs), convertidas de lon/lat.
CONTINENTS = (
    ((-168, 65), (-160, 70), (-140, 70), (-128, 70), (-120, 72), (-110, 68),
     (-100, 70), (-90, 72), (-80, 73), (-70, 70), (-60, 60), (-55, 52),
     (-65, 45), (-70, 42), (-75, 35), (-81, 25), (-84, 22), (-90, 21),
     (-97, 18), (-105, 20), (-110, 24), (-115, 30), (-120, 34), (-125, 42),
     (-130, 50), (-140, 58), (-150, 60), (-160, 60), (-168, 65)),
    ((-81, 8), (-75, 10), (-70, 12), (-62, 10), (-52, 5), (-50, 0),
     (-44, -2), (-38, -6), (-35, -10), (-39, -16), (-45, -24), (-48, -28),
     (-52, -34), (-58, -38), (-62, -42), (-65, -48), (-68, -55), (-73, -52),
     (-75, -45), (-73, -38), (-71, -30), (-70, -20), (-75, -14), (-79, -6),
     (-81, 0), (-81, 8)),
    ((-10, 36), (-9, 43), (-5, 44), (-2, 48), (2, 51), (4, 53), (8, 54),
     (12, 55), (18, 55), (24, 57), (30, 60), (30, 66), (25, 70), (20, 70),
     (15, 68), (10, 63), (5, 60), (0, 58), (-5, 58), (-10, 60), (-10, 55),
     (-6, 50), (-9, 45), (-10, 36)),
    ((-17, 15), (-16, 21), (-10, 27), (-5, 32), (0, 36), (10, 37),
     (20, 32), (30, 31), (33, 28), (35, 24), (37, 18), (43, 11), (51, 11),
     (50, 4), (43, -2), (40, -10), (35, -18), (32, -25), (28, -32),
     (20, -35), (15, -35), (12, -28), (10, -18), (5, -5), (0, 4),
     (-8, 5), (-13, 9), (-17, 15)),
    ((30, 66), (40, 68), (55, 70), (70, 72), (90, 75), (110, 74), (130, 72),
     (150, 70), (160, 66), (170, 62), (180, 65), (180, 55), (160, 55),
     (150, 50), (143, 45), (135, 40), (130, 35), (125, 30), (122, 22),
     (115, 20), (110, 10), (105, 5), (100, 5), (98, 12), (95, 16),
     (90, 22), (85, 20), (80, 10), (75, 8), (72, 20), (68, 24), (62, 25),
     (57, 25), (50, 28), (45, 35), (40, 40), (35, 42), (30, 45),
     (28, 50), (30, 55), (30, 66)),
    ((113, -22), (115, -30), (120, -34), (130, -32), (138, -35), (145, -38),
     (150, -35), (153, -28), (150, -22), (145, -16), (140, -12), (132, -11),
     (125, -14), (118, -20), (113, -22)),
)

DEMO_NODES = (
    {"code": "BR", "country": "Brasil", "city": "Brasília", "lat": -15.79, "lon": -47.88,
     "title": "Congresso discute nova regra para o Orçamento"},
    {"code": "US", "country": "Estados Unidos", "city": "Washington", "lat": 38.91, "lon": -77.04,
     "title": "Federal Reserve mantém juros e sinaliza cortes"},
    {"code": "GB", "country": "Reino Unido", "city": "Londres", "lat": 51.51, "lon": -0.13,
     "title": "Banco da Inglaterra revisa previsão de inflação"},
    {"code": "JP", "country": "Japão", "city": "Tóquio", "lat": 35.68, "lon": 139.69,
     "title": "Bolsa de Tóquio fecha em alta após dados de exportação"},
    {"code": "DE", "country": "Alemanha", "city": "Berlim", "lat": 52.52, "lon": 13.40,
     "title": "Indústria alemã anuncia investimento em energia"},
    {"code": "CN", "country": "China", "city": "Pequim", "lat": 39.90, "lon": 116.41,
     "title": "Exportações chinesas crescem no trimestre"},
    {"code": "IN", "country": "Índia", "city": "Nova Délhi", "lat": 28.61, "lon": 77.21,
     "title": "Chuvas afetam safra e elevam preços locais"},
    {"code": "RU", "country": "Rússia", "city": "Moscou", "lat": 55.76, "lon": 37.62,
     "title": "Mercado energético acompanha novas sanções"},
    {"code": "ZA", "country": "África do Sul", "city": "Cidade do Cabo", "lat": -33.92, "lon": 18.42,
     "title": "Porto amplia capacidade de cargas"},
    {"code": "AU", "country": "Austrália", "city": "Sydney", "lat": -33.87, "lon": 151.21,
     "title": "Operadora anuncia nova rede de dados"},
    {"code": "MX", "country": "México", "city": "Cidade do México", "lat": 19.43, "lon": -99.13,
     "title": "Câmbio fecha estável após decisão do banco central"},
    {"code": "AR", "country": "Argentina", "city": "Buenos Aires", "lat": -34.60, "lon": -58.38,
     "title": "Bolsa local opera com volatilidade"},
)


def _svg_points(coords):
    return " ".join(
        "%.1f,%.1f" % ((lon + 180.0) * 1000.0 / 360.0, (90.0 - lat) * 500.0 / 180.0)
        for lon, lat in coords
    )


def _build_svg():
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 500" preserveAspectRatio="none">',
        '<defs><pattern id="g" width="25" height="25" patternUnits="userSpaceOnUse">'
        '<path d="M25 0 H0 V25" fill="none" stroke="%s" stroke-width="1"/></pattern></defs>' % GRID,
        '<rect width="1000" height="500" fill="url(#g)"/>',
    ]
    for coords in CONTINENTS:
        parts.append(
            '<polygon points="%s" fill="#0B2434" stroke="#1D5C78" stroke-width="1.2"/>'
            % _svg_points(coords)
        )
    parts.extend((
        '<line x1="0" y1="250" x2="1000" y2="250" stroke="#123044" stroke-width="1"/>',
        '<line x1="500" y1="0" x2="500" y2="500" stroke="#123044" stroke-width="1"/>',
        '<rect x="1" y="1" width="998" height="498" fill="none" stroke="#1D5C78" stroke-width="2"/>',
        '</svg>',
    ))
    return "".join(parts)


class TacticalMap(QWidget):
    """Renderiza o SVG uma vez e desenha os nos por cima, em tempo real."""

    node_selected = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(280, 150)
        self.nodes = [dict(node) for node in DEMO_NODES]
        self.selected = 0
        self.demo = True
        self._phase = 0
        self._renderer = QSvgRenderer(QByteArray(_build_svg().encode("utf-8")))
        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._pulse)
        self._timer.start()

    def set_nodes(self, nodes, demo=False):
        """Recebe lista de nos {code, country, city, lat, lon, title}."""
        try:
            clean = []
            for item in nodes or []:
                if not isinstance(item, dict):
                    continue
                clean.append({
                    "code": str(item.get("code", "??"))[:3],
                    "country": str(item.get("country", "—")),
                    "city": str(item.get("city", "—")),
                    "lat": float(item.get("lat", 0)),
                    "lon": float(item.get("lon", 0)),
                    "title": str(item.get("title", ""))[:120],
                })
            if not clean:
                return
            self.nodes = clean
            self.demo = bool(demo)
            self.selected = 0 if self.selected >= len(clean) else self.selected
            self.update()
        except Exception:
            # Um no mal formado nunca derruba o mapa.
            return

    def highlight(self, lat, lon, label=None):
        """Sincroniza o mapa com um alvo do globo (seleção bidirecional)."""
        try:
            lat, lon = float(lat or 0), float(lon or 0)
        except (TypeError, ValueError):
            return
        best, distance = None, None
        for index, node in enumerate(self.nodes):
            delta = (float(node["lat"]) - lat) ** 2 + (float(node["lon"]) - lon) ** 2
            if distance is None or delta < distance:
                best, distance = index, delta
        if best is not None and distance is not None and distance <= 625:
            self.selected = best
        else:
            target = {
                "code": "ALVO", "country": "ALVO SINCRONIZADO",
                "city": str(label or "alvo")[:40], "lat": lat, "lon": lon,
                "title": str(label or "alvo selecionado no globo")[:120],
            }
            self.nodes = [target] + list(self.nodes)[:11]
            self.selected = 0
        self.update()

    def _pulse(self):
        self._phase = (self._phase + 1) % 480
        self.update()

    def _point(self, node):
        width = max(1, self.width())
        height = max(1, self.height())
        return (
            (float(node["lon"]) + 180.0) * width / 360.0,
            (90.0 - float(node["lat"])) * height / 180.0,
        )

    def _hit(self, point):
        for index, node in enumerate(self.nodes):
            x, y = self._point(node)
            if (point.x() - x) ** 2 + (point.y() - y) ** 2 <= 144:
                return index
        return None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self._renderer.render(painter, QRectF(0, 0, self.width(), self.height()))

        for index, node in enumerate(self.nodes):
            x, y = self._point(node)
            active = index == self.selected
            color = QColor(AMBER if active else CYAN)
            radius = 6 if active else 3.5

            glow = QColor(color)
            glow.setAlpha(34)
            painter.setPen(Qt.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(QPointF(x, y), radius * 3.0, radius * 3.0)

            if active:
                ring = radius * 2.2 + (self._phase % 26)
                painter.setPen(QPen(QColor(AMBER).lighter(40), 1))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(QPointF(x, y), ring, ring)

            painter.setPen(QPen(color, 1))
            painter.setBrush(color)
            painter.drawEllipse(QPointF(x, y), radius, radius)
            painter.drawText(QPointF(x + 9, y + 3), node["code"])

        painter.setFont(mono(8, True))
        painter.setPen(QColor(CYAN))
        painter.drawText(QRectF(8, 5, self.width() - 16, 15), Qt.AlignLeft | Qt.AlignVCenter,
                         "MAPA MUNDI // %d NÓS" % len(self.nodes))
        painter.setFont(mono(7))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(8, self.height() - 18, self.width() - 16, 14),
                         Qt.AlignRight | Qt.AlignVCenter,
                         "DADOS DEMO · SEM REDE" if self.demo else "FONTE: RSS LOCAL")
        painter.end()

    def mouseMoveEvent(self, event):
        index = self._hit(event.position().toPoint())
        if index is None:
            self.unsetCursor()
            QToolTip.hideText()
            return
        node = self.nodes[index]
        self.setCursor(Qt.PointingHandCursor)
        QToolTip.showText(
            event.globalPosition().toPoint(),
            "%s · %s\n%s" % (node["country"], node["city"], node["title"]),
            self,
        )

    def mousePressEvent(self, event):
        index = self._hit(event.position().toPoint())
        if index is not None:
            self.selected = index
            self.update()
            self.node_selected.emit(dict(self.nodes[index]))
        super().mousePressEvent(event)
