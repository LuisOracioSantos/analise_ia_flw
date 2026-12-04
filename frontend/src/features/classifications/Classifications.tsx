import { useEffect, useState } from "react";
import { Pencil, Plus, Save } from "lucide-react";
import { api, message, type Page } from "../../services/api";
import { CompanyPicker } from "../../components/CompanyPicker";
import { Pagination } from "../../components/Pagination";

import { SummarySettings } from "./SummarySettings";

interface Label {
  id: number;
  name: string;
  description: string;
  active: boolean;
  is_default: boolean;
}
interface Instructions {
  provider: "openai" | "gemini";
  instructions: string;
  content: string;
}
export function Classifications({
  token,
  initialCompany = "",
  initialTab = "labels",
  embeddedTab,
}: {
  token: string;
  initialCompany?: string;
  initialTab?: "labels" | "instructions";
  embeddedTab?: "labels" | "instructions" | "summary";
}) {
  const [company, setCompany] = useState(initialCompany);
  const [activeTab, setTab] = useState<"labels" | "instructions" | "summary">(
    initialTab,
  );
  const tab = embeddedTab ?? activeTab;
  const [data, setData] = useState<Page<Label> | null>(null);
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [config, setConfig] = useState<Instructions>({
    provider: "openai",
    instructions: "",
    content: "",
  });
  const [editing, setEditing] = useState<Label | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [active, setActive] = useState(true);
  const [isDefault, setIsDefault] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!company) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setData(null);
    Promise.all([
      api<Page<Label>>(
        `/companies/${company}/classifications?page=${page}&size=20`,
        token,
        { signal: controller.signal },
      ),
      api<Instructions>(`/companies/${company}/ai-instructions`, token, {
        signal: controller.signal,
      }),
    ])
      .then(([labels, value]) => {
        if (!controller.signal.aborted) {
          setData(labels);
          setConfig(value);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [company, page, token, refresh]);
  function resetForm() {
    setShowForm(false);
    setEditing(null);
    setName("");
    setDescription("");
    setActive(true);
    setIsDefault(false);
  }
  async function saveLabel(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(
        `/companies/${company}/classifications${editing ? `/${editing.id}` : ""}`,
        token,
        {
          method: editing ? "PUT" : "POST",
          body: JSON.stringify({
            name: name.trim(),
            description: description.trim(),
            active,
            is_default: isDefault,
          }),
        },
      );
      setNotice(
        editing
          ? "Classificação atualizada para esta empresa."
          : "Classificação cadastrada para esta empresa.",
      );
      resetForm();
      setRefresh((v) => v + 1);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  async function saveInstructions(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const value = await api<Instructions>(
        `/companies/${company}/ai-instructions`,
        token,
        { method: "PUT", body: JSON.stringify(config) },
      );
      setConfig(value);
      setNotice(
        "Contexto, instruções e provedor salvos para as próximas análises desta empresa.",
      );
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {!embeddedTab && (
        <>
          <div className="section-title">
            <h1>Classificações por empresa</h1>
          </div>
          <CompanyPicker
            token={token}
            value={company}
            disabled={busy}
            onChange={(v) => {
              setCompany(v);
              setPage(1);
              setNotice("");
              resetForm();
            }}
          />
        </>
      )}
      {notice && (
        <p className="feedback" role="status">
          {notice}
        </p>
      )}
      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
      {company && (
        <>
          {!embeddedTab && (
            <div className="tabs" aria-label="Configuração de classificação">
              <button
                className={tab === "labels" ? "active" : ""}
                onClick={() => {
                  setTab("labels");
                  setNotice("");
                }}
              >
                Classificações
              </button>
              <button
                className={tab === "instructions" ? "active" : ""}
                onClick={() => {
                  setTab("instructions");
                  setNotice("");
                }}
              >
                Instruções de IA
              </button>
              <button
                className={tab === "summary" ? "active" : ""}
                aria-pressed={tab === "summary"}
                onClick={() => {
                  setTab("summary");
                  setNotice("");
                }}
              >
                Resumo de conversas
              </button>
            </div>
          )}
          {tab === "summary" ? (
            <SummarySettings key={company} company={company} token={token} />
          ) : loading ? (
            <p role="status">Carregando configurações…</p>
          ) : tab === "instructions" ? (
            <>
              <form
                className="source-section instructions-form"
                onSubmit={saveInstructions}
              >
                <h2>Como a IA deve interpretar as conversas</h2>
                <label>
                  Provedor de IA
                  <select
                    value={config.provider}
                    disabled={busy}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        provider: e.target.value as Instructions["provider"],
                      })
                    }
                  >
                    <option value="openai">ChatGPT · OpenAI</option>
                    <option value="gemini">Gemini · Google</option>
                  </select>
                </label>
                <label>
                  Contexto de negócio da empresa
                  <textarea
                    rows={5}
                    maxLength={8000}
                    disabled={busy}
                    value={config.content}
                    onChange={(e) =>
                      setConfig({ ...config, content: e.target.value })
                    }
                    placeholder="Descreva o negócio, o objetivo dos atendimentos e os termos usados nas conversas."
                  />
                </label>
                <label>
                  Instruções para classificar
                  <textarea
                    rows={5}
                    maxLength={8000}
                    disabled={busy}
                    value={config.instructions}
                    onChange={(e) =>
                      setConfig({ ...config, instructions: e.target.value })
                    }
                    placeholder="Explique os sinais que caracterizam cada classificação e quais têm prioridade."
                  />
                </label>
                <p className="footnote">
                  Configure a chave e o modelo em Provedores de IA. Sem
                  evidência suficiente, a conversa será sinalizada para revisão.
                </p>
                <button type="submit" disabled={busy}>
                  <Save size={17} />
                  {busy ? "Salvando…" : "Salvar instruções"}
                </button>
              </form>
              {embeddedTab && (
                <SummarySettings
                  key={company}
                  company={company}
                  token={token}
                />
              )}
            </>
          ) : (
            <>
              <div className="section-title compact-title">
                <h2>Classificações disponíveis</h2>
                <button
                  disabled={busy || showForm}
                  onClick={() => {
                    resetForm();
                    setShowForm(true);
                  }}
                >
                  <Plus size={17} />
                  Nova classificação
                </button>
              </div>
              {showForm && (
                <form
                  className="source-section label-form"
                  onSubmit={saveLabel}
                >
                  <h2>
                    {editing ? "Editar classificação" : "Nova classificação"}
                  </h2>
                  <label>
                    Nome da classificação
                    <input
                      autoFocus
                      required
                      maxLength={120}
                      disabled={busy}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <label>
                    Descrição e critérios
                    <textarea
                      rows={3}
                      maxLength={2000}
                      disabled={busy}
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                    />
                  </label>
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={active}
                      disabled={busy}
                      onChange={(e) => {
                        setActive(e.target.checked);
                        if (!e.target.checked) setIsDefault(false);
                      }}
                    />
                    Classificação ativa
                  </label>
                  <label className="default-switch">
                    <span>Classificação padrão</span>
                    <input
                      type="checkbox"
                      role="switch"
                      checked={isDefault}
                      disabled={busy || !active}
                      onChange={(e) => setIsDefault(e.target.checked)}
                    />
                  </label>
                  <small className="default-switch-hint">
                    Aplicada quando a IA não identificar uma classificação.
                    Apenas uma por empresa.
                  </small>
                  <div className="company-create-actions">
                    <button disabled={busy || !name.trim()} type="submit">
                      <Save size={17} />
                      Salvar classificação
                    </button>
                    <button
                      disabled={busy}
                      className="secondary"
                      type="button"
                      onClick={resetForm}
                    >
                      Cancelar
                    </button>
                  </div>
                </form>
              )}
              <div
                className="table-wrap"
                role="region"
                aria-label="Classificações da empresa"
                tabIndex={0}
              >
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Classificação</th>
                      <th scope="col">Descrição e critérios</th>
                      <th scope="col">Situação</th>
                      <th scope="col">Ações</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data?.items.length ? (
                      data.items.map((label) => (
                        <tr key={label.id}>
                          <td>
                            {label.name}
                            {label.is_default && (
                              <span className="status good classification-default-badge">
                                Padrão
                              </span>
                            )}
                          </td>
                          <td className="criteria-cell">
                            {label.description || "Sem descrição"}
                          </td>
                          <td>{label.active ? "Ativa" : "Inativa"}</td>
                          <td>
                            <button
                              className="secondary"
                              disabled={busy}
                              onClick={() => {
                                setEditing(label);
                                setName(label.name);
                                setDescription(label.description);
                                setActive(label.active);
                                setIsDefault(label.is_default);
                                setShowForm(true);
                              }}
                            >
                              <Pencil size={15} />
                              Editar
                            </button>
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={4}>
                          Nenhuma classificação cadastrada para esta empresa.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
              {data && (
                <Pagination
                  page={page}
                  total={data.total}
                  next={data.has_next}
                  busy={busy}
                  onPage={setPage}
                />
              )}
            </>
          )}
        </>
      )}
    </>
  );
}
