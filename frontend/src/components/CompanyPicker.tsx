import { useEffect, useState } from "react";
import { api, message, type Company, type Page } from "../services/api";
import { Pagination } from "./Pagination";

export function CompanyPicker({
  token,
  value,
  onChange,
  disabled = false,
}: {
  token: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const [data, setData] = useState<Page<Company> | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Company | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search);
      setPage(1);
    }, 350);
    return () => clearTimeout(timer);
  }, [search]);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api<Page<Company>>(
      `/companies?page=${page}&size=20&search=${encodeURIComponent(query)}`,
      token,
      { signal: controller.signal },
    )
      .then((v) => {
        if (!controller.signal.aborted) setData(v);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e));
      });
    return () => controller.abort();
  }, [token, page, query]);
  useEffect(() => {
    if (!value || data?.items.some((c) => String(c.id) === value)) return;
    const controller = new AbortController();
    api<Company>(`/companies/${value}`, token, { signal: controller.signal })
      .then((v) => {
        if (!controller.signal.aborted) setSelected(v);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e));
      });
    return () => controller.abort();
  }, [value, token, data]);
  return (
    <div className="company-picker">
      <label>
        Buscar empresa
        <input
          type="search"
          value={search}
          maxLength={100}
          disabled={disabled}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Nome da empresa"
        />
      </label>
      <label>
        Empresa
        <select
          value={value}
          disabled={disabled}
          onChange={(e) => {
            setSelected(
              data?.items.find((c) => String(c.id) === e.target.value) ?? null,
            );
            onChange(e.target.value);
          }}
        >
          <option value="">Selecione uma empresa</option>
          {selected &&
            String(selected.id) === value &&
            !data?.items.some((c) => c.id === selected.id) && (
              <option value={selected.id}>{selected.nome}</option>
            )}
          {data?.items.map((c) => (
            <option key={c.id} value={c.id}>
              {c.nome}
            </option>
          ))}
        </select>
      </label>
      {data && data.total > 20 && (
        <Pagination
          page={page}
          total={data.total}
          next={data.has_next}
          busy={disabled}
          onPage={setPage}
        />
      )}
      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
