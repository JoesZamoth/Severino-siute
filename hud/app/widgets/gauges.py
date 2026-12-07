"""Medidores circulares de CPU, RAM e rede (desenho 100% Qt)."""

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import AMBER, CYAN, GREEN, MUTED, RED, display, mono


class Gauge(QWidget):
    def __init__(self, label, maximum=100.0, unit="%", parent=None):
        super().__init__(parent)
        self.label = label
        self.maximum = float(maximum) if maximum else 1.0
        self.unit = unit
        self.value = 0.0
        self.setMinimumSize(120, 116)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip(label + " — atualizado em tempo real")

    def set_value(self, value, maximum=None):
        if maximum is not None and maximum:
            self.maximum = float(maximum)
        try:
            self.value = max(0.0, min(float(value), self.maximum))
        except (TypeError, ValueError):
            self.value = 0.0
        self.update()

    def _color(self, fraction):
        if fraction < 0.5:
            return QColor(CYAN)
        if fraction < 0.75:
            return QColor(GREEN)
        if fraction < 0.9:
            return QColor(AMBER)
        return QColor(RED)

    def _arc(self, painter, rect, start, span, pen, color):
        cx = rect.center().x()
        cy = rect.center().y()
        rx = rect.width() / 2.0
        ry = rect.height() / 2.0
        steps = max(2, int(abs(span) / 4.0))
        painter.setPen(pen)
        previous = None
        for index in range(steps + 1):
            angle = math.radians(start + span * index / steps)
            point = (cx + rx * math.cos(angle), cy + ry * math.sin(angle))
            if previous is not None:
                painter.drawLine(previous[0], previous[1], point[0], point[1])
            previous = point
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        for point in (previous, (cx + rx * math.cos(math.radians(start)), cy + ry * math.sin(math.radians(start)))):
            if point is not None:
                painter.drawEllipse(point[0] - pen.width() / 2.0, point[1] - pen.width() / 2.0,
                                    pen.width(), pen.width())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) - 14
        rect = QRectF((self.width() - side) / 2.0, 4, side, side)
        fraction = min(1.0, self.value / self.maximum)

        track = QPen(QColor(MUTED).lighter(60), 7, Qt.SolidLine)
        self._arc(painter, rect, 135, 270, track, QColor(MUTED).lighter(60))

        color = self._color(fraction)
        value_pen = QPen(color, 7, Qt.SolidLine)
        self._arc(painter, rect, 135, 270 * fraction, value_pen, color)

        # Marcas graduadas.
        painter.setPen(QPen(QColor(30, 70, 92), 1))
        cx = rect.center().x()
        cy = rect.center().y()
        rx = rect.width() / 2.0 + 7
        ry = rect.height() / 2.0 + 7
        for angle_deg in range(135, 406, 45):
            angle = math.radians(angle_deg)
            painter.drawLine(cx + rx * math.cos(angle), cy + ry * math.sin(angle),
                             cx + (rx + 4) * math.cos(angle), cy + (ry + 4) * math.sin(angle))

        painter.setPen(color)
        painter.setFont(display(15))
        shown = self.value if self.unit != "%" else round(self.value)
        text = ("%g" % shown) + self.unit
        painter.drawText(QRectF(0, rect.center().y() - 24, self.width(), 30), Qt.AlignCenter, text)
        painter.setFont(mono(8))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(0, rect.center().y() + 8, self.width(), 18), Qt.AlignCenter, self.label)
