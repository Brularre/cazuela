import warnings
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from app.config import TZ as _TZ
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from app.db import client
from app.handlers.utils import normalize, today_local
from app.handlers.summary import aggregate_by_category
from app.handlers.modules import bust_module_cache
from app.middleware.auth import require_auth


router = APIRouter(prefix="/dashboard")

DAY_LABELS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def _item_key(item: str) -> str:
    return normalize(item.strip())


def _merge_shopping(low_pantry: list[dict], listed: list[dict]) -> list[dict]:
    """One row per product: listed items that match a low pantry item add their amount to its row."""
    compras = [
        {
            "id": i["id"],
            "item": i["item"],
            "current_quantity": i["current_quantity"],
            "desired_quantity": i["desired_quantity"],
            "category": i["category"],
            "source": "pantry",
            "requested": [],
        }
        for i in low_pantry
    ]
    by_key = {_item_key(c["item"]): c for c in compras}
    for r in listed:
        amount = {"quantity": r.get("quantity"), "unit": r.get("unit")}
        match = by_key.get(_item_key(r["item"]))
        if match is None:
            compras.append({"id": r["id"], "item": r["item"], **amount, "source": "lista"})
        elif amount["quantity"]:
            match["requested"].append(amount)
    return compras


def _check_listed(uid: str, items: list[str]) -> None:
    keys = {_item_key(i) for i in items}
    listed = (
        client.table("shopping_list")
        .select("id, item")
        .eq("user_id", uid)
        .eq("checked", False)
        .execute()
    ).data or []
    ids = [r["id"] for r in listed if _item_key(r["item"]) in keys]
    if ids:
        client.table("shopping_list").update({"checked": True}).in_("id", ids).eq("user_id", uid).execute()



