"""Player Spotify via Windows.Media.Control (SMTC), executado em QThread.

Nenhuma chamada WinRT acontece na thread da interface. Se o SMTC não existir
ou não houver sessão, o worker devolve apenas um estado de fallback para o
botão `spotify:`.
"""

import asyncio
import os
import queue
import sys
import time
import webbrowser

import psutil

try:
    import pythoncom
except Exception:  # pragma: no cover - pypiwin32 é opcional nesta máquina
    pythoncom = None

try:
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    )
    from winsdk.windows.storage.streams import Buffer, DataReader
except Exception:  # pragma: no cover - winsdk é opcional
    MediaManager = None
    Buffer = None
    DataReader = None

from ..poller import Poller

STATUS_PLAYING = "playing"


def _seconds(value):
    """TimeSpan WinRT (100 ns) ou número em segundos."""
    try:
        ticks = float(getattr(value, "duration", value))
        return max(0.0, ticks / 10_000_000.0 if ticks > 10000 else ticks)
    except (TypeError, ValueError):
        return 0.0


async def _thumbnail_bytes(thumbnail):
    if thumbnail is None or Buffer is None or DataReader is None:
        return b""
    try:
        stream = await thumbnail.open_read_async()
        size = int(stream.size)
        if size <= 0 or size > 2_000_000:
            return b""
        buffer = Buffer(size)
        await stream.read_async(buffer, size, 0)
        reader = DataReader.from_buffer(buffer)
        data = bytearray(size)
        reader.read_bytes(data)
        return bytes(data)
    except Exception:
        return b""


async def _sessions():
    if MediaManager is None:
        return []
    try:
        manager = await MediaManager.request_async()
        return list(manager.get_sessions())
    except Exception:
        return []


def _source_rank(source):
    """Spotify.exe e Spotify Web primeiro; qualquer outra sessão só depois."""
    value = str(source or "").strip().lower()
    if value in ("spotify.exe", "spotify web", "spotifyweb"):
        return 0
    if "spotify" in value:
        return 1
    return 2


def _offscreen():
    return os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen"


def open_spotify_desktop():
    """Abre o player via protocolo ``spotify:``; False no modo offscreen."""
    if _offscreen():
        return False
    try:
        if sys.platform == "win32" and hasattr(os, "startfile"):
            os.startfile("spotify:")
            return True
        return bool(webbrowser.open("spotify:"))
    except Exception:
        return False


def has_spotify_session():
    """Consulta SMTC na thread atual, sem depender do poller em segundo plano."""
    if MediaManager is None or _offscreen():
        return False
    try:
        if pythoncom is not None:
            pythoncom.CoInitialize()
        loop = asyncio.new_event_loop()
        try:
            session = loop.run_until_complete(_preferred_session(False))
        finally:
            loop.close()
        return session is not None
    except Exception:
        return False
    finally:
        if pythoncom is not None:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


async def _preferred_session(allow_any):
    sessions = await _sessions()
    spotify = [session for session in sessions
               if _source_rank(getattr(session, "source_app_user_model_id", "")) < 2]
    if spotify:
        spotify.sort(key=lambda session: _source_rank(
            getattr(session, "source_app_user_model_id", "")))
        return spotify[0]
    if allow_any:
        for session in sessions:
            try:
                info = await session.try_get_media_properties_async()
                if info is not None and str(getattr(info, "title", "") or ""):
                    return session
            except Exception:
                continue
    return None


async def _snapshot(allow_any):
    session = await _preferred_session(allow_any)
    if session is None:
        return None
    try:
        info = await session.try_get_media_properties_async()
        if info is None:
            return None
        playback = session.get_playback_info()
        timeline = session.get_timeline_properties()
        status = str(getattr(playback, "playback_status", "") or "")
        source = str(getattr(session, "source_app_user_model_id", "") or "")
        return {
            "ok": True,
            "available": True,
            "title": str(getattr(info, "title", "") or "")[:160],
            "artist": str(getattr(info, "artist", "") or "")[:120],
            "album": str(getattr(info, "album_title", "") or "")[:120],
            "source": source[:120],
            "playing": STATUS_PLAYING in status.lower(),
            "position": _seconds(getattr(timeline, "position", 0)),
            "duration": _seconds(getattr(timeline, "end_time", 0)),
            "artwork": await _thumbnail_bytes(getattr(info, "thumbnail", None)),
            "fallback": False,
        }
    except Exception:
        return None


async def _command(session, name):
    if session is None:
        return False
    mapping = {
        "play": "try_play_async",
        "pause": "try_pause_async",
        "next": "try_skip_next_async",
        "previous": "try_skip_previous_async",
    }
    method_name = mapping.get(name)
    if not method_name or not hasattr(session, method_name):
        return False
    try:
        await getattr(session, method_name)()
        return True
    except Exception:
        return False


def _spotify_process():
    try:
        for process in psutil.process_iter(["name"]):
            if "spotify" in str(process.info.get("name") or "").lower():
                return True
    except (psutil.Error, OSError):
        pass
    return False


def _fallback():
    return {
        "ok": False,
        "available": _spotify_process(),
        "title": "SPOTIFY",
        "artist": "SMTC INDISPONÍVEL · ABRIR PLAYER",
        "album": "",
        "source": "fallback",
        "playing": False,
        "position": 0.0,
        "duration": 0.0,
        "artwork": b"",
        "fallback": True,
    }


class SpotifyPoller(Poller):
    """Lê a sessão nativa e executa comandos na própria thread."""

    def __init__(self, config, interval_ms):
        super().__init__(interval_ms)
        self.config = config
        self.allow_any = bool(config.get("spotify.allow_any_session", True))
        self._commands = queue.Queue()
        self._loop = None
        self._com_ready = False

    def request(self, name):
        if name in ("play", "pause", "next", "previous"):
            self._commands.put(name)

    def _event_loop(self):
        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
        return self._loop

    def poll(self):
        if _offscreen():
            result = _fallback()
            result["updated"] = time.strftime("%H:%M:%S")
            return result
        if pythoncom is not None and not self._com_ready:
            try:
                pythoncom.CoInitialize()
                self._com_ready = True
            except Exception:
                pass
        loop = self._event_loop()
        try:
            while True:
                try:
                    command = self._commands.get_nowait()
                except queue.Empty:
                    break
                session = loop.run_until_complete(_preferred_session(self.allow_any))
                loop.run_until_complete(_command(session, command))
            result = loop.run_until_complete(_snapshot(self.allow_any)) or _fallback()
        except Exception:
            result = _fallback()
        result["updated"] = time.strftime("%H:%M:%S")
        return result

    def stop(self):
        try:
            if self._loop is not None and not self._loop.is_closed():
                self._loop.close()
        except Exception:
            pass
        if pythoncom is not None and self._com_ready:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
        self._com_ready = False
        super().stop()
