import { useEffect, useState } from "react";
import { formatWeekLabel, getMonday, toISODate } from "./MealPlanSection.jsx";
import { ingredientsToBuy } from "./recipeBasics.js";
import modal from "./SettingsModal.module.css";
import styles from "./PantryBasicsModal.module.css";
import own from "./RecipeBasicsModal.module.css";

const SERVINGS = 2;

export function weekToPlan(today) {
  const monday = getMonday(today);
  const weekEnding = [5, 6, 0].includes(today.getDay());
  if (weekEnding) monday.setDate(monday.getDate() + 7);
  return toISODate(monday);
}

export default function RecipeBasicsModal({ basics, despensa, onClose, onSaved }) {
  const [removed, setRemoved] = useState(() => new Set());
  const [planWeek, setPlanWeek] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [weekStart] = useState(() => weekToPlan(new Date()));

  useEffect(() => {
    function handleKey(e) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const chosen = basics.filter(b => !removed.has(b.name));
  const hasPantry = Object.values(despensa || {}).flat().length > 0;
  const days = [...new Set(basics.map(b => b.day))];

  function describeMissing(recipe) {
    const missing = ingredientsToBuy(recipe, despensa).join(", ").toLowerCase();
    if (missing) return hasPantry ? `te falta ${missing}` : missing;
    return hasPantry ? "tienes todo" : "solo despensa básica";
  }

  function toggle(name) {
    setRemoved(prev => {
      const next = new Set(prev);
      if (!next.delete(name)) next.add(name);
      return next;
    });
  }

  function toggleAll() {
    setRemoved(new Set(chosen.length === 0 ? [] : basics.map(b => b.name)));
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      const res = await fetch("/api/dashboard/recipes/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          week_start: planWeek ? weekStart : null,
          recipes: chosen.map(r => ({
            name: r.name,
            servings: SERVINGS,
            day_of_week: r.day,
            slot_name: r.slot,
            ingredients: r.ingredients,
          })),
        }),
      });
      if (!res.ok) throw new Error();
      const { recipes } = await res.json();
      onSaved(recipes, planWeek ? weekStart : null);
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
          Una semana típica, para {SERVINGS} personas. Bajo cada receta está lo que{" "}
          {hasPantry ? "te falta según tu despensa." : "necesitas aparte de la despensa básica."}
        </p>

        <button type="button" className={styles.linkBtn} onClick={toggleAll}>
          {chosen.length === 0 ? "Poner todas" : "Quitar todas"}
        </button>

        <div className={styles.list}>
          {days.map(day => (
            <section key={day}>
              <h3 className={`${styles.category} ${own.day}`}>{day}</h3>
              <ul className={styles.rows}>
                {basics.filter(r => r.day === day).map(r => {
                  const included = !removed.has(r.name);
                  return (
                    <li key={r.name} className={styles.row}>
                      <span className={included ? styles.name : styles.nameOff}>
                        {r.name}
                        <span className={styles.unit}>
                          <span className={own.slot}>{r.slot}</span>
                          {" · "}
                          {describeMissing(r)}
                        </span>
                      </span>
                      <button
                        type="button"
                        className={included ? styles.removeBtn : styles.owned}
                        onClick={() => toggle(r.name)}
                        aria-label={`${included ? "Quitar" : "Volver a poner"} ${r.name}`}
                      >
                        {included ? "×" : "Poner"}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>

        <div className={styles.footer}>
          {error && <p className={modal.errorMsg} role="alert">{error}</p>}
          <label className={own.planOption}>
            <input type="checkbox" checked={planWeek} onChange={e => setPlanWeek(e.target.checked)} />
            <span>
              Ponerlas en el plan de la semana del {formatWeekLabel(weekStart)}. Lo que ya
              tengas planificado no cambia.
            </span>
          </label>
          <button
            type="button"
            className={`${modal.primaryBtn} ${styles.saveBtn}`}
            onClick={handleSave}
            disabled={saving || chosen.length === 0}
          >
            {saving
              ? "Guardando…"
              : `Guardar ${chosen.length} ${chosen.length === 1 ? "receta" : "recetas"}`}
          </button>
        </div>
      </div>
    </div>
  );
}
