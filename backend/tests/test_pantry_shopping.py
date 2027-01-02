from unittest.mock import patch

import pytest
from app.mcp.agent import _infer_pantry_category, _propose_pantry_add_batch
from app.handlers import pantry_shopping
from app.router import NECESITO_COMPRAR_PATTERN, route
from tests.conftest import FAKE_USER


@pytest.fixture(autouse=True)
def db_store(monkeypatch):
    ctx_store = {}
    pantry_rows = []
    shopping_rows = []

    class FakeExecute:
        def __init__(self, data):
            self.data = data

    class FakeQuery:
        def __init__(self, store_ref, table_name, pantry_bucket, shopping_bucket):
            self._store = store_ref
            self._table = table_name
            self._pantry = pantry_bucket
            self._shopping = shopping_bucket
            self._eq_filters = {}
            self._lt_filter = None
            self._gt_filter = None
            self._pending_insert = None
            self._pending_update = None
            self._do_delete = False

        def select(self, *args):
            return self

        def insert(self, data):
            self._pending_insert = data
            return self

        def update(self, data):
            self._pending_update = data
            return self

        def delete(self):
            self._do_delete = True
            return self

        def eq(self, field, value):
            self._eq_filters[field] = value
            return self

        def lt(self, field, value):
            self._lt_filter = (field, value)
            return self

        def gt(self, field, value):
            self._gt_filter = (field, value)
            return self

        def execute(self):
            if self._pending_insert is not None:
                inserts = (
                    self._pending_insert
                    if isinstance(self._pending_insert, list)
                    else [self._pending_insert]
                )
                if self._table == "pantry":
                    rows = [dict(r) for r in inserts]
                    self._pantry.extend(rows)
                    return FakeExecute(rows)
                if self._table == "shopping_list":
                    rows = [dict(r) for r in inserts]
                    self._shopping.extend(rows)
                    return FakeExecute(rows)
                self._store[self._pending_insert["context_id"]] = dict(self._pending_insert)
                return FakeExecute([self._store[self._pending_insert["context_id"]]])

            if self._pending_update is not None:
                results = []
                for row in self._store.values():
                    if all(row.get(k) == v for k, v in self._eq_filters.items()):
                        if self._gt_filter:
                            field, val = self._gt_filter
                            if row.get(field, "") <= val:
                                continue
                        row.update(self._pending_update)
                        results.append(dict(row))
                return FakeExecute(results)

            if self._do_delete:
                to_del = []
                for cid, row in self._store.items():
                    if self._lt_filter:
                        field, val = self._lt_filter
                        if row.get(field, "") < val:
                            to_del.append(cid)
                deleted = [self._store.pop(cid) for cid in to_del]
                return FakeExecute(deleted)

            results = [
                dict(row) for row in self._store.values()
                if all(row.get(k) == v for k, v in self._eq_filters.items())
            ]
            return FakeExecute(results)

    class FakeClient:
        def __init__(self, store_ref, pantry_bucket, shopping_bucket):
            self._store = store_ref
            self._pantry = pantry_bucket
            self._shopping = shopping_bucket

        def table(self, name):
            return FakeQuery(self._store, name, self._pantry, self._shopping)

    fc = FakeClient(ctx_store, pantry_rows, shopping_rows)
    monkeypatch.setattr("app.mcp.context.client", fc)
    monkeypatch.setattr("app.handlers.pantry_shopping.client", fc)
    return {"ctx": ctx_store, "pantry": pantry_rows, "shopping": shopping_rows}


def test_create_proposes_items_with_categories(db_store):
    reply = pantry_shopping.handle_pantry_add_create("shampoo y balsamo", FAKE_USER)
    assert "shampoo" in reply
    assert "baño" in reply
    assert "despensa" in reply.lower()
    assert "lista" in reply.lower()


def test_confirm_despensa_writes_pantry_rows(db_store):
    pantry_shopping.handle_pantry_add_create("shampoo, balsamo", FAKE_USER)
    cid = list(db_store["ctx"].keys())[0]
    pantry_shopping.handle_pantry_add_confirm_despensa(cid, FAKE_USER)
    assert len(db_store["pantry"]) == 2
    for row in db_store["pantry"]:
        assert row["current_quantity"] == 0
        assert row["desired_quantity"] == 1
        assert row["user_id"] == FAKE_USER["id"]
        assert row["category"] in {"cocina", "baño", "otros"}


