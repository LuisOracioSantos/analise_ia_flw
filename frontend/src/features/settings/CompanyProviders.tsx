import { useEffect, useState } from "react";
import { api, message, type ProviderConfig } from "../../services/api";
import { ProviderSettings } from "./ProviderSettings";

export function CompanyProviders({
  companyId,
  token,
}: {
  companyId: number;
  token: string;
}) {
  const [providers, setProviders] = useState<ProviderConfig[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const endpoint = `/companies/${companyId}/providers`;
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api<ProviderConfig[]>(endpoint, token, { signal: controller.signal })
      .then((value) => {
        if (!controller.signal.aborted) setProviders(value);
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(message(cause));
      });
    return () => controller.abort();
  }, [endpoint, token, retry]);
  if (error)
    return (
      <div className="feedback error" role="alert">
        <p>{error}</p>
        <button
          type="button"
          className="secondary"
          onClick={() => setRetry((value) => value + 1)}
        >
          Tentar novamente
        </button>
      </div>
    );
  if (!providers) return <p role="status">Carregando provedores…</p>;
  return (
    <ProviderSettings
      providers={providers}
      token={token}
      endpoint={endpoint}
      onSave={(value) =>
        setProviders(
          (items) =>
            items?.map((item) =>
              item.provider === value.provider ? value : item,
            ) ?? null,
        )
      }
    />
  );
}
