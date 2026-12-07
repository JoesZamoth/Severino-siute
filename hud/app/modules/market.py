"""Cotações gratuitas via Yahoo Finance (JSON público, sem chave e sem yfinance)."""

import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests

from ..config import ROOT
from ..poller import Poller

DEFAULT_SYMBOLS = (
    {"key": "ibov", "label": "IBOV", "symbol": "^BVSP"},
    {"key": "usd", "label": "USD/BRL", "symbol": "USDBRL=X"},
    {"key": "btc", "label": "BTC", "symbol": "BTC-USD"},
    {"key": "sp500", "label": "S&P500", "symbol": "^GSPC"},
)


def _load_cache(path):
    try:
        with open(str(path), "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) and value.get("items") else None
    except (OSError, ValueError):
        return None


def _save_cache(path, data):
    try:
        with open(str(path), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _price_text(price, currency):
    prefix = "R$ " if currency == "BRL" else "US$ " if currency == "USD" else ""
    if abs(price) >= 1000:
        value = "%.0f" % price
        integer, decimal = value, ""
    else:
        value = "%.2f" % price
        integer, decimal = value.split(".")
    integer = "{:,}".format(int(integer)).replace(",", ".")
    return prefix + integer + ("," + decimal if decimal else "")


class MarketPoller(Poller):
    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.cache_path = config.cache_path("market.cache_file", "market_cache.json")
        self._cache = _load_cache(self.cache_path)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (SeverinoHUD/2.0)"})

    def _quote(self, spec):
        symbol = str(spec.get("symbol", ""))
        if not symbol:
            raise ValueError("símbolo vazio")
        url = "https://query1.finance.yahoo.com/v8/finance/chart/" + quote(symbol, safe="^=/-")
        interval = str(self.config.get("market.interval", "5m") or "5m")
        span = str(self.config.get("market.range", "1d") or "1d")
        response = None
        # Intraday primeiro; alguns símbolos não têm série 5m e caem para 1d/5d.
        for params in ({"interval": interval, "range": span},
                       {"interval": "1d", "range": "5d"}):
            for attempt in (0, 1):
                try:
                    response = self.session.get(url, params=params, timeout=12)
                    response.raise_for_status()
                    break
                except Exception:
                    if attempt:
                        response = None
                        break
                    time.sleep(0.8)
            if response is not None:
                break
        if response is None:
            raise RuntimeError("Yahoo Finance sem resposta")
        result = response.json()["chart"]["result"][0]
        meta = result["meta"]
        price = float(meta.get("regularMarketPrice") or meta.get("previousClose") or 0)
        previous = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
        change = ((price / previous - 1.0) * 100.0) if previous else None
        currency = meta.get("currency", "")
        quotes = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        series = []
        for value in quotes.get("close") or []:
            if isinstance(value, (int, float)) and value > 0:
                series.append(float(value))
        if len(series) < 2:
            series = [previous or price, price]
        return {
            "key": spec.get("key", symbol),
            "label": spec.get("label", symbol),
            "symbol": symbol,
            "price": price,
            "price_text": _price_text(price, currency),
            "currency": currency,
            "change_pct": change,
            "series": series[:30],
            "intraday": interval.endswith("m") or interval.endswith("h"),
            "interval": interval,
        }

    def poll(self):
        items = []
        errors = []
        for spec in self.config.get("market.symbols", DEFAULT_SYMBOLS) or DEFAULT_SYMBOLS:
            try:
                items.append(self._quote(spec))
            except Exception as exc:
                errors.append("%s: %s" % (spec.get("label", "?"), type(exc).__name__))
        if items:
            result = {
                "ok": True,
                "items": items,
                "updated": datetime.now().strftime("%H:%M:%S"),
                "cached": False,
                "errors": errors,
            }
            self._cache = result
            _save_cache(self.cache_path, result)
            return result
        if self._cache:
            stale = dict(self._cache)
            stale["cached"] = True
            stale["error"] = "sem rede: " + "; ".join(errors)
            return stale
        return {
            "ok": False,
            "items": [],
            "error": "Yahoo Finance indisponível: " + ("; ".join(errors) or "sem dados"),
            "updated": datetime.now().strftime("%H:%M:%S"),
        }
