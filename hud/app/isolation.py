"""Isolamento da instalação local do S.E.V.E.R.I.N.O.

Esta cópia é autônoma: configuração, caches, estado, travamento de instância,
fonte de dados e autostart ficam todos dentro da própria raiz. Nada aqui lê ou
modifica uma versão empresarial/ERP — inclusive entradas de inicialização de
outras instalações do S.E.V.E.R.I.N.O. são preservadas.
"""

import os
import re
from pathlib import Path

LOCAL_ROOT = Path(__file__).resolve().parent.parent
APP_ID = "severino-hud-local"
APP_NAME = "S.E.V.E.R.I.N.O. HUD LOCAL"
LOCK_FILE = LOCAL_ROOT / ("." + APP_ID + ".lock")

# Voz clonada: perfil e cache ficam dentro da raiz da instalação, nunca no ERP
# ou em diretórios de outras instalações do S.E.V.E.R.I.N.O.
VOICE_PROFILE_DIR = LOCAL_ROOT / "state" / "voice_profile"
VOICE_CACHE_DIR = LOCAL_ROOT / "state" / "voice_cache"
VOICE_MODEL_DIR = LOCAL_ROOT / "state" / "f5_cache"

RUNTIME_FILES = (
    "config.json", "state.json", "weather_cache.json", "market_cache.json",
    "feeds_cache.json", "news_cache.json", "breaking_cache.json",
    "traffic_cache.json", "streamings_cache.json", "tasks.json",
    "gmail_cache.json", "agenda_cache.json", "geo_cache.json",
    "hud_screen.json",
    "state/voice_profile/severino_ref.wav", "state/voice_profile/severino_ref.txt",
)


def is_local_path(path):
    """True somente quando o caminho está dentro da raiz desta instalação."""
    if not path:
        return False
    try:
        target = Path(os.path.expandvars(os.path.expanduser(str(path)))).resolve()
        return target == LOCAL_ROOT or LOCAL_ROOT in target.parents
    except (OSError, ValueError):
        return False


def resolve_local(name, default=None):
    """Resolve arquivos de estado/cache sempre dentro da raiz local."""
    value = str(name or default or "").strip()
    if not value:
        return None
    candidate = Path(os.path.expandvars(os.path.expanduser(value)))
    if not candidate.is_absolute():
        if is_foreign_app_path(value):
            return None
        candidate = LOCAL_ROOT / candidate
    try:
        candidate = candidate.resolve()
    except (OSError, ValueError):
        return None
    return candidate if is_local_path(candidate) else None


def is_foreign_app_path(path):
    """Bloqueia caminhos explícitos de outras instalações/área empresarial."""
    value = str(path or "").replace("/", "\\").lower()
    if not value:
        return False
    return any(marker in value for marker in (
        "\\empresa\\", "desktop", "severino-desktop", "severino_winforms", "\\erp\\",
    ))


def is_foreign_severino(command):
    """Detecta uma outra instalação do S.E.V.E.R.I.N.O. fora desta raiz."""
    value = str(command or "")
    if "severino" not in value.lower():
        return False
    if str(LOCAL_ROOT).lower() in value.lower():
        return False
    candidates = re.findall(r'"([^"]+)"', value)
    candidates += re.findall(r"[A-Za-z]:\\[^\"\s]+", value)
    return not any(is_local_path(item) for item in candidates)


def runtime_files():
    return [str(LOCAL_ROOT / name) for name in RUNTIME_FILES]


def voice_profile_dir():
    """Pasta isolada com severino_ref.wav / severino_ref.txt (ou checkpoint)."""
    VOICE_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return VOICE_PROFILE_DIR


def voice_cache_dir():
    """Cache em disco das frases já sintetizadas (hash do texto limpo)."""
    VOICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return VOICE_CACHE_DIR


def voice_model_dir():
    """Checkpoints/vocoder baixados ficam contidos nesta instalação."""
    VOICE_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    return VOICE_MODEL_DIR


_PROFILES = {}

# Identidade de Chrome desktop: WhatsApp Web e serviços com 2FA bloqueiam
# user-agents de "embedded browser". Uma versão atual evita o aviso de
# navegador desatualizado; cookies ficam em state/webprofile (abaixo).
WEB_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


def web_profile(parent=None):
    """Perfil WebEngine exclusivo desta instalação (cookies e cache na raiz)."""
    from PySide6.QtWebEngineCore import QWebEngineProfile

    existing = _PROFILES.get(APP_ID)
    if existing is not None:
        return existing
    storage = LOCAL_ROOT / "state" / "webprofile"
    cache = LOCAL_ROOT / "state" / "webcache"
    storage.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    profile = QWebEngineProfile(APP_ID, parent)
    profile.setPersistentCookiesPolicy(QWebEngineProfile.AllowPersistentCookies)
    profile.setPersistentStoragePath(str(storage))
    profile.setCachePath(str(cache))
    # Sites com login/2FA não bloqueiam um user-agent de embedded/WebEngine e
    # os cookies continuam isolados na raiz da instalação.
    try:
        profile.setHttpUserAgent(WEB_USER_AGENT)
    except Exception:
        pass
    _PROFILES[APP_ID] = profile
    return profile


def describe():
    return [
        "INSTALAÇÃO %s" % APP_ID,
        "RAIZ %s" % LOCAL_ROOT,
        "CONFIG/CACHE/ESTADO %s" % ("LOCAIS" if all(
            is_local_path(LOCAL_ROOT / name) for name in RUNTIME_FILES) else "MISTOS"),
        "WEBPROFILE/COOKIES %s" % (LOCAL_ROOT / "state" / "webprofile"),
        "PERFIL DE VOZ %s" % VOICE_PROFILE_DIR,
        "CACHE DE VOZ %s" % VOICE_CACHE_DIR,
        "ERP/ROTAS/TABELAS NÃO UTILIZADOS",
        "OUTRAS INSTALAÇÕES PRESERVADAS",
    ]
