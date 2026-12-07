"""Varredura de radar circular para o card de clima."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import CYAN, GREEN, LINE, MUTED, mono


class WeatherRadar(QWidget):
    """Anéis de alcance + varredura giratória + blips de chuva."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(118, 118)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setToolTip("Radar de chuva · varredura Open-Meteo")
        self._angle = 0.0
        self._rain = []
        self._wind = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(70)
        self.timer.timeout.connect(self._rotate)
        self.timer.start()

    def set_weather(self, data):
        if not data or not data.get("ok"):
            self._rain = []
            self.update()
            return
        self._rain = [max(0, int(value or 0)) for value in data.get("rain_next", [])]
        try:
            self._wind = float(data.get("current", {}).get("wind_speed_10m", 0) or 0)
        except (TypeError, ValueError):
            self._wind = 0.0
        self.update()

    def _rotate(self):
        self._angle = (self._angle + 1.6) % 360.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(6, 6, self.width() - 12, self.height() - 12)
        center = rect.center()
        radius = min(rect.width(), rect.height()) / 2.0
        painter.fillRect(rect, QColor(4, 10, 20, 170))
        painter.setPen(QPen(QColor(LINE), 1))
        painter.drawEllipse(center, radius, radius)

        for fraction in (0.33, 0.66):
            painter.setPen(QPen(QColor(LINE).lighter(25), 1))
            painter.drawEllipse(center, radius * fraction, radius * fraction)
        painter.setPen(QPen(QColor(LINE).lighter(15), 1))
        painter.drawLine(center.x() - radius, center.y(), center.x() + radius, center.y())
        painter.drawLine(center.x(), center.y() - radius, center.x(), center.y() + radius)

        sweep = QColor(GREEN)
        sweep.setAlpha(34)
        painter.setBrush(sweep)
        painter.setPen(Qt.NoPen)
        painter.drawPie(rect, int(-self._angle * 16), 48 * 16)

        angle = math.radians(self._angle)
        tip = QPointF(center.x() + radius * math.cos(angle),
                      center.y() + radius * math.sin(angle))
        painter.setPen(QPen(QColor(GREEN), 2))
        painter.drawLine(center, tip)

        for index, chance in enumerate(self._rain[:6]):
            if chance <= 0:
                continue
            degrees = index * 60.0 + (self._wind % 20.0)
            radians_value = math.radians(degrees)
            distance = radius * (0.25 + 0.6 * min(1.0, chance / 100.0))
            point = QPointF(center.x() + distance * math.cos(radians_value),
                            center.y() + distance * math.sin(radians_value))
            size = 2.0 + 4.0 * min(1.0, chance / 100.0)
            color = QColor(CYAN if chance < 50 else GREEN)
            color.setAlpha(90 + int(140 * min(1.0, chance / 100.0)))
            painter.setBrush(color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(point, size, size)

        painter.setFont(mono(7))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(0, self.height() - 13, self.width(), 12),
                         Qt.AlignCenter, "RADAR · 6H")
