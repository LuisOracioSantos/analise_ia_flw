import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Analyses } from "./Analyses";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("mostra as quatro colunas e um estado vazio sem inventar resultados", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [],
          total: 0,
          page: 1,
          size: 20,
          has_next: false,
        }),
      ),
    ),
  );
  render(<Analyses token="synthetic-session" />);
  await screen.findByText("Nenhuma conversa analisada");
  for (const name of ["Nome", "Telefone", "Operador", "Tabulação atribuída"])
    expect(screen.getByRole("columnheader", { name })).toBeTruthy();
  expect(screen.getAllByRole("row")).toHaveLength(2);
});
it("exibe resultado recebido e busca a próxima página", async () => {
  const fetchMock = vi
    .fn<(url: string) => Promise<Response>>()
    .mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            items: [
              {
                id: 1,
                nome: "Cliente teste",
                telefone: "+5511999990000",
                operador: "Operador teste",
                tabulacao_ia: "Acordo realizado",
              },
            ],
            total: 21,
            page: 1,
            size: 20,
            has_next: true,
          }),
        ),
    );
  vi.stubGlobal("fetch", fetchMock);
  render(<Analyses token="synthetic-session" />);
  await screen.findByText("Cliente teste");
  for (const text of ["+5511999990000", "Operador teste", "Acordo realizado"])
    expect(screen.getByText(text)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Próxima" }));
  await waitFor(() =>
    expect(fetchMock.mock.calls.some(([url]) => url.includes("page=2"))).toBe(
      true,
    ),
  );
});
it("permite tentar novamente quando os resultados não puderem ser carregados", async () => {
  const fetchMock = vi
    .fn<(url: string) => Promise<Response>>()
    .mockRejectedValueOnce(new Error("Conexão interrompida"))
    .mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [],
          total: 0,
          page: 1,
          size: 20,
          has_next: false,
        }),
      ),
    );
  vi.stubGlobal("fetch", fetchMock);
  render(<Analyses token="synthetic-session" />);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Conexão interrompida",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Tentar novamente" }),
  );
  await screen.findByText("Nenhuma conversa analisada");
});
