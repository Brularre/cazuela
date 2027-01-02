# Cazuela — Database Schema

Live table definitions. Update this file after running any migration
(use `/schema-sync` skill if available).

All tables confirmed live via Supabase MCP on 2026-04-20.

---

## users ✓

Primary identity table. One row per person, reachable by WhatsApp
(`phone`), Telegram (`telegram_id`) or both; at least one is required.
`telegram_id` and the nullable `phone` arrive with
`telegram_migration.sql` (not confirmed live yet).

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| phone | text | unique, nullable, format +56XXXXXXXXX |
| telegram_id | bigint | unique, nullable |
| name | text | nullable |
| currency | text | default 'CLP' |
| anthropic_key | text | nullable, encrypted |
| ai_mode | boolean | default false |
| onboarding_complete | boolean | default false, NOT NULL |
| calendar_token | text | nullable, unguessable token for iCal feed |
| created_at | timestamptz | default now() |

---

## expenses ✓

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | nullable |
| amount | numeric | |
| currency | text | default 'CLP' |
| category | text | one of CATEGORY_KEYWORDS keys + "otros" |
| note | text | nullable, raw user input |
| date | date | default CURRENT_DATE |
| receipt_url | text | nullable |
| created_at | timestamptz | default now() |

**Categories (fixed list):**
comida, transporte, salud, hogar, entretenimiento,
ropa, tecnología, educación, viajes, otros

---

## todos ✓

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | nullable |
| task | text | |
| done | boolean | default false |
| due_date | date | nullable |
| priority | text | hoy \| semana \| mes, default semana |
| remind_at | timestamptz | nullable; when to send reminder |
| remind_sent | boolean | NOT NULL default false |
| recur | text | nullable; recurrence cadence (see allowed values) |
| created_at | timestamptz | default now() |

Allowed `recur` values: `daily`, `weekly`, `mondays`, `tuesdays`,
`wednesdays`, `thursdays`, `fridays`, `saturdays`, `sundays`.
When set, the cron resets `remind_at` to the next occurrence instead of
marking `remind_sent=true`.

Indexes: (remind_at) where remind_sent = false

---

## waiting_on ✓

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | nullable |
| description | text | |
| resolved | boolean | default false |
| created_at | timestamptz | default now() |

---

## shopping_list ✓

Manual shopping list for one-off items (not pantry staples).
Separate from pantry: items here are not stock-tracked.
Dashboard compras section shows both sources. An item that matches a low
pantry item is merged into its row, and restocking it checks both.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | nullable |
| item | text | |
| quantity | integer | nullable |
| unit | text | nullable |
| checked | boolean | default false |
| source | text | default 'manual' |
| created_at | timestamptz | default now() |

---

## budgets ✓

Monthly spending limit per user. Period is always 'mes'
(migrated from 'semana' via `budgets_semana_to_mes.sql`).
The summary also shows a projected monthly estimate
(spend-to-date ÷ elapsed days × days in month).
Upserted on conflict (user_id, period).

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | on delete cascade |
| period | text | always 'mes' |
| amount | numeric | spending limit |
| created_at | timestamptz | default now() |

---


## conversations ✓

Conversation history per user. Currently unused (0 rows).

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | nullable |
| role | text | 'user' \| 'assistant' |
| content | text | |
| created_at | timestamptz | default now() |

---

## otp_codes ✓

Short-lived one-time passwords for dashboard login.
10-minute expiry, marked used after first successful verify.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| phone | text | matches users.phone |
| code | text | 6-digit string |
| expires_at | timestamptz | now() + 10 min |
| used | boolean | default false |
| attempts | integer | default 0, not null |
| created_at | timestamptz | default now() |

---

## login_links (pending migration)

One-time dashboard links sent over Telegram. 10-minute expiry; the row is
deleted when the link is used. RLS on with no policies: service role only.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | NOT NULL, cascade |
| token_hash | text | unique, sha256 of the token |
| expires_at | timestamptz | now() + 10 min |
| created_at | timestamptz | default now() |

---

## mcp_contexts ✓

Stateful conversation contexts for the MCP staging pattern.
Used by the `expense`, `expense_batch`, and `reconciliation`
domains. RLS enabled; TTL = 1 hour.

| Column | Type | Notes |
|--------|------|-------|
| context_id | uuid PK | |
| version | text | default '1.0' |
| domain | text | expense \| expense_batch \| reconciliation \| pantry_add_batch \| recipe_create \| recipe_match \| recipe_suggest \| shopping_add_pending |
| user_id | uuid FK → users(id) | |
| created_at | timestamptz | default now() |
| expires_at | timestamptz | created_at + 3600s |
| status | text | pending \| staged \| confirmed \| rolled_back |
| payload | jsonb | input data (amount, items_csv, etc.) |
| proposed | jsonb | nullable, agent suggestion |
| agent_model | text | stub-v1 or claude-haiku-4-5-20251001 |
| iteration_count | integer | default 0 |

Indexes: (user_id, status), (expires_at)

---

## pantry ✓

