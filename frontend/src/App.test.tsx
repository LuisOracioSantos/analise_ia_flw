import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});
it("entra com usuário e senha do integrador e revoga a sessão ao sair", async () => {
  const user = {
    id: 1,
    nome: "Administrador",
    usuario: "admin",
    perfil: "admin",
    empresaId: null,
  };
  const fetchMock = vi.fn(
    async (url: string) =>
      new Response(
        JSON.stringify(
          url.endsWith("/auth/login")
            ? {
                sucesso: true,
                token: "synthetic-session",
                usuario: user,
                empresa: null,
              }
            : url.endsWith("/auth/me")
              ? user
              : url.endsWith("/settings/providers")
                ? []
                : url.endsWith("/source")
                  ? { connected: true, path: "source.db", message: "Conectado" }
                  : url.includes("/analyses")
                    ? {
                        items: [],
                        total: 0,
                        page: 1,
                        size: 20,
                        has_next: false,
                      }
                    : { sucesso: true },
        ),
        { status: 200 },
      ),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  await userEvent.type(screen.getByLabelText("Usuário"), "admin");
  await userEvent.type(screen.getByLabelText("Senha"), "synthetic-password");
  await userEvent.click(
    screen.getByRole("button", { name: "Entrar no painel" }),
  );
  await screen.findByRole("region", { name: "Coleta de conversas" });
  expect(localStorage.getItem("analise_ia_token")).toBe("synthetic-session");
  const call = fetchMock.mock.calls.find(([url]) =>
    url.endsWith("/auth/login"),
  );
  expect(call).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Sair do painel" }));
  await screen.findByLabelText("Usuário");
  expect(localStorage.getItem("analise_ia_token")).toBeNull();
  expect(
    fetchMock.mock.calls.some(([url]) => url.endsWith("/auth/logout")),
  ).toBe(true);
});
it("restaura gestor e mostra somente a consulta da própria empresa", async () => {
  localStorage.setItem("analise_ia_token", "saved-session");
  const fetchMock = vi.fn(
    async (url: string) =>
      new Response(
        JSON.stringify(
          url.endsWith("/auth/me")
            ? {
                id: 2,
                nome: "Gestor",
                usuario: "gestor",
                perfil: "gestor",
                origem: "integrador",
                empresaId: 1,
              }
            : url.includes("/companies?")
              ? {
                  items: [
                    {
                      id: 1,
                      nome: "Empresa do gestor",
                      ativo: 1,
                      flw_token_configurado: 1,
                    },
                  ],
                  total: 1,
                  has_next: false,
                }
              : { items: [], total: 0, page: 1, size: 20, has_next: false },
        ),
        { status: 200 },
      ),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  await screen.findByRole("region", { name: "Coleta de conversas" });
  await screen.findByRole("option", { name: "Empresa do gestor" });
  const select = screen.getByRole<HTMLSelectElement>("combobox", {
    name: "Empresa",
  });
  expect(select.value).toBe("1");
  expect(select.disabled).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Empresas" }));
  await screen.findByRole("heading", { name: "Empresas da aplicação" });
  expect(screen.queryByRole("button", { name: "Provedores de IA" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Banco de origem" })).toBeNull();
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) => url.includes("/companies")),
    ).toBe(true),
  );
  expect(
    fetchMock.mock.calls.some(([url]) => url.includes("/settings/providers")),
  ).toBe(false);
});

it("orienta a configuração do administrador quando o banco próprio ainda está vazio", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({ mode: "standalone", setup_required: true }),
          { status: 200 },
        ),
    ),
  );
  render(<App />);
  await screen.findByText(/Banco próprio criado/);
  expect(
    screen.getByText(/Entre com o usuário e senha cadastrados nesta aplicação/),
  ).toBeTruthy();
  expect(
    (
      screen.getByRole("button", {
        name: "Entrar no painel",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
});

it("permite escolher o integrador enquanto o administrador PostgreSQL é preparado", async () => {
  const fetchMock = vi.fn<
    (url: string, init?: RequestInit) => Promise<Response>
  >(async (url) => {
    const user = {
      id: 1,
      nome: "Administrador externo",
      usuario: "admin",
      perfil: "admin",
      empresaId: null,
      origem: "integrador",
    };
    return new Response(
      JSON.stringify(
        url.endsWith("/auth/context")
          ? {
              mode: "standalone",
              setup_required: true,
              integrator_configured: true,
              default_origin: "local",
            }
          : url.endsWith("/auth/login")
            ? {
                sucesso: true,
                token: "external-test-session",
                usuario: user,
                empresa: null,
              }
            : url.endsWith("/auth/me")
              ? user
              : { items: [], total: 0, page: 1, size: 20, has_next: false },
      ),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  await screen.findByRole("combobox", { name: "Origem do acesso" });
  expect(
    (
      screen.getByRole("button", {
        name: "Entrar no painel",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Origem do acesso" }),
    "integrador",
  );
  expect(
    (
      screen.getByRole("button", {
        name: "Entrar no painel",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(false);
  await userEvent.type(screen.getByLabelText("Usuário"), "admin");
  await userEvent.type(
    screen.getByLabelText("Senha"),
    "synthetic-test-password",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Entrar no painel" }),
  );
  await screen.findByRole("region", { name: "Coleta de conversas" });
  const login = fetchMock.mock.calls.find(([url]) =>
    url.endsWith("/auth/login"),
  );
  expect(JSON.parse(String(login?.[1]?.body)).origem).toBe("integrador");
});

it("abre direto na coleta e mantém a importação no banco de origem", async () => {
  localStorage.setItem("analise_ia_token", "local-admin-session");
  const fetchMock = vi.fn(
    async (url: string) =>
      new Response(
        JSON.stringify(
          url.endsWith("/auth/me")
            ? {
                id: 1,
                nome: "Admin",
                usuario: "admin",
                perfil: "admin",
                origem: "local",
                empresaId: null,
              }
            : url.endsWith("/source")
              ? {
                  backend: "postgresql",
                  mode: "standalone",
                  connected: true,
                  path: "local-db",
                  message: "PostgreSQL conectado",
                  integrator_configured: true,
                  integrator_connected: true,
                }
              : url.includes("/companies?")
                ? {
                    items: [
                      {
                        id: 7,
                        nome: "Primeira",
                        ativo: 1,
                        flw_token_configurado: 1,
                      },
                      {
                        id: 8,
                        nome: "Segunda",
                        ativo: 1,
                        flw_token_configurado: 1,
                      },
                    ],
                    total: 2,
                    has_next: false,
                  }
                : { items: [], total: 0, page: 1, size: 20, has_next: false },
        ),
      ),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  await screen.findByRole("region", { name: "Coleta de conversas" });
  await screen.findByRole("option", { name: "Primeira" });
  const select = screen.getByRole<HTMLSelectElement>("combobox", {
    name: "Empresa",
  });
  expect(select.value).toBe("7");
  expect(select.disabled).toBe(false);
  await userEvent.selectOptions(select, "8");
  expect(select.value).toBe("8");
  expect(screen.queryByRole("heading", { name: "Segunda" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Provedores de IA" })).toBeNull();
  expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/source"))).toBe(
    false,
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Banco de origem" }),
  );
  await screen.findByRole("button", {
    name: "Importar empresas e configurações",
  });
});
