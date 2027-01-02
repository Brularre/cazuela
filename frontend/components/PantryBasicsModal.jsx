import { useEffect, useState } from "react";
import modal from "./SettingsModal.module.css";
import styles from "./PantryBasicsModal.module.css";

const CATEGORIES = [["cocina", "Cocina"], ["baño", "Baño"], ["otros", "Otros"]];
const MAX_QUANTITY = 999;

export default function PantryBasicsModal({ basics, onClose, onSaved }) {
  const [rows, setRows] = useState(() =>
    basics.map(b => ({ ...b, included: true, missing: false }))
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    function handleKey(e) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const chosen = rows.filter(r => r.included);
  const missingCount = chosen.filter(r => r.missing).length;

  function updateRow(item, changes) {
    setRows(prev => prev.map(r => (r.item === item ? { ...r, ...changes } : r)));
  }

  function setQuantity(item, value) {
    const quantity = Math.min(MAX_QUANTITY, Math.max(1, parseInt(value, 10) || 1));
    updateRow(item, { quantity: value === "" ? "" : quantity });
  }

  function toggleAll() {
    const included = chosen.length === 0;
    setRows(prev => prev.map(r => ({ ...r, included })));
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      const res = await fetch("/api/dashboard/pantry/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: chosen.map(r => ({
            item: r.item,
            category: r.category,
            desired_quantity: r.quantity || 1,
            current_quantity: r.missing ? 0 : r.quantity || 1,
          })),
        }),
      });
      if (!res.ok) throw new Error();
      const { items } = await res.json();
      onSaved(items);
    } catch {
      setError("No se pudo guardar. Intenta nuevamente.");
      setSaving(false);
    }
  }

  return (
    <div className={modal.overlay}>
      <div className={`${modal.modal} ${styles.modal}`} role="dialog" aria-modal="true" aria-labelledby="basics-title">
        <div className={modal.header}>
          <h2 id="basics-title" className={modal.title}>Despensa básica</h2>
          <button className={modal.closeBtn} onClick={onClose} aria-label="Cerrar">×</button>
        </div>

        <p className={modal.sectionDesc}>
          El número es cuánto quieres tener siempre en casa. Toca “Lo tengo” para
          cambiarlo a “Me falta” y se va a tu lista de compras.
        </p>

        <button type="button" className={styles.linkBtn} onClick={toggleAll}>
          {chosen.length === 0 ? "Poner todos" : "Quitar todos"}
        </button>

        <div className={styles.list}>
          {CATEGORIES.map(([key, label]) => {
            const group = rows.filter(r => r.category === key);
            if (group.length === 0) return null;
            return (
              <section key={key}>
                <h3 className={styles.category}>{label}</h3>
                <ul className={styles.rows}>
                  {group.map(r => (
                    <li key={r.item} className={styles.row}>
                      <span className={r.included ? styles.name : styles.nameOff}>
                        {r.item}
                        <span className={styles.unit}>{r.unit}</span>
                      </span>
                      {r.included ? (
                        <>
                          <button
                            type="button"
                            className={r.missing ? styles.missing : styles.owned}
                            onClick={() => updateRow(r.item, { missing: !r.missing })}
                            aria-label={`${r.item}: ${r.missing ? "me falta" : "lo tengo"}`}
                          >
                            {r.missing ? "Me falta" : "Lo tengo"}
                          </button>
                          <span className={styles.stepper}>
                            <button
                              type="button"
                              onClick={() => setQuantity(r.item, r.quantity - 1)}
                              disabled={r.quantity <= 1}
                              aria-label={`Menos ${r.item}`}
                            >
                              −
                            </button>
                            <input
                              type="number"
                              inputMode="numeric"
                              min="1"
                              max={MAX_QUANTITY}
                              value={r.quantity}
                              onFocus={e => e.target.select()}
                              onChange={e => setQuantity(r.item, e.target.value)}
                              onBlur={() => setQuantity(r.item, r.quantity || 1)}
                              aria-label={`Cantidad de ${r.item}`}
                            />
                            <button
                              type="button"
                              onClick={() => setQuantity(r.item, Number(r.quantity) + 1)}
                              disabled={r.quantity >= MAX_QUANTITY}
                              aria-label={`Más ${r.item}`}
                            >
                              +
                            </button>
                          </span>
                          <button
                            type="button"
                            className={styles.removeBtn}
                            onClick={() => updateRow(r.item, { included: false })}
                            aria-label={`Quitar ${r.item}`}
                          >
                            ×
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className={styles.owned}
                          onClick={() => updateRow(r.item, { included: true })}
                          aria-label={`Volver a poner ${r.item}`}
                        >
                          Poner
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>

        <div className={styles.footer}>
          {error && <p className={modal.errorMsg} role="alert">{error}</p>}
          {missingCount > 0 && (
            <p className={modal.sectionDesc}>
              {missingCount} {missingCount === 1 ? "va" : "van"} a tu lista de compras.
            </p>
          )}
          <button
            type="button"
            className={`${modal.primaryBtn} ${styles.saveBtn}`}
            onClick={handleSave}
            disabled={saving || chosen.length === 0}
          >
            {saving
              ? "Guardando…"
              : `Guardar ${chosen.length} ${chosen.length === 1 ? "producto" : "productos"}`}
          </button>
        </div>
      </div>
    </div>
  );
}
