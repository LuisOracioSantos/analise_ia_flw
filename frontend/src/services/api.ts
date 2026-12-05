export type Provider = "openai" | "gemini";
export interface ProviderConfig {
  provider: Provider;
  model: string;
  enabled: boolean;
  has_api_key: boolean;
  timeout_seconds: number;
}
export interface SourceStatus {
  backend?: string;
  hub_configured?: boolean;
  integrator_configured?: boolean;
  integrator_connected?: boolean;
  integrator_message?: string | null;
  mode: "external" | "standalone";
  connected: boolean;
  path: string;
  message: string;
}
export interface Company {
  id: number;
  nome: string;
  slug: string;
  ativo: number;
  flw_company_id: string | null;
  flw_token_configurado: number;
  crm_tipo: string | null;
}
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
  has_next: boolean;
}
export interface CompanyDetail extends Company {
  crm: {
    tipo: string;
    configuracao: Record<string, unknown>;
    segredos_configurados: boolean;
    campos_configurados: string[];
  } | null;
  [key: string]: unknown;
}
export interface Mapping {
  id: number;
  tabulacao_flw?: string;
  descricao?: string;
  codigo_ocorrencia_vcom?: string;
  codigo_ocorrencia_cobmais?: string;
  codigos_crm_json?: string;
  campo_destino?: string;
  flw_key?: string;
  flw_nome?: string;
  ativo?: number;
}

export async function api<T>(
  path: string,
  token: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  if (!response.ok) {
    if (response.status === 401 && path !== "/auth/login")
      window.dispatchEvent(new Event("auth-expired"));
    const body: unknown = await response.json().catch(() => null);
    const message =
      body &&
      typeof body === "object" &&
      "message" in body &&
      typeof body.message === "string"
        ? body.message
        : "Não foi possível acessar a aplicação. Verifique a conexão e tente novamente.";
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export function message(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Não foi possível concluir. Tente novamente.";
}

export interface User {
  origem?: "local" | "integrador";
  id: number;
  nome: string;
  usuario: string;
  perfil: "admin" | "gestor" | "operador";
  empresaId: number | null;
}
export interface LoginResult {
  sucesso: boolean;
  token: string;
  usuario: User;
  empresa: { id: number; nome: string; slug: string } | null;
}

export interface AnalysisRow {
  empresa_id?: number;
  conversa_registro_id?: number;
  id: number;
  nome: string | null;
  telefone: string | null;
  operador: string | null;
  tabulacao_ia: string;
}
