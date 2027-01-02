export const PANTRY_BASICS = [
  { item: "Arroz", unit: "kilos", quantity: 2, category: "cocina" },
  { item: "Fideos", unit: "paquetes", quantity: 3, category: "cocina" },
  { item: "Lentejas", unit: "kilos", quantity: 1, category: "cocina" },
  { item: "Porotos", unit: "kilos", quantity: 1, category: "cocina" },
  { item: "Avena", unit: "bolsas", quantity: 1, category: "cocina" },
  { item: "Harina", unit: "kilos", quantity: 1, category: "cocina" },
  { item: "Azúcar", unit: "kilos", quantity: 1, category: "cocina" },
  { item: "Sal", unit: "paquetes", quantity: 1, category: "cocina" },
  { item: "Aceite", unit: "botellas", quantity: 1, category: "cocina" },
  { item: "Salsa de tomate", unit: "sobres", quantity: 3, category: "cocina" },
  { item: "Atún", unit: "latas", quantity: 3, category: "cocina" },
  { item: "Huevos", unit: "unidades", quantity: 12, category: "cocina" },
  { item: "Leche", unit: "litros", quantity: 4, category: "cocina" },
  { item: "Mantequilla", unit: "panes", quantity: 1, category: "cocina" },
  { item: "Café", unit: "frascos", quantity: 1, category: "cocina" },
  { item: "Té", unit: "cajas", quantity: 1, category: "cocina" },
  { item: "Cebolla", unit: "unidades", quantity: 3, category: "cocina" },
  { item: "Ajo", unit: "cabezas", quantity: 1, category: "cocina" },
  { item: "Papel higiénico", unit: "rollos", quantity: 8, category: "baño" },
  { item: "Jabón", unit: "unidades", quantity: 2, category: "baño" },
  { item: "Shampoo", unit: "botellas", quantity: 1, category: "baño" },
  { item: "Pasta de dientes", unit: "tubos", quantity: 1, category: "baño" },
  { item: "Desodorante", unit: "unidades", quantity: 1, category: "baño" },
  { item: "Detergente", unit: "botellas", quantity: 1, category: "otros" },
  { item: "Lavalozas", unit: "botellas", quantity: 1, category: "otros" },
  { item: "Cloro", unit: "botellas", quantity: 1, category: "otros" },
  { item: "Esponjas", unit: "unidades", quantity: 2, category: "otros" },
  { item: "Toalla de papel", unit: "rollos", quantity: 2, category: "otros" },
  { item: "Bolsas de basura", unit: "rollos", quantity: 1, category: "otros" },
];

export function normalize(text) {
  return text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

export function missingBasics(despensa) {
  const owned = new Set(Object.values(despensa).flat().map(i => normalize(i.item)));
  return PANTRY_BASICS.filter(b => !owned.has(normalize(b.item)));
}
