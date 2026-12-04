import { useRef, useState } from "react";
import { articleIdIn } from "../api";
import { FR } from "../strings";

/**
 * The input box.
 *
 * Direct-access shortcut: as soon as what is typed is only an article reference, a button
 * offers to open that article straight away. It reads the stored text - no model, no wait -
 * which is the fastest honest answer to "article 6 bis".
 */
export function Composer({
  busy,
  onSend,
  onOpenArticle,
}: {
  busy: boolean;
  onSend: (question: string) => void;
  onOpenArticle: (id: string) => void;
}) {
  const [value, setValue] = useState("");
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const shortcut = articleIdIn(value);

  const submit = () => {
    const question = value.trim();
    if (!question || busy) return;
    onSend(question);
    setValue("");
    inputRef.current?.focus();
  };

  return (
    <div className="border-t border-slate-200 bg-white px-3 py-3 dark:border-slate-700 dark:bg-slate-900">
      {shortcut && (
        <button
          type="button"
          onClick={() => onOpenArticle(shortcut.id)}
          className="mb-2 inline-flex items-center gap-2 rounded-full border border-sky-300 bg-sky-50 px-3 py-1 text-sm text-sky-900 hover:bg-sky-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:border-sky-800 dark:bg-sky-950 dark:text-sky-200"
        >
          <span aria-hidden="true">⚡</span>
          {FR.directAccess(shortcut.label)}
          <span className="text-xs text-sky-700 dark:text-sky-400">{FR.directAccessHint}</span>
        </button>
      )}
      <form
        className="flex items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <label className="sr-only" htmlFor="question">
          {FR.placeholder}
        </label>
        <textarea
          id="question"
          ref={inputRef}
          rows={1}
          value={value}
          disabled={busy}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              submit();
            }
          }}
          placeholder={FR.placeholder}
          className="max-h-40 min-h-[2.75rem] flex-1 resize-y rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 disabled:bg-slate-100 dark:border-slate-600 dark:bg-slate-800 dark:disabled:bg-slate-900"
        />
        <button
          type="submit"
          disabled={busy || !value.trim()}
          className="rounded-xl bg-sky-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2"
        >
          {busy ? FR.sending : FR.send}
        </button>
      </form>
      <p className="mt-1 text-xs text-slate-400">{FR.composerHint}</p>
    </div>
  );
}
