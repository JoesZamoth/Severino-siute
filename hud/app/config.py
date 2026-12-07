"""Configuracao local (config.json + state.json), sem credenciais."""

import copy
import json
import os
from pathlib import Path

from .isolation import LOCAL_ROOT, resolve_local

ROOT = LOCAL_ROOT

DEFAULTS = {
    "window": {
        "width": 1680,
        "height": 940,
        "always_on_top": False,
        "start_maximized": False,
        # Fontes maiores (dez/2026): 1.25 é o padrão para a HUD ser legível
        # em tela cheia; 1.0 volta ao tamanho antigo.
        "ui_scale": 1.25,
        "start_fullscreen": True,
    },
    # Fontes (dez/2026): tamanhos-base em pt, antes de aplicar ui_scale.
    # body_pt é a fonte de corpo (antes mono 9pt), title_pt/display_pt a
    # de títulos e relógio (antes display 14pt), small_pt a de rótulos e
    # legendas (antes mono 7pt). ui_scale aqui é um alias de
    # window.ui_scale: se os dois divergirem, vale fonts.ui_scale.
    "fonts": {
        "ui_scale": 1.25,
        "body_pt": 11,
        "title_pt": 18,
        "display_pt": 18,
        "small_pt": 9,
    },
    "weather": {
        "city": "Petrópolis, RJ",
        "latitude": -22.505,
        "longitude": -43.17861,
        "timezone": "America/Sao_Paulo",
        "update_minutes": 15,
        "cache_file": "weather_cache.json",
        "rain_alert_mm": 2.0,
    },
    "markets": {
        "b3_open": "10:00",
        "b3_close": "16:55",
        "nyse_open": "09:30",
        "nyse_close": "16:00",
        "holidays": {"b3": [], "nyse": []},
    },
    "opencode": {
        "process_names": ["OpenCode.exe"],
        "storage_dir": "%USERPROFILE%\\.local\\share\\opencode",
        "workspace_dir": ".",
        "context_max_bytes": 2000000,
        "scan_max_depth": 4,
        "scan_budget_seconds": 0.6,
    },
    "monitor": {
        "refresh_seconds": 2,
        "network_max_mbps": 10,
        "top_processes": 5,
        "keep_history": 400,
        "protected_processes": [
            "system", "registry", "smss.exe", "csrss.exe", "wininit.exe",
            "services.exe", "lsass.exe", "winlogon.exe", "explorer.exe",
            "svchost.exe", "opencode.exe",
        ],
    },
    "startup": {
        "scan_hklm": False,
        "disabled_registry_key": "Software\\Microsoft\\Windows\\CurrentVersion\\RunDisabled",
        "confirm_before_toggle": True,
    },
    "hotkey": {
        "primary": "Alt+Space", "fallback": "Ctrl+Alt+Space",
        "voice": "Ctrl+Shift+V", "snapshot": "Ctrl+Shift+D",
    },
    "layout": {"seed": 7, "gap": 8, "jitter": 11, "focus_seconds": 8, "auto_shuffle_minutes": 0},
    "market": {
        "update_minutes": 5,
        "interval": "5m",
        "range": "1d",
        "cache_file": "market_cache.json",
        "symbols": [
            {"key": "ibov", "label": "IBOV", "symbol": "^BVSP"},
            {"key": "usd", "label": "USD/BRL", "symbol": "USDBRL=X"},
            {"key": "btc", "label": "BTC", "symbol": "BTC-USD"},
            {"key": "sp500", "label": "S&P500", "symbol": "^GSPC"},
        ],
    },
    "feeds": {
        "update_minutes": 10,
        "max_per_source": 4,
        "cache_file": "feeds_cache.json",
        "sources": [
            {"key": "senado", "label": "SENADO", "url": "https://www12.senado.leg.br/noticias/rss"},
            {"key": "g1", "label": "G1 POLÍTICA", "url": "https://g1.globo.com/rss/g1/politica/"},
            {"key": "infomoney", "label": "INFOMONEY", "url": "https://www.infomoney.com.br/feed/"},
        ],
    },
    "news": {
        "mode": "beehiiv",
        "rss_url": "https://rss.beehiiv.com/feeds/j9teVW9Qmi.xml",
        "update_minutes": 30,
        "max_highlights": 8,
        "summary_chars": 210,
        "cache_file": "news_cache.json",
    },
    "breaking": {
        "enabled": True,
        "update_minutes": 5,
        "window_minutes": 90,
        "urgent_minutes": 60,
        "max_items": 4,
        "cache_file": "breaking_cache.json",
        "queries": [
            {"key": "geo", "label": "GEOPOLÍTICA",
             "q": "guerra OR ucrânia OR rússia OR china OR taiwan OR israel OR "
                  "irã OR sanções OR otan OR trump OR putin OR petróleo"},
            {"key": "fin", "label": "FINANÇAS",
             "q": "juros OR Fed OR BCB OR Copom OR IPCA OR inflação OR dólar OR "
                  "câmbio OR Ibovespa OR bolsa OR Bitcoin OR dívida"},
            {"key": "leis", "label": "LEIS",
             "q": "Congresso OR Senado OR Câmara OR STF OR lei OR decreto OR PF "
                  "OR eleição OR investigação"},
        ],
    },
    "traffic": {
        "enabled": True,
        "update_minutes": 5,
        "lookback_hours": 6,
        "max_items": 3,
        "cache_file": "traffic_cache.json",
    },
    "spotify": {
        "enabled": True,
        "poll_seconds": 1,
        "allow_any_session": True,
    },
    "streamings": {
        "enabled": True,
        "update_minutes": 360,
        "limit": 5,
        "cache_file": "streamings_cache.json",
    },
    "system": {
        "refresh_seconds": 2,
        "ping_host": "1.1.1.1",
    },
    "gmail": {
        "enabled": True,
        "mailbox": "INBOX",
        "limit": 4,
        "update_minutes": 5,
        "cache_file": "gmail_cache.json",
    },
    "agenda": {
        "enabled": True,
        "days_ahead": 7,
        "limit": 6,
        "update_minutes": 15,
        "cache_file": "agenda_cache.json",
    },
    "dock": [
        {"key": "github", "label": "GITHUB", "type": "web", "url": "https://github.com"},
        {"key": "whatsapp", "label": "WHATSAPP", "type": "web", "url": "https://web.whatsapp.com"},
        {"key": "protonmail", "label": "PROTONMAIL", "type": "web", "url": "https://mail.proton.me"},
        {"key": "gmail", "label": "GMAIL", "type": "web", "url": "https://mail.google.com"},
        {"key": "spotify", "label": "SPOTIFY", "type": "web", "url": "https://open.spotify.com"},
        {"key": "gemini", "label": "GEMINI", "type": "web", "url": "https://gemini.google.com"},
        {"key": "chatgpt", "label": "CHATGPT", "type": "web", "url": "https://chatgpt.com"},
        {"key": "tradingview", "label": "TRADINGVIEW", "type": "web", "url": "https://www.tradingview.com"},
    ],
    # Mini janelas abertas automaticamente com a HUD (gaveta já expandida).
    "dock_startup": ["whatsapp", "spotify", "gmail", "protonmail"],
    "miniapps": {
        "git_dir": ".",
        "whatsapp_url": "https://web.whatsapp.com",
        "protonmail_url": "https://mail.proton.me",
        "gmail_url": "https://mail.google.com",
        "spotify_url": "https://open.spotify.com",
        "gemini_url": "https://gemini.google.com",
        "chatgpt_url": "https://chatgpt.com",
        "tradingview_url": "https://www.tradingview.com",
        "github_url": "https://github.com",
        "native": {
            "wt": {"type": "native", "label": "WINDOWS TERMINAL", "command": "wt.exe"},
            "notepad": {"type": "native", "label": "BLOCO DE NOTAS", "command": "notepad.exe"},
            "calc": {"type": "native", "label": "CALCULADORA", "command": "calc.exe"},
        },
    },
    "globe": {
        "enabled": True,
        "weight": 9,
        "focus_on_news": True,
        "focus_on_weather": True,
        "auto_expand": True,
        "init_delay_ms": 1200,
    },
    "overlay": {
        "enabled": True,
        "open_ratio": 0.82,
        "animation_ms": 240,
        "popup_ms": 3200,
        "popup_keys": [
            "VOZ", "GLOBO", "MAPA", "ALERT", "BOLSA", "NEWS", "LEIS", "CONFIG"
        ],
    },
    # Camada sci-fi top (dez/2026): tudo reversível por flag; desligar
    # "enabled" volta ao visual anterior (arcos somem, easing vira Linear
    # no fallback, ticker para). Nenhuma flag aqui instala dependência.
    "sci_fi": {
        "enabled": True,
        "globe_arcs": True,
        "arc_animate_ms": 4000,
        "overlay_easing": "OutCubic",
        "ticker_enabled": True,
        "ticker_seconds": 4,
        # Bips futuristas (Hz, ms) — só referência de config: o bip atual
        # do wake (880 Hz / 110 ms) continua onde está; nenhum áudio novo
        # é gerado por estas chaves sozinhas.
        "sound_cues": {
            "wake": [880, 110],
            "success": [1320, 90],
            "alert": [660, 180],
        },
    },
    "voice": {
        "enabled": True,
        "language": "pt-BR",
        "stt_engine": "vosk",
        # Camada voice-first (dez/2026, opt-in): stt_engine vosk|faster-whisper,
        # stt_model tiny|base|small (small ~2 GB VRAM), wake_engine
        # vosk|openwakeword (exige modelo .onnx treinado), vad_engine
        # rms|silero, tts_engine xtts|kokoro, tts_fallback kokoro|none.
        "stt_model": "small",
        "wake_engine": "vosk",
        "wake_threshold": 0.5,
        "vad_engine": "rms",
        "tts_engine": "xtts",
        "tts_fallback": "kokoro",
        "kokoro_voice": "pf_dora",
        "dictate_max_seconds": 30,
        "dictate_silence_timeout": 1.5,
        "continuous": False,
        # Uma única voz: XTTS v2 clonada no severino-voice (:8001).
        # Sem F5-TTS, edge-tts, pyttsx3 nem voz do navegador.
        "tts_url": "http://127.0.0.1:8001",
        "tts_timeout": 60,
        "ref_wav": "severino_ref.wav",
        "ref_text": "severino_ref.txt",
        "cache_enabled": True,
        "cache_max": 240,
        "phrase_chars": 170,
        "llm_url": "http://127.0.0.1:8002",
        "llm_model": "qwen2.5:3b",
        "llm_timeout": 60,
        "device_index": None,
    },
    "geo": {
        "enabled": True,
        "allow_network": True,
        "cache_file": "geo_cache.json",
    },
    "mobile": {
        "enabled": True,
        "host": "0.0.0.0",
        "port": 8765,
        "https": True,
        "allow_commands": True,
    },
}


