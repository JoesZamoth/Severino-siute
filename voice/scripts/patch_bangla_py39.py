"""Aplica a compatibilidade Python 3.9 necessária ao pacote ``bangla``.

Uso: ``py -3 scripts/patch_bangla_py39.py`` (ou ``python ...``).
O módulo :mod:`scripts.compat_py39` é chamado automaticamente pelo servidor de
voz; este arquivo existe para aplicar o ajuste logo após o ``pip install``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from compat_py39 import ensure

if __name__ == "__main__":
    patched = ensure()
    if patched is None:
        print("Nada a fazer (bangla ausente).")
    else:
        print(f"Compatibilidade aplicada em: {patched}")
