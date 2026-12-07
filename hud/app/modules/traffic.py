"""Alertas de trânsito em Petrópolis/BR-040 via Google News RSS (sem chave)."""

import json
from datetime import datetime, timedelta, timezone

import feedparser
import requests

from ..config import ROOT
from ..poller import Poller

GOOGLE_RSS = "https://news.google.com/rss/search"
USER_AGENT = "Mozilla/5.0 (compatible; SeverinoHUD/4.0; RSS local)"
BASE_QUERY = '"BR-040 Petrópolis" OR "trânsito Petrópolis"'

KEYWORDS = {
    "NEBLINA": ("neblina", "nevoeiro", "cerração", "baixa visibilidade"),
    "RETENÇÃO": ("retenção", "retencao", "fila", "congestionamento", "trânsito lento"),
    "INTERDIÇÃO": ("interdição", "interdicao", "bloqueio", "fechamento", "desvio"),
    "ACIDENTE": ("acidente", "colisão", "colisao", "capotamento", "ocorrência"),
    "SERRA": ("serra", "petros", "br-040", "br 040", "quitandinha"),
}


def _clean(value):
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _published(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
    return None


def _category(text):
    lower = text.lower()
    for label, terms in KEYWORDS.items():
        if any(term in lower for term in terms):
            return label
    return ""


def fetch_traffic(config=None, session=None):
    """Busca ocorrências recentes e devolve no formato dos cards."""
    hours = max(1, int(config.get("traffic.lookback_hours", 6))) if config else 6
    limit = max(1, int(config.get("traffic.max_items", 3))) if config else 3
    now = datetime.now(timezone.utc)
    query = "%s when:%dh" % (BASE_QUERY, hours)

    own_session = session is None
    session = session or requests.Session()
    if own_session:
        session.headers.update({"User-Agent": USER_AGENT})
    try:
        response = session.get(GOOGLE_RSS, params={
            "q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419",
        }, timeout=15)
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        items = []
        seen = set()
        for entry in parsed.entries[:30]:
            title = _clean(entry.get("title", ""))
            if len(title) < 15:
                continue
            source = _clean((entry.get("source") or {}).get("title", ""))
            if source and title.endswith(" - " + source):
                title = title[:-(len(source) + 3)].strip()
            category = _category("%s %s" % (title, source))
            if not category:
                continue
            published = _published(entry)
            minutes = None
            if published is not None:
                minutes = max(0, int((now - published).total_seconds() / 60.0))
                if minutes > hours * 60:
                    continue
            key = "".join(char for char in title.lower() if char.isalnum())[:80]
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "category": category,
                "source": source or "GOOGLE NEWS",
                "title": title[:140],
                "link": str(entry.get("link", "") or ""),
                "published": published.astimezone().strftime("%H:%M") if published else "—",
                "minutes_ago": minutes,
            })
        items.sort(key=lambda item: (-(item.get("minutes_ago") or 0), item["title"]))
        return {
            "ok": bool(items),
            "items": items[:limit],
            "updated": datetime.now().strftime("%H:%M:%S"),
            "cached": False,
        }
    finally:
        if own_session:
            session.close()


def cache_path(config=None):
    if config and hasattr(config, "cache_path"):
        return config.cache_path("traffic.cache_file", "traffic_cache.json")
    return ROOT / "traffic_cache.json"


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


class TrafficPoller(Poller):
    """Worker dos alertas de trânsito da Serra."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self._cache = load_cache(config)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    def poll(self):
        try:
            result = fetch_traffic(self.config, self.session)
            self._cache = result
            save_cache(self.config, result)
            return result
        except Exception as exc:
            if self._cache:
                stale = dict(self._cache)
                stale.update({"cached": True, "error": "sem rede: " + type(exc).__name__})
                return stale
            return {"ok": False, "items": [], "cached": True,
                    "error": "trânsito: " + str(exc)[:120],
                    "updated": datetime.now().strftime("%H:%M:%S")}