def test_confirm_despensa_infers_baño_category(db_store):
    pantry_shopping.handle_pantry_add_create("shampoo", FAKE_USER)
    cid = list(db_store["ctx"].keys())[0]
    pantry_shopping.handle_pantry_add_confirm_despensa(cid, FAKE_USER)
    assert db_store["pantry"][0]["category"] == "baño"


def test_confirm_lista_writes_shopping_rows(db_store):
    pantry_shopping.handle_pantry_add_create("shampoo, balsamo", FAKE_USER)
    cid = list(db_store["ctx"].keys())[0]
    pantry_shopping.handle_pantry_add_confirm_lista(cid, FAKE_USER)
    assert len(db_store["shopping"]) == 2
    assert db_store["pantry"] == []


def test_cancel_rolls_back(db_store):
    pantry_shopping.handle_pantry_add_create("shampoo", FAKE_USER)
    cid = list(db_store["ctx"].keys())[0]
    reply = pantry_shopping.handle_pantry_add_cancel(cid, FAKE_USER)
    assert "cancelad" in reply.lower()
    assert db_store["ctx"][cid]["status"] == "rolled_back"
    assert db_store["pantry"] == []


def test_double_confirm_is_safe(db_store):
    pantry_shopping.handle_pantry_add_create("shampoo", FAKE_USER)
    cid = list(db_store["ctx"].keys())[0]
    pantry_shopping.handle_pantry_add_confirm_despensa(cid, FAKE_USER)
    reply = pantry_shopping.handle_pantry_add_confirm_despensa(cid, FAKE_USER)
    assert "expiró" in reply or "confirmada" in reply


def test_confirm_despensa_invalid_category_falls_back_to_otros(db_store, monkeypatch):
    from app.mcp.agent import _propose_pantry_add_batch as real_propose

    def propose_with_bad_category(ctx):
        result = real_propose(ctx)
        for item in result.get("items", []):
            item["category"] = "comida"
        return result

    monkeypatch.setattr("app.mcp.agent._propose_pantry_add_batch", propose_with_bad_category)
    pantry_shopping.handle_pantry_add_create("jabón", FAKE_USER)
    cid = list(db_store["ctx"].keys())[0]
    pantry_shopping.handle_pantry_add_confirm_despensa(cid, FAKE_USER)
    assert db_store["pantry"][0]["category"] == "otros"


def test_infer_category_baño():
    assert _infer_pantry_category("shampoo") == "baño"
    assert _infer_pantry_category("balsamo") == "baño"
    assert _infer_pantry_category("jabón") == "baño"
    assert _infer_pantry_category("desodorante") == "baño"


def test_infer_category_cocina():
    assert _infer_pantry_category("arroz") == "cocina"
    assert _infer_pantry_category("café") == "cocina"
    assert _infer_pantry_category("leche") == "cocina"


def test_infer_category_otros():
    assert _infer_pantry_category("pilas AA") == "otros"
    assert _infer_pantry_category("regalo") == "otros"


def test_propose_splits_on_y(db_store):
    ctx = {"domain": "pantry_add_batch", "payload": {"items_raw": "shampoo y balsamo"}}
    result = _propose_pantry_add_batch(ctx)
    assert len(result["items"]) == 2
    assert result["items"][0]["name"] == "shampoo"
    assert result["items"][1]["name"] == "balsamo"


def test_propose_splits_on_comma(db_store):
    ctx = {"domain": "pantry_add_batch", "payload": {"items_raw": "arroz, sal, aceite"}}
    result = _propose_pantry_add_batch(ctx)
    assert len(result["items"]) == 3


def test_context_prunes_excess_items(db_store):
    from app.mcp.context import create_context, MAX_ITEMS
    import re
    many = ", ".join(f"item{i}" for i in range(MAX_ITEMS + 3))
    ctx = create_context("pantry_add_batch", FAKE_USER["id"], {"items_raw": many})
    parts = [
        p.strip()
        for p in re.split(r",\s*|\s+y\s+", ctx["payload"]["items_raw"])
        if p.strip()
    ]
    assert len(parts) == MAX_ITEMS


