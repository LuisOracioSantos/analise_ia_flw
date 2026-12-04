import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Classifications } from "./Classifications";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function setup() {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    let value: unknown;
    if (url.startsWith("/api/companies?"))
      value = {
        items: [
          { id: 1, nome: "Empresa A" },
          { id: 2, nome: "Empresa B" },
        ],
        total: 2,
        has_next: false,
      };
    else if (url.endsWith("ai-summary"))
      value =
        init?.method === "PUT"
          ? (JSON.parse(String(init.body)) as unknown)
          : { enabled: false, minimum_messages: 5, instructions: "" };
    else if (url.endsWith("ai-instructions"))
      value =
        init?.method === "PUT"
          ? (JSON.parse(String(init.body)) as unknown)
          : {
              provider: "openai",
              content: "Contexto existente.",
              instructions: "Classifique conforme o atendimento.",
            };
    else if (init?.method === "POST" || init?.method === "PUT")
      value = { id: 1, ...(JSON.parse(String(init.body)) as object) };
    else
      value = {
        items: [
          {
            id: 1,
            name: "Acordo",
            description: "Cliente aceitou a proposta",
            active: true,
            is_default: false,
          },
        ],
        total: 1,
        has_next: false,
      };
    return new Response(JSON.stringify(value));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<Classifications token="synthetic" />);
  return fetchMock;
}
it("cadastra classificação apenas na empresa selecionada e permite desativar", async () => {
  const fetchMock = setup();
  await screen.findByRole("option", { name: "Empresa A" });
  await userEvent.selectOptions(screen.getByLabelText("Empresa"), "1");
  await screen.findByRole("button", { name: "Editar" });
  await userEvent.click(
    screen.getByRole("button", { name: "Nova classificação" }),
  );
  await userEvent.type(
    screen.getByLabelText("Nome da classificação"),
    "Sem retorno",
  );
  await userEvent.type(
    screen.getByLabelText("Descrição e critérios"),
    "Cliente não respondeu",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Salvar classificação" }),
  );
  await screen.findByText("Classificação cadastrada para esta empresa.");
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(post?.[0]).toBe("/api/companies/1/classifications");
  expect(JSON.parse(String(post?.[1]?.body)).name).toBe("Sem retorno");
  await userEvent.click(await screen.findByRole("button", { name: "Editar" }));
  await userEvent.click(screen.getByLabelText("Classificação ativa"));
  await userEvent.click(
    screen.getByRole("button", { name: "Salvar classificação" }),
  );
  await screen.findByText("Classificação atualizada para esta empresa.");
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(put?.[0]).toBe("/api/companies/1/classifications/1");
  expect(JSON.parse(String(put?.[1]?.body)).active).toBe(false);
});
it("permite definir uma classificação padrão com interruptor acessível", async () => {
  const fetchMock = setup();
  await screen.findByRole("option", { name: "Empresa A" });
  await userEvent.selectOptions(screen.getByLabelText("Empresa"), "1");
  await screen.findByRole("button", { name: "Editar" });
  await userEvent.click(
    screen.getByRole("button", { name: "Nova classificação" }),
  );
  await userEvent.type(
    screen.getByLabelText("Nome da classificação"),
    "Sem definição",
  );
  await userEvent.click(
    screen.getByRole("switch", { name: /Classificação padrão/ }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Salvar classificação" }),
  );
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(String(post?.[1]?.body)).is_default).toBe(true);
});
it("salva instruções e provedor por empresa", async () => {
  const fetchMock = setup();
  await screen.findByRole("option", { name: "Empresa B" });
  await userEvent.selectOptions(screen.getByLabelText("Empresa"), "2");
  await screen.findByText("Acordo");
  await userEvent.click(
    screen.getByRole("button", { name: "Instruções de IA" }),
  );
  await userEvent.selectOptions(
    screen.getByLabelText("Provedor de IA"),
    "gemini",
  );
  const content = screen.getByLabelText("Contexto de negócio da empresa");
  expect((content as HTMLTextAreaElement).value).toBe("Contexto existente.");
  await userEvent.clear(content);
  await userEvent.type(content, "Atendimento por WhatsApp.");
  const instructions = screen.getByLabelText("Instruções para classificar");
  await userEvent.clear(instructions);
  await userEvent.type(instructions, "Use apenas evidências explícitas.");
  await userEvent.click(
    screen.getByRole("button", { name: "Salvar instruções" }),
  );
  await screen.findByText(/Contexto, instruções e provedor salvos/);
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(put?.[0]).toBe("/api/companies/2/ai-instructions");
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({
    provider: "gemini",
    content: "Atendimento por WhatsApp.",
    instructions: "Use apenas evidências explícitas.",
  });
});

it("salva a configuração de resumo para a empresa selecionada", async () => {
  const fetchMock = setup();
  await screen.findByRole("option", { name: "Empresa B" });
  await userEvent.selectOptions(screen.getByLabelText("Empresa"), "2");
  await userEvent.click(
    screen.getByRole("button", { name: "Resumo de conversas" }),
  );
  await userEvent.click(
    await screen.findByRole("checkbox", {
      name: "Habilitar resumo de conversas",
    }),
  );
  const minimum = screen.getByLabelText("Mínimo de mensagens");
  await userEvent.clear(minimum);
  await userEvent.type(minimum, "12");
  await userEvent.type(
    screen.getByLabelText("Instruções para resumir a conversa"),
    "Resuma as pendências.",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Salvar configuração de resumo" }),
  );
  await screen.findByText("Configuração de resumo salva para esta empresa.");
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(put?.[0]).toBe("/api/companies/2/ai-summary");
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({
    enabled: true,
    minimum_messages: 12,
    instructions: "Resuma as pendências.",
  });
});
