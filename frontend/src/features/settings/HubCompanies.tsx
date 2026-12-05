import { useEffect, useState } from "react";
import { ArrowLeft, Plus } from "lucide-react";
import { api, message, type Company } from "../../services/api";
import { Companies } from "./Companies";

type Tabulation = {
  tabulacao_flw: string;
  descricao: string | null;
  codigo_ocorrencia_vcom: string | null;
  codigo_ocorrencia_cobmais: string | null;
  codigos_crm_json: string;
};

function crmCode(row: Tabulation, crm: string | null) {
  if (!crm) return "—";
  const key = crm.toLowerCase();
  try {
    const codes: Record<string, unknown> = JSON.parse(row.codigos_crm_json);
    const code = Object.entries(codes ?? {}).find(([name]) => name.toLowerCase() === key)?.[1];
    if (typeof code === "string" || typeof code === "number") return String(code);
  } catch {
    // Cadastros legados podem ter apenas o código em sua própria coluna.
  }
  if (key === "cobmais") return row.codigo_ocorrencia_cobmais || "—";
  if (key === "vcom") return row.codigo_ocorrencia_vcom || "—";
  return "—";
}

export function HubCompanies({ token, canRegister, onRegistered }: {
  token: string;
  canRegister: boolean;
  onRegistered: () => void;
}) {
  const [company, setCompany] = useState<Company | null>(null);
  if (!company) {
    return <Companies token={token} apiBase="/hub/companies" onSelectCompany={setCompany} />;
  }
  return <HubTabulations key={company.id} company={company} token={token}
    canRegister={canRegister} onRegistered={onRegistered} onBack={() => setCompany(null)} />;
}

function HubTabulations({ company, token, canRegister, onRegistered, onBack }: {
  company: Company;
  token: string;
  canRegister: boolean;
  onRegistered: () => void;
  onBack: () => void;
}) {
  const [rows, setRows] = useState<Tabulation[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const path = `/hub/companies/${company.id}`;
  useEffect(() => {
    const controller = new AbortController();
    api<{ items: Tabulation[] }>(`${path}/tabulacoes`, token, { signal: controller.signal })
      .then((result) => setRows(result.items))
      .catch((cause) => {
        if (!controller.signal.aborted) setError(message(cause));
      });
    return () => controller.abort();
  }, [path, token]);

  async function register() {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ classificacoes_cadastradas: number }>(
        `${path}/register`, token, { method: "POST" },
      );
      setNotice(`Empresa disponível no Analise IA FLW. Novas classificações: ${result.classificacoes_cadastradas}.`);
      onRegistered();
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button className="secondary" onClick={onBack} disabled={busy}>
        <ArrowLeft size={16} /> Voltar às empresas
      </button>
      <div className="section-title">
        <h1>{company.nome}</h1>
        {canRegister && (
          <button onClick={register} disabled={busy || !rows || Boolean(notice)}>
            <Plus size={17} /> {busy ? "Cadastrando…" : "Cadastrar no Analise IA FLW"}
          </button>
        )}
      </div>
      {error && <p className="feedback error" role="alert">{error}</p>}
      {notice && <p className="feedback success" role="status">{notice}</p>}
      <h2>Tabulações</h2>
      {rows ? (
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col">Classificação FLW</th><th scope="col">Código CRM</th><th scope="col">Descrição</th></tr></thead>
            <tbody>
              {rows.map((row) => <tr key={row.tabulacao_flw}>
                <td>{row.tabulacao_flw}</td><td>{crmCode(row, company.crm_tipo)}</td><td>{row.descricao || "—"}</td>
              </tr>)}
              {!rows.length && <tr><td colSpan={3}>Nenhuma tabulação cadastrada no Hub.</td></tr>}
            </tbody>
          </table>
        </div>
      ) : !error && <p role="status">Carregando tabulações…</p>}
    </>
  );
}
