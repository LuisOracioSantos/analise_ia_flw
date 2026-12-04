import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ImportIntegrator } from "./ImportIntegrator";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("importa apenas ao clicar e permite consultar as empresas locais", async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(
      JSON.stringify({
        empresas_criadas: 2,
        empresas_atualizadas: 0,
        crms: 2,
        tabulacoes: 5,
        campos: 4,
        message: "Importação concluída.",
      }),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  const onImported = vi.fn();
  render(
    <ImportIntegrator
      token="synthetic"
      connected={true}
      onImported={onImported}
    />,
  );
  expect(fetchMock).not.toHaveBeenCalled();
  await userEvent.click(
    screen.getByRole("button", { name: "Importar empresas e configurações" }),
  );
  await screen.findByText("Importação concluída.");
  expect(screen.getByText(/2 novas/)).toBeTruthy();
  expect(fetchMock.mock.calls[0][0]).toBe("/api/integrator/import");
  expect(fetchMock.mock.calls[0][1].method).toBe("POST");
  await userEvent.click(
    screen.getByRole("button", { name: "Ver empresas no PostgreSQL" }),
  );
  expect(onImported).toHaveBeenCalledOnce();
});
it("desabilita a importação quando não há conexão e explica como resolver", () => {
  render(
    <ImportIntegrator
      token="synthetic"
      connected={false}
      onImported={() => {}}
    />,
  );
  expect(
    (
      screen.getByRole("button", {
        name: "Importar empresas e configurações",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  expect(screen.getByText(/Verifique a conexão/)).toBeTruthy();
});
it("apresenta falha sem exibir resultados de uma importação incompleta", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response(
          JSON.stringify({ message: "Configuração inválida na origem." }),
          { status: 409 },
        ),
      ),
  );
  render(
    <ImportIntegrator
      token="synthetic"
      connected={true}
      onImported={() => {}}
    />,
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Importar empresas e configurações" }),
  );
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Configuração inválida",
  );
  expect(
    screen.queryByRole("button", { name: "Ver empresas no PostgreSQL" }),
  ).toBeNull();
  expect(
    (
      screen.getByRole("button", {
        name: "Importar empresas e configurações",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(false);
});
