"""Registro de ferramentas e despachante do modo operador."""

from __future__ import annotations

import logging
import os
import subprocess
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import apps, audit, config, guard, integrations, memory

LOGGER = logging.getLogger("severino.pc.tools")

# Manifesto estilo MCP derivado das ferramentas JÁ existentes: nenhuma rota ou
# tabela nova, apenas outra visão do mesmo registro usado pelo Tool Calling.
MCP_TRANSPORT = "in-process-adapter"
WRITE_TOOLS = {
    "abrir", "definir_volume", "automatizar_tela", "executar_comando", "integracao",
}


def mcp_manifest() -> List[Dict[str, Any]]:
    manifest: List[Dict[str, Any]] = []
    for item in TOOL_SCHEMAS:
        fn = item.get("function") or {}
        name = fn.get("name") or ""
        manifest.append({
            "name": name,
            "description": fn.get("description", ""),
            "inputSchema": fn.get("parameters", {}),
            "annotations": {
                "readOnlyHint": name not in WRITE_TOOLS,
                "destructiveHint": False,
                "requiresConfirmation": name in {"executar_comando", "integracao"},
            },
            "permission": {"channel": "pc-loopback", "operatorModeRequired": name in WRITE_TOOLS},
            "transport": MCP_TRANSPORT,
        })
    return manifest


try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

try:
    import win32api
    import win32clipboard
    import win32con
    import win32gui
except ImportError:  # pragma: no cover - ambientes não Windows
    win32api = win32clipboard = win32con = win32gui = None

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Mantido como atalhos rápidos; a lista completa vem do catálogo dinâmico e a
# denylist de ferramentas críticas é aplicada antes de qualquer correspondência.
APP_ALLOWLIST = {
    key: (value[0] if isinstance(value, tuple) else value)
    for key, value in apps.COMMON_ALIASES.items()
    if not apps.is_denied(key) and not apps.is_denied(value[0] if isinstance(value, tuple) else value)
}

VK_KEYS = {
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "home": 0x24, "end": 0x23, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "ctrl": 0x11, "alt": 0x12, "shift": 0x10,
    "win": 0x5B, "a": 0x41, "b": 0x42, "c": 0x43, "v": 0x56, "s": 0x53,
    "l": 0x4C, "r": 0x52, "f4": 0x73,
}


def _object(props: Dict[str, Any], required: Optional[List[str]] = None) -> Dict[str, Any]:
    schema: Dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return schema


