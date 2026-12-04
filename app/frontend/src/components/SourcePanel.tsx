import { useEffect, useRef } from "react";
import type { Article, Citation } from "../types";
import { FR } from "../strings";
import { StatusBadge } from "./StatusBadge";
import { TableBlocks, TableView } from "./TableView";

/**
 * Highlight the cited extract inside the article's raw text.
 *
 * The offsets come from the verification pass, which matched the quote against this exact
 * string, so they are used as given. If they are absent (the quote was verified against the
 * title or a footnote, which the panel shows separately) the text is rendered unmarked rather
 * than guessing a position.
 */
function Highlighted({ text, offsets }: { text: string; offsets: [number, number] | null }) {
  const markRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [text, offsets]);

  if (!offsets) return <>{text}</>;
  const [start, end] = offsets;
  if (start < 0 || end > text.length || start >= end) return <>{text}</>;
  return (
    <>
      {text.slice(0, start)}
      <mark
        ref={markRef}
        className="rounded bg-yellow-200 px-0.5 dark:bg-yellow-600 dark:text-slate-50"
      >
        {text.slice(start, end)}
      </mark>
      {text.slice(end)}
    </>
  );
}

export function SourcePanel({
  article,
  citation,
  loading,
  error,
  onClose,
  onOpenArticle,
}: {
  article: Article | null;
  citation: Citation | null;
  loading: boolean;
  error: string;
  onClose: () => void;
  onOpenArticle: (id: string) => void;
}) {
  const closeRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const repealed = article != null && article.statut !== "en vigueur";

  return (
    <aside
      role="complementary"
      aria-label={FR.sourcePanel}
      className="flex h-full w-full flex-col border-l border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900 md:w-[26rem] lg:w-[32rem]"
    >
      <header className="flex items-start justify-between gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-700">
        <div className="min-w-0">
          <p className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">
            {FR.sourcePanel}
          </p>
          <h2 className="truncate text-base font-semibold">
            {article?.label ?? citation?.label ?? FR.loading}
          </h2>
          {article && (
            <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
              <StatusBadge statut={article.statut} />
              <span>{FR.page(article.pages.debut)}</span>
              {article.pages.imprimee_debut != null && (
                <span>({FR.printedPage(article.pages.imprimee_debut)})</span>
              )}
              {article.impot.length > 0 && <span>· {article.impot.join(", ")}</span>}
            </p>
          )}
        </div>
        <button
          ref={closeRef}
          type="button"
          onClick={onClose}
          aria-label={FR.closePanel}
          className="rounded p-1 text-slate-500 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:hover:bg-slate-800"
        >
          <span aria-hidden="true">✕</span>
        </button>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-3 text-sm">
        {loading && <p className="text-slate-500">{FR.loading}</p>}
        {error && !loading && (
          <p role="alert" className="rounded bg-rose-50 p-3 text-rose-900 dark:bg-rose-950 dark:text-rose-200">
            {error}
          </p>
        )}

        {article && !loading && (
          <>
            {article.intitule && <p className="mb-2 font-medium">{article.intitule}</p>}

            {repealed && (
              <p className="mb-3 rounded border border-amber-300 bg-amber-50 p-2 text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100">
                {FR.repealedWarning(article.label)}
              </p>
            )}

            {article.hierarchie.length > 0 && (
              <details className="mb-3 rounded bg-slate-50 p-2 dark:bg-slate-800">
                <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {FR.hierarchy}
                </summary>
                <ol className="mt-1 space-y-0.5 text-xs text-slate-600 dark:text-slate-300">
                  {article.hierarchie.map((level, i) => (
                    <li key={i} style={{ paddingLeft: `${i * 0.6}rem` }}>
                      {level}
                    </li>
                  ))}
                </ol>
              </details>
            )}

            {citation?.quote && (
              <section className="mb-3">
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {FR.citedExtract}
                </h3>
                <blockquote className="border-l-4 border-yellow-400 bg-yellow-50 px-3 py-2 italic dark:bg-yellow-950/40">
                  {citation.quote}
                </blockquote>
                {citation.offsets == null && citation.source_field === "intitule" && (
                  <p className="mt-1 text-xs text-slate-500">{FR.extractInTitle}</p>
                )}
                {citation.offsets == null && citation.source_field?.startsWith("note") && (
                  <p className="mt-1 text-xs text-slate-500">{FR.extractInNote}</p>
                )}
              </section>
            )}

            <section>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                {FR.fullText}
              </h3>
              {article.texte ? (
                <p className="whitespace-pre-wrap leading-relaxed">
                  <Highlighted text={article.texte} offsets={citation?.offsets ?? null} />
                </p>
              ) : (
                <p className="text-slate-500">{FR.noText}</p>
              )}
            </section>

            {article.lignes.length > 0 && (
              <section className="mt-3">
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {FR.tables}
                </h3>
                <TableView head={article.entetes.length ? [article.entetes] : []} rows={article.lignes} />
              </section>
            )}

            {article.tableaux.length > 0 && (
              <section className="mt-3">
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {FR.tables}
                </h3>
                <TableBlocks tables={article.tableaux} />
              </section>
            )}

            {article.notes.length > 0 && (
              <section className="mt-3">
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {FR.notes}
                </h3>
                <ul className="space-y-1 text-xs text-slate-600 dark:text-slate-300">
                  {article.notes.map((note, i) => (
                    <li key={i}>
                      <sup>{note.marqueur}</sup> {note.texte}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {article.renvois.length > 0 && (
              <section className="mt-3">
                <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {FR.crossReferences}
                </h3>
                <ul className="flex flex-wrap gap-1">
                  {article.renvois.map((ref) => (
                    <li key={ref.id}>
                      <button
                        type="button"
                        disabled={!ref.exists}
                        onClick={() => onOpenArticle(ref.id)}
                        title={ref.intitule}
                        className="rounded border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:border-slate-600 dark:hover:bg-slate-800"
                      >
                        {ref.label}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