def test_router_pattern_matches():
    assert NECESITO_COMPRAR_PATTERN.match("necesito comprar shampoo y balsamo")
    assert NECESITO_COMPRAR_PATTERN.match("Necesito Comprar jabón")
    assert not NECESITO_COMPRAR_PATTERN.match("necesito: jabón")
    assert not NECESITO_COMPRAR_PATTERN.match("comprar: jabón")


def test_router_necesito_comprar_triggers_mcp(db_store, monkeypatch):
    monkeypatch.setattr("app.router.classify", lambda m: None)
    monkeypatch.setattr("app.dispatch.db", type("DB", (), {"table": lambda self, n: type("Q", (), {
        "select": lambda s, *a: s,
        "eq": lambda s, *a: s,
        "gte": lambda s, *a: s,
        "execute": lambda s: type("R", (), {"data": []})(),
    })()})())
    reply = route("necesito comprar shampoo", FAKE_USER)
    assert "shampoo" in reply
    assert "despensa" in reply.lower() or "lista" in reply.lower()


@pytest.mark.parametrize("word", ["sí", "si", "ok", "dale", "va", "listo", "confirmar"])
def test_confirm_words_ask_where_instead_of_saving_expense(db_store, word):
    with patch("app.dispatch.db") as mock_db:
        route("necesito comprar pan", FAKE_USER)
        reply = route(word, FAKE_USER)
        mock_db.table.assert_not_called()
    assert "despensa" in reply
    assert "lista" in reply
    assert "pan" in route("lista", FAKE_USER)


@pytest.fixture
def saved_items():
    with patch("app.router.add_pantry_item") as direct, \
         patch("app.dispatch.add_pantry_item", return_value="✓ Agregado") as chosen:
        yield chosen
        direct.assert_not_called()


@pytest.mark.parametrize("n,category", [(1, "cocina"), (2, "baño"), (3, "otros")])
def test_elegir_saves_pantry_item_in_category(saved_items, n, category):
    assert "elegir 1" in route("despensa arroz 2", FAKE_USER)
    assert route(f"elegir {n}", FAKE_USER) == "✓ Agregado"
    saved_items.assert_called_once_with("arroz", 2, FAKE_USER, category)
    route(f"elegir {n}", FAKE_USER)
    saved_items.assert_called_once()


def test_elegir_out_of_range_keeps_pantry_item_pending(saved_items):
    route("despensa arroz 2", FAKE_USER)
    assert "elegir 3" in route("elegir 4", FAKE_USER)
    saved_items.assert_not_called()
    route("elegir 1", FAKE_USER)
    saved_items.assert_called_once_with("arroz", 2, FAKE_USER, "cocina")


@pytest.mark.parametrize("word", ["sí", "confirmar"])
def test_confirm_repeats_category_question(saved_items, word):
    route("despensa arroz 2", FAKE_USER)
    assert "¿En qué categoría?" in route(word, FAKE_USER)
    saved_items.assert_not_called()


@pytest.mark.parametrize("word", ["no", "cancelar"])
def test_cancel_discards_pantry_item(saved_items, word):
    route("despensa arroz 2", FAKE_USER)
    assert route(word, FAKE_USER) == "Operación cancelada."
    route("elegir 1", FAKE_USER)
    saved_items.assert_not_called()


@pytest.mark.parametrize("disabled,saves", [("comida", True), ("despensa", False)])
def test_elegir_pantry_category_follows_despensa_module(saved_items, disabled, saves):
    route("despensa arroz 2", FAKE_USER)
    with patch("app.router.is_enabled", side_effect=lambda user, module: module != disabled):
        route("elegir 1", FAKE_USER)
    assert saved_items.called is saves


def test_find_pantry_item_prefers_exact_name():
    from app.handlers.pantry import _find_pantry_item

    items = [{"item": "aceite"}, {"item": "salsa de tomate"}, {"item": "te"}, {"item": "detergente"}, {"item": "sal"}]
    assert _find_pantry_item(items, "té")["item"] == "te"
    assert _find_pantry_item(items, "sal")["item"] == "sal"
    assert _find_pantry_item(items, "detergente")["item"] == "detergente"
    assert _find_pantry_item(items, "salsa")["item"] == "salsa de tomate"
