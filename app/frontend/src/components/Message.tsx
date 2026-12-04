import { useState } from "react";
import type { AnswerPayload, Citation, StoredMessage } from "../types";
import { FR } from "../strings";
import { CitationChip } from "./CitationChip";

/** The user's own turn. */
export function UserMessage({ text }: { text: string }) {
  return (
    <article className="flex justify-end" aria-label={FR.you}>
      <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-sky-600 px-4 py-2 text-white">
        {text}
      </p>
    </article>
  );
}

function CopyButton({ answer }: { answer: AnswerPayload }) {
  const [done, setDone] = useState(false);
  const plain = () => {
    const body = answer.refused
      ? answer.refusal_reason
      : answer.segments
          .map((segment) => {
            const refs = segment.citations.map((c) => c.chip).join(", ");
            return refs ? `${segment.text} (${refs})` : segment.text;
          })
          .join("\n\n");
    const sources = answer.sources.map((s) => `- ${s.chip} : « ${s.quotes[0] ?? ""} »`).join("\n");
    return [body, sources && `\n${FR.sourcesUsed} :\n${sources}`, `\n${FR.disclaimer}`]
      .filter(Boolean)
      .join("\n");
  };
  return (
    <button
      type="button"
      onClick={async () => {
        await navigator.clipboard?.writeText(plain());
        setDone(true);
        window.setTimeout(() => setDone(false), 1500);
      }}
      className="rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:text-slate-400 dark:hover:bg-slate-800"
    >
      {done ? FR.copied : FR.copy}
    </button>
  );
}

function Feedback({
  messageId,
  initial,
  onSend,
}: {
  messageId: string;
  initial: { rating: "up" | "down"; comment: string } | null;
  onSend: (messageId: string, rating: "up" | "down", comment: string) => Promise<void>;
}) {
  const [rating, setRating] = useState<"up" | "down" | null>(initial?.rating ?? null);
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState(initial?.comment ?? "");
  const [sent, setSent] = useState(Boolean(initial));

  const send = async (next: "up" | "down", withComment: string) => {
    setRating(next);
    await onSend(messageId, next, withComment);
    setSent(true);
    setOpen(false);
  };

  return (
    <div className="flex flex-wrap items-center gap-1">
      <button
        type="button"
        aria-label={FR.helpful}
        aria-pressed={rating === "up"}
        onClick={() => send("up", "")}
        className={`rounded px-2 py-1 text-xs hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:hover:bg-slate-800 ${
          rating === "up" ? "text-emerald-700 dark:text-emerald-300" : "text-slate-500"
        }`}
      >
        <span aria-hidden="true">👍</span>
      </button>
      <button
        type="button"
        aria-label={FR.notHelpful}
        aria-pressed={rating === "down"}
        onClick={() => setOpen((v) => !v)}
        className={`rounded px-2 py-1 text-xs hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:hover:bg-slate-800 ${
          rating === "down" ? "text-rose-700 dark:text-rose-300" : "text-slate-500"
        }`}
      >
        <span aria-hidden="true">👎</span>
      </button>
      {sent && !open && <span className="text-xs text-slate-500">{FR.feedbackSent}</span>}
      {open && (
        <form
          className="flex w-full flex-wrap items-center gap-2 pt-1"
          onSubmit={(event) => {
            event.preventDefault();
            void send("down", comment);
          }}
        >
          <label className="sr-only" htmlFor={`comment-${messageId}`}>
            {FR.feedbackComment}
          </label>
          <input
            id={`comment-${messageId}`}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder={FR.feedbackComment}
            className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:border-slate-600 dark:bg-slate-800"
          />
          <button type="submit" className="rounded bg-slate-700 px-2 py-1 text-xs text-white">
            {FR.feedbackSend}
          </button>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="rounded px-2 py-1 text-xs text-slate-500"
          >
            {FR.feedbackCancel}
          </button>
        </form>
      )}
    </div>
  );
}

/** One answer: its segments with their chips, its sources, its limits, its actions. */
export function AnswerMessage({
  message,
  answer,
  onOpenCitation,
  onFeedback,
}: {
  message?: StoredMessage;
  answer: AnswerPayload;
  onOpenCitation: (citation: Citation) => void;
  onFeedback: (messageId: string, rating: "up" | "down", comment: string) => Promise<void>;
}) {
  return (
    <article
      aria-label={FR.assistant}
      className="max-w-[92%] rounded-2xl rounded-bl-sm bg-white px-4 py-3 shadow-sm ring-1 ring-slate-200 dark:bg-slate-900 dark:ring-slate-700"
    >
      {answer.refused ? (
        <div>
          <p className="mb-1 flex items-center gap-2 font-semibold text-amber-800 dark:text-amber-200">
            <span aria-hidden="true">⚠</span>
            {answer.retrieval.status === "not_found" ? FR.articleNotFound : FR.refused}
          </p>
          <p className="whitespace-pre-wrap">{answer.refusal_reason || answer.retrieval.message}</p>
          <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">{FR.refusedHelp}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {answer.repealed.length > 0 && (
            <p className="rounded border border-amber-300 bg-amber-50 px-2 py-1 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100">
              {FR.repealedWarning(answer.repealed.join(", "))}
            </p>
          )}
          {answer.segments.map((segment, i) => (
            <p key={i} className="whitespace-pre-wrap leading-relaxed">
              {segment.text}{" "}
              <span className="inline-flex flex-wrap gap-1">
                {segment.citations.map((citation, j) => (
                  <CitationChip key={j} citation={citation} onOpen={onOpenCitation} />
                ))}
              </span>
            </p>
          ))}
        </div>
      )}

      {answer.limits && (
        <p className="mt-3 rounded bg-slate-50 px-2 py-1 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-300">
          <strong>{FR.limits} : </strong>
          {answer.limits}
        </p>
      )}

      {answer.sources.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            {FR.sourcesUsed} ({answer.sources.length})
          </summary>
          <ul className="mt-1 space-y-1">
            {answer.sources.map((source, i) => (
              <li key={i} className="text-xs text-slate-600 dark:text-slate-300">
                <button
                  type="button"
                  onClick={() =>
                    onOpenCitation({
                      chunk_id: source.chunk_id,
                      article: source.article,
                      quote: source.quotes[0] ?? "",
                      label: source.label,
                      offsets: null,
                      pages: source.pages,
                      statut: source.statut,
                      corpus: source.corpus,
                      chip: source.chip,
                    })
                  }
                  className="font-medium text-sky-700 underline hover:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:text-sky-300"
                >
                  {source.chip}
                </button>{" "}
                <span className="italic">« {source.quotes[0]} »</span>
                {source.pages.length > 0 && <span> · {FR.page(source.pages[0] ?? null)}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}

      <footer className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2 dark:border-slate-800">
        <span className="text-xs text-slate-400">
          {answer.verification.verified} citation
          {answer.verification.verified > 1 ? "s" : ""} vérifiée
          {answer.verification.verified > 1 ? "s" : ""} · {answer.seconds.toFixed(1)} s
        </span>
        <span className="flex items-center gap-1">
          <CopyButton answer={answer} />
          {answer.id && (
            <Feedback
              messageId={answer.id}
              initial={message?.feedback ?? null}
              onSend={onFeedback}
            />
          )}
        </span>
      </footer>
    </article>
  );
}
