import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { api, message } from "../../services/api";

interface Settings {
  enabled: boolean;
  minimum_messages: number;
  instructions: string;
}

export function SummarySettings({
  company,
  token,
}: {
  company: string;
  token: string;
}) {
  const endpoint = `/companies/${company}/ai-summary`;
  const [settings, setSettings] = useState<Settings | null>(null);
  const [minimum, setMinimum] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<Settings>(endpoint, token, { signal: controller.signal })
      .then((value) => {
        if (controller.signal.aborted) return;
        setSettings(value);
        setMinimum(String(value.minimum_messages));
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(message(cause));
      });
    return () => controller.abort();
  }, [endpoint, token]);

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!settings || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const value = await api<Settings>(endpoint, token, {
        method: "PUT",
        body: JSON.stringify({
          ...settings,
          minimum_messages: Number(minimum),
        }),
      });
      setSettings(value);
      setMinimum(String(value.minimum_messages));
      setNotice("Configuração de resumo salva para esta empresa.");
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="source-section instructions-form company-summary-settings"
      onSubmit={save}
    >
      <h2>Resumo da conversa de WhatsApp</h2>
      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="feedback" role="status">
          {notice}
        </p>
      )}
      {!settings && !error && (
        <p role="status">Carregando configuração de resumo…</p>
      )}
      {settings && (
        <>
          <label className="default-switch summary-switch">
            <input
              type="checkbox"
              checked={settings.enabled}
              disabled={busy}
              onChange={(event) =>
                setSettings({ ...settings, enabled: event.target.checked })
              }
            />
            Habilitar resumo de conversas
          </label>
          <label>
            Mínimo de mensagens
            <input
              type="number"
              required
              min={1}
              max={10000}
              step={1}
              value={minimum}
              disabled={busy}
              onChange={(event) => setMinimum(event.target.value)}
            />
          </label>
          <label>
            Instruções para resumir a conversa
            <textarea
              rows={6}
              maxLength={8000}
              disabled={busy}
              value={settings.instructions}
              onChange={(event) =>
                setSettings({ ...settings, instructions: event.target.value })
              }
              placeholder="Indique o que incluir no resumo, como motivo do contato, decisões e pendências."
            />
          </label>
          <button type="submit" disabled={busy}>
            <Save size={17} />
            {busy ? "Salvando…" : "Salvar configuração de resumo"}
          </button>
        </>
      )}
    </form>
  );
}
