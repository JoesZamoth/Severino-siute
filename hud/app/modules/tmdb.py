"""Top 5 em alta no Brasil via TMDB, com fallback RSS e posters locais."""

import json
import os
import re
from datetime import datetime
from urllib.parse import quote

import feedparser
import requests

from ..config import ROOT
from ..poller import Poller

TMDB_URL = "https://api.themoviedb.org/3/trending/all/day"
GOOGLE_RSS = "https://news.google.com/rss/search"
USER_AGENT = "Mozilla/5.0 (compatible; SeverinoHUD/4.0; TMDB local)"
PLATFORMS = (
    ("Netflix", ("netflix",)),
    ("Prime Video", ("prime video", "amazon prime", "primevideo")),
    ("Max", ("max", "hbo max")),
    ("Disney+", ("disney", "disney+")),
    ("Apple TV+", ("apple tv", "appletv")),
)


def _clean(value):
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _read_env_key():
    """Lê TMDB_API_KEY do ambiente ou do .env local, sem exponha o valor."""
    value = os.environ.get("TMDB_API_KEY", "").strip()
    if value:
        return value
    path = ROOT / ".env"
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r"^\s*(?:export\s+)?TMDB_API_KEY\s*=\s*(.+?)\s*$", line)
            if match:
                return match.group(1).strip().strip("'\"")
    except OSError:
        pass
    return ""


def _platform(item):
    results = (((item.get("watch_providers") or {}).get("results") or {})
               .get("BR") or {})
    names = []
    for group in ("flatrate", "rent", "buy"):
        for provider in results.get(group) or []:
            names.append(str(provider.get("name", "")).lower())
    text = " ".join(names)
    for label, hints in PLATFORMS:
        if any(hint in text for hint in hints):
            return label
    return "STREAMING"


def _poster_dir():
    path = ROOT / "state" / "posters"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return path


def _download_poster(poster_path, session, key):
    if not poster_path:
        return ""
    target = _poster_dir() / ("%s.jpg" % re.sub(r"[^A-Za-z0-9]", "", str(key))[:40])
    if target.exists() and target.stat().st_size > 1000:
        return str(target)
    try:
        response = session.get(
            "https://image.tmdb.org/t/p/w185%s" % poster_path, timeout=12)
        response.raise_for_status()
        if len(response.content) > 1000:
            target.write_bytes(response.content)
            return str(target)
    except (OSError, requests.RequestException):
        pass
    return ""


def _from_tmdb(payload, session, limit):
    items = []
    for entry in (payload.get("results") or [])[:limit]:
        media = str(entry.get("media_type", "movie"))
        title = _clean(entry.get("title") or entry.get("name") or "sem título")
        key = "%s-%s" % (media, entry.get("id", title))
        items.append({
            "title": title[:120],
            "kind": "SÉRIE" if media == "tv" else "FILME",
            "rating": float(entry.get("vote_average") or 0),
            "platform": _platform(entry),
            "poster": _download_poster(entry.get("poster_path"), session, key),
            "link": "https://www.google.com/search?q=%s" % quote(title + " assistir"),
            "source": "TMDB",
        })
    return items


def _from_rss(session, limit):
    query = ('("Netflix" OR "Prime Video" OR "HBO Max" OR "Disney+" OR "Apple TV+") '
             '(estreia OR série OR filme OR temporada) when:7d')
    response = session.get(GOOGLE_RSS, params={
        "q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419",
    }, timeout=15)
    response.raise_for_status()
    parsed = feedparser.parse(response.content)
    items = []
    for entry in parsed.entries[:limit]:
        title = _clean(entry.get("title", ""))
        source_suffix = _clean((entry.get("source") or {}).get("title", ""))
        if source_suffix and title.endswith(" - " + source_suffix):
            title = title[:-(len(source_suffix) + 3)].strip()
        platform = "STREAMING"
        upper = title.upper()
        for label, _hints in PLATFORMS:
            if label.upper() in upper:
                platform = label
                break
        items.append({
            "title": title[:120],
            "kind": "SÉRIE" if "série" in title.lower() or "temporada" in title.lower() else "FILME",
            "rating": 0.0,
            "platform": platform,
            "poster": "",
            "link": str(entry.get("link", "") or ""),
            "source": "RSS",
        })
    return items


def fetch_trending(config=None, session=None):
    limit = max(1, min(5, int(config.get("streamings.limit", 5)) if config else 5))
    own_session = session is None
    session = session or requests.Session()
    if own_session:
        session.headers.update({"User-Agent": USER_AGENT})
    try:
        key = _read_env_key()
        errors = []
        if key:
            try:
                response = session.get(TMDB_URL, params={
                    "api_key": key, "language": "pt-BR",
                    "append_to_response": "watch_providers",
                }, timeout=15)
                response.raise_for_status()
                return {
                    "ok": True, "items": _from_tmdb(response.json(), session, limit),
                    "mode": "tmdb", "updated": datetime.now().strftime("%H:%M:%S"),
                    "cached": False, "errors": errors,
                }
            except Exception as exc:
                errors.append("TMDB: " + type(exc).__name__)
        try:
            return {
                "ok": True, "items": _from_rss(session, limit), "mode": "rss",
                "updated": datetime.now().strftime("%H:%M:%S"),
                "cached": False, "errors": errors,
            }
        except Exception as exc:
            errors.append("RSS: " + type(exc).__name__)
            raise RuntimeError("; ".join(errors) or "TMDB/RSS indisponíveis")
    finally:
        if own_session:
            session.close()


def cache_path(config=None):
    if config and hasattr(config, "cache_path"):
        return config.cache_path("streamings.cache_file", "streamings_cache.json")
    return ROOT / "streamings_cache.json"


def load_cache(config=None):
    try:
        with open(str(cache_path(config)), "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) and "items" in value else None
    except (OSError, ValueError):
        return None


def save_cache(config, data):
    try:
        with open(str(cache_path(config)), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


class StreamingsPoller(Poller):
    """Atualiza o Top 5 a cada 6 horas; usa cache quando não há rede."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._cache = load_cache(config)

    def poll(self):
        try:
            result = fetch_trending(self.config, self.session)
            self._cache = result
            save_cache(self.config, result)
            return result
        except Exception as exc:
            if self._cache:
                stale = dict(self._cache)
                stale.update({"cached": True, "error": "sem rede: " + type(exc).__name__})
                return stale
            return {"ok": False, "items": [], "cached": True,
                    "error": "streamings: " + str(exc)[:120],
                    "updated": datetime.now().strftime("%H:%M:%S")}