STR = {"type": "string"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}
ACTION = {"type": "string", "enum": [
    "lembrar", "listar", "esquecer", "nota", "notas", "tarefa", "tarefas",
    "concluir", "lembrete", "lembretes",
]}

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "capacidades_pc",
        "description": "Lista o que o Severino pode fazer no PC e o status das integrações.",
        "parameters": _object({}),
    }},
    {"type": "function", "function": {
        "name": "status_pc",
        "description": "Estado atual do PC: CPU, memória, disco, uptime e GPU.",
        "parameters": _object({}),
    }},
    {"type": "function", "function": {
        "name": "listar_processos",
        "description": "Lista os processos que mais consomem memória.",
        "parameters": _object({"limite": INT}),
    }},
    {"type": "function", "function": {
        "name": "janelas_abertas",
        "description": "Lista os títulos das janelas visíveis no Windows.",
        "parameters": _object({}),
    }},
    {"type": "function", "function": {
        "name": "ler_clipboard",
        "description": "Lê o texto atual da área de transferência.",
        "parameters": _object({}),
    }},
    {"type": "function", "function": {
        "name": "listar_arquivos",
        "description": "Lista arquivos de uma pasta permitida. Somente leitura.",
        "parameters": _object({"caminho": STR}, ["caminho"]),
    }},
    {"type": "function", "function": {
        "name": "ler_arquivo",
        "description": "Lê um arquivo de texto de uma pasta permitida. Somente leitura.",
        "parameters": _object({"caminho": STR}, ["caminho"]),
    }},
    {"type": "function", "function": {
        "name": "memoria",
        "description": "Notas, tarefas, lembretes e fatos pessoais. Use acao=listar para ver o contexto.",
        "parameters": _object({
            "acao": ACTION,
            "texto": STR,
            "chave": STR,
            "id": INT,
            "quando": STR,
        }, ["acao"]),
    }},
    {"type": "function", "function": {
        "name": "abrir",
        "description": "Abre um aplicativo permitido, arquivo permitido ou URL http(s). Pede confirmação.",
        "parameters": _object({
            "tipo": {"type": "string", "enum": ["app", "arquivo", "url"]},
            "alvo": STR,
        }, ["tipo", "alvo"]),
    }},
    {"type": "function", "function": {
        "name": "open_app",
        "description": "Abre qualquer aplicativo instalado no Windows pelo nome falado (fuzzy match). Bloqueia ferramentas críticas do sistema. Pede confirmação.",
        "parameters": _object({"nome": STR}, ["nome"]),
    }},
    {"type": "function", "function": {
        "name": "definir_volume",
        "description": "Ajusta o volume do sistema (0 a 100). Pede confirmação.",
        "parameters": _object({"nivel": INT}, ["nivel"]),
    }},
    {"type": "function", "function": {
        "name": "automatizar_tela",
        "description": "Clica, digita ou pressiona teclas. Exige modo operador e confirmação.",
        "parameters": _object({
            "acao": {"type": "string", "enum": ["clicar", "digitar", "tecla"]},
            "x": INT, "y": INT, "texto": STR, "tecla": STR,
        }, ["acao"]),
    }},
    {"type": "function", "function": {
        "name": "executar_comando",
        "description": "Executa comando da allowlist no PowerShell. Exige modo operador e confirmação.",
        "parameters": _object({"comando": STR}, ["comando"]),
    }},
    {"type": "function", "function": {
        "name": "integracao",
        "description": (
            "Gmail, Agenda ou WhatsApp: consulta se está configurada no ambiente local. "
            "Não envia mensagens nem cria eventos nesta versão. Pede confirmação."
        ),
        "parameters": _object({
            "servico": {"type": "string", "enum": ["gmail", "agenda", "whatsapp"]},
            "acao": {"type": "string", "enum": ["status"]},
            "dados": {"type": "object"},
        }, ["servico", "acao"]),
    }},
]


# ---------------------------------------------------------------------------
# Implementações
# ---------------------------------------------------------------------------

def _gpu() -> str:
    try:
        output = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=8, creationflags=CREATE_NO_WINDOW,
        ).stdout.strip()
        return output or "nvidia-smi indisponível"
    except Exception:
        return "nvidia-smi indisponível"


def _status_pc() -> Dict[str, Any]:
    if psutil is None:
        return {"erro": "psutil não instalado"}
    memory_info = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path.home().anchor))
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.3),
        "ram_percent": memory_info.percent,
        "ram_livre_gb": round(memory_info.available / 1024 ** 3, 2),
        "disco_percent": disk.percent,
        "disco_livre_gb": round(disk.free / 1024 ** 3, 2),
        "ligado_desde": datetime.fromtimestamp(psutil.boot_time()).isoformat(timespec="seconds"),
        "gpu": _gpu(),
        "usuario": os.getenv("USERNAME", ""),
    }


