"""Trilha de auditoria local do modo operador."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict

from . import config

_SECRET_KEY = re.compile(r"token|senha|password|secret|api[_-]?key|authorization", re.I)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: ("***" if _SECRET_KEY.search(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str) and len(value) > 400:
        return value[:400] + "…"
    return value


def log(tool: str, arguments: Dict[str, Any], decision: str, result: Any) -> None:
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "tool": tool,
        "arguments": _redact(arguments or {}),
        "decision": decision,
        "result": _redact(result if isinstance(result, (dict, list, str)) else str(result)),
    }
    with config.AUDIT_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
