"""Telemetria local: CPU, RAM, RX/TX e ping para 1.1.1.1 (2 s)."""

import os
import re
import subprocess
import time

import psutil

from ..poller import Poller

PING_RE = re.compile(r"(?:time|tempo)\s*[=<]?\s*([\d.,]+)\s*ms", re.I)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _hidden_startupinfo():
    """Esconde a janela de console do ping no Windows (sem flicker na tela)."""
    if os.name != "nt":
        return None
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return info


def _ping_ms(host):
    options = {"capture_output": True, "text": True, "timeout": 2.0}
    if os.name == "nt":
        options["creationflags"] = _NO_WINDOW
        options["startupinfo"] = _hidden_startupinfo()
    try:
        completed = subprocess.run(
            ["ping", "-n", "1", "-w", "1000", str(host)], **options,
        )
        match = PING_RE.search(completed.stdout or "")
        if match:
            return float(match.group(1).replace(",", "."))
        if "TTL" in (completed.stdout or "").upper():
            return 0.0
    except (OSError, subprocess.SubprocessError):
        pass
    return None


class SystemPoller(Poller):
    """Uma única fonte de telemetria para o widget Sistema."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.host = str(config.get("system.ping_host", "1.1.1.1"))
        self._counters = psutil.net_io_counters()
        self._stamp = time.monotonic()
        self._last = {}

    def poll(self):
        now = time.monotonic()
        counters = psutil.net_io_counters()
        elapsed = max(0.001, now - self._stamp)
        rx = max(0, counters.bytes_recv - self._counters.bytes_recv) / elapsed / 1_000_000.0
        tx = max(0, counters.bytes_sent - self._counters.bytes_sent) / elapsed / 1_000_000.0
        self._counters = counters
        self._stamp = now

        memory = psutil.virtual_memory()
        ping = _ping_ms(self.host)
        if ping is None:
            stability, level = "SEM RESPOSTA", "crit"
        elif ping <= 50:
            stability, level = "ESTÁVEL", "ok"
        elif ping <= 150:
            stability, level = "LATÊNCIA ALTA", "warn"
        else:
            stability, level = "INSTÁVEL", "crit"

        self._last = {
            "ok": True,
            "cpu": float(psutil.cpu_percent(interval=None)),
            "ram_used_gb": memory.used / (1024 ** 3),
            "ram_total_gb": memory.total / (1024 ** 3),
            "ram_pct": float(memory.percent),
            "rx_mbps": rx,
            "tx_mbps": tx,
            "ping_ms": ping,
            "ping_host": self.host,
            "stability": stability,
            "level": level,
            "updated": time.strftime("%H:%M:%S"),
        }
        return self._last
