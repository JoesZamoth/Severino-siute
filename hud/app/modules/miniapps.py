"""Mini-apps: abertura explícita no navegador/console local, sem WebEngine."""

import os
import re
import subprocess
import unicodedata
import webbrowser

from ..config import ROOT

DEFAULT_URLS = {
    "whatsapp": "https://web.whatsapp.com",
    "protonmail": "https://mail.proton.me",
    "spotify": "https://open.spotify.com",
    "gemini": "https://gemini.google.com",
    "chatgpt": "https://chatgpt.com",
    "tradingview": "https://www.tradingview.com",
    "github": "https://github.com",
}

ALIASES = {
    "IA / CHAT": "gemini",
    "IA": "gemini",
    "CHAT": "gemini",
    "GEMINI": "gemini",
    "CHATGPT": "chatgpt",
    "CHAT GPT": "chatgpt",
    "GPT": "chatgpt",
    "TRADINGVIEW": "tradingview",
    "TRADING VIEW": "tradingview",
    "TERMINAL": "terminal",
    "PROMPT": "terminal",
    "CMD": "terminal",
    "GIT": "git",
    "GITHUB": "github",
}

# "git" sozinho é o GitHub (como em "mostra o git"); o console só entra quando
# a frase diz explicitamente "git status". Todos usam limites de palavra.
APP_HINTS = (
    (("windows terminal", "wt"), "wt"),
    (("bloco de notas", "notepad"), "notepad"),
    (("calculadora", "calc"), "calc"),
    (("terminal", "prompt", "cmd"), "terminal"),
    (("git status",), "git"),
    (("github", "git hub", "git"), "github"),
    (("chatgpt", "chat gpt", "gpt"), "chatgpt"),
    (("tradingview", "trading view", "grafico da bolsa"), "tradingview"),
    (("whatsapp", "zap", "whats"), "whatsapp"),
    (("protonmail", "proton mail", "proton"), "protonmail"),
    (("gmail", "g mail"), "gmail"),
    (("spotify",), "spotify"),
    (("gemini",), "gemini"),
)


def norm_app(text):
    value = unicodedata.normalize("NFKD", str(text or ""))
    value = "".join(char for char in value if not unicodedata.combining(char)).lower()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def match_app(text):
    """Resolve 'bota o github na tela' / 'mostra o git' para a chave do dock."""
    value = norm_app(text)
    for hints, key in APP_HINTS:
        for hint in hints:
            if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(norm_app(hint)), value):
                return key
    return ""


def app_for_voice(text):
    """Compatível com chamadores antigos; agora aceita qualquer verbo de controle."""
    return match_app(text)


def _config_get(config, key, default=None):
    if config is None:
        return default
    try:
        return config.get(key, default)
    except Exception:
        return default


def dock_apps(config=None):
    """Apps declarados no array ``dock`` do config.json (web por padrão).

    Entradas inválidas são ignoradas; o chamador pode usar ``DOCK_APPS`` como
    fallback quando a config não trouxer o array. Mantemos ``key`` em minúsculas
    para casar com dock, voz e mobile sem normalização dupla.
    """
    raw = _config_get(config, "dock", []) or []
    if not isinstance(raw, list):
        return []
    result = []
    seen = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key", "")).strip().lower()
        kind = str(entry.get("type", "web")).strip().lower() or "web"
        url = str(entry.get("url", "")).strip()
        if not key or key in seen:
            continue
        if kind == "web" and not url:
            continue
        seen.add(key)
        result.append({
            "key": key,
            "label": str(entry.get("label", "") or key.upper()).strip(),
            "type": kind,
            "url": url,
        })
    return result


def dock_web_url(config, key):
    """URL do app web no array do dock; '' se não estiver declarado."""
    wanted = str(key or "").strip().lower()
    for entry in dock_apps(config):
        if entry["key"] == wanted and entry["type"] == "web":
            return entry["url"]
    return ""


def native_apps(config=None):
    """Apps declarados como ``type: native`` em config.json."""
    raw = _config_get(config, "miniapps.native", {}) or {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): value for key, value in raw.items()
        if isinstance(value, dict)
        and str(value.get("type", "")).strip().lower() == "native"
        and str(value.get("command", "")).strip()
    }


def native_keys(config=None):
    return list(native_apps(config))


def native_command(config, key):
    entry = native_apps(config).get(str(key or "").strip().lower()) or {}
    return str(entry.get("command", "") or "").strip()


def native_label(config, key):
    entry = native_apps(config).get(str(key or "").strip().lower()) or {}
    return str(entry.get("label", "") or str(key).upper()).strip()


def launch(key, config=None, bus=None):
    """Abre um mini-app por ação do usuário. Devolve (ok, mensagem)."""
    name = str(key or "").strip().upper()
    app = ALIASES.get(name, name.lower().replace(" ", "_"))
    try:
        if app in native_apps(config):
            subprocess.Popen(native_command(config, app))
        elif app == "terminal":
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen(["cmd.exe"], cwd=str(ROOT), creationflags=flags)
        elif app == "git":
            directory = os.path.expandvars(str(
                _config_get(config, "miniapps.git_dir", ".") or "."))
            if not os.path.isabs(directory):
                directory = str(ROOT / directory)
            if not os.path.isdir(directory):
                directory = str(ROOT)
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen(["cmd.exe", "/k", "git status"], cwd=directory, creationflags=flags)
        else:
            url = (dock_web_url(config, app)
                   or _config_get(config, "miniapps.%s_url" % app, "")
                   or DEFAULT_URLS.get(app, ""))
            if not url:
                message = "mini-app %s sem URL configurada" % name
                if bus:
                    bus.post("APP", message, "warn")
                return False, message
            webbrowser.open(str(url), new=2)
        message = "mini-app %s aberto" % name
        if bus:
            bus.post("APP", message, "ok")
        return True, message
    except Exception as exc:
        message = "falha ao abrir %s: %s" % (name, type(exc).__name__)
        if bus:
            bus.post("APP", message, "warn")
        return False, message
