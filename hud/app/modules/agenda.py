"""Agenda .ics local/privada — URL e caminho apenas por variáveis de ambiente."""

import json
import os
from datetime import datetime, timedelta, timezone

import requests

from ..config import ROOT
from ..poller import Poller

URL_ENV = "SEVERINO_ICS_URL"
PATH_ENV = "SEVERINO_ICS_PATH"


def _unfold(text):
    lines = []
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _property(line):
    if ":" not in line:
        return None
    head, value = line.split(":", 1)
    pieces = head.split(";")
    params = {}
    for piece in pieces[1:]:
        if "=" in piece:
            key, item = piece.split("=", 1)
            params[key.upper()] = item.strip('"')
    return pieces[0].upper(), params, value


def _unescape(value):
    return (value or "").replace("\\n", " ").replace("\\N", " ") \
        .replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _parse_datetime(value, params):
    raw = (value or "").strip()
    if not raw:
        return None, False
    all_day = params.get("VALUE", "").upper() == "DATE" or len(raw) == 8
    try:
        if all_day:
            return datetime.strptime(raw[:8], "%Y%m%d"), True
        core = raw[:-1] if raw.endswith("Z") else raw
        if len(core) >= 15:
            moment = datetime.strptime(core[:15], "%Y%m%dT%H%M%S")
        elif len(core) >= 12:
            moment = datetime.strptime(core[:12], "%Y%m%dT%H%M")
        else:
            return datetime.strptime(core[:8], "%Y%m%d"), True
        if raw.endswith("Z"):
            moment = moment.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        return moment, False
    except (TypeError, ValueError):
        return None, False


def parse_ics(text, days_ahead=7, limit=6):
    """Extrator leve de VEVENT: cobre DTSTART/DTEND/SUMMARY/LOCATION/DESCRIPTION."""
    events = []
    current = None
    nested = 0
    calendar = ""
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    horizon = today + timedelta(days=max(0, int(days_ahead)))

    for line in _unfold(text):
        parsed = _property(line)
        if not parsed:
            continue
        name, params, value = parsed
        upper = value.strip().upper()

        if name == "BEGIN" and upper == "VEVENT":
            current = {}
            nested = 0
            continue
        if current is None:
            if name == "X-WR-CALNAME":
                calendar = _unescape(value)[:80]
            continue
        if name == "BEGIN" and upper in ("VALARM", "VTODO", "VJOURNAL"):
            nested += 1
            continue
        if name == "END" and upper in ("VALARM", "VTODO", "VJOURNAL"):
            nested = max(0, nested - 1)
            continue
        if name == "END" and upper == "VEVENT":
            start, all_day = _parse_datetime(
                (current.get("DTSTART") or (None, ""))[1],
                (current.get("DTSTART") or ({}, ""))[0],
            )
            end, _ = _parse_datetime(
                (current.get("DTEND") or (None, ""))[1],
                (current.get("DTEND") or ({}, ""))[0],
            )
            if start is None:
                current = None
                continue
            if end is None or end < start:
                end = start
            if end < datetime.now() or start.date() > horizon.date():
                current = None
                continue
            events.append({
                "title": _unescape((current.get("SUMMARY") or ({}, ""))[1])[:100] or "(sem título)",
                "location": _unescape((current.get("LOCATION") or ({}, ""))[1])[:70],
                "description": _unescape((current.get("DESCRIPTION") or ({}, ""))[1])[:120],
                "start": start.strftime("%d/%m %H:%M"),
                "end": end.strftime("%d/%m %H:%M"),
                "day": "HOJE" if start.date() == datetime.now().date() else start.strftime("%d/%m"),
                "all_day": bool(all_day),
            })
            current = None
            continue
        if nested == 0 and name in ("DTSTART", "DTEND", "SUMMARY", "LOCATION", "DESCRIPTION"):
            current[name] = (params, value)

    events.sort(key=lambda item: item["start"])
    return events[:max(1, int(limit))], calendar


def _load_cache(path):
    try:
        with open(str(path), "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) and "items" in value else None
    except (OSError, ValueError):
        return None


def _save_cache(path, data):
    try:
        with open(str(path), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


class AgendaPoller(Poller):
    """Lê um .ics privado por URL ou arquivo local, sem guardar o endereço."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.enabled = bool(config.get("agenda.enabled", True))
        self.days_ahead = max(1, int(config.get("agenda.days_ahead", 7)))
        self.limit = max(1, int(config.get("agenda.limit", 6)))
        self.cache_path = config.cache_path("agenda.cache_file", "agenda_cache.json")
        self._cache = _load_cache(self.cache_path)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (SeverinoHUD/2.0)"})

    def _read_source(self):
        path = os.environ.get(PATH_ENV, "").strip()
        if path:
            with open(path, "r", encoding="utf-8-sig") as handle:
                return handle.read()
        url = os.environ.get(URL_ENV, "").strip()
        if url:
            response = self.session.get(url, timeout=15)
            response.raise_for_status()
            return response.text
        return None

    def _fallback(self, error, configured=True):
        result = {
            "ok": False,
            "configured": configured,
            "items": [],
            "count": 0,
            "calendar": "",
            "error": error,
            "updated": datetime.now().strftime("%H:%M:%S"),
        }
        if self._cache:
            stale = dict(self._cache)
            stale.update({
                "ok": True, "cached": True, "configured": configured,
                "error": error,
            })
            return stale
        return result

    def poll(self):
        if not self.enabled:
            return self._fallback("Agenda desativada em config.json", configured=False)
        try:
            text = self._read_source()
        except Exception as exc:
            # A exceção pode conter a URL secreta: devolve só o tipo.
            return self._fallback("ICS indisponível (%s)" % type(exc).__name__)
        if not text:
            return self._fallback(
                "Configure %s ou %s" % (URL_ENV, PATH_ENV), configured=False)
        try:
            items, calendar = parse_ics(text, self.days_ahead, self.limit)
            result = {
                "ok": True,
                "configured": True,
                "items": items,
                "count": len(items),
                "calendar": calendar,
                "cached": False,
                "updated": datetime.now().strftime("%H:%M:%S"),
            }
            self._cache = result
            _save_cache(self.cache_path, result)
            return result
        except Exception as exc:
            return self._fallback("ICS inválido (%s)" % type(exc).__name__)
