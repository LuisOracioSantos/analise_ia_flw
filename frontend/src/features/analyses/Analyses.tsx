import { useEffect, useState } from "react";
import { MessagesSquare, RefreshCw } from "lucide-react";
import { api, message, type AnalysisRow, type Page } from "../../services/api";
import { ConversationMessages } from "./ConversationMessages";
import { Pagination } from "../../components/Pagination";

export function Analyses({ token }: { token: string }) {
  const [selected, setSelected] = useState<AnalysisRow | null>(null);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<AnalysisRow> | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setBusy(true);
    setError("");
    api<Page<AnalysisRow>>(`/analyses?page=${page}&size=20`, token, {
      signal: controller.signal,
    })
      .then((value) => {
        if (!controller.signal.aborted) setData(value);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [page, token, refresh]);
  return (
    <>
      <div className="section-title">
        <h1>Análises de conversas</h1>
        <button
          className="secondary analysis-refresh"
          disabled={busy}
          onClick={() => setRefresh((value) => value + 1)}
        >
          <RefreshCw size={16} />
          Atualizar tabela
        </button>
      </div>
      <div className="analysis-intro">
        <h2>Resultados das análises</h2>
      </div>
      {error && (
        <div className="feedback error" role="alert">
          <p>{error}</p>
          <button
            className="secondary"
            onClick={() => setRefresh((value) => value + 1)}
          >
            Tentar novamente
          </button>
        </div>
      )}
      <div
        className="table-wrap analysis-table"
        role="region"
        aria-label="Resultados das análises de conversas"
        tabIndex={0}
        aria-busy={busy}
      >
        <table>
          <caption className="sr-only">
            Nome, telefone, operador e tabulação atribuída à conversa
          </caption>
          <thead>
            <tr>
              <th scope="col">Nome</th>
              <th scope="col">Telefone</th>
              <th scope="col">Operador</th>
              <th scope="col">Tabulação atribuída</th>
              <th scope="col">Mensagens</th>
            </tr>
          </thead>
          <tbody>
            {busy ? (
              <tr>
                <td colSpan={5}>
                  <p className="analysis-loading" role="status">
                    Carregando análises…
                  </p>
                </td>
              </tr>
            ) : error ? (
              <tr>
                <td colSpan={5}>
                  Os resultados não puderam ser carregados. Tente novamente.
                </td>
              </tr>
            ) : data?.items.length ? (
              data.items.map((row) => (
                <tr key={row.id}>
                  <td className="analysis-name">
                    {row.nome || "Nome não informado"}
                  </td>
                  <td className="analysis-phone">
                    {row.telefone || "Telefone não informado"}
                  </td>
                  <td>{row.operador || "Operador não informado"}</td>
                  <td>
                    <span className="analysis-classification">
                      {row.tabulacao_ia}
                    </span>
                  </td>
                  <td>
                    {row.empresa_id && row.conversa_registro_id ? (
                      <button
                        className="secondary"
                        onClick={() => setSelected(row)}
                      >
                        Mostrar mensagens
                      </button>
                    ) : (
                      "Histórico indisponível"
                    )}
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={5}>
                  <div className="analysis-empty">
                    <MessagesSquare size={30} aria-hidden="true" />
                    <h3>Nenhuma conversa analisada</h3>
                    <p>
                      Os resultados aparecerão aqui quando as conversas forem
                      analisadas pela IA.
                    </p>
                  </div>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {data && !error && (
        <Pagination
          page={page}
          total={data.total}
          next={data.has_next}
          busy={busy}
          onPage={(value) => {
            setSelected(null);
            setPage(value);
          }}
        />
      )}
      {selected?.empresa_id && selected.conversa_registro_id && (
        <ConversationMessages
          key={selected.id}
          token={token}
          companyId={selected.empresa_id}
          conversationId={selected.conversa_registro_id}
          onClose={() => setSelected(null)}
        />
      )}
      <p className="footnote">
        A tabulação pode vir da IA ou da regra padrão da empresa. Ela não altera
        automaticamente o CRM.
      </p>
    </>
  );
}
