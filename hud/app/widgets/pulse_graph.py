"""Osciloscópio de telemetria: histórico recente de CPU e rede."""

from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import CYAN, GREEN, LINE, MUTED, mono


class PulseGraph(QWidget):
    def __init__(self, parent=None, samples=120, network_max=10.0):
        super().__init__(parent)
        self.history = deque(maxlen=max(30, int(samples)))
        self.network_max = max(1.0, float(network_max))
        self.setMinimumSize(220, 54)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Pulso ao vivo · verde CPU · ciano rede")

    def push(self, cpu, network):
        try:
            cpu_value = max(0.0, min(100.0, float(cpu)))
        except (TypeError, ValueError):
            cpu_value = 0.0
        try:
            net_value = max(0.0, float(network))
        except (TypeError, ValueError):
            net_value = 0.0
        self.history.append((cpu_value, net_value))
        self.update()

    def describe(self):
        if not self.history:
            return ["PULSO: aguardando amostras"]
        cpu, net = self.history[-1]
        return ["PULSO CPU %.0f%% · REDE %.2f Mb/s" % (cpu, net)]

    def _scale_network(self):
        observed = max((value[1] for value in self.history), default=0.0)
        return max(self.network_max * 0.25, min(self.network_max, observed * 1.2) if observed else self.network_max)

    def _draw_series(self, painter, rect, index, scale, color):
        if len(self.history) < 2:
            return
        points = []
        for position, sample in enumerate(self.history):
            x = rect.left() + rect.width() * position / (len(self.history) - 1)
            y = rect.bottom() - rect.height() * min(1.0, sample[index] / scale)
            points.append(QPointF(x, y))
        polygon = QPolygonF(points)
        glow = QColor(color)
        glow.setAlpha(55)
        painter.setPen(QPen(glow, 6, Qt.SolidLine))
        painter.drawPolyline(polygon)
        painter.setPen(QPen(QColor(color), 2, Qt.SolidLine))
        painter.drawPolyline(polygon)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(2, 2, self.width() - 4, self.height() - 4)
        painter.fillRect(rect, QColor(4, 10, 20, 190))
        painter.setPen(QPen(QColor(LINE), 1))
        painter.drawRect(rect)
        for step in (0.25, 0.5, 0.75):
            y = rect.bottom() - rect.height() * step
            painter.setPen(QPen(QColor(LINE).lighter(20), 1))
            painter.drawLine(rect.left(), y, rect.right(), y)

        net_scale = self._scale_network()
        self._draw_series(painter, rect.adjusted(2, 2, -2, -2), 0, 100.0, GREEN)
        self._draw_series(painter, rect.adjusted(2, 2, -2, -2), 1, net_scale, CYAN)

        painter.setFont(mono(7))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(rect.left() + 5, rect.top() + 2, 200, 12),
                         Qt.AlignLeft, "PULSO · CPU / REDE")
