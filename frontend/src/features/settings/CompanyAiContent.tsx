import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { CompanyPicker } from "../../components/CompanyPicker";
import { api, message } from "../../services/api";

interface AiContent {
  content: string;
}

export function CompanyAiContent({ token }: { token: string }) {
  const [company, setCompany] = useState("");
  const [content, setContent] = useState("");
  const [loading, setLoading] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!company) return;
    const controller = new AbortController();
    setLoading(true);
    setLoaded(false);
    setError("");
    setContent("");
    api<AiContent>(`/companies/${company}/ai-content`, token, {
      signal: controller.signal,
    })
      .then((value) => {
        if (!controller.signal.aborted) {
          setContent(value.content);
          setLoaded(true);
        }
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(message(cause));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [company, token]);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!company) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const value = await api<AiContent>(
        `/companies/${company}/ai-content`,
        token,
        {
          method: "PUT",
          body: JSON.stringify({ content }),
        },
      );
      setContent(value.content);
      setNotice("Content salvo para as próximas análises desta empresa.");
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className="source-section company-ai-content"
      aria-labelledby="ai-content-title"
    >
      <h2 id="ai-content-title">Content da IA por empresa</h2>
      <CompanyPicker
        token={token}
        value={company}
        disabled={busy}
        onChange={(value) => {
          setCompany(value);
          setNotice("");
          setError("");
          setContent("");
          setLoaded(false);
        }}
      />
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
      {loading && <p role="status">Carregando content…</p>}
      {company && !loading && loaded && (
        <form onSubmit={save}>
          <label>
            Content
            <textarea
              rows={7}
              maxLength={8000}
              disabled={busy}
              value={content}
              onChange={(event) => setContent(event.target.value)}
              placeholder="Descreva o negócio, o objetivo dos atendimentos e o contexto necessário para interpretar as conversas."
            />
          </label>
          <p className="footnote">
            As classificações da empresa são incluídas automaticamente. Não é
            necessário copiá-las neste campo.
          </p>
          <button type="submit" disabled={busy}>
            <Save size={17} />
            {busy ? "Salvando…" : "Salvar content"}
          </button>
        </form>
      )}
    </section>
  );
}
