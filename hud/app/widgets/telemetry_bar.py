"""Rodapé de telemetria persistente: anéis CPU/RAM/Rede + pulso ao vivo."""

from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..theme import MUTED
from .gauges import Gauge
from .pulse_graph import PulseGraph


class TelemetryBar(QWidget):
    def __init__(self, network_max=10.0, parent=None):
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
        return values + self.pulse.describe()
