"""
S.E.V.E.R.I.N.O. — microserviço de voz (severino-voice).

Responsabilidade única: receber texto, sintetizar fala em português com clonagem
de voz e devolver o áudio .wav. Nenhuma rota, tela, tabela ou função do ERP
Thrive Business é alterada por este serviço.

Modelo: Coqui TTS · tts_models/multilingual/multi-dataset/xtts_v2
Execução em CUDA com precisão completa (fp32). O XTTS 0.22 mistura dtype nos
módulos de condicionamento quando convertido para fp16 nesta GTX 1060.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from . import hardware

# O Coqui TTS 0.22 importa ``bangla`` mesmo quando apenas ``pt`` é usado.
# Em Python 3.9 isso exige adiar a avaliação de anotações ``bool | None``.
try:  # pragma: no cover - apenas compatibilidade de ambiente
    from scripts.compat_py39 import ensure as _ensure_py39_compat

    _ensure_py39_compat()
except Exception:  # pragma: no cover - não impede a startup se já estiver corrigido
    pass

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

SERVICE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(SERVICE_DIR / ".env")

# O XTTS v2 exige aceite dos termos da Coqui no primeiro download. Em execução
# não interativa (serviço), assumimos o aceite explícito via variável de ambiente.
# IMPORTANTE: o modelo é CPML (não comercial); para uso comercial, obtenha licença
# e substitua o modelo por um compatível.
os.environ.setdefault("COQUI_TOS_AGREED", "1")

LOGGER = logging.getLogger("severino-voice")
logging.basicConfig(
    level=os.getenv("SEVERINO_LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

MODEL_NAME = os.getenv("SEVERINO_TTS_MODEL", "tts_models/multilingual/multi-dataset/xtts_v2")
# Motor de TTS (dez/2026): ``xtts`` (padrão, voz clonada) ou ``kokoro``
# (fallback/principal alternativo, Apache-2.0, voz pronta pt-BR).
# ``SEVERINO_TTS_FALLBACK=kokoro`` usa o Kokoro só quando o XTTS falha
# ou o WAV de referência some — nunca troca de voz no meio de uma frase
# sem registrar. XTTS v2 é CPML (não comercial); ver tts_kokoro.py.
TTS_ENGINE = os.getenv("SEVERINO_TTS_ENGINE", "xtts").strip().lower()
TTS_FALLBACK = os.getenv("SEVERINO_TTS_FALLBACK", "kokoro").strip().lower()
KOKORO_VOICE = os.getenv("SEVERINO_TTS_KOKORO_VOICE", "pf_dora").strip() or "pf_dora"
LANGUAGE = os.getenv("SEVERINO_LANGUAGE", "pt")
DEFAULT_SPEAKER_WAV = SERVICE_DIR.parent / "assets" / "severino_ref.wav"
SPEAKER_WAV = Path(
    os.getenv("SEVERINO_SPEAKER_WAV", str(DEFAULT_SPEAKER_WAV))
).expanduser().resolve()
DEVICE_PREFERENCE = os.getenv("SEVERINO_DEVICE", "auto").strip().lower()
# fp16 desligado por padrão: o XTTS 0.22 gera erro de dtype misto no
# condicionamento (speaker encoder / mel) em CUDA 11.8 + GTX 1060.
FP16_ENABLED = os.getenv("SEVERINO_FP16", "0").strip().lower() in {"1", "true", "yes", "on"}
# O XTTS aceita speed de 0.5 a 2.0. 1.05 encurta a fala sem comer a dicção
# (1.10+ já começa a perder palavras na validação por transcrição).
TTS_SPEED = max(0.5, min(2.0, float(os.getenv("SEVERINO_TTS_SPEED", "1.05"))))
# Cache em memória das falas já geradas: frases fixas viram resposta instantânea.
CACHE_MAX = max(1, int(os.getenv("SEVERINO_TTS_CACHE_MAX", "64")))
MAX_CHARS = int(os.getenv("SEVERINO_MAX_CHARS", "1200"))
KEEP_OUTPUT = os.getenv("SEVERINO_KEEP_OUTPUT", "0").strip().lower() in {"1", "true", "yes", "on"}
OUTPUT_DIR = Path(os.getenv("SEVERINO_OUTPUT_DIR", str(SERVICE_DIR / "output"))).expanduser().resolve()

# Torch é importado no carregamento do modelo; manter None aqui permite que
# /health reporte um erro claro caso a dependência CUDA não esteja instalada.
torch: Any = None
_TORCH_ERROR: Optional[str] = None
try:
    import torch as _torch

    torch = _torch
except ImportError as exc:  # pragma: no cover - dependência obrigatória
    _TORCH_ERROR = str(exc)


# ---------------------------------------------------------------------------
# Estado do modelo
# ---------------------------------------------------------------------------

_STATE: Dict[str, Any] = {
    "ready": False,
    "device": None,
    "fp16": False,
    "error": None,
    "model": MODEL_NAME,
}
_MODEL_LOCK = threading.Lock()
# Acessado sempre sob _MODEL_LOCK (ver speak() e synthesize()).
_SPEAK_CACHE: OrderedDict = OrderedDict()


def resolve_device() -> str:
    """Escolhe CUDA quando disponível, respeitando SEVERINO_DEVICE."""
    if torch is None:
        raise RuntimeError(f"PyTorch indisponível: {_TORCH_ERROR}")

    if DEVICE_PREFERENCE in {"cuda", "gpu"}:
        if not torch.cuda.is_available():
            raise RuntimeError("SEVERINO_DEVICE=cuda, mas torch.cuda.is_available() é False.")
        return "cuda"

    if DEVICE_PREFERENCE in {"cpu"}:
        return "cpu"

    return "cuda" if torch.cuda.is_available() else "cpu"


def load_model() -> None:
    """Carrega o XTTS uma única vez, mantendo fp32 na GPU por estabilidade."""
    if _STATE["ready"]:
        return

    device = resolve_device()
    profile = hardware.detect(torch)
    _STATE["hardware"] = profile
    LOGGER.info(
        "Hardware: cuda=%s VRAM=%s/%s MB (%s)",
        profile["cuda_available"], profile["vram_free_mb"],
        profile["vram_total_mb"], profile["note"],
    )

    try:
        from TTS.api import TTS
    except ImportError as exc:  # pragma: no cover - dependência obrigatória
        raise RuntimeError(f"Coqui TTS não instalado: {exc}") from exc

    LOGGER.info("Carregando modelo %s em %s", MODEL_NAME, device)
    tts = TTS(model_name=MODEL_NAME, progress_bar=False, gpu=(device == "cuda"))

    # Garante que todos os submódulos (GPT + decoder) estejam no dispositivo.
    try:
        tts.to(device)
    except (AttributeError, TypeError):
        synthesizer = getattr(tts, "synthesizer", None)
        tts_model = getattr(synthesizer, "tts_model", None)
        if tts_model is not None and hasattr(tts_model, "to"):
            tts_model.to(device)

    applied_fp16 = False
    if FP16_ENABLED:
        LOGGER.warning(
            "SEVERINO_FP16=1 ignorado: o XTTS 0.22 mistura dtype no condicionamento; "
            "usando fp32 para garantir síntese estável."
        )

    if device == "cuda":
        torch.cuda.empty_cache()

    _STATE.update(
        {
            "ready": True,
            "device": device,
            "fp16": applied_fp16,
            "error": None,
            "tts": tts,
            "tts_engine": TTS_ENGINE,
            "tts_fallback": TTS_FALLBACK,
            "kokoro_voice": KOKORO_VOICE,
        }
    )
    LOGGER.info("Modelo pronto. device=%s fp16=%s", device, applied_fp16)


def _ref_signature() -> str:
    """Detecta a troca do WAV de referência para invalidar o cache."""
    try:
        st = SPEAKER_WAV.stat()
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return "ausente"


def _cache_key(text: str) -> str:
    return f"{MODEL_NAME}|{LANGUAGE}|{TTS_SPEED}|{SPEAKER_WAV}|{_ref_signature()}|{text}"


def synthesize(text: str) -> bytes:
    """Gera o WAV e devolve os bytes. Chamada sempre sob _MODEL_LOCK."""
    key = _cache_key(text)
    cached = _SPEAK_CACHE.get(key)
    if cached is not None:
        _SPEAK_CACHE.move_to_end(key)
        LOGGER.info("Cache de voz HIT (%d chars)", len(text))
        return cached

    if not SPEAKER_WAV.is_file():
        raise FileNotFoundError(
            f"Áudio de referência não encontrado: {SPEAKER_WAV}. "
            "Coloque o arquivo em ../assets/severino_ref.wav."
        )

    tts = _STATE.get("tts")
    if tts is None:
        raise RuntimeError("Modelo TTS não carregado.")

    if torch is not None and _STATE.get("device") == "cuda":
        torch.cuda.empty_cache()

    with tempfile.TemporaryDirectory(prefix="severino-voice-") as tmp_dir:
        wav_path = Path(tmp_dir) / "severino.wav"
        tts.tts_to_file(
            text=text,
            file_path=str(wav_path),
            speaker_wav=str(SPEAKER_WAV),
            language=LANGUAGE,
            speed=TTS_SPEED,
        )
        payload = wav_path.read_bytes()

    if KEEP_OUTPUT:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        saved = OUTPUT_DIR / f"severino-{uuid.uuid4().hex}.wav"
        saved.write_bytes(payload)
        LOGGER.info("Áudio também salvo em %s", saved)

    if len(_SPEAK_CACHE) >= CACHE_MAX:
        _SPEAK_CACHE.popitem(last=False)
    _SPEAK_CACHE[key] = payload
    LOGGER.info("Cache de voz MISS (%d chars) -> %d/%d entradas", len(text), len(_SPEAK_CACHE), CACHE_MAX)
    return payload


def synthesize_with_fallback(text: str) -> tuple[bytes, str]:
    """Síntese com fallback (dez/2026). Devolve (wav, motor_usado).

    - ``SEVERINO_TTS_ENGINE=kokoro``: usa Kokoro-82M direto (voz pronta
      pt-BR, Apache-2.0). Útil para uso comercial ou quando o XTTS falha.
    - Padrão (``xtts``): tenta o XTTS clonado; se falhar e
      ``SEVERINO_TTS_FALLBACK=kokoro``, usa o Kokoro e registra qual
      motor falou — a HUD mostra o motor no log, sem trocar de voz em
      silêncio. Sem fallback disponível, a exceção original é relançada.
    """
    if TTS_ENGINE == "kokoro":
        from .tts_kokoro import synthesize_kokoro

        return synthesize_kokoro(text, voice=KOKORO_VOICE, speed=TTS_SPEED), "kokoro"
    try:
        return synthesize(text), "xtts"
    except Exception as exc:
        if TTS_FALLBACK != "kokoro":
            raise
        LOGGER.warning("XTTS falhou (%s); usando fallback Kokoro.", exc)
        from .tts_kokoro import synthesize_kokoro

        return synthesize_kokoro(text, voice=KOKORO_VOICE, speed=TTS_SPEED), "kokoro"


# ---------------------------------------------------------------------------
# Aplicação FastAPI
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        load_model()
    except Exception as exc:  # falha não derruba o processo; /health reporta
        _STATE["error"] = str(exc)
        LOGGER.exception("Falha ao carregar o modelo TTS: %s", exc)
    yield

    _STATE["ready"] = False
    _STATE["tts"] = None
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()
    LOGGER.info("Recursos do modelo liberados.")


app = FastAPI(
    title="S.E.V.E.R.I.N.O. Voice",
    description="Microserviço isolado de síntese de voz com clonagem (Coqui XTTS v2).",
    version="1.0.0",
    lifespan=lifespan,
)


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_CHARS, description="Texto a ser falado.")


@app.get("/")
def root() -> Dict[str, str]:
    return {
        "service": "severino-voice",
        "assistant": "S.E.V.E.R.I.N.O.",
        "endpoint": "POST /speak",
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok" if _STATE["ready"] else "unavailable",
        "model": MODEL_NAME,
        "tts_engine": TTS_ENGINE,
        "tts_fallback": TTS_FALLBACK,
        "kokoro_voice": KOKORO_VOICE,
        "device": _STATE["device"],
        "fp16": _STATE["fp16"],
        "language": LANGUAGE,
        "speaker_wav": str(SPEAKER_WAV),
        "speaker_wav_exists": SPEAKER_WAV.is_file(),
        "ref_signature": _ref_signature(),
        "hardware": _STATE.get("hardware") or hardware.detect(torch),
        "speed": TTS_SPEED,
        "cache_entries": len(_SPEAK_CACHE),
        "cache_max": CACHE_MAX,
        "error": _STATE["error"],
    }


@app.post("/speak")
def speak(request: SpeakRequest) -> Response:
    """Recebe {"text": "..."} e retorna um áudio WAV em português."""
    text = request.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="O campo 'text' não pode ser vazio.")

    # Com SEVERINO_TTS_ENGINE=kokoro, o Kokoro não precisa do XTTS nem
    # do WAV de referência: o 503 abaixo só vale para o caminho XTTS.
    if TTS_ENGINE != "kokoro":
        if not _STATE["ready"] or _STATE.get("tts") is None:
            detail = _STATE["error"] or "Modelo TTS ainda não foi carregado."
            raise HTTPException(status_code=503, detail=detail)

        if not SPEAKER_WAV.is_file():
            raise HTTPException(
                status_code=503,
                detail=f"Áudio de referência ausente: {SPEAKER_WAV}",
            )

    try:
        with _MODEL_LOCK:
            cache_hit = _cache_key(text) in _SPEAK_CACHE
            audio, engine_used = synthesize_with_fallback(text)
    except Exception as exc:
        LOGGER.exception("Falha na síntese de voz")
        raise HTTPException(status_code=500, detail=f"Falha ao gerar áudio: {exc}") from exc

    return Response(
        content=audio,
        media_type="audio/wav",
        headers={
            "Content-Disposition": 'inline; filename="severino.wav"',
            "X-Severino-Language": LANGUAGE,
            "X-Severino-Device": str(_STATE["device"]),
            "X-Severino-Fp16": str(_STATE["fp16"]).lower(),
            "X-Severino-Speed": str(TTS_SPEED),
            "X-Severino-Cache": "hit" if cache_hit else "miss",
            "X-Severino-Tts-Engine": engine_used,
        },
    )
