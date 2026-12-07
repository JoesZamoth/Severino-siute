"""Baixa as fontes gratuitas do Google Fonts (sem chave, sem API paga).

Uso:  py -3 tools/fetch_fonts.py
"""

import urllib.request
from pathlib import Path

DEST = Path(__file__).resolve().parent.parent / "assets" / "fonts"

SOURCES = {
    "Orbitron.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/orbitron/Orbitron%5Bwght%5D.ttf",
    "JetBrainsMono.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf",
    "ShareTechMono-Regular.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/sharetechmono/ShareTechMono-Regular.ttf",
}


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        target = DEST / name
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "SeverinoHUD/1.0"})
            data = urllib.request.urlopen(request, timeout=30).read()
            target.write_bytes(data)
            print("OK  %s (%d bytes)" % (name, len(data)))
        except Exception as exc:
            print("ERRO %s: %s" % (name, exc))
    print("Pasta:", DEST)


if __name__ == "__main__":
    main()
