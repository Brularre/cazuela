import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import Login from "../pages/login.jsx";

const mockPush = jest.fn();
jest.mock("next/router", () => ({ useRouter: () => ({ push: mockPush }) }));

describe("Login", () => {
  it("renders step 1 with phone input and submit button", () => {
    render(<Login />);
    expect(screen.getByText("Cazuela")).toBeInTheDocument();
    expect(screen.getByText("Ingresa tu número de WhatsApp")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enviar código" })).toBeInTheDocument();
  });

  it("advances to step 2 after successful OTP request", async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: true });
    render(<Login />);

    fireEvent.change(screen.getByPlaceholderText("+56912345678"), {
      target: { value: "+15555550100" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enviar código" }));

    expect(await screen.findByText("Ingresa el código que te envió Cazuela")).toBeInTheDocument();
  });

  it("shows error on failed OTP request", async () => {
    global.fetch = jest.fn().mockResolvedValue({ ok: false });
    render(<Login />);

    fireEvent.change(screen.getByPlaceholderText("+56912345678"), {
      target: { value: "+15555550100" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enviar código" }));

    expect(
      await screen.findByText("Error al enviar el código. Intenta nuevamente.")
    ).toBeInTheDocument();
  });

  describe("with a Telegram login link", () => {
    beforeEach(() => {
      mockPush.mockClear();
      window.location.hash = "#acceso=abc123";
    });
    afterEach(() => {
      window.location.hash = "";
    });

    it("does not spend the link until the button is clicked", async () => {
      global.fetch = jest.fn().mockResolvedValue({ ok: true });
      render(<Login />);
      const button = await screen.findByRole("button", { name: "Entrar a mi tablero" });
      expect(global.fetch).not.toHaveBeenCalled();

      fireEvent.click(button);

      await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/"));
      expect(global.fetch).toHaveBeenCalledWith(
        "/api/auth/login-link",
        expect.objectContaining({ body: JSON.stringify({ token: "abc123" }) })
      );
    });

    it("falls back to the phone form when the link is no longer valid", async () => {
      global.fetch = jest.fn().mockResolvedValue({ ok: false });
      render(<Login />);
      fireEvent.click(await screen.findByRole("button", { name: "Entrar a mi tablero" }));

      expect(await screen.findByText(/El enlace ya se usó o venció/)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Enviar código" })).toBeInTheDocument();
      expect(mockPush).not.toHaveBeenCalled();
    });
  });
});
