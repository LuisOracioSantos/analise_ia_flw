import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProviderSettings } from "./ProviderSettings";
import type { ProviderConfig } from "../../services/api";

const providers: ProviderConfig[] = [
  {
    provider: "openai",
    model: "gpt-test",
    enabled: true,
    has_api_key: true,
    timeout_seconds: 30,
  },
  {
    provider: "gemini",
    model: "gemini-test",
    enabled: false,
    has_api_key: false,
    timeout_seconds: 45,
  },
];

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("mostra um único formulário e alterna os dados do provedor selecionado", async () => {
  render(
    <ProviderSettings
      providers={providers}
      token="synthetic"
      onSave={() => {}}
    />,
  );
  expect(screen.getAllByRole("form")).toHaveLength(1);
  expect(
    screen.getByRole("combobox", { name: "Provedor de IA" }),
  ).toHaveProperty("value", "openai");
  expect(screen.getByLabelText("Identificador do modelo")).toHaveProperty(
    "value",
    "gpt-test",
  );
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Provedor de IA" }),
    "gemini",
  );
  expect(screen.getAllByRole("form")).toHaveLength(1);
  expect(screen.getByLabelText("Identificador do modelo")).toHaveProperty(
    "value",
    "gemini-test",
  );
  expect(screen.getByText("A configurar")).toBeTruthy();
});

it("preserva o preenchimento quando a troca de provedor é cancelada", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  render(
    <ProviderSettings
      providers={providers}
      token="synthetic"
      onSave={() => {}}
    />,
  );
  await userEvent.clear(screen.getByLabelText("Identificador do modelo"));
  await userEvent.type(
    screen.getByLabelText("Identificador do modelo"),
    "gpt-revisado",
  );
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Provedor de IA" }),
    "gemini",
  );
  expect(confirm).toHaveBeenCalledOnce();
  expect(
    screen.getByRole("combobox", { name: "Provedor de IA" }),
  ).toHaveProperty("value", "openai");
  expect(screen.getByLabelText("Identificador do modelo")).toHaveProperty(
    "value",
    "gpt-revisado",
  );
});
