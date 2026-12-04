import { useEffect, useState } from "react";
import { Check, KeyRound, Trash2 } from "lucide-react";
import { api, message, type ProviderConfig } from "../../services/api";

export function ProviderForm({
  config,
  token,
  onSave,
  endpoint = "/settings/providers",
  onFormStateChange,
}: {
  config: ProviderConfig;
  token: string;
  endpoint?: string;
  onSave: (value: ProviderConfig) => void;
  onFormStateChange?: (dirty: boolean, busy: boolean) => void;
}) {
  const [model, setModel] = useState(config.model);
  const [key, setKey] = useState("");
  const [enabled, setEnabled] = useState(config.enabled);
  const [timeout, setTimeoutValue] = useState(config.timeout_seconds);
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const dirty =
    model !== config.model ||
    enabled !== config.enabled ||
    timeout !== config.timeout_seconds ||
    key !== "";
  useEffect(() => {
    onFormStateChange?.(dirty, Boolean(busy));
  }, [dirty, busy, onFormStateChange]);
  async function save(event: React.FormEvent) {
    event.preventDefault();
    const trimmedKey = key.trim();
    if (key && (!trimmedKey || /\s/.test(trimmedKey))) {
      setError(
        "A chave de API não pode conter espaços internos. Confira o texto copiado e tente novamente.",
      );
      setNotice("");
      return;
    }
    setBusy("save");
    setError("");
    setNotice("");
    try {
      const result = await api<ProviderConfig>(
        `${endpoint}/${config.provider}`,
        token,
        {
          method: "PUT",
          body: JSON.stringify({
            model,
            enabled,
            timeout_seconds: timeout,
            ...(trimmedKey ? { api_key: trimmedKey } : {}),
          }),
        },
      );
      onSave(result);
      setKey("");
      setNotice("Configuração salva. Você já pode testar a conexão.");
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy("");
    }
  }
  async function test() {
    setBusy("test");
    setError("");
    setNotice("");
    try {
      const result = await api<{ message: string }>(
        `${endpoint}/${config.provider}/test`,
        token,
        { method: "POST" },
      );
      setNotice(result.message);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy("");
    }
  }
  async function remove() {
    if (!window.confirm("Remover a chave e a configuração deste provedor?"))
      return;
    setBusy("remove");
    setError("");
    setNotice("");
    try {
      await api<void>(`${endpoint}/${config.provider}`, token, {
        method: "DELETE",
      });
      onSave({
        ...config,
        model: "",
        enabled: false,
        has_api_key: false,
        timeout_seconds: 30,
      });
      setModel("");
      setKey("");
      setEnabled(false);
      setTimeoutValue(30);
      setNotice("Chave e configuração removidas.");
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy("");
    }
  }
  return (
    <form
      className="provider-form"
      aria-label={`Configuração de ${config.provider === "openai" ? "ChatGPT" : "Gemini"}`}
      onSubmit={save}
    >
      <div className="form-fields">
        <label>
          Identificador do modelo
          <input
            aria-label="Identificador do modelo"
            required
            maxLength={120}
            pattern="[a-zA-Z0-9._-]+"
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder={
              config.provider === "openai"
                ? "Ex.: gpt-4.1-mini"
                : "Ex.: gemini-3.5-flash-lite"
            }
            autoComplete="off"
          />
        </label>
        <label>
          Chave de API
          <div className="input-icon">
            <KeyRound size={16} />
            <input
              aria-label="Chave de API"
              type="password"
              autoComplete="new-password"
              value={key}
              maxLength={512}
              onChange={(e) => setKey(e.target.value)}
              placeholder={
                config.has_api_key
                  ? "Nova chave (opcional)"
                  : "Cole a chave de API"
              }
            />
          </div>
          <small>
            {config.has_api_key
              ? "A chave atual permanece salva se este campo ficar vazio."
              : "A chave será criptografada e não poderá ser visualizada pela tela."}
          </small>
        </label>
        <div className="form-row">
          <label>
            Tempo limite (segundos)
            <input
              type="number"
              min={5}
              max={60}
              required
              value={timeout}
              onChange={(e) => setTimeoutValue(Number(e.target.value))}
            />
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
            />
            Habilitar provedor
          </label>
        </div>
      </div>
      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="feedback success" role="status">
          <Check size={16} />
          {notice}
        </p>
      )}
      <div className="form-actions">
        <button disabled={!!busy} type="submit">
          {busy === "save" ? "Salvando…" : "Salvar configuração"}
        </button>
        <button
          className="secondary"
          type="button"
          disabled={!!busy || dirty || !config.has_api_key || !config.model}
          onClick={test}
        >
          {busy === "test" ? "Testando…" : "Testar conexão"}
        </button>
        {config.has_api_key && (
          <button
            className="text-button danger"
            type="button"
            disabled={!!busy}
            onClick={remove}
          >
            <Trash2 size={15} />
            Remover
          </button>
        )}
      </div>
      <p className="footnote">
        O teste envia apenas uma mensagem sintética e pode consumir créditos da
        API.{dirty && " Salve as alterações antes de testar."}
      </p>
    </form>
  );
}
