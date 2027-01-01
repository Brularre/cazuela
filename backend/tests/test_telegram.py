import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi.testclient import TestClient

from app import telegram
from app.config import settings
from app.notify import recipient_for, send_interactive, send_text
from app.routes import telegram as webhook
from main import app

client = TestClient(app)

OWNER = 111
STRANGER = 999
USER = {"id": "u-1", "telegram_id": OWNER, "name": "Ana", "onboarding_complete": True}


@pytest.fixture(autouse=True)
def _bot(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "123:secret-token")
    monkeypatch.setattr(settings, "telegram_allowed_users", f"{OWNER}:+56912345678, 222")
    monkeypatch.setattr(settings, "dashboard_url", "https://tablero.example")
    webhook._seen_updates.clear()


@pytest.fixture
def bot():
    with patch.object(webhook, "send_text") as send, \
         patch.object(webhook, "answer_callback") as answer, \
         patch.object(webhook, "get_or_create_telegram_user", return_value=(USER, False)) as get_user, \
         patch.object(webhook, "route", return_value="respuesta") as route:
        yield MagicMock(send=send, answer=answer, get_user=get_user, route=route)


def _message(text="hola", sender=OWNER, update_id=1, chat_type="private", **extra):
    message = {"from": {"id": sender}, "chat": {"id": sender, "type": chat_type}, **extra}
    if text is not None:
        message["text"] = text
    return {"update_id": update_id, "message": message}


def _post(update, secret=None):
    headers = {"X-Telegram-Bot-Api-Secret-Token": secret or telegram.webhook_secret()}
    return client.post("/telegram/webhook", json=update, headers=headers)


def test_message_is_routed_and_answered(bot):
    assert _post(_message("gasté 5000 en almuerzo")).status_code == 200
    bot.get_user.assert_called_once_with(OWNER, "+56912345678")
    bot.route.assert_called_once_with("gasté 5000 en almuerzo", USER)
    bot.send.assert_called_once_with(OWNER, "respuesta")


def test_wrong_secret_is_rejected(bot):
    assert _post(_message(), secret="otro").status_code == 403
    bot.get_user.assert_not_called()


def test_webhook_closed_without_token(bot, monkeypatch):
    secret = telegram.webhook_secret()
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    assert _post(_message(), secret=secret).status_code == 403


def test_stranger_only_gets_own_id(bot):
    assert _post(_message("mis pendientes", sender=STRANGER)).status_code == 200
    bot.get_user.assert_not_called()
    bot.route.assert_not_called()
    assert str(STRANGER) in bot.send.call_args[0][1]


def test_stranger_button_is_ignored(bot):
    _post({"update_id": 1, "callback_query": {"id": "c", "from": {"id": STRANGER}, "data": "done:todos:t-1"}})
    bot.get_user.assert_not_called()
    bot.send.assert_not_called()


def test_empty_allow_list_lets_nobody_in(bot, monkeypatch):
    monkeypatch.setattr(settings, "telegram_allowed_users", "")
    _post(_message())
    bot.get_user.assert_not_called()


def test_group_messages_are_ignored(bot):
    _post(_message(chat_type="group"))
    bot.get_user.assert_not_called()
    bot.send.assert_not_called()


def test_redelivered_update_runs_once(bot):
    _post(_message("gasté 5000 en almuerzo", update_id=7))
    _post(_message("gasté 5000 en almuerzo", update_id=7))
    bot.route.assert_called_once()


def test_failure_still_answers_200(bot):
    bot.route.side_effect = RuntimeError("db")
    with pytest.warns(UserWarning, match="RuntimeError"):
        assert _post(_message()).status_code == 200
    assert "problema" in bot.send.call_args[0][1]


def test_non_text_message_gets_hint(bot):
    _post(_message(text=None, voice={}))
    bot.route.assert_not_called()
    assert "texto" in bot.send.call_args[0][1]


def test_button_tap_reaches_reminder_handler(bot):
    with patch.object(webhook, "handle_snooze_reply", return_value="✅ Listo.") as handle:
        _post({"update_id": 1, "callback_query": {"id": "c-1", "from": {"id": OWNER}, "data": "done:todos:t-1"}})
    bot.answer.assert_called_once_with("c-1")
    handle.assert_called_once_with("done:todos:t-1", USER)
    bot.send.assert_called_once_with(OWNER, "✅ Listo.")


@pytest.mark.parametrize("text,routed", [
    ("/ayuda", "ayuda"),
    ("/help", "ayuda"),
    ("/ayuda@cazuela_bot", "ayuda"),
    ("/comprar leche", "comprar leche"),
])
def test_slash_commands(bot, text, routed):
    _post(_message(text))
    bot.route.assert_called_once_with(routed, USER)


def test_start_greets_existing_user(bot):
    _post(_message("/start"))
    bot.route.assert_not_called()
    assert "Hola de nuevo" in bot.send.call_args[0][1]


@pytest.mark.parametrize("is_new", [True, False])
def test_start_asks_name_and_never_saves_it_as_name(bot, is_new):
    fresh = {"id": "u-2", "name": None, "onboarding_complete": False}
    bot.get_user.return_value = (fresh, is_new)
    _post(_message("/start"))
    bot.route.assert_not_called()
    assert "cómo te llamas" in bot.send.call_args[0][1]


