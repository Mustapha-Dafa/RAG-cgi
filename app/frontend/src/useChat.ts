/**
 * All the state of the chat: conversations, the open conversation, the answer in flight.
 *
 * One rule shapes this file: a `draft` is never promoted to an answer. The verified payload
 * that arrives with the `message` event *replaces* it, and until then the draft lives in
 * `pending`, a different field with a different renderer.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { HttpError, api, ask } from "./api";
import { FR } from "./strings";
import type {
  AnswerPayload,
  Article,
  Citation,
  ConversationSummary,
  Health,
  Pending,
  StoredMessage,
} from "./types";

const EMPTY_PENDING: Pending = {
  question: "",
  stage: "retrieval",
  detail: {},
  draft: "",
  provisional: true,
  error: "",
};

export function useChat() {
  const [health, setHealth] = useState<Health | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<StoredMessage[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const [error, setError] = useState("");
  const [panel, setPanel] = useState<{ citation: Citation | null; article: Article | null;
    loading: boolean; error: string } | null>(null);
  const abort = useRef<AbortController | null>(null);

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await api.conversations());
    } catch {
      /* the sidebar is not worth an error banner */
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        setHealth(await api.health());
      } catch {
        setError(FR.errorNetwork);
      }
    })();
    void refreshConversations();
  }, [refreshConversations]);

  const openConversation = useCallback(async (id: string) => {
    setError("");
    try {
      const conversation = await api.conversation(id);
      setConversationId(conversation.id);
      setMessages(conversation.messages);
      setPending(null);
    } catch (exc) {
      setError(exc instanceof HttpError ? exc.message : FR.errorNetwork);
    }
  }, []);

  const newConversation = useCallback(() => {
    setConversationId(null);
    setMessages([]);
    setPending(null);
    setError("");
  }, []);

  const rename = useCallback(
    async (id: string, title: string) => {
      await api.rename(id, title);
      await refreshConversations();
    },
    [refreshConversations],
  );

  const remove = useCallback(
    async (id: string) => {
      await api.remove(id);
      if (id === conversationId) newConversation();
      await refreshConversations();
    },
    [conversationId, newConversation, refreshConversations],
  );

  /** Append the question, stream the answer, then replace the draft by the verified payload. */
  const send = useCallback(
    async (question: string) => {
      setError("");
      const optimistic: StoredMessage = {
        id: `local-${Date.now()}`,
        role: "user",
        text: question,
        status: "",
        created_at: new Date().toISOString(),
        seconds: 0,
        answer: null,
        feedback: null,
      };
      setMessages((previous) => [...previous, optimistic]);
      setPending({ ...EMPTY_PENDING, question });

      const controller = new AbortController();
      abort.current = controller;
      let cid = conversationId;

      const finish = (answer: AnswerPayload) => {
        setMessages((previous) => [
          ...previous,
          {
            id: answer.id,
            role: "assistant",
            text: answer.segments.map((segment) => segment.text).join("\n\n"),
            status: answer.status,
            created_at: answer.created_at ?? new Date().toISOString(),
            seconds: answer.seconds,
            answer,
            feedback: null,
          },
        ]);
        setPending(null);
      };

      try {
        await ask(question, cid, {
          signal: controller.signal,
          onEvent: (event) => {
            switch (event.event) {
              case "ready":
                cid = event.data.conversation_id;
                setConversationId(cid);
                break;
              case "stage":
                setPending((current) =>
                  current
                    ? { ...current, stage: event.data.stage, detail: event.data.detail }
                    : current,
                );
                break;
              case "draft":
                setPending((current) =>
                  current ? { ...current, draft: current.draft + event.data.text } : current,
                );
                break;
              case "draft_reset":
                setPending((current) => (current ? { ...current, draft: "" } : current));
                break;
              case "message":
                finish(event.data.answer);
                break;
              case "error":
                setPending((current) => (current ? { ...current, error: event.data.message } : current));
                setError(event.data.message);
                break;
              default:
                break;
            }
          },
        });
      } catch (exc) {
        if ((exc as Error).name === "AbortError") {
          setPending(null);
        } else if (exc instanceof HttpError) {
          setError(exc.message);
          setPending(null);
        } else {
          // the stream could not be opened at all: one non-streaming retry
          try {
            const once = await api.askOnce(question, cid);
            cid = once.conversation_id;
            setConversationId(cid);
            finish(once.answer);
          } catch (fallback) {
            setError(fallback instanceof HttpError ? fallback.message : FR.errorNetwork);
            setPending(null);
          }
        }
      } finally {
        abort.current = null;
        void refreshConversations();
      }
    },
    [conversationId, refreshConversations],
  );

  const stop = useCallback(() => abort.current?.abort(), []);

  const openCitation = useCallback(async (citation: Citation) => {
    setPanel({ citation, article: null, loading: true, error: "" });
    const key = citation.article ?? citation.chunk_id.split(":")[1] ?? citation.chunk_id;
    try {
      const article = await api.article(key);
      setPanel({ citation, article, loading: false, error: "" });
    } catch (exc) {
      setPanel({
        citation,
        article: null,
        loading: false,
        error: exc instanceof HttpError ? exc.message : FR.errorNetwork,
      });
    }
  }, []);

  const openArticle = useCallback(async (id: string) => {
    setPanel({ citation: null, article: null, loading: true, error: "" });
    try {
      const article = await api.article(id);
      setPanel({ citation: null, article, loading: false, error: "" });
    } catch (exc) {
      setPanel({
        citation: null,
        article: null,
        loading: false,
        error: exc instanceof HttpError ? exc.message : FR.errorNetwork,
      });
    }
  }, []);

  const closePanel = useCallback(() => setPanel(null), []);

  const sendFeedback = useCallback(
    async (messageId: string, rating: "up" | "down", comment: string) => {
      try {
        await api.feedback(messageId, rating, comment);
        setMessages((previous) =>
          previous.map((message) =>
            message.id === messageId ? { ...message, feedback: { rating, comment } } : message,
          ),
        );
      } catch (exc) {
        setError(exc instanceof HttpError ? exc.message : FR.errorNetwork);
      }
    },
    [],
  );

  return {
    health,
    conversations,
    conversationId,
    messages,
    pending,
    error,
    panel,
    send,
    stop,
    openConversation,
    newConversation,
    rename,
    remove,
    openCitation,
    openArticle,
    closePanel,
    sendFeedback,
    setError,
  };
}
