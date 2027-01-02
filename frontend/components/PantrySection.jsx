import { useCallback, useState } from "react";
import CollapsibleSection from "./CollapsibleSection.jsx";
import PantryBasicsModal from "./PantryBasicsModal.jsx";
import { missingBasics } from "./pantryBasics.js";
import styles from "../styles/PantrySection.module.css";

const TABS = ["cocina", "baño", "otros"];
const TAB_LABELS = { cocina: "Cocina", baño: "Baño", otros: "Otros" };
const DESCRIPTIONS = {
  cocina: "Proteínas, vegetales, frutas, lácteos…",
  baño: "Medicamentos, cosméticos, desodorantes…",
  otros: "Comida de mascota, pilas, velas…",
};

export default function PantrySection({ despensa: initial, onBasicsSaved }) {
  const [items, setItems] = useState(initial || { cocina: [], baño: [], otros: [] });
  const [activeTab, setActiveTab] = useState("cocina");
  const [newItem, setNewItem] = useState({ item: "", current_quantity: 1, desired_quantity: 1 });
  const [editingId, setEditingId] = useState(null);
  const [editQty, setEditQty] = useState("");

  const [showBasics, setShowBasics] = useState(false);
  const closeBasics = useCallback(() => setShowBasics(false), []);

  const tabItems = items[activeTab] || [];
  const isEmpty = TABS.every(tab => (items[tab] || []).length === 0);
  const basics = missingBasics(items);

  function handleBasicsSaved(added) {
    setItems(prev => Object.fromEntries(TABS.map(tab => [
      tab,
      [...(prev[tab] || []), ...added.filter(i => i.category === tab)]
        .sort((a, b) => a.item.localeCompare(b.item)),
    ])));
    setShowBasics(false);
    onBasicsSaved?.();
  }

  async function handleAdd(e) {
    e.preventDefault();
    if (!newItem.item.trim()) return;
    const body = { ...newItem, category: activeTab };
    const res = await fetch("/api/dashboard/pantry", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) return;
    const { id } = await res.json();
    setItems(prev => ({
      ...prev,
      [activeTab]: [...prev[activeTab], {
        id,
        item: newItem.item,
        desired_quantity: newItem.desired_quantity,
        current_quantity: newItem.current_quantity,
      }],
    }));
    setNewItem({ item: "", current_quantity: 1, desired_quantity: 1 });
  }

  async function handleDelete(id) {
    const snapshot = items;
    setItems(prev => ({
      ...prev,
      [activeTab]: prev[activeTab].filter(i => i.id !== id),
    }));
    const res = await fetch(`/api/dashboard/pantry/${id}`, { method: "DELETE" });
    if (!res.ok) setItems(snapshot);
  }

  async function handleDecrement(id, currentQty) {
    if (currentQty <= 0) return;
    const newQty = currentQty - 1;
    const snapshot = items;
    setItems(prev => ({
      ...prev,
      [activeTab]: prev[activeTab].map(i =>
        i.id === id ? { ...i, current_quantity: newQty } : i
      ),
    }));
    const res = await fetch(`/api/dashboard/pantry/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_quantity: newQty }),
    });
    if (!res.ok) setItems(snapshot);
  }

  function startEdit(id, qty) {
    setEditingId(id);
    setEditQty(String(qty));
  }

  async function commitEdit(id) {
    const qty = parseInt(editQty, 10);
    if (isNaN(qty) || qty < 1) return;
    const snapshot = items;
    setItems(prev => ({
      ...prev,
      [activeTab]: prev[activeTab].map(i =>
        i.id === id ? { ...i, desired_quantity: qty } : i
      ),
    }));
    setEditingId(null);
    const res = await fetch(`/api/dashboard/pantry/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ desired_quantity: qty }),
    });
    if (!res.ok) setItems(snapshot);
  }

  return (
    <CollapsibleSection
      title="Despensa"
      description="Administra tu despensa con 'despensa cocina arroz 3' por WhatsApp. Los ítems bajo stock aparecen automáticamente en la lista de compras."
      defaultOpen={isEmpty}
    >
      {isEmpty && (
        <div className={styles.starter}>
          <p>Tu despensa está vacía. Parte con una lista de productos básicos y ajústala a tu casa.</p>
          <button type="button" className={styles.starterBtn} onClick={() => setShowBasics(true)}>
            Armar despensa básica
          </button>
        </div>
      )}
      {showBasics && (
        <PantryBasicsModal basics={basics} onClose={closeBasics} onSaved={handleBasicsSaved} />
      )}
      <div className={styles.tabs}>
        {TABS.map(tab => (
          <button
            key={tab}
            className={`${styles.tab} ${activeTab === tab ? styles.tabActive : ""}`}
            onClick={() => setActiveTab(tab)}
          >
            {TAB_LABELS[tab]}
          </button>
        ))}
      </div>

      <table className={styles.table}>
        <thead>
          <tr>
            <th>Ítem</th>
            <th>Stock</th>
            <th>Mín.</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {tabItems.map(i => (
            <tr key={i.id}>
              <td className={styles.itemName}>{i.item}</td>
              <td className={styles.qty}>
                <span className={styles.stockRow}>
                  {i.current_quantity}
                  <button
                    type="button"
                    className={styles.decrementBtn}
                    onClick={() => handleDecrement(i.id, i.current_quantity)}
                    disabled={i.current_quantity <= 0}
                    title="Reducir stock"
                  >
                    −
                  </button>
                </span>
              </td>
              <td className={styles.qty}>
                {editingId === i.id ? (
                  <input
                    className={styles.qtyInput}
                    type="number"
                    min="1"
                    value={editQty}
                    onChange={e => setEditQty(e.target.value)}
                    onBlur={() => commitEdit(i.id)}
                    onKeyDown={e => e.key === "Enter" && commitEdit(i.id)}
                    autoFocus
                  />
                ) : (
                  <span
                    className={styles.qtyEditable}
                    onClick={() => startEdit(i.id, i.desired_quantity)}
                    title="Clic para editar"
                  >
                    {i.desired_quantity}
                  </span>
                )}
              </td>
              <td>
                <button className={styles.deleteBtn} onClick={() => handleDelete(i.id)}>×</button>
              </td>
            </tr>
          ))}
          <tr className={styles.addRow}>
            <td>
              <textarea
                className={styles.addInput}
                placeholder={DESCRIPTIONS[activeTab]}
                value={newItem.item}
                rows={2}
                onChange={e => setNewItem(p => ({ ...p, item: e.target.value }))}
                onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); handleAdd(e); } }}
              />
            </td>
            <td className={styles.qty}>
              <input
                className={styles.qtyInput}
                type="number"
                min="0"
                value={newItem.current_quantity}
                onChange={e => setNewItem(p => ({ ...p, current_quantity: parseInt(e.target.value, 10) || 0 }))}
              />
            </td>
            <td className={styles.qty}>
              <input
                className={styles.qtyInput}
                type="number"
                min="1"
                value={newItem.desired_quantity}
                onChange={e => setNewItem(p => ({ ...p, desired_quantity: parseInt(e.target.value, 10) || 1 }))}
              />
            </td>
            <td>
              <button className={styles.addBtn} onClick={handleAdd}>+</button>
            </td>
          </tr>
        </tbody>
      </table>
      {!isEmpty && basics.length > 0 && (
        <button type="button" className={styles.basicsLink} onClick={() => setShowBasics(true)}>
          Agregar productos básicos
        </button>
      )}
    </CollapsibleSection>
  );
}
