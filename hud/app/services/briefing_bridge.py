"""Cena/briefing local: resumo do PC e foco geográfico das notícias.

Usa a rota já existente do `pc-assistant` (`GET /api/briefing`) quando o token
local está disponível. Sem token ou com o serviço fora, monta um resumo com os
dados que a própria HUD já tem em cache — nunca inventa informação nova.
"""

import os

import requests

from .. import geo_resolver
from ..modules.feeds import nodes_from_items

DEFAULT_PC_URL = "http://127.0.0.1:8003"


def pc_url(config=None):
    value = ""
    if config is not None:
        value = str(config.get("briefing.pc_url", "") or "")
    return (value or os.getenv("SEVERINO_PC_URL", DEFAULT_PC_URL)).rstrip("/")


def _headline(context):
    items = ((context or {}).get("news") or {}).get("items") or []
    return dict(items[0]) if items else {}


def focus_node(context=None, config=None, subject=""):
    """Escolhe o país/assunto da manchete em destaque para focar o globo."""
    news = (context or {}).get("news") or {}
    items = list(news.get("items") or [])
    term = " ".join(str(subject or "").lower().split())
    if term and items:
        matches = [item for item in items
                   if any(word in ("%s %s" % (item.get("title", ""),
                                              item.get("summary", ""))).lower()
                          for word in term.split() if len(word) > 3)]
        if matches:
            items = matches + [item for item in items if item not in matches]
    if not items:
        nodes = news.get("nodes") or nodes_from_items([])
        return dict(nodes[0]) if nodes else None
    item = items[0]
    place = geo_resolver.resolve_story(item, config)
    node = {
        "code": place.get("code", ""),
        "country": place.get("country", "") or place.get("label", ""),
        "city": place.get("label") or place.get("name", "LOCAL"),
        "lat": float(place.get("lat", 0) or 0),
        "lon": float(place.get("lon", place.get("lng", 0)) or 0),
        "title": str(item.get("title", ""))[:120],
        "source": str(item.get("source", "")),
    }
    return node


def local_summary(context=None):
    """Resumo determinístico a partir dos caches da HUD."""
    context = context or {}
    weather = context.get("weather") or {}
    current = weather.get("current") or weather
    news = (context or {}).get("news") or {}
    item = _headline(context)
    tasks = context.get("tasks") or []
    pending = [task for task in tasks
               if isinstance(task, dict) and not task.get("done")] if isinstance(tasks, list) else []
    lines = [
        "Bom dia. %s" % str(current.get("description") or
                          ("%s graus em Petrópolis" % current.get("temperature")
                           if current.get("temperature") is not None else "Estação pronta")),
    ]
    if item:
        lines.append("Manchete: %s" % str(item.get("title", ""))[:140])
    if news.get("highlights"):
        first = news["highlights"][0]
        lines.append("Destaque: %s" % str(first.get("title") or first.get("section") or "")[:120])
    if pending:
        lines.append("Pendências: %d tarefa(s)." % len(pending))
    lines.append("Painel, globo e voz no lugar de origem.")
    return " ".join(lines)


def fetch_summary(context=None, config=None, timeout=8.0):
    """Devolve (resumo, fonte). Nunca lança para a interface."""
    token = os.getenv("SEVERINO_PC_TOKEN", "").strip()
    if token:
        try:
            response = requests.get(
                pc_url(config) + "/api/briefing",
                headers={"X-Severino-Token": token},
                timeout=float(timeout or 8),
            )
            if response.status_code == 200:
                text = " ".join(str((response.json() or {}).get("resumo") or "").split())
                if text:
                    return text, "pc-assistant"
        except Exception:
            pass
    return local_summary(context), "cache-local"
