export function Pagination({
  page,
  total,
  next,
  busy,
  onPage,
}: {
  page: number;
  total: number;
  next: boolean;
  busy?: boolean;
  onPage: (page: number) => void;
}) {
  return (
    <div className="pagination">
      <span>
        {total} registros · Página {page}
      </span>
      <div>
        <button
          type="button"
          className="secondary"
          disabled={page === 1 || busy}
          onClick={() => onPage(page - 1)}
        >
          Anterior
        </button>
        <button
          type="button"
          className="secondary"
          disabled={!next || busy}
          onClick={() => onPage(page + 1)}
        >
          Próxima
        </button>
      </div>
    </div>
  );
}
