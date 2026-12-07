"""Widget 6: telemetria do PC em tempo real (2 s) + miniatura da tela."""

import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QToolButton, QVBoxLayout

from ...modules import screen_capture
from ...theme import AMBER, CYAN, GREEN, MUTED, RED, TEXT, status_color
from ..cards import HudCard
from .shared import hlabel


def _bar(color):
    bar = QProgressBar()
    bar.setRange(0, 1000)
    bar.setFixedHeight(12)
    bar.setStyleSheet(
        "QProgressBar{border:1px solid #17405A;background:#060B16;"
        "font-family:'JetBrains Mono';font-size:7px;color:#C8E6F2;}"
        "QProgressBar::chunk{background:%s;}" % color)
    return bar


class SystemWidget(HudCard):
    """CPU, RAM, RX/TX e ping em um único card do MODO COMANDO."""

    def __init__(self, config, parent=None):
        super().__init__("06 · SISTEMA", "CPU / RAM / REDE / PING · 2 S", CYAN, parent)
        self.widget_key = "system"
        self.config = config
        self.data = {}

        self.status = hlabel("ESTABILIDADE: —", 9, MUTED, True)
        self.body.addWidget(self.status)

        # Miniatura ao vivo da janela em foco (nunca da própria HUD).
        live = QHBoxLayout()
        live.setContentsMargins(0, 0, 0, 0)
        live.setSpacing(4)
        self.live_icon = QToolButton()
        self.live_icon.setEnabled(False)
        self.live_icon.setFixedSize(20, 20)
        self.live_icon.setIconSize(QSize(18, 18))
        self.live_image = QLabel("SEM CAPTURA")
        self.live_image.setFixedSize(136, 76)
        self.live_image.setScaledContents(True)
        self.live_image.setAlignment(Qt.AlignCenter)
        self.live_image.setStyleSheet(
            "background:#060B16;color:%s;border:1px solid #17405A;"
            "font-family:'JetBrains Mono';font-size:7px;" % MUTED)
        self.live_title = hlabel("TELA: —", 7, CYAN, wrap=True)
        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        info.addWidget(hlabel("TELA AO VIVO", 7, GREEN, True))
        info.addWidget(self.live_title)
        info.addStretch(1)
        live.addWidget(self.live_icon, 0)
        live.addWidget(self.live_image, 0)
        live.addLayout(info, 1)
        self.body.addLayout(live, 0)

        self.live_timer = None
        if screen_capture.available() and os.environ.get(
                "SEVERINO_LIVE_PREVIEW", "1") != "0":
            self.live_timer = QTimer(self)
            self.live_timer.setInterval(1200)
            self.live_timer.timeout.connect(self.refresh_live)
            self.live_timer.start()
            QTimer.singleShot(0, self.refresh_live)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        self.cpu_label = hlabel("CPU: —", 8, CYAN)
        self.ram_label = hlabel("RAM: —", 8, GREEN)
        self.net_label = hlabel("RX/TX: —", 8, TEXT)
        self.ping_label = hlabel("PING: —", 8, AMBER)
        self.extra_label = hlabel("PROCESSOS: — · OPENCODE: —", 7, MUTED)
        for item in (self.cpu_label, self.ram_label, self.net_label,
                     self.ping_label, self.extra_label):
            text_col.addWidget(item)
        row.addLayout(text_col, 2)

        bars = QVBoxLayout()
        bars.setContentsMargins(0, 0, 0, 0)
        bars.setSpacing(3)
        self.cpu_bar = _bar(CYAN)
        self.ram_bar = _bar(GREEN)
        bars.addWidget(self.cpu_bar)
        bars.addWidget(self.ram_bar)
        row.addLayout(bars, 1)
        self.body.addLayout(row, 1)

    def refresh_live(self):
        """Atualiza ícone, título e miniatura da janela visível no desktop."""
        if not screen_capture.available():
            return
        app = screen_capture.current_app()
        if app is None:
            self.live_title.setText("TELA: NENHUMA JANELA EXTERNA")
            self.live_image.setText("SEM CAPTURA")
            self.live_icon.setIcon(screen_capture.monogram_icon("hud"))
            return
        self.live_title.setText("TELA: %s" % app["title"][:70])
        icon = screen_capture.icon_for(app.get("exe"))
        self.live_icon.setIcon(icon or screen_capture.monogram_icon("hud"))
        pixmap = screen_capture.grab_window(app["hwnd"])
        if pixmap is None:
            self.live_image.setText("CAPTURA INDISPONÍVEL")
        else:
            self.live_image.setPixmap(pixmap.scaled(
                self.live_image.size(), Qt.KeepAspectRatio,
                Qt.SmoothTransformation))

    def set_system(self, data):
        self.data = data or {}
        data = self.data
        cpu = float(data.get("cpu") or 0)
        ram_pct = float(data.get("ram_pct") or 0)
        used = float(data.get("ram_used_gb") or 0)
        total = float(data.get("ram_total_gb") or 0)
        rx = float(data.get("rx_mbps") or 0)
        tx = float(data.get("tx_mbps") or 0)
        ping = data.get("ping_ms")

        self.cpu_label.setText("CPU: %.1f%%" % cpu)
        self.ram_label.setText("RAM: %.2f / %.2f GB (%.0f%%)" % (used, total, ram_pct))
        self.net_label.setText("DOWN %.2f MB/s · UP %.2f MB/s" % (rx, tx))
        self.ping_label.setText("PING %s: %s" % (
            data.get("ping_host", "1.1.1.1"),
            ("%.0f ms" % float(ping)) if ping is not None else "sem resposta"))
        self.cpu_bar.setValue(min(1000, int(cpu * 10)))
        self.ram_bar.setValue(min(1000, int(ram_pct * 10)))
        level = str(data.get("level", "muted"))
        self.status.setText("ESTABILIDADE: %s" % str(
            data.get("stability", "—")))
        self.status.setStyleSheet("color: %s; background: transparent;" % status_color(level))
        subtitle = "CPU %.0f%% · RAM %.0f%% · PING %s · %s" % (
            cpu, ram_pct,
            ("%.0fms" % float(ping)) if ping is not None else "OFF",
            data.get("updated", "—"))
        self.card_subtitle = subtitle
        self.subtitle_label.setText(subtitle)

    def set_process(self, sample, opencode=None):
        extra = []
        if sample:
            extra.append("PROCESSOS: %s" % sample.get("process_count", 0))
        if opencode:
            extra.append("OPENCODE: %s" % ("ATIVO" if opencode.get("active") else "EM ESPERA"))
        self.extra_label.setText(" · ".join(extra) or "PROCESSOS: —")

    def describe(self):
        result = super().describe()
        result.append("TELA AO VIVO: %s" % self.live_title.text())
        return result
