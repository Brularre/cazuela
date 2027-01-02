import { render, screen, fireEvent } from "@testing-library/react";
import ShoppingSection from "../components/ShoppingSection.jsx";

describe("ShoppingSection", () => {
  it("shows the requested amount next to the pantry stock and restocks the pantry item", () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: true });
    render(<ShoppingSection compras={[
      {
        id: "p-1", item: "arroz", source: "pantry", current_quantity: 0, desired_quantity: 2,
        requested: [{ quantity: 400, unit: "g" }, { quantity: 1, unit: null }],
      },
    ]} />);

    expect(screen.getByText("400 g + 1 · 0/2")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Compré"));
    expect(global.fetch).toHaveBeenCalledWith("/api/dashboard/pantry/p-1/restock", { method: "PATCH" });
    expect(screen.queryByText("Arroz")).not.toBeInTheDocument();
  });
});
