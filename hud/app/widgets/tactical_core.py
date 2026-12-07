"""Relógio central com anéis táticos girando em direções opostas."""

import math
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..modules.clock_weather import date_extenso
from ..theme import CYAN, GREEN, MUTED, display, mono


class CoreClock(QWidget):
    """Núcleo visual do cabeçalho: hora, data e dois anéis contra-rotativos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(360, 54)
        self.setToolTip("Núcleo temporal · anéis táticos contra-rotativos")
        self._now = datetime.now()
        self._angle = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._rotate)
        self.timer.start()

    def set_time(self, now=None):
        self._now = now or datetime.now()
        self.update()

    def describe(self):
        return "%s · %s" % (self._now.strftime("%H:%M:%S"), date_extenso(self._now))

    def _rotate(self):
        self._angle = (self._angle + 0.7) % 360.0
        self.update()

    def _ring(self, painter, center, radius, angle, color, reverse=False):
        painter.setPen(QPen(QColor(MUTED).lighter(50), 2))
        painter.drawEllipse(center, radius, radius)

        direction = -1 if reverse else 1
        span = 250.0
        steps = 48
        points = []
        for index in range(steps + 1):
            degrees = angle + direction * span * index / steps
            radians_value = math.radians(degrees)
            points.append((
                center.x() + radius * math.cos(radians_value),
                center.y() + radius * math.sin(radians_value),
            ))
        glow = QColor(color)
        glow.setAlpha(55)
        painter.setPen(QPen(glow, 7))
        for first, second in zip(points, points[1:]):
            painter.drawLine(first[0], first[1], second[0], second[1])
        painter.setPen(QPen(QColor(color), 2))
        for first, second in zip(points, points[1:]):
            painter.drawLine(first[0], first[1], second[0], second[1])

        for index in range(12):
            degrees = angle + index * 30.0
            radians_value = math.radians(degrees)
            inner = radius - 4
            outer = radius + 3
            painter.setPen(QPen(QColor(color), 1))
            painter.drawLine(
                center.x() + inner * math.cos(radians_value),
                center.y() + inner * math.sin(radians_value),
                center.x() + outer * math.cos(radians_value),
                center.y() + outer * math.sin(radians_value),
            )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        width = float(self.width())
        height = float(self.height())
        center_y = height / 2.0
        left = QRectF(20, center_y - 20, 40, 40).center()
        right = QRectF(width - 60, center_y - 20, 40, 40).center()

        self._ring(painter, left, 19.0, self._angle, CYAN)
        self._ring(painter, right, 19.0, -self._angle * 0.8, GREEN, reverse=True)

        painter.setPen(QColor(CYAN))
        painter.setFont(display(14, True))
        painter.drawText(QRectF(70, 2, width - 140, 26), Qt.AlignCenter,
                         self._now.strftime("%H:%M:%S"))
        painter.setFont(mono(7))
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(70, 30, width - 140, 18), Qt.AlignCenter,
                         date_extenso(self._now)[:52])
