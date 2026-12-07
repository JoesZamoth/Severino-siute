"""Captura do comando falado após o feedback (VAD simples por RMS)."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

LOGGER = logging.getLogger("severino.wake.recorder")

SAMPLE_RATE = 16000
BLOCK_SIZE = 512


@dataclass
class Recording:
    audio: bytes
    duration: float
    reason: str


def _device() -> Optional[int]:
    raw = os.getenv("SEVERINO_WAKE_DEVICE", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return raw  # type: ignore[return-value]


def record_command(
    max_seconds: float = 10.0,
    silence_timeout: float = 1.2,
    threshold: float = 0.012,
) -> Recording:
    """Grava até silêncio prolongado ou timeout. Devolve PCM16 mono 16 kHz."""
    import sounddevice as sd

    device = _device()
    chunks = []
    started = time.monotonic()
    last_voice = started
    triggered = False

    def callback(indata, frames, time_info, status):  # pragma: no cover - callback de áudio
        nonlocal last_voice, triggered
        if status:
            LOGGER.debug("status do áudio: %s", status)
        samples = np.asarray(indata).reshape(-1)
        if samples.size == 0:
            return
        rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
        if rms >= threshold:
            triggered = True
            last_voice = time.monotonic()
        chunks.append(samples.astype("<i2").tobytes())

    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        blocksize=BLOCK_SIZE,
        device=device,
        callback=callback,
    )
    with stream:
        while True:
            now = time.monotonic()
            elapsed = now - started
            if elapsed >= max_seconds:
                reason = "timeout"
                break
            if triggered and (now - last_voice) >= silence_timeout:
                reason = "silencio"
                break
            time.sleep(0.02)

    audio = b"".join(chunks)
    duration = time.monotonic() - started
    LOGGER.info("Comando capturado: %.2fs, %d bytes (%s)", duration, len(audio), reason)
    return Recording(audio=audio, duration=duration, reason=reason)
