"""
WhatsApp message router — entry point is route(message, user).

Routing order:
  1. Batch expense shortcut (regex, fast path)
  2. Pantry-add despensa/lista shortcuts (requires pending MCP context)
  3. Confirm/cancel shortcuts (sí/no/ok/…)
  4. Manual regex chain (all intents, in priority order)
  5. AI classify → _dispatch (returns None on miss → fallthrough)
  6. Fallback hint

See patterns.py for all compiled regexes.
See dispatch.py for helpers and _dispatch.
See handlers/__init__.py for the full handler API surface.
See copy.py for HELP_TEXT and static strings.
"""
import re
import warnings

from app.patterns import (
    BATCH_EXPENSE_PATTERN,
    CONFIRM_SHORTCUT_PATTERN,
    CANCEL_SHORTCUT_PATTERN,
    EXPENSE_PATTERN,
    AMBIGUOUS_EXPENSE_PATTERN,
    SUMMARY_PATTERN,
    BUDGET_SET_PATTERN,
    TODO_ADD_PATTERN,
    TODO_LIST_PATTERN,
    TODO_DONE_PATTERN,
    TODO_DELETE_PATTERN,
    NECESITO_COMPRAR_PATTERN,
    SHOPPING_ADD_PATTERN,
    SHOPPING_LIST_PATTERN,
    PANTRY_ADD_PATTERN,
    PANTRY_LIST_PATTERN,
    PANTRY_CONSUME_PATTERN,
    PANTRY_SET_STOCK_PATTERN,
    PANTRY_SET_STOCK_QTY_LAST_PATTERN,
    PANTRY_RESTOCK_ALL_PATTERN,
    PANTRY_RESTOCK_PATTERN,
    WAITING_ADD_PATTERN,
    WAITING_LIST_PATTERN,
    WAITING_RESOLVE_PATTERN,
    EVENT_ADD_PATTERN,
    EVENT_LIST_PATTERN,
    EVENT_DELETE_PATTERN,
    RECIPE_NEW_PATTERN,
    RECIPE_LIST_PATTERN,
    RECIPE_SHOW_PATTERN,
    RECIPE_MATCH_PATTERN,
    RECIPE_SUGGEST_PATTERN,
    RECIPE_CHOOSE_PATTERN,
    REMINDER_SET_PATTERN,
    ME_LLAMO_PATTERN,
    TABLERO_PATTERN,
    HELP_PATTERN,
    CONFIRM_PATTERN,
    CANCEL_PATTERN,
)
from app.copy import HELP_TEXT, _CATEGORY_PROMPT
from app.llm import classify
from app.handlers.onboarding import is_onboarding, handle_onboarding
from app.handlers.utils import parse_clp_amount
from app.handlers.modules import is_enabled, module_for_intent, MODULE_DISABLED_MSG
from app.handlers.events import add_event, list_events, delete_event
from app.handlers.reminders import stage_reminder
from app.handlers.timeparse import parse_when, question_for, extract_fragment, parse_recur, extract_recur_fragment
from app.dispatch import (
    _dispatch,
    _handle_confirm,
    _handle_cancel,
    _handle_bought,
    _handle_set_name,
    _dashboard_reply,
    _hint_for_message,
    _handle_pantry_category_choice,
    _handle_ambiguous_expense,
)
from app.handlers import (
    save_expense,
    handle_batch_create,
    get_week_summary,
    set_budget,
    add_todo,
    list_todos,
    complete_todo,
    delete_todo,
    add_to_shopping,
    list_shopping,
    handle_pantry_add_create,
    handle_pantry_add_confirm_despensa,
    handle_pantry_add_confirm_lista,
    add_pantry_item,
    list_pantry,
    consume_pantry_item,
    set_pantry_stock,
    restock_all_pantry,
    add_waiting,
    list_waiting,
    resolve_waiting,
    nueva_receta,
    list_recipes,
    show_recipe,
    que_puedo_hacer,
    sugerir_recetas,
    elegir_receta,
)
from app.mcp import client as mcp



def _module_guard(intent_name: str, user: dict) -> str | None:
    module = module_for_intent(intent_name)
    if module and not is_enabled(user, module):
        return MODULE_DISABLED_MSG
    return None


_MAX_MSG_CHARS = 2000


