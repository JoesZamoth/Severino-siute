"""TTS de fallback com Kokoro-82M — voz rápida, licença comercial.

Camada nova (dez/2026), reversível e opt-in. O padrão continua sendo o
XTTS v2 clonado (voz do Severino), porque é a voz que o Thomaz já
conhece. O Kokoro entra só como fallback, quando o XTTS falha ou o
áudio de referência some:

- Kokoro-82M: 82M de parâmetros, licença Apache-2.0 (uso comercial OK),
  54 vozes em 9 idiomas, incluindo pt-BR (``pf_dora``, ``pm_alex``,
  ``pm_santa``), 24 kHz, rápido em CPU e GPU (hexgrad/Kokoro-82M).
- NÃO é clonagem da voz do Severino: é uma voz pronta, diferente.
  Para clonagem com licença comercial, a alternativa é o Qwen3-TTS
  (Apache-2.0, clonagem com 3 s de áudio) — ver README; não implementado
  aqui porque exigiria outro modelo de ~1,7 GB e outra stack.

ATENÇÃO XTTS / CPML: o XTTS v2 é distribuído sob CPML (uso NÃO
comercial). Para uso comercial da Thrive, o caminho é trocar o padrão
para Kokoro (``SEVERINO_TTS_ENGINE=kokoro``) ou licenciar/substituir
o XTTS — não basta trocar o fallback.

No Windows, o pacote ``kokoro`` precisa do ``espeak-ng`` instalado
para o G2P de pt-BR (ver README). Sem ele, a síntese em pt-BR falha
e o erro é registrado, sem derrubar o serviço.
"""

from __future__ import annotations

import io
import logging
import os
import wave
from typing import Optional

LOGGER = logging.getLogger("severino.tts.kokoro")

# Vozes pt-BR do Kokoro-82M v1.0: pf_dora (feminina), pm_alex / pm_santa
# (masculinas). ``p`` é o código de idioma do KPipeline para pt-BR.
DEFAULT_VOICE = "pf_dora"
DEFAULT_LANG = "p"

_PIPELINE = None
_PIPELINE_KEY = None


def kokoro_voice() -> str:
    return os.getenv("SEVERINO_TTS_KOKORO_VOICE", DEFAULT_VOICE).strip() or DEFAULT_VOICE


def _pipeline():
    """Cria (uma vez) o KPipeline pt-BR. Import preguiçoso: sem o pacote
    ``kokoro`` instalado, levanta ImportError e o chamador mantém o XTTS."""
    global _PIPELINE, _PIPELINE_KEY
    from kokoro import KPipeline

    key = (DEFAULT_LANG,)
    if _PIPELINE is None or _PIPELINE_KEY != key:
        LOGGER.info("Carregando Kokoro-82M (pt-BR, voz %s)...", kokoro_voice())
        _PIPELINE = KPipeline(lang_code=DEFAULT_LANG)
        _PIPELINE_KEY = key
    return _PIPELINE


def synthesize_kokoro(text: str, voice: Optional[str] = None,
                      speed: float = 1.0) -> bytes:
    """Gera WAV 24 kHz mono com Kokoro-82M. Devolve os bytes do WAV.

    Levanta ImportError/RuntimeError se o pacote, o espeak-ng ou o
    modelo não estiverem disponíveis — o chamador deve tratar como
    "fallback indisponível" e reportar 503, nunca trocar de voz em
    silêncio no meio de uma frase.
    """
    pipeline = _pipeline()
    voice = voice or kokoro_voice()
    chunks = []
    for _graphemes, _phonemes, audio in pipeline(
        text, voice=voice, speed=float(speed)
    ):
        chunks.append(audio)
    if not chunks:
        raise RuntimeError("Kokoro não gerou áudio.")
    import numpy as np

    pcm = np.concatenate(chunks)
    # Normaliza para int16 sem clipar.
    peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
    if peak > 1.0:
        pcm = pcm / peak
    pcm16 = (pcm * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm16.tobytes())
    return buf.getvalue()
