import { useState } from "react";
import CollapsibleSection from "./CollapsibleSection.jsx";
import styles from "../styles/ShoppingSection.module.css";

function formatAmount({ quantity, unit }) {
  return [quantity, unit].filter(Boolean).join(" ");
}

export default function ShoppingSection({ compras: initial }) {
  const [items, setItems] = useState(initial || []);

  async function handleRestock(id) {
    const snapshot = items;
    setItems(prev => prev.filter(i => i.id !== id));
    const res = await fetch(`/api/dashboard/pantry/${id}/restock`, { method: "PATCH" });
    if (!res.ok) setItems(snapshot);
  }

  async function handleCheck(id) {
    const snapshot = items;
    setItems(prev => prev.filter(i => i.id !== id));
    const res = await fetch(`/api/dashboard/shopping/${id}/check`, { method: "PATCH" });
    if (!res.ok) setItems(snapshot);
  }

  const pantryItems = items.filter(i => i.source === "pantry");

  async function handleRestockAll() {
    const snapshot = items;
    setItems(prev => prev.filter(i => i.source !== "pantry"));
    const res = await fetch("/api/dashboard/pantry/restock-all", { method: "PATCH" });
    if (!res.ok) setItems(snapshot);
  }

  return (
    <CollapsibleSection
      title="Lista de compras"
      description="Acá puedes encontrar ítems que te faltan en tu despensa. También puedes agregar ítems con 'comprar leche'."
      defaultOpen={true}
    >
      {items.length === 0 ? (
        <p className={styles.empty}>Todo está al día.</p>
      ) : (
        <>
          <ul className={styles.list}>
            {items.map(i => (
              <li key={i.id} className={styles.item}>
                <span className={i.source === "lista" ? styles.nameManual : styles.name}>
                  {i.item.charAt(0).toUpperCase() + i.item.slice(1)}
                </span>
                {i.source === "pantry" && (
                  <span className={styles.qty}>
                    {i.requested?.length > 0 && `${i.requested.map(formatAmount).join(" + ")} · `}
                    {i.current_quantity}/{i.desired_quantity}
                  </span>
                )}
                {i.source === "lista" && (i.quantity || i.unit) && (
                  <span className={styles.qty}>
                    {formatAmount(i)}
                  </span>
                )}
                <button
                  className={i.source === "lista" ? styles.btnGhost : styles.btn}
                  onClick={() => i.source === "lista" ? handleCheck(i.id) : handleRestock(i.id)}
                >
                  Compré
                </button>
              </li>
            ))}
          </ul>
          {pantryItems.length > 0 && (
            <button className={styles.btnAll} onClick={handleRestockAll}>
              Compré todo (despensa)
            </button>
          )}
        </>
      )}
    </CollapsibleSection>
  );
}
