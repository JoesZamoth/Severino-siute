"""Rodapé de telemetria persistente: anéis CPU/RAM/Rede + pulso ao vivo."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..theme import CYAN, MUTED, mono
from .gauges import Gauge
from .pulse_graph import PulseGraph

# Ticker sci-fi (dez/2026): mensagens curtas de status que giram no rodapé.
# Só texto local, sem rede e sem custo de GPU; desligar: sci_fi.ticker_enabled.
STATUS_MESSAGES = (
    "SISTEMAS ONLINE · NÚCLEO TÁTICO ATIVO",
    "VOZ PRONTA · Diga “Ô Severino” ou Ctrl+Shift+V",
    "GLOBO 2.5D · ARCO PETRÓPOLIS → ALVO ATIVO",
    "CACHE LOCAL · SEM NUVEM · SEM CHAVE PAGA",
    "OVERLAY 82% · CLIQUE NUM CARD PARA EXPANDIR",
)


class TelemetryBar(QWidget):
    def __init__(self, network_max=10.0, parent=None, ticker_seconds=4):
        super().__init__(parent)
        self.setObjectName("telemetryBar")
        self.setFixedHeight(84)
        self.setStyleSheet(
            "#telemetryBar { background: rgba(6,11,22,0.82); "
            "border-top: 1px solid #17405A; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 2, 12, 2)
        layout.setSpacing(10)

        self.g_cpu = Gauge("CPU", 100, "%")
        self.g_ram = Gauge("RAM", 100, "%")
        self.g_net = Gauge("REDE", float(network_max), "Mb")
        for gauge in (self.g_cpu, self.g_ram, self.g_net):
            gauge.setMinimumSize(86, 74)
            gauge.setMaximumHeight(78)
            layout.addWidget(gauge)

        self.pulse = PulseGraph(network_max=network_max)
        self.pulse.setMinimumHeight(66)
        layout.addWidget(self.pulse, 1)

        # Ticker de status (coluna fina à direita, sem roubar o gráfico).
        self.ticker = QLabel(STATUS_MESSAGES[0], self)
        self.ticker.setFont(mono(7))
        self.ticker.setStyleSheet("color: %s; background: transparent;" % CYAN)
        self.ticker.setWordWrap(True)
        self.ticker.setMinimumWidth(170)
        self.ticker.setMaximumWidth(220)
        layout.addWidget(self.ticker)
        self._ticker_index = 0
        self._ticker_timer = QTimer(self)
        self._ticker_timer.setInterval(max(1000, int(ticker_seconds or 4) * 1000))
        self._ticker_timer.timeout.connect(self._rotate_ticker)
        self._ticker_timer.start()

    def _rotate_ticker(self):
        self._ticker_index = (self._ticker_index + 1) % len(STATUS_MESSAGES)
        self.ticker.setText(STATUS_MESSAGES[self._ticker_index])

    def set_status(self, text):
        """Trava o ticker numa mensagem (ex.: 'ESCUTANDO…') até o próximo giro."""
        if str(text or "").strip():
            self.ticker.setText(str(text)[:90])

    def set_ticker_enabled(self, enabled):
        """Liga/desliga o giro automático (o texto atual permanece)."""
        if enabled:
            self._ticker_timer.start()
        else:
            self._ticker_timer.stop()

    def set_sample(self, sample):
        self.g_cpu.set_value(sample.get("cpu", 0))
        self.g_ram.set_value(sample.get("ram_pct", 0))
        self.g_net.set_value(sample.get("net_mbps", 0))
        self.pulse.push(sample.get("cpu", 0), sample.get("net_mbps", 0))

    def set_compact(self, enabled):
        self.setFixedHeight(64 if enabled else 84)
        height = 58 if enabled else 78
        for gauge in (self.g_cpu, self.g_ram, self.g_net):
            gauge.setMinimumHeight(46 if enabled else 74)
            gauge.setMaximumHeight(height)
        self.pulse.setMinimumHeight(52 if enabled else 66)

    def describe(self):
        values = [
            "CPU %s%s" % (self.g_cpu.value, self.g_cpu.unit),
            "RAM %s%s" % (self.g_ram.value, self.g_ram.unit),
            "REDE %.2f Mb/s" % self.g_net.value,
        ]
        return values + self.pulse.describe() + [self.ticker.text()]
