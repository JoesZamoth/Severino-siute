"""Detecção de hardware para o serviço de voz (somente leitura).

Não troca o dispositivo automaticamente: em `auto`, o comportamento atual
(CUDA se disponível) é mantido para não degradar a latência. A função apenas
expõe VRAM livre/total e um aviso quando não há folga para o XTTS em fp32.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

MIN_FREE_VRAM_MB = int(os.getenv("SEVERINO_MIN_FREE_VRAM_MB", "600"))


def detect(torch_module: Optional[Any] = None) -> Dict[str, Any]:
    """Devolve um retrato do dispositivo e da memória de vídeo disponível."""
    info: Dict[str, Any] = {
        "cuda_available": False,
        "device_count": 0,
        "vram_free_mb": None,
        "vram_total_mb": None,
        "headroom_ok": None,
        "preference": os.getenv("SEVERINO_DEVICE", "auto"),
        "note": "",
    }

    torch = torch_module
    if torch is None:
        try:
            import torch as imported  # type: ignore

            torch = imported
        except ImportError:
            info["note"] = "PyTorch indisponível"
            return info

    try:
        info["cuda_available"] = bool(torch.cuda.is_available())
        info["device_count"] = int(torch.cuda.device_count()) if info["cuda_available"] else 0
    except Exception as exc:  # pragma: no cover - depende do driver
        info["note"] = f"Não foi possível consultar CUDA: {exc}"
        return info

    if not info["cuda_available"]:
        info["note"] = "CUDA indisponível; síntese em CPU (mais lenta)."
        return info

    try:
        free, total = torch.cuda.mem_get_info()
        free_mb, total_mb = free / 1048576, total / 1048576
        info["vram_free_mb"] = round(free_mb)
        info["vram_total_mb"] = round(total_mb)
        info["headroom_ok"] = free_mb >= MIN_FREE_VRAM_MB
        info["note"] = (
            "VRAM confortável para XTTS fp32." if info["headroom_ok"]
            else f"VRAM com menos de {MIN_FREE_VRAM_MB} MB livres; "
                 "evite carregar outro modelo ao mesmo tempo."
        )
    except Exception as exc:  # pragma: no cover - depende do driver
        info["note"] = f"Não foi possível medir VRAM: {exc}"

    return info
