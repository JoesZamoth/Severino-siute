"""Cena de entrada explícita: Ctrl+Alt+E ou comando de voz.

Palmas e picos de áudio ficam DESLIGADOS por padrão
(``SEVERINO_CLAP_ENABLED=false``) para eliminar o disparo falso contínuo. Se
alguém quiser o gesto de volta, basta ligar a variável explicitamente. O atalho
global e o comando de voz ("Severino, iniciar cena" / "modo trabalho") seguem
disponíveis e passam pelo mesmo portão.

Depois de aceita, a cena entra em cooldown mínimo de 30 s — inclusive entre
processos, através de um arquivo de estado local — e registra o motivo do
disparo no log.

Ao disparar, a cena cumpre duas ações locais e auditáveis:

1. saudação em voz via ``POST http://127.0.0.1:8001/speak``;
2. abertura somente dos apps listados em ``SEVERINO_SCENE_APPS``. Ausente,
   vazio ou ``none`` abre nenhum app: apenas a saudação.

Nenhuma rota, tabela ou configuração do ERP é alterada. Nenhum token é gravado
nem enviado para fora de 127.0.0.1.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word import apps as app_catalog  # noqa: E402
from wake_word.entry import EntryGate, Trigger  # noqa: E402
from wake_word import speak as speech  # noqa: E402

LOGGER = logging.getLogger("severino.wake.scene")
GREETING = os.getenv(
    "SEVERINO_SCENE_GREETING",
    "Bom, chefia. Severino na área. O algoritmo já foi avisado.",
)
MIN_COOLDOWN = 30.0


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().casefold() in {"1", "true", "yes", "on"}


# Gatilho automático por palma/pico DESLIGADO por padrão: era a origem do
# disparo falso contínuo. Só uma configuração explícita reativa o gesto.
CLAP_ENABLED = _env_flag("SEVERINO_CLAP_ENABLED", False)
COOLDOWN = max(MIN_COOLDOWN, float(os.getenv("SEVERINO_SCENE_COOLDOWN", "30")))
ARM_SECONDS = float(os.getenv("SEVERINO_SCENE_ARM_SECONDS", "0"))
MIN_GAP = float(os.getenv("SEVERINO_SCENE_MIN_GAP", "0.25"))
MAX_GAP = float(os.getenv("SEVERINO_SCENE_MAX_GAP", "0.9"))

THRESHOLD = float(os.getenv("SEVERINO_CLAP_THRESHOLD", "0.05"))
CREST = float(os.getenv("SEVERINO_CLAP_CREST", "2.0"))
QUIET_FLOOR = float(os.getenv("SEVERINO_SCENE_QUIET_FLOOR", "0.01"))
# O atalho global nasce em outro processo; o cooldown precisa sobreviver a ele.
DEFAULT_STATE_FILE = Path(__file__).resolve().parent.parent / "state" / "scene_last_trigger.txt"


def _state_file() -> Path:
    configured = os.getenv("SEVERINO_SCENE_STATE_FILE", "").strip()
    return Path(configured) if configured else DEFAULT_STATE_FILE


def _last_trigger_epoch() -> float:
    try:
        return float(_state_file().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0.0


def _cooldown_open(cooldown: float, now_epoch: Optional[float] = None) -> bool:
    moment = time.time() if now_epoch is None else now_epoch
    return moment - _last_trigger_epoch() >= cooldown


def _record_trigger() -> None:
    try:
        path = _state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("%.3f" % time.time(), encoding="utf-8")
    except OSError as exc:
        LOGGER.debug("Não foi possível registrar o timestamp da cena: %s", exc)

# Qualquer app instalado pode ser pedido; a denylist de ferramentas críticas
# vive em wake_word.apps e é aplicada antes da abertura.
APP_ALLOWLIST = {
    key: (values[0] if isinstance(values, tuple) else values)
    for key, values in app_catalog.COMMON_ALIASES.items()
    if not app_catalog.is_denied(key)
}


class DoublePalmDetector:
    """Dois picos curtos sobre silêncio, 0,25–0,9 s de distância e cooldown."""

    def __init__(self, min_gap: float = MIN_GAP, max_gap: float = MAX_GAP,
                 cooldown: float = COOLDOWN, threshold: float = THRESHOLD,
                 crest: float = CREST, quiet_floor: float = QUIET_FLOOR) -> None:
        self.min_gap = min_gap
        self.max_gap = max_gap
        self.cooldown = cooldown
        self.threshold = threshold
        self.crest = crest
        self.quiet_floor = quiet_floor
        self.reset()
        # -inf evita que o primeiro par seja descartado quando o relógio de
        # teste começa em 0 e o cooldown é de 30 s.
        self._last_accepted = -float("inf")

    def reset(self) -> None:
        self._baseline = False      # já houve silêncio antes do primeiro pico
        self._first_at: Optional[float] = None
        self._quiet_blocks = 0

    def _levels(self, pcm: bytes) -> tuple:
        samples = np.frombuffer(pcm, dtype="<i2")
        if samples.size == 0:
            return 0.0, 0.0
        values = samples.astype(np.float64) / 32768.0
        return float(np.max(np.abs(values))), float(np.sqrt(np.mean(values ** 2)))

    def feed(self, pcm: bytes, now: Optional[float] = None) -> bool:
        """Devolve True somente no segundo impulso de um par válido."""
        if not pcm:
            return False
        moment = time.monotonic() if now is None else now
        if moment - self._last_accepted < self.cooldown:
            return False

        peak, rms = self._levels(pcm)
        if peak <= self.quiet_floor:
            # linha de base silenciosa: necessária antes do primeiro pico e
            # contada também entre o primeiro e o segundo.
            self._baseline = True
            if self._first_at is not None:
                self._quiet_blocks += 1
            return False

        impulse = peak >= self.threshold and peak / max(rms, 1e-6) >= self.crest
        if not impulse:
            # ruído contínuo não é estalo e não substitui o silêncio.
            return False

        if self._first_at is None:
            if not self._baseline:
                return False
            self._first_at = moment
            self._quiet_blocks = 0
            return False

        gap = moment - self._first_at
        pair_ok = (
            self.min_gap <= gap <= self.max_gap and self._quiet_blocks >= 1
        )
        self._first_at = moment
        self._quiet_blocks = 0
        if not pair_ok:
            return False

        self.reset()
        self._last_accepted = moment
        return True


class SceneGate:
    """Portão compartilhado entre atalho, comando de voz e palmas (opcionais)."""

    def __init__(self, cooldown: float = COOLDOWN, arm_seconds: float = ARM_SECONDS,
                 detector: Optional[DoublePalmDetector] = None) -> None:
        self.cooldown = max(MIN_COOLDOWN, float(cooldown))
        self.gate = EntryGate(cooldown=self.cooldown, arm_seconds=arm_seconds)
        self.palms = detector or DoublePalmDetector(cooldown=self.cooldown)

    def suspend(self, seconds: float, now: Optional[float] = None) -> None:
        self.gate.suspend(seconds, now)

    def _accept(self, source: str, phrase: str, now: Optional[float] = None,
                transcript: str = "", allow_busy: bool = False) -> Optional[Trigger]:
        moment = time.monotonic() if now is None else now
        if not _cooldown_open(self.cooldown):
            LOGGER.info(
                "Cena ignorada: motivo=%s cooldown=%.0fs", source, self.cooldown,
            )
            return None
        trigger = self.gate.accept(
            source, transcript or phrase, moment,
            phrase=phrase, allow_busy=allow_busy,
        )
        if trigger is None:
            LOGGER.info("Cena ignorada: motivo=%s portão fechado", source)
            return None
        _record_trigger()
        LOGGER.info(
            "Cena de entrada disparada: motivo=%s frase=%s transcricao=%s cooldown=%.0fs",
            trigger.source, trigger.phrase, trigger.transcript, self.cooldown,
        )
        return trigger

    def feed(self, pcm: bytes, now: Optional[float] = None) -> Optional[Trigger]:
        """Palmas: desligadas por padrão; nunca disparam sem configuração explícita."""
        if not CLAP_ENABLED:
            return None
        moment = time.monotonic() if now is None else now
        if self.palms.feed(pcm, moment):
            return self._accept("palmas", "duas palmas", moment)
        return None

    def hotkey(self, now: Optional[float] = None) -> Optional[Trigger]:
        return self._accept("atalho", "ctrl+alt+e", now)

    def command(self, message: str = "", now: Optional[float] = None) -> Optional[Trigger]:
        """Comando de voz explícito: "iniciar cena" / "modo trabalho"."""
        return self._accept(
            "voz", "comando de voz", now,
            transcript=str(message or "").strip()[:120], allow_busy=True,
        )


def allowed_apps(raw: Optional[str] = None) -> List[str]:
    """Nomes de apps que a cena deve abrir.

    - ausente, vazio, ``none``/``nenhum``: nenhum app — só a saudação;
    - lista separada por vírgulas/ponto-e-vírgula: itens resolvidos pelo
      catálogo dinâmico (fuzzy match), com denylist aplicada;
    - ``all``: não abre dezenas de janelas sozinha; continua sem apps locais.
    """
    value = os.getenv("SEVERINO_SCENE_APPS", "") if raw is None else raw
    text = str(value or "").strip()
    key = text.casefold()
    if key in {"", "none", "nenhum", "off", "false"}:
        return []
    if key == "all":
        LOGGER.info("SEVERINO_SCENE_APPS=all: a cena não abre apps automaticamente.")
        return []
    names: List[str] = []
    for part in text.replace(",", ";").split(";"):
        name = part.strip()
        if not name or app_catalog.is_denied(name):
            continue
        found = app_catalog.resolve(name)[0]
        if found is not None and found.name not in names:
            names.append(found.name)
    return names


def play_audio(payload: bytes) -> bool:
    """Reprodutor único, compartilhado com cli e briefing."""
    return speech.play(payload)


def greet(client: Optional[httpx.Client] = None, text: str = GREETING) -> bool:
    """Fala a saudação na MESMA voz XTTS v2; falha em silêncio."""
    own = client is None
    client = client or httpx.Client()
    try:
        payload = speech.fetch(text[:300], client=client)
        if payload is None:
            print("Voz indisponível; cena segue sem fala.", flush=True)
            return False
        play_audio(payload)
        return True
    except Exception as exc:
        print(f"Não foi possível falar a saudação: {exc}", flush=True)
        return False
    finally:
        if own:
            client.close()


def open_apps(apps: Optional[List[str]] = None) -> List[str]:
    """Abre os apps pedidos via catálogo dinâmico; denylist é rígida."""
    launched: List[str] = []
    for name in (apps if apps is not None else allowed_apps()):
        found = app_catalog.resolve(str(name))[0] if isinstance(name, str) else name
        if found is None or app_catalog.is_denied(str(found.path)):
            print(f"App bloqueado ou não encontrado: {name}", flush=True)
            continue
        ok, message = app_catalog.launch(found)
        if ok:
            launched.append(found.name)
        else:
            print(message, flush=True)
    return launched


def run_scene(trigger: Trigger, client: Optional[httpx.Client] = None) -> Dict[str, Any]:
    """Executa a cena: saudação em voz + apps permitidos."""
    spoken = greet(client)
    apps = open_apps()
    result = {
        "origem": trigger.source,
        "frase": trigger.phrase,
        "saudacao": spoken,
        "apps": apps,
        "timestamp": trigger.timestamp,
    }
    print(
        "Cena de entrada (%s): voz=%s apps=%s"
        % (trigger.source, "ok" if spoken else "indisponível", ",".join(apps) or "nenhum"),
        flush=True,
    )
    LOGGER.info(
        "Cena executada: motivo=%s frase=%s saudacao=%s apps=%s",
        trigger.source, trigger.phrase, "ok" if spoken else "indisponível",
        ",".join(apps) or "nenhum",
    )
    return result


SCENE_GATE = SceneGate()


def main() -> int:
    source = sys.argv[1] if len(sys.argv) > 1 else "atalho"
    if source in {"voz", "comando"} and len(sys.argv) > 2:
        trigger = SCENE_GATE.command(" ".join(sys.argv[2:]))
    else:
        trigger = SCENE_GATE.hotkey()
    if trigger is None:
        print("Cena ignorada: portão em cooldown ou suspenso.", flush=True)
        return 0
    run_scene(trigger)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