@router.get("")
def get_dashboard(uid: str = Depends(require_auth)):
    today = today_local()
    monday = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    expense_result = (
        client.table("expenses")
        .select("amount, category, date")
        .eq("user_id", uid)
        .gte("date", monday.isoformat())
        .execute()
    )
    expenses = expense_result.data or []

    by_day = {label: 0.0 for label in DAY_LABELS}
    for exp in expenses:
        d = date.fromisoformat(exp["date"])
        by_day[DAY_LABELS[d.weekday()]] += float(exp["amount"])
    by_day_list = [{"day": k, "amount": v} for k, v in by_day.items()]

    totals = aggregate_by_category(expenses)
    by_category_list = [{"category": k, "amount": v} for k, v in totals.items()]

    weekly_total = sum(float(e["amount"]) for e in expenses)

    month_result = (
        client.table("expenses")
        .select("amount")
        .eq("user_id", uid)
        .gte("date", month_start.isoformat())
        .execute()
    )
    monthly_total = sum(
        float(r["amount"]) for r in (month_result.data or [])
    )
    days_in_month = ((month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - month_start).days
    monthly_estimate = round((monthly_total / today.day) * days_in_month)

    budget_result = (
        client.table("budgets")
        .select("amount")
        .eq("user_id", uid)
        .eq("period", "mes")
        .execute()
    )
    budget = float(budget_result.data[0]["amount"]) if budget_result.data else None

    todo_result = (
        client.table("todos")
        .select("id, task, priority, remind_at, remind_sent, recur")
        .eq("user_id", uid)
        .eq("done", False)
        .execute()
    )
    pendientes = {"hoy": [], "semana": [], "mes": []}
    for row in (todo_result.data or []):
        bucket = row.get("priority", "semana")
        if bucket not in pendientes:
            bucket = "semana"
        pendientes[bucket].append({
            "id": row["id"],
            "task": row["task"],
            "remind_at": row.get("remind_at"),
            "recur": row.get("recur"),
        })

    waiting_result = (
        client.table("waiting_on")
        .select("id, description, created_at")
        .eq("user_id", uid)
        .eq("resolved", False)
        .order("created_at", desc=False)
        .execute()
    )
    esperando = [
        {"id": row["id"], "description": row["description"], "created_at": row["created_at"]}
        for row in (waiting_result.data or [])
    ]

    pantry_result = (
        client.table("pantry")
        .select("id, item, current_quantity, desired_quantity, category")
        .eq("user_id", uid)
        .order("item")
        .execute()
    )
    pantry_items = pantry_result.data or []

    lista_result = (
        client.table("shopping_list")
        .select("id, item, quantity, unit")
        .eq("user_id", uid)
        .eq("checked", False)
        .order("id")
        .execute()
    )
    compras = _merge_shopping(
        [i for i in pantry_items if i["current_quantity"] < i["desired_quantity"]],
        lista_result.data or [],
    )

    despensa = {"cocina": [], "baño": [], "otros": []}
    for i in pantry_items:
        bucket = i["category"] if i["category"] in despensa else "otros"
        despensa[bucket].append({
            "id": i["id"],
            "item": i["item"],
            "current_quantity": i["current_quantity"],
            "desired_quantity": i["desired_quantity"],
        })

    recipes_result = (
        client.table("recipes")
        .select("id, name, servings, recipe_ingredients(id, item, quantity, unit)")
        .eq("user_id", uid)
        .order("name")
        .execute()
    )
    recetas = [
        {**r, "ingredients": r.pop("recipe_ingredients", []) or []}
        for r in (recipes_result.data or [])
    ]

    plan_result = (
        client.table("meal_plans")
        .select("id, week_start, slots")
        .eq("user_id", uid)
        .eq("week_start", monday.isoformat())
        .limit(1)
        .execute()
    )
    plan = None
    try:
        if plan_result.data:
            plan_row = plan_result.data[0]
        else:
            ins = client.table("meal_plans").insert({
                "user_id": uid,
                "week_start": monday.isoformat(),
                "slots": ["almuerzo", "cena"],
            }).execute()
            plan_row = ins.data[0]

        plan_entries = (
            client.table("meal_plan_entries")
            .select("id, day_of_week, slot_name, recipe_id, recipes(name)")
            .eq("meal_plan_id", plan_row["id"])
            .execute()
        ).data or []

        plan = {
            "plan_id": plan_row["id"],
            "week_start": str(plan_row["week_start"]),
            "slots": plan_row.get("slots") or ["almuerzo", "cena"],
            "entries": [
                {
                    "id": e["id"],
                    "day_of_week": e["day_of_week"],
                    "slot_name": e["slot_name"],
                    "recipe_id": e["recipe_id"],
                    "recipe_name": (e.get("recipes") or {}).get("name"),
                }
                for e in plan_entries
            ],
        }
    except Exception as exc:
        warnings.warn(f"Failed to load meal plan: {exc}")

    from datetime import datetime, timezone as tz
    now_iso = datetime.now(tz.utc).isoformat()
    events_result = (
        client.table("events")
        .select("id, title, starts_at, ends_at, category, remind_at, recur")
        .eq("user_id", uid)
        .gte("starts_at", now_iso)
        .order("starts_at")
        .limit(50)
        .execute()
    )
    eventos = events_result.data or []

    modules_result = (
        client.table("user_modules")
        .select("module, enabled")
        .eq("user_id", uid)
        .execute()
    )
    module_map = {r["module"]: r["enabled"] for r in (modules_result.data or [])}
    all_modules = ["dinero", "tiempo", "despensa", "comida", "calendario", "recordatorios"]
    modulos = {m: module_map.get(m, True) for m in all_modules}

    from app.routes.calendar import generate_calendar_token
    from app.config import settings as _settings
    cal_token = generate_calendar_token(uid)
    backend_base = (_settings.backend_url or "").rstrip("/")
    ical_url = f"{backend_base}/calendar/{cal_token}.ics" if backend_base else None

    return {
        "gastos": {
            "weekly_total": weekly_total,
            "monthly_total": monthly_total,
            "monthly_estimate": monthly_estimate,
            "budget": budget,
            "by_day": by_day_list,
            "by_category": by_category_list,
        },
        "pendientes": pendientes,
        "esperando": esperando,
        "compras": compras,
        "despensa": despensa,
        "recetas": recetas,
        "plan": plan,
        "eventos": eventos,
        "modulos": modulos,
        "ical_url": ical_url,
    }


class TodoIn(BaseModel):
    task: str = Field(min_length=1, max_length=500)
    priority: Literal["hoy", "semana", "mes"] = "semana"


@router.post("/todos")
def create_todo(body: TodoIn, uid: str = Depends(require_auth)):
    body.task = body.task.strip()
    if not body.task:
        raise HTTPException(status_code=422, detail="La tarea no puede estar vacía")
    result = (
        client.table("todos")
        .insert({"user_id": uid, "task": body.task, "priority": body.priority, "done": False})
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=500, detail="No se pudo guardar la tarea")
    row = result.data[0]
    return {"id": row["id"], "task": row["task"], "priority": row["priority"]}


@router.patch("/todos/{todo_id}/complete")
def complete_todo(todo_id: str, uid: str = Depends(require_auth)):
    client.table("todos").update({"done": True}).eq("id", todo_id).eq("user_id", uid).execute()
    return {"ok": True}


@router.delete("/todos/{todo_id}")
def delete_todo(todo_id: str, uid: str = Depends(require_auth)):
    client.table("todos").delete().eq("id", todo_id).eq("user_id", uid).execute()
    return {"ok": True}


_VALID_RECUR = {
    "daily", "weekly",
    "mondays", "tuesdays", "wednesdays", "thursdays",
    "fridays", "saturdays", "sundays",
}


class ReminderIn(BaseModel):
    remind_at: str | None = None
    recur: str | None = None

    @field_validator("remind_at")
    @classmethod
    def validate_remind_at(cls, v):
        if v is None:
            return None
        try:
            dt = datetime.fromisoformat(v)
        except ValueError:
            raise ValueError("remind_at must be a valid ISO 8601 datetime")
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_TZ)
        if dt.astimezone(timezone.utc) <= datetime.now(timezone.utc):
            raise ValueError("remind_at must be a future datetime")
        return v

    @field_validator("recur")
    @classmethod
    def validate_recur(cls, v):
        if v is None:
            return None
        if v not in _VALID_RECUR:
            raise ValueError(f"recur must be one of: {', '.join(sorted(_VALID_RECUR))}")
        return v


