import { useEffect, useState } from "react";
import { Save, Settings2 } from "lucide-react";
import { api, message } from "../../services/api";

interface AutomationView {
  minimum_messages_for_ai: number;
  message_limit: number;
  enabled: boolean;
  days: number[];
  time: string;
  last_run_date: string | null;
  last_status: string | null;
  last_collected: number;
  last_processed: number;
  last_failed: number;
  last_error: string | null;
}

const weekdays = [
  "Segunda-feira",
  "Terça-feira",
  "Quarta-feira",
  "Quinta-feira",
  "Sexta-feira",
  "Sábado",
  "Domingo",
];

export function CompanyAutomation({
  companyId,
  token,
}: {
  companyId: number;
  token: string;
}) {
  const [current, setCurrent] = useState<AutomationView | null>(null);
  const [minimum, setMinimum] = useState("0");
  const [limit, setLimit] = useState("10");
  const [enabled, setEnabled] = useState(false);
  const [days, setDays] = useState<number[]>([]);
  const [time, setTime] = useState("18:00");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<AutomationView>(
      `/companies/${companyId}/collection/automation`,
      token,
      {
        signal: controller.signal,
      },
    )
      .then((value) => {
        if (controller.signal.aborted) return;
        setCurrent(value);
        setMinimum(String(value.minimum_messages_for_ai));
        setLimit(String(value.message_limit));
        setEnabled(value.enabled);
        setDays(value.days);
        setTime(value.time);
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(message(cause));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [companyId, token, retry]);

  function toggleDay(day: number) {
    setDays((selected) =>
      selected.includes(day)
        ? selected.filter((item) => item !== day)
        : [...selected, day].sort((a, b) => a - b),
    );
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const value = Number(minimum);
    if (!Number.isInteger(value) || value < 0 || value > 99) {
      setError("Informe um número de 0 a 99 mensagens.");
      return;
    }
    const messageLimit = Number(limit);
    if (
      !Number.isInteger(messageLimit) ||
      messageLimit < 1 ||
      messageLimit > 100
    ) {
      setError("Informe um limite de 1 a 100 mensagens por conversa.");
      return;
    }
    if (enabled && days.length === 0) {
      setError("Selecione ao menos um dia para a execução automática.");
      return;
    }
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await api<AutomationView>(
        `/companies/${companyId}/collection/automation`,
        token,
        {
          method: "PUT",
          body: JSON.stringify({
            minimum_messages_for_ai: value,
            message_limit: messageLimit,
            enabled,
            days,
            time,
          }),
        },
      );
      setCurrent(updated);
      setMinimum(String(updated.minimum_messages_for_ai));
      setLimit(String(updated.message_limit));
      setEnabled(updated.enabled);
      setDays(updated.days);
      setTime(updated.time);
      setNotice("Configurações salvas para esta empresa.");
    } catch (cause) {
      setError(message(cause));
    } finally {
      setSaving(false);
    }
  }

  const exceedsCollection =
    current !== null && minimum !== "" && Number(minimum) >= Number(limit);

  return (
    <section
      className="source-section company-automation"
      aria-labelledby="automation-title"
    >
      <h2 id="automation-title">
        <Settings2 size={21} aria-hidden="true" />
        Automação de conversas
      </h2>
      {loading ? (
        <p role="status">Carregando configurações…</p>
      ) : !current ? (
        <div className="feedback error" role="alert">
          {error}
          <button
            className="secondary"
            onClick={() => setRetry((value) => value + 1)}
          >
            Tentar novamente
          </button>
        </div>
      ) : (
        <>
          <form onSubmit={save}>
            <div className="automation-grid">
              <div className="automation-message-limits">
                <div className="automation-rule">
                  <div className="automation-rule-copy">
                    <label htmlFor="automation-minimum">
                      Mínimo de mensagens para usar IA
                    </label>
                  </div>
                  <div className="automation-rule-control">
                    <input
                      id="automation-minimum"
                      type="number"
                      min={0}
                      max={99}
                      step={1}
                      required
                      value={minimum}
                      disabled={saving}
                      onChange={(event) => setMinimum(event.target.value)}
                    />
                  </div>
                </div>
                <label className="automation-collection-limit">
                  Últimas mensagens por conversa
                  <input
                    type="number"
                    min={1}
                    max={100}
                    step={1}
                    required
                    value={limit}
                    disabled={saving}
                    onChange={(event) => setLimit(event.target.value)}
                  />
                </label>
                {exceedsCollection && (
                  <p className="feedback ai-threshold-warning" role="status">
                    O limite de coleta precisa ser maior que o mínimo para usar
                    IA.
                  </p>
                )}
              </div>
              <div className="automation-schedule">
                <label className="schedule-toggle default-switch">
                  <span>Execução automática</span>
                  <input
                    type="checkbox"
                    checked={enabled}
                    disabled={saving}
                    onChange={(event) => setEnabled(event.target.checked)}
                  />
                </label>
                {enabled && (
                  <div className="automation-schedule-fields">
                    <fieldset className="schedule-days" disabled={saving}>
                      <legend>Dias da semana</legend>
                      <div className="schedule-day-grid">
                        {weekdays.map((label, day) => (
                          <label
                            key={label}
                            className={days.includes(day) ? "selected" : ""}
                          >
                            <input
                              type="checkbox"
                              checked={days.includes(day)}
                              onChange={() => toggleDay(day)}
                            />
                            <span aria-hidden="true">{label.slice(0, 3)}</span>
                            <span className="sr-only">{label}</span>
                          </label>
                        ))}
                      </div>
                    </fieldset>
                    <label className="schedule-time">
                      Horário de Brasília
                      <input
                        type="time"
                        value={time}
                        required
                        disabled={saving}
                        onChange={(event) => setTime(event.target.value)}
                      />
                    </label>
                  </div>
                )}
              </div>
            </div>
            <div className="automation-actions">
              {error && (
                <p className="feedback error" role="alert">
                  {error}
                </p>
              )}
              {notice && (
                <p className="feedback success" role="status">
                  {notice}
                </p>
              )}
              <button type="submit" disabled={saving}>
                <Save size={17} />
                {saving ? "Salvando…" : "Salvar configurações"}
              </button>
            </div>
          </form>
          {current.last_run_date && (
            <div className="automation-last-run">
              <span>
                Última execução ·{" "}
                {new Date(
                  `${current.last_run_date}T12:00:00`,
                ).toLocaleDateString("pt-BR")}
              </span>
              <span>
                {current.last_status === "completed"
                  ? "Concluída"
                  : current.last_status === "completed_with_errors"
                    ? "Concluída com falhas"
                    : current.last_status === "running"
                      ? "Em andamento"
                      : current.last_status === "pending"
                        ? "Aguardando próximo lote"
                        : "Falhou"}
              </span>
              <span>
                {current.last_processed} classificadas · {current.last_failed}{" "}
                falhas
              </span>
              {current.last_error && (
                <p className="feedback error" role="alert">
                  {current.last_error}
                </p>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
