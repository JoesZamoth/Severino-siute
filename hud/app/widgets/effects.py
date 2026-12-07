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
