"""Compatibilidade: o resolvedor canônico vive em ``app/geo_resolver.py``.

Os módulos antigos importavam ``app.services.geo_resolver``; manter este
shim evita quebrar o VoiceAssistant, caches ou testes existentes.
"""

from ..geo_resolver import (  # noqa: F401
    CACHE_FILE,
    HOME,
    MIN_INTERVAL,
    NOMINATIM,
    PLACES,
    USER_AGENT,
    configure,
    describe,
    from_dictionary,
    from_nominatim,
    normalize,
    resolve,
    resolve_for_config,
    resolve_story,
)