@router.patch("/todos/{todo_id}/reminder")
def set_todo_reminder(todo_id: str, body: ReminderIn, uid: str = Depends(require_auth)):
    owned = (
        client.table("todos")
        .select("id")
        .eq("id", todo_id)
        .eq("user_id", uid)
        .execute()
    )
    if not owned.data:
        raise HTTPException(status_code=404, detail="No encontrado")
    client.table("todos").update({
        "remind_at": body.remind_at,
        "remind_sent": False,
        "recur": body.recur,
    }).eq("id", todo_id).eq("user_id", uid).execute()
    return {"ok": True, "remind_at": body.remind_at, "recur": body.recur}


@router.patch("/events/{event_id}/reminder")
def set_event_reminder(event_id: str, body: ReminderIn, uid: str = Depends(require_auth)):
    owned = (
        client.table("events")
        .select("id")
        .eq("id", event_id)
        .eq("user_id", uid)
        .execute()
    )
    if not owned.data:
        raise HTTPException(status_code=404, detail="No encontrado")
    client.table("events").update({
        "remind_at": body.remind_at,
        "remind_sent": False,
        "recur": body.recur,
    }).eq("id", event_id).eq("user_id", uid).execute()
    return {"ok": True, "remind_at": body.remind_at, "recur": body.recur}


class WaitingItemIn(BaseModel):
    description: str = Field(min_length=1, max_length=500)


@router.post("/waiting_on")
def create_waiting(body: WaitingItemIn, uid: str = Depends(require_auth)):
    body.description = body.description.strip()
    if not body.description:
        raise HTTPException(status_code=422, detail="La descripción no puede estar vacía")
    result = (
        client.table("waiting_on")
        .insert({"user_id": uid, "description": body.description, "resolved": False})
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=500, detail="No se pudo guardar el ítem")
    row = result.data[0]
    return {"id": row["id"], "description": row["description"], "created_at": row["created_at"]}


@router.patch("/waiting_on/{item_id}/resolve")
def resolve_waiting(item_id: str, uid: str = Depends(require_auth)):
    client.table("waiting_on").update({"resolved": True}).eq("id", item_id).eq("user_id", uid).execute()
    return {"ok": True}


@router.delete("/waiting_on/{item_id}")
def delete_waiting(item_id: str, uid: str = Depends(require_auth)):
    client.table("waiting_on").delete().eq("id", item_id).eq("user_id", uid).execute()
    return {"ok": True}


class PantryItemIn(BaseModel):
    item: str
    desired_quantity: int
    current_quantity: int | None = None
    category: Literal["cocina", "baño", "otros"] = "otros"


