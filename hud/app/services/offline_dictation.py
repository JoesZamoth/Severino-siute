"""Ditado 100% offline para a HUD, reaproveitando o Vosk do severino-voice.

Nenhum modelo é carregado na GPU: Vosk roda na CPU e o WAV gravado pelo VAD
local é transcrito com o mesmo `wake_word.dictate` usado pelo plantão. A HUD não
copia nem reescreve o modelo — apenas importa o módulo do serviço irmão.
"""

import os
import sys
from pathlib import Path

DEFAULT_VOICE_DIR = Path(__file__).resolve().parents[3] / "voice"


def voice_dir():
    """Raiz do severino-voice; configurável por SEVERINO_VOICE_DIR."""
    configured = os.getenv("SEVERINO_VOICE_DIR", "").strip()
    return Path(configured) if configured else DEFAULT_VOICE_DIR


def _ensure_import_path():
    root = str(voice_dir())
    if root not in sys.path:
        sys.path.insert(0, root)
    return root


def is_available():
    """True quando o pacote wake_word e o modelo Vosk estão no disco."""
    root = voice_dir()
    if not (root / "wake_word" / "dictate.py").is_file():
        return False
    try:
        _ensure_import_path()
        from wake_word.detector import model_path
        return Path(model_path()).is_dir()
    except Exception:
        return False


def dictate(max_seconds=30.0, silence_timeout=1.5, threshold=0.012):
    """Grava até silêncio e devolve o texto transcrito, sem nuvem e sem paste."""
    _ensure_import_path()
    from wake_word.dictate import transcribe_pcm
    from wake_word.recorder import record_command

    recording = record_command(
        max_seconds=float(max_seconds),
        silence_timeout=float(silence_timeout),
        threshold=float(threshold),
    )
    if len(recording.audio) < 1600:
        return ""
    return transcribe_pcm(recording.audio)
