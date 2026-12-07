"""Geolocalização leve e determinística para manchetes, voz e globo.

Dicionário local primeiro; Nominatim é opcional e nunca roda na thread da UI.
Quando nada é reconhecido, o lugar de referência é Petrópolis-RJ
(configurável em ``weather.latitude``/``weather.longitude``).

Este é o módulo canônico. ``app.services.geo_resolver`` reexporta estas
funções para manter os imports antigos do VoiceAssistant compatíveis.
"""

import json
import re
import time
import unicodedata
from datetime import datetime

import requests

from .config import ROOT
from .isolation import resolve_local

CACHE_FILE = ROOT / "geo_cache.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "SeverinoHUD/4.0 (HUD local, sem servidor; uso pessoal)"
MIN_INTERVAL = 1.1  # política do Nominatim: no máximo 1 requisição/s

HOME = {
    "name": "Petrópolis",
    "label": "Petrópolis, RJ",
    "city": "Petrópolis",
    "country": "Brasil",
    "code": "BR",
    "lat": -22.505,
    "lon": -43.178,
    "source": "fallback",
    "query": "",
}


def normalize(text):
    value = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(char for char in value if not unicodedata.combining(char)).lower()


# nome canônico -> (lat, lon, aliases). Cobre país, capital e região citada em
# manchetes sem depender de rede. Ordem dos aliases é irrelevante: o mais
# específico vence por comprimento.
PLACES = (
    ("Petrópolis", -22.505, -43.1786,
     ("petropolis", "petropólis", "serra", "serra fluminense", "br-040", "br 040")),
    ("Brasília", -15.7939, -47.8828,
     ("brasilia", "brasília", "brasil", "df", "distrito federal", "congresso", "senado")),
    ("São Paulo", -23.5505, -46.6333, ("sao paulo", "são paulo", "sp", "b3")),
    ("Rio de Janeiro", -22.9068, -43.1729, ("rio de janeiro", "rio", "rj")),
    ("Belo Horizonte", -19.9167, -43.9345, ("belo horizonte", "bh")),
    ("Porto Alegre", -30.0346, -51.2177, ("porto alegre", "poa")),
    ("Curitiba", -25.4284, -49.2733, ("curitiba",)),
    ("Florianópolis", -27.5949, -48.5482, ("florianopolis", "florianópolis")),
    ("Salvador", -12.9777, -38.5016, ("salvador", "bahia")),
    ("Fortaleza", -3.7319, -38.5267, ("fortaleza", "ceara", "ceará")),
    ("Recife", -8.0476, -34.8770, ("recife", "pernambuco")),
    ("Manaus", -3.1190, -60.0217, ("manaus", "amazonas", "amazônia")),
    ("Nova York", 40.7128, -74.0060, ("nova york", "new york", "nyc", "manhattan", "onu")),
    ("Washington", 38.9072, -77.0369, ("washington", "estados unidos", "eua", "wall street")),
    ("Bruxelas", 50.8503, 4.3517, ("bruxelas", "brussels", "otan", "nato", "ue", "união europeia")),
    ("Londres", 51.5074, -0.1278, ("londres", "london", "reino unido", "inglaterra")),
    ("Tóquio", 35.6762, 139.6503, ("toquio", "tokio", "tóquio", "tokyo", "japao", "japão")),
    ("Berlim", 52.5200, 13.4050, ("berlim", "berlin", "alemanha")),
    ("Paris", 48.8566, 2.3522, ("paris", "franca", "frança")),
    ("Lisboa", 38.7223, -9.1393, ("lisboa", "lisbon", "portugal")),
    ("Madrid", 40.4168, -3.7038, ("madrid", "espanha")),
    ("Ceuta", 35.8894, -5.3192, ("ceuta",)),
    ("Roma", 41.9028, 12.4964, ("roma", "rome", "italia", "itália")),
    ("Moscou", 55.7558, 37.6173, ("moscou", "moscow", "russia", "rússia", "putin")),
    ("Kiev", 50.4501, 30.5234, ("kiev", "kyiv", "ucrania", "ucrânia")),
    ("Pequim", 39.9042, 116.4074, ("pequim", "pequím", "beijing", "china", "yuan")),
    ("Taipei", 25.0330, 121.5654, ("taipei", "taiwan", "formosa")),
    ("Nova Delhi", 28.6139, 77.2090, ("nova delhi", "new delhi", "delhi", "india", "índia")),
    ("Seul", 37.5665, 126.9780, ("seul", "seoul", "coreia")),
    ("Teerã", 35.6892, 51.3890, ("teera", "teerã", "tehran", "irã", "irao", "irão", "iran")),
    ("Tel Aviv", 32.0853, 34.7818, ("tel aviv", "israel")),
    ("Gaza", 31.5017, 34.4668, ("gaza", "faixa de gaza", "hamas")),
    ("Sydney", -33.8688, 151.2093, ("sydney", "australia", "austrália")),
    ("Cairo", 30.0444, 31.2357, ("cairo", "egito")),
    ("Bogotá", 4.7110, -74.0721, ("bogota", "bogotá", "colombia", "colômbia")),
    ("Buenos Aires", -34.6037, -58.3816, ("buenos aires", "argentina", "peso")),
    ("Santiago", -33.4489, -70.6693, ("santiago", "chile")),
    ("Cidade do México", 19.4326, -99.1332, ("cidade do mexico", "méxico", "mexico")),
    ("Toronto", 43.6532, -79.3832, ("toronto", "canada", "canadá")),
    ("Joanesburgo", -26.2041, 28.0473, ("joanesburgo", "africa do sul", "áfrica do sul")),
)

