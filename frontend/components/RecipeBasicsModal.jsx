import { useCallback, useEffect, useState } from "react";
import { DAYS, getMonday, toISODate } from "./MealPlanSection.jsx";
import { ingredientsToBuy } from "./recipeBasics.js";
import modal from "./SettingsModal.module.css";
import styles from "./PantryBasicsModal.module.css";
import own from "./RecipeBasicsModal.module.css";

const SERVINGS = 2;
const DAYS_AHEAD = 7;

export function upcomingDays(today) {
  return Array.from({ length: DAYS_AHEAD }, (_, n) => {
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() + n);
    const day = DAYS[(date.getDay() + 6) % 7];
    return { day, week: toISODate(getMonday(date)), label: `${n === 0 ? "hoy, " : ""}${day} ${date.getDate()}` };
  });
}

async function fetchPlans(weeks) {
  const plans = await Promise.all(weeks.map(async week => {
    const res = await fetch(`/api/dashboard/meal-plan?week=${week}`);
    if (!res.ok) throw new Error();
    return [week, await res.json()];
  }));
  return Object.fromEntries(plans);
}

export default function RecipeBasicsModal({ basics, despensa, onClose, onSaved }) {
  const [selected, setSelected] = useState(() => new Map());
  const [days] = useState(() => upcomingDays(new Date()));
  const [plans, setPlans] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    function handleKey(e) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const loadPlans = useCallback(() => {
    fetchPlans([...new Set(days.map(d => d.week))]).then(setPlans).catch(() => {});
  }, [days]);

  useEffect(loadPlans, [loadPlans]);

  const chosen = basics.filter(b => selected.has(b.name));
  const hasPantry = Object.values(despensa || {}).flat().length > 0;
  const groups = [...new Set(basics.map(b => b.group))];

  function describeMissing(recipe) {
    const missing = ingredientsToBuy(recipe, despensa).join(", ").toLowerCase();
    if (missing) return hasPantry ? `te falta ${missing}` : missing;
    return hasPantry ? "tienes todo" : "solo despensa básica";
  }

  function toggle(name) {
    setSelected(prev => {
      const next = new Map(prev);
      if (!next.delete(name)) next.set(name, "");
      return next;
    });
  }

  function cellKey(day, slot) {
    return JSON.stringify({ week_start: day.week, day_of_week: day.day, slot_name: slot });
  }

  function occupiedBy(recipeName, day, slot) {
    const key = cellKey(day, slot);
    const other = chosen.find(r => r.name !== recipeName && selected.get(r.name) === key);
    const entry = plans[day.week].entries.find(
      e => e.recipe_id && e.day_of_week === day.day && e.slot_name === slot
    );
    return other?.name ?? entry?.recipe_name;
  }

  function renderPlanSelect(recipe) {
    return (
      <select
        className={own.planSelect}
        value={selected.get(recipe.name)}
        onChange={e => setSelected(prev => new Map(prev).set(recipe.name, e.target.value))}
        aria-label={`Cuándo hacer ${recipe.name}`}
      >
        <option value="">Solo guardar en mis recetas</option>
        {plans && days.map(day => (
          <optgroup key={day.label} label={day.label}>
            {plans[day.week].slots.map(slot => {
              const taken = occupiedBy(recipe.name, day, slot);
              return (
                <option key={slot} value={cellKey(day, slot)} disabled={Boolean(taken)}>
                  {day.label}, {slot}{taken ? ` (${taken})` : ""}
                </option>
              );
            })}
          </optgroup>
        ))}
      </select>
    );
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    const planned = chosen.map(r => selected.get(r.name)).filter(Boolean).map(key => JSON.parse(key));
    try {
      const res = await fetch("/api/dashboard/recipes/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipes: chosen.map(r => ({
            name: r.name,
            servings: SERVINGS,
            ingredients: r.ingredients,
            plan: selected.get(r.name) ? JSON.parse(selected.get(r.name)) : null,
          })),
        }),
      });
      if (res.status === 409) {
        loadPlans();
        setError("Ese horario ya está ocupado. Elige otro.");
        setSaving(false);
        return;
      }
      if (!res.ok) throw new Error();
      const { recipes } = await res.json();
      onSaved(recipes, planned.map(c => c.week_start).sort()[0] ?? null);
    } catch {
      setError("No se pudo guardar. Intenta nuevamente.");
      setSaving(false);
    }
  }

  return (
    <div className={modal.overlay}>
      <div className={`${modal.modal} ${styles.modal}`} role="dialog" aria-modal="true" aria-labelledby="recipe-basics-title">
        <div className={modal.header}>
          <h2 id="recipe-basics-title" className={modal.title}>Recetas básicas</h2>
          <button className={modal.closeBtn} onClick={onClose} aria-label="Cerrar">×</button>
        </div>

        <p className={modal.sectionDesc}>
          Elige los platos que quieras agregar, para {SERVINGS} personas. Bajo cada uno está lo que{" "}
          {hasPantry ? "te falta según tu despensa." : "necesitas aparte de la despensa básica."}
        </p>

        <div className={styles.list}>
          {groups.map(group => (
            <section key={group}>
              <h3 className={styles.category}>{group}</h3>
              <ul className={styles.rows}>
                {basics.filter(r => r.group === group).map(r => (
                  <li key={r.name} className={`${styles.row} ${own.row}`}>
                    <span className={styles.name}>
                      {r.name}
                      <span className={styles.unit}>{describeMissing(r)}</span>
                    </span>
                    <button
                      type="button"
                      className={selected.has(r.name) ? styles.missing : styles.owned}
                      onClick={() => toggle(r.name)}
                      aria-pressed={selected.has(r.name)}
                      aria-label={`Elegir ${r.name}`}
                    >
                      {selected.has(r.name) ? "✓ Elegido" : "Elegir"}
                    </button>
                    {selected.has(r.name) && renderPlanSelect(r)}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>

        <div className={styles.footer}>
          {error && <p className={modal.errorMsg} role="alert">{error}</p>}
          <button
            type="button"
            className={`${modal.primaryBtn} ${styles.saveBtn}`}
            onClick={handleSave}
            disabled={saving || chosen.length === 0}
          >
            {saving
              ? "Guardando…"
              : chosen.length === 0
                ? "Elige al menos un plato"
                : `Agregar ${chosen.length} ${chosen.length === 1 ? "receta" : "recetas"}`}
          </button>
        </div>
      </div>
    </div>
  );
}
