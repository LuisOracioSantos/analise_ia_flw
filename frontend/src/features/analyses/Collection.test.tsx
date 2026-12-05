import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Collection } from "./Collection";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function mockApi(failed = 0, missingCriteria = 0) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    let value: unknown;
    if (url.startsWith("/api/companies?"))
      value = {
        items: [
          { id: 1, nome: "Empresa teste", ativo: 1, flw_token_configurado: 1 },
        ],
        total: 1,
        has_next: false,
      };
    else if (url.endsWith("/settings"))
      value =
        init?.method === "PUT"
          ? (JSON.parse(String(init.body)) as unknown)
          : { message_limit: 10 };
    else if (url.endsWith("/metrics"))
      value = {
        messages: 123,
        ai_tabulations: 2,
        default_tabulations: 3,
        tabulation_errors: 4,
        summary_errors: 5,
        summaries: 6,
        missing_classification_criteria: missingCriteria,
      };
    else if (url.endsWith("/today"))
      value = {
        day: "2026-10-27",
        page: 1,
        has_next: false,
        examined: 1,
        collected: failed ? 0 : 1,
        skipped: 0,
        failed,
        messages: failed ? 0 : 10,
        message_limit: 10,
      };
    else value = { items: [], total: 0, has_next: false };
    return new Response(JSON.stringify(value));
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}
it("permite coleta manual de empresa inativa com token FLW", async () => {
  const mock = mockApi();
  render(
    <Collection
      token="synthetic"
      selectedCompany={{
        id: 1,
        nome: "Empresa teste",
        slug: "empresa-teste",
        flw_company_id: "test-company",
        crm_tipo: null,
        ativo: 0,
        flw_token_configurado: 1,
      }}
    />,
  );
  expect(screen.queryByLabelText("Últimas mensagens por conversa")).toBeNull();
  expect(await screen.findByText("123")).toBeTruthy();
  expect(screen.getByText("Erros em resumos")).toBeTruthy();
  expect(
    mock.mock.calls.some(([url]) =>
      url.endsWith("/companies/1/collection/metrics"),
    ),
  ).toBe(true);
  expect(mock.mock.calls.some(([url]) => url.endsWith("/today"))).toBe(false);
  await userEvent.click(
    screen.getByRole("button", { name: "Recuperar conversas de hoje" }),
  );
  await screen.findByText(/Coleta do dia concluída/);
  expect(mock.mock.calls.some(([url]) => url.endsWith("/settings"))).toBe(
    false,
  );
});
it("informa falhas parciais e mantém a página para nova tentativa", async () => {
  const mock = mockApi(1);
  render(
    <Collection
      token="synthetic"
      selectedCompany={{
        id: 1,
        nome: "Empresa teste",
        slug: "empresa-teste",
        flw_company_id: "test-company",
        crm_tipo: null,
        ativo: 1,
        flw_token_configurado: 1,
      }}
    />,
  );
  await waitFor(() =>
    expect(
      (
        screen.getByRole("button", {
          name: "Recuperar conversas de hoje",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Recuperar conversas de hoje" }),
  );
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    expect.stringContaining("Falhas na recuperação: 1"),
  );
  expect(
    mock.mock.calls.filter(([url]) => url.endsWith("/today")),
  ).toHaveLength(1);
});

it("mostra identificação e permite classificar a conversa sem recoletar", async () => {
  let processed = false;
  const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
    let value: unknown;
    if (url.startsWith("/api/companies?"))
      value = {
        items: [
          { id: 1, nome: "Empresa teste", ativo: 1, flw_token_configurado: 1 },
        ],
        total: 1,
      };
    else if (url.endsWith("/settings")) value = { message_limit: 10 };
    else if (url.endsWith("/process")) {
      processed = true;
      value = { decision: { classification: "Acordo" }, cached: false };
    } else
      value = {
        items: [
          {
            id: 7,
            nome: "Contato sintético",
            telefone: "11999990000",
            operador: "Operador sintético",
            status: processed ? "classificada" : "aguardando_ia",
            classification: processed ? "Acordo" : null,
            messages: 2,
            collected_at: "2026-10-27T14:00:00Z",
          },
        ],
        total: 1,
        has_next: false,
      };
    return new Response(JSON.stringify(value));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <Collection
      token="synthetic"
      selectedCompany={{
        id: 1,
        nome: "Empresa teste",
        slug: "empresa-teste",
        flw_company_id: "test-company",
        crm_tipo: null,
        ativo: 1,
        flw_token_configurado: 1,
      }}
    />,
  );
  await screen.findByText("Contato sintético");
  expect(screen.getByText("11999990000")).toBeTruthy();
  expect(screen.getByText("Operador sintético")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Mensagens" })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Classificar" }));
  await screen.findByText("Conversa #7: Acordo.");
  const process = fetchMock.mock.calls.find(([url]) =>
    url.endsWith("/process"),
  );
  expect(process?.[0]).toBe(
    "/api/companies/1/collection/conversations/7/process",
  );
  expect(JSON.parse(String(process?.[1]?.body))).toEqual({ reprocess: false });
});

it("permite aplicar a regra local também a conversas sem mensagens", async () => {
  const fetchMock = vi.fn(async (url: string) => {
    const value = url.startsWith("/api/companies?")
      ? {
          items: [
            {
              id: 1,
              nome: "Empresa teste",
              ativo: 1,
              flw_token_configurado: 1,
            },
          ],
          total: 1,
        }
      : url.endsWith("/settings")
        ? { message_limit: 10 }
        : url.endsWith("/process")
          ? { decision: { classification: "Padrão" }, cached: false }
          : {
              items: [
                {
                  id: 7,
                  nome: "Contato",
                  status: "sem_mensagens",
                  classification: null,
                  messages: 0,
                  collected_at: "2026-10-27T14:00:00Z",
                },
              ],
              total: 1,
              has_next: false,
            };
    return new Response(JSON.stringify(value));
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <Collection
      token="synthetic"
      selectedCompany={{
        id: 1,
        nome: "Empresa teste",
        slug: "empresa-teste",
        flw_company_id: "test-company",
        crm_tipo: null,
        ativo: 1,
        flw_token_configurado: 1,
      }}
    />,
  );
  await screen.findByText("Contato");
  await userEvent.click(screen.getByRole("button", { name: "Processar" }));
  expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/process"))).toBe(
    true,
  );
});

it("avisa na tela principal quando faltam critérios de classificação", async () => {
  const mock = mockApi(0, 2);
  render(
    <Collection
      token="synthetic"
      selectedCompany={{
        id: 1,
        nome: "Empresa teste",
        slug: "empresa-teste",
        flw_company_id: "test-company",
        crm_tipo: null,
        ativo: 1,
        flw_token_configurado: 1,
      }}
    />,
  );
  const notice = await screen.findByText(/Tabulação bloqueada/);
  expect(notice.textContent).toContain("Descrição e critérios");
  expect(notice.textContent).toContain("2.");
  expect(mock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});
