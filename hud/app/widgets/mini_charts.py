"""Mini-gráficos locais para o card de bolsa/leis (sem dependências extras)."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import CYAN, GREEN, LINE, MUTED, RED, mono


class MiniSpark(QWidget):
    """Sparkline compacta: série real de fechamentos + variação do dia."""

    def __init__(self, title="", color=CYAN, parent=None):
        super().__init__(parent)
        self._title = title
        self._color = QColor(color)
        self._series = []
        self._change = None
        self.setFixedHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("%s · série de 5 dias (Yahoo Finance)" % title)

    def set_series(self, values, change_pct=None):
        series = []
        for value in values or []:
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number > 0:
                series.append(number)
        self._series = series[-30:]
        self._change = change_pct
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.fillRect(rect, QColor(5, 12, 24, 190))
        painter.setPen(QPen(QColor(LINE), 1))
        painter.drawRect(rect)
        painter.setPen(QPen(QColor(LINE).lighter(12), 1))
        for fraction in (0.42, 0.68):
            y = rect.top() + rect.height() * fraction
            painter.drawLine(QPointF(rect.left() + 3, y), QPointF(rect.right() - 3, y))

        if len(self._series) >= 2:
            low = min(self._series)
            high = max(self._series)
            span = high - low or max(1.0, high * 0.002)
            left = 5.0
            right = max(left + 4.0, self.width() - 5.0)
            top = 21.0
            bottom = max(top + 3.0, self.height() - 6.0)
            points = []
            for index, value in enumerate(self._series):
                x = left + (right - left) * index / float(len(self._series) - 1)
                y = bottom - (bottom - top) * (value - low) / span
                points.append(QPointF(x, y))
            fill = QPolygonF(points + [
                QPointF(right, bottom), QPointF(left, bottom)])
            brush_color = QColor(self._color)
            brush_color.setAlpha(38)
            painter.setBrush(QBrush(brush_color))
            painter.setPen(Qt.NoPen)
            painter.drawPolygon(fill)
            painter.setPen(QPen(self._color, 1.6))
            painter.drawPolyline(QPolygonF(points))
            painter.setBrush(self._color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(points[-1], 2.2, 2.2)
        else:
            painter.setFont(mono(7))
            painter.setPen(QColor(MUTED))
            painter.drawText(rect, Qt.AlignCenter, "SEM SÉRIE")

        painter.setFont(mono(7, True))
        painter.setPen(QColor(self._color))
        painter.drawText(QRectF(4, 2, self.width() - 8, 12),
                         Qt.AlignLeft, self._title[:12])
        if self._change is not None:
            try:
                change = float(self._change)
                text = "%+.2f%%" % change
                color = GREEN if change >= 0 else RED
            except (TypeError, ValueError):
                text, color = "—", MUTED
            painter.setPen(QColor(color))
            painter.drawText(QRectF(4, 2, self.width() - 8, 12),
                             Qt.AlignRight, text)
