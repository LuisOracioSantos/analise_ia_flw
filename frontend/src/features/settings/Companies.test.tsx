import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Companies } from "./Companies";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("cadastra empresa com credenciais FLW e mantém a consulta disponível", async () => {
  const mock = vi.fn(
    async (_url: string, init?: RequestInit) =>
      new Response(
        JSON.stringify(
          init?.method === "POST"
            ? { id: 1, nome: "Empresa nova", flw_token_configurado: true }
            : { items: [], total: 0, has_next: false },
        ),
      ),
  );
  vi.stubGlobal("fetch", mock);
  render(<Companies token="synthetic" standalone canCreate />);
  expect(screen.queryByText("Somente leitura")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Nova empresa" }));
  expect(screen.getByRole("textbox", { name: "Buscar empresa" })).toBeTruthy();
  await userEvent.type(
    screen.getByLabelText("Nome da empresa"),
    "Empresa nova",
  );
  await userEvent.type(screen.getByLabelText("Company ID FLW"), "company-id");
  await userEvent.type(screen.getByLabelText("Token FLW"), "synthetic-token");
  expect(screen.getByLabelText("Token FLW").getAttribute("type")).toBe(
    "password",
  );
  await userEvent.click(screen.getByRole("button", { name: "Salvar empresa" }));
  await screen.findByText(/Empresa Empresa nova cadastrada/);
  const call = mock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({
    nome: "Empresa nova",
    flw_company_id: "company-id",
    flw_token: "synthetic-token",
  });
  expect(screen.queryByLabelText("Token FLW")).toBeNull();
});
it("mantém consulta para usuários sem permissão de cadastro", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ items: [], total: 0, has_next: false })),
      ),
  );
  render(<Companies token="synthetic" standalone />);
  await screen.findByText("Nenhuma empresa encontrada para esta busca.");
  expect(screen.queryByRole("button", { name: "Nova empresa" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Buscar empresa" })).toBeTruthy();
});

it("mostra a regra de uso da IA nos detalhes da empresa local", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const value = url.includes("/collection/automation")
        ? {
            minimum_messages_for_ai: 0,
            message_limit: 10,
            enabled: false,
            days: [],
            time: "18:00",
            last_run_date: null,
            last_status: null,
          }
        : url.endsWith("/ai-summary")
          ? { enabled: false, minimum_messages: 5, instructions: "" }
          : url.endsWith("/ai-instructions")
            ? {
                provider: "openai",
                instructions: "Instruções da empresa A",
                content: "",
              }
            : url.includes("/tabulacoes?") || url.includes("/classifications?")
              ? { items: [], total: 0, has_next: false }
              : url.endsWith("/companies/7")
                ? {
                    id: 7,
                    nome: "Empresa A",
                    crm: null,
                    flw_token_configurado: false,
                  }
                : {
                    items: [
                      { id: 7, nome: "Empresa A", slug: "empresa-a", ativo: 1 },
                    ],
                    total: 1,
                    has_next: false,
                  };
      return new Response(JSON.stringify(value));
    }),
  );
  render(<Companies token="synthetic" standalone canCreate />);
  await userEvent.click(
    await screen.findByRole("button", { name: "Consultar Empresa A" }),
  );
  expect(
    await screen.findByRole("spinbutton", {
      name: "Mínimo de mensagens para usar IA",
    }),
  ).toBeTruthy();
  expect(
    screen.getAllByRole("button", { name: "Salvar configurações" }),
  ).toHaveLength(1);
  await userEvent.click(
    screen.getByRole("button", { name: "Instruções de IA" }),
  );
  expect(
    await screen.findByDisplayValue("Instruções da empresa A"),
  ).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Classificação e IA" })).toBeTruthy();
  expect(
    screen.getByRole("heading", { name: "Resumo da conversa de WhatsApp" }),
  ).toBeTruthy();
  expect(
    screen.queryByRole("heading", { name: "Classificações por empresa" }),
  ).toBeNull();
});

it("pede confirmação para excluir e cancelar não envia DELETE", async () => {
  const mock = vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(JSON.stringify({
      items: [{ id: 7, nome: "Empresa de teste", slug: "empresa-teste", ativo: 1 }],
      total: 1,
      has_next: false,
    })),
  );
  vi.stubGlobal("fetch", mock);
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  const { rerender } = render(<Companies token="synthetic" standalone canCreate />);
  await userEvent.click(await screen.findByRole("button", { name: "Excluir Empresa de teste" }));
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Excluir permanentemente Empresa de teste"));
  expect(mock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);
  rerender(<Companies token="synthetic" standalone />);
  expect(screen.queryByRole("button", { name: "Excluir Empresa de teste" })).toBeNull();
});
