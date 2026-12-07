"""Top processos, medidores globais e encerramento seguro."""

import psutil
from PySide6.QtCore import QRunnable, Slot

from ..poller import Poller


class ProcessPoller(Poller):
    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self._last_net = None

    def poll(self):
        interval = self.interval_ms / 1000.0
        memory = psutil.virtual_memory()
        net = psutil.net_io_counters()
        mbps = 0.0
        if self._last_net is not None:
            delta = (net.bytes_recv + net.bytes_sent) - (self._last_net.bytes_recv + self._last_net.bytes_sent)
            mbps = max(0.0, delta / interval) * 8.0 / 1_000_000.0
        self._last_net = net

        rows = []
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                info = proc.info
                rss = info["memory_info"].rss if info.get("memory_info") else 0
                try:
                    cpu = proc.cpu_percent(interval=None)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    cpu = 0.0
                rows.append({
                    "pid": info["pid"],
                    "name": info.get("name") or "?",
                    "rss_mb": round(rss / (1024.0 * 1024.0), 1),
                    "cpu": round(cpu or 0.0, 1),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue

        limit = int(self.config.get("monitor.top_processes", 5))
        return {
            "cpu": round(psutil.cpu_percent(interval=None), 1),
            "ram_pct": round(memory.percent, 1),
            "ram_used_gb": round(memory.used / (1024.0 ** 3), 2),
            "ram_total_gb": round(memory.total / (1024.0 ** 3), 2),
            "net_mbps": round(mbps, 2),
            "net_rx_gb": round(net.bytes_recv / (1024.0 ** 3), 2),
            "net_tx_gb": round(net.bytes_sent / (1024.0 ** 3), 2),
            "top_ram": sorted(rows, key=lambda row: row["rss_mb"], reverse=True)[:limit],
            "top_cpu": sorted(rows, key=lambda row: row["cpu"], reverse=True)[:limit],
            "process_count": len(rows),
        }


class KillTask(QRunnable):
    """Encerra processo fora da thread da interface."""

    def __init__(self, pid, name, bus):
        super().__init__()
        self.pid = int(pid)
        self.name = name
        self.bus = bus

    @Slot()
    def run(self):
        try:
            process = psutil.Process(self.pid)
            process.terminate()
            _, alive = psutil.wait_procs([process], timeout=3)
            if alive:
                process.kill()
            self.bus.post("PROC", "%s (PID %s) encerrado" % (self.name, self.pid), "ok")
            self.bus.set_status("PROC", "KILL OK")
        except psutil.NoSuchProcess:
            self.bus.post("PROC", "%s (PID %s) ja nao existe" % (self.name, self.pid), "info")
        except psutil.AccessDenied:
            self.bus.post("PROC", "sem permissao para encerrar %s (PID %s)" % (self.name, self.pid), "crit")
            self.bus.set_status("PROC", "KILL NEGADO")
        except Exception as exc:
            self.bus.post("PROC", "falha ao encerrar %s: %s" % (self.name, exc), "crit")
