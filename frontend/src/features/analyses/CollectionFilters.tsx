import { useState } from "react";
import { Search } from "lucide-react";

export const emptyFilters = { name: "", phone: "", start: "", end: "" };

export function CollectionFilters({
  disabled,
  onApply,
}: {
  disabled: boolean;
  onApply: (filters: typeof emptyFilters) => void;
}) {
  const [draft, setDraft] = useState(emptyFilters);
  const [applied, setApplied] = useState(false);
  const invalidRange = Boolean(
    draft.start && draft.end && draft.start > draft.end,
  );
  return (
    <form
      className="collection-filters"
      aria-label="Filtrar conversas"
      onSubmit={(event) => {
        event.preventDefault();
        if (invalidRange) return;
        onApply(draft);
        setApplied(Object.values(draft).some(Boolean));
      }}
    >
      <label>
        Nome
        <input
          type="search"
          maxLength={120}
          value={draft.name}
          disabled={disabled}
          onChange={(event) => setDraft({ ...draft, name: event.target.value })}
        />
      </label>
      <label>
        Telefone
        <input
          type="tel"
          maxLength={30}
          value={draft.phone}
          disabled={disabled}
          onChange={(event) =>
            setDraft({ ...draft, phone: event.target.value })
          }
        />
      </label>
      <label>
        Data inicial
        <input
          type="date"
          value={draft.start}
          max={draft.end || undefined}
          disabled={disabled}
          onChange={(event) =>
            setDraft({ ...draft, start: event.target.value })
          }
        />
      </label>
      <label>
        Data final
        <input
          type="date"
          value={draft.end}
          min={draft.start || undefined}
          disabled={disabled}
          onChange={(event) => setDraft({ ...draft, end: event.target.value })}
        />
      </label>
      <div className="collection-filter-actions">
        <button
          type="submit"
          className="secondary"
          disabled={disabled || invalidRange}
        >
          <Search size={16} aria-hidden="true" /> Filtrar
        </button>
        {(applied || Object.values(draft).some(Boolean)) && (
          <button
            type="button"
            className="text-button"
            disabled={disabled}
            onClick={() => {
              setDraft(emptyFilters);
              if (applied) onApply(emptyFilters);
              setApplied(false);
            }}
          >
            Limpar filtros
          </button>
        )}
      </div>
      {invalidRange && (
        <p role="alert">
          A data inicial deve ser anterior ou igual à data final.
        </p>
      )}
    </form>
  );
}