def route(message: str, user: dict) -> str:
    if is_onboarding(user):
        return handle_onboarding(message, user)

    message = message.strip()[:_MAX_MSG_CHARS]

    match = BATCH_EXPENSE_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_expense", user):
            return guard
        raw_amount = match.group(1)
        amount = parse_clp_amount(raw_amount)
        if amount is None:
            return "Los montos van en pesos enteros. Ejemplo: _gasté 5000 en almuerzo_"
        items_csv = match.group(2).strip()
        _, reply = handle_batch_create(message, amount, items_csv, user)
        return reply

    if re.match(r'^(?:despensa|lista)$', message, re.IGNORECASE):
        pending_id = mcp.find_pending_for_user(user["id"])
        if pending_id:
            try:
                ctx = mcp.receive_result(pending_id)
                if ctx.get("domain") == "pantry_add_batch":
                    if message.lower() == "despensa":
                        return handle_pantry_add_confirm_despensa(pending_id, user)
                    return handle_pantry_add_confirm_lista(pending_id, user)
            except (ValueError, KeyError):
                pass

    if CONFIRM_SHORTCUT_PATTERN.match(message) and mcp.find_pending_for_user(user["id"]):
        return _handle_confirm(user)

    if CANCEL_SHORTCUT_PATTERN.match(message) and mcp.find_pending_for_user(user["id"]):
        return _handle_cancel(user)

    match = EXPENSE_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_expense", user):
            return guard
        raw_amount, description = match.group(1), match.group(2).strip()
        amount = parse_clp_amount(raw_amount)
        if amount is None:
            return "Los montos van en pesos enteros. Ejemplo: _gasté 5000 en almuerzo_"
        return save_expense(amount, description, user)

    match = AMBIGUOUS_EXPENSE_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_expense", user):
            return guard
        raw_amount = match.group(1)
        amount = parse_clp_amount(raw_amount)
        if amount is None:
            return "Los montos van en pesos enteros. Ejemplo: _pagué 5000_"
        description = match.group(2)
        if description:
            return save_expense(amount, description.strip(), user)
        return _handle_ambiguous_expense(amount, message, user)

    if SUMMARY_PATTERN.match(message):
        if guard := _module_guard("get_summary", user):
            return guard
        return get_week_summary(user)

    match = BUDGET_SET_PATTERN.match(message)
    if match:
        if guard := _module_guard("set_budget", user):
            return guard
        amount = parse_clp_amount(match.group(1))
        if amount is None:
            return "Los montos van en pesos enteros. Ejemplo: _presupuesto 600.000_"
        return set_budget(amount, user)

    match = TODO_ADD_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_todo", user):
            return guard
        task_raw = match.group(1).strip()
        priority = "semana"
        if re.match(r'^hoy[:\s]+', task_raw, re.IGNORECASE):
            task_raw = re.sub(r'^hoy[:\s]+', '', task_raw, flags=re.IGNORECASE).strip()
            priority = "hoy"
        elif re.match(r'^mes[:\s]+', task_raw, re.IGNORECASE):
            task_raw = re.sub(r'^mes[:\s]+', '', task_raw, flags=re.IGNORECASE).strip()
            priority = "mes"
        return add_todo(task_raw, user, priority)

    if TODO_LIST_PATTERN.match(message):
        if guard := _module_guard("list_todos", user):
            return guard
        return list_todos(user)

    match = TODO_DONE_PATTERN.match(message)
    if match:
        if guard := _module_guard("complete_todo", user):
            return guard
        return complete_todo(match.group(1).strip(), user)

    match = TODO_DELETE_PATTERN.match(message)
    if match:
        if guard := _module_guard("delete_todo", user):
            return guard
        return delete_todo(match.group(1).strip(), user)

    match = NECESITO_COMPRAR_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_to_shopping", user):
            return guard
        return handle_pantry_add_create(match.group(1).strip(), user)

    match = SHOPPING_ADD_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_to_shopping", user):
            return guard
        return add_to_shopping(match.group(1).strip(), user)

    if SHOPPING_LIST_PATTERN.match(message):
        if guard := _module_guard("list_shopping", user):
            return guard
        return list_shopping(user)

    match = PANTRY_ADD_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_pantry_item", user):
            return guard
        category_raw = match.group(1)
        item = match.group(2).strip()
        qty = int(match.group(3))
        if category_raw:
            return add_pantry_item(item, qty, user, category_raw.lower())
        context_id = mcp.send_context("pantry_add_category", user["id"], {"item": item, "qty": qty})
        mcp.request_action(context_id)
        return _CATEGORY_PROMPT

    if PANTRY_LIST_PATTERN.match(message):
        if guard := _module_guard("list_pantry", user):
            return guard
        return list_pantry(user)

    match = PANTRY_CONSUME_PATTERN.match(message)
    if match:
        if guard := _module_guard("consume_pantry_item", user):
            return guard
        return consume_pantry_item(match.group(1).strip(), user)

    match = PANTRY_SET_STOCK_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_pantry_item", user):
            return guard
        return set_pantry_stock(match.group(2).strip(), int(match.group(1)), user)

    match = PANTRY_SET_STOCK_QTY_LAST_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_pantry_item", user):
            return guard
        return set_pantry_stock(match.group(1).strip(), int(match.group(2)), user)

    if PANTRY_RESTOCK_ALL_PATTERN.match(message):
        if guard := _module_guard("add_pantry_item", user):
            return guard
        return restock_all_pantry(user)

    match = PANTRY_RESTOCK_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_pantry_item", user):
            return guard
        fragment = match.group(1).strip()
        qty_str = match.group(2)
        return _handle_bought(fragment, user, int(qty_str) if qty_str else None)

    match = WAITING_ADD_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_waiting", user):
            return guard
        return add_waiting(match.group(1).strip(), user)

    if WAITING_LIST_PATTERN.match(message):
        if guard := _module_guard("list_waiting", user):
            return guard
        return list_waiting(user)

    match = WAITING_RESOLVE_PATTERN.match(message)
    if match:
        if guard := _module_guard("resolve_waiting", user):
            return guard
        fragment = re.sub(r'^(?:el|la|los|las)\s+', '', match.group(1).strip(), flags=re.IGNORECASE)
        return resolve_waiting(fragment, user)

    match = EVENT_ADD_PATTERN.match(message)
    if match:
        if guard := _module_guard("add_event", user):
            return guard
        captured = match.group(1).strip()
        parsed = parse_when(captured)
        if parsed.when is None:
            return question_for(parsed.problem, "evento: dentista 12 de enero a las 10")
        title = extract_fragment(captured)
        if not title:
            return "¿Cómo se llama el evento? Ejemplo: _evento: dentista 12 de enero a las 10_"
        return add_event(title, parsed.when, user)

    if EVENT_LIST_PATTERN.match(message):
        if guard := _module_guard("list_events", user):
            return guard
        return list_events(user)

    match = EVENT_DELETE_PATTERN.match(message)
    if match:
        if guard := _module_guard("delete_event", user):
            return guard
        return delete_event(match.group(1).strip(), user)

    match = REMINDER_SET_PATTERN.match(message)
    if match:
        if guard := _module_guard("set_reminder", user):
            return guard
        captured = match.group(1).strip()
        parsed = parse_when(captured)
        if parsed.when is None:
            return question_for(parsed.problem, "recuérdame: dentista mañana a las 10")
        recur = parse_recur(captured)
        if recur:
            fragment = extract_recur_fragment(captured)
        else:
            fragment = extract_fragment(captured)
        if not fragment:
            return "No entendí qué debo recordarte. Ejemplo: _recuérdame: dentista mañana a las 10_"
        return stage_reminder(fragment, parsed.when, user, recur=recur, ambiguous=parsed.ambiguous)

    match = RECIPE_NEW_PATTERN.match(message)
    if match:
        if guard := _module_guard("nueva_receta", user):
            return guard
        return nueva_receta(match.group(1).strip(), user)

    if RECIPE_LIST_PATTERN.match(message):
        if guard := _module_guard("list_recipes", user):
            return guard
        return list_recipes(user)

    match = RECIPE_SHOW_PATTERN.match(message)
    if match:
        if guard := _module_guard("show_recipe", user):
            return guard
        fragment = re.sub(r'^de\s+', '', match.group(1).strip(), flags=re.IGNORECASE)
        return show_recipe(fragment, user)

    if RECIPE_MATCH_PATTERN.match(message):
        if guard := _module_guard("que_puedo_hacer", user):
            return guard
        return que_puedo_hacer(user)

    if RECIPE_SUGGEST_PATTERN.match(message):
        if guard := _module_guard("sugerir_recetas", user):
            return guard
        return sugerir_recetas(user)

    match = RECIPE_CHOOSE_PATTERN.match(message)
    if match:
        n = int(match.group(1))
        pending_id = mcp.find_pending_for_user(user["id"])
        if pending_id:
            try:
                ctx_data = mcp.receive_result(pending_id)
                if ctx_data.get("domain") == "pantry_add_category":
                    if guard := _module_guard("add_pantry_item", user):
                        return guard
                    return _handle_pantry_category_choice(n, pending_id, user, ctx_data)
            except (ValueError, KeyError):
                pass
        if guard := _module_guard("elegir_receta", user):
            return guard
        return elegir_receta(n, user)

    match = ME_LLAMO_PATTERN.match(message)
    if match:
        return _handle_set_name(match.group(1), user)

    if TABLERO_PATTERN.match(message):
        return _dashboard_reply()

    if HELP_PATTERN.match(message):
        return HELP_TEXT

    if CONFIRM_PATTERN.match(message):
        return _handle_confirm(user)

    if CANCEL_PATTERN.match(message):
        return _handle_cancel(user)

    intent = classify(message, user)
    if intent:
        try:
            result = _dispatch(intent, message, user)
            if result is not None:
                return result
        except Exception as e:
            warnings.warn(f"AI dispatch failed, falling back to regex: {e}")

    return _hint_for_message(message)
