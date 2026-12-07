"""STT roteado do S.E.V.E.R.I.N.O. — faster-whisper com fallback para Vosk.

Camada nova (dez/2026), reversível e opt-in: nada aqui é carregado se
``SEVERINO_STT_ENGINE`` não for ``faster-whisper``.

Por que faster-whisper?
- Reimplementação do Whisper sobre CTranslate2, licença MIT, até 4x mais
  rápida que o Whisper de referência com a mesma precisão e menos VRAM
  (SYSTRAN/faster-whisper, README).
- Modelos ``tiny``/``base``/``small`` em pt-BR cobrem ditado e conversa livre
  com precisão bem maior que o Vosk small-pt, que continua como fallback
  leve em CPU para comandos curtos e para quando a GPU está ocupada.

ATENÇÃO CUDA (GTX 1060, 6 GB): as versões novas do ctranslate2 (4.x)
exigem CUDA 12. Nesta máquina, com CUDA 11.8, fixe
``ctranslate2==3.24.0`` e ``faster-whisper<1.2`` (ver requirements.txt).
Em CPU, use ``device="cpu"`` e ``compute_type="int8"`` — mais lento, mas
funciona sem GPU. O modelo ``small`` (~2 GB de VRAM) é o padrão
recomendado; ``tiny``/``base`` cabem com folga ao lado do Ollama.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

LOGGER = logging.getLogger("severino.stt")

SAMPLE_RATE = 16000

# Cache de um único modelo por processo: carregar Whisper a cada frase
# custaria segundos; o modelo fica residente como o XTTS no severino-voice.
_MODEL = None
_MODEL_KEY = None


def stt_engine() -> str:
    """Motor ativo: ``faster-whisper`` ou ``vosk`` (padrão, comportamento antigo)."""
    return os.getenv("SEVERINO_STT_ENGINE", "vosk").strip().lower()


def stt_model() -> str:
    return os.getenv("SEVERINO_STT_MODEL", "small").strip().lower() or "small"


def _faster_whisper_model():
    """Carrega (uma vez) o WhisperModel. Import preguiçoso: sem a lib
    instalada, isto levanta ImportError e o chamador cai para o Vosk."""
    global _MODEL, _MODEL_KEY
    from faster_whisper import WhisperModel

    device = os.getenv("SEVERINO_STT_DEVICE", "auto").strip().lower()
    if device == "auto":
        try:
            import torch

            device = "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:
            device = "cpu"
    compute = os.getenv(
        "SEVERINO_STT_COMPUTE",
        "float16" if device == "cuda" else "int8",
    ).strip()
    key = (stt_model(), device, compute)
    if _MODEL is None or _MODEL_KEY != key:
        LOGGER.info("Carregando faster-whisper %s (%s, %s)...", key[0], device, compute)
        _MODEL = WhisperModel(key[0], device=device, compute_type=compute)
        _MODEL_KEY = key
    return _MODEL


def transcribe_faster_whisper(pcm: bytes, language: str = "pt") -> str:
    """Transcreve PCM16 mono 16 kHz com faster-whisper. Devolve texto limpo.

    Levanta ImportError/RuntimeError se a lib ou o modelo não estiverem
    disponíveis — o chamador deve cair para o Vosk nesses casos.
    """
    model = _faster_whisper_model()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        # faster-whisper aceita caminho de arquivo; o WAV é só um envelope
        # para o PCM (16 kHz, mono). O arquivo temporário é removido sempre.
        import wave

        with wave.open(tmp.name, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(pcm)
        tmp_path = Path(tmp.name)
    try:
        segments, _info = model.transcribe(
            str(tmp_path),
            language=language,
            beam_size=1,  # greedy: mais rápido; beam 5 só se precisar de precisão
            vad_filter=True,  # Silero VAD embutido do faster-whisper v1.2
        )
        return " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def transcribe_pcm_routed(pcm: bytes) -> str:
    """Roteador de STT: faster-whisper quando configurado, Vosk como fallback.

    Nunca levanta por falta da lib nova: se faster-whisper falhar por
    qualquer motivo, registra o erro e usa o ``transcribe_pcm`` original
    (Vosk) — o comportamento anterior continua intacto.
    """
    if stt_engine() == "faster-whisper":
        try:
            text = transcribe_faster_whisper(pcm)
            if text:
                return text
            LOGGER.info("faster-whisper devolveu vazio; caindo para Vosk.")
        except Exception as exc:  # noqa: BLE001 - fallback deliberado
            LOGGER.warning("faster-whisper indisponível (%s); usando Vosk.", exc)
    from .dictate import transcribe_pcm

    return transcribe_pcm(pcm)
