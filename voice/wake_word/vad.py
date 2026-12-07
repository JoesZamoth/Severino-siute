"""VAD do S.E.V.E.R.I.N.O. — Silero VAD com fallback para RMS.

Camada nova (dez/2026), reversível e opt-in. O gravador atual
(``recorder.py``) decide fim de fala por RMS, que dispara com qualquer
barulho. O Silero VAD é o padrão aberto para isso:

- Licença MIT, ~2 MB, <1 ms por chunk de 32 ms numa única thread de CPU
  (snakers4/silero-vad; PyPI ``silero-vad`` 6.x).
- Devolve probabilidade de fala por chunk (16 kHz, 512 amostras), o que
  permite cortar a gravação no fim real da frase em vez de esperar um
  silêncio fixo — menos latência e menos "o Severino não me ouviu".

Uso: ``is_speech(chunk_pcm16) -> bool``. Se a lib não estiver instalada
ou ``SEVERINO_VAD_ENGINE`` não for ``silero``, devolve o resultado do
RMS antigo (mesmo comportamento de antes).
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import numpy as np

LOGGER = logging.getLogger("severino.vad")

SAMPLE_RATE = 16000
# 512 amostras a 16 kHz = 32 ms, o chunk nativo do Silero VAD.
CHUNK_SAMPLES = 512


def vad_engine() -> str:
    return os.getenv("SEVERINO_VAD_ENGINE", "rms").strip().lower()


_VAD_MODEL = None


def _load_silero():
    """Carrega o modelo uma vez. Import preguiçoso: sem ``silero-vad``
    instalado, levanta ImportError e o chamador usa RMS."""
    global _VAD_MODEL
    if _VAD_MODEL is None:
        from silero_vad import load_silero_vad

        _VAD_MODEL = load_silero_vad()
    return _VAD_MODEL


def silero_probability(chunk: bytes) -> Optional[float]:
    """Probabilidade de fala (0..1) para um chunk PCM16 mono 16 kHz.

    Devolve None se o chunk não tiver 512 amostras ou se o modelo não
    estiver disponível — o chamador trata None como "usar RMS".
    """
    samples = np.frombuffer(chunk, dtype=np.int16)
    if samples.size != CHUNK_SAMPLES:
        return None
    try:
        import torch

        model = _load_silero()
        audio = torch.from_numpy(samples.astype(np.float32) / 32768.0)
        # O modelo é stateful; aqui usamos chamada stateless por chunk
        # para não carregar estado entre gravações distintas.
        with torch.no_grad():
            return float(model(audio, SAMPLE_RATE).item())
    except Exception as exc:  # noqa: BLE001 - fallback deliberado para RMS
        LOGGER.debug("Silero VAD indisponível (%s); usando RMS.", exc)
        return None


def is_speech(chunk: bytes, threshold: float = 0.5) -> bool:
    """True quando o chunk contém fala. Silero quando configurado, RMS se não."""
    if vad_engine() == "silero":
        prob = silero_probability(chunk)
        if prob is not None:
            return prob >= threshold
    # Fallback RMS (comportamento original de recorder.py).
    samples = np.frombuffer(chunk, dtype=np.int16)
    if samples.size == 0:
        return False
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    return rms >= float(os.getenv("SEVERINO_VAD_RMS_THRESHOLD", "0.012"))
