/** The shapes the API returns (app/backend/service.py:answer_payload and friends). */

export interface Citation {
  chunk_id: string;
  article: string | null;
  quote: string;
  label: string;
  /**
   * Offsets of the quote inside the article's raw `texte` as `/api/articles/{id}` serves it,
   * recomputed by the backend. `null` means the extract was verified against the title or a
   * footnote (see `source_field`), so there is nothing to highlight in the body.
   */
  offsets: [number, number] | null;
  /** "texte" | "intitule" | "note:N" | "" - which stored field the extract came from. */
  source_field?: string;
  /** The offsets inside the prompt block, kept for debugging. Not used for highlighting. */
  block_offsets?: [number, number] | null;
  pages: number[];
  statut: string | null;
  corpus: string;
  chip: string;
}

export interface Segment {
  text: string;
  citations: Citation[];
}

export interface Source {
  article: string | null;
  chunk_id: string;
  label: string;
  corpus: string;
  statut: string | null;
  pages: number[];
  chip: string;
  quotes: string[];
}

export interface AnswerPayload {
  id: string;
  conversation_id: string;
  question: string;
  query_used: string;
  status: string;
  refused: boolean;
  refusal_reason: string;
  segments: Segment[];
  limits: string;
  sources: Source[];
  repealed: string[];
  retrieval: {
    status: string;
    found: boolean;
    message: string;
    articles: string[];
    rewritten: boolean;
  };
  verification: {
    proposed: number;
    verified: number;
    rejected: number;
    first_try_verified: number;
    repairs: number;
    json_retries: number;
  };
  seconds: number;
  created_at?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  last_question: string | null;
}

export interface StoredMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: string;
  created_at: string;
  seconds: number;
  answer: AnswerPayload | null;
  feedback: { rating: "up" | "down"; comment: string } | null;
}

export interface Conversation extends ConversationSummary {
  messages: StoredMessage[];
}

export interface Paragraph {
  label: string | null;
  chemin: string | null;
  niveau: number | null;
  texte: string;
}

export interface TableBlock {
  page: number | null;
  pages: number[];
  header_rows: number;
  head: string[][];
  rows: string[][];
  multi_pages: boolean;
}

export interface Article {
  id: string;
  kind: string;
  corpus: string;
  article: string | null;
  label: string;
  intitule: string;
  statut: string;
  hierarchie: string[];
  impot: string[];
  domaine: string;
  pages: {
    debut: number | null;
    fin: number | null;
    imprimee_debut: number | null;
    imprimee_fin: number | null;
  };
  texte: string;
  paragraphes: Paragraph[];
  tableaux: TableBlock[];
  lignes: string[][];
  entetes: string[];
  notes: { marqueur: string | null; texte: string; page: number | null }[];
  renvois: { id: string; label: string; exists: boolean; intitule: string }[];
  chunk_ids: string[];
  n_tokens: number | null;
}

export interface ApiError {
  code: string;
  message: string;
  suggestions?: { id: string; label: string; intitule: string }[];
}

export interface Health {
  status: string;
  uptime_s: number;
  corpus: { articles: number; parents: number; chunks: number };
  retrieval: { strategy: string; mode: string; top_k: number; index: Record<string, unknown> };
  generation: {
    provider: string;
    model: string;
    llm_available: boolean;
    refusal_threshold: number | null;
    verification: boolean;
    judge: boolean;
  };
  warm: boolean;
  warm_error: string;
  disclaimer: string;
  schema_version: number;
  feedback: Record<string, number>;
}

/** What the UI shows while an answer is being produced. */
export interface Pending {
  question: string;
  stage: string;
  detail: Record<string, unknown>;
  draft: string;
  /** True as long as nothing verified has arrived: the draft must stay marked as such. */
  provisional: boolean;
  error: string;
}

export type SseEvent =
  | { event: "ready"; data: { conversation_id: string; user_message_id: string; request_id: string; disclaimer: string } }
  | { event: "stage"; data: { stage: string; detail: Record<string, unknown> } }
  | { event: "draft"; data: { text: string; provisional: boolean } }
  | { event: "draft_reset"; data: { reason: string } }
  | { event: "message"; data: { answer: AnswerPayload; replaces_draft: boolean } }
  | { event: "error"; data: { code: string; message: string } }
  | { event: "done"; data: Record<string, never> };
