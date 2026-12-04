import { useState } from "react";
import { Save } from "lucide-react";
import { api, message, type CompanyDetail } from "../../services/api";

export function CompanyCreate({
  token,
  onCreated,
  onCancel,
}: {
  token: string;
  onCreated: (company: CompanyDetail) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [flwToken, setFlwToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const company = await api<CompanyDetail>("/companies", token, {
        method: "POST",
        body: JSON.stringify({
          nome: name.trim(),
          flw_company_id: companyId.trim(),
          flw_token: flwToken,
        }),
      });
      setFlwToken("");
      onCreated(company);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section
      className="source-section company-create"
      aria-labelledby="company-create-title"
    >
      <h2 id="company-create-title">Nova empresa</h2>
      <p>
        Cadastre os dados de acesso à FLW para recuperar as conversas desta
        empresa.
      </p>
      <form onSubmit={submit}>
        <div className="company-create-fields">
          <label>
            Nome da empresa
            <input
              autoFocus
              required
              maxLength={200}
              value={name}
              disabled={busy}
              autoComplete="organization"
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            Company ID FLW
            <input
              required
              maxLength={200}
              pattern="[A-Za-z0-9_-]+"
              value={companyId}
              disabled={busy}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => setCompanyId(e.target.value)}
            />
          </label>
          <label className="company-token">
            Token FLW
            <input
              required
              type="password"
              maxLength={8192}
              value={flwToken}
              disabled={busy}
              autoComplete="new-password"
              spellCheck={false}
              aria-describedby="company-token-help"
              onChange={(e) => setFlwToken(e.target.value)}
            />
          </label>
        </div>
        <p className="footnote" id="company-token-help">
          O token será criptografado e não será exibido nas consultas.
        </p>
        {error && (
          <p className="feedback error" role="alert">
            {error}
          </p>
        )}
        <div className="company-create-actions">
          <button
            type="submit"
            disabled={busy || !name.trim() || !companyId.trim() || !flwToken}
          >
            <Save size={17} />
            {busy ? "Salvando empresa…" : "Salvar empresa"}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={onCancel}
          >
            Cancelar
          </button>
        </div>
      </form>
    </section>
  );
}
