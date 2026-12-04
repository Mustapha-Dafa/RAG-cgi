"""Step 8: the HTTP API.

Every test runs the real FastAPI app against the real pipeline, with two substitutions: the
synthetic corpus of the retrieval tests (hash embeddings, lexical reranker - no ONNX model)
and a **fake LLM** whose JSON is scripted. So the assertions cover what the routes do with a
good answer, a fabricated quote, a refusal, a follow-up, and a disconnected viewer - without
network, model or key.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.backend.config import AppConfig  # noqa: E402
from app.backend.db import Database  # noqa: E402
from app.backend.main import create_app  # noqa: E402
from app.backend.service import Assistant  # noqa: E402
from src.generation.answer import Answerer  # noqa: E402
from src.generation.config import GenerationConfig  # noqa: E402
from src.generation.streaming import DraftStream, draft_text, unescape_json_string  # noqa: E402
from src.retrieval.config import RetrievalSettings  # noqa: E402
from src.retrieval.llm import LLMCall  # noqa: E402
from test_retrieval_pipeline import write_corpus  # noqa: E402


# ======================================================================================
# Fakes
# ======================================================================================
class FakeLLM:
    """Scripted payloads, in order. Streams them in slices when asked to."""

    name = "fake"

    def __init__(self, *payloads, chunk_size: int = 24):
        self.payloads = list(payloads)
        self.calls: list[tuple[str, str]] = []
        self.chunk_size = chunk_size
        self.streamed = 0

    def available(self) -> bool:
        return True

    def complete(self, system, user, *, schema=None, max_tokens=None, **kwargs) -> LLMCall:
        self.calls.append((system, user))
        if not self.payloads:
            return LLMCall(False, error="fake exhausted")
        item = self.payloads.pop(0)
        if isinstance(item, LLMCall):
            return item
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        on_delta = kwargs.get("on_delta")
        if callable(on_delta):
            self.streamed += 1
            for i in range(0, len(text), self.chunk_size):
                on_delta(text[i:i + self.chunk_size])
        return LLMCall(True, text=text, parsed=item if isinstance(item, dict) else None,
                       model="fake", input_tokens=11, output_tokens=22, finish_reason="stop",
                       streamed=callable(on_delta))


def segment(text, chunk_id, article, quote):
    return {"text": text, "citations": [{"chunk_id": chunk_id, "article": article,
                                         "quote": quote}]}


def payload(segments, *, refused=False, reason=None, limits=""):
    return {"refused": refused, "refusal_reason": reason, "limits": limits,
            "answer_segments": segments}


# ======================================================================================
# Fixtures
# ======================================================================================
@pytest.fixture(scope="module")
def settings(tmp_path_factory):
    from src.retrieval.build_index import build_strategy

    root = tmp_path_factory.mktemp("corpus")
    write_corpus(root)
    s = RetrievalSettings.load(None, **{
        "index.chunks_dir": root / "chunks",
        "index.out_dir": root / "index",
        "index.embedding.backend": "hash",
        "index.embedding.cache_dir": root / "cache",
        "retrieval.rerank.backend": "lexical",
        "retrieval.query.rewrite": "rules",
        "retrieval.llm.provider": "none",
    })
    build_strategy(s, "parent_child", incremental=False, log=lambda *a: None)
    return s


@pytest.fixture
def gen(tmp_path):
    return GenerationConfig.load(None, **{"trace_path": tmp_path / "traces.jsonl",
                                          "refusal_min_score": None})


def build_client(settings, gen, tmp_path, *payloads, **app_overrides):
    """An app wired to a fake LLM and a throw-away database."""
    llm = FakeLLM(*payloads)
    # the limiter is off unless a test asks for it: otherwise a test that asks three
    # questions would be measuring the bucket instead of the route
    cfg = AppConfig.load(None, **{"db_path": tmp_path / "app.sqlite3", "warm_up": False,
                                  "log_json": False, "rate_limit.enabled": False,
                                  **app_overrides})
    assistant = Assistant(app=cfg, settings=settings, gen=gen,
                          answerer=Answerer(settings, gen, llm=llm))
    app = create_app(config_path=None, app_config=cfg, assistant=assistant,
                     db=Database(cfg.db_path))
    return TestClient(app), llm, assistant


def quote_from(assistant, question, index=0):
    """A quote that really is in the context the pipeline would build for a question."""
    from src.generation.prompt import blocks_from_pieces

    result = assistant.answerer.retriever.retrieve(question)
    blocks = blocks_from_pieces(result.pieces, assistant.gen.max_context_blocks)
    block = blocks[index]
    return block, block.texte.strip().split("\n")[0][:60].strip()


def events_of(response) -> list[tuple[str, dict]]:
    """Parse an SSE body into (event, data) pairs, ignoring keep-alive comments."""
    out = []
    name = ""
    for line in response.text.splitlines():
        if line.startswith("event: "):
            name = line[7:].strip()
        elif line.startswith("data: "):
            out.append((name, json.loads(line[6:])))
    return out


# ======================================================================================
# Health
# ======================================================================================
def test_health_reports_what_is_loaded_and_leaks_no_secret(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    body = client.get("/api/health").json()
    assert body["status"] in ("ok", "degraded")
    assert body["retrieval"]["strategy"] == "parent_child"
    assert body["generation"]["model"]
    assert body["schema_version"] >= 1
    assert body["corpus"]["articles"] > 0
    blob = json.dumps(body).lower()
    for forbidden in ("api_key", "openai_api_key", "sk-", "password", "token_env"):
        assert forbidden not in blob


# ======================================================================================
# Asking a question
# ======================================================================================
def test_ask_returns_only_verified_citations_and_stores_them(settings, gen, tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path)
    block, quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    llm.payloads = [payload([segment("Le taux est fixé par cet article.", block.block_id,
                                     block.article, quote)])]

    res = client.post("/api/chat", json={"question": "Quel est le taux de l'impôt sur les "
                                                     "sociétés ?", "stream": False})
    assert res.status_code == 200
    body = res.json()
    answer = body["answer"]
    assert answer["status"] == "answered" and not answer["refused"]
    assert answer["verification"]["verified"] == 1
    cit = answer["segments"][0]["citations"][0]
    assert cit["chip"].startswith("Art.")
    assert cit["offsets"] and cit["quote"]
    assert answer["sources"] and answer["sources"][0]["quotes"]

    # it is in the history, with the same payload
    convs = client.get("/api/conversations").json()
    assert len(convs) == 1 and convs[0]["message_count"] == 2
    stored = client.get(f"/api/conversations/{body['conversation_id']}").json()
    assert [m["role"] for m in stored["messages"]] == ["user", "assistant"]
    assert stored["messages"][1]["answer"]["segments"] == answer["segments"]


def test_a_fabricated_quote_is_never_returned(settings, gen, tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path)
    block, _quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    invented = "Le taux est fixé à 99% pour toutes les sociétés étrangères."
    llm.payloads = [payload([segment("Le taux est de 99%.", block.block_id, block.article,
                                     invented)])] * 2

    body = client.post("/api/chat", json={"question": "Quel est le taux de l'IS ?",
                                          "stream": False}).json()["answer"]
    assert body["refused"] and body["status"] == "refused_unsupported"
    assert body["segments"] == [] and body["sources"] == []
    assert body["refusal_reason"]
    assert invented not in json.dumps(body, ensure_ascii=False)


def test_the_model_refusal_is_passed_through_in_french(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path)
    llm.payloads = [payload([], refused=True,
                            reason="Les extraits ne permettent pas de répondre.")]
    body = client.post("/api/chat", json={"question": "Quel est le taux de la taxe sur les "
                                                      "licornes ?", "stream": False}
                       ).json()["answer"]
    assert body["refused"] and body["status"] == "refused_by_model"
    assert "extraits" in body["refusal_reason"]


def test_a_direct_article_question_answers_without_the_model(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path)
    body = client.post("/api/chat", json={"question": "Que dit l'article 9 bis ?",
                                          "stream": False}).json()["answer"]
    assert body["status"] == "answered" and body["segments"]
    assert llm.calls == []                       # the stored text is the answer
    assert body["segments"][0]["citations"][0]["article"] in ("9 bis", "9-bis")


def test_an_unknown_article_is_refused_with_an_explicit_message(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    body = client.post("/api/chat", json={"question": "Que dit l'article 6 bis ?",
                                          "stream": False}).json()["answer"]
    assert body["refused"]
    assert "6 bis" in body["refusal_reason"] or "6 bis" in body["retrieval"]["message"]


def test_a_follow_up_receives_the_previous_turns(settings, gen, tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path)
    block, quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    good = payload([segment("Le taux est fixé par cet article.", block.block_id,
                            block.article, quote)])
    llm.payloads = [good, good]

    first = client.post("/api/chat", json={"question": "Quel est le taux de l'impôt sur les "
                                                       "sociétés ?", "stream": False}).json()
    cid = first["conversation_id"]
    client.post("/api/chat", json={"question": "et pour les banques ?",
                                   "conversation_id": cid, "stream": False})
    assert len(llm.calls) == 2
    last_prompt = llm.calls[-1][1]
    assert "sociétés" in last_prompt            # the first question is in the prompt
    assert "et pour les banques" in last_prompt


def test_a_question_goes_to_the_conversation_it_names_or_to_a_new_one(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path)
    llm.payloads = [payload([], refused=True, reason="non")] * 3
    one = client.post("/api/chat", json={"question": "première", "stream": False}).json()
    two = client.post("/api/chat", json={"question": "deuxième", "stream": False}).json()
    assert one["conversation_id"] != two["conversation_id"]
    again = client.post("/api/chat", json={"question": "suite", "stream": False,
                                           "conversation_id": "inexistant"}).json()
    assert again["conversation_id"] not in ("inexistant", "")


# ======================================================================================
# Streaming
# ======================================================================================
def test_streaming_sends_stages_then_a_provisional_draft_then_the_verified_answer(
        settings, gen, tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path)
    block, quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    llm.payloads = [payload([segment("Le taux est fixé par cet article.", block.block_id,
                                     block.article, quote)])]

    with client.stream("POST", "/api/chat",
                       json={"question": "Quel est le taux de l'impôt sur les sociétés ?"}
                       ) as res:
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        res.read()
    events = events_of(res)
    names = [n for n, _ in events]
    assert names[0] == "ready" and names[-1] == "done"
    assert "stage" in names and "draft" in names and "message" in names
    assert names.index("draft") < names.index("message")

    drafts = [d for n, d in events if n == "draft"]
    assert drafts and all(d["provisional"] for d in drafts)
    assert "Le taux est fixé par cet article." in "".join(d["text"] for d in drafts)
    # a draft carries no citation: it cannot be mistaken for a sourced answer
    assert all("citations" not in d and "chunk_id" not in json.dumps(d) for d in drafts)

    final = [d for n, d in events if n == "message"][0]
    assert final["replaces_draft"] is True
    assert final["answer"]["verification"]["verified"] == 1
    assert final["answer"]["id"]                     # persisted, so feedback can target it
    assert llm.streamed == 1


def test_a_stream_that_ends_in_a_refusal_still_sends_a_message_event(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path)
    llm.payloads = [payload([], refused=True, reason="Les extraits ne suffisent pas.")]
    with client.stream("POST", "/api/chat", json={"question": "taux des licornes"}) as res:
        res.read()
    events = events_of(res)
    final = [d for n, d in events if n == "message"][0]["answer"]
    assert final["refused"] and final["refusal_reason"]
    assert [n for n, _ in events][-1] == "done"


def test_drafts_can_be_switched_off(settings, gen, tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path, stream_drafts=False)
    block, quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    llm.payloads = [payload([segment("Le taux est fixé par cet article.", block.block_id,
                                     block.article, quote)])]
    with client.stream("POST", "/api/chat", json={"question": "taux de l'IS"}) as res:
        res.read()
    names = [n for n, _ in events_of(res)]
    assert "draft" not in names and "message" in names


def test_a_json_retry_voids_the_draft_shown_so_far(settings, gen, tmp_path):
    """The reader must not keep half of a discarded generation on screen."""
    client, llm, assistant = build_client(settings, gen, tmp_path)
    block, quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    llm.payloads = ['{"answer_segments": [{"text": "Réponse incomplète',   # unparsable
                    payload([segment("Le taux est fixé par cet article.", block.block_id,
                                     block.article, quote)])]
    with client.stream("POST", "/api/chat", json={"question": "taux de l'IS"}) as res:
        res.read()
    events = events_of(res)
    names = [n for n, _ in events]
    assert "draft_reset" in names
    assert names.index("draft_reset") < names.index("message")
    after = [d["text"] for n, d in events[names.index("draft_reset"):] if n == "draft"]
    assert "Réponse incomplète" not in "".join(after)


# ======================================================================================
# Articles
# ======================================================================================
def test_the_article_endpoint_returns_the_source_a_citation_points_at(settings, gen, tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path)
    block, quote = quote_from(assistant, "Quel est le taux de l'impôt sur les sociétés ?")
    llm.payloads = [payload([segment("Le taux est fixé par cet article.", block.block_id,
                                     block.article, quote)])]
    answer = client.post("/api/chat", json={"question": "taux de l'IS", "stream": False}
                         ).json()["answer"]
    cit = answer["segments"][0]["citations"][0]

    art = client.get(f"/api/articles/{cit['article']}").json()
    assert art["kind"] == "article" and art["texte"]
    assert art["statut"] in ("en vigueur", "abrogé")
    assert isinstance(art["hierarchie"], list)
    # the offsets of a verified citation index into exactly this text
    start, end = cit["offsets"]
    assert art["texte"][start:end] == cit["quote"]


def test_an_article_id_is_accepted_in_every_spelling_a_user_types(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    ids = ["9-bis", "9 bis", "Art. 9 bis", "article 9 bis"]
    seen = {client.get("/api/articles/" + i).json()["id"] for i in ids}
    assert seen == {"9-bis"}


def test_a_missing_article_answers_404_in_french_with_suggestions(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    res = client.get("/api/articles/9")
    assert res.status_code == 404
    body = res.json()
    assert "ne figure pas" in body["message"]
    assert [s["id"] for s in body["suggestions"]] == ["9-bis"]


def test_a_repealed_article_is_served_with_its_status_and_notes(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    art = client.get("/api/articles/42").json()
    assert art["statut"] == "abrogé"
    assert art["notes"] and art["notes"][0]["texte"]


def test_a_reference_table_is_served_as_rows(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    art = client.get("/api/articles/ref-02").json()
    assert art["kind"] == "tableau"
    assert art["entetes"] and art["lignes"]
    assert any("2020" in row[0] for row in art["lignes"])


def test_cross_references_say_whether_the_target_exists(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    art = client.get("/api/articles/19").json()
    assert art["renvois"] and all("exists" in r for r in art["renvois"])
    assert any(r["exists"] for r in art["renvois"])


def test_a_quote_is_re_anchored_in_the_article_text_the_api_serves(settings, gen, tmp_path):
    """Verification works on the prompt block; the panel highlights inside the article.

    Those two strings differ as soon as small-to-big expansion hands the model a selection of
    paragraphs, so the payload re-computes the span against exactly what /api/articles returns.
    """
    _client, _llm, assistant = build_client(settings, gen, tmp_path)
    article = assistant.corpus.parent("19")
    needle = article["texte"][200:260]
    offsets, field = assistant.locate_quote("19", needle)
    assert field == "texte" and offsets is not None
    assert article["texte"][offsets[0]:offsets[1]] == needle

    # a quote taken from the title of a repealed article has no span in the body
    offsets, field = assistant.locate_quote("42", "(abrogé)")
    assert offsets is None and field == "intitule"

    # a quote from a footnote says so too
    offsets, field = assistant.locate_quote("42", "Article 6 de la loi de finances n° 65-20")
    assert offsets is None and field == "note:0"

    assert assistant.locate_quote("19", "texte absent du code") == (None, "")
    assert assistant.locate_quote(None, "x") == (None, "")


def test_the_health_payload_names_the_index_without_a_filesystem_path(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    index = client.get("/api/health").json()["retrieval"]["index"]
    assert index["exists"] and "parent_child" in index["index"]
    assert ":" not in index["index"]            # not an absolute Windows path


# ======================================================================================
# Conversations and feedback
# ======================================================================================
def test_conversations_can_be_listed_renamed_and_deleted(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path)
    llm.payloads = [payload([], refused=True, reason="non")]
    cid = client.post("/api/chat", json={"question": "une question", "stream": False}
                      ).json()["conversation_id"]

    assert client.get("/api/conversations").json()[0]["title"] == "une question"
    assert client.patch(f"/api/conversations/{cid}",
                        json={"title": "  Taux   IS  "}).json()["title"] == "Taux IS"
    assert client.get(f"/api/conversations/{cid}").json()["title"] == "Taux IS"
    assert client.delete(f"/api/conversations/{cid}").status_code == 204
    assert client.get(f"/api/conversations/{cid}").status_code == 404
    assert client.delete(f"/api/conversations/{cid}").status_code == 404
    assert client.get("/api/conversations").json() == []


def test_feedback_is_tied_to_one_answer_and_replaces_itself(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path)
    llm.payloads = [payload([], refused=True, reason="non")]
    answer = client.post("/api/chat", json={"question": "q", "stream": False}).json()["answer"]
    mid = answer["id"]

    assert client.post("/api/feedback", json={"message_id": mid, "rating": "up"}
                       ).status_code == 201
    assert client.post("/api/feedback", json={"message_id": mid, "rating": "down",
                                              "comment": "citation hors sujet"}
                       ).status_code == 201
    conv = client.get(f"/api/conversations/{answer['conversation_id']}").json()
    fb = [m["feedback"] for m in conv["messages"] if m["id"] == mid][0]
    assert fb == {"rating": "down", "comment": "citation hors sujet"}
    assert client.get("/api/health").json()["feedback"] == {"down": 1}

    missing = client.post("/api/feedback", json={"message_id": "nope", "rating": "up"})
    assert missing.status_code == 404 and "introuvable" in missing.json()["message"]
    assert client.post("/api/feedback", json={"message_id": mid, "rating": "maybe"}
                       ).status_code == 422


# ======================================================================================
# Validation, limits, errors
# ======================================================================================
@pytest.mark.parametrize("body", [{"question": ""}, {"question": "   "}, {},
                                  {"question": "x" * 4001}])
def test_a_bad_question_is_refused_before_any_work(settings, gen, tmp_path, body):
    client, llm, _a = build_client(settings, gen, tmp_path)
    assert client.post("/api/chat", json=body).status_code == 422
    assert llm.calls == []


def test_a_question_over_the_configured_length_is_refused_in_french(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path, max_question_chars=50)
    res = client.post("/api/chat", json={"question": "a" * 60, "stream": False})
    assert res.status_code == 422
    assert "trop longue" in res.json()["message"]


def test_the_rate_limiter_answers_429_in_french(settings, gen, tmp_path):
    client, llm, _a = build_client(settings, gen, tmp_path,
                                   **{"rate_limit.enabled": True,
                                      "rate_limit.ask_per_minute": 1,
                                      "rate_limit.ask_burst": 2})
    llm.payloads = [payload([], refused=True, reason="non")] * 5
    first = client.post("/api/chat", json={"question": "une", "stream": False})
    assert first.status_code == 200
    statuses = [client.post("/api/chat", json={"question": f"q{i}", "stream": False}
                            ).status_code for i in range(3)]
    assert 429 in statuses
    blocked = [s for s in statuses if s == 429]
    assert blocked
    res = client.post("/api/chat", json={"question": "encore", "stream": False})
    if res.status_code == 429:
        assert "Trop de requêtes" in res.json()["message"]
        assert res.headers.get("Retry-After")


def test_a_failing_pipeline_answers_an_error_event_not_a_broken_stream(settings, gen,
                                                                      tmp_path):
    client, llm, assistant = build_client(settings, gen, tmp_path)

    def explode(*a, **k):
        raise RuntimeError("index corrompu")

    assistant.answerer.answer = explode
    with client.stream("POST", "/api/chat", json={"question": "taux de l'IS"}) as res:
        res.read()
    events = events_of(res)
    names = [n for n, _ in events]
    assert "error" in names and names[-1] == "done"
    err = [d for n, d in events if n == "error"][0]
    assert "erreur interne" in err["message"].lower()
    assert "index corrompu" not in json.dumps(events, ensure_ascii=False)


def test_requests_carry_a_request_id(settings, gen, tmp_path):
    client, _llm, _a = build_client(settings, gen, tmp_path)
    assert client.get("/api/health").headers.get("X-Request-Id")


# ======================================================================================
# Draft extraction (unit)
# ======================================================================================
def test_draft_text_reads_the_segments_of_a_half_written_json():
    partial = '{"refused": false, "answer_segments": [{"text": "Le taux est de 20'
    assert draft_text(partial) == "Le taux est de 20"
    two = ('{"answer_segments": [{"text": "Premier.", "citations": []}, '
           '{"text": "Second')
    assert draft_text(two) == "Premier.\n\nSecond"


def test_draft_text_decodes_escapes_and_waits_for_a_cut_one():
    assert unescape_json_string(r"deux\nlignes") == "deux\nlignes"
    assert unescape_json_string(r"café") == "café"
    assert unescape_json_string(r"coup\u00") == "coup"      # the tail arrives later
    assert unescape_json_string("fin\\") == "fin"


def test_draft_stream_yields_only_what_is_new():
    stream = DraftStream()
    assert stream.feed('{"answer_segments": [{"text": "Le taux') == "Le taux"
    assert stream.feed(" est de 20") == " est de 20"
    assert stream.feed('%", "citations": [{"chunk_id": "cgi:19') == "%"
    assert stream.text == "Le taux est de 20%"
    assert stream.feed(None) == "" and stream.text == "" and stream.restarts == 1
