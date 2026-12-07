"""Manchetes bomba dos últimos minutos: geopolítica, finanças e leis.

Fonte pública: Google News RSS (sem chave). O módulo cruza três consultas,
descarta material antigo/generic e devolve apenas itens com sinal de impacto,
ordenados por relevância e idade. Toda a leitura acontece na QThread do
poller; nada aqui toca a interface.
"""

import json
import re
from datetime import datetime, timedelta, timezone

import feedparser
import requests

from ..config import ROOT
from ..poller import Poller

GOOGLE_RSS = "https://news.google.com/rss/search"
USER_AGENT = "Mozilla/5.0 (compatible; SeverinoHUD/4.0; RSS local)"

DEFAULT_QUERIES = (
    {"key": "geo", "label": "GEOPOLÍTICA",
     "q": "guerra OR ucrânia OR rússia OR china OR taiwan OR israel OR "
          "irã OR sanções OR otan OR trump OR putin OR petróleo"},
    {"key": "fin", "label": "FINANÇAS",
     "q": "juros OR Fed OR BCB OR Copom OR IPCA OR inflação OR dólar OR "
          "câmbio OR Ibovespa OR bolsa OR Bitcoin OR dívida"},
    {"key": "leis", "label": "LEIS",
     "q": "Congresso OR Senado OR Câmara OR STF OR lei OR decreto OR PF "
          "OR eleição OR investigação"},
)

KEYWORDS = {
    "geo": (
        ("guerra", 3), ("ucrânia", 3), ("ucrania", 3), ("rússia", 3),
        ("russia", 3), ("china", 2), ("taiwan", 3), ("israel", 3),
        ("hamas", 3), ("irã", 3), ("ira", 1), ("sanção", 3), ("sancao", 3),
        ("sanções", 3), ("sancoes", 3), ("otan", 3), ("nato", 3),
        ("putin", 3), ("trump", 2), ("petróleo", 2), ("petroleo", 2),
        ("tarifa", 2), ("embargo", 3), ("ataque", 3), ("míssil", 3),
        ("missil", 3), ("fronteira", 2), ("cúpula", 2), ("cupula", 2),
        ("geopolítica", 3), ("geopolitica", 3), ("eua", 1),
    ),
    "fin": (
        ("juros", 3), ("fed", 3), ("bcb", 3), ("copom", 3), ("ipca", 3),
        ("inflação", 2), ("inflacao", 2), ("dólar", 2), ("dolar", 2),
        ("câmbio", 2), ("cambio", 2), ("ibovespa", 3), ("ibov", 3),
        ("bolsa", 2), ("ações", 2), ("acoes", 2), ("bitcoin", 2),
        ("cripto", 2), ("dívida", 2), ("divida", 2), ("déficit", 2),
        ("deficit", 2), ("rating", 3), ("fitch", 3), ("moody", 3),
        ("tesouro", 2), ("mercado", 1), ("petrobras", 2), ("vale", 1),
    ),
    "leis": (
        ("congresso", 3), ("senado", 3), ("câmara", 3), ("camara", 3),
        ("stf", 3), ("tse", 2), ("lei", 2), ("decreto", 3), ("medida provisória", 3),
        ("mp", 1), ("pf", 2), ("procuradoria", 2), ("eleição", 2),
        ("eleicao", 2), ("investigação", 2), ("investigacao", 2),
        ("prisão", 3), ("prisao", 3), ("condenação", 3), ("condenacao", 3),
    ),
}

IMPACT = (
    "ataque", "morte", "mortes", "crise", "emergência", "emergencia",
    "rombo", "fraude", "queda", "disparada", "recorde", "alerta",
    "greve", "paralisação", "paralisacao", "rompimento", "ameaça",
    "ameaca", "urgente", "última hora", "ultima hora",
)

SKIP = re.compile(
    r"siga ao vivo|acompanhe ao vivo|enfoque -|veja mais|saiba mais|"
    r"resumo do dia|podcast|assine|newsletter|clique aqui|"
    r"informações financeiras|informacoes financeiras|^notícias|^noticias",
    re.I,
)


def _clean(value):
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _published_datetime(entry):
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
    return None