def deep_merge(base, override):
    """Mescla dicts recursivamente sem alterar os argumentos."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class Config:
    def __init__(self, path=None):
        self.path = Path(path) if path else ROOT / "config.json"
        self.state_path = ROOT / "state.json"
        self.data = copy.deepcopy(DEFAULTS)
        if self.path.exists():
            try:
                with open(str(self.path), "r", encoding="utf-8") as handle:
                    self.data = deep_merge(self.data, json.load(handle))
            except (OSError, ValueError) as exc:
                # Config invalida nao impede a abertura: usa os padroes.
                self.data = copy.deepcopy(DEFAULTS)
                self.config_error = str(exc)
            else:
                self.config_error = None
        else:
            self.config_error = None
        self._expand_env(self.data)

    def _expand_env(self, node):
        if isinstance(node, dict):
            for key in list(node.keys()):
                node[key] = self._expand_env(node[key])
        elif isinstance(node, list):
            for index in range(len(node)):
                node[index] = self._expand_env(node[index])
        elif isinstance(node, str):
            return os.path.expandvars(node)
        return node

    def get(self, dotted, default=None):
        current = self.data
        for part in dotted.split("."):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def cache_path(self, dotted, default):
        """Caminho de cache/estado garantidamente dentro da instalação local."""
        return resolve_local(self.get(dotted, default), default) or (ROOT / default)

    def set(self, dotted, value):
        parts = dotted.split(".")
        current = self.data
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = value

    def set_voice_context(self, data):
        """Snapshot somente-leitura dos últimos dados para o assistente de voz."""
        self._voice_context = dict(data or {})

    def voice_context(self):
        return dict(getattr(self, "_voice_context", {}))

    def load_state(self):
        if not self.state_path.exists():
            return {}
        try:
            with open(str(self.state_path), "r", encoding="utf-8") as handle:
                value = json.load(handle)
                return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_state(self, state):
        try:
            with open(str(self.state_path), "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass
