"""Validação offscreen da ativação da estação (tela inicial limpa).

Uso:
    py -3 tools/validate_station.py [caminho_do_png]
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import Config  # noqa: E402
from app.logbus import LogBus  # noqa: E402
from app.services.voice_assistant import CommandWorker, classify_intent  # noqa: E402
from app.widgets.hud_window import HudWindow  # noqa: E402

PHRASES = (
    "ativar estação", "ativa estação", "ativar a estação", "severino ativar",
    "modo comando", "tela inicial",
)


def main():
    app = QApplication.instance() or QApplication([])
    config = Config()
    config.set("mobile.enabled", False)
    bus = LogBus()
    entries = []
    statuses = []
    bus.entry.connect(lambda key, message, level: entries.append((key, message)))
    bus.status.connect(lambda key, value: statuses.append((key, value)))
    window = HudWindow(config, bus)
    window.show()

    for phrase in PHRASES:
        assert classify_intent(phrase)[0] == "ativar_estacao", phrase

    window.tabs.setCurrentIndex(2)
    window.overlay.show_at("globo", window._overlay_data(), tab=0)
    window.globe.fly_to(-23.55, -46.63, "São Paulo", "alvo de teste")
    assert window.overlay.is_open()
    assert window.globe.last_target()

    # Drena timers de boot/cache ANTES da limpeza; depois dela não deve sobrar
    # nenhum alvo tardio reinserindo o pino no globo.
    app.processEvents()

    worker = CommandWorker(config, "ativar estação", {})
    result = {}
    worker.ready.connect(result.update)
    worker.run()
    window._on_voice_answer(result)

    assert window.tabs.currentIndex() == 0
    assert not window.overlay.is_open()
    assert window.globe.last_target() == {}
    assert ("VIEW", "estação ativada · tela inicial") in entries
    assert ("VIEW", "INICIAL") in statuses

    output = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        Path(__file__).resolve().parent.parent / "state" / "estacao_inicial_offscreen.png")
    output.parent.mkdir(parents=True, exist_ok=True)
    assert window.grab().save(str(output)), "falha ao salvar screenshot"

    print("intent=ativar_estacao")
    print("aba=%d overlay=%s globo=%s" % (
        window.tabs.currentIndex(), window.overlay.is_open(), window.globe.last_target()))
    print("log=%s" % (entries[-1],))
    print("screenshot=%s" % output)
    window.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