class PantryItemUpdate(BaseModel):
    desired_quantity: int | None = None
    current_quantity: int | None = Field(default=None, ge=0)
    category: Literal["cocina", "baño", "otros"] | None = None


@router.post("/pantry")
def create_pantry_item(body: PantryItemIn, uid: str = Depends(require_auth)):

    normalized = normalize(body.item)
    result = client.table("pantry").upsert({
        "user_id": uid,
        "item": normalized,
        "desired_quantity": body.desired_quantity,
        "current_quantity": body.current_quantity if body.current_quantity is not None else body.desired_quantity,
        "category": body.category,
    }, on_conflict="user_id,item").execute()
    if not result.data:
        raise HTTPException(status_code=500, detail="Pantry upsert returned no data")
    return {"ok": True, "id": result.data[0]["id"]}


class PantryBatchItem(BaseModel):
    item: str = Field(min_length=1, max_length=100)
    desired_quantity: int = Field(ge=1, le=9999)
    current_quantity: int = Field(ge=0, le=9999)
    category: Literal["cocina", "baño", "otros"] = "otros"


class PantryBatchIn(BaseModel):
    items: list[PantryBatchItem] = Field(min_length=1, max_length=100)


@router.post("/pantry/batch")
def create_pantry_batch(body: PantryBatchIn, uid: str = Depends(require_auth)):
    """Adds new items only. Items already in the pantry keep their quantities."""
    rows = [
        {**i.model_dump(), "item": normalize(i.item), "user_id": uid}
        for i in body.items
    ]
    result = client.table("pantry").upsert(
        rows, on_conflict="user_id,item", ignore_duplicates=True
    ).execute()
    fields = ("id", "item", "current_quantity", "desired_quantity", "category")
    return {"ok": True, "items": [{f: r[f] for f in fields} for r in result.data or []]}


class ShoppingListItemIn(BaseModel):
    item: str = Field(min_length=1, max_length=100)
    source: str = Field(default="manual", max_length=50)


@router.post("/shopping-list")
def add_shopping_list_item(body: ShoppingListItemIn, uid: str = Depends(require_auth)):

    normalized = normalize(body.item)
    existing = (
        client.table("shopping_list")
        .select("id")
        .eq("user_id", uid)
        .eq("item", normalized)
        .eq("checked", False)
        .execute()
    )
    if existing.data:
        return {"ok": True, "id": existing.data[0]["id"]}
    result = client.table("shopping_list").insert({
        "user_id": uid,
        "item": normalized,
        "source": body.source,
        "checked": False,
    }).execute()
    if not result.data:
        raise HTTPException(status_code=500)
    return {"ok": True, "id": result.data[0]["id"]}


@router.patch("/shopping/{item_id}/check")
def check_shopping_item(item_id: str, uid: str = Depends(require_auth)):

    client.table("shopping_list").update({"checked": True}).eq("id", item_id).eq("user_id", uid).execute()
    return {"ok": True}


@router.patch("/pantry/restock-all")
def restock_all(uid: str = Depends(require_auth)):

    items = (
        client.table("pantry")
        .select("id, item, desired_quantity, current_quantity")
        .eq("user_id", uid)
        .execute()
    ).data or []
    low = [x for x in items if x["current_quantity"] < x["desired_quantity"]]
    for i in low:
        client.table("pantry").update({"current_quantity": i["desired_quantity"]}).eq("id", i["id"]).execute()
    if low:
        _check_listed(uid, [i["item"] for i in low])
    return {"ok": True}


@router.patch("/pantry/{item_id}")
def update_pantry_item(item_id: str, body: PantryItemUpdate, uid: str = Depends(require_auth)):

    data = {k: v for k, v in body.model_dump().items() if v is not None}
    if not data:
        return {"ok": True}
    client.table("pantry").update(data).eq("id", item_id).eq("user_id", uid).execute()
    return {"ok": True}


@router.delete("/pantry/{item_id}")
def delete_pantry_item(item_id: str, uid: str = Depends(require_auth)):

    client.table("pantry").delete().eq("id", item_id).eq("user_id", uid).execute()
    return {"ok": True}


class RecipeIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    servings: int = Field(default=2, ge=1, le=100)


