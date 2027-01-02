import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import RecipesSection from "../components/RecipesSection.jsx";
import { upcomingDays } from "../components/RecipeBasicsModal.jsx";
import { PANTRY_BASICS, normalize } from "../components/pantryBasics.js";
import { RECIPE_BASICS, outsidePantryBasics } from "../components/recipeBasics.js";

const DAYS = upcomingDays(new Date());

function mockApi(saveResponse, entries = []) {
  global.fetch = jest.fn(async url => {
    if (url.startsWith("/api/dashboard/meal-plan?week=")) {
      return { ok: true, json: async () => ({ slots: ["almuerzo", "once"], entries }) };
    }
    return saveResponse;
  });
}

function savedRecipes() {
  const call = global.fetch.mock.calls.find(([url]) => url === "/api/dashboard/recipes/batch");
  return JSON.parse(call[1].body).recipes;
}

beforeEach(() => mockApi({ ok: true, json: async () => ({ recipes: [] }) }));

function openModal(props = {}) {
  render(<RecipesSection recetas={[]} {...props} />);
  fireEvent.click(screen.getByText("Elegir recetas básicas"));
  return within(screen.getByRole("dialog"));
}

describe("basic recipes list", () => {
  it("has unique names", () => {
    expect(new Set(RECIPE_BASICS.map(r => normalize(r.name))).size).toBe(RECIPE_BASICS.length);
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

describe("upcomingDays", () => {
  it("crosses into the next week after Sunday", () => {
    const days = upcomingDays(new Date(2027, 0, 2));
    expect(days).toHaveLength(7);
    expect(days[0]).toEqual({ day: "sábado", week: "2026-12-28", label: "hoy, sábado 2" });
    expect(days[2]).toEqual({ day: "lunes", week: "2027-01-04", label: "lunes 4" });
  });
});

describe("RecipesSection basics", () => {
  it("starts with nothing chosen and saves only the chosen recipes", async () => {
    mockApi({
      ok: true,
      json: async () => ({ recipes: [{ id: "1", name: "Arroz con huevo", servings: 2, ingredients: [] }] }),
    });
    const onBasicsSaved = jest.fn();
    const modal = openModal({ onBasicsSaved });
    expect(modal.getByText("Elige al menos un plato")).toBeDisabled();
    fireEvent.click(modal.getByLabelText("Elegir Completos"));
    fireEvent.click(modal.getByLabelText("Elegir Arroz con huevo"));
    fireEvent.click(modal.getByLabelText("Elegir Completos"));
    fireEvent.click(modal.getByText("Agregar 1 receta"));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const recipes = savedRecipes();
    expect(recipes.map(r => r.name)).toEqual(["Arroz con huevo"]);
    expect(recipes[0]).toMatchObject({ servings: 2, plan: null });
    expect(onBasicsSaved).toHaveBeenCalledWith(null);
    expect(screen.getByText("Arroz con huevo")).toBeInTheDocument();
  });

  it("sends a dish to a free day and slot", async () => {
    const [today, tomorrow] = DAYS;
    mockApi({ ok: true, json: async () => ({ recipes: [] }) }, [
      { day_of_week: today.day, slot_name: "almuerzo", recipe_id: "x", recipe_name: "Cazuela" },
    ]);
    const onBasicsSaved = jest.fn();
    const modal = openModal({ onBasicsSaved });
    fireEvent.click(modal.getByLabelText("Elegir Completos"));
    fireEvent.click(modal.getByLabelText("Elegir Arroz con huevo"));
    expect(await modal.findAllByText(`${today.label}, almuerzo (Cazuela)`)).toHaveLength(2);
    expect(modal.getAllByText(`${today.label}, almuerzo (Cazuela)`)[0]).toBeDisabled();

    const option = within(modal.getByLabelText("Cuándo hacer Completos")).getByText(`${tomorrow.label}, once`);
    fireEvent.change(modal.getByLabelText("Cuándo hacer Completos"), { target: { value: option.value } });
    expect(modal.getByText(`${tomorrow.label}, once (Completos)`)).toBeDisabled();
    fireEvent.click(modal.getByText("Agregar 2 recetas"));

    await waitFor(() => expect(onBasicsSaved).toHaveBeenCalledWith(tomorrow.week));
    const plans = Object.fromEntries(savedRecipes().map(r => [r.name, r.plan]));
    expect(plans).toEqual({
      "Arroz con huevo": null,
      Completos: { week_start: tomorrow.week, day_of_week: tomorrow.day, slot_name: "once" },
    });
  });

  it("explains when the slot was taken meanwhile", async () => {
    mockApi({ ok: false, status: 409 });
    const modal = openModal();
    fireEvent.click(modal.getByLabelText("Elegir Completos"));
    fireEvent.click(modal.getByText("Agregar 1 receta"));
    expect(await modal.findByRole("alert")).toHaveTextContent("ya está ocupado");
  });

  it("keeps the modal and its choices when saving fails", async () => {
    mockApi({ ok: false });
    const modal = openModal();
    fireEvent.click(modal.getByLabelText("Elegir Completos"));
    fireEvent.click(modal.getByText("Agregar 1 receta"));
    expect(await modal.findByRole("alert")).toHaveTextContent("No se pudo guardar");
    expect(modal.getByLabelText("Elegir Completos")).toHaveAttribute("aria-pressed", "true");
  });

  it("shows what is missing according to the pantry", () => {
    const stock = (item, current_quantity) => ({ id: item, item, current_quantity, desired_quantity: 1 });
    const modal = openModal({ despensa: {
      cocina: [stock("arroz", 1), stock("huevos", 0), stock("aceite", 1), stock("sal", 1)],
      baño: [], otros: [],
    } });
    expect(modal.getByText(/te falta huevos$/)).toBeInTheDocument();
  });

  it("offers only the recipes not saved yet", () => {
    render(<RecipesSection recetas={[{ id: "1", name: "charquican", servings: 2, ingredients: [] }]} />);
    fireEvent.click(screen.getByText("Recetas"));
    fireEvent.click(screen.getByText("Agregar recetas básicas"));
    const modal = within(screen.getByRole("dialog"));
    expect(modal.queryByLabelText("Elegir Charquicán")).not.toBeInTheDocument();
    expect(modal.getByLabelText("Elegir Cazuela de pollo")).toBeInTheDocument();
  });
});
