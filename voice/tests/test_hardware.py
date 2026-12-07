"""Detecção de hardware sem depender de GPU real."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import hardware  # noqa: E402


class FakeCuda:
    def __init__(self, available, free=0, total=0):
        self.available = available
        self.free = free
        self.total = total

    def is_available(self):
        return self.available

    def device_count(self):
        return 1 if self.available else 0

    def mem_get_info(self):
        return self.free, self.total


def test_sem_cuda():
    info = hardware.detect(SimpleNamespace(cuda=FakeCuda(False)))
    assert info["cuda_available"] is False
    assert info["device_count"] == 0
    assert "CPU" in info["note"]


def test_com_vram_suficiente(monkeypatch):
    monkeypatch.setattr(hardware, "MIN_FREE_VRAM_MB", 600)
    info = hardware.detect(SimpleNamespace(cuda=FakeCuda(True, 4096 * 1048576, 6144 * 1048576)))
    assert info["cuda_available"] is True
    assert info["vram_free_mb"] == 4096
    assert info["vram_total_mb"] == 6144
    assert info["headroom_ok"] is True


def test_com_vram_insuficiente(monkeypatch):
    monkeypatch.setattr(hardware, "MIN_FREE_VRAM_MB", 600)
    info = hardware.detect(SimpleNamespace(cuda=FakeCuda(True, 200 * 1048576, 6144 * 1048576)))
    assert info["headroom_ok"] is False
    assert "VRAM" in info["note"]
