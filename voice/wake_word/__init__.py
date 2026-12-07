"""Wake word em português do S.E.V.E.R.I.N.O. (Vosk + feedback sonoro).

Uso típico:
    py -3 -m wake_word.cli

Nenhuma rota, tela, tabela ou função do ERP é alterada.
"""

from .detector import WakeDetector, WakeEvent
from .phrases import WAKE_PHRASES, match_wake, normalise

__all__ = [
    "WakeDetector",
    "WakeEvent",
    "WAKE_PHRASES",
    "match_wake",
    "normalise",
]
