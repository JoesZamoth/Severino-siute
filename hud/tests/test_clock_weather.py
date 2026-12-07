"""Feriados de bolsa calculados por ano, sem lista fixa de 2026."""

from datetime import datetime

from zoneinfo import ZoneInfo

from app.config import Config
from app.modules.clock_weather import holidays_for, market_status


def _at(day, hour=10, minute=30, zone="America/Sao_Paulo"):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo(zone))


def test_lista_de_2026_continua_correta():
    assert holidays_for("b3", 2026) == {
        datetime(2026, 1, 1).date(), datetime(2026, 2, 16).date(),
        datetime(2026, 2, 17).date(), datetime(2026, 4, 3).date(),
        datetime(2026, 4, 21).date(), datetime(2026, 5, 1).date(),
        datetime(2026, 6, 4).date(), datetime(2026, 11, 15).date(),
        datetime(2026, 12, 25).date(),
    }
    assert holidays_for("nyse", 2026) == {
        datetime(2026, 1, 1).date(), datetime(2026, 1, 19).date(),
        datetime(2026, 2, 16).date(), datetime(2026, 4, 3).date(),
        datetime(2026, 5, 25).date(), datetime(2026, 6, 19).date(),
        datetime(2026, 7, 3).date(), datetime(2026, 9, 7).date(),
        datetime(2026, 11, 26).date(), datetime(2026, 12, 25).date(),
    }


def test_moveis_e_observados_seguem_o_ano():
    from datetime import date

    b3 = holidays_for("b3", 2027)
    nyse = holidays_for("nyse", 2027)

    assert date(2027, 2, 8) in b3   # segunda de carnaval
    assert date(2027, 2, 9) in b3   # terça de carnaval
    assert date(2027, 3, 26) in b3  # sexta-feira santa
    assert date(2027, 5, 27) in b3  # corpus christi
    assert date(2027, 4, 5) not in b3

    assert date(2027, 1, 18) in nyse   # Martin Luther King
    assert date(2027, 2, 15) in nyse   # Washington's Birthday
    assert date(2027, 3, 26) in nyse   # sexta-feira santa
    assert date(2027, 5, 31) in nyse   # Memorial Day
    assert date(2027, 6, 18) in nyse   # Juneteenth observado
    assert date(2027, 7, 5) in nyse    # 4 de julho observado
    assert date(2027, 9, 6) in nyse    # Labor Day
    assert date(2027, 11, 25) in nyse  # Thanksgiving
    assert date(2027, 12, 24) in nyse  # Natal observado


def test_market_status_usa_ano_da_consulta_e_config():
    config = Config()

    assert market_status("b3", config, _at(datetime(2027, 3, 26).date())) == (
        "FECHADO", "feriado")
    assert market_status("b3", config, _at(datetime(2027, 3, 19).date())) == (
        "ABERTO", "10:00–16:55 BRT")

    nyse_now = _at(datetime(2027, 7, 5).date(), 10, 30, "America/New_York")
    assert market_status("nyse", config, nyse_now) == ("FECHADO", "feriado")

    config.set("markets.holidays.b3", ["2027-03-19"])
    assert market_status("b3", config, _at(datetime(2027, 3, 19).date())) == (
        "FECHADO", "feriado")
