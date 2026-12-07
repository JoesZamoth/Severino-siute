"""S.E.V.E.R.I.N.O. — modo operador exclusivo do PC.

Este serviço roda somente em loopback e NÃO é exposto pelo proxy público do
cascade. Todas as rotas /api/* exigem o cabeçalho X-Severino-Token, cujo valor
existe apenas na página servida por este processo (e na memória dele).
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import briefing, config, integrations, memory, ollama, prompt, tools

LOGGER = logging.getLogger("severino.pc")
logging.basicConfig(
    level=config.LOG_LEVEL,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
# Quando o cascade gerencia este serviço, ele compartilha o token também com o
# processo da wake word. Fora dele, geramos um token novo a cada inicialização.
PC_TOKEN = os.getenv("SEVERINO_PC_TOKEN") or secrets.token_urlsafe(32)

app = FastAPI(
    title="S.E.V.E.R.I.N.O. PC",
    description="Assistente geral e exclusivo do PC. Não é o canal público do site.",
    version="1.0.0",
)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=config.MAX_MESSAGE_CHARS)
    conversation_id: Optional[str] = None
    history: List[ChatMessage] = Field(default_factory=list)
    operator_mode: bool = False
    didatico: bool = False


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


def _authorized(request: Request) -> bool:
    token = request.headers.get("x-severino-token", "")
    return bool(token) and hmac.compare_digest(token, PC_TOKEN)


def _require(request: Request) -> None:
    if not _authorized(request):
        raise HTTPException(status_code=403, detail="Token local ausente ou inválido.")


def _integration_from_text(text: str) -> Optional[str]:
    lowered = text.lower()
    if any(word in lowered for word in ("gmail", "e-mail", "email", "mensagem para")):
        return "gmail"
    if any(word in lowered for word in ("agenda", "calendário", "calendario", "evento")):
        return "agenda"
    if any(word in lowered for word in ("whatsapp", "whats", "zap", "mensagem no")):
        return "whatsapp"
    return None


@app.on_event("startup")
def startup() -> None:
    memory.init()
    LOGGER.info("Modo operador pronto. Dados em %s", config.DATA_DIR)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "severino-pc",
        "model": config.OLLAMA_MODEL,
        "data_dir": str(config.DATA_DIR),
        "tool_count": len(tools.TOOL_SCHEMAS),
        "didactic_mode": True,
        "briefing": True,
    }


@app.get("/", response_class=HTMLResponse)
def panel() -> HTMLResponse:
    template = STATIC_DIR / "pc.html"
    if not template.is_file():
        return HTMLResponse("<!doctype html><title>Severino PC</title><h1>Painel ausente</h1>")
    return HTMLResponse(template.read_text(encoding="utf-8").replace("__TOKEN__", PC_TOKEN))


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="pc-static")


@app.get("/api/capabilities")
def capabilities(request: Request) -> Dict[str, Any]:
    _require(request)
    return {
        "tools": [item["function"]["name"] for item in tools.TOOL_SCHEMAS],
        "mcp": tools.mcp_manifest(),
        "allowed_dirs": [str(path) for path in config.ALLOWED_DIRS],
        "status": tools.IMPLEMENTATIONS["capacidades_pc"]({}),
    }


@app.get("/api/briefing")
def morning_briefing(request: Request) -> Dict[str, Any]:
    """Resumo local: memória, confirmações pendentes e estado do PC.

    Nenhuma ação é executada e nenhum dado é enviado para fora da máquina.
    """
    _require(request)
    return briefing.build()


@app.post("/api/chat")
def chat(payload: ChatRequest, request: Request) -> Dict[str, Any]:
    _require(request)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="message não pode ser vazio")

    text = message.lower()
    operator_mode = payload.operator_mode
    if config.OPERATOR_PHRASE in text or "modo operador" in text:
        operator_mode = True
    if "sair do modo operador" in text or "desligar modo operador" in text:
        operator_mode = False

    try:
        didatico = bool(payload.didatico or prompt.is_didactic(message))
        reply, actions = ollama.run(
            message=message,
            history=[item.model_dump() for item in payload.history],
            operator_mode=operator_mode,
            didactic=didatico,
        )
    except ollama.OllamaUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"Cara, o cérebro não respondeu: {exc}") from None

    # O modelo de 3B às vezes descreve a ação sem chamar a ferramenta. Nesses
    # casos, consultamos o adaptador diretamente para nunca fingir que enviou.
    if not any(item["ferramenta"] == "integracao" for item in actions):
        service = _integration_from_text(text)
        if service:
            result = integrations.execute(service, "status", {})
            reply = result["mensagem"]
            actions.append({
                "ferramenta": "integracao",
                "argumentos": {"servico": service, "acao": "status"},
                "resultado": result,
            })

    return {
        "reply": reply,
        "actions": actions,
        "operator_mode": operator_mode,
        "didatico": didatico,
        "model": config.OLLAMA_MODEL,
        "conversation_id": payload.conversation_id or str(uuid.uuid4()),
    }


@app.get("/api/pending")
def pending(request: Request) -> Dict[str, Any]:
    _require(request)
    return {"pending": memory.list_pending()}


@app.post("/api/confirm/{pending_id}")
def confirm(pending_id: str, request: Request) -> Dict[str, Any]:
    _require(request)
    action = memory.get_pending(pending_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Ação pendente não encontrada ou já usada.")

    args = dict(action["arguments"])
    # A autorização vem deste endpoint (clique do usuário), nunca do modelo.
    result = tools.dispatch(action["tool"], args, operator_mode=True, user_confirmed=True)
    memory.drop_pending(pending_id)

    detail = result.get("mensagem") or result.get("erro") or ("feito" if result.get("ok") else "não feito")
    return {
        "ok": bool(result.get("ok")),
        "resultado": result,
        "reply": f"Feito, chefia. {detail}" if result.get("ok") else f"Não deu, chefia. {detail}",
    }


@app.get("/api/memory")
def read_memory(request: Request) -> Dict[str, Any]:
    _require(request)
    return {
        "fatos": memory.recall(),
        "tarefas": memory.list_tasks(),
        "lembretes": memory.list_reminders(),
        "notas": memory.list_notes()[:20],
    }


@app.post("/api/speak")
def speak(payload: SpeakRequest, request: Request) -> Response:
    _require(request)
    try:
        response = httpx.post(
            f"{config.VOICE_URL}/speak", json={"text": payload.text.strip()},
            timeout=config.VOICE_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail=f"Voz indisponível: {exc}") from None
    if response.status_code != 200:
        raise HTTPException(status_code=response.status_code, detail=response.text[:300])
    return Response(content=response.content, media_type="audio/wav")
