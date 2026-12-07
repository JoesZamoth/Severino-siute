"""Relogio, fusos, bolsas e previsao Open-Meteo para Petrópolis."""

import json
import time
from datetime import date, datetime, timedelta

import requests
from zoneinfo import ZoneInfo

from ..config import ROOT
from ..poller import Poller

WMO = {
    0: "Céu limpo", 1: "Predominantemente limpo", 2: "Parcialmente nublado",
    3: "Nublado", 45: "Neblina", 48: "Neblina com geada",
    51: "Garoa leve", 53: "Garoa", 55: "Garoa forte",
    56: "Garoa congelante", 57: "Garoa congelante forte",
    61: "Chuva leve", 63: "Chuva", 65: "Chuva forte",
    66: "Chuva congelante", 67: "Chuva congelante forte",
    71: "Neve leve", 73: "Neve", 75: "Neve forte", 77: "Grãos de neve",
    80: "Pancadas leves", 81: "Pancadas", 82: "Pancadas violentas",
    85: "Neve em pancadas", 86: "Neve em pancadas forte",
    95: "Trovoadas", 96: "Trovoadas com granizo", 99: "Trovoadas com granizo forte",
}

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
         "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
          "sexta-feira", "sábado", "domingo"]

_B3_FIXED = ((1, 1), (4, 21), (5, 1), (11, 15), (12, 25))
_NYSE_FIXED = ((1, 1), (6, 19))


def _easter(year):
    """Domingo de Páscoa pelo algoritmo de Meeus/Jones/Butcher."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    moon = (32 + 2 * e + 2 * i - h - k) % 7
    correction = (a + 11 * h + 22 * moon) // 451
    month = (h + moon - 7 * correction + 114) // 31
    day = ((h + moon - 7 * correction + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year, month, weekday, position):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (position - 1))


def _last_weekday(year, month, weekday):
    last = (date(year + 1, 1, 1) if month == 12
            else date(year, month + 1, 1)) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(day):
    """Feriado dos EUA em fim de semana: sexta anterior ou segunda seguinte."""
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def holidays_for(name, year=None, config=None):
    """Feriados de ``b3``/``nyse`` do ano, com datas extras de config.json.

    ``markets.holidays.<name>`` aceita datas ISO adicionais (por exemplo uma
    greve ou feriado regional). As regras móveis são calculadas por ano, sem
    hardcoded de 2026.
    """
    year = int(year or date.today().year)
    name = str(name or "").lower()
    days = set()

    if name == "b3":
        days = {date(year, month, day) for month, day in _B3_FIXED}
        easter = _easter(year)
        days.update((
            easter - timedelta(days=48),  # segunda de carnaval
            easter - timedelta(days=47),  # terça de carnaval
            easter - timedelta(days=2),   # sexta-feira santa
            easter + timedelta(days=60),  # corpus christi
        ))
    elif name == "nyse":
        days = {_observed(date(year, month, day))
                for month, day in _NYSE_FIXED}
        days.update((
            _observed(date(year, 7, 4)),
            _observed(date(year, 12, 25)),
            _nth_weekday(year, 1, 0, 3),   # Martin Luther King
            _nth_weekday(year, 2, 0, 3),   # Washington's Birthday
            _easter(year) - timedelta(days=2),
            _last_weekday(year, 5, 0),     # Memorial Day
            _nth_weekday(year, 9, 0, 1),   # Labor Day
            _nth_weekday(year, 11, 3, 4),  # Thanksgiving
        ))

    if config is not None:
        extra = config.get("markets.holidays.%s" % name, []) or []
        if isinstance(extra, str):
            extra = [extra]
        for item in extra:
            try:
                days.add(date.fromisoformat(str(item)[:10]))
            except (TypeError, ValueError):
                continue
    return days


# Compatibilidade com consumidores que importam o conjunto do ano corrente.
HOLIDAYS = {name: holidays_for(name) for name in ("b3", "nyse")}


def weather_text(code):
    try:
        return WMO.get(int(code), "Tempo instável")
    except (TypeError, ValueError):
        return "Tempo instável"


def date_extenso(now):
    return "%s, %d de %s de %d" % (SEMANA[now.weekday()], now.day, MESES[now.month - 1], now.year)


def market_status(name, config, now=None):
    """Retorna (ABERTO|FECHADO, detalhe) com fuso correto e feriados do ano."""
    zone = "America/Sao_Paulo" if name == "b3" else "America/New_York"
    local = now.astimezone(ZoneInfo(zone)) if now else datetime.now(ZoneInfo(zone))
    if local.weekday() >= 5:
        return "FECHADO", "fim de semana"
    if local.date() in holidays_for(name, local.year, config):
        return "FECHADO", "feriado"
    start = config.get("markets.%s_open" % name, "10:00")
    end = config.get("markets.%s_close" % name, "16:55")
    clock = local.strftime("%H:%M")
    if start <= clock <= end:
        return "ABERTO", "%s–%s %s" % (start, end, "BRT" if name == "b3" else "ET")
    return "FECHADO", "fora do horário %s–%s" % (start, end)


class WeatherPoller(Poller):
    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.cache_path = config.cache_path("weather.cache_file", "weather_cache.json")

    def _url(self):
        lat = self.config.get("weather.latitude", -22.505)
        lon = self.config.get("weather.longitude", -43.17861)
        return (
            "https://api.open-meteo.com/v1/forecast"
            "?latitude=%s&longitude=%s"
            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code"
            "&hourly=precipitation_probability"
            "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
            "&timezone=%s&forecast_days=5"
        ) % (lat, lon, self.config.get("weather.timezone", "America/Sao_Paulo"))

    def poll(self):
        payload = None
        cached = False
        for attempt in range(3):
            try:
                response = requests.get(
                    self._url(), timeout=12,
                    headers={"User-Agent": "SeverinoHUD/1.0 (local, free; no API key)"},
                )
                response.raise_for_status()
                payload = response.json()
                break
            except Exception:
                if attempt < 2:
                    time.sleep(0.6)

        if payload is None:
            try:
                if self.cache_path.exists():
                    with open(str(self.cache_path), "r", encoding="utf-8") as handle:
                        payload = json.load(handle)
                    cached = True
            except Exception:
                payload = None
        else:
            try:
                with open(str(self.cache_path), "w", encoding="utf-8") as handle:
                    json.dump(payload, handle)
            except OSError:
                pass

        if not isinstance(payload, dict) or "current" not in payload:
            return {"ok": False, "cached": False, "error": "Open-Meteo indisponível e sem cache"}

        hourly = payload.get("hourly", {})
        probs = hourly.get("precipitation_probability", []) or []
        times = hourly.get("time", []) or []
        current_time = payload["current"].get("time", "")
        hour_key = current_time[:13] + ":00" if len(current_time) >= 13 else ""
        start = next((i for i, value in enumerate(times) if value >= hour_key), 0)
        rain = probs[start:start + 6] or [0]

        return {
            "ok": True,
            "cached": cached,
            "city": self.config.get("weather.city", "Petrópolis, RJ"),
            "current": payload["current"],
            "daily": payload.get("daily", {}),
            "rain_next": rain,
        }