class RecipeIngredientIn(BaseModel):
    item: str = Field(min_length=1, max_length=100)
    quantity: float | None = Field(default=None, ge=0, le=10000)
    unit: str | None = Field(default=None, max_length=50)


class RecipeIngredientUpdate(BaseModel):
    item: str | None = Field(default=None, min_length=1, max_length=100)
    quantity: float | None = Field(default=None, ge=0, le=10000)
    unit: str | None = Field(default=None, max_length=50)


@router.post("/recipes")
def create_recipe_dashboard(body: RecipeIn, uid: str = Depends(require_auth)):

    result = client.table("recipes").insert({
        "user_id": uid,
        "name": body.name.strip(),
        "servings": body.servings,
    }).execute()
    if not result.data:
        raise HTTPException(status_code=500)
    return {"ok": True, "id": result.data[0]["id"]}


PLAN_DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


class PlanCell(BaseModel):
    week_start: date
    day_of_week: str
    slot_name: str = Field(min_length=1, max_length=50)

    @field_validator("week_start")
    @classmethod
    def validate_monday(cls, v):
        if v.weekday() != 0:
            raise ValueError("week_start must be a Monday")
        return v

    @field_validator("day_of_week")
    @classmethod
    def validate_day(cls, v):
        if v not in PLAN_DAYS:
            raise ValueError("Invalid day_of_week")
        return v


class RecipeBatchItem(RecipeIn):
    ingredients: list[RecipeIngredientIn] = Field(min_length=1, max_length=50)
    plan: PlanCell | None = None


class RecipeBatchIn(BaseModel):
    recipes: list[RecipeBatchItem] = Field(min_length=1, max_length=50)


def _check_plan_cells(uid: str, cells: list[PlanCell]) -> tuple[dict, list]:
    """Returns plan ids by week and the entries without recipe to replace. Raises 409 if a cell is taken."""
    wanted = {(c.week_start, c.day_of_week, c.slot_name) for c in cells}
    if len(wanted) < len(cells):
        raise HTTPException(status_code=409, detail="Meal plan cell already taken")
    plan_ids, orphaned = {}, []
    for week in {c.week_start for c in cells}:
        plan = _get_or_create_plan(uid, week)
        plan_ids[week] = plan["id"]
        slots = plan.get("slots") or ["almuerzo", "cena"]
        if any(c.week_start == week and c.slot_name not in slots for c in cells):
            raise HTTPException(status_code=422, detail="Invalid slot_name")
        entries = (
            client.table("meal_plan_entries")
            .select("id, day_of_week, slot_name, recipe_id")
            .eq("meal_plan_id", plan["id"])
            .execute()
        ).data or []
        for e in entries:
            if (week, e["day_of_week"], e["slot_name"]) not in wanted:
                continue
            if e["recipe_id"]:
                raise HTTPException(status_code=409, detail="Meal plan cell already taken")
            orphaned.append(e["id"])
    return plan_ids, orphaned


@router.post("/recipes/batch")
def create_recipe_batch(body: RecipeBatchIn, uid: str = Depends(require_auth)):
    """Adds new recipes and plans the ones that bring a free meal plan cell.

    Existing recipes are not changed, only planned. If a step fails, the new recipes are deleted.
    """
    requested = {}
    for r in body.recipes:
        requested.setdefault(normalize(r.name.strip()), r)
    planned = {key: r.plan for key, r in requested.items() if r.plan}
    plan_ids, orphaned = _check_plan_cells(uid, list(planned.values()))

    existing = client.table("recipes").select("id, name").eq("user_id", uid).execute().data or []
    ids = {normalize(r["name"].strip()): r["id"] for r in existing}
    new = {key: r for key, r in requested.items() if key not in ids}
    created, saved = [], []
    try:
        if new:
            created = client.table("recipes").insert([
                {"user_id": uid, "name": r.name.strip(), "servings": r.servings}
                for r in new.values()
            ]).execute().data or []
            ids.update({normalize(r["name"]): r["id"] for r in created})
            saved = client.table("recipe_ingredients").insert([
                {
                    "recipe_id": ids[key],
                    "item": normalize(i.item),
                    "quantity": i.quantity,
                    "unit": i.unit,
                }
                for key, r in new.items() for i in r.ingredients
            ]).execute().data or []
        if orphaned:
            client.table("meal_plan_entries").delete().in_("id", orphaned).execute()
        if planned:
            client.table("meal_plan_entries").insert([
                {
                    "meal_plan_id": plan_ids[cell.week_start],
                    "day_of_week": cell.day_of_week,
                    "slot_name": cell.slot_name,
                    "recipe_id": ids[key],
                }
                for key, cell in planned.items()
            ]).execute()
    except Exception:
        if created:
            client.table("recipes").delete().in_("id", [r["id"] for r in created]).eq("user_id", uid).execute()
        raise

    by_recipe = {r["id"]: [] for r in created}
    for i in saved:
        by_recipe[i["recipe_id"]].append({f: i[f] for f in ("id", "item", "quantity", "unit")})
    return {"ok": True, "recipes": [
        {"id": r["id"], "name": r["name"], "servings": r["servings"], "ingredients": by_recipe[r["id"]]}
        for r in created
    ]}


