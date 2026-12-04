import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CompanyAiContent } from "./CompanyAiContent";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("salva o content da empresa escolhida sem enviar instruções nem provedor", async () => {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const value = url.startsWith("/api/companies?")
      ? {
          items: [{ id: 1, nome: "Empresa A" }, { id: 2, nome: "Empresa B" }],
          total: 2,
          has_next: false,
        }
      : init?.method === "PUT"
        ? JSON.parse(String(init.body))
        : { content: url.includes("/1/") ? "Contexto antigo" : "" };
    return new Response(JSON.stringify(value));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<CompanyAiContent token="synthetic" />);
  await screen.findByRole("option", { name: "Empresa A" });
  await userEvent.selectOptions(screen.getByLabelText("Empresa"), "1");
  expect(await screen.findByLabelText("Content")).toHaveProperty("value", "Contexto antigo");
  await userEvent.selectOptions(screen.getByLabelText("Empresa"), "2");
  const textarea = await screen.findByLabelText("Content");
  expect(textarea).toHaveProperty("value", "");
  await userEvent.type(textarea, "Atendimento de contratos.");
  await userEvent.click(screen.getByRole("button", { name: "Salvar content" }));
  await screen.findByText("Content salvo para as próximas análises desta empresa.");
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(put?.[0]).toBe("/api/companies/2/ai-content");
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({ content: "Atendimento de contratos." });
});
