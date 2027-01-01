from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.config import TZ
from app.handlers.timeparse import extract_fragment, parse_time, parse_when
from tests.conftest import FAKE_USER

NOW = datetime(2027, 1, 4, 10, 0, tzinfo=TZ)


def _local(text, now=NOW):
    result = parse_time(text, now=now)
    return result and result.astimezone(TZ).strftime("%Y-%m-%d %H:%M")


@pytest.mark.parametrize("text, expected", [
    ("seminario 12 de enero a las 9", "2027-01-12 09:00"),
    ("seminario el 12 de enero a las 9", "2027-01-12 09:00"),
    ("seminario 12 enero 9:30", "2027-01-12 09:30"),
    ("seminario a las 9 el 12 de enero", "2027-01-12 09:00"),
    ("seminario a las 9 del 12 de enero", "2027-01-12 09:00"),
    ("seminario 12 de enero en la sala 3 a las 9", "2027-01-12 09:00"),
    ("seminario martes 12 de enero a las 9", "2027-01-12 09:00"),
    ("seminario 12 de enero, martes, a las 9", "2027-01-12 09:00"),
    ("seminario primero de marzo a las 9", "2027-03-01 09:00"),
    ("seminario 12 de enero de 2028 a las 9", "2028-01-12 09:00"),
    ("dentista 15/01 a las 10", "2027-01-15 10:00"),
    ("dentista 15-01 a las 10", "2027-01-15 10:00"),
    ("dentista 15/1/27 a las 10", "2027-01-15 10:00"),
    ("dentista 2027-01-15 a las 10", "2027-01-15 10:00"),
    ("dentista el 15 a las 10", "2027-01-15 10:00"),
    ("dentista el 2 a las 10", "2027-02-02 10:00"),
    ("dentista viernes 15 a las 10", "2027-01-15 10:00"),
    ("dentista pasado mañana a las 9", "2027-01-06 09:00"),
    ("dentista mañana martes a las 9", "2027-01-05 09:00"),
    ("dentista a las 9 mañana", "2027-01-05 09:00"),
    ("tomar pastilla mañana a las 9", "2027-01-05 09:00"),
    ("dentista el martes en la sala 3 a las 9", "2027-01-05 09:00"),
    ("dentista el próximo lunes a las 15", "2027-01-11 15:00"),
    ("dentista en 3 días a las 9", "2027-01-07 09:00"),
    ("dentista en 2 semanas a las 9", "2027-01-18 09:00"),
])
def test_explicit_dates(text, expected):
    assert _local(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("cena esta noche a las 8", "2027-01-04 20:00"),
    ("cena mañana en la noche a las 8", "2027-01-05 20:00"),
    ("correr mañana en la mañana a las 7", "2027-01-05 07:00"),
    ("dentista mañana a las 9 y media", "2027-01-05 09:30"),
    ("dentista mañana a las 9 y 30", "2027-01-05 09:30"),
    ("dentista mañana a las 9.30", "2027-01-05 09:30"),
    ("dentista a las 9 de la mañana", "2027-01-05 09:00"),
    ("vuelo el 12/01 a las 06:45", "2027-01-12 06:45"),
    ("cena mañana a las 9 pm", "2027-01-05 21:00"),
])
def test_hours(text, expected):
    assert _local(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("preparar reunión del lunes mañana a las 10", "2027-01-05 10:00"),
    ("pagar lo que vence el 12 de enero mañana a las 10", "2027-01-05 10:00"),
    ("enviar informe de enero mañana a las 10", "2027-01-05 10:00"),
    ("comprar 1/2 kilo de pan a las 18", "2027-01-04 18:00"),
])
def test_dates_inside_the_title_do_not_win(text, expected):
    assert _local(text) == expected


