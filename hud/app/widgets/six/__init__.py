"""Os seis widgets do MODO COMANDO: um por card, sem duplicatas."""

from .daily_widget import DailyWidget
from .market_laws_widget import MarketLawsWidget
from .spotify_widget import SpotifyWidget
from .streamings_widget import StreamingsWidget
from .system_widget import SystemWidget
from .the_news_widget import TheNewsWidget

__all__ = [
    "TheNewsWidget", "MarketLawsWidget", "DailyWidget",
    "SpotifyWidget", "StreamingsWidget", "SystemWidget",
]
