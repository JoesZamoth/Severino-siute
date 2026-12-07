"""Normalização e casamento das frases de chamada (sem dependência de áudio)."""

from __future__ import annotations

import os
import re
import unicodedata
from typing import Iterable, List, Optional

DEFAULT_PHRASES: List[str] = [
    # Frase de ativação da estação (pedido do operador). Vem primeiro para
    # aparecer como principal no log de boot e no README.
    "ativar estação",
    "ô severino",
    "o severino",
    "severino",
    "cadê o severino",
    "cade o severino",
]

# Alias público usado por `from wake_word import WAKE_PHRASES`.
WAKE_PHRASES: List[str] = DEFAULT_PHRASES

# Variações comuns de erros do reconhecedor e da fala espontânea.
_PREFIXES = ("", "o", "ô", "ola", "olá", "opa", "ei", "e ai", "e aí", "cadê", "cade")


def normalise(text: str) -> str:
    """minúsculas, sem acento, sem pontuação, espaços colapsados."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    plain = re.sub(r"[^\w\s]", " ", plain, flags=re.UNICODE)
    return re.sub(r"\s+", " ", plain).strip().casefold()


def configured_phrases() -> List[str]:
    raw = os.getenv("SEVERINO_WAKE_PHRASES", "")
    if not raw.strip():
        return list(DEFAULT_PHRASES)
    return [p.strip() for p in raw.split("|") if p.strip()]


def _patterns() -> List[re.Pattern]:
    patterns: List[re.Pattern] = []
    seen = set()
    for phrase in configured_phrases():
        clean = normalise(phrase)
        if not clean or clean in seen:
            continue
        seen.add(clean)
        variants = {clean}
        if clean == "severino":
            for prefix in _PREFIXES:
                variants.add(f"{prefix} severino".strip())
        if clean == normalise("ativar estação"):
            # O reconhecedor pode ouvir "ativa" ou inserir o artigo "a".
            variants.update({
                "ativar estacao", "ativar a estacao",
                "ativa estacao", "ativa a estacao",
            })
        for variant in variants:
            expr = r"(?<!\w)" + r"\s+".join(re.escape(p) for p in variant.split()) + r"(?!\w)"
            patterns.append(re.compile(expr, re.IGNORECASE))
    # Mais longas primeiro, para reportar a frase mais específica.
    patterns.sort(key=lambda p: len(p.pattern), reverse=True)
    return patterns


_PATTERNS: Optional[List[re.Pattern]] = None


def match_wake(text: str) -> Optional[str]:
    """Devolve a frase normalizada reconhecida, ou None."""
    global _PATTERNS
    if _PATTERNS is None:
        _PATTERNS = _patterns()
    clean = normalise(text)
    if not clean:
        return None
    for pattern in _PATTERNS:
        if pattern.search(clean):
            return pattern.pattern
    return None


def matched_all(texts: Iterable[str]) -> Optional[str]:
    """Útil em testes e no buffer deslizante: primeiro casamento da sequência."""
    for text in texts:
        found = match_wake(text)
        if found:
            return found
    return None
