import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import RecipesSection from "../components/RecipesSection.jsx";
import { PANTRY_BASICS, normalize } from "../components/pantryBasics.js";
import { RECIPE_BASICS, outsidePantryBasics } from "../components/recipeBasics.js";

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

describe("RecipesSection basics", () => {
  it("starts with nothing chosen and saves only the chosen recipes", async () => {
    global.fetch = jest.fn().mockResolvedValue({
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
    const [url, options] = global.fetch.mock.calls[0];
    const { recipes } = JSON.parse(options.body);
    expect(url).toBe("/api/dashboard/recipes/batch");
    expect(recipes.map(r => r.name)).toEqual(["Arroz con huevo"]);
    expect(recipes[0]).toMatchObject({ servings: 2 });
    expect(onBasicsSaved).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Arroz con huevo")).toBeInTheDocument();
  });

  it("keeps the modal and its choices when saving fails", async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: false });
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