@router.delete("/recipes/{recipe_id}")
def delete_recipe_dashboard(recipe_id: str, uid: str = Depends(require_auth)):

    result = (
        client.table("recipes")
        .select("id")
        .eq("id", recipe_id)
        .eq("user_id", uid)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404)
    client.table("recipes").delete().eq("id", recipe_id).eq("user_id", uid).execute()
    return {"ok": True}


@router.post("/recipes/{recipe_id}/ingredients")
def add_ingredient_dashboard(
    recipe_id: str, body: RecipeIngredientIn, uid: str = Depends(require_auth)
):

    recipe = (
        client.table("recipes")
        .select("id")
        .eq("id", recipe_id)
        .eq("user_id", uid)
        .execute()
    )
    if not recipe.data:
        raise HTTPException(status_code=404)
    result = client.table("recipe_ingredients").insert({
        "recipe_id": recipe_id,
        "item": normalize(body.item),
        "quantity": body.quantity,
        "unit": body.unit,
    }).execute()
    if not result.data:
        raise HTTPException(status_code=500)
    return {"ok": True, "id": result.data[0]["id"]}


@router.patch("/recipes/{recipe_id}/ingredients/{ing_id}")
def update_ingredient_dashboard(
    recipe_id: str, ing_id: str, body: RecipeIngredientUpdate,
    uid: str = Depends(require_auth)
):

    recipe = (
        client.table("recipes")
        .select("id")
        .eq("id", recipe_id)
        .eq("user_id", uid)
        .execute()
    )
    if not recipe.data:
        raise HTTPException(status_code=404)
    data = body.model_dump(exclude_unset=True)
    if "item" in data and data["item"]:
        data["item"] = normalize(data["item"])
    if data:
        client.table("recipe_ingredients").update(data).eq("id", ing_id).eq("recipe_id", recipe_id).execute()
    return {"ok": True}


@router.delete("/recipes/{recipe_id}/ingredients/{ing_id}")
def delete_ingredient_dashboard(
    recipe_id: str, ing_id: str, uid: str = Depends(require_auth)
):

    recipe = (
        client.table("recipes")
        .select("id")
        .eq("id", recipe_id)
        .eq("user_id", uid)
        .execute()
    )
    if not recipe.data:
        raise HTTPException(status_code=404)
    client.table("recipe_ingredients").delete().eq("id", ing_id).eq("recipe_id", recipe_id).execute()
    return {"ok": True}


class MealPlanEntryIn(BaseModel):
    week_start: str
    day_of_week: str = Field(min_length=1, max_length=20)
    slot_name: str = Field(min_length=1, max_length=50)
    recipe_id: str | None = None


class SlotsUpdate(BaseModel):
    slots: list[str] = Field(min_length=1, max_length=10)

    @field_validator("slots")
    @classmethod
    def validate_slot_names(cls, v):
        for s in v:
            if len(s) < 1 or len(s) > 50:
                raise ValueError("Each slot name must be 1–50 characters")
        return v


def _get_or_create_plan(uid: str, week_start: date) -> dict:
    result = (
        client.table("meal_plans")
        .select("id, slots")
        .eq("user_id", uid)
        .eq("week_start", week_start.isoformat())
        .limit(1)
        .execute()
    )
    if result.data:
        return result.data[0]
    ins = client.table("meal_plans").insert({
        "user_id": uid,
        "week_start": week_start.isoformat(),
        "slots": ["almuerzo", "cena"],
    }).execute()
    return ins.data[0]


