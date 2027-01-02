import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import PantrySection from "../components/PantrySection.jsx";
import { PANTRY_BASICS } from "../components/pantryBasics.js";

const EMPTY = { cocina: [], baño: [], otros: [] };

function openModal(despensa = EMPTY, props = {}) {
  render(<PantrySection despensa={despensa} {...props} />);
  fireEvent.click(screen.getByText("Armar despensa básica"));
  return within(screen.getByRole("dialog"));
}

describe("PantrySection basics", () => {
  it("sends adjusted, missing and kept products, without removed ones", async () => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        items: [{ id: "1", item: "arroz", current_quantity: 0, desired_quantity: 3, category: "cocina" }],
      }),
    });
    const onBasicsSaved = jest.fn();
    const modal = openModal(EMPTY, { onBasicsSaved });

    fireEvent.click(modal.getByLabelText("Más Arroz"));
    fireEvent.click(modal.getByLabelText("Arroz: lo tengo"));
    fireEvent.click(modal.getByLabelText("Quitar Atún"));
    fireEvent.change(modal.getByLabelText("Cantidad de Huevos"), { target: { value: "30" } });
    expect(modal.getByText("1 va a tu lista de compras.")).toBeInTheDocument();
    fireEvent.click(modal.getByText(`Guardar ${PANTRY_BASICS.length - 1} productos`));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const [url, options] = global.fetch.mock.calls[0];
    const { items } = JSON.parse(options.body);
    expect(url).toBe("/api/dashboard/pantry/batch");
    expect(items).toContainEqual({ item: "Arroz", category: "cocina", desired_quantity: 3, current_quantity: 0 });
    expect(items).toContainEqual({ item: "Huevos", category: "cocina", desired_quantity: 30, current_quantity: 30 });
    expect(items.some(i => i.item === "Atún")).toBe(false);
    expect(screen.getByText("arroz")).toBeInTheDocument();
    expect(onBasicsSaved).toHaveBeenCalledTimes(1);
  });

  it("keeps the modal and its changes when saving fails", async () => {
    global.fetch = jest.fn().mockRejectedValue(new Error("offline"));
    const modal = openModal();
    fireEvent.click(modal.getByLabelText("Quitar Atún"));
    fireEvent.click(modal.getByText(/^Guardar/));
    expect(await modal.findByRole("alert")).toHaveTextContent("No se pudo guardar");
    expect(modal.getByLabelText("Volver a poner Atún")).toBeInTheDocument();
    expect(modal.getByText(/^Guardar/)).toBeEnabled();
  });

  it("removes all products and disables saving", () => {
    const modal = openModal();
    fireEvent.click(modal.getByText("Quitar todos"));
    expect(modal.getByText("Guardar 0 productos")).toBeDisabled();
    fireEvent.click(modal.getByLabelText("Volver a poner Arroz"));
    expect(modal.getByText("Guardar 1 producto")).toBeEnabled();
  });

  it("offers only the products not in the pantry yet", () => {
    render(<PantrySection despensa={{ ...EMPTY, cocina: [{ id: "1", item: "azucar", current_quantity: 1, desired_quantity: 1 }] }} />);
    fireEvent.click(screen.getByText("Despensa"));
    fireEvent.click(screen.getByText("Agregar productos básicos"));
    const modal = within(screen.getByRole("dialog"));
    expect(modal.queryByLabelText("Quitar Azúcar")).not.toBeInTheDocument();
    expect(modal.getByLabelText("Quitar Arroz")).toBeInTheDocument();
  });
});