def _score(text, category, minutes):
    lower = text.lower()
    score = 0
    for term, weight in KEYWORDS.get(category, ()):
        if term in lower:
            score += weight
    for term in IMPACT:
        if term in lower:
            score += 2
    if minutes is not None:
        if minutes <= 10:
            score += 5
        elif minutes <= 30:
            score += 3
        elif minutes <= 60:
            score += 1
    return score


def _entry_to_item(entry, spec, now, window_minutes):
    raw_title = _clean(entry.get("title", ""))
    if len(raw_title) < 18 or SKIP.search(raw_title):
        return None
    source = _clean((entry.get("source") or {}).get("title", ""))
    if not source and " - " in raw_title:
        source = raw_title.rsplit(" - ", 1)[-1]
    title = raw_title
    if source and title.endswith(" - " + source):
        title = title[:-(len(source) + 3)].strip()

    published = _published_datetime(entry)
    minutes = None
    if published is not None:
        delta = now - published
        minutes = max(0, int(delta.total_seconds() / 60.0))
        if minutes > window_minutes:
            return None

    category = str(spec.get("key", "geral"))
    label = str(spec.get("label", category.upper()))
    score = _score("%s %s" % (title, source), category, minutes)
    if score < 4:
        return None
    display_time = published.astimezone().strftime("%H:%M") if published else _clean(
        entry.get("published", ""))[:16]
    return {
        "category": category,
        "label": label,
        "source": source or "GOOGLE NEWS",
        "title": title[:150],
        "summary": _clean(entry.get("summary", ""))[:240],
        "link": str(entry.get("link", "") or ""),
        "published": display_time,
        "minutes_ago": minutes,
        "score": score,
        "bomb": score >= 8,
    }


def fetch_breaking(config=None, session=None):
    """Busca e ranqueia as manchetes recentes. Pode ser chamado sem QApplication."""
    queries = (config.get("breaking.queries", DEFAULT_QUERIES)
               if config else DEFAULT_QUERIES) or DEFAULT_QUERIES
    window = max(5, int(config.get("breaking.window_minutes", 90))) if config else 90
    limit = max(1, int(config.get("breaking.max_items", 4))) if config else 4
    now = datetime.now(timezone.utc)

    own_session = session is None
    session = session or requests.Session()
    if own_session:
        session.headers.update({"User-Agent": USER_AGENT})

    items = []
    seen = set()
    errors = []
    successes = 0
    try:
        for spec in queries:
            query = "%s when:1h" % str(spec.get("q", "")).strip()
            try:
                response = session.get(GOOGLE_RSS, params={
                    "q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419",
                }, timeout=15)
                response.raise_for_status()
                parsed = feedparser.parse(response.content)
                successes += 1
            except Exception as exc:
                errors.append("%s: %s" % (spec.get("label", "RSS"), type(exc).__name__))
                continue
            for entry in parsed.entries[:18]:
                item = _entry_to_item(entry, spec, now, window)
                if item is None:
                    continue
                key = re.sub(r"[^a-z0-9]", "", item["title"].lower())[:90]
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
        if not successes:
            raise RuntimeError("RSS indisponível: " + ("; ".join(errors) or "sem resposta"))
        items.sort(key=lambda item: (
            item.get("score", 0), -(item.get("minutes_ago") or 999)), reverse=True)
        return {
            "ok": bool(items),
            "items": items[:limit],
            "updated": datetime.now().strftime("%H:%M:%S"),
            "window_minutes": window,
            "errors": errors,
            "cached": False,
        }
    finally:
        if own_session:
            session.close()


def cache_path(config=None):
    if config and hasattr(config, "cache_path"):
        return config.cache_path("breaking.cache_file", "breaking_cache.json")
    return ROOT / "breaking_cache.json"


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


class BreakingNewsPoller(Poller):
    """Worker das manchetes bomba; roda na mesma threads dos outros pollers."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.cache_path = cache_path(config)
        self._cache = load_cache(config)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    def poll(self):
        try:
            result = fetch_breaking(self.config, self.session)
            self._cache = result
            save_cache(self.config, result)
            return result
        except Exception as exc:
            if self._cache:
                stale = dict(self._cache)
                stale.update({
                    "cached": True,
                    "error": "sem rede: " + type(exc).__name__,
                    "updated": stale.get("updated", "—"),
                })
                return stale
            return {
                "ok": False, "items": [], "cached": True,
                "error": "manchetes recentes: " + str(exc)[:120],
                "updated": datetime.now().strftime("%H:%M:%S"),
            }
