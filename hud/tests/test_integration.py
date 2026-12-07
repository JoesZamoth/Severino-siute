"""Ponte conversacional, ditado offline, cena, dock nativo e rotas mobile."""

import pytest

from app.config import Config
from app.logbus import LogBus
from app.isolation import WEB_USER_AGENT
from app.modules.miniapps import dock_apps, dock_web_url, match_app, native_command, native_keys
from app.modules.spotify_smtc import has_spotify_session, open_spotify_desktop
from app.services import voice_assistant
from app.services.voice_assistant import classify_intent
from app.services.briefing_bridge import focus_node, local_summary
from app.services.mobile_server import build_app
from app.widgets.native_embed import NativeEmbed, can_embed
from fastapi.testclient import TestClient

from test_station_intent import qapp, window  # reusa fixtures offscreen


class _Response:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def test_llm_payload_e_metadados(monkeypatch):
    captured = {}

    def fake_post(url, json=None, timeout=None):
        captured.update(url=url, json=json, timeout=timeout)
        return _Response({
            "reply": "Situação  normal   no painel.",
            "agente": {"id": "operacoes", "label": "Operações", "motivo": "teste"},
            "intencao": "consulta_status",
            "sinais": ["sinal-1", "sinal-2"],
            "didatico": True,
        })

    monkeypatch.setattr(voice_assistant.requests, "post", fake_post)
    worker = voice_assistant.CommandWorker(Config(), "como está o painel?", {})
    answer = worker._llm("como está o painel?")

    assert captured["url"].endswith("/api/severino")
    assert captured["json"]["voice"] is False
    assert captured["json"]["user"] == {
        "id": "hud-local", "name": "Operador", "role": "admin",
        "permissions": ["severino.write"],
    }
    assert answer["reply"] == "Situação normal no painel."
    assert answer["agente"] == "Operações"
    assert answer["intencao"] == "consulta_status"
    assert answer["sinais"] == ["sinal-1", "sinal-2"]
    assert answer["didatico"] is True


def test_metadados_entram_no_log_sem_toast(monkeypatch):
    config = Config()
    config.set("voice.enabled", False)
    bus = LogBus()
    entries = []
    bus.entry.connect(lambda key, message, level: entries.append((key, message, level)))
    assistant = voice_assistant.VoiceAssistant(config, bus)
    assistant._on_answer({
        "ok": True, "title": "SEVERINO", "text": "resposta",
        "agente": "Operações", "intencao": "consulta_status",
        "sinais": ["sinal-1"], "didatico": True,
    })
    keys = [entry[0] for entry in entries]
    assert "SEVERINO" in keys
    assert "VOZ" in keys
    assert "intenção consulta_status" in [entry[1] for entry in entries if entry[0] == "SEVERINO"][0]


def test_stt_engine_vosk_usa_ditado_offline():
    config = Config()
    config.set("voice.stt_engine", "vosk")
    listener = voice_assistant.VoiceListener(config)
    called = []
    listener._run_offline = lambda: called.append("offline")
    listener.run()
    assert called == ["offline"]


def test_ditado_offline_reusa_vosk_local():
    from app.services.offline_dictation import is_available

    assert is_available() is True


@pytest.mark.parametrize("phrase", ["bom dia", "Bom dia, Severino!", "briefing",
                                    "resumo matinal", "ligar cena"])
def test_intent_briefing(phrase):
    assert voice_assistant.classify_intent(phrase)[0] == "briefing"


def test_foco_da_noticia_e_resumo_local():
    context = {
        "news": {"items": [{"title": "EUA anunciam nova tarifa",
                            "summary": "Washington", "source": "THE NEWS"}]},
        "weather": {"current": {"temperature": 18, "description": "Nublado"}},
        "tasks": [{"text": "tarefa", "done": False}],
    }
    node = focus_node(context, Config(), "EUA")
    assert node["code"] == "US"
    assert node["city"] == "Washington"
    assert "Manchete:" in local_summary(context)


def test_dock_registro_web_e_nativo_com_guard_offscreen(qapp):
    config = Config()
    assert set(native_keys(config)) == {"wt", "notepad", "calc"}
    assert native_command(config, "notepad") == "notepad.exe"
    assert match_app("abrir o bloco de notas") == "notepad"
    assert can_embed() is False

    embed = NativeEmbed("notepad", "notepad.exe", config, LogBus())
    assert embed.start() is True
    assert embed.process is None  # offscreen nunca inicia processo nem SetParent
    embed.close()


def test_nucleo_central_e_cards_fluidos(window):
    page = window.command_page
    keys = {getattr(widget, "widget_key", "") for widget in page.side_widgets}
    assert {"daily", "system", "spotify", "the_news", "market_laws",
            "streamings"}.issubset(keys)
    assert page.focus_card.widget_key not in keys
    assert window.globe.parent() is page.globe_holder
    assert page.drawer.host is page.mini_host
    assert page.dock._buttons["notepad"].text() == "BLOCO DE NOTAS"
    assert page.dock._buttons["whatsapp"].text() == "WHATSAPP"


