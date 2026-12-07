"""Barramento de log: todos os workers publicam sem tocar na UI diretamente."""

import html
from collections import OrderedDict
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .theme import CYAN, GREEN, MUTED, RED, mono


class LogBus(QObject):
    entry = Signal(str, str, str)   # chave, mensagem, nivel (ok/info/warn/crit)
    status = Signal(str, str)       # chave, valor resumido para a linha de log

    def post(self, key, message, level="info"):
        self.entry.emit(str(key), str(message), str(level))

    def set_status(self, key, value):
        self.status.emit(str(key), str(value))


class SystemLogBar(QWidget):
    """Linha continua de status + historico expandivel estilo terminal."""

    def __init__(self, bus, history_limit=400, parent=None):
        super().__init__(parent)
        self.bus = bus
        self.limit = max(20, int(history_limit))
        self.statuses = OrderedDict()
        self.setFixedHeight(30)

        self.line = QLabel("S.E.V.E.R.I.N.O. // SYSTEM LOG")
        self.line.setFont(mono(9))
        self.line.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.toggle = QPushButton("LOG ▾")
        self.toggle.setFixedWidth(66)
        self.toggle.setToolTip("Mostrar/ocultar historico completo do system log")
        self.toggle.clicked.connect(self._toggle_history)

        top = QWidget()
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(12, 2, 8, 2)
        top_layout.setSpacing(10)
        top_layout.addWidget(self.line)
        top_layout.addWidget(self.toggle)

        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setMaximumBlockCount(self.limit)
        self.history.setFont(mono(8))
        self.history.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(top)
        layout.addWidget(self.history)

        bus.status.connect(self._on_status)
        bus.entry.connect(self._on_entry)

    def describe(self):
        return self.history.toPlainText().strip().splitlines()[-40:]

    def _toggle_history(self):
        visible = self.history.isVisible()
        self.history.setVisible(not visible)
        self.setFixedHeight(214 if not visible else 30)
        self.toggle.setText("LOG ▴" if not visible else "LOG ▾")

    def _on_status(self, key, value):
        self.statuses[key] = html.escape(str(value))
        parts = []
        for name, text in self.statuses.items():
            color = GREEN if text in ("OK", "ACTIVE", "ATIVO", "0 NEW") else CYAN
            parts.append('<span style="color:%s">%s</span>: <span style="color:#C8E6F2">%s</span>' % (color, html.escape(name), text))
        self.line.setText(" | ".join(parts) or "SYSTEM LOG // AGUARDANDO FONTES")

    def _on_entry(self, key, message, level):
        stamp = datetime.now().strftime("%H:%M:%S")
        color = {"ok": GREEN, "info": CYAN, "warn": "#FFAA00", "crit": RED}.get(level, MUTED)
        self.history.appendHtml(
            '<span style="color:#6E93A8">[%s]</span> '
            '<span style="color:%s">%s</span>: <span style="color:#C8E6F2">%s</span>'
            % (stamp, color, html.escape(key), html.escape(message))
        )
