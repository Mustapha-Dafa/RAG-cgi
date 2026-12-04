import { useEffect, useRef, useState } from "react";
import { Composer } from "./components/Composer";
import { AnswerMessage, UserMessage } from "./components/Message";
import { PendingMessage } from "./components/Pending";
import { Sidebar } from "./components/Sidebar";
import { SourcePanel } from "./components/SourcePanel";
import { FR } from "./strings";
import { useChat } from "./useChat";

export default function App() {
  const chat = useChat();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const bottom = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [chat.messages, chat.pending]);

  const modelMissing = chat.health != null && !chat.health.generation.llm_available;

  return (
    <div className="flex h-dvh flex-col bg-slate-100 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900">
        <button
          type="button"
          onClick={() => setSidebarOpen((v) => !v)}
          aria-label={FR.conversations}
          aria-expanded={sidebarOpen}
          className="rounded p-2 text-slate-600 hover:bg-slate-100 md:hidden dark:text-slate-300 dark:hover:bg-slate-800"
        >
          <span aria-hidden="true">☰</span>
        </button>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-sm font-semibold">{FR.appName}</h1>
          <p className="truncate text-xs text-slate-500 dark:text-slate-400">{FR.tagline}</p>
        </div>
        {chat.health && (
          <p className="hidden text-xs text-slate-400 sm:block">
            {chat.health.corpus.articles} articles · {chat.health.retrieval.mode} ·{" "}
            {chat.health.generation.model}
          </p>
        )}
      </header>

      {/* The disclaimer is permanent, not a dismissible toast. */}
      <p
        role="note"
        className="border-b border-amber-200 bg-amber-50 px-3 py-1 text-center text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-100"
      >
        {chat.health?.disclaimer ?? FR.disclaimer}
      </p>

      {modelMissing && (
        <p role="alert" className="bg-slate-200 px-3 py-1 text-center text-xs dark:bg-slate-800">
          {FR.modelUnavailable}
        </p>
      )}

      <div className="flex min-h-0 flex-1">
        <Sidebar
          conversations={chat.conversations}
          currentId={chat.conversationId}
          open={sidebarOpen}
          onSelect={(id) => {
            void chat.openConversation(id);
            setSidebarOpen(false);
          }}
          onNew={() => {
            chat.newConversation();
            setSidebarOpen(false);
          }}
          onRename={(id, title) => void chat.rename(id, title)}
          onDelete={(id) => void chat.remove(id)}
          onClose={() => setSidebarOpen(false)}
        />

        <main className="flex min-w-0 flex-1 flex-col">
          <div
            role="log"
            aria-live="polite"
            aria-label={FR.conversations}
            className="flex-1 space-y-4 overflow-y-auto px-3 py-4 sm:px-6"
          >
            {chat.messages.length === 0 && !chat.pending && (
              <section className="mx-auto max-w-xl rounded-2xl bg-white p-5 text-center shadow-sm ring-1 ring-slate-200 dark:bg-slate-900 dark:ring-slate-700">
                <h2 className="text-base font-semibold">{FR.emptyTitle}</h2>
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{FR.emptyBody}</p>
                <ul className="mt-3 flex flex-wrap justify-center gap-2">
                  {FR.examples.map((example) => (
                    <li key={example}>
                      <button
                        type="button"
                        onClick={() => void chat.send(example)}
                        className="rounded-full border border-slate-300 px-3 py-1 text-xs hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 dark:border-slate-600 dark:hover:bg-slate-800"
                      >
                        {example}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {chat.messages.map((message) =>
              message.role === "user" ? (
                <UserMessage key={message.id} text={message.text} />
              ) : message.answer ? (
                <AnswerMessage
                  key={message.id}
                  message={message}
                  answer={message.answer}
                  onOpenCitation={(citation) => void chat.openCitation(citation)}
                  onFeedback={chat.sendFeedback}
                />
              ) : (
                <p key={message.id} className="whitespace-pre-wrap">
                  {message.text}
                </p>
              ),
            )}

            {chat.pending && <PendingMessage pending={chat.pending} />}

            {chat.error && (
              <p
                role="alert"
                className="mx-auto max-w-xl rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-900 dark:bg-rose-950 dark:text-rose-100"
              >
                <strong>{FR.error} : </strong>
                {chat.error}
              </p>
            )}
            <div ref={bottom} />
          </div>

          <Composer
            busy={chat.pending != null}
            onSend={(question) => void chat.send(question)}
            onOpenArticle={(id) => void chat.openArticle(id)}
          />
        </main>

        {chat.panel && (
          <SourcePanel
            article={chat.panel.article}
            citation={chat.panel.citation}
            loading={chat.panel.loading}
            error={chat.panel.error}
            onClose={chat.closePanel}
            onOpenArticle={(id) => void chat.openArticle(id)}
          />
        )}
      </div>
    </div>
  );
}
