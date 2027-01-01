import hashlib
from unittest.mock import MagicMock, patch

from app import login_links


def test_link_carries_token_but_only_hash_is_stored():
    db = MagicMock()
    with patch.object(login_links, "client", db), \
         patch.object(login_links, "settings", MagicMock(dashboard_url="https://t.example/")):
        link = login_links.create_login_link("u-1")
    base, token = link.split("#acceso=")
    assert base == "https://t.example/login"
    row = db.table.return_value.insert.call_args[0][0]
    assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert token not in str(row)


def test_no_link_without_dashboard_url():
    db = MagicMock()
    with patch.object(login_links, "client", db), \
         patch.object(login_links, "settings", MagicMock(dashboard_url="")):
        assert login_links.create_login_link("u-1") is None
    db.table.assert_not_called()


def test_consume_deletes_only_unexpired_and_returns_owner():
    db = MagicMock()
    delete = db.table.return_value.delete.return_value.eq.return_value.gt
    delete.return_value.execute.return_value.data = [{"user_id": "u-1"}]
    with patch.object(login_links, "client", db):
        assert login_links.consume_login_token("abc") == "u-1"
        assert delete.call_args[0][0] == "expires_at"
        delete.return_value.execute.return_value.data = []
        assert login_links.consume_login_token("abc") is None
