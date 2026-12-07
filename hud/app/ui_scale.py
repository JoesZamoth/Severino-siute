"""Escala proporcional da HUD v2.

A janela é tratada como um canvas de projeto (``window.width`` × ``window.height``).
Ao redimensionar, ``dynamic()`` passa a ser ``min(largura/base, altura/base)`` e
toda a árvore QWidget é reaplicada a partir dos valores capturados no boot.

Isso evita ``QGraphicsProxyWidget`` — o globo e as mini janelas são
``QWebEngineView`` nativos e o smoke depende de ``mapTo(window)``.
"""

import re
from PySide6.QtCore import QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLayout, QSizePolicy, QWidget

BASE_WIDTH = 1680
BASE_HEIGHT = 940
MAX_SIZE = 16777215

_dynamic = 1.0
_base_width = BASE_WIDTH
_base_height = BASE_HEIGHT
_px_pattern = re.compile(r"(\d+(?:\.\d+)?)px")


def configure(width, height):
    """Define a resolução de projeto usada como referência da escala."""
    global _base_width, _base_height
    try:
        _base_width = max(1, int(width))
        _base_height = max(1, int(height))
    except (TypeError, ValueError):
        _base_width, _base_height = BASE_WIDTH, BASE_HEIGHT


def set_dynamic(scale):
    global _dynamic
    try:
        _dynamic = min(2.5, max(0.25, float(scale)))
    except (TypeError, ValueError):
        _dynamic = 1.0
    return _dynamic


def dynamic():
    return _dynamic


def for_size(width, height):
    """Fator que mantém o canvas inteiro dentro da janela."""
    return set_dynamic(min(float(width) / _base_width,
                           float(height) / _base_height))


def px(value, scale=None):
    factor = dynamic() if scale is None else scale
    return max(1, int(round(float(value) * factor)))


def patch_stylesheet(text, scale=None):
    """Escala literais ``Npx`` de stylesheets locais sem tocar em cores/URLs."""
    if not text:
        return text
    factor = dynamic() if scale is None else scale

    def replace(match):
        return "%dpx" % max(1, int(round(float(match.group(1)) * factor)))

    return _px_pattern.sub(replace, str(text))


def skip_geometry(widget):
    """Marca widgets cuja geometria é recalculada pelo próprio layout."""
    widget.setProperty("severinoSkipGeometry", True)
    return widget


def _scaled_font(base, scale):
    font = QFont(base)
    if font.pointSizeF() > 0:
        font.setPointSizeF(max(4.0, base.pointSizeF() * scale))
    elif font.pixelSize() > 0:
        font.setPixelSize(max(4, int(round(base.pixelSize() * scale))))
    return font


def _apply_layout_scale(layout, scale):
    if layout is None:
        return
    base_margins = layout.property("severinoBaseMargins")
    if base_margins is None:
        base_margins = layout.getContentsMargins()
        layout.setProperty("severinoBaseMargins", base_margins)
    left, top, right, bottom = base_margins
    layout.setContentsMargins(px(left, scale), px(top, scale),
                              px(right, scale), px(bottom, scale))

    base_spacing = layout.property("severinoBaseSpacing")
    if base_spacing is None:
        base_spacing = layout.spacing()
        layout.setProperty("severinoBaseSpacing", base_spacing)
    if base_spacing > 0:
        layout.setSpacing(px(base_spacing, scale))

    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item is not None and item.layout() is not None:
            _apply_layout_scale(item.layout(), scale)


def _apply_geometry_scale(widget, scale):
    if widget.property("severinoSkipGeometry"):
        return
    base = widget.property("severinoBaseGeometry")
    if base is None:
        policy = widget.sizePolicy()
        base = {
            "min": (widget.minimumWidth(), widget.minimumHeight()),
            "max": (widget.maximumWidth(), widget.maximumHeight()),
            "fixed_w": policy.horizontalPolicy() == QSizePolicy.Fixed,
            "fixed_h": policy.verticalPolicy() == QSizePolicy.Fixed,
            "fixed": (widget.width(), widget.height()),
            "icon": widget.iconSize() if hasattr(widget, "iconSize") else None,
        }
        widget.setProperty("severinoBaseGeometry", base)

    min_w, min_h = base["min"]
    max_w, max_h = base["max"]
    if base["fixed_w"] or base["fixed_h"]:
        fixed_w, fixed_h = base["fixed"]
        if base["fixed_w"]:
            widget.setFixedWidth(px(fixed_w, scale))
        if base["fixed_h"]:
            widget.setFixedHeight(px(fixed_h, scale))
    else:
        if min_w > 0:
            widget.setMinimumWidth(px(min_w, scale))
        if min_h > 0:
            widget.setMinimumHeight(px(min_h, scale))
        if 0 < max_w < MAX_SIZE:
            widget.setMaximumWidth(px(max_w, scale))
        if 0 < max_h < MAX_SIZE:
            widget.setMaximumHeight(px(max_h, scale))

    if base["icon"] is not None and hasattr(widget, "setIconSize"):
        icon = base["icon"]
        widget.setIconSize(QSize(px(icon.width(), scale),
                                 px(icon.height(), scale)))


def apply_to_widget(widget, scale=None):
    """Reaplica a escala em ``widget`` e em toda a sua árvore QWidget."""
    factor = dynamic() if scale is None else scale
    if widget is None:
        return
    children = [widget] + list(widget.findChildren(QWidget))
    for child in children:
        base_font = child.property("severinoBaseFont")
        if base_font is None:
            base_font = child.font()
            child.setProperty("severinoBaseFont", base_font)
        child.setFont(_scaled_font(base_font, factor))

        base_sheet = child.property("severinoBaseStyleSheet")
        if base_sheet is None:
            base_sheet = child.styleSheet()
            child.setProperty("severinoBaseStyleSheet", base_sheet)
        if base_sheet:
            child.setStyleSheet(patch_stylesheet(base_sheet, factor))

        _apply_layout_scale(child.layout(), factor)
        _apply_geometry_scale(child, factor)

        # QWebEngineView mantém o HTML proporcional ao widget já reduzido.
        if hasattr(child, "page") and hasattr(child.page(), "setZoomFactor"):
            try:
                child.page().setZoomFactor(factor)
            except Exception:
                pass

        updater = getattr(child, "set_ui_scale", None)
        if callable(updater):
            try:
                updater(factor)
            except Exception:
                pass
    return factor
