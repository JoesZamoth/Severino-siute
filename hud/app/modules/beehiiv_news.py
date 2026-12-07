"""Edição mais recente do the news direto do RSS beehiiv.

O feed é público e gratuito. Este módulo não grava nada fora da raiz local e não
usa chave/token. Ele extrai as manchetes reais do ``content:encoded`` (o
``description`` do RSS só traz o slogan do jornal) e devolve um snapshot
compatível com os cards do HUD.
"""

import html as html_lib
import json
import re
from datetime import datetime
from email.utils import parsedate_to_datetime

import feedparser
import requests
from bs4 import BeautifulSoup

from ..config import ROOT
from . import thumbnails

DEFAULT_FEED = "https://rss.beehiiv.com/feeds/j9teVW9Qmi.xml"
USER_AGENT = "Mozilla/5.0 (compatible; SeverinoHUD/4.0; RSS local)"

SECTIONS = {
    "BRASIL", "MUNDO", "NEGÓCIOS", "NEGOCIOS", "ECONOMIA", "TECNOLOGIA",
    "POLÍTICA", "POLITICA", "MEIO AMBIENTE", "SAÚDE", "SAUDE", "CULTURA",
    "QUICK TAKES", "NEED TO KNOW", "CIÊNCIA", "CIENCIA", "ESPORTES",
}

SKIP_PATTERNS = re.compile(
    r"apresentado por|publicidade|promoção|promocao|black friday|leve 2|"
    r"ganhe até|ganhe ate|aproveite|desconto|parceiro|clique aqui|"
    r"indique o|programa de indicação|programa de indicacao|opinião do leitor|"
    r"quem somos|até amanhã|ate amanha|powered by",
    re.I,
)

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html_lib.unescape(text)
    return " ".join(text.split())


def _published_text(entry):
    raw = str(entry.get("published") or entry.get("updated") or "")
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime(*parsed[:6]).strftime("%d/%m %H:%M")
        except (TypeError, ValueError):
            pass
    if raw:
        try:
            return parsedate_to_datetime(raw).strftime("%d/%m %H:%M")
        except (TypeError, ValueError):
            pass
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%d/%m %H:%M")
        except ValueError:
            return _clean(raw)[:24]
    return "—"


def _latest_entry(entries):
    def stamp(entry):
        value = entry.get("published_parsed") or entry.get("updated_parsed")
        return tuple(value) if value else (0, 0, 0, 0, 0, 0, 0, 0, 0)

    return sorted(entries, key=stamp, reverse=True)[0] if entries else None


def _content_html(entry):
    values = []
    for part in entry.get("content") or []:
        if not isinstance(part, dict):
            continue
        if str(part.get("type", "")).startswith("text/html"):
            values.append(str(part.get("value") or ""))
    values.append(str(entry.get("summary") or ""))
    return max(values, key=len) if values else ""


def _shorten(text, limit):
    text = _clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut or text[:limit]).rstrip(" ,;:") + "…"


def _is_heading(tag):
    return tag.name in ("h1", "h2", "h3", "h4", "h5", "h6") and "heading" in (
        " ".join(tag.get("class", [])).lower())


def _is_section(tag):
    if tag.name == "h6":
        return True
    text = _clean(tag.get_text(" ", strip=True)).upper()
    return text in SECTIONS or text.startswith("APRESENTADO POR")


def _is_headline(tag):
    if tag.name in ("h1", "h2"):
        return True
    if tag.name != "h5":
        return False
    style = str(tag.get("style", "")).lower().replace(" ", "")
    return "2rem" in style or "font-size:2rem" in style or bool(
        tag.find("b") and "heading" in " ".join(tag.get("class", [])).lower())


def _story_details(tag, edition_link, max_summary, html_content=""):
    section = ""
    title = _clean(tag.get_text(" ", strip=True))
    paragraphs = []
    link = edition_link
    thumbnail_url = thumbnails.first_image_near(tag, html_content)
    for sibling in tag.find_next_siblings():
        if getattr(sibling, "name", None) and _is_heading(sibling):
            break
        if getattr(sibling, "name", None) == "hr" and "content_break" in str(
                sibling.get("class", "")):
            break
        anchor = sibling if getattr(sibling, "name", None) == "a" else (
            sibling.find("a", class_="link") if hasattr(sibling, "find") else None)
        if anchor and link == edition_link:
            href = str(anchor.get("href", "") or "")
            if href.startswith("http") and "thenews" not in href:
                link = href
        if getattr(sibling, "name", None) == "p":
            value = _clean(sibling.get_text(" ", strip=True))
            if len(value) > 35 and not SKIP_PATTERNS.search(value):
                paragraphs.append(value)
        if len(paragraphs) >= 2:
            break
    summary = _shorten(" ".join(paragraphs[:2]), max_summary)
    return title, summary, link, thumbnail_url


