import type { Pending } from "../types";
import { FR } from "../strings";

const STAGE_LABEL: Record<string, string> = {
  retrieval: FR.stageRetrieval,
  generation: FR.stageGeneration,
  verification: FR.stageVerification,
  repair: FR.stageRepair,
  direct_access: FR.stageDirect,
  refusal: FR.stageRefusal,
};

/**
 * The answer being produced: the current stage, and the draft text if any.
 *
 * The draft is visibly provisional - greyed, italic, labelled, and with no citation chip -
 * because its citations have not been verified yet. It is replaced wholesale when the
 * verified answer arrives.
 */
export function PendingMessage({ pending }: { pending: Pending }) {
  return (
    <article
      aria-label={FR.assistant}
      aria-busy="true"
      className="max-w-[92%] rounded-2xl rounded-bl-sm bg-white px-4 py-3 shadow-sm ring-1 ring-slate-200 dark:bg-slate-900 dark:ring-slate-700"
    >
      <p
        className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400"
        role="status"
        aria-live="polite"
      >
        <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-sky-500" aria-hidden="true" />
        {STAGE_LABEL[pending.stage] ?? FR.loading}
      </p>

      {pending.draft && (
        <div className="mt-2">
          <p className="mb-1 inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-xs font-medium uppercase tracking-wide text-slate-500 dark:bg-slate-800 dark:text-slate-400">
            <span aria-hidden="true">✎</span>
            {FR.provisional}
          </p>
          <p className="whitespace-pre-wrap italic leading-relaxed text-slate-500 dark:text-slate-400">
            {pending.draft}
          </p>
          <p className="mt-1 text-xs text-slate-400">{FR.provisionalHelp}</p>
        </div>
      )}

      {pending.error && (
        <p role="alert" className="mt-2 text-sm text-rose-700 dark:text-rose-300">
          {pending.error}
        </p>
      )}
    </article>
  );
}
