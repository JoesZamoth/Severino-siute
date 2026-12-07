"""Ponto único de entrada da estação de trabalho Thrive Business.

Os serviços continuam isolados, mas passam a ser iniciados **em cascata**, apenas
quando uma rota que depende deles é chamada. Serviços já saudáveis são apenas
adotados (nunca encerrados). Os iniciados por este processo são desligados após
um período sem uso.

Uso:
    py -3 -m uvicorn cascade.main:app --host 0.0.0.0 --port 8080  # LAN; PC continua 127.0.0.1:8003

Rotas principais:
    /                 site institucional (dist)
    /support          atendimento público (S.E.V.E.R.I.N.O.)
    /widget/*         assets do widget
    /api/severino/*   API do assistente
    /voice/*          microserviço de voz
    /ollama/*         Ollama
    /cascade/status   estado dos serviços
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

# ROOT agora é C:\empresa\03-SERVICOS: os serviços são irmãos, o site está um
# nível acima (C:\empresa\00-site-oficial).
SERVICES_ROOT = Path(__file__).resolve().parent.parent  # severino-suite
ROOT = SERVICES_ROOT.parent  # 03-SERVICOS (contains severino site)
EMPRESA = ROOT.parent
SERVICE_DIR = Path(__file__).resolve().parent
LOG_DIR = SERVICE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

SITE_DIST = EMPRESA / "00-site-oficial" / "dist"
# Demo local do Criador de Fábulas: build Vite servido na mesma origem do site.
# Os assets são absolutos (/assets/...) e o app usa BrowserRouter com rotas
# próprias, então elas precisam ser declaradas antes do catch-all do site.
STUDIO_ROOT = EMPRESA / "01-APLICATIVOS" / "02-criador-de-fabulas"
# O app Vite migrou de STUDIO_ROOT/04-criador-de-fabulas para a raiz de
# STUDIO_ROOT. Resolver a cada requisição evita 404 se a pasta for movida sem
# reiniciar o cascade; a ordem prioriza a localização canônica atual.
STUDIO_DIST_CANDIDATES = (
    STUDIO_ROOT / "dist",
    STUDIO_ROOT / "04-criador-de-fabulas" / "dist",
    EMPRESA / "01-APLICATIVOS" / "04-criador-de-fabulas" / "dist",
)


def studio_dist() -> Path:
    """Retorna o build Vite disponível do Criador de Fábulas."""
    for candidate in STUDIO_DIST_CANDIDATES:
        if (candidate / "index.html").is_file():
            return candidate
    return STUDIO_DIST_CANDIDATES[0]
STUDIO_ROUTES = (
    "/estudio",
    "/missoes",
    "/estrutura",
    "/biblia",
    "/personagens",
    "/conta",
    "/acervo",
)
STATIC_DIR = SERVICE_DIR / "static"
OPENCODE_DB = os.getenv(
    "OPENCODE_DB", str(Path(os.environ.get("TEMP", SERVICE_DIR)) / "opencode" / "opencode-local.db")
)

IDLE_SECONDS = int(os.getenv("CASCADE_IDLE_SECONDS", "900"))
CHECK_SECONDS = int(os.getenv("CASCADE_CHECK_SECONDS", "30"))

# Token local do modo operador: existe só na memória deste processo e é
# repassado por variável de ambiente ao serviço PC e à wake word.
PC_TOKEN = secrets.token_urlsafe(32)

# Perfil plantão: serviços residentes, nunca desligados por ociosidade.
ALWAYS_ON = {
    item.strip()
    for item in os.getenv("CASCADE_ALWAYS_ON_SERVICES", "ollama,assistant,voice,pc,wake,hotkey").split(",")
    if item.strip()
} if os.getenv("CASCADE_ALWAYS_ON", "0").strip().lower() in {"1", "true", "yes", "on"} else set()

LOGGER = logging.getLogger("cascade")
logging.basicConfig(
    level=os.getenv("CASCADE_LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

# ---------------------------------------------------------------------------
# Definição dos serviços
# ---------------------------------------------------------------------------

SERVICES: Dict[str, Dict[str, Any]] = {
    "site": {
        "kind": "static",
        "port": None,
        "health": None,
        "needs": [],
    },
    "ollama": {
        "kind": "process",
        "port": 11434,
        "health": "/api/tags",
        "needs": [],
        "cwd": ROOT,
        "cmd": ["ollama", "serve"],
        "env": {},
        "timeout": 90,
    },
    "assistant": {
        "kind": "process",
        "port": 8002,
        "health": "/health",
        "needs": ["ollama"],
        "cwd": ROOT / "severino",
        "cmd": [sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", "8002"],
        "env": {"PYTHONIOENCODING": "utf-8"},
        "timeout": 60,
    },
    "voice": {
        "kind": "process",
        "port": 8001,
        "health": "/health",
        "needs": [],
        "cwd": SERVICES_ROOT / "voice",
        "cmd": [sys.executable, "-m", "uvicorn", "main:app",
                "--host", "127.0.0.1", "--port", "8001"],
        "env": {"PYTHONIOENCODING": "utf-8", "COQUI_TOS_AGREED": "1", "SEVERINO_FP16": "0"},
        # O XTTS carrega ~1,9 GB na GPU na primeira inicialização.
        "timeout": 240,
    },
    "wake": {
        "kind": "process",
        "port": None,
        "health": None,
        "needs": ["assistant", "voice"],
        "cwd": SERVICES_ROOT / "voice",
        "cmd": [sys.executable, "-m", "wake_word.cli"],
        "env": {
            "PYTHONIOENCODING": "utf-8", "COQUI_TOS_AGREED": "1", "SEVERINO_FP16": "0",
            # Falso disparo contínuo: palmas só com opt-in explícito.
            "SEVERINO_CLAP_ENABLED": os.getenv("SEVERINO_CLAP_ENABLED", "false"),
            "SEVERINO_SCENE_APPS": os.getenv("SEVERINO_SCENE_APPS", ""),
            # Wake -> HUD nativa: tela inicial limpa via /api/comando.
            "SEVERINO_MOBILE_URL": os.getenv(
                "SEVERINO_MOBILE_URL", "https://127.0.0.1:8765"),
            "SEVERINO_MOBILE_TOKEN": os.getenv("SEVERINO_MOBILE_TOKEN", ""),
            "SEVERINO_HUD_TIMEOUT": os.getenv("SEVERINO_HUD_TIMEOUT", "2"),
        },
        "ready_delay": 3,
    },
    "pc": {
        "kind": "process",
        "port": 8003,
        "health": "/health",
        "needs": [],
        "cwd": SERVICES_ROOT / "pc-assistant",
        "cmd": [sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", "8003"],
        "env": {"PYTHONIOENCODING": "utf-8", "SEVERINO_PC_TOKEN": PC_TOKEN},
        "timeout": 60,
    },
    "hotkey": {
        "kind": "process",
        "port": None,
        "health": None,
        "needs": [],
        "cwd": SERVICES_ROOT / "pc-assistant",
        "cmd": [sys.executable, "hotkey.py"],
        # O atalho de cena precisa do mesmo token local da estação PC e do
        # endereço da voz. A lista SEVERINO_SCENE_APPS vem do ambiente e não é
        # gravada em arquivo nem exposta em rota.
        "env": {
            "PYTHONIOENCODING": "utf-8",
            "SEVERINO_PC_TOKEN": PC_TOKEN,
            "SEVERINO_PC_URL": "http://127.0.0.1:8003",
            "SEVERINO_VOICE_URL": os.getenv(
                "SEVERINO_VOICE_URL", "http://127.0.0.1:8001"
            ),
            # Sem configuração, a cena só saúda: nada é aberto automaticamente.
            "SEVERINO_SCENE_APPS": os.getenv("SEVERINO_SCENE_APPS", ""),
            "SEVERINO_CLAP_ENABLED": os.getenv("SEVERINO_CLAP_ENABLED", "false"),
            "SEVERINO_SCENE_COOLDOWN": os.getenv("SEVERINO_SCENE_COOLDOWN", "30"),
        },
        "ready_delay": 2,
    },
}

STATE: Dict[str, Dict[str, Any]] = {
    name: {
        "process": None,
        "owned": False,
        "adopted": False,
        "last_used": 0.0,
        # Criado sob demanda dentro do loop ativo do Uvicorn (Python 3.9 fixa o
        # loop no construtor de asyncio.Lock).
        "lock": None,
    }
    for name in SERVICES
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _base_url(name: str) -> str:
    return f"http://127.0.0.1:{SERVICES[name]['port']}"


async def healthy(name: str) -> bool:
    """Verifica se o serviço já responde, sem iniciá-lo."""
    definition = SERVICES[name]
    if definition["kind"] == "static":
        return (SITE_DIST / "index.html").is_file()

    path = definition["health"]
    if path is None:
        process = STATE[name]["process"]
        return process is not None and process.poll() is None

    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(f"{_base_url(name)}{path}")
            return response.status_code < 500
    except Exception:
        return False


async def _wait_healthy(name: str, timeout: int) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if await healthy(name):
            return True
        await asyncio.sleep(0.75)
    return False


def _start_process(name: str) -> subprocess.Popen:
    definition = SERVICES[name]
    env = os.environ.copy()
    env.update(definition.get("env", {}))
    if name == "wake":
        env["SEVERINO_PC_TOKEN"] = PC_TOKEN
        env["SEVERINO_PC_URL"] = "http://127.0.0.1:8003"
    log_path = LOG_DIR / f"{name}.log"
    log_file = log_path.open("ab", buffering=0)

    creation_flags = 0
    if os.name == "nt":
        creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    LOGGER.info("Iniciando %s: %s", name, " ".join(definition["cmd"]))
    return subprocess.Popen(
        definition["cmd"],
        cwd=str(definition["cwd"]),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=creation_flags,
    )


async def ensure(name: str, touch: bool = True) -> None:
    """Garante que o serviço esteja disponível, iniciando a cadeia se preciso."""
    state = STATE[name]
    if state["lock"] is None:
        state["lock"] = asyncio.Lock()

    if await healthy(name):
        state["adopted"] = not state["owned"]
        if touch:
            state["last_used"] = time.monotonic()
        return

    async with state["lock"]:
        if await healthy(name):
            state["adopted"] = not state["owned"]
            if touch:
                state["last_used"] = time.monotonic()
            return

        for dependency in SERVICES[name]["needs"]:
            await ensure(dependency, touch=False)

        process = _start_process(name)
        state.update({
            "process": process,
            "owned": True,
            "adopted": False,
            "last_used": time.monotonic(),
        })

        if SERVICES[name]["health"] is None:
            await asyncio.sleep(float(SERVICES[name].get("ready_delay", 2)))
            ready = process.poll() is None
            timeout = float(SERVICES[name].get("ready_delay", 2))
        else:
            timeout = int(SERVICES[name].get("timeout", 60))
            ready = await _wait_healthy(name, timeout)

        if not ready:
            await stop(name)
            raise HTTPException(
                status_code=503,
                detail=f"Serviço {name} não ficou saudável em {timeout}s. Veja cascade/logs/{name}.log",
            )
        LOGGER.info("Serviço %s pronto.", name)


async def stop(name: str) -> bool:
    """Encerra apenas serviços iniciados por este processo."""
    state = STATE[name]
    process = state["process"]
    if not state["owned"] or process is None:
        return False

    if process.poll() is None:
        LOGGER.info("Encerrando serviço %s (pid %s).", name, process.pid)
        process.terminate()
        try:
            await asyncio.to_thread(process.wait, 5)
        except subprocess.TimeoutExpired:
            process.kill()
            await asyncio.to_thread(process.wait, 5)

    state.update({"process": None, "owned": False, "adopted": False, "last_used": 0.0})
    return True


async def _idle_watcher() -> None:
    while True:
        await asyncio.sleep(CHECK_SECONDS)
        now = time.monotonic()
        for name, state in STATE.items():
            if name in ALWAYS_ON or not state["owned"] or not state["last_used"]:
                continue
            if now - state["last_used"] >= IDLE_SECONDS:
                LOGGER.info("Serviço %s ocioso há %ss; encerrando.", name, IDLE_SECONDS)
                await stop(name)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if ALWAYS_ON:
        LOGGER.info("Plantão always-on: %s", ", ".join(sorted(ALWAYS_ON)))
        for name in sorted(ALWAYS_ON):
            try:
                await ensure(name)
            except Exception as exc:
                LOGGER.warning("Não foi possível acordar %s no plantão: %s", name, exc)
    task = asyncio.create_task(_idle_watcher())
    try:
        yield
    finally:
        task.cancel()
        for name in list(STATE):
            await stop(name)


app = FastAPI(title="Thrive Business — Cascade", version="1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok", "service": "cascade"}


FILTERED_HEADERS = {
    "connection", "content-encoding", "content-length", "keep-alive",
    "proxy-authenticate", "proxy-authorization", "transfer-encoding", "upgrade",
}


async def proxy(name: str, path: str, request: Request) -> Response:
    """Repassa a chamada ao serviço, iniciando-o antes se necessário."""
    await ensure(name)

    url = f"{_base_url(name)}{path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"

    headers = {
        key: value for key, value in request.headers.items()
        if key.lower() not in FILTERED_HEADERS
    }
    body = await request.body()

    async with httpx.AsyncClient(timeout=300.0) as client:
        response = await client.request(request.method, url, content=body, headers=headers)

    response_headers = {
        key: value for key, value in response.headers.items()
        if key.lower() not in FILTERED_HEADERS
    }
    return Response(content=response.content, status_code=response.status_code,
                    headers=response_headers)


# ---------------------------------------------------------------------------
# Controle
# ---------------------------------------------------------------------------

@app.get("/cascade/status")
async def status() -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    now = time.monotonic()
    for name, definition in SERVICES.items():
        state = STATE[name]
        is_healthy = await healthy(name)
        result[name] = {
            "healthy": is_healthy,
            "mode": "own" if state["owned"] else ("adopted" if state["adopted"] else "idle"),
            "pid": state["process"].pid if state["process"] is not None else None,
            "idle_seconds": round(now - state["last_used"], 1) if state["last_used"] else None,
            "port": definition["port"],
        }
    return {"services": result, "idle_timeout": IDLE_SECONDS}


@app.post("/cascade/start/{name}")
async def start_service(name: str) -> Dict[str, Any]:
    if name not in SERVICES or name == "site":
        raise HTTPException(status_code=404, detail="Serviço desconhecido")
    await ensure(name)
    return await status()


@app.post("/cascade/stop/{name}")
async def stop_service(name: str) -> Dict[str, Any]:
    if name not in SERVICES or name == "site":
        raise HTTPException(status_code=404, detail="Serviço desconhecido")
    stopped = await stop(name)
    if not stopped and not STATE[name]["owned"]:
        return {"stopped": False, "reason": "serviço não era gerenciado pela cascata"}
    return {"stopped": stopped}


@app.post("/cascade/opencode")
async def launch_opencode() -> Dict[str, Any]:
    """Abre o OpenCode local com o modelo definido, sem tocar na config global."""
    Path(OPENCODE_DB).parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["OPENCODE_DB"] = OPENCODE_DB
    command = ["ollama", "launch", "opencode", "--model", "qwen2.5:3b", "--yes"]
    try:
        process = subprocess.Popen(
            command,
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=(LOG_DIR / "opencode.log").open("ab", buffering=0),
            stderr=subprocess.STDOUT,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha ao abrir OpenCode: {exc}") from exc
    return {"launched": True, "pid": process.pid, "db": OPENCODE_DB}


@app.post("/cascade/wake/start")
async def wake_start() -> Dict[str, Any]:
    """Inicia a escuta wake word (assistente + voz sob demanda, se preciso)."""
    await ensure("wake")
    return await status()


@app.get("/cascade/vram")
async def vram() -> Dict[str, Any]:
    """Mede a folga real de VRAM antes de fixar o perfil plantão."""
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        row = (result.stdout or "").strip().splitlines()[0]
        name, used, total = [part.strip() for part in row.split(",")[:3]]
        used_mib, total_mib = int(used.split()[0]), int(total.split()[0])
        free_mib = total_mib - used_mib
        return {
            "gpu": name,
            "used_mib": used_mib,
            "total_mib": total_mib,
            "free_mib": free_mib,
            "headroom_ok": free_mib >= 384,
            "always_on": bool(ALWAYS_ON),
        }
    except Exception as exc:
        return {"disponivel": False, "erro": str(exc), "always_on": bool(ALWAYS_ON)}


# ---------------------------------------------------------------------------
# Assets do console único
# ---------------------------------------------------------------------------

@app.get("/console/config")
async def console_config() -> Dict[str, Any]:
    """Textos do drawer, editáveis sem rebuild do site nem do console."""
    path = SERVICE_DIR / "console_config.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="console_config.json não encontrado")
    import json

    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/console/{path:path}")
async def console_asset(path: str) -> Response:
    candidate = (STATIC_DIR / path).resolve()
    if candidate.is_relative_to(STATIC_DIR) and candidate.is_file():
        return FileResponse(candidate)
    raise HTTPException(status_code=404, detail="Asset do console não encontrado")


# ---------------------------------------------------------------------------
# Proxies
# ---------------------------------------------------------------------------

ASSISTANT_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


@app.api_route("/support", methods=ASSISTANT_METHODS)
async def support_root(request: Request) -> Response:
    return await proxy("assistant", "/support", request)


@app.api_route("/support/{path:path}", methods=ASSISTANT_METHODS)
async def support_path(path: str, request: Request) -> Response:
    return await proxy("assistant", f"/support/{path}", request)


@app.api_route("/widget/{path:path}", methods=ASSISTANT_METHODS)
async def widget(path: str, request: Request) -> Response:
    return await proxy("assistant", f"/widget/{path}", request)


@app.api_route("/api/{path:path}", methods=ASSISTANT_METHODS)
async def api(path: str, request: Request) -> Response:
    # O canal público nunca pode alcançar ferramentas de PC.
    first = path.split("/", 1)[0].lower()
    if first in {"personal", "pc", "operador", "wake"}:
        raise HTTPException(status_code=404, detail="Canal indisponível neste endpoint")
    return await proxy("assistant", f"/api/{path}", request)


@app.api_route("/voice/{path:path}", methods=ASSISTANT_METHODS)
async def voice(path: str, request: Request) -> Response:
    return await proxy("voice", f"/{path}", request)


@app.api_route("/ollama/{path:path}", methods=ASSISTANT_METHODS)
async def ollama(path: str, request: Request) -> Response:
    return await proxy("ollama", f"/{path}", request)


# ---------------------------------------------------------------------------
# Estação PC (canal exclusivo, fora do site público)
# ---------------------------------------------------------------------------

@app.get("/pc")
@app.get("/pc/{path:path}")
async def pc_panel(request: Request, path: str = "") -> Response:
    """Abre o painel do operador apenas neste PC.

    A estação em :8003 lê arquivos, clica na tela e executa comandos: nunca deve
    ser alcançada por outro dispositivo da rede. O redirecionamento para
    127.0.0.1 também quebraria no celular (laço dele mesmo).
    """
    client_ip = request.client.host if request.client else ""
    if client_ip not in {"127.0.0.1", "::1"}:
        host = request.headers.get("host", "127.0.0.1:8080")
        return HTMLResponse(
            "<!doctype html><meta charset='utf-8'><title>Severino PC</title>"
            "<body style='font:16px Segoe UI;padding:2rem;background:#1d1f1c;color:#f4f2ec'>"
            "<h1>Estação PC indisponível na rede</h1>"
            "<p>A estação de operador — arquivos, tela e comandos — existe apenas "
            "neste computador.</p>"
            f"<p>No celular, use o site em <a href='http://{host}/'>http://{host}/</a>.</p>"
            "</body>",
            status_code=403,
        )
    await ensure("pc")
    return RedirectResponse("http://127.0.0.1:8003/")


# ---------------------------------------------------------------------------
# Demo do Criador de Fábulas (SPA isolada na mesma origem)
# ---------------------------------------------------------------------------

@app.get("/criador-de-fabulas")
async def studio_entry() -> Response:
    """Entrada pública da demo. A rota canônica do app é /estudio."""
    return RedirectResponse("/estudio", status_code=307)


@app.get("/estudio")
@app.get("/missoes")
@app.get("/estrutura")
@app.get("/biblia")
@app.get("/personagens")
@app.get("/conta")
@app.get("/acervo")
async def studio_spa() -> Response:
    index = studio_dist() / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="Build do Criador de Fábulas não encontrado")
    return FileResponse(index)


@app.get("/conteudo/{filename:path}")
async def studio_conteudo(filename: str) -> Response:
    """Arquivos do acervo publicados junto com o build do estúdio."""
    root = (studio_dist() / "conteudo").resolve()
    arquivo = (root / filename).resolve()
    if arquivo.is_relative_to(root) and arquivo.is_file():
        return FileResponse(arquivo)
    raise HTTPException(status_code=404, detail="Arquivo do acervo não encontrado")


@app.get("/assets/{filename:path}")
async def studio_assets(filename: str) -> Response:
    """Assets absolutos: prioriza o site e usa o estúdio como fallback."""
    site_asset = (SITE_DIST / "assets" / filename).resolve()
    mídia = "application/javascript" if filename.lower().endswith((".js", ".mjs")) else None
    if site_asset.is_relative_to(SITE_DIST) and site_asset.is_file():
        return FileResponse(site_asset, media_type=mídia)
    studio_root = studio_dist().resolve()
    studio_asset = (studio_root / "assets" / filename).resolve()
    if studio_asset.is_relative_to(studio_root) and studio_asset.is_file():
        return FileResponse(studio_asset, media_type=mídia)
    raise HTTPException(status_code=404, detail="Asset não encontrado")


# ---------------------------------------------------------------------------
# Site estático (SPA)
# ---------------------------------------------------------------------------

@app.get("/")
async def site_root() -> Response:
    return await _serve_site("")


@app.get("/{path:path}")
async def site(path: str) -> Response:
    return await _serve_site(path)


async def _serve_site(path: str) -> Response:
    if not SITE_DIST.is_dir():
        raise HTTPException(status_code=404, detail="Build do site não encontrado em 00-site-oficial/dist")

    # O widget usa endpoints relativos; ao abrir qualquer página do site já
    # deixamos o assistente pronto, sem manter os demais processos acordados.
    await ensure("assistant")

    candidate = (SITE_DIST / path).resolve()
    if candidate.is_relative_to(SITE_DIST) and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(SITE_DIST / "index.html")
