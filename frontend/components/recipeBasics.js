import { PANTRY_BASICS, normalize } from "./pantryBasics.js";

function ing(item, quantity = null, unit = null) {
  return { item, quantity, unit };
}

export const RECIPE_BASICS = [
  {
    name: "Tallarines con salsa", group: "Rápidos",
    ingredients: [
      ing("Fideos", 200, "g"), ing("Salsa de tomate", 1, "sobres"), ing("Sal"),
    ],
  },
  {
    name: "Arroz con huevo", group: "Rápidos",
    ingredients: [
      ing("Arroz", 150, "g"), ing("Huevos", 2, "unidades"), ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Fideos con atún", group: "Rápidos",
    ingredients: [
      ing("Fideos", 200, "g"), ing("Atún", 1, "latas"), ing("Cebolla", 1, "unidades"),
      ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Avena con leche", group: "Rápidos",
    ingredients: [
      ing("Avena", 80, "g"), ing("Leche", 400, "ml"), ing("Azúcar"),
    ],
  },
  {
    name: "Pan con palta y huevo", group: "Rápidos",
    ingredients: [
      ing("Marraquetas", 2, "unidades"), ing("Palta", 1, "unidades"), ing("Huevos", 4, "unidades"),
      ing("Mantequilla"), ing("Té"), ing("Sal"),
    ],
  },
  {
    name: "Puré con vienesas", group: "Rápidos",
    ingredients: [
      ing("Papas", 4, "unidades"), ing("Vienesas", 4, "unidades"), ing("Leche", 100, "ml"),
      ing("Mantequilla"), ing("Sal"),
    ],
  },
  {
    name: "Completos", group: "Rápidos",
    ingredients: [
      ing("Vienesas", 4, "unidades"), ing("Pan de completo", 4, "unidades"),
      ing("Tomate", 2, "unidades"), ing("Palta", 1, "unidades"), ing("Mayonesa"),
    ],
  },
  {
    name: "Pollo con arroz", group: "Rápidos",
    ingredients: [
      ing("Pollo", 2, "presas"), ing("Arroz", 150, "g"), ing("Ajo", 1, "dientes"),
      ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Lentejas con arroz", group: "Con más tiempo",
    ingredients: [
      ing("Lentejas", 200, "g"), ing("Arroz", 50, "g"), ing("Zapallo", 200, "g"),
      ing("Zanahoria", 1, "unidades"), ing("Cebolla", 1, "unidades"), ing("Ajo", 1, "dientes"),
      ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Tortilla de acelga", group: "Con más tiempo",
    ingredients: [
      ing("Acelga", 1, "paquetes"), ing("Huevos", 4, "unidades"), ing("Cebolla", 1, "unidades"),
      ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Crema de zapallo", group: "Con más tiempo",
    ingredients: [
      ing("Zapallo", 500, "g"), ing("Papas", 1, "unidades"), ing("Leche", 100, "ml"),
      ing("Cebolla", 1, "unidades"), ing("Ajo", 1, "dientes"), ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Porotos con riendas", group: "Con más tiempo",
    ingredients: [
      ing("Porotos", 200, "g"), ing("Fideos", 80, "g"), ing("Zapallo", 200, "g"),
      ing("Longaniza", 1, "unidades"), ing("Cebolla", 1, "unidades"), ing("Ajo", 1, "dientes"),
      ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Pescado frito con ensalada chilena", group: "Con más tiempo",
    ingredients: [
      ing("Merluza", 2, "filetes"), ing("Harina", 100, "g"), ing("Huevos", 1, "unidades"),
      ing("Tomate", 2, "unidades"), ing("Cebolla", 1, "unidades"), ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Charquicán", group: "Con más tiempo",
    ingredients: [
      ing("Carne molida", 250, "g"), ing("Papas", 3, "unidades"), ing("Zapallo", 300, "g"),
      ing("Choclo", 1, "unidades"), ing("Zanahoria", 1, "unidades"), ing("Cebolla", 1, "unidades"),
      ing("Huevos", 2, "unidades"), ing("Ajo", 1, "dientes"), ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Cazuela de pollo", group: "Con más tiempo",
    ingredients: [
      ing("Pollo", 2, "presas"), ing("Papas", 2, "unidades"), ing("Zapallo", 200, "g"),
      ing("Choclo", 1, "unidades"), ing("Zanahoria", 1, "unidades"), ing("Porotos verdes", 100, "g"),
      ing("Arroz", 50, "g"), ing("Cebolla", 1, "unidades"), ing("Ajo", 1, "dientes"),
      ing("Aceite"), ing("Sal"),
    ],
  },
  {
    name: "Pastel de papas", group: "Con más tiempo",
    ingredients: [
      ing("Papas", 5, "unidades"), ing("Carne molida", 250, "g"), ing("Leche", 100, "ml"),
      ing("Mantequilla"), ing("Huevos", 2, "unidades"), ing("Cebolla", 2, "unidades"),
      ing("Aceite"), ing("Sal"),
    ],
  },
];

const PANTRY_NAMES = new Set(PANTRY_BASICS.map(b => normalize(b.item)));

export function outsidePantryBasics(recipe) {
  return recipe.ingredients
    .filter(i => !PANTRY_NAMES.has(normalize(i.item)))
    .map(i => i.item);
}

export function ingredientsToBuy(recipe, despensa) {
  const items = Object.values(despensa || {}).flat();
  if (items.length === 0) return outsidePantryBasics(recipe);
  const inStock = new Set(items.filter(i => i.current_quantity > 0).map(i => normalize(i.item)));
  return recipe.ingredients.filter(i => !inStock.has(normalize(i.item))).map(i => i.item);
}

export function missingRecipes(recipes) {
  const owned = new Set(recipes.map(r => normalize(r.name.trim())));
  return RECIPE_BASICS.filter(b => !owned.has(normalize(b.name)));
}
