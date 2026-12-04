import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { CompanyAutomation } from "./CompanyAutomation";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("salva limite e agendamento em uma única ação", async () => {
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === "PUT") return new Response(String(init.body));
    return new Response(
      JSON.stringify({
        minimum_messages_for_ai: 0,
        message_limit: 10,
        enabled: false,
        days: [],
        time: "18:00",
        timezone: "America/Sao_Paulo",
        last_run_date: null,
        last_status: null,
        last_collected: 0,
        last_processed: 0,
        last_failed: 0,
        last_error: null,
      }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<CompanyAutomation companyId={7} token="synthetic" />);
  const minimum = await screen.findByRole("spinbutton", {
    name: "Mínimo de mensagens para usar IA",
  });
  expect(
    screen.getAllByRole("button", { name: "Salvar configurações" }),
  ).toHaveLength(1);
  await userEvent.clear(minimum);
  await userEvent.type(minimum, "10");
  const limit = screen.getByRole("spinbutton", {
    name: "Últimas mensagens por conversa",
  });
  expect((limit as HTMLInputElement).value).toBe("10");
  await userEvent.clear(limit);
  await userEvent.type(limit, "15");
  await userEvent.click(
    screen.getByRole("checkbox", { name: "Execução automática" }),
  );
  await userEvent.click(
    screen.getByRole("checkbox", { name: "Segunda-feira" }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Salvar configurações" }),
  );
  const saved = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(saved?.[0]).toBe("/api/companies/7/collection/automation");
  expect(JSON.parse(String(saved?.[1]?.body))).toEqual({
    minimum_messages_for_ai: 10,
    message_limit: 15,
    enabled: true,
    days: [0],
    time: "18:00",
  });
  expect(
    fetchMock.mock.calls.filter(([, init]) => init?.method === "PUT"),
  ).toHaveLength(1);
});
