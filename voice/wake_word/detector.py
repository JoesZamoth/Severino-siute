"""Detector de wake word com Vosk (modelo leve pt-BR).

Motor padrão. Opção nova (dez/2026): ``SEVERINO_WAKE_ENGINE=openwakeword``
usa ``wake_word.wake_openwakeword.OpenWakeWordDetector`` — ONNX leve,
sempre ligado, quase nada de CPU — mas exige um modelo ``.onnx`` treinado
para "ô severino" (não existe modelo pré-treinado pt-BR). Sem modelo,
use Vosk (padrão). Ver ``create_wake_detector()`` no fim deste módulo.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from . import scene
from .entry import EntryGate
from .phrases import configured_phrases, match_wake

LOGGER = logging.getLogger("severino.wake.detector")

MODEL_NAME = "vosk-model-small-pt-0.3"
MODEL_URL = (
    "https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip"
)
SAMPLE_RATE = 16000


@dataclass
class WakeEvent:
    phrase: str
    transcript: str
    timestamp: float


def model_path() -> Path:
    configured = os.getenv("SEVERINO_VOSK_MODEL", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parent.parent / "models" / MODEL_NAME


def ensure_model() -> Path:
    """Baixa o modelo leve se ainda não estiver em severino-voice/models/."""
    path = model_path()
    if (path / "conf").is_dir() or (path / "model.fst").is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    archive = path.parent / f"{MODEL_NAME}.zip"
    if not archive.is_file():
        LOGGER.info("Baixando modelo %s (~40 MB)...", MODEL_NAME)
        urllib.request.urlretrieve(MODEL_URL, archive)
    LOGGER.info("Extraindo modelo para %s", path)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(path.parent)
    return path


class WakeDetector:
    """Escuta o microfone e avisa quando uma frase de chamada é reconhecida."""

    def __init__(self, on_wake: Callable[[WakeEvent], None], device: Optional[Any] = None,
                 entry_gate: Optional[EntryGate] = None,
                 on_scene: Optional[Callable[[Any], None]] = None,
                 scene_gate: Optional[Any] = None):
        self.on_wake = on_wake
        self.on_scene = on_scene
        self.device = device
        self._recognizer = None
        self._cooldown = float(os.getenv("SEVERINO_WAKE_COOLDOWN", "3"))
        self._last_trigger = 0.0
        self._window: list[str] = []
        self.entry = entry_gate or EntryGate(cooldown=self._cooldown)
        # Palma dupla abre a CENA DE ENTRADA (saudação + apps permitidos);
        # a frase de chamada continua abrindo o ditado normal.
        self.scene = scene_gate or scene.SCENE_GATE

    def load(self) -> None:
        from vosk import KaldiRecognizer, Model  # importado sob demanda

        path = ensure_model()
        LOGGER.info("Carregando Vosk de %s", path)
        self._recognizer = KaldiRecognizer(Model(str(path)), SAMPLE_RATE)
        self._recognizer.SetWords(True)

    def _consume(self, text: str) -> Optional[WakeEvent]:
        clean = text.strip()
        if not clean:
            return None
        self._window.append(clean)
        self._window = self._window[-8:]
        phrase = match_wake(" ".join(self._window))
        if not phrase:
            return None
        now = time.monotonic()
        if now - self._last_trigger < self._cooldown:
            return None
        self._last_trigger = now
        self._window.clear()
        self.entry.mark(now)
        return WakeEvent(phrase=phrase, transcript=clean, timestamp=now)

    def listen(self) -> None:  # pragma: no cover - exige microfone real
        import sounddevice as sd

        if self._recognizer is None:
            self.load()

        def callback(indata, frames, time_info, status):
            if status:
                LOGGER.debug("status do áudio: %s", status)
            payload = bytes(indata)
            if self._recognizer.AcceptWaveform(payload):
                text = json.loads(self._recognizer.Result()).get("text", "")
            else:
                text = json.loads(self._recognizer.PartialResult()).get("partial", "")
            moment = time.monotonic()
            event = self._consume(text)
            trigger = None if event else self.scene.feed(payload, moment)
            if trigger is not None:
                # Gesto (quando habilitado) abre a cena, nunca o ditado. O
                # motivo e o cooldown já são registrados por scene.SceneGate.
                self.scene.suspend(self._cooldown, trigger.timestamp)
                if self.on_scene is not None:
                    self.on_scene(trigger)
            if event is not None:
                # Enquanto a fala está ativa (bip, gravação, resposta), nem a voz
                # do alto-falante nem palmas acidentais reabrem os portões.
                self.entry.suspend(self._cooldown, event.timestamp)
                self.scene.suspend(self._cooldown, event.timestamp)
                LOGGER.info("Wake word: %s (%s)", event.phrase, event.transcript)
                self.on_wake(event)

        LOGGER.info(
            "Cena de entrada pronta: atalho/comando de voz; palmas %s "
            "(armado %.1fs, cooldown da cena %.1fs).",
            "ligadas" if scene.CLAP_ENABLED else "desligadas",
            self.entry.arm_seconds,
            getattr(self.scene, "cooldown", self.entry.cooldown),
        )
        LOGGER.info("Ouvindo microfone. Frases: %s", " | ".join(configured_phrases()))
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                            blocksize=512, device=self.device, callback=callback):
            while True:
                time.sleep(0.2)


def create_wake_detector(on_wake, **kwargs):
    """Fábrica de wake word (dez/2026).

    ``SEVERINO_WAKE_ENGINE=openwakeword`` -> OpenWakeWordDetector (ONNX,
    sempre ligado, quase nada de CPU). Exige modelo ``.onnx`` treinado
    para a frase — sem ele, levanta RuntimeError explicativo e quem
    chama deve cair para o ``WakeDetector`` (Vosk, padrão).
    Qualquer outro valor -> ``WakeDetector`` (Vosk, comportamento antigo).
    """
    if os.getenv("SEVERINO_WAKE_ENGINE", "vosk").strip().lower() == "openwakeword":
        from .wake_openwakeword import OpenWakeWordDetector

        return OpenWakeWordDetector(on_wake, **kwargs)
    return WakeDetector(on_wake, **kwargs)
