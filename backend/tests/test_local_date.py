from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from tests.conftest import FAKE_USER

LATE_NIGHT_UTC = datetime(2027, 2, 1, 1, 30, tzinfo=timezone.utc)
SANTIAGO_DAY = "2027-01-31"


@pytest.fixture(autouse=True)
def _late_night():
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return LATE_NIGHT_UTC.astimezone(tz)

    with patch("app.handlers.utils.datetime", FrozenDatetime):
        yield


def test_today_local_uses_santiago():
    from app.handlers.utils import today_local
    assert today_local() == date(2027, 1, 31)


def test_expense_is_saved_with_the_santiago_date():
    db = MagicMock()
    with patch("app.handlers.expenses.client", db):
        from app.handlers.expenses import save_expense
        save_expense(5000, "almuerzo", FAKE_USER)
    assert db.table.return_value.insert.call_args[0][0]["date"] == SANTIAGO_DAY


def test_confirmed_expense_is_saved_with_the_santiago_date():
    db, mcp = MagicMock(), MagicMock()
    mcp.receive_result.return_value = {"domain": "expense", "payload": {"amount": 3000}, "proposed": {}}
    with patch("app.dispatch.db", db), patch("app.dispatch.mcp", mcp):
        from app.dispatch import _handle_confirm
        _handle_confirm(FAKE_USER)
    assert db.table.return_value.insert.call_args[0][0]["date"] == SANTIAGO_DAY


def test_batch_expense_uses_the_santiago_date():
    mcp = MagicMock()
    mcp.request_action.return_value = {"proposed": {"step": 3, "items": []}}
    with patch("app.handlers.expense_batch.mcp", mcp), \
         patch("app.handlers.expense_batch.expense_history", return_value={}):
        from app.handlers.expense_batch import handle_batch_create
        handle_batch_create("x", 3000, "pan", FAKE_USER)
    assert mcp.send_context.call_args[0][2]["date"] == SANTIAGO_DAY


def test_summary_month_starts_on_the_santiago_date():
    db = MagicMock()
    gte = db.table.return_value.select.return_value.eq.return_value.gte
    gte.return_value.execute.return_value.data = []
    with patch("app.handlers.summary.client", db):
        from app.handlers.summary import get_week_summary
        get_week_summary(FAKE_USER)
    gte.assert_called_once_with("date", "2027-01-01")
