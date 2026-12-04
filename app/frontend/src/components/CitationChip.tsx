import type { Citation } from "../types";
import { FR } from "../strings";

/**
 * A verified citation, as a button. Clicking it opens the source panel on the exact extract.
 *
 * Only verified citations exist in the payload, so there is no "unverified" variant of this
 * component to render by mistake.
 */
export function CitationChip({
  citation,
  onOpen,
}: {
  citation: Citation;
  onOpen: (citation: Citation) => void;
}) {
  const repealed = citation.statut != null && citation.statut !== "en vigueur";
  return (
    <button
      type="button"
      onClick={() => onOpen(citation)}
      title={`${citation.label} · ${citation.quote.slice(0, 120)}`}
      aria-label={`${FR.openArticle} : ${citation.chip}`}
      className={[
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 align-baseline",
        "text-xs font-medium transition focus:outline-none focus-visible:ring-2",
        "focus-visible:ring-sky-500 focus-visible:ring-offset-1",
        repealed
          ? "border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200"
          : "border-sky-300 bg-sky-50 text-sky-900 hover:bg-sky-100 dark:border-sky-800 dark:bg-sky-950 dark:text-sky-200",
      ].join(" ")}
    >
      <span aria-hidden="true">§</span>
      {citation.chip}
      {repealed && <span className="sr-only"> ({FR.statusRepealed})</span>}
    </button>
  );
}
