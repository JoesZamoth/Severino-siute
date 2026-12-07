"""Portão de entrada: wake word, cena explícita e palmas (opcionais).

Palmas/picos de áudio ficam DESLIGADOS por padrão via SEVERINO_CLAP_ENABLED;
o disparo automático pelo microfone era a origem de falsas entradas de cena.
O atalho global e o comando de voz continuam passando por ``EntryGate.accept``.

Uma palma sozinha, ruído contínuo, a própria resposta falada do S.E.V.E.R.I.N.O.
e o bip de feedback NÃO abrem a cena. Quando o gesto é reativado, a aceitação exige:

- dois impulsos curtos (pico alto sobre RMS baixo) separados por 250–900 ms;
- pelo menos um bloco silencioso entre eles;
- período de armado após iniciar o plantão;
- janela de suspensão enquanto o assistente fala/grava;
- cooldown compartilhado com a wake word.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

# A cena de entrada usa palma dupla: 0,25–0,9 s entre os picos e 5 s de
# cooldown. Os nomes antigos continuam valendo como override por ambiente.
COOLDOWN = float(os.getenv(
    "SEVERINO_ENTRY_COOLDOWN",
    os.getenv("SEVERINO_SCENE_COOLDOWN", os.getenv("SEVERINO_WAKE_COOLDOWN", "5")),
))
ARM_SECONDS = float(os.getenv("SEVERINO_ENTRY_ARM_SECONDS", "1.5"))
CLAP_THRESHOLD = float(os.getenv("SEVERINO_CLAP_THRESHOLD", "0.05"))
CLAP_CREST = float(os.getenv("SEVERINO_CLAP_CREST", "2.0"))
CLAP_MIN_GAP = float(os.getenv("SEVERINO_CLAP_MIN_GAP", "0.25"))
CLAP_MAX_GAP = float(os.getenv("SEVERINO_CLAP_MAX_GAP", "0.9"))
CLAP_ENABLED = os.getenv("SEVERINO_CLAP_ENABLED", "false").strip().casefold() in {
    "1", "true", "yes", "on",
}


@dataclass(frozen=True)
class Trigger:
    source: str
    phrase: str
    transcript: str
    timestamp: float


class ClapDetector:
    """Detecta um par de palmas em blocos PCM16 mono (16 kHz)."""

    def __init__(
        self,
        threshold: float = CLAP_THRESHOLD,
        crest: float = CLAP_CREST,
        min_gap: float = CLAP_MIN_GAP,
        max_gap: float = CLAP_MAX_GAP,
        cooldown: float = COOLDOWN,
    ) -> None:
        self.threshold = threshold
        self.crest = crest
        self.min_gap = min_gap
        self.max_gap = max_gap
        self.cooldown = cooldown
        self._first_at: Optional[float] = None
        self._quiet_blocks = 0
        self._last_accepted = 0.0

    def reset(self) -> None:
        self._first_at = None
        self._quiet_blocks = 0

    def feed(self, pcm: bytes, now: Optional[float] = None) -> bool:
        """Devolve True apenas no segundo impulso de um par válido."""
        if not pcm:
            return False
        moment = time.monotonic() if now is None else now
        if moment - self._last_accepted < self.cooldown:
            return False

        samples = np.frombuffer(pcm, dtype="<i2")
        if samples.size == 0:
            return False
        values = samples.astype(np.float64) / 32768.0
        peak = float(np.max(np.abs(values)))
        rms = float(np.sqrt(np.mean(values ** 2)))
        impulse = peak >= self.threshold and peak / max(rms, 1e-6) >= self.crest

        if not impulse:
            if self._first_at is not None:
                self._quiet_blocks += 1
            return False

        # Voz contínua mantém o primeiro pulso sendo rearmado e nunca gera par.
        if self._first_at is None:
            self._first_at = moment
            self._quiet_blocks = 0
            return False

        gap = moment - self._first_at
        pair_ok = (
            self.min_gap <= gap <= self.max_gap
            and self._quiet_blocks >= 1
        )
        self._first_at = moment
        self._quiet_blocks = 0
        if not pair_ok:
            return False

        self.reset()
        self._last_accepted = moment
        return True


class EntryGate:
    """Portão único para wake word e palmas."""

    def __init__(self, cooldown: float = COOLDOWN, arm_seconds: float = ARM_SECONDS,
                 clap: Optional[ClapDetector] = None) -> None:
        self.cooldown = cooldown
        self.arm_seconds = arm_seconds
        self.clap = clap or ClapDetector(cooldown=cooldown)
        self.started = time.monotonic()
        self._last = 0.0
        self._busy_until = 0.0

    def suspend(self, seconds: float, now: Optional[float] = None) -> None:
        """Ignora a cena enquanto o Assistente responde, grava ou toca feedback."""
        moment = time.monotonic() if now is None else now
        self._busy_until = max(self._busy_until, moment + max(0.0, seconds))

    def mark(self, now: Optional[float] = None) -> None:
        """Registra disparo já aceito (usado pela wake word)."""
        self._last = time.monotonic() if now is None else now

    def accept(self, source: str, transcript: str, now: Optional[float] = None,
               phrase: Optional[str] = None,
               allow_busy: bool = False) -> Optional[Trigger]:
        """``allow_busy`` é usado só pelo comando de voz explícito de cena."""
        moment = time.monotonic() if now is None else now
        if moment - self.started < self.arm_seconds:
            return None
        if moment < self._busy_until and not allow_busy:
            return None
        if moment - self._last < self.cooldown:
            return None
        self._last = moment
        return Trigger(
            source=source, phrase=phrase or source,
            transcript=transcript, timestamp=moment,
        )

    def feed_clap(self, pcm: bytes, now: Optional[float] = None) -> Optional[Trigger]:
        if not CLAP_ENABLED:
            return None
        moment = time.monotonic() if now is None else now
        if self.clap.feed(pcm, moment):
            return self.accept("palmas", "duas palmas", moment)
        return None


# Compartilhado entre o detector e o CLI: o mesmo portão é suspenso ao falar.
ENTRY_GATE = EntryGate()
