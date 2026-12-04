import { useEffect, useRef, useState } from "react";
import {
  Download,
  ClipboardCheck,
  MessageSquareText,
  ScrollText,
  RotateCw,
} from "lucide-react";
import { api, message, type Company, type Page } from "../../services/api";
import { CollectionFilters, emptyFilters } from "./CollectionFilters";
import { CollectionMetrics } from "./CollectionMetrics";
import { ConversationMessages } from "./ConversationMessages";
import { Pagination } from "../../components/Pagination";

interface Result {
  day: string;
  page: number;
  has_next: boolean;
  examined: number;
  collected: number;
  skipped: number;
  failed: number;
  messages: number;
  message_limit: number;
}
interface Row {
  id: number;
  status: string;
  messages: number;
  collected_at: string;
  nome: string | null;
  telefone: string | null;
  operador: string | null;
  classification: string | null;
}

export function Collection({
  token,
  selectedCompany,
  canProcess = true,
}: {
  token: string;
  selectedCompany?: Company;
  canProcess?: boolean;
}) {
  const [selected, setSelected] = useState<{
    id: number;
    view: "messages" | "summary";
  } | null>(null);
  const [processing, setProcessing] = useState<number | null>(null);
  const [batchProcessing, setBatchProcessing] = useState(false);
  const [processingError, setProcessingError] = useState("");
  const [processingNotice, setProcessingNotice] = useState("");
  const company = String(selectedCompany?.id ?? "");
  const [collecting, setCollecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [rows, setRows] = useState<Page<Row> | null>(null);
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState(emptyFilters);
  const [refresh, setRefresh] = useState(0);
  const stop = useRef(false);
  const stopProcessing = useRef(false);
  const anyBusy = busy || processing !== null || batchProcessing;
  const cursor = useRef<{ page: number; day?: string }>({ page: 1 });
  useEffect(
    () => () => {
      stop.current = true;
      stopProcessing.current = true;
    },
    [],
  );
  useEffect(() => {
    if (!company) return;
    const controller = new AbortController();
    const params = new URLSearchParams({ page: String(page), size: "20" });
    for (const [key, value] of Object.entries(filters)) {
      if (value.trim()) params.set(key, value.trim());
    }
    api<Page<Row>>(
      `/companies/${company}/collection/conversations?${params}`,
      token,
      { signal: controller.signal },
    )
      .then((value) => {
        if (!controller.signal.aborted) setRows(value);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e));
      });
    return () => controller.abort();
  }, [company, token, page, refresh, filters]);
  async function processRow(row: Row) {
    setProcessing(row.id);
    setProcessingError("");
    setProcessingNotice("");
    try {
      const result = await api<{
        decision: { classification: string };
        cached: boolean;
      }>(
        `/companies/${company}/collection/conversations/${row.id}/process`,
        token,
        {
          method: "POST",
          body: JSON.stringify({ reprocess: !!row.classification }),
        },
      );
      setProcessingNotice(
        `Conversa #${row.id}: ${result.decision.classification}${result.cached ? " · resultado já disponível" : ""}.`,
      );
      setRefresh((v) => v + 1);
    } catch (e) {
      setProcessingError(message(e));
    } finally {
      setProcessing(null);
    }
  }
  async function processPage() {
    const pending =
      rows?.items.filter(
        (row) =>
          row.status === "aguardando_ia" || row.status === "sem_mensagens",
      ) ?? [];
    setBatchProcessing(true);
    stopProcessing.current = false;
    setProcessingError("");
    setProcessingNotice("");
    let done = 0;
    try {
      for (const row of pending) {
        if (stopProcessing.current) break;
        setProcessing(row.id);
        await api(
          `/companies/${company}/collection/conversations/${row.id}/process`,
          token,
          { method: "POST", body: JSON.stringify({ reprocess: false }) },
        );
        done++;
        setProcessingNotice(
          `Conversas processadas nesta execução: ${done} de ${pending.length}.`,
        );
      }
    } catch (e) {
      setProcessingError(
        `${message(e)} Resultados já concluídos foram preservados.`,
      );
    } finally {
      setProcessing(null);
      setBatchProcessing(false);
      setRefresh((v) => v + 1);
    }
  }
  async function collect() {
    setCollecting(true);
    setBusy(true);
    setError("");
    setNotice("Consultando os atendimentos concluídos hoje…");
    stop.current = false;
    const today = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Sao_Paulo",
    }).format(new Date());
    if (cursor.current.day && cursor.current.day !== today)
      cursor.current = { page: 1 };
    let collected = 0,
      messages = 0,
      skipped = 0;
    try {
      for (let batch = 0; batch < 100; batch++) {
        const result = await api<Result>(
          `/companies/${company}/collection/today`,
          token,
          {
            method: "POST",
            body: JSON.stringify(cursor.current),
          },
        );
        collected += result.collected;
        messages += result.messages;
        skipped += result.skipped;
        setNotice(
          `Conversas recuperadas nesta execução: ${collected}. Mensagens: ${messages}. Conversas fora dos critérios: ${skipped}.`,
        );
        setRefresh((v) => v + 1);
        if (result.failed) {
          cursor.current = { page: result.page, day: result.day };
          throw new Error(
            `Falhas na recuperação: ${result.failed}. Confira o token e a disponibilidade da FLW e clique em Recuperar conversas de hoje para repetir esta página. Os dados já salvos serão preservados.`,
          );
        }
        cursor.current = result.has_next
          ? { page: result.page + 1, day: result.day }
          : { page: 1 };
        if (!result.has_next) {
          setNotice(
            `Conversas recuperadas: ${collected}. Mensagens: ${messages}. Conversas fora dos critérios: ${skipped}. Coleta do dia concluída; aguardando análise por IA.`,
          );
          break;
        }
        if (stop.current || batch === 99) {
          setNotice(
            `Conversas recuperadas: ${collected}. Coleta pausada; clique em Recuperar conversas de hoje para continuar.`,
          );
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 1800));
        if (stop.current) break;
      }
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
      setCollecting(false);
    }
  }
  return (
    <>
      <section className="collection-controls" aria-label="Coleta de conversas">
        <div className="collection-toolbar">
          {!selectedCompany && (
            <p className="collection-company-prompt">
              Selecione uma empresa na barra superior para consultar as
              conversas.
            </p>
          )}
          {company && canProcess && (
            <div className="collection-actions">
              <button
                onClick={
                  collecting
                    ? () => {
                        stop.current = true;
                      }
                    : collect
                }
                disabled={
                  !collecting &&
                  (anyBusy ||
                    !selectedCompany?.ativo ||
                    !selectedCompany.flw_token_configurado)
                }
              >
                <Download size={17} aria-hidden="true" />
                {collecting
                  ? "Pausar coleta após a página"
                  : "Recuperar conversas de hoje"}
              </button>
              <button
                className="secondary"
                disabled={
                  !batchProcessing &&
                  (anyBusy ||
                    !rows?.items.some(
                      (row) =>
                        row.status === "aguardando_ia" ||
                        row.status === "sem_mensagens",
                    ))
                }
                title="Processar pendentes desta página"
                onClick={
                  batchProcessing
                    ? () => {
                        stopProcessing.current = true;
                      }
                    : processPage
                }
              >
                <ClipboardCheck size={17} aria-hidden="true" />
                {batchProcessing ? "Pausar após esta conversa" : "Processar"}
              </button>
            </div>
          )}
        </div>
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
      </section>
      {company && (
        <CollectionMetrics
          key={company}
          company={company}
          token={token}
          refresh={refresh}
        />
      )}
      {company && (
        <CollectionFilters
          key={company}
          disabled={anyBusy}
          onApply={(next) => {
            setSelected(null);
            setRows(null);
            setError("");
            setPage(1);
            setFilters({ ...next });
          }}
        />
      )}
      {company && rows && (
        <section className="collection-results">
          <div className="collection-heading">
            <h2>Conversas recuperadas</h2>
            <span>{rows.total} conversas nesta empresa</span>
          </div>
          {processingNotice && (
            <p className="feedback" role="status">
              {processingNotice}
            </p>
          )}
          {processingError && (
            <p className="feedback error" role="alert">
              {processingError}
            </p>
          )}
          <div
            className="table-wrap collection-table"
            role="region"
            aria-label="Conversas recuperadas"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th scope="col">Nome</th>
                  <th scope="col">Telefone</th>
                  <th scope="col">Operador</th>
                  <th scope="col">Classificação</th>
                  <th scope="col">Ações</th>
                </tr>
              </thead>
              <tbody>
                {rows.items.length ? (
                  rows.items.map((row) => (
                    <tr key={row.id}>
                      <td className="analysis-name">
                        {row.nome || "Nome não informado"}
                        <small>Conversa #{row.id}</small>
                      </td>
                      <td className="analysis-phone">
                        {row.telefone || "Não informado"}
                      </td>
                      <td>{row.operador || "Não informado"}</td>
                      <td className="classification-cell">
                        {row.classification ? (
                          <span className="analysis-classification">
                            {row.classification}
                          </span>
                        ) : (
                          "Aguardando classificação"
                        )}
                        <small>
                          {processing === row.id
                            ? "Processando…"
                            : ({
                                aguardando_ia: "Pendente",
                                classificada: "Classificada",
                                revisar: "Revisar",
                                sem_mensagens: "Sem mensagens",
                              }[row.status] ?? row.status)}
                        </small>
                      </td>
                      <td>
                        <div className="row-actions" data-status={row.status}>
                          <button
                            type="button"
                            className="secondary conversation-message-action"
                            aria-label="Mensagens"
                            title={`Mensagens (${row.messages})`}
                            onClick={() =>
                              setSelected({ id: row.id, view: "messages" })
                            }
                          >
                            <MessageSquareText size={17} aria-hidden="true" />
                            <span
                              className="conversation-message-count"
                              aria-hidden="true"
                            >
                              {row.messages}
                            </span>
                          </button>
                          <button
                            type="button"
                            className="secondary"
                            aria-label="Resumo Msg"
                            title="Resumo da conversa"
                            onClick={() =>
                              setSelected({ id: row.id, view: "summary" })
                            }
                          >
                            <ScrollText size={17} aria-hidden="true" />
                          </button>
                          {canProcess && (
                            <button
                              type="button"
                              className="secondary"
                              aria-label={
                                row.classification
                                  ? "Reprocessar"
                                  : "Classificar"
                              }
                              title={
                                row.classification
                                  ? "Reprocessar classificação"
                                  : "Classificar conversa"
                              }
                              disabled={anyBusy}
                              onClick={() => processRow(row)}
                            >
                              {row.classification ? (
                                <RotateCw size={17} aria-hidden="true" />
                              ) : (
                                <ClipboardCheck size={17} aria-hidden="true" />
                              )}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={5}>
                      {Object.values(filters).some(Boolean)
                        ? "Nenhuma conversa encontrada para os filtros informados."
                        : "Nenhuma conversa recuperada para esta empresa."}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <Pagination
            page={page}
            total={rows.total}
            next={rows.has_next}
            busy={anyBusy}
            onPage={(value) => {
              setSelected(null);
              setPage(value);
            }}
          />
          {selected !== null && (
            <ConversationMessages
              key={`${selected.id}-${selected.view}-${refresh}`}
              token={token}
              companyId={Number(company)}
              conversationId={selected.id}
              view={selected.view}
              onClose={() => setSelected(null)}
            />
          )}
          <p className="footnote">
            Os textos são criptografados. Dados pessoais reconhecidos são
            mascarados antes da gravação. Repetir a coleta atualiza a amostra
            sem duplicar conversas.
          </p>
        </section>
      )}
    </>
  );
}
