"""Loop de escuta: wake word -> bip -> gravação -> S.E.V.E.R.I.N.O. -> voz.

Executar:
    py -3 -m wake_word.cli

Variáveis:
    SEVERINO_ASSISTANT_URL   (padrão http://127.0.0.1:8002)
    SEVERINO_VOICE_URL       (padrão http://127.0.0.1:8001)
    SEVERINO_SPEAK_REPLY     (1 para falar a resposta; padrão 1)
    SEVERINO_MOBILE_URL/TOKEN (HUD nativa: padrão https://127.0.0.1:8765)
    SEVERINO_PC_URL/TOKEN    (briefing matinal local, quando disponível)
    SEVERINO_SCENE_APPS      (apps da cena; vazio/none abre nenhum app)
    SEVERINO_CLAP_ENABLED    (padrão false: palmas não disparam a cena)

A frase de chamada notifica a HUD nativa (tela inicial limpa) e abre o ditado.
A CENA DE ENTRADA só abre por atalho global
(Ctrl+Alt+E) ou comando explícito ("Severino, iniciar cena" / "modo trabalho").
``entry.ENTRY_GATE`` e ``scene.SCENE_GATE`` impedem falso disparo durante o bip,
a gravação e a resposta falada; o cooldown da cena é de no mínimo 30 s.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path

import httpx

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word.detector import WakeDetector, WakeEvent  # noqa: E402
from wake_word.entry import ENTRY_GATE  # noqa: E402
from wake_word.feedback import play_feedback  # noqa: E402
from wake_word.phrases import normalise  # noqa: E402
from wake_word.recorder import record_command  # noqa: E402
from wake_word.scene import SCENE_GATE, run_scene  # noqa: E402
from wake_word.speak import speak as speak_xtts  # noqa: E402

LOGGER = logging.getLogger("severino.wake")

ASSISTANT_URL = os.getenv("SEVERINO_ASSISTANT_URL", "http://127.0.0.1:8002").rstrip("/")
PC_URL = os.getenv("SEVERINO_PC_URL", "").rstrip("/")
PC_TOKEN = os.getenv("SEVERINO_PC_TOKEN", "")
# HUD nativa: rota local já existente no mobile_server. TLS da HUD é local e
# autoassinado, por isso verify=False — nunca usar esta ponte fora do loopback.
HUD_URL = os.getenv("SEVERINO_MOBILE_URL", "https://127.0.0.1:8765").rstrip("/")
HUD_TOKEN = os.getenv("SEVERINO_MOBILE_TOKEN", "").strip()
HUD_TIMEOUT = float(os.getenv("SEVERINO_HUD_TIMEOUT", "2"))
SPEAK_REPLY = os.getenv("SEVERINO_SPEAK_REPLY", "1").strip().lower() in {"1", "true", "yes", "on"}
ENTRY_BUSY_SECONDS = float(os.getenv("SEVERINO_ENTRY_BUSY_SECONDS", "12"))
BRIEFING_HINTS = (
    "bom dia", "bom dia severino", "briefing", "resumo matinal",
    "resumo da manhã", "resumo da manha", "o que tem hoje", "agenda de hoje",
)
SCENE_HINTS = (
    "iniciar cena", "iniciar a cena", "abrir cena", "cena de entrada",
    "modo trabalho", "modo de trabalho", "iniciar modo trabalho",
)

# Conversa e última ação pendente vivem enquanto o plantão estiver ativo.
HISTORY: list = []
LAST_PENDING: str = ""
CONFIRM_WORDS = {"pode", "pode sim", "pode fazer", "pode fazer chefia", "confirmo", "autorizo", "faz aí", "faz ai"}


def transcribe_command(pcm: bytes) -> str:
    """Transcreve o comando com o mesmo modelo Vosk do wake word."""
    from vosk import KaldiRecognizer, Model

    from wake_word.detector import model_path

    recognizer = KaldiRecognizer(Model(str(model_path())), 16000)
    recognizer.AcceptWaveform(pcm)
    return (json.loads(recognizer.FinalResult()).get("text") or "").strip()


def wants_briefing(message: str) -> bool:
    clean = normalise(message)
    return any(hint in clean for hint in BRIEFING_HINTS)


def wants_scene(message: str) -> bool:
    """Comando de voz explícito de cena — nunca é inferido de ruído/palmas."""
    clean = normalise(message)
    return any(hint in clean for hint in SCENE_HINTS)


def call_briefing() -> str:
    """Busca o briefing na estação PC (somente loopback, token local)."""
    response = httpx.get(
        f"{PC_URL}/api/briefing",
        headers={"X-Severino-Token": PC_TOKEN},
        timeout=30.0,
    )
    response.raise_for_status()
    return (response.json().get("resumo") or "").strip()


def call_assistant(message: str) -> str:
    """Manda o comando ao modo PC. Sem token, cai para o assistente antigo."""
    global LAST_PENDING

    # "Bom dia" e "briefing" não precisam de modelo: leem memória e status locais.
    if wants_briefing(message) and PC_URL and PC_TOKEN:
        try:
            reply = call_briefing()
            if reply:
                LAST_PENDING = ""
                HISTORY.append({"role": "user", "content": message})
                HISTORY.append({"role": "assistant", "content": reply})
                del HISTORY[:-20]
                return reply
        except Exception as exc:
            LOGGER.warning("Briefing indisponível; caindo para o modelo: %s", exc)

    if PC_URL and PC_TOKEN:
        response = httpx.post(
            f"{PC_URL}/api/chat",
            headers={"X-Severino-Token": PC_TOKEN},
            json={
                "message": message,
                "history": HISTORY[-10:],
                "operator_mode": True,
            },
            timeout=120.0,
        )
        response.raise_for_status()
        data = response.json()
        LAST_PENDING = ""
        for action in data.get("actions", []):
            result = action.get("resultado") or {}
            if result.get("precisa_confirmacao"):
                LAST_PENDING = result.get("id", "")
                break
        reply = data.get("reply", "Sem resposta, chefia.")
        HISTORY.append({"role": "user", "content": message})
        HISTORY.append({"role": "assistant", "content": reply})
        del HISTORY[:-20]
        return reply

    response = httpx.post(
        f"{ASSISTANT_URL}/api/severino",
        json={"message": message, "user": {"role": "viewer"}, "voice": False},
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json().get("reply", "Sem resposta, chefia.")


def speak(text: str) -> bool:
    """Fala a resposta com a MESMA voz XTTS v2 de cena e briefing."""
    if not SPEAK_REPLY:
        return False
    try:
        ok = speak_xtts(text, timeout=90.0)
    except Exception as exc:  # pragma: no cover - depende de serviço externo
        LOGGER.warning("Não foi possível falar a resposta: %s", exc)
        return False
    if not ok:
        LOGGER.warning("Voz indisponível; resposta em texto: %s", text)
    return ok


def notify_hud(message: str = "ativar estação") -> bool:
    """Mostra a tela inicial na HUD nativa, sem falar e sem abrir ditado nela."""
    headers = {"Content-Type": "application/json"}
    if HUD_TOKEN:
        headers["X-Severino-Token"] = HUD_TOKEN
    try:
        response = httpx.post(
            f"{HUD_URL}/api/comando",
            headers=headers,
            json={"text": message, "speak": False},
            timeout=HUD_TIMEOUT,
            verify=False,
        )
        if response.status_code != 200:
            LOGGER.info("HUD nativa recusou o aviso (%s).", response.status_code)
            return False
        LOGGER.info("HUD nativa notificada: tela inicial ativada.")
        return True
    except Exception as exc:  # HUD fechada não pode atrasar o ditado local
        LOGGER.info("HUD nativa indisponível; ditado local segue ativo (%s).",
                    type(exc).__name__)
        return False


def notify_hud_async(message: str = "ativar estação") -> threading.Thread:
    """Dispara o aviso em thread própria para o bip ser imediato."""
    thread = threading.Thread(
        target=notify_hud, args=(message,),
        name="severino-hud-notify", daemon=True)
    thread.start()
    return thread


def on_wake(event: WakeEvent) -> None:
    global LAST_PENDING

    # 0) fecha o portão enquanto a cena está ativa: nem o bip, nem a voz do
    #    alto-falante, nem palmas no meio da fala podem reabrir a escuta.
    ENTRY_GATE.suspend(ENTRY_BUSY_SECONDS, event.timestamp)
    SCENE_GATE.suspend(ENTRY_BUSY_SECONDS, event.timestamp)

    # 0a) a HUD nativa mostra a tela inicial limpa na hora da chamada; o
    #     ditado continua como comando seguinte, não como janela solta.
    notify_hud_async("ativar estação")

    # 1) feedback imediato ANTES de começar a gravar
    play_feedback()

    # 2) grava o comando seguinte
    recording = record_command()
    if len(recording.audio) < 1600:
        LOGGER.info("Nenhum comando detectado após a chamada.")
        return

    message = transcribe_command(recording.audio)
    if not message:
        LOGGER.info("Comando vazio após a chamada.")
        return
    LOGGER.info("Comando: %s", message)

    # 2a) cena de entrada por comando explícito: não passa pelo modelo e não
    #     fala a resposta duas vezes — run_scene já envia a saudação ao /speak.
    if wants_scene(message):
        trigger = SCENE_GATE.command(message)
        if trigger is None:
            LOGGER.info("Cena por voz ignorada: cooldown mínimo de %.0fs.",
                        SCENE_GATE.cooldown)
            speak("Cena recente, chefia. Aguardo o próximo comando.")
            return
        print("S.E.V.E.R.I.N.O.: cena iniciada por voz.", flush=True)
        run_scene(trigger)
        ENTRY_GATE.suspend(ENTRY_BUSY_SECONDS, trigger.timestamp)
        return

    # 2b) confirmação por voz da última ação pendente
    if LAST_PENDING and message.strip().lower().strip(".,!? ") in CONFIRM_WORDS:
        try:
            response = httpx.post(
                f"{PC_URL}/api/confirm/{LAST_PENDING}",
                headers={"X-Severino-Token": PC_TOKEN},
                timeout=60.0,
            )
            response.raise_for_status()
            reply = response.json().get("reply", "Feito, chefia.")
            LAST_PENDING = ""
            print(f"S.E.V.E.R.I.N.O.: {reply}", flush=True)
            speak(reply)
            return
        except Exception as exc:
            LOGGER.warning("Falha ao confirmar por voz: %s", exc)

    # 3) envia ao S.E.V.E.R.I.N.O. e fala a resposta quando possível
    try:
        reply = call_assistant(message)
    except Exception as exc:
        LOGGER.warning("Falha ao chamar o assistente: %s", exc)
        return
    print(f"S.E.V.E.R.I.N.O.: {reply}", flush=True)
    speak(reply)


def main() -> int:
    logging.basicConfig(level=os.getenv("SEVERINO_LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    detector = WakeDetector(
        on_wake=on_wake, entry_gate=ENTRY_GATE,
        on_scene=run_scene, scene_gate=SCENE_GATE,
    )
    try:
        detector.load()
    except Exception as exc:
        LOGGER.error("Não foi possível iniciar o detector: %s", exc)
        return 1
    try:
        detector.listen()
    except KeyboardInterrupt:
        LOGGER.info("Encerrando escuta.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
