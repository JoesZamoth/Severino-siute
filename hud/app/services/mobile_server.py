"""Mobile Companion: servidor local leve para o PWA Android.

FastAPI + uvicorn rodam em thread própria, somente dentro desta instalação.
Nenhuma rota, tabela ou schema do ERP é usado. Comandos vindos do celular são
entregues à thread da interface por um callback (normalmente um Signal) e a
resposta volta por um Event, sem chamadas diretas a widgets fora da UI thread.
"""

import asyncio
import io
import ipaddress
import os
import secrets
import socket
import sys
import threading
from pathlib import Path

from ..config import ROOT
from ..isolation import APP_ID, APP_NAME, is_local_path
from . import mobile_tls

try:
    import psutil
except Exception:
    psutil = None


WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MOBILE_DIR = WEB_DIR / "mobile"
GLOBE_FILE = WEB_DIR / "holo_globe.html"
MOBILE_FILE = WEB_DIR / "mobile_hud.html"
FONTS_DIR = ROOT / "assets"

_VIRTUAL_HINTS = (
    "virtualbox", "vmware", "hyper-v", "vethernet", "wsl", "loopback",
    "tunnel adapter", "tap-windows", "docker", "virtual network",
)


def json_safe(value):
    """Remove bytes (capa do Spotify etc.) antes de serializar o snapshot."""
    if isinstance(value, bytes):
        return ""
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return value


class CommandRequest:
    """Ponte thread-safe entre o endpoint e a thread da interface."""

    def __init__(self, text, speak=False):
        self.text = str(text or "")[:500]
        self.speak = bool(speak)
        self.event = threading.Event()
        self.result = None


def token_required():
    return bool(os.environ.get("SEVERINO_MOBILE_TOKEN", "").strip())


def _token_ok(supplied):
    expected = os.environ.get("SEVERINO_MOBILE_TOKEN", "").strip()
    if not expected:
        return True
    return secrets.compare_digest(str(supplied or ""), expected)


def local_ip():
    """Melhor IPv4 LAN/local, sem tráfego externo e sem interfaces virtuais."""
    if psutil is not None:
        candidates = []
        try:
            interfaces = psutil.net_if_addrs()
        except Exception:
            interfaces = {}
        for name, addresses in interfaces.items():
            lower = str(name).lower()
            if any(hint in lower for hint in _VIRTUAL_HINTS):
                continue
            for addr in addresses:
                if getattr(addr, "family", None) != socket.AF_INET:
                    continue
                try:
                    parsed = ipaddress.ip_address(addr.address)
                except ValueError:
                    continue
                if parsed.is_loopback or parsed.is_link_local:
                    continue
                if not parsed.is_private:
                    continue
                score = 0 if str(parsed).startswith("192.168.") else 1
                if str(parsed).startswith("10."):
                    score = 0
                candidates.append((score, str(parsed)))
        if candidates:
            return sorted(candidates, key=lambda item: item[0])[0][1]

    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))  # DOC/TEST-NET-1: não envia pacotes.
        address = probe.getsockname()[0]
        if address and not address.startswith("127."):
            return address
    except OSError:
        pass
    finally:
        probe.close()
    return "127.0.0.1"


def bind_host(config=None):
    host = str(config.get("mobile.host", "0.0.0.0")) if config else "0.0.0.0"
    host = host.strip() or "0.0.0.0"
    if host.lower() in ("auto", "lan"):
        return local_ip()
    return host


def advertised_host(config=None, bound=None):
    bound = str(bound or bind_host(config))
    if bound not in ("0.0.0.0", "::", ""):
        return bound
    return local_ip()


def mobile_url(config=None, bound=None, include_token=True, secure=None):
    try:
        port = int(config.get("mobile.port", 8765)) if config else 8765
    except (TypeError, ValueError):
        port = 8765
    if secure is None:
        secure = bool(config.get("mobile.https", True)) if config else True
    scheme = "https" if secure else "http"
    url = "%s://%s:%d/" % (scheme, advertised_host(config, bound), port)
    token = os.environ.get("SEVERINO_MOBILE_TOKEN", "").strip()
    if token and include_token:
        url += "?token=" + token
    return url


