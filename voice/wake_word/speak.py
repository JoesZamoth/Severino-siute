"""Única ponte de fala do wake word: XTTS v2 em POST /speak (:8001).

Wake word, saudação de cena e briefing usam esta mesma função. Não há
segundo sintetizador, nem caminho que troque de voz quando o serviço falha:
sem WAV, a resposta segue apenas em texto.
"""

from __future__ import annotations

import os

import httpx

DEFAULT_VOICE_URL = "http://127.0.0.1:8001"
AUDIO_RATE = 22050
MAX_CHARS = 1200


def voice_url() -> str:
    """Endereço do serviço canônico de voz, lido a cada chamada."""
    return os.getenv("SEVERINO_VOICE_URL", DEFAULT_VOICE_URL).rstrip("/")


def fetch(text: str, client=None, timeout: float = 90.0):
    """Devolve o WAV do XTTS v2, ou None em silêncio."""
    payload = {"text": str(text or "")[:MAX_CHARS]}
    url = f"{voice_url()}/speak"
    try:
        if client is not None:
            response = client.post(url, json=payload, timeout=timeout)
        else:
            response = httpx.post(url, json=payload, timeout=timeout)
    except Exception:
        return None
    if response.status_code != 200 or not response.content:
        return None
    return response.content


def play(payload: bytes) -> bool:
    """Toca o WAV recebido do único serviço de voz."""
    import sounddevice as sd

    sd.play(payload, samplerate=AUDIO_RATE, blocking=True)
    return True


def speak(text: str, timeout: float = 90.0) -> bool:
    """Pedido e reprodução em uma única chamada."""
    payload = fetch(text, timeout=timeout)
    if payload is None:
        return False
    return play(payload)
