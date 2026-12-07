"""Smoke local do HUD v2: núcleo central, cards em fluxo, gaveta e rotas.

Uso (sem janela, sem GPU e sem rede externa):
    py -3 severino_smoke.py

O script é determinístico: usa QT_QPA_PLATFORM=offscreen, nunca chama
SetParent, não abre apps e grava cinco screenshots em state/. Em caso de
falha, sai com código 1.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Config  # noqa: E402
from app.isolation import WEB_USER_AGENT  # noqa: E402
from app.logbus import LogBus  # noqa: E402
from app.modules.miniapps import (  # noqa: E402
    dock_apps, dock_web_url, native_command, native_keys,
)
from app.modules.spotify_smtc import (  # noqa: E402
    has_spotify_session, open_spotify_desktop,
)
from app.services.mobile_server import build_app  # noqa: E402
from app.services.voice_assistant import (  # noqa: E402
    CommandWorker, classify_intent,
)
from app.widgets.native_embed import NativeEmbed, can_embed  # noqa: E402
from app.widgets.registry import WIDGET_SLOTS, assert_dock_unique  # noqa: E402
from app.widgets.hud_window import HudWindow  # noqa: E402

SIX = set(WIDGET_SLOTS["MODO COMANDO"])


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("OK  %s" % message)


def visible_rect(widget, window):
    if widget is None or not widget.isVisible():
        return None
    top_left = widget.mapTo(window, QPoint(0, 0))
    rect = QRect(top_left, widget.size()).adjusted(0, 0, -1, -1)
    return rect if rect.isValid() and not rect.isEmpty() else None


def center_in_window(widget, window):
    return widget.mapTo(window, widget.rect().center())


def check_inside_window(window, widgets, label):
    for widget in widgets:
        rect = visible_rect(widget, window)
        if rect is None:
            continue
        check(window.rect().contains(rect),
              "%s: %s inteiro dentro da janela" % (
                  label, widget.objectName() or type(widget).__name__))


def check_no_overlap(window, widgets, label):
    rects = [((w.objectName() or type(w).__name__), visible_rect(w, window))
             for w in widgets]
    rects = [(name, rect) for name, rect in rects if rect is not None]
    for index, (name_a, rect_a) in enumerate(rects):
        for name_b, rect_b in rects[index + 1:]:
            check(not rect_a.intersects(rect_b),
                  "%s: sem interseção %s × %s" % (label, name_a, name_b))


def screenshot(window, config, width, height):
    window.resize(width, height)
    QApplication.processEvents()
    page = window.command_page
    page._apply_layout()
    QApplication.processEvents()
    center = center_in_window(window.globe, window)
    check(abs(center.x() - window.rect().center().x()) <= 2,
          "globo centralizado em %dx%d (dx=%d)" % (width, height,
                                                  center.x() - window.rect().center().x()))
    check_no_overlap(
        window,
        [page.core, page.drawer] + list(page.side_widgets),
        "layout %dx%d" % (width, height),
    )
    check_inside_window(
        window,
        [page.core, page.drawer, window.globe] + list(page.side_widgets),
        "layout %dx%d" % (width, height),
    )
    for name, scroll in (("cards", page.left_scroll),
                         ("cards direita", page.right_scroll),
                         ("gaveta", page.drawer.body)):
        if not scroll.isVisible():
            continue
        check(scroll.verticalScrollBar().maximum() == 0,
              "sem scroll vertical em %s @ %dx%d" % (name, width, height))
        check(not scroll.verticalScrollBar().isVisible(),
              "nenhuma barra vertical visível em %s @ %dx%d" % (name, width, height))
        check(not scroll.horizontalScrollBar().isVisible(),
              "nenhuma barra horizontal visível em %s @ %dx%d" % (name, width, height))
    state_dir = ROOT / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / ("layout_%dx%d.png" % (width, height))
    check(window.grab().save(str(path)), "screenshot %s" % path.name)


def main():
    app = QApplication.instance() or QApplication([])
    config = Config()
    config.set("window.start_fullscreen", False)
    config.set("window.start_maximized", False)
    bus = LogBus()
    entries = []
    bus.entry.connect(lambda key, message, level: entries.append((key, message)))

    # 1. Seis widgets fluidos + núcleo permanente com globo central.
    window = HudWindow(config, bus)
    window.show()
    QApplication.processEvents()
    page = window.command_page
    keys = {getattr(w, "widget_key", "") for w in page.side_widgets}
    check(SIX.issubset(keys), "6 widgets presentes: %s" % ", ".join(sorted(SIX)))
    check(page.focus_card.widget_key not in keys, "foco fica no núcleo, não na grade")
    check(hasattr(page.system, "live_image"), "miniatura ao vivo no card de sistema")
    check(window.globe.parent() is page.globe_holder, "globo fixo no núcleo central")
    window._restore_startup_apps(stagger=False)
    QApplication.processEvents()
    check(set(page.drawer.host.windows) == {
        "whatsapp", "spotify", "gmail", "protonmail"},
        "boot abre WhatsApp, Spotify e os 2 e-mails na gaveta")
    check(not page.drawer.collapsed, "gaveta expandida com as mini janelas do boot")

    # 2. Dock configurável, web com Chrome desktop e nativo com guard offscreen.
    entries_dock = dock_apps(config)
    check(any(e["key"] == "whatsapp" and e["type"] == "web" for e in entries_dock),
          "whatsapp declarado como web no array dock")
    check(dock_web_url(config, "whatsapp") == "https://web.whatsapp.com",
          "URL do WhatsApp vem do dock")
    check("Chrome/140" in WEB_USER_AGENT, "User-Agent Chrome desktop no perfil web")
    natives = native_keys(config)
    check(set(natives) == {"wt", "notepad", "calc"}, "registry nativo: %s" % ", ".join(natives))
    registry = ([(e["label"], e["key"]) for e in entries_dock]
                + [("TERMINAL", "terminal"), ("GIT", "git")]
                + [(key.upper(), key) for key in natives])
    check(len(assert_dock_unique(registry)) == len(registry), "dock sem chaves duplicadas")
    check(native_command(config, "notepad") == "notepad.exe", "comando nativo configurado")
    check(not can_embed(), "guard offscreen: SetParent desativado")
    embed = NativeEmbed("notepad", "notepad.exe", config, bus)
    check(embed.start() is True and embed.process is None, "offscreen não inicia processo nativo")
    embed.close()
    check("whatsapp" in page.dock._buttons, "botão WhatsApp no dock da HUD")

    # 3. Voz: mensagens → WhatsApp; Spotify sem sessão abre via spotify:
    check(classify_intent("mostrar mensagens")[0] == "dock_open", "intent mensagens")
    check(classify_intent("mostrar mensagens")[1]["app"] == "whatsapp",
          "mensagens sem remetente abre WhatsApp")
    check(classify_intent("mostrar gmail")[1]["app"] == "gmail",
          "Gmail explícito não é sequestrado")
    check(classify_intent("abrir spotify")[1]["app"] == "spotify", "intent abrir spotify")
    check(open_spotify_desktop() is False, "offscreen não abre spotify:")
    check(has_spotify_session() is False, "offscreen não consulta SMTC")

    # 4. Gaveta já aberta ao lado, sem mover/esconder o globo.
    before = center_in_window(window.globe, window)
    page.open_miniapp("whatsapp")  # foco na janela existente, sem duplicar
    QApplication.processEvents()
    after = center_in_window(window.globe, window)
    check(before == after, "gaveta não desloca o globo")
    check(not page.drawer.collapsed and len(page.drawer.host.windows) == 4,
          "4 mini janelas abertas na gaveta")
    check(all(widget.isVisible() for widget in page.side_widgets),
          "gaveta aberta mantém os 6 cards visíveis")
    check(not page.right_scroll.isVisible(), "cards da direita cedem lugar sem sobrepor")
    page.drawer.set_collapsed(True)
    QApplication.processEvents()
    check(page.right_scroll.isVisible(), "recolher gaveta devolve cards laterais")
    check(page.drawer.width() <= 34, "gaveta recolhida é compacta")

    # 5. Screenshots, geometria e escala sem scroll em várias resoluções.
    # Reabre a gaveta: é o estado mais denso e o que deve servir de referência.
    page.drawer.set_collapsed(False)
    QApplication.processEvents()
    for width, height in ((1920, 1080), (1600, 900), (1440, 900),
                          (1280, 720), (1100, 680)):
        screenshot(window, config, width, height)

    # 6. Intent ativar_estacao e rotina limpa.
    for phrase in ("ativar estação", "severino ativar", "modo comando", "tela inicial"):
        check(classify_intent(phrase)[0] == "ativar_estacao", "intent: %s" % phrase)
    worker = CommandWorker(config, "ativar estação", {})
    result = {}
    worker.ready.connect(result.update)
    worker.run()
    window._on_voice_answer(result)
    check(window.tabs.currentIndex() == 0, "estação volta ao MODO COMANDO")
    check(not window.overlay.is_open(), "overlay fechado")
    check(window.globe.last_target() == {}, "globo em repouso")
    check(("VIEW", "estação ativada · tela inicial") in entries, "log VIEW discreto")
    check(window.globe.isVisible(), "globo continua visível após estação")

    # 7. Rotas do mobile_server (fábrica de testes, sem abrir porta).
    def handler(text, speak=False, request=None):
        request.result = {"ok": True, "intent": "ativar_estacao", "text": text}
        request.event.set()

    def snapshot():
        return {
            "app": "S.E.V.E.R.I.N.O.", "online": True, "weather": {}, "market": {},
            "news": {"items": []}, "opencode": {}, "telemetry": {}, "traffic": {},
            "tasks": [], "spotify": {}, "globe": {"target": {}},
            "nodes": [], "dossier": "SEM ALVO",
        }

    client = TestClient(build_app(config, snapshot, handler))
    for path in ("/api/info", "/api/status", "/api/clima", "/api/mercado",
                 "/api/noticias", "/api/opencode", "/api/telemetria", "/api/globo",
                 "/api/transito", "/api/tarefas", "/api/midia", "/"):
        check(client.get(path).status_code == 200, "GET %s" % path)
    response = client.post("/api/comando", json={"text": "ativar estação",
                                                 "speak": False})
    check(response.status_code == 200
          and response.json()["intent"] == "ativar_estacao", "POST /api/comando")

    page.mini_host.close_all()
    QApplication.processEvents()
    window.close()
    print("SMOKE OK · %d widgets · 1 núcleo · 5 resoluções · 4 mini janelas" % len(SIX))
    return 0


if __name__ == "__main__":
    sys.exit(main())
