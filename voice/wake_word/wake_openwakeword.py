"""Wake word com openWakeWord — opção always-on de baixo custo de CPU.

Camada nova (dez/2026), reversível e opt-in. O detector atual usa Vosk
(keyword spotting por transcrição), que funciona, mas transcreve tudo
o tempo todo. O openWakeWord é feito só para isto:

- Modelos ONNX minúsculos (~1,3 MB + modelo da frase), Apache-2.0,
  inferência em ~2-3 ms por frame de 80 ms numa única thread de CPU,
  <5% de CPU e taxa de falso aceite <0,5/hora com o limiar ajustado
  (openWakeWord; avaliação independente Jinn HoloBox).
- Modelos personalizados treináveis com dados sintéticos.

HONESTIDADE IMPORTANTE: não existe modelo pré-treinado do openWakeWord
para "ô severino" / "hey jarvis" em pt-BR. Ativar esta opção exige
treinar (ou baixar) um modelo ``.onnx`` para a frase desejada e apontar
``SEVERINO_WAKE_MODEL`` para ele. Sem modelo, o detector levanta erro
claro e o sistema volta para o Vosk — o padrão continua sendo Vosk
(``SEVERINO_WAKE_ENGINE=vosk``) até o modelo existir.

Treinar um modelo próprio (resumo): gere áudios positivos/negativos da
frase com TTS (ex.: Piper/Kokoro) + ruído, e use o script de treino do
openWakeWord (``openwakeword.train``). Guarde o ``.onnx`` em
``voice/models/openwakeword/`` e defina o caminho no ``.env``.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

LOGGER = logging.getLogger("severino.wake.openwakeword")

# openWakeWord trabalha com frames de 80 ms a 16 kHz mono int16.
SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280


@dataclass
class OpenWakeEvent:
    phrase: str
    score: float
    timestamp: float


def wake_engine() -> str:
    return os.getenv("SEVERINO_WAKE_ENGINE", "vosk").strip().lower()


def wake_model_path() -> Optional[Path]:
    raw = os.getenv("SEVERINO_WAKE_MODEL", "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def wake_threshold() -> float:
    try:
        return float(os.getenv("SEVERINO_WAKE_THRESHOLD", "0.5"))
    except ValueError:
        return 0.5


class OpenWakeWordDetector:
    """Detector always-on via openWakeWord. Mesma interface de evento do
    ``WakeDetector`` (Vosk): ``on_wake(event)`` quando a frase dispara."""

    def __init__(self, on_wake: Callable[[OpenWakeEvent], None],
                 phrase: str = "o severino"):
        self.on_wake = on_wake
        self.phrase = phrase
        self._model = None
        self._cooldown = float(os.getenv("SEVERINO_WAKE_COOLDOWN", "3"))
        self._last_trigger = 0.0

    def load(self) -> None:
        """Carrega o modelo ONNX. Levanta RuntimeError explicativo se não
        houver modelo configurado — o chamador deve cair para o Vosk."""
        from openwakeword.model import Model

        path = wake_model_path()
        if path is None or not path.is_file():
            raise RuntimeError(
                "openWakeWord sem modelo: defina SEVERINO_WAKE_MODEL com o "
                "caminho do .onnx treinado para 'ô severino' "
                "(voice/models/openwakeword/). Sem ele, use "
                "SEVERINO_WAKE_ENGINE=vosk (padrão)."
            )
        LOGGER.info("Carregando openWakeWord de %s", path)
        self._model = Model(wakeword_models=[str(path)], inference_framework="onnx")

    def feed(self, pcm: bytes) -> Optional[OpenWakeEvent]:
        """Alimenta um frame de 80 ms; devolve o evento quando dispara."""
        if self._model is None:
            self.load()
        scores = self._model.predict(pcm)
        best = max(scores.values(), default=0.0)
        if best < wake_threshold():
            return None
        now = time.monotonic()
        if now - self._last_trigger < self._cooldown:
            return None
        self._last_trigger = now
        return OpenWakeEvent(phrase=self.phrase, score=float(best), timestamp=now)

    def listen(self) -> None:  # pragma: no cover - exige microfone real
        import sounddevice as sd

        if self._model is None:
            self.load()
        LOGGER.info("Ouvindo (openWakeWord, limiar %.2f). Frase: %s",
                    wake_threshold(), self.phrase)

        def callback(indata, frames, time_info, status):
            event = self.feed(bytes(indata))
            if event is not None:
                LOGGER.info("Wake word (openWakeWord): %s (score %.2f)",
                            event.phrase, event.score)
                self.on_wake(event)

        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                            blocksize=FRAME_SAMPLES, callback=callback):
            while True:
                time.sleep(0.2)


def create_wake_detector(on_wake, **kwargs):
    """Fábrica: openWakeWord quando configurado, Vosk nos demais casos.

    Se openWakeWord estiver configurado mas sem modelo, levanta
    RuntimeError com a explicação — quem chama deve capturar e usar o
    ``WakeDetector`` (Vosk) como fallback.
    """
    if wake_engine() == "openwakeword":
        return OpenWakeWordDetector(on_wake, **kwargs)
    from .detector import WakeDetector

    return WakeDetector(on_wake, **kwargs)
