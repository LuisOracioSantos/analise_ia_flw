import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConversationMessages } from "./ConversationMessages";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("mostra identificação, decisão e mensagens sem executar HTML e pagina o histórico", async () => {
  const calls = vi.fn(
    async (url: string) =>
      new Response(
        JSON.stringify(
          url.includes("/messages?")
            ? {
                items: [
                  {
                    id: 1,
                    direction: "FROM_HUB",
                    text: "<script>não executar</script>",
                    created_at: "2026-10-27T14:00:00Z",
                  },
                ],
                total: 21,
                has_next: !url.includes("page=2"),
              }
            : url.endsWith("/decision")
              ? {
                  classification: "Acordo",
                  reason: "Cliente aceitou negociar.",
                  summary: "Resumo sintético.",
                  provider: "openai",
                  model: "test-model",
                  processed_at: "2026-10-27T14:01:00Z",
                }
              : {
                  id: 1,
                  reference: "a6b50b1a-42bc-49dd-b585-1065c27c45c2",
                  nome: "Cliente sintético",
                  telefone: "11999990000",
                  operador: "Operador sintético",
                },
        ),
      ),
  );
  vi.stubGlobal("fetch", calls);
  const close = vi.fn();
  render(
    <ConversationMessages
      token="synthetic"
      companyId={3}
      conversationId={1}
      onClose={close}
    />,
  );
  const dialog = screen.getByRole("dialog", {
    name: "Mensagens da conversa #1",
  });
  expect(dialog).toBeTruthy();
  expect(await screen.findByText("<script>não executar</script>")).toBeTruthy();
  expect(screen.getByText(/Cliente sintético/)).toBeTruthy();
  expect(screen.getByText("Acordo")).toBeTruthy();
  expect(screen.queryByText("Resumo sintético.")).toBeNull();
  expect(screen.getByText("ID da conversa na FLW")).toBeTruthy();
  expect(screen.getByText("a6b50b1a-42bc-49dd-b585-1065c27c45c2")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Próxima" }));
  expect(await screen.findByText("<script>não executar</script>")).toBeTruthy();
  expect(
    calls.mock.calls.some(
      ([url]) => url.includes("/companies/3/") && url.includes("page=2"),
    ),
  ).toBe(true);
  await userEvent.click(
    screen.getByRole("button", { name: "Fechar mensagens" }),
  );
  expect(close).toHaveBeenCalledOnce();
});

it("fecha o modal pelo evento de cancelamento do teclado", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ items: [], total: 0, has_next: false })),
      ),
  );
  const close = vi.fn();
  render(
    <ConversationMessages
      token="synthetic"
      companyId={3}
      conversationId={1}
      onClose={close}
    />,
  );
  fireEvent(
    screen.getByRole("dialog"),
    new Event("cancel", { cancelable: true }),
  );
  expect(close).toHaveBeenCalledOnce();
});

it("identifica a classificação aplicada sem chamada à IA", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async (url: string) =>
        new Response(
          JSON.stringify(
            url.endsWith("/decision")
              ? {
                  classification: "Padrão",
                  reason: "Classificação padrão aplicada sem IA.",
                  provider: "local",
                  model: "regra-local",
                  processed_at: "2026-10-27T14:01:00Z",
                }
              : url.includes("/messages?")
                ? { items: [], total: 0, has_next: false }
                : { id: 1, nome: "Contato" },
          ),
        ),
    ),
  );
  render(
    <ConversationMessages
      token="synthetic"
      companyId={3}
      conversationId={1}
      onClose={() => {}}
    />,
  );
  expect(await screen.findByText(/Regra local · sem IA/)).toBeTruthy();
});

it("mostra o resumo sem buscar a página de mensagens", async () => {
  const fetchMock = vi.fn(
    async (url: string) =>
      new Response(
        JSON.stringify(
          url.endsWith("/decision")
            ? { summary: "Resumo sintético." }
            : { id: 1, reference: "id-flw" },
        ),
      ),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <ConversationMessages
      token="synthetic"
      companyId={3}
      conversationId={1}
      view="summary"
      onClose={vi.fn()}
    />,
  );
  expect(await screen.findByText("Resumo sintético.")).toBeTruthy();
  expect(
    screen.getByRole("dialog", { name: "Resumo da conversa #1" }),
  ).toBeTruthy();
  expect(fetchMock.mock.calls.some(([url]) => url.includes("/messages?"))).toBe(
    false,
  );
});
