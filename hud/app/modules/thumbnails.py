"""Capas de manchetes: extração de RSS/HTML e cache local isolado.

Nenhuma imagem é buscada na thread da interface: ``fetch_thumbnail`` é chamado
pelos pollers dentro da QThread. Os arquivos ficam sempre em ``state/thumbs``
via ``Config.cache_path`` e são podados por idade/quantidade.
"""

import hashlib
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (compatible; SeverinoHUD/4.0; thumbnail local)"
_URL_RE = re.compile(r"^https?://", re.I)


def _cfg(config, key, default=None):
    if config is None:
        return default
    if hasattr(config, "get"):
        try:
            value = config.get(key, default)
            if value is not default:
                return value
        except TypeError:
            pass
    current = config
    for part in str(key).split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def _valid(url):
    value = str(url or "").strip()
    return value if _URL_RE.match(value) else ""


def extract_image_url(entry, html_content=""):
    """Prioridade: media:content, media:thumbnail, enclosure, og:image, <img>."""
    data = entry if hasattr(entry, "get") else {}
    for attr in ("media_content", "media_thumbnail"):
        for media in (data.get(attr) or []):
            if not isinstance(media, dict):
                continue
            url = _valid(media.get("url") or media.get("href"))
            if url:
                return url
    enclosure = data.get("enclosure") or {}
    if isinstance(enclosure, dict):
        url = _valid(enclosure.get("url") or enclosure.get("href"))
        if url:
            return url
        if str(enclosure.get("type", "")).startswith("image/"):
            url = _valid(enclosure.get("value"))
            if url:
                return url

    soup = BeautifulSoup(str(html_content or ""), "html.parser")
    for meta in soup.find_all("meta"):
        key = str(meta.get("property") or meta.get("name") or "").lower()
        if key in ("og:image", "og:image:url", "twitter:image"):
            url = _valid(meta.get("content"))
            if url:
                return url
    for image in soup.find_all("img"):
        url = _valid(image.get("src") or image.get("data-src"))
        if url:
            return url
    return ""


def first_image_near(tag, html_content=""):
    """Primeira imagem do corpo da matéria; usada pelo parser do beehiiv."""
    if tag is not None and hasattr(tag, "find_next_siblings"):
        for sibling in tag.find_next_siblings()[:8]:
            if getattr(sibling, "name", None) in ("hr", "h1", "h2", "h5", "h6"):
                break
            images = ([sibling] if getattr(sibling, "name", None) == "img" else
                      sibling.find_all("img") if hasattr(sibling, "find_all") else [])
            for image in images:
                url = _valid(image.get("src") or image.get("data-src"))
                if url:
                    return url
    return extract_image_url(None, html_content)


def thumb_dir(config=None):
    base = config.cache_path("thumbnails.cache_dir", "thumbs") if config else None
    path = Path(base) if base is not None else Path(__file__).resolve().parents[1] / "thumbs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _prune(folder, max_files, max_age_days):
    now = time.time()
    try:
        files = [entry for entry in folder.iterdir() if entry.is_file()]
    except OSError:
        return
    for entry in files:
        try:
            if max_age_days > 0 and now - entry.stat().st_mtime > max_age_days * 86400:
                entry.unlink()
        except OSError:
            pass
    try:
        files = sorted((entry for entry in folder.iterdir() if entry.is_file()),
                       key=lambda entry: entry.stat().st_mtime)
        for entry in files[:max(0, len(files) - max(5, int(max_files)))]:
            try:
                entry.unlink()
            except OSError:
                pass
    except OSError:
        pass


def fetch_thumbnail(url, config=None, session=None):
    """Baixa a capa uma vez e devolve o caminho local; falha devolve ''."""
    url = _valid(url)
    if not url:
        return ""
    folder = thumb_dir(config)
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    if suffix not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        suffix = ".img"
    path = folder / (hashlib.sha1(url.encode("utf-8")).hexdigest()[:24] + suffix)
    if path.is_file() and path.stat().st_size > 0:
        return str(path)
    own_session = session is None
    client = session or requests.Session()
    if own_session:
        client.headers.update({"User-Agent": USER_AGENT})
    try:
        response = client.get(url, timeout=float(_cfg(config, "thumbnails.timeout_seconds", 8) or 8))
        content_type = str(response.headers.get("Content-Type", "")).lower()
        if response.status_code != 200 or not content_type.startswith("image/"):
            return ""
        content = response.content
        if not content or len(content) > 4 * 1024 * 1024:
            return ""
        path.write_bytes(content)
        _prune(folder,
               int(_cfg(config, "thumbnails.max_files", 120) or 120),
               float(_cfg(config, "thumbnails.max_age_days", 7) or 7))
        return str(path)
    except Exception:
        return ""
    finally:
        if own_session:
            client.close()
