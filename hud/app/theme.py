"""Identidade visual: paleta, fontes e folha de estilo da HUD.

Fontes maiores (dez/2026): corpo padrão 11pt, título/display 18pt e
pequenas 9pt — antes eram 9pt/14pt/7pt, ilegíveis em tela cheia. Todo
``font-size: Npt`` do QSS passa por ``scaled_size()`` (antes só o 9pt
era corrigido e os 8pt ficavam fixos).
"""

import re
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase

from . import ui_scale

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "assets" / "fonts"

# Glassmorphism ciano/petróleo: fundo profundo + vidro translúcido nos cards.
BG = "#050E17"
PANEL = "#0A1424"
PANEL_ALT = "#0D1B2E"
GLASS = "rgba(8, 22, 34, 0.72)"
GLASS_COLOR = QColor(8, 22, 34, 184)
CYAN = "#00F3FF"
GREEN = "#00FF88"
AMBER = "#FFAA00"
ORANGE = "#FF6A00"  # Laranja Jarvis: segundo acento, só para foco/alerta.
RED = "#FF2A55"
TEXT = "#C8E6F2"
MUTED = "#6E93A8"
GRID = "#10263A"
LINE = "#17405A"

MONO_FAMILY = "JetBrains Mono"
DISPLAY_FAMILY = "Orbitron"

_fonts_loaded = False
_ui_scale = 1.0


def set_scale(scale):
    """Aplica window.ui_scale às fontes explicitamente construídas pelo tema."""
    global _ui_scale
    try:
        value = float(scale)
    except (TypeError, ValueError):
        value = 1.0
    _ui_scale = min(2.0, max(0.7, value))


def scaled_size(size):
    return max(6, int(round(float(size) * _ui_scale)))


def init_fonts():
    """Carrega TTFs locais; fontes ausentes caem para Segoe UI/Consolas."""
    global _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True
    if not FONT_DIR.exists():
        return
    for path in sorted(FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))


def mono(size=11, bold=False):
    font = QFont(MONO_FAMILY, scaled_size(size))
    font.setBold(bold)
    font.setStyleHint(QFont.Monospace)
    return font


def display(size=18, bold=True):
    font = QFont(DISPLAY_FAMILY, scaled_size(size))
    font.setBold(bold)
    font.setStyleHint(QFont.SansSerif)
    return font


def body(size=None):
    """Fonte de corpo: padrão 11pt (config ``fonts.body_pt``)."""
    return mono(11 if size is None else size)


def title(size=None):
    """Fonte de título: padrão 18pt (config ``fonts.title_pt``)."""
    return display(18 if size is None else size)


def small(size=None):
    """Fonte pequena (rótulos/legendas): padrão 9pt (config ``fonts.small_pt``)."""
    return mono(9 if size is None else size)


def color(name, alpha=255):
    value = QColor(name)
    value.setAlpha(alpha)
    return value


def status_color(level):
    return {
        "ok": GREEN,
        "info": CYAN,
        "warn": AMBER,
        "crit": RED,
        "muted": MUTED,
    }.get(level, TEXT)


def jarvis_extra_stylesheet():
    """QSS extra da camada sci-fi (dez/2026), opt-in por quem importa.

    Não muda o ``stylesheet()`` base: só adiciona cantos chanfrados com
    acento laranja nos toasts/overlay e um brilho de foco. O HoloOverlay
    concatena este retorno ao seu próprio stylesheet; nada mais o usa
    hoje, então desligar é só não importar.
    """
    sheet = """
    QWidget#jarvisFocus { border: 1px solid %s; }
    QPushButton#cardCollapse:hover { border-color: %s; color: %s; }
    """ % (ORANGE, ORANGE, ORANGE)
    return ui_scale.patch_stylesheet(sheet)


def stylesheet():
    sheet = """
    QWidget { color: %s; font-family: '%s'; }
    QWidget#hudSurface, QWidget#commandPage { background: %s; }
    QTabWidget::pane { border: 1px solid %s; background: rgba(6,11,22,0.55); }
    QTabBar::tab {
        background: rgba(10,20,36,0.85); color: %s; padding: 8px 18px;
        border: 1px solid %s; border-bottom: none; font-family: '%s';
        font-weight: bold; letter-spacing: 1px;
    }
    QTabBar::tab:selected { color: %s; border-top: 2px solid %s; background: %s; }
    QTabBar::tab:hover:!selected { color: %s; }
    QTableWidget {
        background: rgba(6,11,22,0.75); alternate-background-color: rgba(13,27,46,0.6);
        gridline-color: %s; border: 1px solid %s; selection-background-color: rgba(0,243,255,0.16);
        selection-color: %s;
    }
    QHeaderView::section {
        background: %s; color: %s; border: none; border-bottom: 1px solid %s;
        padding: 5px; font-family: '%s'; font-weight: bold;
    }
    QPushButton {
        background: rgba(10,20,36,0.9); color: %s; border: 1px solid %s;
        padding: 4px 10px; font-family: '%s'; font-weight: bold;
    }
    QPushButton:hover { border-color: %s; color: %s; }
    QPushButton:pressed { background: rgba(0,243,255,0.12); }
    QPushButton:disabled { color: %s; border-color: %s; }
    QScrollBar:vertical { background: %s; width: 8px; margin: 0; }
    QScrollBar::handle:vertical { background: %s; min-height: 24px; }
    QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
    QToolTip {
        background: %s; color: %s; border: 1px solid %s; padding: 4px;
        font-family: '%s';
    }
    QPlainTextEdit, QTextEdit {
        background: rgba(6,11,22,0.85); border: 1px solid %s;
        font-family: '%s';
    }
    QWidget#orbitBody, QWidget#orbitSide, QScrollArea#orbitScroll,
    QWidget#orbitScrollContent { background: transparent; border: 0; }
    QWidget#coreShell { background: rgba(5,14,23,0.72); border: 1px solid %s; }
    QPushButton#cardCollapse { background: rgba(10,20,36,0.9); color: %s;
        border: 1px solid %s; padding: 0; font-size: 8pt; }
    QFrame#miniDrawer { background: rgba(5,12,22,0.96); border: 1px solid %s; }
    QPushButton#drawerToggle { background: rgba(10,20,36,0.94); color: %s;
        border: 1px solid %s; padding: 3px 6px; font-size: 8pt; }
    """ % (
        TEXT, MONO_FAMILY, BG,
        LINE, MUTED, LINE, MONO_FAMILY,
        CYAN, CYAN, PANEL_ALT,
        CYAN, LINE, LINE, TEXT,
        PANEL_ALT, TEXT, LINE, MONO_FAMILY,
        TEXT, LINE, MONO_FAMILY,
        CYAN, TEXT, MUTED, LINE,
        PANEL, LINE, PANEL, TEXT, LINE, MONO_FAMILY, LINE, MONO_FAMILY,
        LINE, CYAN, LINE, LINE, CYAN, LINE,
    )
    # Fontes maiores (dez/2026): todo "Npt" do QSS passa por scaled_size().
    # Antes só o 9pt era corrigido (e nem existia no sheet) e os 8pt de
    # cardCollapse/drawerToggle ficavam fixos, ignorando ui_scale.
    sheet = re.sub(r"font-size:\s*(\d+)pt",
                   lambda m: "font-size: %spt" % scaled_size(int(m.group(1))), sheet)
    return ui_scale.patch_stylesheet(sheet)
