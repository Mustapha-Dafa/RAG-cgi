/**
 * The critical flow, end to end in the DOM: ask a question, watch the provisional draft, see
 * it replaced by the verified answer, click a citation chip, read the extract highlighted in
 * the article.
 *
 * `fetch` is stubbed with a hand-written SSE body, so the test asserts how the UI treats the
 * wire protocol - including the one rule that matters: a draft is never shown as a sourced
 * answer.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { articleIdIn, parseSse } from "../api";
import type { AnswerPayload, Article, Health } from "../types";

const HEALTH: Health = {
  status: "ok",
  uptime_s: 1,
  corpus: { articles: 372, parents: 427, chunks: 1505 },
  retrieval: { strategy: "parent_child", mode: "hybrid_rerank", top_k: 8, index: {} },
  generation: {
    provider: "openai",
    model: "gpt-6-luna",
    llm_available: true,
    refusal_threshold: -1.58,
    verification: true,
    judge: false,
  },
  warm: true,
  warm_error: "",
  disclaimer: "Aide à la lecture du Code général des impôts 2026. Ne constitue pas un conseil juridique ou fiscal.",
  schema_version: 1,
  feedback: {},
};

const TEXTE =
  "I.- Le taux normal de l'impôt sur les sociétés est fixé comme suit :\nA.- 20% du bénéfice net.";

const ANSWER: AnswerPayload = {
  id: "m1",
  conversation_id: "c1",
  question: "Quel est le taux de l'impôt sur les sociétés ?",
  query_used: "Quel est le taux de l'impôt sur les sociétés ?",
  status: "answered",
  refused: false,
  refusal_reason: "",
  segments: [
    {
      text: "Le taux normal de l'impôt sur les sociétés est de 20%.",
      citations: [
        {
          chunk_id: "cgi:19#I",
          article: "19",
          quote: "A.- 20%",
          label: "article 19 (I)",
          offsets: [TEXTE.indexOf("A.- 20%"), TEXTE.indexOf("A.- 20%") + "A.- 20%".length],
          pages: [49],
          statut: "en vigueur",
          corpus: "cgi",
          chip: "Art. 19",
        },
      ],
    },
  ],
  limits: "",
  sources: [
    {
      article: "19",
      chunk_id: "cgi:19#I",
      label: "article 19 (I)",
      corpus: "cgi",
      statut: "en vigueur",
      pages: [49],
      chip: "Art. 19",
      quotes: ["A.- 20%"],
    },
  ],
  repealed: [],
  retrieval: { status: "search", found: true, message: "", articles: ["19"], rewritten: false },
  verification: {
    proposed: 1,
    verified: 1,
    rejected: 0,
    first_try_verified: 1,
    repairs: 0,
    json_retries: 0,
  },
  seconds: 7.4,
};

const ARTICLE: Article = {
  id: "19",
  kind: "article",
  corpus: "cgi",
  article: "19",
  label: "Article 19",
  intitule: "Taux d'imposition",
  statut: "en vigueur",
  hierarchie: ["LIVRE PREMIER", "TITRE PREMIER – L'IMPOT SUR LES SOCIETES"],
  impot: ["IS"],
  domaine: "Taux",
  pages: { debut: 49, fin: 53, imprimee_debut: 50, imprimee_fin: 54 },
  texte: TEXTE,
  paragraphes: [{ label: "I", chemin: "I", niveau: 1, texte: TEXTE }],
  tableaux: [],
  lignes: [],
  entetes: [],
  notes: [{ marqueur: "223", texte: "Article 6 de la loi de finances n° 55-23", page: 49 }],
  renvois: [{ id: "73", label: "Article 73", exists: true, intitule: "Taux de l'IR" }],
  chunk_ids: ["cgi:19#I"],
  n_tokens: 420,
};

function sseBody(): string {
  const draft = "Le taux normal de l'impôt sur les sociétés est de 20%.";
  return [
    `event: ready\ndata: ${JSON.stringify({ conversation_id: "c1", user_message_id: "u1", request_id: "r1", disclaimer: HEALTH.disclaimer })}`,
    `event: stage\ndata: ${JSON.stringify({ stage: "retrieval", detail: { pieces: 4 } })}`,
    `event: stage\ndata: ${JSON.stringify({ stage: "generation", detail: { blocks: 4 } })}`,
    `event: draft\ndata: ${JSON.stringify({ text: draft, provisional: true })}`,
    `event: stage\ndata: ${JSON.stringify({ stage: "verification", detail: { segments: 1 } })}`,
    `event: message\ndata: ${JSON.stringify({ answer: ANSWER, replaces_draft: true })}`,
    `event: done\ndata: {}`,
    "",
  ].join("\n\n");
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(): Response {
  const bytes = new TextEncoder().encode(sseBody());
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      // two chunks, split mid-event, so the parser's buffering is exercised
      controller.enqueue(bytes.slice(0, 220));
      controller.enqueue(bytes.slice(220));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

let calls: string[] = [];

beforeEach(() => {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (url.endsWith("/api/health")) return jsonResponse(HEALTH);
      if (url.endsWith("/api/conversations")) return jsonResponse([]);
      if (url.includes("/api/articles/19")) return jsonResponse(ARTICLE);
      if (url.includes("/api/articles/")) {
        return jsonResponse(
          { code: "article_introuvable", message: "L'article 6 bis ne figure pas dans le Code général des impôts 2026.", suggestions: [] },
          404,
        );
      }
      if (url.endsWith("/api/chat")) return sseResponse();
      if (url.endsWith("/api/feedback")) return jsonResponse({ ok: true }, 201);
      throw new Error(`unexpected fetch: ${url}`);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("critical flow", () => {
  it("asks a question, replaces the provisional draft with the verified answer, and opens the source", async () => {
    const user = userEvent.setup();
    render(<App />);

    // the disclaimer is there before anything is asked, and stays
    expect(await screen.findByText(/Ne constitue pas un conseil juridique/)).toBeInTheDocument();

    await user.type(
      screen.getByLabelText(/Posez une question/),
      "Quel est le taux de l'impôt sur les sociétés ?",
    );
    await user.click(screen.getByRole("button", { name: "Envoyer" }));

    // the verified answer arrives and carries a citation chip. The exact accessible name is
    // used on purpose: the "Sources utilisées" list also offers an "Art. 19" button, and the
    // one being tested is the chip inside the sentence.
    const chip = await screen.findByRole("button", { name: "Ouvrir l’article : Art. 19" });
    expect(screen.getByText(/Le taux normal de l'impôt sur les sociétés est de 20%/)).toBeInTheDocument();
    // the provisional marker is gone: the draft was replaced, not kept
    await waitFor(() => {
      expect(screen.queryByText(/Brouillon en cours/)).not.toBeInTheDocument();
    });
    expect(screen.getByText(/1 citation vérifiée/)).toBeInTheDocument();

    // clicking the chip opens the panel with the extract highlighted at its offsets
    await user.click(chip);
    const panel = await screen.findByRole("complementary");
    expect(await within(panel).findByText("Article 19")).toBeInTheDocument();
    expect(within(panel).getByText("en vigueur")).toBeInTheDocument();
    expect(within(panel).getByText(/page 49/)).toBeInTheDocument();
    const mark = panel.querySelector("mark");
    expect(mark).not.toBeNull();
    expect(mark?.textContent).toBe("A.- 20%");

    // and it closes with Escape (keyboard accessibility)
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("complementary")).not.toBeInTheDocument());

    expect(calls).toContain("POST /api/chat");
    expect(calls.some((call) => call.includes("/api/articles/19"))).toBe(true);
  });

  it("shows the direct-access shortcut as soon as only an article is typed", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByLabelText(/Posez une question/), "article 19");
    const shortcut = await screen.findByRole("button", { name: /Afficher l’article 19/ });
    await user.click(shortcut);
    const panel = await screen.findByRole("complementary");
    expect(await within(panel).findByText("Article 19")).toBeInTheDocument();
    // no model was asked for this
    expect(calls).not.toContain("POST /api/chat");
  });

  it("renders a refusal as a refusal, with its reason", async () => {
    const refusal: AnswerPayload = {
      ...ANSWER,
      id: "m2",
      status: "refused_pre_generation",
      refused: true,
      refusal_reason: "Aucun extrait du CGI ne fonde une réponse à cette question.",
      segments: [],
      sources: [],
      verification: { ...ANSWER.verification, proposed: 0, verified: 0 },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/health")) return jsonResponse(HEALTH);
        if (url.endsWith("/api/conversations")) return jsonResponse([]);
        if (url.endsWith("/api/chat")) {
          const body = [
            `event: ready\ndata: ${JSON.stringify({ conversation_id: "c2", user_message_id: "u2", request_id: "r2", disclaimer: "" })}`,
            `event: message\ndata: ${JSON.stringify({ answer: refusal, replaces_draft: true })}`,
            "event: done\ndata: {}",
            "",
          ].join("\n\n");
          return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
        }
        throw new Error(`unexpected fetch: ${url}`);
      }),
    );

    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByLabelText(/Posez une question/), "taux sur les licornes");
    await user.click(screen.getByRole("button", { name: "Envoyer" }));

    expect(await screen.findByText("Réponse refusée")).toBeInTheDocument();
    expect(screen.getByText(/Aucun extrait du CGI ne fonde/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Ouvrir l’article/ })).not.toBeInTheDocument();
  });
});

describe("protocol helpers", () => {
  it("parses only complete SSE events and keeps the rest buffered", () => {
    const first = parseSse("event: stage\ndata: {\"stage\": \"retrieval\"}\n\nevent: draft\ndata: {\"te");
    expect(first.events).toHaveLength(1);
    expect(first.rest.startsWith("event: draft")).toBe(true);
    const second = parseSse(first.rest + 'xt": "a", "provisional": true}\n\n');
    expect(second.events[0]).toEqual({ event: "draft", data: { text: "a", provisional: true } });
  });

  it("ignores keep-alive comments", () => {
    expect(parseSse(": keep-alive\n\n").events).toHaveLength(0);
  });

  it("recognises an article reference only when that is all there is", () => {
    expect(articleIdIn("article 6 bis")).toEqual({ id: "6-bis", label: "l’article 6 bis" });
    expect(articleIdIn("Art. 19")).toEqual({ id: "19", label: "l’article 19" });
    expect(articleIdIn("que dit l'article 19 sur les banques ?")).toBeNull();
    expect(articleIdIn("taux de l'IS")).toBeNull();
  });
});