def qr_png(url, box_size=5, border=2):
    """QR em PNG para o menu da HUD; retorna None se qrcode não estiver instalado."""
    try:
        import qrcode
    except Exception:
        return None
    try:
        code = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=box_size,
            border=border,
        )
        code.add_data(str(url))
        code.make(fit=True)
        image = code.make_image(fill_color="#060B16", back_color="#FFFFFF").convert("RGB")
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()
    except Exception:
        return None


class MobileServer:
    """Publica snapshots e recebe comandos sem conhecer widgets diretamente."""

    def __init__(self, config=None, snapshot_provider=None, command_handler=None):
        self.config = config
        self.snapshot_provider = snapshot_provider
        self.command_handler = command_handler
        self.command_timeout = 12.0
        self._state = {"app": APP_NAME, "id": APP_ID, "online": False}
        self._lock = threading.RLock()
        self._clients = set()
        self._loop = None
        self._thread = None
        self._server = None
        self._app = None
        self.secure = False
        self.tls_paths = None
        self.last_error = ""

    # ------------------------------------------------------------------
    def snapshot(self):
        data = {}
        if callable(self.snapshot_provider):
            try:
                data = self.snapshot_provider() or {}
            except Exception as exc:
                data = {"error": "snapshot indisponível: %s" % type(exc).__name__}
        if not isinstance(data, dict):
            data = {}
        result = dict(data)
        result.setdefault("app", APP_NAME)
        result.setdefault("id", APP_ID)
        result.setdefault("online", True)
        return json_safe(result)

    def publish(self, data):
        """Chamado pela UI: guarda o snapshot e avisa os WebSocket clients."""
        with self._lock:
            self._state = self.snapshot() if data is None else json_safe(dict(data))
            self._state.setdefault("app", APP_NAME)
            self._state.setdefault("id", APP_ID)
            self._state["online"] = True
            payload = dict(self._state)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._broadcast({"type": "snapshot", "data": payload}), loop)

            def consume(done):
                try:
                    done.result()
                except Exception:
                    pass

            future.add_done_callback(consume)
        except RuntimeError:
            pass

    async def _broadcast(self, message):
        for client in list(self._clients):
            try:
                await client.send_json(message)
            except Exception:
                self._clients.discard(client)

    def execute_command(self, text, speak=False):
        """Entrega o comando à thread da UI e espera a resposta."""
        request = CommandRequest(text, speak)
        if not request.text:
            return {"ok": False, "text": "Comando vazio.", "intent": "error"}
        if not callable(self.command_handler):
            return {"ok": False, "text": "Comandos não conectados à HUD.", "intent": "error"}
        try:
            self.command_handler(request.text, request.speak, request)
        except Exception as exc:
            return {"ok": False, "text": "Falha ao enviar comando.",
                    "intent": "error", "details": type(exc).__name__}
        if not request.event.wait(self.command_timeout):
            return {"ok": False, "text": "A HUD não respondeu a tempo.",
                    "intent": "timeout"}
        return request.result or {"ok": False, "text": "Sem resposta da HUD.",
                                  "intent": "error"}

    # ------------------------------------------------------------------
    def build_app(self):
        from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
        from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
        from fastapi.staticfiles import StaticFiles

        server = self

        def authorized(request: Request):
            supplied = (request.headers.get("x-severino-token")
                        or request.query_params.get("token", ""))
            if not _token_ok(supplied):
                raise HTTPException(status_code=401, detail="token local inválido")
            return True

        def commands_allowed():
            if self.config and not bool(self.config.get("mobile.allow_commands", True)):
                raise HTTPException(status_code=403, detail="comandos desativados")
            return True

        app = FastAPI(
            title="%s · Mobile Companion" % APP_NAME,
            docs_url=None,
            redoc_url=None,
            openapi_url=None,
        )
        app.state.server = self

        @app.get("/api/info")
        def info():
            bound = bind_host(self.config)
            try:
                port = int(self.config.get("mobile.port", 8765)) if self.config else 8765
            except (TypeError, ValueError):
                port = 8765
            return {
                "app": APP_NAME,
                "id": APP_ID,
                "host": bound,
                "port": port,
                "https": self.secure,
                "ca_url": "/ca.pem" if self.secure else "",
                "url": mobile_url(self.config, bound, include_token=False,
                                  secure=self.secure),
                "token_required": token_required(),
                "commands": bool(self.config.get("mobile.allow_commands", True)) if self.config else True,
            }

        @app.get("/api/status")
        def status(_=Depends(authorized)):
            return JSONResponse(server.snapshot(), headers={"Cache-Control": "no-store"})

        @app.get("/api/clima")
        def clima(_=Depends(authorized)):
            return server.snapshot().get("weather", {})

        @app.get("/api/mercado")
        def mercado(_=Depends(authorized)):
            return server.snapshot().get("market", {})

        @app.get("/api/noticias")
        def noticias(_=Depends(authorized)):
            data = server.snapshot()
            result = dict(data.get("news") or {})
            result["laws"] = data.get("laws", {})
            return result

        @app.get("/api/opencode")
        def opencode(_=Depends(authorized)):
            return server.snapshot().get("opencode", {})

        @app.get("/api/telemetria")
        def telemetria(_=Depends(authorized)):
            return server.snapshot().get("telemetry", {})

        @app.get("/api/globo")
        def globo(_=Depends(authorized)):
            data = server.snapshot()
            return {
                "target": data.get("target", {}),
                "nodes": data.get("nodes", []),
                "dossier": data.get("dossier", {}),
            }

        @app.get("/api/transito")
        def transito(_=Depends(authorized)):
            return server.snapshot().get("traffic", {})

        @app.get("/api/tarefas")
        def tarefas(_=Depends(authorized)):
            return {"tasks": server.snapshot().get("tasks", [])}

        @app.get("/api/midia")
        def midia(_=Depends(authorized)):
            return server.snapshot().get("spotify", {})

        @app.post("/api/tarefas")
        async def tarefa_acao(payload: dict, _=Depends(authorized)):
            commands_allowed()
            action = str(payload.get("action", "add")).lower()
            text = str(payload.get("text", "")).strip()
            task_id = str(payload.get("id", "")).strip()
            if action in ("toggle", "done", "concluir"):
                phrase = "conclui tarefa %s" % (text or task_id)
            else:
                if not text:
                    raise HTTPException(status_code=400, detail="texto vazio")
                phrase = "anota aí pra eu fazer %s" % text
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, server.execute_command, phrase, False)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})

        @app.post("/api/midia")
        async def midia_acao(payload: dict, _=Depends(authorized)):
            commands_allowed()
            action = str(payload.get("action", "pause")).lower()
            phrases = {
                "play": "toca a música", "pause": "pausa o som",
                "next": "próxima faixa", "previous": "faixa anterior",
            }
            phrase = phrases.get(action)
            if not phrase:
                raise HTTPException(status_code=400, detail="ação de mídia inválida")
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, server.execute_command, phrase, False)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})

        @app.get("/api/fala")
        def fala(texto: str = "", _=Depends(authorized)):
            """WAV da MESMA voz XTTS v2 da HUD — sem voz do navegador."""
            from .voice_assistant import shape_for_speech

            phrase = shape_for_speech(texto)[:600]
            if not phrase:
                raise HTTPException(status_code=400, detail="texto vazio")
            default_url = "http://127.0.0.1:8001"
            base = str((self.config.get("voice.tts_url", default_url)
                        if self.config else default_url) or default_url).rstrip("/")
            timeout = float((self.config.get("voice.tts_timeout", 60)
                             if self.config else 60) or 60)
            try:
                import requests
                answer = requests.post(base + "/speak", json={"text": phrase},
                                       timeout=timeout)
            except Exception:
                raise HTTPException(status_code=503, detail="voz indisponível")
            if answer.status_code != 200 or len(answer.content) <= 44:
                raise HTTPException(status_code=503, detail="voz indisponível")
            return Response(content=answer.content, media_type="audio/wav",
                            headers={"Cache-Control": "no-store"})

        @app.post("/api/comando")
        async def comando(payload: dict, _=Depends(authorized)):
            commands_allowed()
            text = str(payload.get("text") or payload.get("comando") or "").strip()
            if not text:
                raise HTTPException(status_code=400, detail="texto vazio")
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, server.execute_command, text, bool(payload.get("speak", False)))
            return JSONResponse(result, headers={"Cache-Control": "no-store"})

        @app.websocket("/ws")
        async def socket(websocket: WebSocket):
            supplied = (websocket.headers.get("x-severino-token")
                        or websocket.query_params.get("token", ""))
            if not _token_ok(supplied):
                await websocket.close(code=1008)
                return
            await websocket.accept()
            server._clients.add(websocket)
            try:
                await websocket.send_json({"type": "snapshot", "data": server.snapshot()})
                while True:
                    message = await websocket.receive_json()
                    if not isinstance(message, dict):
                        continue
                    kind = str(message.get("type", "")).lower()
                    if kind == "ping":
                        await websocket.send_json({"type": "pong"})
                    elif kind in ("command", "task_add", "task_toggle", "media") and commands_allowed():
                        text = str(message.get("text", "")).strip()
                        if kind == "task_add" and text:
                            text = "anota aí pra eu fazer %s" % text
                        elif kind == "task_toggle":
                            text = "conclui tarefa %s" % (text or str(message.get("id", "")))
                        elif kind == "media":
                            text = {
                                "play": "toca a música", "pause": "pausa o som",
                                "next": "próxima faixa", "previous": "faixa anterior",
                            }.get(str(message.get("action", "")).lower(), "")
                        if not text:
                            continue
                        loop = asyncio.get_event_loop()
                        result = await loop.run_in_executor(
                            None, server.execute_command, text,
                            bool(message.get("speak", False)))
                        await websocket.send_json({"type": "answer", "data": result})
            except WebSocketDisconnect:
                pass
            except Exception:
                pass
            finally:
                server._clients.discard(websocket)

        @app.get("/")
        @app.get("/index.html")
        def index():
            return FileResponse(str(MOBILE_FILE), media_type="text/html",
                                headers={"Cache-Control": "no-cache"})

        @app.get("/manifest.json")
        def manifest():
            return FileResponse(str(MOBILE_DIR / "manifest.json"),
                                media_type="application/manifest+json",
                                headers={"Cache-Control": "no-cache"})

        @app.get("/sw.js")
        def service_worker():
            return FileResponse(str(MOBILE_DIR / "sw.js"), media_type="text/javascript",
                                headers={"Cache-Control": "no-cache",
                                        "Service-Worker-Allowed": "/"})

        @app.get("/globo")
        def globe():
            try:
                source = GLOBE_FILE.read_text(encoding="utf-8")
            except OSError:
                return PlainTextResponse("Globo indisponível", status_code=404)
            source = source.replace('src="assets/', 'src="/web-assets/')
            return HTMLResponse(source, headers={"Cache-Control": "no-cache"})

        @app.get("/favicon.ico")
        def favicon():
            icon = MOBILE_DIR / "icon-192.png"
            if icon.exists():
                return FileResponse(str(icon), media_type="image/png")
            raise HTTPException(status_code=404, detail="sem ícone")

        @app.get("/ca.pem")
        def ca_certificate():
            cert = mobile_tls.paths()["ca_cert"]
            if not cert.exists() or not is_local_path(cert):
                raise HTTPException(status_code=404, detail="CA indisponível")
            return FileResponse(
                str(cert), media_type="application/x-pem-file",
                filename="severino-mobile-ca.pem",
                headers={"Cache-Control": "no-cache"})

        if is_local_path(MOBILE_DIR) and MOBILE_DIR.exists():
            app.mount("/mobile-assets", StaticFiles(directory=str(MOBILE_DIR)),
                      name="mobile-assets")
        assets_dir = WEB_DIR / "assets"
        if is_local_path(assets_dir) and assets_dir.exists():
            app.mount("/web-assets", StaticFiles(directory=str(assets_dir)),
                      name="web-assets")
        if is_local_path(FONTS_DIR) and FONTS_DIR.exists():
            app.mount("/assets", StaticFiles(directory=str(FONTS_DIR)), name="assets")

        return app

    # ------------------------------------------------------------------
    def start(self):
        if self.config and not bool(self.config.get("mobile.enabled", True)):
            self.last_error = "desativado em config.json"
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        try:
            import uvicorn
        except Exception as exc:
            self.last_error = "uvicorn indisponível (%s)" % type(exc).__name__
            return False

        host = bind_host(self.config)
        try:
            port = int(self.config.get("mobile.port", 8765)) if self.config else 8765
        except (TypeError, ValueError):
            port = 8765
        if not (1 <= port <= 65535):
            self.last_error = "porta inválida"
            return False

        self.secure = False
        self.tls_paths = None
        if bool(self.config.get("mobile.https", True)):
            try:
                self.tls_paths = mobile_tls.ensure(self.config)
                self.secure = True
            except Exception as exc:
                self.last_error = "TLS falhou (%s); HTTP ativo" % type(exc).__name__
        ssl_options = {}
        if self.secure:
            ssl_options = {
                "ssl_certfile": str(self.tls_paths["cert"]),
                "ssl_keyfile": str(self.tls_paths["key"]),
            }

        # pythonw.exe não tem console: sys.stdout/stderr são None e o
        # dictConfig do uvicorn quebra ao chamar .isatty(). Sem isso a HUD
        # sequer chega a abrir quando iniciada pelo autostart do Windows.
        if sys.stdout is None or sys.stderr is None:
            devnull = open(os.devnull, "w")
            if sys.stdout is None:
                sys.stdout = devnull
            if sys.stderr is None:
                sys.stderr = devnull
        self._app = self.build_app()
        configuration = uvicorn.Config(
            self._app, host=host, port=port, log_level="warning",
            access_log=False, loop="asyncio", lifespan="off",
            log_config=None, **ssl_options,
        )
        self._server = uvicorn.Server(configuration)
        self._thread = threading.Thread(
            target=self._run, name="severino-mobile", daemon=True)
        self._thread.start()
        return True

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception as exc:
            self.last_error = type(exc).__name__

    async def _serve(self):
        self._loop = asyncio.get_running_loop()
        await self._server.serve()

    def stop(self):
        if self._server is not None:
            self._server.should_exit = True
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)
        self._clients.clear()

    def describe(self):
        bound = bind_host(self.config)
        return [
            "MOBILE %s" % ("ON" if self._thread and self._thread.is_alive() else "OFF"),
            "URL %s" % mobile_url(self.config, bound, secure=self.secure),
            "PORTA %s" % (self.config.get("mobile.port", 8765) if self.config else 8765),
            "TLS %s" % ("ON" if self.secure else "OFF"),
            "CA %s" % mobile_tls.paths()["ca_cert"],
            "TOKEN %s" % ("ENV" if token_required() else "OFF"),
            "ERRO %s" % (self.last_error or "NENHUM"),
        ]


def build_app(config=None, snapshot_provider=None, command_handler=None):
    """Fábrica usada por testes e pelo servidor real."""
    return MobileServer(config, snapshot_provider, command_handler).build_app()


# Import local para evitar exigir starlette antes de start()/build_app().
def HTMLResponse(content, headers=None):
    from starlette.responses import HTMLResponse as _HTMLResponse
    return _HTMLResponse(content, headers=headers)