def parse_edition(entry, edition_link="", max_highlights=8, max_summary=210):
    """Converte um item do RSS em manchetes + resumo da edição."""
    soup = BeautifulSoup(_content_html(entry), "html.parser")
    published = _published_text(entry)
    intro = ""
    for paragraph in soup.find_all("p", class_="paragraph")[:12]:
        value = _clean(paragraph.get_text(" ", strip=True))
        if re.search(r"bom dia|boa noite|pegue o café|jornal chegou|nova chance", value, re.I):
            intro = _shorten(value, max_summary)
            break
    if not intro:
        candidates = [_clean(node.get_text(" ", strip=True))
                      for node in soup.find_all("p", class_="paragraph")[:4]]
        intro = _shorten(next((c for c in candidates if len(c) > 40), ""), max_summary)

    highlights = []
    current_section = ""
    skip_section = False
    started = False
    for tag in soup.find_all(_is_heading):
        text = _clean(tag.get_text(" ", strip=True))
        if not text:
            continue
        if _is_section(tag):
            upper = text.upper()
            skip_section = bool(SKIP_PATTERNS.search(upper))
            current_section = "" if skip_section else upper
            if not skip_section:
                started = True
            continue
        # A manchete de abertura ("raios de sol") aparece antes da primeira
        # seção e faz parte do intro; não é destaque da edição.
        if not started or skip_section or not _is_headline(tag) or SKIP_PATTERNS.search(text):
            continue
        title, summary, link, _section = _story_details(tag, edition_link, max_summary)
        if len(title) < 8 or SKIP_PATTERNS.search(title):
            continue
        highlights.append({
            "section": current_section or "THE NEWS",
            "title": _shorten(title, 140),
            "summary": summary,
            "link": link,
            "published": published,
        })
        if len(highlights) >= max_highlights:
            break

    lead = "; ".join(item["title"] for item in highlights[:3])
    summary = intro or "Edição diária do the news."
    if lead:
        summary += " | Destaques: " + lead
    return {
        "edition": _clean(entry.get("title", "the news")),
        "edition_link": edition_link or str(entry.get("link", "")),
        "published": published,
        "intro": intro,
        "summary": _shorten(summary, 620),
        "highlights": highlights,
    }


def fetch_edition(config=None, session=None):
    """Busca, parseia e devolve o snapshot da edição mais recente."""
    url = str(config.get("news.rss_url", DEFAULT_FEED)) if config else DEFAULT_FEED
    url = url.strip() or DEFAULT_FEED
    limit = max(1, int(config.get("news.max_highlights", 8))) if config else 8
    summary_size = max(80, int(config.get("news.summary_chars", 210))) if config else 210
    own_session = session is None
    session = session or requests.Session()
    if own_session:
        session.headers.update({"User-Agent": USER_AGENT})
    try:
        response = session.get(url, timeout=20)
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        if parsed.bozo and not parsed.entries:
            raise ValueError("RSS beehiiv inválido")
        entry = _latest_entry(parsed.entries)
        if entry is None:
            raise ValueError("RSS beehiiv sem edições")
        link = str(entry.get("link", "") or url)
        detail = parse_edition(entry, link, limit, summary_size)
        items = []
        for item in detail["highlights"]:
            items.append({
                "source": "THE NEWS · %s" % item["section"],
                "title": item["title"],
                "link": item["link"],
                "published": item["published"],
                "summary": item["summary"],
            })
        if not items:
            items.append({
                "source": "THE NEWS",
                "title": detail["edition"] or "Edição diária",
                "link": link,
                "published": detail["published"],
                "summary": detail["intro"],
            })
        detail.update({
            "ok": True,
            "demo": False,
            "items": items,
            "updated": datetime.now().strftime("%H:%M:%S"),
            "cached": False,
            "feed": url,
        })
        return detail
    finally:
        if own_session:
            session.close()


def cache_path(config=None):
    if config and hasattr(config, "cache_path"):
        return config.cache_path("news.cache_file", "news_cache.json")
    return ROOT / "news_cache.json"


def load_cache(config=None):
    path = cache_path(config)
    try:
        with open(str(path), "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) and (value.get("items") or value.get("highlights")) else None
    except (OSError, ValueError):
        return None


def save_cache(config, data):
    path = cache_path(config)
    try:
        with open(str(path), "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass
