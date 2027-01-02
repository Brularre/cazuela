from itertools import count
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.test_dashboard import TEST_SECRET, TEST_USER_ID, _authed_cookies

client = TestClient(app, raise_server_exceptions=False)


class FakeQuery:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.action, self.rows = db, table, [], "select", None

    def select(self, *_):
        return self

    def eq(self, field, value):
        self.filters.append(lambda r: r.get(field) == value)
        return self

    def in_(self, field, values):
        self.filters.append(lambda r: r.get(field) in values)
        return self

    def insert(self, rows):
        self.action, self.rows = "insert", rows if isinstance(rows, list) else [rows]
        return self

    def delete(self):
        self.action = "delete"
        return self

    def execute(self):
        stored = self.db.tables.setdefault(self.table, [])
        if self.action == "insert":
            if self.table == self.db.failing:
                raise RuntimeError("insert failed")
            self.data = [{"id": f"{self.table}-{next(self.db.ids)}", **r} for r in self.rows]
            stored.extend(self.data)
            return self
        self.data = [r for r in stored if all(f(r) for f in self.filters)]
        if self.action == "delete":
            self.db.tables[self.table] = [r for r in stored if r not in self.data]
        return self


class FakeDB:
    def __init__(self, failing=None, **tables):
        self.tables, self.failing, self.ids = tables, failing, count(1)

    def table(self, name):
        return FakeQuery(self, name)


def _recipe(name="Charquicán"):
    return {
        "name": name, "servings": 2,
        "ingredients": [{"item": "Atún", "quantity": 1, "unit": "latas"}, {"item": "Sal"}],
    }


def _post(db, recipes):
    with patch("app.routes.dashboard.client", db), patch("app.middleware.auth.settings") as s:
        s.session_secret = TEST_SECRET
        return client.post(
            "/dashboard/recipes/batch",
            json={"recipes": recipes},
            cookies=_authed_cookies(),
        )


def test_saves_recipes_with_normalized_ingredients():
    db = FakeDB()
    res = _post(db, [_recipe()])
    assert res.status_code == 200
    saved = res.json()["recipes"][0]
    assert saved["name"] == "Charquicán"
    assert [i["item"] for i in saved["ingredients"]] == ["atun", "sal"]
    assert db.tables["recipes"][0]["user_id"] == TEST_USER_ID


def test_skips_recipes_the_user_already_has():
    db = FakeDB(recipes=[{"id": "mine", "user_id": TEST_USER_ID, "name": "charquican"}])
    res = _post(db, [_recipe(), _recipe("Completos"), _recipe("completos")])
    assert [r["name"] for r in res.json()["recipes"]] == ["Completos"]
    assert len(db.tables["recipes"]) == 2


def test_removes_new_recipes_when_ingredients_fail():
    mine = {"id": "mine", "user_id": TEST_USER_ID, "name": "Mía"}
    db = FakeDB(failing="recipe_ingredients", recipes=[mine])
    assert _post(db, [_recipe()]).status_code == 500
    assert db.tables["recipes"] == [mine]


@pytest.mark.parametrize("recipes", [[], [{**_recipe(), "ingredients": []}], [{**_recipe(), "name": ""}]])
def test_rejects_invalid_input(recipes):
    assert _post(FakeDB(), recipes).status_code == 422


def test_requires_auth():
    assert client.post("/dashboard/recipes/batch", json={"recipes": []}).status_code == 401
