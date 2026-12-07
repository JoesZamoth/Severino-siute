"""Efeitos visuais reutilizáveis (glow neon local, sem dependência externa)."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsDropShadowEffect


def apply_glow(widget, color, blur=10, offset=0, alpha=150):
    """Aplica um halo suave ao widget e devolve o efeito criado."""
    shadow = QGraphicsDropShadowEffect(widget)
    tint = QColor(color)
    tint.setAlpha(alpha)
    shadow.setColor(tint)
    shadow.setBlurRadius(blur)
    shadow.setOffset(offset, offset)
    widget.setGraphicsEffect(shadow)
    return shadow


def pulse_glow(widget, color, blur=16, alpha=200):
    """Halo forte e curto, para destacar o foco (ex.: overlay aberto por voz).

    Devolve o efeito criado; use ``clear_glow(widget)`` para remover.
    Não anima sozinho: o QPropertyAnimation do overlay já dá o movimento.
    """
    return apply_glow(widget, color, blur=blur, alpha=alpha)


def clear_glow(widget):
    """Remove qualquer efeito de glow aplicado por apply_glow/pulse_glow."""
    widget.setGraphicsEffect(None)
    return None
