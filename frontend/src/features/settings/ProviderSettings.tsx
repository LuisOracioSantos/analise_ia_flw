import { useCallback, useState } from "react";
import { ProviderForm } from "./ProviderForm";
import type { Provider, ProviderConfig } from "../../services/api";

const providerNames: Record<Provider, string> = {
  openai: "ChatGPT · OpenAI",
  gemini: "Gemini · Google",
};

export function ProviderSettings({
  providers,
  token,
  onSave,
  endpoint,
}: {
  providers: ProviderConfig[];
  token: string;
  endpoint?: string;
  onSave: (value: ProviderConfig) => void;
}) {
  const [selected, setSelected] = useState<Provider>(
    () =>
      providers.find((item) => item.provider === "openai")?.provider ??
      providers[0]?.provider ??
      "openai",
  );
  const [formState, setFormState] = useState({ dirty: false, busy: false });
  const handleFormStateChange = useCallback((dirty: boolean, busy: boolean) => {
    setFormState((current) =>
      current.dirty === dirty && current.busy === busy
        ? current
        : { dirty, busy },
    );
  }, []);
  const config =
    providers.find((item) => item.provider === selected) ?? providers[0];

  if (!config) {
    return (
      <p className="feedback">Nenhum provedor disponível para configuração.</p>
    );
  }

  return (
    <section
      className="source-section provider-settings"
      aria-label="Configuração de provedores de IA"
    >
      <div className="provider-selection">
        <label>
          Provedor de IA
          <select
            value={config.provider}
            disabled={formState.busy}
            onChange={(event) => {
              const next = event.target.value as Provider;
              if (next === selected) return;
              if (
                formState.dirty &&
                !window.confirm(
                  "Descartar as alterações não salvas deste provedor?",
                )
              ) {
                event.target.value = selected;
                return;
              }
              setSelected(next);
              setFormState({ dirty: false, busy: false });
            }}
          >
            {providers.map((item) => (
              <option key={item.provider} value={item.provider}>
                {providerNames[item.provider]}
              </option>
            ))}
          </select>
        </label>
        <span className={`status ${config.has_api_key ? "good" : ""}`}>
          {config.has_api_key ? "Chave cadastrada" : "A configurar"}
        </span>
      </div>
      <ProviderForm
        key={config.provider}
        config={config}
        token={token}
        endpoint={endpoint}
        onSave={onSave}
        onFormStateChange={handleFormStateChange}
      />
    </section>
  );
}
