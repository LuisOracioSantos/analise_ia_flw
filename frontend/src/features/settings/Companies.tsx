import { CompanyProviders } from "./CompanyProviders";
import { Classifications } from "../classifications/Classifications";
import { useEffect, useState } from "react";
import { ArrowLeft, Search, Plus, Plug, Workflow } from "lucide-react";
import {
  api,
  message,
  type Company,
  type CompanyDetail,
  type Page,
} from "../../services/api";
import { CompanyCreate } from "./CompanyCreate";
import { CompanyAutomation } from "./CompanyAutomation";
import { Pagination } from "../../components/Pagination";

export function Companies({
  token,
  standalone = false,
  canCreate = false,
  apiBase = "/companies",
  initialCompany = null,
  onSelectCompany,
  onCompaniesChanged,
}: {
  token: string;
  standalone?: boolean;
  canCreate?: boolean;
  apiBase?: string;
  onSelectCompany?: (company: Company) => void;
  initialCompany?: number | null;
  onCompaniesChanged?: () => void;
}) {
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<number | null>(null);
  const [deletionError, setDeletionError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<Company> | null>(null);
  const [selected, setSelected] = useState<number | null>(initialCompany);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search);
      setPage(1);
    }, 350);
    return () => clearTimeout(timer);
  }, [search]);
  useEffect(() => {
    let current = true;
    setBusy(true);
    setError("");
    api<Page<Company>>(
      `${apiBase}?page=${page}&size=20&search=${encodeURIComponent(query)}`,
      token,
    )
      .then((value) => {
        if (current) setData(value);
      })
      .catch((e) => {
        if (current) setError(message(e));
      })
      .finally(() => {
        if (current) setBusy(false);
      });
    return () => {
      current = false;
    };
  }, [page, query, token, retry, apiBase]);
  async function removeCompany(company: Company) {
    if (!window.confirm(
      `Excluir permanentemente ${company.nome} e todos os registros dela no Analise IA FLW? Esta ação é irreversível.`,
    )) return;
    setDeleting(company.id);
    setDeletionError("");
    setNotice("");
    try {
      await api<void>(`/companies/${company.id}`, token, { method: "DELETE" });
      setNotice(`Empresa ${company.nome} excluída.`);
      setPage(1);
      setRetry((value) => value + 1);
      onCompaniesChanged?.();
    } catch (cause) {
      setDeletionError(message(cause));
    } finally {
      setDeleting(null);
    }
  }
  if (selected !== null)
    return (
      <CompanyView
        apiBase={apiBase}
        id={selected}
        startInInstructions={selected === initialCompany && canCreate}
        token={token}
        canConfigureAi={canCreate && apiBase === "/companies"}
        onBack={() => setSelected(null)}
      />
    );
  return (
    <>
      <div className="section-title">
        <h1>
          {standalone ? "Empresas da aplicação" : "Empresas do integrador"}
        </h1>
        {apiBase === "/companies" ? (
          canCreate && (
            <button
              onClick={() => {
                setCreating(true);
                setNotice("");
              }}
              disabled={creating}
              aria-expanded={creating}
            >
              <Plus size={17} /> Nova empresa
            </button>
          )
        ) : (
          <span className="status">Somente leitura</span>
        )}
      </div>
      {creating && (
        <CompanyCreate
          token={token}
          onCancel={() => setCreating(false)}
          onCreated={(company) => {
            onCompaniesChanged?.();
            setCreating(false);
            setSearch("");
            setQuery("");
            setPage(1);
            setRetry((value) => value + 1);
            setNotice(
              `Empresa ${company.nome} cadastrada. O acesso FLW está pronto para a coleta de conversas.`,
            );
          }}
        />
      )}
      {deletionError && <p className="feedback error" role="alert">{deletionError}</p>}
      {notice && (
        <p className="feedback" role="status">
          {notice}
        </p>
      )}
      <label className="search">
        <Search size={18} />
        <span className="sr-only">Buscar empresa</span>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Buscar por nome ou identificador"
          maxLength={100}
        />
      </label>
      {error ? (
        <div className="feedback error" role="alert">
          <p>{error}</p>
          <button className="secondary" onClick={() => setRetry((v) => v + 1)}>
            Tentar novamente
          </button>
        </div>
      ) : (
        <div
          className="table-wrap"
          role="region"
          aria-label="Lista de empresas"
          tabIndex={0}
          aria-busy={busy}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Empresa</th>
                <th scope="col">CRM</th>
                <th scope="col">FLW</th>
                <th scope="col">Situação</th>
                <th scope="col">Ações</th>
              </tr>
            </thead>
            <tbody>
              {busy ? (
                <tr>
                  <td colSpan={5}>
                    <p className="analysis-loading" role="status">
                      Carregando empresas…
                    </p>
                  </td>
                </tr>
              ) : data?.items.length ? (
                data.items.map((company) => (
                  <tr key={company.id}>
                    <td>
                      <strong className="analysis-name">{company.nome}</strong>
                      <small>{company.slug}</small>
                    </td>
                    <td>{company.crm_tipo?.toUpperCase() ?? "Sem vínculo"}</td>
                    <td>
                      <span
                        className={`status ${company.flw_token_configurado ? "good" : ""}`}
                      >
                        {company.flw_token_configurado
                          ? "Token cadastrado"
                          : "Sem token"}
                      </span>
                    </td>
                    <td>
                      <span
                        className={company.ativo ? "status good" : "status"}
                      >
                        {company.ativo ? "Ativa" : "Inativa"}
                      </span>
                    </td>
                    <td>
                      <button
                        className="secondary"
                        aria-label={`Consultar ${company.nome}`}
                        onClick={() => onSelectCompany ? onSelectCompany(company) : setSelected(company.id)}
                      >
                        Consultar
                      </button>
                      {canCreate && apiBase === "/companies" && (
                        <button
                          className="text-button danger"
                          aria-label={`Excluir ${company.nome}`}
                          disabled={deleting !== null}
                          onClick={() => void removeCompany(company)}
                        >
                          {deleting === company.id ? "Excluindo…" : "Excluir"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5}>
                    Nenhuma empresa encontrada para esta busca.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      {data && !error && (
        <Pagination
          page={page}
          total={data.total}
          next={data.has_next}
          busy={busy}
          onPage={setPage}
        />
      )}
    </>
  );
}
function CompanyView({
  apiBase,
  id,
  token,
  canConfigureAi,
  startInInstructions,
  onBack,
}: {
  apiBase: string;
  id: number;
  token: string;
  canConfigureAi: boolean;
  startInInstructions: boolean;
  onBack: () => void;
}) {
  const [company, setCompany] = useState<CompanyDetail | null>(null);
  const [kind, setKind] = useState<"labels" | "instructions" | "providers">(
    startInInstructions ? "instructions" : "labels",
  );
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    api<CompanyDetail>(`${apiBase}/${id}`, token)
      .then((v) => {
        if (current) setCompany(v);
      })
      .catch((e) => {
        if (current) setError(message(e));
      });
    return () => {
      current = false;
    };
  }, [id, token, apiBase]);
  const labels: Record<string, string> = {
    flw_auto_conclusao_ativa: "Conclusão automática ativa",
    flw_auto_conclusao_minutos: "Espera em minutos",
    flw_auto_conclusao_categoria: "Categoria",
    flw_auto_conclusao_descricao: "Descrição",
    flw_auto_conclusao_dias: "Dias configurados",
    flw_auto_conclusao_inicio: "Horário inicial",
    flw_auto_conclusao_fim: "Horário final",
  };
  return (
    <div className="company-detail-page">
      <header className="company-settings-header">
        <button className="text-button" onClick={onBack}>
          <ArrowLeft size={16} aria-hidden="true" />
          Voltar às empresas
        </button>
        <div className="section-title">
          <h1>{company?.nome ?? "Configurações da empresa"}</h1>
          {apiBase !== "/companies" && (
            <span className="status">Somente leitura</span>
          )}
        </div>
      </header>
      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
      {!company && !error && <p role="status">Carregando configurações…</p>}
      {company && (
        <div
          className={`company-detail-panel${canConfigureAi ? " company-detail-with-automation" : ""}`}
        >
          {canConfigureAi && <CompanyAutomation companyId={id} token={token} />}
          <div className="source-section company-connections">
            <section className="detail-section company-integration-section">
              <div className="company-connection-heading">
                <h2><Workflow size={19} aria-hidden="true" /> Integração FLW</h2>
                <span
                  className={`status${company.flw_token_configurado ? " good" : ""}`}
                >
                  {company.flw_token_configurado ? "Configurada" : "Sem token"}
                </span>
              </div>
              <dl>
                <div>
                  <dt>Company ID</dt>
                  <dd>{company.flw_company_id ?? "Não configurado"}</dd>
                </div>
                <div>
                  <dt>Token FLW</dt>
                  <dd>
                    {company.flw_token_configurado
                      ? "Cadastrado · valor protegido"
                      : "Não cadastrado"}
                  </dd>
                </div>
                {Object.entries(labels)
                  .filter(([key]) => {
                    const value = company[key];
                    return (
                      value !== undefined &&
                      value !== null &&
                      value !== false &&
                      value !== 0 &&
                      value !== "" &&
                      value !== "[]" &&
                      !(Array.isArray(value) && value.length === 0) &&
                      value !== "OTHER"
                    );
                  })
                  .map(([key, label]) => (
                    <div key={key}>
                      <dt>{label}</dt>
                      <dd>
                        {key.endsWith("_ativa")
                          ? company[key]
                            ? "Sim"
                            : "Não"
                          : String(company[key] ?? "Não configurado")}
                      </dd>
                    </div>
                  ))}
              </dl>
            </section>
            <section className="detail-section company-crm-section">
              <div className="company-connection-heading">
                <h2><Plug size={19} aria-hidden="true" /> Integração CRM</h2>
              </div>
              {company.crm ? (
                <>
                  <p>
                    {company.crm.tipo.toUpperCase()} ·{" "}
                    {company.crm.segredos_configurados
                      ? "Segredos cadastrados e protegidos"
                      : "Sem segredos cadastrados"}
                  </p>
                  <dl>
                    {Object.entries(company.crm.configuracao).map(
                      ([key, value]) => (
                        <div key={key}>
                          <dt>{key}</dt>
                          <dd>{String(value ?? "Não configurado")}</dd>
                        </div>
                      ),
                    )}
                  </dl>
                </>
              ) : (
                <p>Nenhum CRM vinculado a esta empresa.</p>
              )}
            </section>
          </div>
        </div>
      )}
      {company && canConfigureAi && (
        <section className="company-ai-configuration" aria-labelledby="company-mappings-heading">
          <div className="section-title compact-title">
            <h2 id="company-mappings-heading">Classificação e IA</h2>
          </div>
          <div className="tabs" role="group" aria-label="Configurações de classificação e IA">
            {(
              [
                ["labels", "Classificações"],
                ["instructions", "Instruções de IA"],
                ["providers", "Provedores de IA"],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                className={kind === value ? "active" : ""}
                aria-pressed={kind === value}
                onClick={() => setKind(value)}
              >
                {label}
              </button>
            ))}
          </div>
          {kind === "providers" ? (
            <CompanyProviders companyId={id} token={token} />
          ) : (
            <Classifications
              initialCompany={String(id)}
              token={token}
              embeddedTab={kind}
            />
          )}
        </section>
      )}
    </div>
  );
}
