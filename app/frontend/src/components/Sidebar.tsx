import type { ConversationSummary } from "../types";
import { FR } from "../strings";

export function Sidebar({
  conversations,
  currentId,
  open,
  onSelect,
  onNew,
  onRename,
  onDelete,
  onClose,
}: {
  conversations: ConversationSummary[];
  currentId: string | null;
  open: boolean;
  onSelect: (id: string) => void;
  onNew: () => void;
  onRename: (id: string, title: string) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  return (
    <nav
      aria-label={FR.conversations}
      className={[
        "flex w-72 shrink-0 flex-col border-r border-slate-200 bg-slate-50 dark:border-slate-700 dark:bg-slate-900",
        "md:flex",
        open ? "fixed inset-y-0 left-0 z-20 flex shadow-xl md:static md:shadow-none" : "hidden",
      ].join(" ")}
    >
      <div className="flex items-center justify-between gap-2 px-3 py-3">
        <button
          type="button"
          onClick={onNew}
          className="flex-1 rounded-lg bg-sky-600 px-3 py-2 text-sm font-medium text-white hover:bg-sky-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2"
        >
          + {FR.newConversation}
        </button>
        <button
          type="button"
          onClick={onClose}
          aria-label={FR.closePanel}
          className="rounded p-2 text-slate-500 hover:bg-slate-200 md:hidden dark:hover:bg-slate-800"
        >
          <span aria-hidden="true">✕</span>
        </button>
      </div>

      <h2 className="px-3 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
        {FR.conversations}
      </h2>

      <ul className="flex-1 space-y-1 overflow-y-auto px-2 pb-3">
        {conversations.length === 0 && (
          <li className="px-2 py-2 text-sm text-slate-500">{FR.noConversation}</li>
        )}
        {conversations.map((conversation) => {
          const active = conversation.id === currentId;
          return (
            <li key={conversation.id}>
              <div
                className={[
                  "group flex items-center gap-1 rounded-lg px-2 py-1.5",
                  active
                    ? "bg-sky-100 dark:bg-sky-950"
                    : "hover:bg-slate-200/70 dark:hover:bg-slate-800",
                ].join(" ")}
              >
                <button
                  type="button"
                  onClick={() => onSelect(conversation.id)}
                  aria-current={active ? "true" : undefined}
                  className="min-w-0 flex-1 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
                >
                  <span className="block truncate text-sm font-medium">{conversation.title}</span>
                  <span className="block truncate text-xs text-slate-500 dark:text-slate-400">
                    {FR.messageCount(conversation.message_count)}
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`${FR.rename} : ${conversation.title}`}
                  onClick={() => {
                    const next = window.prompt(FR.renamePrompt, conversation.title);
                    if (next && next.trim()) onRename(conversation.id, next.trim());
                  }}
                  className="rounded p-1 text-slate-400 opacity-0 transition hover:bg-slate-300 focus:opacity-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 group-hover:opacity-100 dark:hover:bg-slate-700"
                >
                  <span aria-hidden="true">✎</span>
                </button>
                <button
                  type="button"
                  aria-label={`${FR.delete} : ${conversation.title}`}
                  onClick={() => {
                    if (window.confirm(FR.deleteConfirm)) onDelete(conversation.id);
                  }}
                  className="rounded p-1 text-slate-400 opacity-0 transition hover:bg-rose-200 hover:text-rose-800 focus:opacity-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 group-hover:opacity-100 dark:hover:bg-rose-900"
                >
                  <span aria-hidden="true">🗑</span>
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