def _processos(limite: int) -> Dict[str, Any]:
    if psutil is None:
        return {"erro": "psutil não instalado"}
    items = []
    for process in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = process.info
            items.append({
                "pid": info["pid"],
                "nome": info["name"],
                "memoria_mb": round(info["memory_info"].rss / 1024 ** 2, 1),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    items.sort(key=lambda item: item["memoria_mb"], reverse=True)
    return {"processos": items[: max(1, min(int(limite or 10), 25))]}


def _janelas() -> Dict[str, Any]:
    if win32gui is None:
        return {"erro": "pywin32 indisponível"}
    found: List[str] = []

    def collect(hwnd: int, _: Any) -> None:
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title.strip():
                found.append(title.strip())

    win32gui.EnumWindows(collect, None)
    return {"janelas": found[:40]}


def _clipboard() -> Dict[str, Any]:
    if win32clipboard is None:
        return {"erro": "pywin32 indisponível"}
    try:
        win32clipboard.OpenClipboard()
        data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
    except Exception:
        return {"texto": "", "aviso": "Área de transferência vazia ou ocupada."}
    finally:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass
    return {"texto": str(data)[:4000]}


def _listar_arquivos(caminho: str) -> Dict[str, Any]:
    target, error = guard.resolve_allowed(caminho)
    if error:
        return {"ok": False, "erro": error}
    try:
        if target.is_file():
            entries = [target]
        else:
            entries = sorted(target.iterdir(), key=lambda p: p.name.lower())[:100]
        return {
            "ok": True,
            "caminho": str(target),
            "itens": [
                {"nome": item.name, "tipo": "pasta" if item.is_dir() else "arquivo",
                 "bytes": item.stat().st_size if item.is_file() else None}
                for item in entries
            ],
        }
    except OSError as exc:
        return {"ok": False, "erro": str(exc)}


def _ler_arquivo(caminho: str) -> Dict[str, Any]:
    target, error = guard.resolve_allowed(caminho)
    if error:
        return {"ok": False, "erro": error}
    if target.stat().st_size > 200_000:
        return {"ok": False, "erro": "Arquivo grande demais para leitura direta (limite 200 KB)."}
    try:
        return {"ok": True, "caminho": str(target), "conteudo": target.read_text(encoding="utf-8", errors="replace")[:100_000]}
    except OSError as exc:
        return {"ok": False, "erro": str(exc)}


def _memoria(args: Dict[str, Any]) -> Dict[str, Any]:
    action = str(args.get("acao", "")).strip().lower()
    text = str(args.get("texto", "")).strip()
    key = str(args.get("chave", "")).strip()

    if action == "lembrar":
        return memory.remember(key or "nota", text) if text else {"ok": False, "erro": "Falta o texto."}
    if action == "listar":
        return {"ok": True, "fatos": memory.recall(), "tarefas": memory.list_tasks(),
                "lembretes": memory.list_reminders(), "notas": memory.list_notes()[:10]}
    if action == "esquecer":
        return memory.forget(key) if key else {"ok": False, "erro": "Falta a chave."}
    if action == "nota":
        return memory.add_note(text) if text else {"ok": False, "erro": "Falta o texto."}
    if action in {"notas", "lembretes"}:
        return {"ok": True, "itens": memory.list_notes() if action == "notas" else memory.list_reminders()}
    if action == "tarefa":
        return memory.add_task(text) if text else {"ok": False, "erro": "Falta o texto."}
    if action == "tarefas":
        return {"ok": True, "tarefas": memory.list_tasks()}
    if action == "concluir":
        return memory.complete_task(int(args.get("id") or 0))
    if action == "lembrete":
        return memory.add_reminder(text, str(args.get("quando", ""))) if text else {"ok": False, "erro": "Falta o texto."}
    return {"ok": False, "erro": "Ação de memória desconhecida."}


def _abrir(args: Dict[str, Any]) -> Dict[str, Any]:
    kind = str(args.get("tipo", "")).strip().lower()
    target = str(args.get("alvo", "")).strip()

    if kind == "app":
        entry, error = apps.resolve(target)
        if error or entry is None:
            return {"ok": False, "erro": error or "App não encontrado."}
        ok, message = apps.launch(entry)
        return {"ok": ok, "mensagem": message} if ok else {"ok": False, "erro": message}


def _open_app(args: Dict[str, Any]) -> Dict[str, Any]:
    """Alias explícito de `abrir` para apps instalados (nome aproximado)."""
    return _abrir({"tipo": "app", "alvo": str(args.get("nome", ""))})

    if kind == "url":
        if not target.lower().startswith(("http://", "https://")):
            return {"ok": False, "erro": "Só aceito URLs http/https."}
        webbrowser.open(target)
        return {"ok": True, "mensagem": "Abrindo no navegador."}

    if kind == "arquivo":
        resolved, error = guard.resolve_allowed(target)
        if error:
            return {"ok": False, "erro": error}
        try:
            os.startfile(str(resolved))  # type: ignore[attr-defined]
            return {"ok": True, "mensagem": f"Abrindo {resolved.name}."}
        except OSError as exc:
            return {"ok": False, "erro": str(exc)}

    return {"ok": False, "erro": "Tipo inválido. Use app, arquivo ou url."}


def _volume(level: int) -> Dict[str, Any]:
    try:
        import ctypes

        level = max(0, min(100, int(level)))
        value = level * 0xFFFF // 100
        result = ctypes.windll.winmm.waveOutSetVolume(0, value | (value << 16))
        return {"ok": result == 0, "nivel": level}
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "erro": str(exc)}


def _key_down_up(vk: int) -> None:
    win32api.keybd_event(vk, 0, 0, 0)
    win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)


