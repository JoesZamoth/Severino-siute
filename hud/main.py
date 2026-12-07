"""S.E.V.E.R.I.N.O. — Central de Comando HUD (Fase 1).

Uso:
    py -3 main.py

Segundo launch: sai em silêncio e, se houver texto nos argumentos, repassa
apenas o comando para a instância já aberta. Nunca cria outra janela.
"""

import json
import os
import sys

# Aceleração WebEngine: precisa ser definido ANTES de importar PySide6/criar QApplication.
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
    "--enable-gpu-rasterization --enable-zero-copy --ignore-gpu-blocklist"
)

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtWidgets import QApplication

from app import theme
from app.config import Config
from app.isolation import APP_ID, APP_NAME, LOCK_FILE
from app.logbus import LogBus
from app.widgets.hud_window import HudWindow

# A trava pertence a esta instância; outra versão da empresa usa a própria.
_LOCK = None


def _repass_command():
    """Encaminha um comando textual à HUD viva, sem abrir janela nova."""
    texts = [arg for arg in sys.argv[1:] if arg and not arg.startswith("-")]
    text = " ".join(texts).strip()
    if not text:
        return
    try:
        from urllib.request import Request, urlopen

        token = os.environ.get("SEVERINO_MOBILE_TOKEN", "")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Severino-Token"] = token
        request = Request(
            "http://127.0.0.1:8765/api/comando",
            data=json.dumps({"text": text[:500], "speak": False}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        urlopen(request, timeout=2).read()
    except Exception:
        # A instância existente pode estar iniciando: o segundo launch nunca
        # deve virar uma janela extra nem travar quem abriu primeiro.
        pass


def main():
    global _LOCK
    # A trava é verificada ANTES do QApplication: uma segunda instância não
    # chega a criar janela, mensagem ou ícone.
    _LOCK = QLockFile(str(LOCK_FILE))
    if not _LOCK.tryLock(500):
        _repass_command()
        return 0

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName("S.E.V.E.R.I.N.O. — HUD LOCAL (%s)" % APP_ID)
    app.setOrganizationName(APP_ID)

    config = Config()
    # Fontes maiores (dez/2026): fonts.ui_scale tem prioridade; sem ele,
    # vale window.ui_scale. O corpo usa fonts.body_pt (padrão 11pt).
    theme.set_scale(config.get("fonts.ui_scale",
                              config.get("window.ui_scale", 1.25)))
    theme.init_fonts()
    app.setFont(theme.mono(int(config.get("fonts.body_pt", 11))))
    app.setStyleSheet(theme.stylesheet())

    bus = LogBus()
    window = HudWindow(config, bus)
    if config.get("window.always_on_top", False):
        window.setWindowFlags(window.windowFlags() | Qt.WindowStaysOnTopHint)
    window.show()

    if config.config_error:
        bus.post("CONFIG", "config.json invalido; usando padroes: " + config.config_error, "warn")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
