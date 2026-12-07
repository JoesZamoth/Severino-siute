"""Feedback sonoro imediato ao reconhecer a chamada.

Padrão: bip discreto gerado em memória (880 Hz, ~110 ms, baixo volume).
Se SEVERINO_WAKE_FEEDBACK_WAV apontar para um WAV curto, ele é usado no lugar.
O som toca em thread própria e NÃO bloqueia o início da gravação.
"""

from __future__ import annotations

import logging
import math
import os
import struct
import threading
import wave
from pathlib import Path
from typing import Optional

LOGGER = logging.getLogger("severino.wake.feedback")

BIP_FREQUENCY = 880.0
BIP_DURATION = 0.11
BIP_VOLUME = 0.16
BIP_SAMPLE_RATE = 22050


def generate_beep() -> bytes:
    """Devolve um WAV mono de bip suave (fade in/out para evitar estalo)."""
    frames = bytearray()
    total = int(BIP_SAMPLE_RATE * BIP_DURATION)
    for index in range(total):
        envelope = min(1.0, index / (BIP_SAMPLE_RATE * 0.012),
                       (total - index) / (BIP_SAMPLE_RATE * 0.025))
        value = math.sin(2 * math.pi * BIP_FREQUENCY * index / BIP_SAMPLE_RATE)
        sample = int(max(-1.0, min(1.0, value * BIP_VOLUME * envelope)) * 32767)
        frames.extend(struct.pack("<h", sample))

    buffer = bytearray()
    buffer.extend(b"RIFF")
    buffer.extend(struct.pack("<I", 36 + len(frames)))
    buffer.extend(b"WAVEfmt ")
    buffer.extend(struct.pack("<IHHIIHH", 16, 1, 1, BIP_SAMPLE_RATE,
                              BIP_SAMPLE_RATE * 2, 2, 16))
    buffer.extend(b"data")
    buffer.extend(struct.pack("<I", len(frames)))
    buffer.extend(frames)
    return bytes(buffer)


def feedback_wav() -> Optional[Path]:
    configured = os.getenv("SEVERINO_WAKE_FEEDBACK_WAV", "").strip()
    if not configured:
        return None
    path = Path(configured).expanduser().resolve()
    return path if path.is_file() else None


def _play_sync(payload: bytes) -> None:
    try:
        import sounddevice as sd

        sd.play(payload, samplerate=BIP_SAMPLE_RATE, blocking=True)
    except Exception as exc:  # pragma: no cover - depende de dispositivo de áudio
        LOGGER.warning("Falha ao tocar feedback sonoro: %s", exc)


def play_feedback() -> str:
    """Toca o feedback e devolve descrição do áudio usado."""
    wav_path = feedback_wav()
    if wav_path:
        payload = wav_path.read_bytes()
        source = str(wav_path)
        rate = BIP_SAMPLE_RATE
    else:
        payload = generate_beep()
        source = "bip-interno"
        rate = BIP_SAMPLE_RATE

    thread = threading.Thread(target=_play_sync, args=(payload,), daemon=True,
                              name="severino-wake-feedback")
    thread.start()
    LOGGER.info("Feedback sonoro (%s, %d bytes @ %d Hz)", source, len(payload), rate)
    return source