@router.get("/meal-plan")
def get_meal_plan(week: str | None = None, uid: str = Depends(require_auth)):

    try:
        week_start = date.fromisoformat(week) if week else today_local() - timedelta(days=today_local().weekday())
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid week date")

    plan_row = _get_or_create_plan(uid, week_start)
    entries = (
        client.table("meal_plan_entries")
        .select("id, day_of_week, slot_name, recipe_id, recipes(name)")
        .eq("meal_plan_id", plan_row["id"])
        .execute()
    ).data or []

    return {
        "plan_id": plan_row["id"],
        "week_start": week_start.isoformat(),
        "slots": plan_row.get("slots") or ["almuerzo", "cena"],
        "entries": [
            {
                "id": e["id"],
                "day_of_week": e["day_of_week"],
                "slot_name": e["slot_name"],
                "recipe_id": e["recipe_id"],
                "recipe_name": (e.get("recipes") or {}).get("name"),
            }
            for e in entries
        ],
    }


@router.post("/meal-plan/entries")
def upsert_meal_plan_entry(body: MealPlanEntryIn, uid: str = Depends(require_auth)):

    if body.day_of_week not in PLAN_DAYS:
        raise HTTPException(status_code=422, detail="Invalid day_of_week")
    try:
        week_start = date.fromisoformat(body.week_start)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid week_start")

    if body.recipe_id:
        recipe_check = (
            client.table("recipes")
            .select("id")
            .eq("id", body.recipe_id)
            .eq("user_id", uid)
            .execute()
        )
        if not recipe_check.data:
            raise HTTPException(status_code=404, detail="Recipe not found")

    plan_row = _get_or_create_plan(uid, week_start)
    plan_id = plan_row["id"]

    existing = (
        client.table("meal_plan_entries")
        .select("id")
        .eq("meal_plan_id", plan_id)
        .eq("day_of_week", body.day_of_week)
        .eq("slot_name", body.slot_name)
        .limit(1)
        .execute()
    )

    if body.recipe_id is None:
        if existing.data:
            client.table("meal_plan_entries").delete().eq("id", existing.data[0]["id"]).execute()
        return {"ok": True, "entry_id": None}

    if existing.data:
        client.table("meal_plan_entries").update({"recipe_id": body.recipe_id}).eq("id", existing.data[0]["id"]).execute()
        entry_id = existing.data[0]["id"]
    else:
        result = client.table("meal_plan_entries").insert({
            "meal_plan_id": plan_id,
            "day_of_week": body.day_of_week,
            "slot_name": body.slot_name,
            "recipe_id": body.recipe_id,
        }).execute()
        entry_id = result.data[0]["id"]

    return {"ok": True, "entry_id": entry_id}


@router.patch("/meal-plan/{plan_id}/slots")
def update_plan_slots(plan_id: str, body: SlotsUpdate, uid: str = Depends(require_auth)):

    result = (
        client.table("meal_plans")
        .select("id")
        .eq("id", plan_id)
        .eq("user_id", uid)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404)
    client.table("meal_plans").update({"slots": body.slots}).eq("id", plan_id).execute()
    return {"ok": True}


