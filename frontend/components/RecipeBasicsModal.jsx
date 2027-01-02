import { useEffect, useState } from "react";
import { ingredientsToBuy } from "./recipeBasics.js";
import modal from "./SettingsModal.module.css";
import styles from "./PantryBasicsModal.module.css";

const SERVINGS = 2;

export default function RecipeBasicsModal({ basics, despensa, onClose, onSaved }) {
  const [selected, setSelected] = useState(() => new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    function handleKey(e) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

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
      const next = new Set(prev);
      if (!next.delete(name)) next.add(name);
      return next;
    });
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      const res = await fetch("/api/dashboard/recipes/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipes: chosen.map(r => ({
            name: r.name,
            servings: SERVINGS,
            ingredients: r.ingredients,
          })),
        }),
      });
      if (!res.ok) throw new Error();
      const { recipes } = await res.json();
      onSaved(recipes);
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
                  <li key={r.name} className={styles.row}>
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