Threshold-based stock tracking. Items where
current_quantity < desired_quantity flag as needing restock.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | on delete cascade |
| item | text | free text name |
| desired_quantity | integer | threshold — how many to keep at home |
| current_quantity | integer | starts equal to desired at creation |
| category | text | cocina \| baño \| otros, default 'otros' |
| created_at | timestamptz | default now() |

Unique constraint: (user_id, item)

---

## recipes ✓

Recipes created by the user, with a list of ingredients.
Ingredients are normalized (lowercase, no accents) to match
pantry item names for cross-referencing.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | on delete cascade |
| name | text | recipe display name |
| servings | int | default 2 |
| created_at | timestamptz | default now() |

---

## recipe_ingredients ✓

Ingredients belonging to a recipe. Cascade-deleted with recipe.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| recipe_id | uuid FK → recipes(id) | on delete cascade |
| item | text | normalized ingredient name |
| quantity | numeric | nullable |
| unit | text | nullable (taza, g, kg, etc.) |
| created_at | timestamptz | default now() |

---

## meal_plans ✓

One plan per user per week. week_start is always a Monday.
Unique constraint on (user_id, week_start).

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | on delete cascade |
| week_start | date | Monday of the planned week |
| slots | jsonb | ordered slot names, default '["almuerzo","cena"]' |
| created_at | timestamptz | default now() |

---

## meal_plan_entries ✓

Individual meal slots within a plan. day_of_week is a Spanish
day name (lunes–domingo). slot_name is user-defined (almuerzo,
cena, or any custom name). recipe_id is nullable — a slot can
exist with no recipe assigned yet.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| meal_plan_id | uuid FK → meal_plans(id) | on delete cascade |
| day_of_week | text | lunes/martes/.../domingo |
| slot_name | text | almuerzo/cena/custom |
| recipe_id | uuid FK → recipes(id) | on delete set null |
| created_at | timestamptz | default now() |

---

## user_modules ✓

Per-user feature toggle table. Missing row = module enabled
(opt-out model).

Module keys: `dinero`, `tiempo`, `despensa`, `comida`, `calendario`,
`recordatorios`.

Note: `comida` was split into `despensa` (pantry + shopping) and `comida`
(recipes + meal planning) in the module-split migration. The
`despensa_backfill_migration.sql` preserves `comida=false` for existing
users by backfilling a `despensa=false` row.

| Column | Type | Notes |
|--------|------|-------|
| user_id | uuid FK → users(id) | on delete cascade |
| module | text | feature key |
| enabled | boolean | default true |

Primary key: (user_id, module)

---

## events ✓

Calendar events per user.

Event categories: `trabajo`, `personal`, `salud`, `social`,
`viajes`, `otro` (display/filter only — not load-bearing).

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | gen_random_uuid() |
| user_id | uuid FK → users(id) | on delete cascade |
| title | text | |
| starts_at | timestamptz | not null |
| ends_at | timestamptz | nullable |
| category | text | default 'otro' |
| remind_at | timestamptz | nullable; when to send reminder |
| remind_sent | boolean | NOT NULL default false |
| recur | text | nullable; recurrence cadence (see allowed values) |
| created_at | timestamptz | default now() |

Allowed `recur` values: same as todos. When set, the cron resets
`remind_at` to the next occurrence instead of marking `remind_sent=true`.

Indexes: (user_id, starts_at),
(remind_at) where remind_sent = false

---

## Migrations run (in order)

1. Initial schema — users, expenses, todos, shopping_list,
   notes, wishlist, conversations
   (no file, applied manually early in project)
2. `waiting_on_migration.sql` — waiting_on table
3. `priority_todos_migration.sql` —
   alter todos add column priority
4. `otp_migration.sql` — otp_codes table
5. `mcp_contexts_migration.sql` — mcp_contexts table
6. `pantry_migration.sql` — pantry table
7. `pantry_category_migration.sql` — add category column to pantry
8. `budget_migration.sql` — budgets table
9. `meal_planning` — recipes, recipe_ingredients,
   meal_plans, meal_plan_entries tables
10. `meal_plan_slots_column` — add slots jsonb column
    to meal_plans with default '["almuerzo","cena"]'
11. `budgets_semana_to_mes.sql` — migrate period='semana'
    to period='mes'; align code with monthly budget model
12. `otp_attempts_migration.sql` — add attempts column to otp_codes
13. `pantry_unique_item_migration.sql` — unique constraint
    on pantry(user_id, item)
14. `onboarding_migration.sql` — add onboarding_complete to users;
    existing users set to true
15. `calendar_modules_migration.sql` — user_modules and events
    tables; add calendar_token to users
16. `reminders_migration.sql` — add remind_at + remind_sent
    to todos and events; partial indexes for due-reminder query
17. `recur_migration.sql` — add recur column to todos and events
    with check constraint (daily, weekly, weekday names)
18. `despensa_backfill_migration.sql` — backfill despensa=false
    for any user who had comida=false before the module split
19. `telegram_migration.sql` — users.telegram_id, nullable phone,
    login_links table (not confirmed live yet)
