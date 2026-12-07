"""Card tatico com cantos chanfrados, scanlines e acento holografico."""

import random

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from .. import ui_scale
from ..theme import CYAN, GLASS_COLOR, MUTED, PANEL, display, mono


def _layout_items(layout, visible):
    """Mostra/oculta recursivamente os itens de um QBoxLayout."""
    if layout is None:
        return
    for index in range(layout.count()):
        item = layout.itemAt(index)
        widget = item.widget()
        if widget is not None:
            widget.setVisible(visible)
        elif item.layout() is not None:
            _layout_items(item.layout(), visible)


class HudCard(QFrame):
    collapse_toggled = Signal(str, bool)

    def __init__(self, title, subtitle="", accent=CYAN, parent=None):
        super().__init__(parent)
        self.card_title = title
        self.card_subtitle = subtitle
        self.accent = QColor(accent)
        self.setObjectName("hudCard")
        self.setAccessibleName(title)
        self.setMinimumHeight(ui_scale.px(140))
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self._collapsed = False
        self.collapse_button = QPushButton("[-]", self)
        self.collapse_button.setObjectName("cardCollapse")
        self.collapse_button.setToolTip("Recolher card (o layout é salvo)")
        self.collapse_button.setFixedSize(ui_scale.px(22), ui_scale.px(18))
        self.collapse_button.clicked.connect(self.toggle_collapsed)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(12, 36, 12, 10)
        self.body.setSpacing(4)

        self.title_label = QLabel(title, self)
        self.title_label.setFont(display(10, True))
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet("color: %s; background: transparent;" % self.accent.name())
        self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setFont(mono(7))
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setStyleSheet("color: %s; background: transparent;" % MUTED)
        self.subtitle_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._scramble_target = title
        self._scramble_timer = QTimer(self)
        self._scramble_timer.setInterval(45)
        self._scramble_timer.timeout.connect(self._scramble_step)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_header()

    def _place_header(self):
        inset = ui_scale.px(12)
        title_y = ui_scale.px(5)
        self.collapse_button.move(
            max(ui_scale.px(10), self.width() - ui_scale.px(30)),
            ui_scale.px(5))
        text_width = max(ui_scale.px(10), self.width() - ui_scale.px(44))
        self.title_label.setGeometry(inset, title_y, text_width,
                                     ui_scale.px(20))
        self.subtitle_label.setGeometry(inset, ui_scale.px(23), text_width,
                                        ui_scale.px(12))

    def set_ui_scale(self, _scale):
        self._place_header()
        self.updateGeometry()

    @property
    def collapsed(self):
        return bool(self._collapsed)

    def set_collapsed(self, value, emit=False):
        value = bool(value)
        if value == self._collapsed:
            if emit:
                self.collapse_toggled.emit(self.card_title, value)
            return
        self._collapsed = value
        self.setMinimumHeight(ui_scale.px(34 if value else 140))
        self.collapse_button.setText("[-]" if not value else "[+]")
        self.collapse_button.setToolTip(
            "Recolher card (o layout é salvo)" if not value else "Expandir card")
        _layout_items(self.body, not value)
        self.updateGeometry()
        if emit:
            self.collapse_toggled.emit(self.card_title, value)

    def toggle_collapsed(self):
        self.set_collapsed(not self._collapsed, emit=True)

    def scramble_title(self, text=None):
        """Decodificação sutil ao trocar de workspace."""
        self._scramble_target = text or self.card_title
        self._scramble_step_index = 0
        if not self._scramble_timer.isActive():
            self._scramble_timer.start()

    def _scramble_step(self):
        index = getattr(self, "_scramble_step_index", 0) + 1
        target = self._scramble_target
        glyphs = "▓▒░#/01"
        if index >= 7:
            self.title_label.setText(target)
            self._scramble_timer.stop()
            return
        revealed = int(len(target) * index / 7.0)
        shown = target[:revealed] + "".join(random.choice(glyphs) for _ in range(len(target) - revealed))
        self.title_label.setText(shown)
        self._scramble_step_index = index

    def _shape(self):
        w = float(self.width())
        h = float(self.height())
        cut = min(14.0, w / 6.0, h / 6.0)
        path = QPainterPath()
        path.moveTo(cut, 0)
        path.lineTo(w, 0)
        path.lineTo(w, h - cut)
        path.lineTo(w - cut, h)
        path.lineTo(0, h)
        path.lineTo(0, cut)
        path.closeSubpath()
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = self._shape()
        painter.fillPath(shape, GLASS_COLOR)
        tint = QColor(PANEL)
        tint.setAlpha(40)
        painter.fillPath(shape, tint)
        painter.setPen(QPen(self.accent, 1))
        painter.drawPath(shape)

        # Linha de acento no topo e marcas de canto.
        painter.fillRect(QRectF(10, 1, max(18.0, self.width() * 0.28), 2), self.accent)
        painter.setPen(QPen(self.accent, 2))
        cut = min(14.0, self.width() / 6.0, self.height() / 6.0)
        painter.drawLine(0, int(cut), 0, 0)
        painter.drawLine(0, 0, int(cut), 0)
        painter.drawLine(int(self.width() - cut), int(self.height()), int(self.width()), int(self.height()))
        painter.drawLine(int(self.width()), int(self.height()), int(self.width()), int(self.height() - cut))

        # Scanlines discretas.
        painter.setPen(QPen(QColor(0, 243, 255, 7)))
        for y in range(38, self.height(), 5):
            painter.drawLine(2, y, self.width() - 2, y)

    def describe(self):
        """Conteúdo textual do card para o S.E.V.E.R.I.N.O. ler localmente."""
        values = []
        if self.card_title:
            values.append(self.card_title)
        if self.card_subtitle:
            values.append(self.card_subtitle)
        skip = {id(self.title_label), id(self.subtitle_label),
                id(self.collapse_button)}
        for widget in self.findChildren(QWidget):
            if id(widget) in skip:
                continue
            text = ""
            if hasattr(widget, "text"):
                try:
                    text = widget.text()
                except Exception:
                    text = ""
            elif hasattr(widget, "toPlainText"):
                try:
                    text = widget.toPlainText()
                except Exception:
                    text = ""
            if hasattr(widget, "rowCount") and hasattr(widget, "item"):
                try:
                    cells = []
                    for row in range(widget.rowCount()):
                        for column in range(widget.columnCount()):
                            cell = widget.item(row, column)
                            if cell is not None and cell.text().strip():
                                cells.append(cell.text().strip())
                    if cells:
                        text = " | ".join(cells)
                except Exception:
                    pass
            value = str(text or "").strip()
            if value and value not in values:
                values.append(value)
        return values
