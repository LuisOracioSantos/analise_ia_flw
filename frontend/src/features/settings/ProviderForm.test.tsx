import { afterEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProviderForm } from "./ProviderForm";
import type { ProviderConfig } from "../../services/api";

const config: ProviderConfig = {
  provider: "openai",
  model: "test-model",
  enabled: false,
  has_api_key: true,
  timeout_seconds: 30,
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
describe("Configuração de provedor", () => {
  it("mostra um exemplo de modelo Gemini disponível para novos projetos", () => {
    render(
      <ProviderForm
        config={{ ...config, provider: "gemini", model: "", has_api_key: false }}
        token="local-test-token"
        onSave={() => {}}
      />,
    );
    expect(screen.getByLabelText("Identificador do modelo")).toHaveProperty(
      "placeholder",
      "Ex.: gemini-3.5-flash-lite",
    );
  });
  it("remove espaços colados nas extremidades da chave Gemini antes de salvar", async () => {
    const gemini: ProviderConfig = {
      ...config,
      provider: "gemini",
      model: "",
      has_api_key: false,
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ...gemini, model: "gemini-2.5-flash", has_api_key: true }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<ProviderForm config={gemini} token="local-test-token" onSave={() => {}} />);
    await userEvent.type(screen.getByLabelText("Identificador do modelo"), "gemini-2.5-flash");
    fireEvent.change(screen.getByLabelText("Chave de API"), {
      target: { value: "\n synthetic-gemini-api-key \n" },
    });
    await userEvent.click(screen.getByRole("button", { name: "Salvar configuração" }));
    await screen.findByText("Configuração salva. Você já pode testar a conexão.");
    const request = fetchMock.mock.calls[0][1] as RequestInit;
    expect(JSON.parse(String(request.body))).toMatchObject({
      model: "gemini-2.5-flash",
      api_key: "synthetic-gemini-api-key",
    });
  });
  it("preserva a chave salva quando o campo permanece vazio", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(config), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const onSave = vi.fn();
    render(
      <ProviderForm config={config} token="local-test-token" onSave={onSave} />,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Salvar configuração" }),
    );
    await waitFor(() => expect(onSave).toHaveBeenCalled());
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(JSON.parse(String(init.body))).not.toHaveProperty("api_key");
    expect(
      (screen.getByLabelText("Chave de API") as HTMLInputElement).type,
    ).toBe("password");
  });
  it("impede testar alterações que ainda não foram salvas", async () => {
    render(
      <ProviderForm
        config={config}
        token="local-test-token"
        onSave={() => {}}
      />,
    );
    const button = screen.getByRole("button", {
      name: "Testar conexão",
    }) as HTMLButtonElement;
    expect(button.disabled).toBe(false);
    fireEvent.change(screen.getByLabelText("Identificador do modelo"), {
      target: { value: "other-model" },
    });
    expect(button.disabled).toBe(true);
  });
  it("mostra um erro de conexão e libera os controles para tentar novamente", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("Conexão interrompida")),
    );
    render(
      <ProviderForm
        config={config}
        token="local-test-token"
        onSave={() => {}}
      />,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Testar conexão" }),
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Conexão interrompida",
    );
    expect(
      (
        screen.getByRole("button", {
          name: "Testar conexão",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
  });
});