def _screen(args: Dict[str, Any]) -> Dict[str, Any]:
    if win32api is None:
        return {"ok": False, "erro": "pywin32 indisponível neste ambiente."}
    action = str(args.get("acao", "")).strip().lower()
    try:
        if action == "clicar":
            x, y = int(args.get("x", 0)), int(args.get("y", 0))
            win32api.SetCursorPos((x, y))
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            return {"ok": True, "mensagem": f"Clique em ({x}, {y})."}
        if action == "digitar":
            text = str(args.get("texto", ""))[:4000]
            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
            win32clipboard.CloseClipboard()
            _key_down_up(VK_KEYS["ctrl"])
            _key_down_up(VK_KEYS["v"])
            return {"ok": True, "mensagem": "Texto digitado."}
        if action == "tecla":
            parts = [part.strip().lower() for part in str(args.get("tecla", "")).split("+")]
            codes = [VK_KEYS.get(part) for part in parts]
            if any(code is None for code in codes):
                return {"ok": False, "erro": "Tecla não reconhecida."}
            for code in codes[:-1]:
                win32api.keybd_event(code, 0, 0, 0)
            _key_down_up(codes[-1])
            for code in reversed(codes[:-1]):
                win32api.keybd_event(code, 0, win32con.KEYEVENTF_KEYUP, 0)
            return {"ok": True, "mensagem": "Tecla enviada."}
    except Exception as exc:
        return {"ok": False, "erro": str(exc)}
    return {"ok": False, "erro": "Ação de tela desconhecida."}


def _command(command: str) -> Dict[str, Any]:
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True, text=True, timeout=20, creationflags=CREATE_NO_WINDOW,
        )
        return {
            "ok": completed.returncode == 0,
            "codigo": completed.returncode,
            "saida": (completed.stdout or completed.stderr)[:6000],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "erro": "Comando excedeu 20 segundos."}
    except OSError as exc:
        return {"ok": False, "erro": str(exc)}


IMPLEMENTATIONS = {
    "capacidades_pc": lambda a: {
        "ok": True,
        "ferramentas": [item["function"]["name"] for item in TOOL_SCHEMAS],
        "pastas_permitidas": [str(path) for path in config.ALLOWED_DIRS],
        "integracoes": integrations.status(),
        "modo_operador_frase": config.OPERATOR_PHRASE,
    },
    "status_pc": lambda a: _status_pc(),
    "listar_processos": lambda a: _processos(int(a.get("limite") or 10)),
    "janelas_abertas": lambda a: _janelas(),
    "ler_clipboard": lambda a: _clipboard(),
    "listar_arquivos": lambda a: _listar_arquivos(str(a.get("caminho", ""))),
    "ler_arquivo": lambda a: _ler_arquivo(str(a.get("caminho", ""))),
    "memoria": lambda a: _memoria(a),
    "abrir": lambda a: _abrir(a),
    "open_app": lambda a: _open_app(a),
    "definir_volume": lambda a: _volume(int(a.get("nivel") or 0)),
    "automatizar_tela": lambda a: _screen(a),
    "executar_comando": lambda a: _command(str(a.get("comando", ""))),
    "integracao": lambda a: integrations.execute(
        str(a.get("servico", "")), str(a.get("acao", "")), a.get("dados") or {}
    ),
}


def dispatch(
    name: str,
    arguments: Dict[str, Any],
    operator_mode: bool = False,
    user_confirmed: bool = False,
) -> Dict[str, Any]:
    args = arguments or {}
    if name not in IMPLEMENTATIONS:
        return {"ok": False, "erro": f"Ferramenta desconhecida: {name}"}

    decision, context = guard.evaluate(name, args, operator_mode, user_confirmed)
    if decision == "deny":
        audit.log(name, args, "deny", context)
        return {"ok": False, "permissao_negada": True, **context}
    if decision == "confirm":
        audit.log(name, args, "confirm", context)
        return {"ok": False, "precisa_confirmacao": True, **context}

    try:
        result = IMPLEMENTATIONS[name](args)
    except Exception as exc:  # pragma: no cover
        LOGGER.exception("Falha na ferramenta %s", name)
        result = {"ok": False, "erro": str(exc)}

    audit.log(name, args, "allow", result)
    return result
