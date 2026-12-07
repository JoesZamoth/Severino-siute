"""Configuração do modo operador (PC) do S.E.V.E.R.I.N.O.

Nenhuma credencial é gravada aqui. Tudo vem de variáveis de ambiente ou de
pc-assistant/.env (fora do controle de versão). Dados e auditoria ficam em
%LOCALAPPDATA%\\Severino, nunca dentro de C:\\empresa.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

SERVICE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(SERVICE_DIR / ".env")


def _data_dir() -> Path:
    configured = os.getenv("SEVERINO_PC_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    local = os.getenv("LOCALAPPDATA")
    if local:
        return (Path(local) / "Severino").resolve()
    return (Path.home() / ".severino").resolve()


DATA_DIR = _data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "severino.db"
AUDIT_PATH = DATA_DIR / "audit.log"

OLLAMA_BASE_URL = os.getenv("SEVERINO_PC_OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("SEVERINO_PC_MODEL", "qwen2.5:3b")
OLLAMA_TIMEOUT = float(os.getenv("SEVERINO_PC_OLLAMA_TIMEOUT", "120"))
MAX_TOOL_ROUNDS = int(os.getenv("SEVERINO_PC_MAX_TOOL_ROUNDS", "8"))
MAX_MESSAGE_CHARS = int(os.getenv("SEVERINO_PC_MAX_MESSAGE_CHARS", "8000"))
MAX_HISTORY = int(os.getenv("SEVERINO_PC_MAX_HISTORY", "10"))

VOICE_URL = os.getenv("SEVERINO_PC_VOICE_URL", "http://127.0.0.1:8001").rstrip("/")
VOICE_TIMEOUT = float(os.getenv("SEVERINO_PC_VOICE_TIMEOUT", "90"))

_HOME = Path.home()
_DEFAULT_DIRS = [
    _HOME / "Desktop",
    _HOME / "Documents",
    _HOME / "Downloads",
    Path("C:/empresa"),
]
_configured_dirs = [
    Path(item).expanduser().resolve()
    for item in os.getenv("SEVERINO_PC_ALLOWED_DIRS", "").split(";")
    if item.strip()
]
ALLOWED_DIRS = _configured_dirs or [p for p in _DEFAULT_DIRS if p.exists()]

# Segmentos que nunca podem ser gravados, renomeados ou apagados pelo agente.
PROTECTED_PARTS = {
    "01-APLICATIVOS",
    "base44",
    "99-QUARENTENA",
    "node_modules",
    ".git",
}

OPERATOR_PHRASE = os.getenv("SEVERINO_PC_OPERATOR_PHRASE", "modo operador").strip().lower()

# Allowlist inicial de comandos considerados seguros. Qualquer outro é recusado.
ALLOWED_COMMANDS = [
    "dir ", "dir", "get-childitem", "get-process", "get-service", "get-computerinfo",
    "systeminfo", "ipconfig", "ping ", "hostname", "whoami", "tasklist",
    "Get-Content ", "Get-Location", "Get-Date", "Get-Volume", "Get-NetIPAddress",
]

LOG_LEVEL = os.getenv("SEVERINO_PC_LOG_LEVEL", "INFO").upper()
