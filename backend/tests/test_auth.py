from unittest.mock import MagicMock, patch
import jwt
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

TEST_PHONE = "+56912345678"


def test_request_otp_throttled_when_recent_exists():
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"id": "user-1"}
    ]
    db.table.return_value.select.return_value.eq.return_value.eq.return_value.gt.return_value.execute.return_value.data = [
        {"id": "otp-recent"}
    ]

    with patch("app.routes.auth.client", db), \
         patch("app.routes.auth.send_text") as mock_send_text:
        response = client.post("/auth/request-otp", json={"phone": TEST_PHONE})

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    db.table.return_value.insert.assert_not_called()
    mock_send_text.assert_not_called()


def test_request_otp_unknown_phone():
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = []

    with patch("app.routes.auth.client", db):
        response = client.post("/auth/request-otp", json={"phone": TEST_PHONE})

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    db.table.return_value.insert.assert_not_called()


def test_request_otp_known_phone():
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"id": "user-1"}
    ]
    db.table.return_value.select.return_value.eq.return_value.eq.return_value.gt.return_value.execute.return_value.data = []
    db.table.return_value.insert.return_value.execute.return_value.data = [{}]

    with patch("app.routes.auth.client", db), \
         patch("app.routes.auth.send_text") as mock_send_text, \
         patch("app.routes.auth.settings") as mock_settings:
        mock_settings.session_secret = "test-secret"

        response = client.post("/auth/request-otp", json={"phone": TEST_PHONE})

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    db.table.return_value.insert.assert_called_once()
    mock_send_text.assert_called_once()


def _otp_select_chain(db):
    return (
        db.table.return_value
        .select.return_value
        .eq.return_value
        .eq.return_value
        .gt.return_value
        .order.return_value
        .limit.return_value
    )


def test_verify_otp_valid():
    db = MagicMock()
    otp_row = {"id": "otp-1", "code": "123456", "attempts": 0}
    _otp_select_chain(db).execute.return_value.data = [otp_row]
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"id": "user-1"}
    ]

    with patch("app.routes.auth.client", db), \
         patch("app.routes.auth.settings") as mock_settings:
        mock_settings.session_secret = "test-secret"

        response = client.post(
            "/auth/verify-otp",
            json={"phone": TEST_PHONE, "code": "123456"},
        )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert "session" in response.cookies
    decoded = jwt.decode(response.cookies["session"], "test-secret", algorithms=["HS256"])
    assert decoded["user_id"] == "user-1"


def test_verify_otp_invalid_code():
    db = MagicMock()
    otp_row = {"id": "otp-1", "code": "123456", "attempts": 0}
    _otp_select_chain(db).execute.return_value.data = [otp_row]

    with patch("app.routes.auth.client", db), \
         patch("app.routes.auth.settings") as mock_settings:
        mock_settings.session_secret = "test-secret"

        response = client.post(
            "/auth/verify-otp",
            json={"phone": TEST_PHONE, "code": "000000"},
        )

    assert response.status_code == 401
    db.table.return_value.update.assert_called()


def test_verify_otp_expired():
    db = MagicMock()
    _otp_select_chain(db).execute.return_value.data = []

    with patch("app.routes.auth.client", db), \
         patch("app.routes.auth.settings") as mock_settings:
        mock_settings.session_secret = "test-secret"

        response = client.post(
            "/auth/verify-otp",
            json={"phone": TEST_PHONE, "code": "999999"},
        )

    assert response.status_code == 401


def test_verify_otp_brute_force_blocked():
    db = MagicMock()
    otp_row = {"id": "otp-1", "code": "123456", "attempts": 5}
    _otp_select_chain(db).execute.return_value.data = [otp_row]

    with patch("app.routes.auth.client", db), \
         patch("app.routes.auth.settings") as mock_settings:
        mock_settings.session_secret = "test-secret"

        response = client.post(
            "/auth/verify-otp",
            json={"phone": TEST_PHONE, "code": "999999"},
        )

    assert response.status_code == 429


def test_request_otp_retires_previous_unused_code():
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"id": "user-1", "phone": TEST_PHONE}
    ]
    db.table.return_value.select.return_value.eq.return_value.eq.return_value.gt.return_value.execute.return_value.data = []

    with patch("app.routes.auth.client", db), patch("app.routes.auth.send_text"):
        client.post("/auth/request-otp", json={"phone": TEST_PHONE})

    db.table.return_value.update.assert_called_once_with({"used": True})
    calls = [c[0] for c in db.table.return_value.mock_calls]
    assert calls.index("update") < calls.index("insert")


def test_request_otp_hourly_cap():
    db = MagicMock()
    select = db.table.return_value.select.return_value
    select.eq.return_value.execute.return_value.data = [{"id": "user-1", "phone": TEST_PHONE}]
    select.eq.return_value.eq.return_value.gt.return_value.execute.return_value.data = []
    select.eq.return_value.gt.return_value.execute.return_value.data = [{"id": str(i)} for i in range(5)]

    with patch("app.routes.auth.client", db), patch("app.routes.auth.send_text") as mock_send:
        response = client.post("/auth/request-otp", json={"phone": TEST_PHONE})

    assert response.json() == {"ok": True}
    mock_send.assert_not_called()


def test_request_otp_goes_to_telegram_when_linked():
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
        {"id": "user-1", "phone": TEST_PHONE, "telegram_id": 111}
    ]
    db.table.return_value.select.return_value.eq.return_value.eq.return_value.gt.return_value.execute.return_value.data = []

    with patch("app.routes.auth.client", db), patch("app.routes.auth.send_text") as mock_send:
        client.post("/auth/request-otp", json={"phone": TEST_PHONE})

    assert mock_send.call_args[0][0] == "telegram:111"


def test_login_link_sets_session():
    with patch("app.routes.auth.consume_login_token", return_value="user-1"), \
         patch("app.routes.auth.settings") as mock_settings:
        mock_settings.session_secret = "test-secret"
        mock_settings.cookie_secure = False
        response = client.post("/auth/login-link", json={"token": "abc"})

    assert response.status_code == 200
    decoded = jwt.decode(response.cookies["session"], "test-secret", algorithms=["HS256"])
    assert decoded["user_id"] == "user-1"


def test_login_link_invalid():
    with patch("app.routes.auth.consume_login_token", return_value=None):
        response = client.post("/auth/login-link", json={"token": "abc"})
    assert response.status_code == 401
    assert "session" not in response.cookies
