"""RSS público (Senado, G1, InfoMoney) e edição The News (demo ou RSS configurável)."""

import html
import json
import re
import time
from datetime import datetime
from pathlib import Path

import feedparser
import requests

from ..config import ROOT
from ..poller import Poller
from ..widgets.tactical_map import DEMO_NODES
from . import beehiiv_news

DEFAULT_SOURCES = (
    {"key": "senado", "label": "SENADO", "url": "https://www12.senado.leg.br/noticias/rss"},
    {"key": "g1", "label": "G1 POLÍTICA", "url": "https://g1.globo.com/rss/g1/politica/"},
    {"key": "infomoney", "label": "INFOMONEY", "url": "https://www.infomoney.com.br/feed/"},
)

COUNTRY_HINTS = (
    ("BR", "Brasil", "Brasília", -15.79, -47.88,
     ("brasil", "brasilia", "congresso", "senado", "camara", "governo", "ibov", "b3", "real")),
    ("US", "Estados Unidos", "Washington", 38.91, -77.04,
     ("estados unidos", "eua", "washington", "fed", "federale", "dolar", "nasdaq", "wall street")),
    ("GB", "Reino Unido", "Londres", 51.51, -0.13,
     ("reino unido", "londres", "inglaterra", "brexit", "libra")),
    ("JP", "Japão", "Tóquio", 35.68, 139.69,
     ("japao", "japão", "toquio", "tóquio", "iene", "yen")),
    ("DE", "Alemanha", "Berlim", 52.52, 13.40,
     ("alemanha", "berlim", "euro", "ue ")),
    ("CN", "China", "Pequim", 39.90, 116.41,
     ("china", "pequim", "pequím", "yuan")),
    ("AR", "Argentina", "Buenos Aires", -34.60, -58.38,
     ("argentina", "buenos aires", "peso")),
)


def _clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return " ".join(text.split())


def nodes_from_items(items):
    """Infere um nó geográfico para cada manchete; Brasil é o fallback."""
    nodes = []
    for item in (items or [])[:12]:
        text = ("%s %s" % (item.get("title", ""), item.get("source", ""))).lower()
        code, country, city, lat, lon, _hints = COUNTRY_HINTS[0]
        for candidate in COUNTRY_HINTS:
            if any(hint in text for hint in candidate[5]):
                code, country, city, lat, lon, _hints = candidate
                break
        nodes.append({
            "code": code, "country": country, "city": city,
            "lat": lat, "lon": lon,
            "title": _clean(item.get("title", ""))[:120],
        })
    return nodes


def _read_feed(url, label, limit, session):
    response = session.get(url, timeout=15)
    response.raise_for_status()
    parsed = feedparser.parse(response.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError("RSS inválido")
    items = []
    for entry in parsed.entries[:limit]:
        published = entry.get("published", "") or ""
        if not published and entry.get("published_parsed"):
            published = time.strftime("%d/%m %H:%M", entry["published_parsed"])
        items.append({
            "source": label,
            "title": _clean(entry.get("title", "sem título"))[:140],
            "link": str(entry.get("link", "")),
            "published": _clean(published)[:24],
        })
    return items


class FeedPoller(Poller):
    """Leis e política: várias RSS públicas em um único worker."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.cache_path = config.cache_path("feeds.cache_file", "feeds_cache.json")
        self._cache = None
        try:
            with open(str(self.cache_path), "r", encoding="utf-8") as handle:
                value = json.load(handle)
            if isinstance(value, dict) and value.get("items"):
                self._cache = value
        except (OSError, ValueError):
            pass
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (SeverinoHUD/2.0)"})

    def poll(self):
        limit = max(1, int(self.config.get("feeds.max_per_source", 4)))
        items = []
        errors = []
        sources = self.config.get("feeds.sources", DEFAULT_SOURCES) or DEFAULT_SOURCES
        for source in sources:
            try:
                items.extend(_read_feed(source.get("url", ""), source.get("label", "RSS"), limit, self.session))
            except Exception as exc:
                errors.append("%s: %s" % (source.get("label", "RSS"), type(exc).__name__))
        if items:
            result = {
                "ok": True, "items": items, "errors": errors,
                "updated": datetime.now().strftime("%H:%M:%S"), "cached": False,
            }
            self._cache = result
            try:
                with open(str(self.cache_path), "w", encoding="utf-8") as handle:
                    json.dump(result, handle, ensure_ascii=False, indent=2)
            except OSError:
                pass
            return result
        if self._cache:
            stale = dict(self._cache)
            stale["cached"] = True
            stale["error"] = "sem rede: " + "; ".join(errors)
            return stale
        return {"ok": False, "items": [], "error": "RSS indisponível: " + ("; ".join(errors) or "sem dados")}


class TheNewsPoller(Poller):
    """Edição diária do the news via RSS beehiiv (padrão: 30 minutos)."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.mode = str(config.get("news.mode", "beehiiv")).lower()
        self.url = str(config.get(
            "news.rss_url", beehiiv_news.DEFAULT_FEED) or "")
        self.cache_path = config.cache_path("news.cache_file", "news_cache.json")
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (SeverinoHUD/2.0)"})
        self._cache = beehiiv_news.load_cache(config)
        if self._cache is None:
            try:
                with open(str(self.cache_path), "r", encoding="utf-8") as handle:
                    value = json.load(handle)
                if isinstance(value, dict) and (value.get("items") or value.get("nodes")):
                    self._cache = value
            except (OSError, ValueError):
                pass

    def _demo(self):
        items = []
        nodes = []
        for node in DEMO_NODES:
            entry = dict(node)
            entry["source"] = "%s · %s" % (node["code"], node["city"])
            entry["published"] = "demo"
            items.append(entry)
            nodes.append(dict(node))
        return {
            "ok": True, "demo": True, "items": items, "nodes": nodes,
            "updated": datetime.now().strftime("%H:%M:%S"),
        }

    def _beehiiv(self):
        result = beehiiv_news.fetch_edition(self.config, self.session)
        items = list(result.get("items") or [])
        result["nodes"] = nodes_from_items(items)
        beehiiv_news.save_cache(self.config, result)
        self._cache = result
        return result

    def _cached(self, exc):
        cached = self._cache or beehiiv_news.load_cache(self.config)
        if not cached:
            return {"ok": False, "demo": False, "items": [],
                    "error": "The News beehiiv: " + str(exc)[:120]}
        result = dict(cached)
        items = list(result.get("items") or [])
        result.update({
            "ok": True, "demo": False, "items": items,
            "nodes": result.get("nodes") or nodes_from_items(items),
            "cached": True, "error": "sem rede: " + type(exc).__name__,
        })
        self._cache = result
        return result

    def poll(self):
        use_beehiiv = (self.mode == "beehiiv" or
                       ("beehiiv" in self.url and self.mode != "demo"))
        if use_beehiiv:
            try:
                return self._beehiiv()
            except Exception as exc:
                return self._cached(exc)
        if self.mode != "rss" or not self.url:
            return self._demo()
        try:
            items = _read_feed(self.url, "THE NEWS", 12, self.session)
            if not items:
                raise ValueError("RSS vazia")
            result = {
                "ok": True, "demo": False, "items": items,
                "nodes": nodes_from_items(items),
                "updated": datetime.now().strftime("%H:%M:%S"),
            }
            self._cache = result
            try:
                with open(str(self.cache_path), "w", encoding="utf-8") as handle:
                    json.dump(result, handle, ensure_ascii=False, indent=2)
            except OSError:
                pass
            return result
        except Exception as exc:
            return self._cached(exc)
