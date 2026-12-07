"""Gmail não lidos via IMAP — segredos apenas em variáveis de ambiente."""

import email
import imaplib
import json
import os
from datetime import datetime
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime

from ..config import ROOT
from ..poller import Poller

USER_ENV = "SEVERINO_GMAIL_USER"
PASSWORD_ENV = "SEVERINO_GMAIL_APP_PASSWORD"


def _decode_header(value):
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        try:
            parts = []
            for chunk, encoding in decode_header(value or ""):
                if isinstance(chunk, bytes):
                    parts.append(chunk.decode(encoding or "utf-8", "replace"))
                else:
                    parts.append(str(chunk))
            return "".join(parts)
        except Exception:
            return str(value or "")


def _payload_bytes(data):
    for part in data or []:
        if isinstance(part, tuple) and len(part) > 1 and isinstance(part[1], (bytes, bytearray)):
            return bytes(part[1])
    return b""


def _format_date(value):
    try:
        moment = parsedate_to_datetime(value)
        if moment is not None:
            return moment.astimezone().strftime("%d/%m %H:%M")
    except Exception:
        pass
    return _decode_header(value)[:16] or "—"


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


class GmailPoller(Poller):
    """Contador e manchetes de e-mails não lidos, sem expor a senha na UI."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.enabled = bool(config.get("gmail.enabled", True))
        self.mailbox = str(config.get("gmail.mailbox", "INBOX"))
        self.limit = max(1, int(config.get("gmail.limit", 4)))
        self.cache_path = config.cache_path("gmail.cache_file", "gmail_cache.json")
        self._cache = _load_cache(self.cache_path)

    def _fallback(self, error, configured=True):
        result = {
            "ok": False,
            "configured": configured,
            "count": 0,
            "items": [],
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
            return self._fallback("Gmail desativado em config.json", configured=False)
        user = os.environ.get(USER_ENV, "").strip()
        password = os.environ.get(PASSWORD_ENV, "").strip()
        if not user or not password:
            return self._fallback(
                "Configure %s e %s" % (USER_ENV, PASSWORD_ENV), configured=False)

        mail = None
        try:
            mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=15)
            mail.login(user, password)
            status, _ = mail.select(self.mailbox, readonly=True)
            if status != "OK":
                raise RuntimeError("caixa indisponível")
            status, data = mail.search(None, "UNSEEN")
            if status != "OK":
                raise RuntimeError("busca IMAP falhou")
            identifiers = (data[0] or b"").split()
            items = []
            for number in identifiers[-self.limit:][::-1]:
                status, payload = mail.fetch(
                    number, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if status != "OK":
                    continue
                message = email.message_from_bytes(_payload_bytes(payload))
                items.append({
                    "subject": _decode_header(message.get("Subject"))[:120] or "(sem assunto)",
                    "from": _decode_header(message.get("From"))[:90] or "—",
                    "date": _format_date(message.get("Date")),
                    "id": number.decode("ascii", "replace"),
                })
            result = {
                "ok": True,
                "configured": True,
                "count": len(identifiers),
                "items": items,
                "cached": False,
                "updated": datetime.now().strftime("%H:%M:%S"),
            }
            self._cache = result
            _save_cache(self.cache_path, result)
            return result
        except Exception as exc:
            # Nunca devolve mensagem de exceção que possa conter usuário/senha.
            return self._fallback("Gmail indisponível (%s)" % type(exc).__name__)
        finally:
            if mail is not None:
                try:
                    mail.close()
                except Exception:
                    pass
                try:
                    mail.logout()
                except Exception:
                    pass