# País aproximado de cada local canônico; usado pelo mapa e pelo dossiê.
_COUNTRY = {
    "Petrópolis": ("Brasil", "BR"), "Brasília": ("Brasil", "BR"),
    "São Paulo": ("Brasil", "BR"), "Rio de Janeiro": ("Brasil", "BR"),
    "Belo Horizonte": ("Brasil", "BR"), "Porto Alegre": ("Brasil", "BR"),
    "Curitiba": ("Brasil", "BR"), "Florianópolis": ("Brasil", "BR"),
    "Salvador": ("Brasil", "BR"), "Fortaleza": ("Brasil", "BR"),
    "Recife": ("Brasil", "BR"), "Manaus": ("Brasil", "BR"),
    "Nova York": ("Estados Unidos", "US"), "Washington": ("Estados Unidos", "US"),
    "Bruxelas": ("Bélgica", "BE"), "Londres": ("Reino Unido", "GB"),
    "Tóquio": ("Japão", "JP"), "Berlim": ("Alemanha", "DE"),
    "Paris": ("França", "FR"), "Lisboa": ("Portugal", "PT"),
    "Madrid": ("Espanha", "ES"), "Ceuta": ("Espanha", "ES"),
    "Roma": ("Itália", "IT"), "Moscou": ("Rússia", "RU"),
    "Kiev": ("Ucrânia", "UA"), "Pequim": ("China", "CN"),
    "Taipei": ("Taiwan", "TW"), "Nova Delhi": ("Índia", "IN"),
    "Seul": ("Coreia do Sul", "KR"), "Teerã": ("Irã", "IR"),
    "Tel Aviv": ("Israel", "IL"), "Gaza": ("Palestina", "PS"),
    "Sydney": ("Austrália", "AU"), "Cairo": ("Egito", "EG"),
    "Bogotá": ("Colômbia", "CO"), "Buenos Aires": ("Argentina", "AR"),
    "Santiago": ("Chile", "CL"), "Cidade do México": ("México", "MX"),
    "Toronto": ("Canadá", "CA"), "Joanesburgo": ("África do Sul", "ZA"),
}

_ALIASES = []
for _name, _lat, _lon, _aliases in PLACES:
    for _alias in (_name,) + tuple(_aliases):
        _ALIASES.append((normalize(_alias), _name, _lat, _lon))
_ALIASES.sort(key=lambda item: len(item[0]), reverse=True)

_LAST_REQUEST = [0.0]
_CACHE = None


def _cfg(config, key, default=None):
    """Lê chaves pontuadas de Config/Dotted e também de dict simples."""
    if config is None:
        return default
    if hasattr(config, "get"):
        try:
            value = config.get(key, default)
            if key not in ("",) and value is not default:
                return value
        except TypeError:
            pass
    current = config
    for part in str(key).split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def configure(config=None):
    """Aplica o cache local e o lugar de referência da instalação."""
    global CACHE_FILE, _CACHE, HOME
    name = _cfg(config, "geo.cache_file", "geo_cache.json")
    candidate = resolve_local(name, "geo_cache.json")
    CACHE_FILE = candidate or (ROOT / "geo_cache.json")
    _CACHE = None
    if config is not None:
        try:
            city = str(_cfg(config, "weather.city", "Petrópolis, RJ"))
            name = city.split(",")[0].strip() or "Petrópolis"
            country, code = _COUNTRY.get(name, ("Brasil", "BR"))
            HOME = {
                "name": name, "label": city, "city": name,
                "country": country, "code": code,
                "lat": float(_cfg(config, "weather.latitude", -22.505)),
                "lon": float(_cfg(config, "weather.longitude", -43.17861)),
                "source": "fallback", "query": "",
            }
        except (TypeError, ValueError):
            pass


def _load_cache():
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    try:
        with open(str(CACHE_FILE), "r", encoding="utf-8") as handle:
            value = json.load(handle)
        _CACHE = value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        _CACHE = {}
    return _CACHE


def _save_cache():
    try:
        cache = _CACHE
        if len(cache) > 400:
            keys = sorted(cache, key=lambda key: cache[key].get("ts", 0))[:len(cache) - 400]
            for key in keys:
                cache.pop(key, None)
        with open(str(CACHE_FILE), "w", encoding="utf-8") as handle:
            json.dump(cache, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _place(name, lat, lon, source, query=""):
    country, code = _COUNTRY.get(name, ("", ""))
    return {
        "name": name, "label": name, "city": name,
        "country": country, "code": code,
        "lat": float(lat), "lon": float(lon),
        "source": source, "query": str(query)[:120],
    }


def from_dictionary(text):
    """Primeiro lugar conhecido citado no texto, ou None."""
    value = normalize(text)
    if not value:
        return None
    padded = " " + re.sub(r"[^a-z0-9 ]+", " ", value) + " "
    for alias, name, lat, lon in _ALIASES:
        if re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(alias), padded):
            return _place(name, lat, lon, "dicionario", alias)
    return None


def _candidates(text):
    found = []
    for match in re.finditer(
            r"\b([A-ZÀ-Ý][\wÀ-ÿ-]*(?:\s+[A-ZÀ-Ý][\wÀ-ÿ-]*){0,2})\b", str(text or "")):
        phrase = match.group(1).strip()
        if len(phrase) < 4 or phrase.lower() in ("the news", "the", "novo", "nova"):
            continue
        if phrase not in found:
            found.append(phrase)
        if len(found) >= 3:
            break
    return found


def from_nominatim(query):
    """Consulta opcional ao OSM. Nunca deve ser chamada na thread da UI."""
    query = str(query or "").strip()[:120]
    if not query:
        return None
    key = normalize(query)
    cache = _load_cache()
    if key in cache:
        entry = cache[key]
        if entry is None:
            return None
        result = dict(entry)
        result.update({"source": "cache", "query": query})
        result.setdefault("label", result.get("name", query))
        return result
    elapsed = time.monotonic() - _LAST_REQUEST[0]
    if elapsed < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - elapsed)
    try:
        response = requests.get(
            NOMINATIM,
            params={"q": query, "format": "json", "limit": 1, "addressdetails": 0},
            headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR"},
            timeout=12,
        )
        _LAST_REQUEST[0] = time.monotonic()
        if response.status_code != 200:
            return None
        items = response.json()
        if not isinstance(items, list) or not items:
            cache[key] = None
            _save_cache()
            return None
        item = items[0]
        name = str(item.get("display_name", query)).split(",")[0].strip()[:80] or query
        result = _place(name, item["lat"], item["lon"], "nominatim", query)
        result["display_name"] = str(item.get("display_name", ""))[:180]
        cache[key] = dict(result)
        cache[key]["ts"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _save_cache()
        return result
    except Exception:
        _LAST_REQUEST[0] = time.monotonic()
        return None


def resolve(text, allow_network=False, fallback=True):
    """Extrai cidade/país de manchetes ou perguntas; devolve HOME por padrão."""
    local = from_dictionary(text)
    if local:
        return local
    if allow_network:
        for phrase in _candidates(text):
            result = from_nominatim(phrase)
            if result:
                return result
        result = from_nominatim(str(text or "")[:120])
        if result:
            return result
    if fallback:
        return dict(HOME, query=str(text or "")[:80])
    return None


def resolve_for_config(text, config=None, allow_network=None, fallback=True):
    """Aplica geo.enabled / geo.allow_network e garante o fallback local.

    ``geo.enabled=false`` desliga até o fallback (comportamento legado testado
    pelo smoke). A rede é desligada por padrão para não bloquear a interface;
    o poller pode habilitá-la explicitamente com ``allow_network=True``.
    """
    configure(config)
    if config is not None and not bool(_cfg(config, "geo.enabled", True)):
        return None
    if allow_network is None:
        allow_network = True if config is None else bool(_cfg(config, "geo.allow_network", False))
    return resolve(text, allow_network=allow_network, fallback=fallback)


def resolve_story(item, config=None, allow_network=False):
    """Resolve o local de uma manchete sem rede por padrão."""
    data = item if isinstance(item, dict) else {}
    text = " ".join(str(data.get(key, "") or "")
                    for key in ("title", "summary", "source", "label"))
    place = resolve_for_config(text, config, allow_network=allow_network, fallback=False)
    if place is None:
        place = dict(HOME, query=str(data.get("title", ""))[:80])
    place["label"] = place.get("label") or place.get("name") or "LOCAL"
    place["query"] = str(data.get("title", ""))[:120]
    return place


def describe(place):
    if not place:
        return "SEM ALVO"
    return "%s · %.4f, %.4f · %s" % (
        place.get("label") or place.get("name") or "—",
        float(place.get("lat", 0) or 0),
        float(place.get("lon", place.get("lng", 0)) or 0),
        place.get("source", "cache local"),
    )
