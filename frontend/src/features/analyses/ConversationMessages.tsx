import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { api, message, type Page } from "../../services/api";
import { Pagination } from "../../components/Pagination";

interface Detail {
  id: number;
  reference: string;
  nome: string | null;
  telefone: string | null;
  operador: string | null;
  status: string;
}
interface Message {
  id: number;
  direction: string;
  text: string;
  created_at: string;
}
interface Decision {
  classification: string;
  reason: string;
  summary?: string | null;
  provider: string;
  model: string;
  processed_at: string;
}
export function ConversationMessages({
  token,
  companyId,
  conversationId,
  onClose,
  view = "messages",
}: {
  token: string;
  companyId: number;
  conversationId: number;
  onClose: () => void;
  view?: "messages" | "summary";
}) {
  const summaryOnly = view === "summary";
  const [detail, setDetail] = useState<Detail | null>(null);
  const [data, setData] = useState<Page<Message> | null>(null);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    if (dialog) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
      closeRef.current?.focus();
    }
    document.body.style.overflow = "hidden";
    return () => {
      if (dialog?.open && typeof dialog.close === "function") dialog.close();
      document.body.style.overflow = previousOverflow;
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setBusy(true);
    setError("");
    setData(null);
    const base = `/companies/${companyId}/collection/conversations/${conversationId}`;
    Promise.all([
      api<Detail>(base, token, { signal: controller.signal }),
      summaryOnly
        ? null
        : api<Page<Message>>(`${base}/messages?page=${page}&size=20`, token, {
            signal: controller.signal,
          }),
      api<Decision | null>(`${base}/decision`, token, {
        signal: controller.signal,
      }),
    ])
      .then(([value, messages, result]) => {
        if (!controller.signal.aborted) {
          setDetail(value);
          setData(messages);
          setDecision(result);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(message(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [companyId, conversationId, token, page, retry, summaryOnly]);
  return createPortal(
    <dialog
      ref={dialogRef}
      className="conversation-dialog"
      aria-labelledby="conversation-messages-title"
      aria-busy={busy}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="conversation-dialog-shell">
        <div className="conversation-dialog-header">
          <div className="conversation-dialog-heading">
            {!summaryOnly && (
              <span className="dialog-eyebrow">Histórico da conversa</span>
            )}
            <h2 id="conversation-messages-title">
              {summaryOnly ? "Resumo" : "Mensagens"} da conversa #
              {conversationId}
            </h2>
          </div>
          <button
            ref={closeRef}
            className="dialog-close"
            onClick={onClose}
            aria-label={summaryOnly ? "Fechar resumo" : "Fechar mensagens"}
            type="button"
          >
            <X size={16} />
          </button>
        </div>
        <div className="conversation-dialog-body">
          <dl className="conversation-meta">
            <div>
              <dt>Contato</dt>
              <dd>{detail?.nome || "Nome não informado"}</dd>
            </div>
            <div>
              <dt>Telefone</dt>
              <dd>{detail?.telefone || "Não informado"}</dd>
            </div>
            <div>
              <dt>Operador</dt>
              <dd>{detail?.operador || "Não informado"}</dd>
            </div>
            {detail?.reference && (
              <div className="conversation-flw-reference">
                <dt>ID da conversa na FLW</dt>
                <dd>{detail.reference}</dd>
              </div>
            )}
          </dl>
          {busy && (
            <p role="status">
              Carregando {summaryOnly ? "resumo" : "mensagens"}…
            </p>
          )}
          {error && (
            <div className="feedback error" role="alert">
              <p>{error}</p>
              <button
                className="secondary"
                onClick={() => setRetry((v) => v + 1)}
              >
                Tentar novamente
              </button>
            </div>
          )}
          {!busy &&
            !error &&
            (summaryOnly ? (
              decision?.summary ? (
                <div className="decision-summary">
                  <p>{decision.summary}</p>
                </div>
              ) : (
                <p>O resumo ainda não está disponível para esta conversa.</p>
              )
            ) : (
              <>
                {decision && (
                  <div className="decision-summary">
                    <h3>{decision.classification}</h3>
                    <p>{decision.reason}</p>
                    <small>
                      {decision.provider === "local"
                        ? "Regra local · sem IA"
                        : decision.provider === "openai"
                          ? "OpenAI"
                          : "Gemini"}{" "}
                      · {decision.model} ·{" "}
                      {new Date(decision.processed_at).toLocaleString("pt-BR", {
                        timeZone: "America/Sao_Paulo",
                      })}
                    </small>
                  </div>
                )}
                <ol className="conversation-messages">
                  {data?.items.map((item) => (
                    <li
                      className={
                        item.direction === "TO_HUB"
                          ? "message-operator"
                          : "message-contact"
                      }
                      key={item.id}
                    >
                      <div className="message-heading">
                        <strong>
                          {item.direction === "TO_HUB"
                            ? "Operador / sistema"
                            : item.direction === "FROM_HUB"
                              ? "Cliente"
                              : "Autor não identificado"}
                        </strong>
                        <time dateTime={item.created_at}>
                          {new Date(item.created_at).toLocaleString("pt-BR", {
                            timeZone: "America/Sao_Paulo",
                          })}
                        </time>
                      </div>
                      <p>{item.text}</p>
                    </li>
                  ))}
                </ol>
                {!data?.items.length && (
                  <p>Nenhuma mensagem armazenada nesta conversa.</p>
                )}
              </>
            ))}
        </div>
        {!summaryOnly && !busy && !error && (
          <div className="conversation-dialog-footer">
            {data && (
              <Pagination
                page={page}
                total={data.total}
                next={data.has_next}
                busy={busy}
                onPage={setPage}
              />
            )}
            <p className="footnote">
              Amostra recuperada da conversa. Dados pessoais reconhecidos nos
              textos são mascarados.
            </p>
          </div>
        )}
      </div>
    </dialog>,
    document.body,
  );
}
