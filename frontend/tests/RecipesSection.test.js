import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import RecipesSection from "../components/RecipesSection.jsx";
import { weekToPlan } from "../components/RecipeBasicsModal.jsx";
import { PANTRY_BASICS, normalize } from "../components/pantryBasics.js";
import { RECIPE_BASICS, outsidePantryBasics } from "../components/recipeBasics.js";

function openModal(props = {}) {
  render(<RecipesSection recetas={[]} {...props} />);
  fireEvent.click(screen.getByText("Ver recetas básicas"));
  return within(screen.getByRole("dialog"));
}

describe("basic recipes list", () => {
  it("fills every lunch and dinner of the week once", () => {
    const cells = new Set(RECIPE_BASICS.map(r => `${r.day}-${r.slot}`));
    expect(RECIPE_BASICS).toHaveLength(14);
    expect(cells.size).toBe(14);
  });

  it("has no ingredient that is a singular or plural of a pantry name", () => {
    const singular = name => normalize(name).replace(/s$/, "");
    const pantry = new Set(PANTRY_BASICS.map(b => singular(b.item)));
    const nearMisses = RECIPE_BASICS.flatMap(outsidePantryBasics).filter(i => pantry.has(singular(i)));
    expect(nearMisses).toEqual([]);
  });

  it("uses whole quantities and one unit per ingredient, so the shopping list adds up", () => {
    const units = {};
    for (const { item, quantity, unit } of RECIPE_BASICS.flatMap(r => r.ingredients)) {
      if (quantity !== null) expect(Number.isInteger(quantity) && quantity > 0).toBe(true);
      expect(units[item] ?? unit).toBe(unit);
      units[item] = unit;
    }
  });
});

describe("weekToPlan", () => {
  it("plans this week until Thursday and next week from Friday", () => {
    expect(weekToPlan(new Date(2027, 0, 7))).toBe("2027-01-04");
    expect(weekToPlan(new Date(2027, 0, 8))).toBe("2027-01-11");
    expect(weekToPlan(new Date(2027, 0, 10))).toBe("2027-01-11");
  });
});

describe("RecipesSection basics", () => {
  it("saves the kept recipes and the week to plan", async () => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ recipes: [{ id: "1", name: "Charquicán", servings: 2, ingredients: [] }] }),
    });
    const onBasicsSaved = jest.fn();
    const modal = openModal({ onBasicsSaved });
    fireEvent.click(modal.getByLabelText("Quitar Completos"));
    fireEvent.click(modal.getByText("Guardar 13 recetas"));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const [url, options] = global.fetch.mock.calls[0];
    const body = JSON.parse(options.body);
    expect(url).toBe("/api/dashboard/recipes/batch");
    expect(body.recipes.some(r => r.name === "Completos")).toBe(false);
    expect(body.recipes[0]).toMatchObject({ name: "Lentejas con arroz", servings: 2, day_of_week: "lunes", slot_name: "almuerzo" });
    expect(body.week_start).toBe(weekToPlan(new Date()));
    expect(onBasicsSaved).toHaveBeenCalledWith(body.week_start);
    expect(screen.getByText("Charquicán")).toBeInTheDocument();
  });

  it("leaves the plan alone when unchecked", async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => ({ recipes: [] }) });
    const onBasicsSaved = jest.fn();
    const modal = openModal({ onBasicsSaved });
    fireEvent.click(modal.getByRole("checkbox"));
    fireEvent.click(modal.getByText(/^Guardar/));
    await waitFor(() => expect(onBasicsSaved).toHaveBeenCalledWith(null));
    expect(JSON.parse(global.fetch.mock.calls[0][1].body).week_start).toBeNull();
  });

  it("keeps the modal and its changes when saving fails", async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: false });
    const modal = openModal();
    fireEvent.click(modal.getByLabelText("Quitar Completos"));
    fireEvent.click(modal.getByText(/^Guardar/));
    expect(await modal.findByRole("alert")).toHaveTextContent("No se pudo guardar");
    expect(modal.getByLabelText("Volver a poner Completos")).toBeInTheDocument();
  });

  it("shows what is missing according to the pantry", () => {
    const stock = (item, current_quantity) => ({ id: item, item, current_quantity, desired_quantity: 1 });
    const modal = openModal({ despensa: {
      cocina: [stock("arroz", 1), stock("huevos", 0), stock("tomate", 2), stock("ajo", 1), stock("aceite", 1), stock("sal", 1)],
      baño: [], otros: [],
    } });
    expect(modal.getByText(/te falta huevos$/)).toBeInTheDocument();
  });

  it("offers only the recipes not saved yet", () => {
    render(<RecipesSection recetas={[{ id: "1", name: "charquican", servings: 2, ingredients: [] }]} />);
    fireEvent.click(screen.getByText("Recetas"));
    fireEvent.click(screen.getByText("Agregar recetas básicas"));
    const modal = within(screen.getByRole("dialog"));
    expect(modal.queryByLabelText("Quitar Charquicán")).not.toBeInTheDocument();
    expect(modal.getByText("Guardar 13 recetas")).toBeEnabled();
  });
});
