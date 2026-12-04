/**
 * The only module that talks to the API.
 *
 * `ask()` consumes the SSE stream with `fetch` + a reader rather than `EventSource`, because
 * the question is sent as a POST body. Events are parsed from the byte stream and handed to
 * the caller one by one, so the UI never has to know the wire format.
 */
import type {
  AnswerPayload,
  ApiError,
  Article,
  Conversation,
  ConversationSummary,
  Health,
  SseEvent,
} from "./types";

const BASE = (import.meta.env?.VITE_API_URL as string | undefined) ?? "";

export class HttpError extends Error {
  status: number;
  payload: ApiError | null;

  constructor(status: number, payload: ApiError | null, fallback: string) {
    super(payload?.message ?? fallback);
    this.status = status;
    this.payload = payload;
    this.name = "HttpError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) {
    let payload: ApiError | null = null;
    try {
      payload = (await response.json()) as ApiError;
    } catch {
      payload = null;
    }
    throw new HttpError(response.status, payload, `HTTP ${response.status}`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health"),

  conversations: () => request<ConversationSummary[]>("/api/conversations"),
  conversation: (id: string) => request<Conversation>(`/api/conversations/${id}`),
  rename: (id: string, title: string) =>
    request<{ id: string; title: string }>(`/api/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  remove: (id: string) => request<void>(`/api/conversations/${id}`, { method: "DELETE" }),

  article: (id: string) => request<Article>(`/api/articles/${encodeURIComponent(id)}`),

  feedback: (messageId: string, rating: "up" | "down", comment = "") =>
    request<unknown>("/api/feedback", {
      method: "POST",
      body: JSON.stringify({ message_id: messageId, rating, comment }),
    }),

  /** Non-streaming ask, used as the fallback when a stream cannot be opened. */
  askOnce: (question: string, conversationId?: string | null) =>
    request<{ conversation_id: string; user_message_id: string; answer: AnswerPayload }>(
      "/api/chat",
      {
        method: "POST",
        body: JSON.stringify({ question, conversation_id: conversationId ?? null, stream: false }),
      },
    ),
};

/** Split an SSE buffer into complete events; returns the leftover for the next chunk. */
export function parseSse(buffer: string): { events: SseEvent[]; rest: string } {
  const events: SseEvent[] = [];
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let name = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith(":")) continue; // keep-alive comment
      if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) continue;
    try {
      events.push({ event: name, data: JSON.parse(dataLines.join("\n")) } as SseEvent);
    } catch {
      // a malformed event is dropped rather than breaking the stream
    }
  }
  return { events, rest };
}

export interface AskHandlers {
  onEvent: (event: SseEvent) => void;
  signal?: AbortSignal;
}

/** POST /api/chat and deliver every SSE event until `done`. */
export async function ask(
  question: string,
  conversationId: string | null,
  { onEvent, signal }: AskHandlers,
): Promise<void> {
  const response = await fetch(`${BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, conversation_id: conversationId, stream: true }),
    signal,
  });
  if (!response.ok || !response.body) {
    let payload: ApiError | null = null;
    try {
      payload = (await response.json()) as ApiError;
    } catch {
      payload = null;
    }
    throw new HttpError(response.status, payload, `HTTP ${response.status}`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const { events, rest } = parseSse(buffer);
    buffer = rest;
    for (const event of events) onEvent(event);
  }
  const { events } = parseSse(buffer + "\n\n");
  for (const event of events) onEvent(event);
}

/**
 * "article 6 bis", "art. 42", "Art 9bis" -> the id to request.
 *
 * Only used to offer a shortcut while typing: the server normalises ids itself, so a miss
 * here costs nothing but a missing shortcut.
 */
export function articleIdIn(text: string): { id: string; label: string } | null {
  const match = /^\s*(?:art\.?|articles?)\s*(\d{1,3})\s*(bis|ter|quater|quinquies)?\s*\??\s*$/i.exec(
    text,
  );
  if (!match) return null;
  const [, num, suffix] = match;
  const id = suffix ? `${num}-${suffix.toLowerCase()}` : `${num}`;
  const label = suffix ? `l’article ${num} ${suffix.toLowerCase()}` : `l’article ${num}`;
  return { id, label };
}
