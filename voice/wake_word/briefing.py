"""Briefing matinal por atalho: busca no PC e fala com a voz local.

Executado por ``pc-assistant/hotkey.py`` em processo separado. Não abre portas,
não grava arquivos e não repassa tokens para lugar algum além do loopback.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wake_word.speak import speak as speak_xtts  # noqa: E402

PC_URL = os.getenv("SEVERINO_PC_URL", "http://127.0.0.1:8003").rstrip("/")
PC_TOKEN = os.getenv("SEVERINO_PC_TOKEN", "")


def fetch_summary(client: httpx.Client) -> str:
    response = client.get(
        f"{PC_URL}/api/briefing",
        headers={"X-Severino-Token": PC_TOKEN},
        timeout=30.0,
    )
    response.raise_for_status()
    return (response.json().get("resumo") or "").strip()


def speak_summary(client: httpx.Client, text: str) -> bool:
    """Briefing usa a MESMA voz XTTS v2; ``client`` fica só para o fetch."""
    ok = speak_xtts(text[:1200], timeout=120.0)
    if not ok:
        print("Voz indisponível; texto acima.", flush=True)
    return ok


def main() -> int:
    if not PC_TOKEN:
        print("Briefing indisponível: token local do PC não configurado.", flush=True)
        return 1
    with httpx.Client() as client:
        try:
            summary = fetch_summary(client)
        except Exception as exc:
            print(f"Não foi possível ler o briefing: {exc}", flush=True)
            return 1
        if not summary:
            print("Briefing vazio, chefia.", flush=True)
            return 1
        print(f"S.E.V.E.R.I.N.O.: {summary}", flush=True)
        try:
            speak_summary(client, summary)
        except Exception as exc:
            print(f"Não foi possível falar o briefing: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
