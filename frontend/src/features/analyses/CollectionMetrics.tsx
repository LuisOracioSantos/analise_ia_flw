import { useEffect, useState } from "react";
import { api, message } from "../../services/api";

const indicators = [
  ["messages", "Mensagens recuperadas"],
  ["ai_tabulations", "Conversas tabuladas por IA"],
  ["default_tabulations", "Conversas com tabulação padrão"],
  ["tabulation_errors", "Erros em tabulação"],
  ["summary_errors", "Erros em resumos"],
  ["summaries", "Conversas resumidas"],
] as const;
type Metrics = Record<(typeof indicators)[number][0], number> & {
  missing_classification_criteria: number;
};

const formatCount = new Intl.NumberFormat("pt-BR");

export function CollectionMetrics({
  company,
  token,
  refresh,
}: {
  company: string;
  token: string;
  refresh: number;
}) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        if (document.visibilityState !== "hidden") {
          const value = await api<Metrics>(
            `/companies/${company}/collection/metrics`,
            token,
            {
              signal: controller.signal,
            },
          );
          if (!controller.signal.aborted) {
            setMetrics(value);
            setError("");
          }
        }
      } catch (cause) {
        if (!controller.signal.aborted) setError(message(cause));
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 30_000);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [company, refresh, token]);
  return (
    <section aria-label="Indicadores da empresa">
      {error && (
        <p className="feedback error" role="status">
          {error}
        </p>
      )}
      {!!metrics?.missing_classification_criteria && (
        <p className="feedback error" role="status">
          Tabulação bloqueada. Preencha o campo Descrição e critérios das
          classificações em Empresas → Classificações. Pendências na empresa:{" "}
          {metrics.missing_classification_criteria}.
        </p>
      )}
      <dl className="collection-metrics">
        {indicators.map(([key, label]) => (
          <div
            key={key}
            className="collection-metric"
            data-error={
              (key === "tabulation_errors" || key === "summary_errors") &&
              Boolean(metrics?.[key])
            }
          >
            <dt>{label}</dt>
            <dd>
              {typeof metrics?.[key] === "number"
                ? formatCount.format(metrics[key])
                : "—"}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
