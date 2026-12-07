"""Registro de slots: impede widgets repetidos dentro da mesma aba de modo.

O dock não é um widget/mosaico: ele tem registro próprio (`DOCK_SLOTS`) e
gerencia mini janelas fora dos seis cards oficiais do MODO COMANDO.
"""

WIDGET_SLOTS = {
    "MODO COMANDO": (
        "the_news", "market_laws", "daily", "spotify", "streamings", "system",
    ),
    "MODO DEV": (
        "opencode", "process_manager", "startup",
    ),
    "MODO STEALTH": (
        "stealth_bar",
    ),
}

DOCK_SLOTS = (
    "github", "chatgpt", "tradingview", "whatsapp", "protonmail",
    "gmail", "spotify", "gemini", "terminal", "git",
    "wt", "notepad", "calc",  # nativos (type: native em config.json)
)


def widget_keys(widgets):
    return [str(getattr(widget, "widget_key", "")) for widget in widgets]


def assert_unique(tab_name, widgets):
    """Levanta ValueError se uma aba tiver dois widgets com a mesma chave."""
    keys = widget_keys(widgets)
    expected = WIDGET_SLOTS.get(tab_name, ())
    duplicates = sorted({key for key in keys if keys.count(key) > 1 and key})
    if duplicates:
        raise ValueError("%s: widgets duplicados: %s" % (tab_name, ", ".join(duplicates)))
    if expected and set(keys) != set(expected):
        raise ValueError("%s: esperado %s, encontrado %s" % (
            tab_name, list(expected), keys))
    return keys


def assert_dock_unique(apps):
    """Valida o registro do dock: chaves únicas, sem duplicar um app."""
    keys = [str(getattr(app, "key", app[1])) for app in apps]
    duplicates = sorted({key for key in keys if keys.count(key) > 1 and key})
    if duplicates:
        raise ValueError("DOCK: apps duplicados: %s" % ", ".join(duplicates))
    return keys