@router.post("/meal-plan/{plan_id}/shopping")
def generate_shopping(plan_id: str, uid: str = Depends(require_auth)):

    result = (
        client.table("meal_plans")
        .select("id")
        .eq("id", plan_id)
        .eq("user_id", uid)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404)

    entries = (
        client.table("meal_plan_entries")
        .select("recipe_id")
        .eq("meal_plan_id", plan_id)
        .not_.is_("recipe_id", "null")
        .execute()
    ).data or []
    recipe_ids = list({e["recipe_id"] for e in entries})

    if not recipe_ids:
        return {"added": [], "confirm": []}

    ingredients = (
        client.table("recipe_ingredients")
        .select("item, quantity, unit")
        .in_("recipe_id", recipe_ids)
        .execute()
    ).data or []

    grouped: dict[str, dict] = {}
    for ing in ingredients:
        key = normalize(ing["item"])
        if key not in grouped:
            grouped[key] = {"quantity": ing.get("quantity"), "unit": ing.get("unit")}
        else:
            existing = grouped[key]
            if existing["unit"] == ing.get("unit") and existing["quantity"] is not None and ing.get("quantity") is not None:
                existing["quantity"] = float(existing["quantity"]) + float(ing["quantity"])
            else:
                existing["quantity"] = None
                existing["unit"] = None
    unique_items = grouped

    pantry = (
        client.table("pantry")
        .select("id, item, current_quantity")
        .eq("user_id", uid)
        .execute()
    ).data or []
    pantry_map = {normalize(p["item"]): p for p in pantry}

    added = []
    confirm = []

    for item in sorted(unique_items):
        info = unique_items[item]
        qty = info["quantity"]
        unit = info["unit"]
        entry = pantry_map.get(item)
        if entry is None or entry["current_quantity"] == 0:
            existing = (
                client.table("shopping_list")
                .select("id")
                .eq("user_id", uid)
                .eq("item", item)
                .eq("checked", False)
                .execute()
            )
            if not existing.data:
                row = {"user_id": uid, "item": item, "source": "meal_plan", "checked": False}
                if qty is not None:
                    row["quantity"] = int(round(float(qty)))
                if unit:
                    row["unit"] = unit
                client.table("shopping_list").insert(row).execute()
            added.append({"item": item, "quantity": qty, "unit": unit})
        else:
            confirm.append({
                "item": item,
                "current_quantity": entry["current_quantity"],
                "pantry_id": entry["id"],
            })

    return {"added": added, "confirm": confirm}


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    starts_at: str
    ends_at: str | None = None
    category: str = "otro"


@router.get("/events")
def list_events(uid: str = Depends(require_auth)):
    from datetime import datetime, timezone as tz
    now_iso = datetime.now(tz.utc).isoformat()
    result = (
        client.table("events")
        .select("id, title, starts_at, ends_at, category")
        .eq("user_id", uid)
        .gte("starts_at", now_iso)
        .order("starts_at")
        .limit(50)
        .execute()
    )
    return result.data or []


@router.post("/events")
def create_event(body: EventIn, uid: str = Depends(require_auth)):
    row = {
        "user_id": uid,
        "title": body.title,
        "starts_at": body.starts_at,
        "ends_at": body.ends_at,
        "category": body.category,
    }
    result = client.table("events").insert(row).execute()
    if not result.data:
        raise HTTPException(status_code=500)
    return result.data[0]


@router.delete("/events/{event_id}")
def delete_event(event_id: str, uid: str = Depends(require_auth)):
    result = (
        client.table("events")
        .select("id")
        .eq("id", event_id)
        .eq("user_id", uid)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404)
    client.table("events").delete().eq("id", event_id).execute()
    return {"ok": True}


class ModuleToggle(BaseModel):
    enabled: bool


@router.get("/modules")
def get_modules(uid: str = Depends(require_auth)):
    result = (
        client.table("user_modules")
        .select("module, enabled")
        .eq("user_id", uid)
        .execute()
    )
    module_map = {r["module"]: r["enabled"] for r in (result.data or [])}
    all_modules = ["dinero", "tiempo", "despensa", "comida", "calendario", "recordatorios"]
    return {m: module_map.get(m, True) for m in all_modules}


@router.patch("/modules/{module}")
def update_module(module: str, body: ModuleToggle, uid: str = Depends(require_auth)):
    allowed = {"dinero", "tiempo", "despensa", "comida", "calendario", "recordatorios"}
    if module not in allowed:
        raise HTTPException(status_code=400, detail="Módulo no válido")
    existing = (
        client.table("user_modules")
        .select("user_id")
        .eq("user_id", uid)
        .eq("module", module)
        .execute()
    )
    if existing.data:
        client.table("user_modules").update({"enabled": body.enabled}).eq("user_id", uid).eq("module", module).execute()
    else:
        client.table("user_modules").insert({"user_id": uid, "module": module, "enabled": body.enabled}).execute()
    bust_module_cache(uid)
    return {"ok": True}


@router.patch("/pantry/{item_id}/restock")
def restock_pantry_item(item_id: str, uid: str = Depends(require_auth)):

    result = (
        client.table("pantry")
        .select("item, desired_quantity")
        .eq("id", item_id)
        .eq("user_id", uid)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404)
    desired = result.data[0]["desired_quantity"]
    client.table("pantry").update({"current_quantity": desired}).eq("id", item_id).eq("user_id", uid).execute()
    _check_listed(uid, [result.data[0]["item"]])
    return {"ok": True}
