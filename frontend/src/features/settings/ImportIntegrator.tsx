import { useState } from "react";
import { Download, Check } from "lucide-react";
import { api, message } from "../../services/api";

interface ImportSummary {
  empresas_criadas: number;
  empresas_atualizadas: number;
  crms: number;
  tabulacoes: number;
  campos: number;
  message: string;
}

export function ImportIntegrator({
  token,
  connected,
  onImported,
}: {
  token: string;
  connected: boolean;
  onImported: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportSummary | null>(null);
  const [error, setError] = useState("");
  async function importData() {
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(
        await api<ImportSummary>("/integrator/import", token, {
          method: "POST",
        }),
      );
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="import-integrator" aria-busy={busy}>
      <h3>Trazer empresas para o PostgreSQL</h3>
      <p>
        Importe empresas, contas FLW, configurações CRM, tabulações e campos
        personalizados. Depois, consulte esses dados no banco da aplicação.
      </p>
      <p className="footnote">
        Reimportar atualiza as configurações das empresas identificadas na
        origem. Usuários, senhas de acesso, conversas e históricos não são
        importados. O SQLite permanece sem alterações.
      </p>
      <div className="form-actions">
        <button
          type="button"
          disabled={busy || !connected}
          onClick={importData}
        >
          <Download size={16} />
          {busy
            ? "Importando empresas e configurações…"
            : "Importar empresas e configurações"}
        </button>
        {result && (
          <button type="button" className="secondary" onClick={onImported}>
            Ver empresas no PostgreSQL
          </button>
        )}
      </div>
      {busy && (
        <p className="footnote" role="status">
          Aguarde a conclusão da importação. Todos os dados serão gravados
          juntos.
        </p>
      )}
      {!connected && (
        <p className="footnote">
          Verifique a conexão com o SQLite para habilitar a importação.
        </p>
      )}
      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="feedback success" role="status">
          <Check size={16} />
          <div>
            <p>{result.message}</p>
            <p>
              {result.empresas_criadas} novas · {result.empresas_atualizadas}{" "}
              atualizadas · {result.crms} CRMs · {result.tabulacoes} tabulações
              · {result.campos} campos
            </p>
          </div>
        </div>
      )}
      <p className="footnote">
        Para trabalhar sem o SQLite após importar, use o acesso local
        PostgreSQL. O login com credenciais do integrador continua dependendo da
        origem.
      </p>
    </div>
  );
}
