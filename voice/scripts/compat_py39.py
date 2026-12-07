"""Compatibilidade Python 3.9 para o ecossistema Coqui TTS.

Chamado antes de importar ``TTS.api``. Aplica:
- ``from __future__ import annotations`` no ``bangla`` (evita ``bool | None``);
- normaliza a codificação das linhas de compatibilidade inseridas por versões
  anteriores deste script.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _bangla_init() -> Path | None:
    spec = importlib.util.find_spec("bangla")
    if spec is None or not spec.submodule_search_locations:
        return None
    return Path(next(iter(spec.submodule_search_locations))) / "__init__.py"


def ensure() -> Path | None:
    target = _bangla_init()
    if target is None:
        return None

    text = target.read_text(encoding="utf-8", errors="replace")
    lines = [l for l in text.splitlines(keepends=True) if "Compatibilidade Python 3.9" not in l]

    marker = "from __future__ import annotations"
    clean = "".join(lines)
    if marker not in clean:
        insert_at = 0
        if clean and clean.splitlines()[0].lstrip().startswith("# -*- coding"):
            insert_at = 1
        lines = clean.splitlines(keepends=True)
        lines.insert(insert_at, f"{marker}\n")
        clean = "".join(lines)

    if clean != text:
        target.write_text(clean, encoding="utf-8")
    return target
