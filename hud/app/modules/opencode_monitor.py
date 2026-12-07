"""Monitor vivo do OpenCode: processos, sessao, contexto e ultimo arquivo."""

import os
import time
from datetime import datetime
from pathlib import Path

import psutil

from ..config import ROOT
from ..poller import Poller

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "AppData", ".cache", ".npm"}


def _format_uptime(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return "%dh %02dmin" % (hours, minutes)
    if minutes:
        return "%dmin %02ds" % (minutes, secs)
    return "%ds" % secs


def _latest_file(root, max_depth=4, budget=0.6):
    """Varredura limitada no tempo: nunca bloqueia a thread por muito."""
    best = None
    best_mtime = 0.0
    deadline = time.time() + max(0.1, float(budget))
    stack = [(str(root), 0)]
    while stack and time.time() < deadline:
        folder, depth = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name in SKIP_DIRS or entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if depth < max_depth:
                                stack.append((entry.path, depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            stat = entry.stat()
                            if stat.st_mtime > best_mtime:
                                best_mtime = stat.st_mtime
                                best = entry.path
                    except OSError:
                        continue
        except OSError:
            continue
    if best is None:
        return "", ""
    try:
        stamp = datetime.fromtimestamp(best_mtime).strftime("%H:%M:%S")
    except (OSError, ValueError):
        stamp = ""
    return best, stamp


class OpenCodePoller(Poller):
    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self._cpu_last = {}

    def _session_bytes(self):
        storage = Path(str(self.config.get("opencode.storage_dir", "")))
        total = 0
        cutoff = time.time() - 15 * 60
        for candidate in [storage / "log" / "opencode.log"]:
            try:
                if candidate.exists() and candidate.stat().st_mtime >= cutoff:
                    total += candidate.stat().st_size
            except OSError:
                pass
        try:
            for folder in (storage / "shell").iterdir():
                if not folder.is_dir():
                    continue
                for item in folder.glob("*.out"):
                    stat = item.stat()
                    if stat.st_mtime >= cutoff:
                        total += stat.st_size
        except OSError:
            pass
        return total

    def poll(self):
        names = [str(name).lower() for name in self.config.get("opencode.process_names", ["OpenCode.exe"])]
        roots = []
        for proc in psutil.process_iter(["pid", "name", "create_time"]):
            try:
                if str(proc.info.get("name", "")).lower() in names:
                    roots.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        processes = list(roots)
        seen = {proc.pid for proc in processes}
        for root in roots:
            try:
                for child in root.children(recursive=True):
                    if child.pid not in seen:
                        seen.add(child.pid)
                        processes.append(child)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        cpu_total = 0.0
        rss_total = 0
        started = []
        now = time.time()
        cores = max(1, psutil.cpu_count() or 1)
        for proc in processes:
            try:
                cpu_time = proc.cpu_times()
                used = cpu_time.user + cpu_time.system
                previous = self._cpu_last.get(proc.pid)
                if previous:
                    delta = max(0.0, now - previous[1])
                    if delta > 0:
                        cpu_total += max(0.0, (used - previous[0]) / delta / cores * 100.0)
                self._cpu_last[proc.pid] = (used, now)
                rss_total += proc.memory_info().rss
                if proc.create_time():
                    started.append(proc.create_time())
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue

        max_bytes = float(self.config.get("opencode.context_max_bytes", 2000000) or 2000000)
        used_bytes = self._session_bytes()
        context_pct = min(100.0, used_bytes / max_bytes * 100.0)
        workspace = str(self.config.get("opencode.workspace_dir", ".") or ".")
        if not os.path.isabs(workspace):
            workspace = str(ROOT / workspace)
        last_file, last_stamp = _latest_file(
            workspace,
            int(self.config.get("opencode.scan_max_depth", 4)),
            float(self.config.get("opencode.scan_budget_seconds", 0.6)),
        )

        return {
            "active": bool(processes),
            "pids": sorted(p.pid for p in processes),
            "main_pids": sorted(p.pid for p in roots),
            "cpu": round(cpu_total, 1),
            "rss_mb": round(rss_total / (1024.0 * 1024.0), 1),
            "uptime": _format_uptime(now - min(started) if started else 0),
            "context_pct": round(context_pct, 1),
            "context_bytes": used_bytes,
            "last_file": last_file,
            "last_stamp": last_stamp,
        }