def test_tablero_sends_login_link(bot):
    with patch.object(webhook, "create_login_link", return_value="https://t/login#acceso=ab") as create:
        _post(_message("tablero"))
    create.assert_called_once_with("u-1")
    assert "https://t/login#acceso=ab" in bot.send.call_args[0][1]


def test_allowed_users_ignores_malformed(monkeypatch):
    monkeypatch.setattr(settings, "telegram_allowed_users", "111:+56912345678, 222 ,@bruno,333:912")
    with pytest.warns(UserWarning, match="malformed"):
        assert telegram.allowed_users() == {111: "+56912345678", 222: None}


def _response(status):
    return MagicMock(ok=status == 200, status_code=status, text="err")


def test_markup_becomes_html_and_user_text_is_escaped():
    with patch("app.telegram.requests.post", return_value=_response(200)) as post:
        assert telegram.send_text(OWNER, "*Hola* _ya_ a_b_c 2*3*4 <x> & y")
    assert post.call_args[1]["json"]["text"] == "<b>Hola</b> <i>ya</i> a_b_c 2*3*4 &lt;x&gt; &amp; y"


def test_rejected_markup_is_resent_plain():
    with patch("app.telegram.requests.post", side_effect=[_response(400), _response(200)]) as post, \
         pytest.warns(UserWarning):
        assert telegram.send_text(OWNER, "*Hola*")
    retry = post.call_args[1]["json"]
    assert retry["text"] == "*Hola*"
    assert "parse_mode" not in retry


def test_long_text_is_split_without_losing_lines():
    lines = [f"línea {i} " + "x" * 90 for i in range(100)]
    chunks = telegram._split("\n".join(lines))
    assert len(chunks) > 1
    assert all(len(c) <= 4096 for c in chunks)
    assert "\n".join(chunks).split("\n") == lines


def test_network_error_returns_false_without_leaking_token():
    error = requests.ConnectionError("https://api.telegram.org/bot123:secret-token/sendMessage")
    with patch("app.telegram.requests.post", side_effect=error), \
         pytest.warns(UserWarning) as caught:
        assert telegram.send_text(OWNER, "hola") is False
    assert not any("secret-token" in str(w.message) for w in caught)


def test_register_webhook(monkeypatch):
    monkeypatch.setattr(settings, "backend_url", "https://api.example/")
    with patch("app.telegram.requests.post", return_value=_response(200)) as post:
        assert telegram.register_webhook()
    sent = post.call_args[1]["json"]
    assert sent["url"] == "https://api.example/telegram/webhook"
    assert sent["secret_token"] == telegram.webhook_secret()


def test_register_webhook_skips_local_url(monkeypatch):
    monkeypatch.setattr(settings, "backend_url", "http://localhost:8000")
    with patch("app.telegram.requests.post") as post, pytest.warns(UserWarning):
        assert telegram.register_webhook() is False
    post.assert_not_called()


def test_recipient_prefers_telegram():
    assert recipient_for({"telegram_id": OWNER, "phone": "+569"}) == f"telegram:{OWNER}"
    assert recipient_for({"telegram_id": None, "phone": "+569"}) == "+569"
    assert recipient_for({"phone": "+569"}) == "+569"


def test_notify_uses_telegram_for_telegram_recipient():
    with patch("app.telegram.requests.post", return_value=_response(200)) as tg, \
         patch("app.notify._meta_headers") as meta:
        assert send_text(f"telegram:{OWNER}", "hola")
        assert send_interactive(f"telegram:{OWNER}", "⏰", [{"id": "done:todos:1", "title": "Listo"}])
    meta.assert_not_called()
    assert tg.call_args[1]["json"]["reply_markup"] == {
        "inline_keyboard": [[{"text": "Listo", "callback_data": "done:todos:1"}]]
    }


def test_reminder_button_ids_fit_telegram_limit():
    uuid = "0" * 36
    assert len(f"snooze:events:{uuid}:1440".encode()) <= 64


def _users_module(db):
    path = Path(__file__).parents[1] / "app" / "db" / "users.py"
    spec = importlib.util.spec_from_file_location("real_users", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.client = db
    return module


def _users_db(by_telegram=None, by_phone=None):
    db = MagicMock()

    def eq(column, _value):
        rows = {"telegram_id": by_telegram, "phone": by_phone}[column]
        return MagicMock(execute=lambda: MagicMock(data=rows or []))

    db.table.return_value.select.return_value.eq.side_effect = eq
    db.table.return_value.insert.return_value.execute.return_value.data = [{"id": "new"}]
    return db


def test_phone_account_is_linked_not_duplicated():
    db = _users_db(by_phone=[{"id": "u-1", "phone": "+56912345678", "telegram_id": None}])
    user, is_new = _users_module(db).get_or_create_telegram_user(OWNER, "+56912345678")
    assert (user["id"], user["telegram_id"], is_new) == ("u-1", OWNER, False)
    db.table.return_value.update.assert_called_once_with({"telegram_id": OWNER})
    db.table.return_value.insert.assert_not_called()


def test_new_telegram_user_is_created():
    db = _users_db()
    user, is_new = _users_module(db).get_or_create_telegram_user(222)
    assert (user["id"], is_new) == ("new", True)
    db.table.return_value.insert.assert_called_once_with({"telegram_id": 222, "phone": None})