def test_dock_web_whatsapp_e_user_agent_chrome():
    config = Config()
    entries = {entry["key"]: entry for entry in dock_apps(config)}
    assert entries["whatsapp"]["type"] == "web"
    assert dock_web_url(config, "whatsapp") == "https://web.whatsapp.com"
    assert "Chrome/140" in WEB_USER_AGENT


def test_dock_startup_configurado():
    config = Config()
    assert config.get("dock_startup") == [
        "whatsapp", "spotify", "gmail", "protonmail"]


def test_mensagens_e_spotify_por_voz():
    assert classify_intent("mostrar mensagens")[1]["app"] == "whatsapp"
    assert classify_intent("abrir mensagens")[1]["app"] == "whatsapp"
    assert classify_intent("mostrar gmail")[1]["app"] == "gmail"
    assert classify_intent("abrir spotify")[1]["app"] == "spotify"
    assert open_spotify_desktop() is False  # guard offscreen
    assert has_spotify_session() is False  # SMTC fica fora do caminho offscreen


def test_gaveta_nao_move_globo(window):
    def center(widget):
        return widget.mapTo(window, widget.rect().center())

    page = window.command_page
    assert window._restore_startup_apps(stagger=False) == [
        "whatsapp", "spotify", "gmail", "protonmail"]
    assert not window._startup_apps_timer.isActive()  # não reabre depois de recolhida
    assert set(page.drawer.host.windows) == {
        "whatsapp", "spotify", "gmail", "protonmail"}
    assert not page.drawer.collapsed
    before = center(window.globe)
    page.open_miniapp("whatsapp")  # já existente: apenas foco, sem duplicar
    assert len(page.drawer.host.windows) == 4
    assert center(window.globe) == before
    assert all(widget.isVisible() for widget in page.side_widgets)
    page.drawer.set_collapsed(True)
    assert page.right_scroll.isVisible()
    assert window.globe.isVisible()


@pytest.mark.parametrize("width,height", [
    (1920, 1080), (1680, 940), (1280, 720), (1100, 680),
])
def test_escala_proporcional_sem_scrollbars(window, qapp, width, height):
    page = window.command_page
    window._restore_startup_apps(stagger=False)
    qapp.processEvents()
    page.drawer.set_collapsed(False)
    qapp.processEvents()
    window.resize(width, height)
    qapp.processEvents()
    page._apply_layout()
    qapp.processEvents()

    center = window.globe.mapTo(window, window.globe.rect().center())
    assert abs(center.x() - window.rect().center().x()) <= 2
    assert all(widget.isVisible() for widget in page.side_widgets)

    for name, scroll in (("cards", page.left_scroll),
                         ("cards direita", page.right_scroll),
                         ("gaveta", page.drawer.body)):
        if not scroll.isVisible():
            continue
        assert scroll.verticalScrollBar().maximum() == 0, name
        assert not scroll.verticalScrollBar().isVisible(), name
        assert scroll.horizontalScrollBar().maximum() == 0, name
        assert not scroll.horizontalScrollBar().isVisible(), name


def test_ping_nao_abre_console_no_windows(monkeypatch):
    import os

    from app.modules import system_metrics

    captured = {}

    class _Done:
        stdout = "time=12ms"

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured.update(kwargs)
        return _Done()

    monkeypatch.setattr(system_metrics.subprocess, "run", fake_run)
    assert system_metrics._ping_ms("1.1.1.1") == 12.0
    assert captured["args"][:2] == ["ping", "-n"]
    if os.name == "nt":
        flags = system_metrics.subprocess
        assert captured["creationflags"] & flags.CREATE_NO_WINDOW
        assert captured["startupinfo"].dwFlags & flags.STARTF_USESHOWWINDOW
        assert captured["startupinfo"].wShowWindow == flags.SW_HIDE


def test_overlay_nunca_reparenta_o_globo(window):
    assert not hasattr(window.overlay, "attach_globe")
    parent = window.globe.parent()
    window.overlay.show_at("globo", window._overlay_data(), tab=0)
    assert window.globe.parent() is parent
    assert window.globe.isVisible()
    window.overlay.close_overlay()


def test_captura_de_tela_tem_guard_offscreen():
    from app.modules import screen_capture

    assert screen_capture.available() is False
    assert screen_capture.current_app() is None
    assert screen_capture.grab_window(1) is None
    assert not screen_capture.monogram_icon("whatsapp").isNull()


def test_overlay_serializa_bytes_de_capa():
    import json

    from app.widgets.holo_overlay import _json_default

    payload = {"spotify": {"cover": b"\x89PNG\r\n"}, "tasks": []}
    text = json.dumps(payload, default=_json_default)
    assert "6 bytes" in text


def test_launcher_unico_da_area_de_trabalho():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    tray = root / "desktop" / "install_autostart.ps1"
    script = tray.read_text(encoding="utf-8")
    assert "-TrayOnly" in script
    cs = (root / "desktop" / "SeverinoTray.cs").read_text(encoding="utf-8")
    hud = (root / "desktop" / "SeverinoHud.cs").read_text(encoding="utf-8")
    assert "SEVERINO_TRAY_ONLY" in cs
    assert "if (!_trayOnly)" in cs
    assert "if (trayOnly)" in hud
    main_py = (root / "hud" / "main.py").read_text(encoding="utf-8")
    assert "if not _LOCK.tryLock" in main_py
    assert "QMessageBox" not in main_py