@pytest.mark.parametrize("text, problem", [
    ("seminario 12 de enero", "no_time"),
    ("seminario mañana", "no_time"),
    ("seminario viernes 15", "no_time"),
    ("seminario 31 de febrero a las 9", "invalid_date"),
    ("seminario 01/15 a las 9", "invalid_date"),
    ("seminario lunes 12 de enero a las 9", "weekday_mismatch"),
    ("seminario 3 de enero a las 9", "past"),
    ("seminario 12 de enero de 2026 a las 9", "past"),
    ("seminario hoy a las 9", "past"),
    ("seminario mañana a las 25", "invalid_time"),
    ("seminario 12 de enro a las 9", "unclear_date"),
    ("seminario doce de enero a las 9", "unclear_date"),
    ("seminario la próxima semana a las 9", "unclear_date"),
    ("seminario el martes de la próxima semana a las 9", "unclear_date"),
    ("seminario el martes a las 9 de la próxima semana", "unclear_date"),
    ("seminario en tres días a las 9", "unclear_date"),
    ("seminario fin de mes a las 9", "unclear_date"),
    ("seminario 12 y 13 de enero a las 9", "unclear_date"),
    ("seminario 12 al 15 de enero a las 9", "unclear_date"),
    ("seminario el 12 de enero a las 9 mañana", "unclear_date"),
    ("seminario lunes y martes a las 9", "unclear_date"),
    ("seminario 31 de diciembre de 9999 a las 23", "invalid_date"),
    ("seminario en 99999999999 horas", "no_time"),
    ("seminario mañana de las 9 a las 11", "time_range"),
    ("fiesta mañana a las 12 de la noche", "midnight"),
])
def test_asks_instead_of_guessing(text, problem):
    parsed = parse_when(text, now=NOW)
    assert parsed.when is None
    assert parsed.problem == problem


def test_date_without_year_rolls_over_in_december():
    now = datetime(2026, 12, 20, 10, 0, tzinfo=TZ)
    assert _local("seminario 12 de enero a las 9", now=now) == "2027-01-12 09:00"


@pytest.mark.parametrize("text, fragment", [
    ("seminario 12 de enero a las 9", "seminario"),
    ("seminario a las 9 el 12 de enero", "seminario"),
    ("dentista el 15/01 a las 10 en Providencia", "dentista en Providencia"),
    ("dentista pasado mañana a las 9", "dentista"),
    ("gimnasio cada lunes a las 7", "gimnasio cada lunes"),
    ("reunión para el martes en la tarde a las 5", "reunión"),
    ("preparar reunión del lunes mañana a las 10", "preparar reunión del lunes"),
])
def test_fragment_drops_the_date(text, fragment):
    assert extract_fragment(text) == fragment


def _route_event(message):
    from app.router import route
    db = MagicMock()
    with patch("app.router.is_enabled", return_value=True), \
         patch("app.handlers.events.client", db), \
         patch("app.handlers.timeparse._now_local", return_value=NOW):
        reply = route(message, FAKE_USER)
    return reply, db.table.return_value.insert


def test_event_is_saved_on_the_requested_day():
    reply, insert = _route_event("evento: seminario 12 de enero a las 9")
    row = insert.call_args[0][0]
    assert row["title"] == "seminario"
    assert row["starts_at"] == datetime(2027, 1, 12, 12, 0, tzinfo=timezone.utc).isoformat()
    assert "12/01 09:00" in reply


@pytest.mark.parametrize("message", [
    "evento: seminario 12 de enero",
    "evento: seminario",
    "evento: seminario fin de mes a las 9",
    "evento: mañana a las 9",
    "reunión con Ana 31 de febrero a las 9",
])
def test_event_with_unclear_date_asks_and_saves_nothing(message):
    reply, insert = _route_event(message)
    insert.assert_not_called()
    assert "?" in reply


def test_reminder_with_unclear_date_asks():
    from app.router import route
    with patch("app.router.is_enabled", return_value=True), \
         patch("app.router.stage_reminder") as stage, \
         patch("app.handlers.timeparse._now_local", return_value=NOW):
        reply = route("recuérdame: dentista fin de mes a las 9", FAKE_USER)
    stage.assert_not_called()
    assert "?" in reply


def test_year_is_shown_when_it_is_not_the_current_one():
    from app.handlers.timeparse import format_when
    with patch("app.handlers.timeparse._now_local", return_value=NOW):
        assert format_when(datetime(2027, 1, 12, 12, 0, tzinfo=timezone.utc)) == "12/01 09:00"
        assert format_when(datetime(2028, 1, 12, 12, 0, tzinfo=timezone.utc)) == "12/01/2028 09:00"