def test_rotas_mobile_server():
    seen = []

    def handler(text, speak=False, request=None):
        seen.append((text, speak))
        if request is not None:
            request.result = {"ok": True, "intent": "ativar_estacao", "text": text}
            request.event.set()

    def snapshot():
        return {
            "app": "S.E.V.E.R.I.N.O.", "online": True,
            "weather": {"temp": 20}, "market": {}, "news": {"items": []},
            "opencode": {}, "telemetry": {}, "traffic": {},
            "tasks": [], "spotify": {}, "globe": {"target": {}},
            "nodes": [], "dossier": "SEM ALVO",
        }

    client = TestClient(build_app(Config(), snapshot, handler))
    assert client.get("/api/info").status_code == 200
    info = client.get("/api/info").json()
    assert info["token_required"] is False
    assert client.get("/api/status").json()["online"] is True
    assert client.get("/api/clima").json() == {"temp": 20}
    assert "items" in client.get("/api/noticias").json()
    assert "target" in client.get("/api/globo").json()
    assert client.get("/api/transito").status_code == 200
    assert client.get("/api/tarefas").status_code == 200
    assert client.get("/api/midia").status_code == 200
    assert client.get("/api/telemetria").status_code == 200
    response = client.post("/api/comando", json={"text": "ativar estação",
                                                  "speak": False})
    assert response.status_code == 200
    assert response.json()["intent"] == "ativar_estacao"
    assert seen == [("ativar estação", False)]
    assert client.get("/").status_code == 200
    assert client.get("/manifest.json").status_code == 200


def test_interpretacao_sem_sobreposicao():
    assert classify_intent("modo comando")[0] == "ativar_estacao"
    assert classify_intent("leia o gmail")[1]["app"] == "gmail"
    assert classify_intent("leia as notícias")[0] == "news"


def test_uma_so_voz_xtts_sem_fallback(monkeypatch, qapp, tmp_path):
    config = Config()
    worker = voice_assistant.TtsWorker(config)
    for removed in ("_synth_f5", "_synth_edge", "_play_offline", "_warmup", "_engine"):
        assert not hasattr(worker, removed)

    captured = {}

    class WavResponse:
        status_code = 200
        content = b"RIFF" + b"0" * 60

    def fake_post(url, json=None, timeout=None):
        captured.update(url=url, json=json, timeout=timeout)
        return WavResponse()

    monkeypatch.setattr(voice_assistant.requests, "post", fake_post)
    path = worker._synth("frase limpa", str(tmp_path / "voz.wav"))
    assert path.endswith("voz.wav")
    assert captured == {"url": "http://127.0.0.1:8001/speak",
                        "json": {"text": "frase limpa"}, "timeout": 60}


def test_leitura_corrente_com_acentos_e_numeros(monkeypatch):
    shape = voice_assistant.shape_for_speech
    assert "informação" in shape("Informação do painel")
    assert "dezessete" in shape("São 17 pontos")
    assert "vírgula zero cinco" in shape("1,05")
    assert "setenta e cinco reais" in shape("R$ 5,75")
    assert "vinte e três graus celsius" in shape("23°C")
    assert "ele ia" in shape("Ele ia para a sala")  # "ia" não vira sigla
    assert "inteligência artificial" in shape("IA ativa")  # só maiúscula
    assert "es e p quinhentos" in shape("S&P 500")

    calls = []

    def counting(text):
        calls.append(text)
        return shape(text)

    monkeypatch.setattr(voice_assistant, "shape_for_speech", counting)
    voice_assistant.TtsWorker(Config()).submit("Atenção, chefia.")
    voice_assistant.speech_phrases("Atenção, chefia.")
    voice_assistant.cache_key_for("Atenção, chefia.", Config())
    assert len(calls) == 1  # sanitiza uma única vez em submit()


def test_pwa_fala_pela_mesma_voz(monkeypatch):
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    html = (root / "app" / "web" / "mobile_hud.html").read_text(encoding="utf-8")
    assert "speechSynthesis.speak(" not in html
    assert "new SpeechSynthesisUtterance" not in html
    assert "/api/fala?texto=" in html

    captured = {}

    class WavResponse:
        status_code = 200
        content = b"RIFF" + b"0" * 60

    def fake_post(url, json=None, timeout=None):
        captured.update(url=url, json=json, timeout=timeout)
        return WavResponse()

    monkeypatch.setattr(voice_assistant.requests, "post", fake_post)
    client = TestClient(build_app(Config(), lambda: {}, lambda *a: None))
    answer = client.get("/api/fala", params={"texto": "Informação a 12,5%"})
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("audio/wav")
    assert captured["url"] == "http://127.0.0.1:8001/speak"
    assert "informação a doze vírgula cinco por cento" == captured["json"]["text"]
